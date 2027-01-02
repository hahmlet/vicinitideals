"""The Materials view under a plan (Factory-Sim, DECISIONS O-pages): publish, read, edit, who may edit.

The frozen Materials & Suppliers page (tests/fixtures/factory) is loaded for
pod80x25@3 as the import command does; the page then shows its order total, its
items and its site box, and every edit the old page allowed works for the editor
account and for no one else. A plan with nothing published, and any other
version of the plan, shows nothing to adjust.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.factory import store
from app.factory.access import is_editor
from app.factory.materials import Book, money
from app.models.factory import FactoryMaterialDoc
from scripts.factory_materials_import import load, read_frozen, summary
from tests.conftest import seed_org, set_client_auth

pytestmark = pytest.mark.asyncio

KEY = "pod80x25@3"
URL = f"/flats/plans/{KEY}/materials"
BUNDLE = Path(__file__).resolve().parents[1] / "fixtures" / "factory" / "materials-pod80x25@3.json"
HX = {"HX-Request": "true"}


def _bundle() -> dict:
    return json.loads(BUNDLE.read_text(encoding="utf-8"))


async def _user(client: AsyncClient, session: AsyncSession, *, editor: bool):
    _org, user = await seed_org(session)
    user.email = settings.factory_editor_email if editor else f"someone-{user.id.hex[:6]}@example.com"
    user.email_verified = True
    await session.commit()
    set_client_auth(client, user.id)
    return user


async def _loaded(session: AsyncSession) -> None:
    await load(session, KEY, _bundle(), source="test bundle")
    await session.commit()


def _state(html: str) -> dict[str, str]:
    """The hidden view state a swap hands back (open items, their option order)."""
    out = {}
    for name in ("view", "open", "order", "held", "notes"):
        m = re.search(rf'name="{name}" value="([^"]*)"', html)
        out[name] = m.group(1).replace("&#34;", '"').replace("&quot;", '"') if m else ""
    return out


async def _post(client: AsyncClient, data: dict, state: dict | None = None) -> str:
    r = await client.post(URL + "/ws", data={**(state or {}), **data}, headers=HX)
    assert r.status_code == 200, r.text[:300]
    return r.text


async def _docs(session: AsyncSession, coll: str) -> dict[str, dict]:
    session.expire_all()
    return (await store.get_docs(session, KEY))[coll]


async def _book(session: AsyncSession) -> Book:
    session.expire_all()
    book = await store.load_book(session, KEY)
    assert book is not None
    return book


# --- nothing published --------------------------------------------------------------------


async def test_a_plan_with_nothing_published_shows_nothing_to_adjust(client, session):
    await _user(client, session, editor=True)
    r = await client.get(URL)
    assert r.status_code == 200
    assert "Nothing to adjust" in r.text
    assert 'id="mat-ws"' not in r.text
    assert (await client.get(URL + "/ws")).status_code == 404
    assert (await client.get(URL + ".csv")).status_code == 404


async def test_an_unknown_plan_is_a_404(client, session):
    await _user(client, session, editor=True)
    r = await client.get("/flats/plans/nosuch@1/materials")
    assert r.status_code == 404
    assert "There is no plan called nosuch@1" in r.text


async def test_the_plan_page_links_to_its_materials(client, session):
    await _user(client, session, editor=False)
    r = await client.get(f"/flats/plans/{KEY}")
    assert r.status_code == 200
    assert f'href="/flats/plans/{KEY}/materials"' in r.text


# --- the frozen page, loaded -----------------------------------------------------------------


async def test_loaded_page_shows_the_frozen_order(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    book = await _book(session)
    total, _ = book.totals(book.choose())
    r = await client.get(URL)
    assert r.status_code == 200
    html = r.text
    assert money(total) in html and money(total) == "$266,261.08"
    assert "Order total, 4 homes" in html
    assert "212 / 288" in html
    assert 'id="mat-ws"' in html and "Changes save when you leave a field." in html
    assert "+ Add option" in html
    # the site container block and the mode help
    assert "Leaves the factory in the box, of 556 cu ft" in html
    assert "Each item goes to its cheapest option for this order" in html


async def test_new_version_starts_empty(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    # pod80x25@2 is another version of the same plan: none of @3's choices are there
    assert (await store.get_list(session, "pod80x25@2")) is None
    docs = await store.get_docs(session, "pod80x25@2")
    assert all(not v for v in docs.values())
    r = await client.get("/flats/plans/pod80x25@2/materials")
    assert r.status_code == 200 and "Nothing to adjust" in r.text


async def test_someone_else_sees_it_read_only_and_cannot_save(client, session):
    await _loaded(session)
    await _user(client, session, editor=False)
    r = await client.get(URL)
    assert r.status_code == 200
    assert "You can view this page but not change it." in r.text
    assert "+ Add option" not in r.text
    assert re.search(r'id="homes"[^>]*disabled', r.text)
    before = await _docs(session, "settings")
    html = await _post(client, {"act": "homes", "value": "8"})
    assert "You can view this page but not change it." in html
    html = await _post(client, {"act": "mode", "mode": "simple"})
    assert "not change the mode" in html
    html = await _post(client, {"act": "additem", "ni_cat": "x", "ni_item": "y"})
    assert "Adding items needs edit access" in html
    assert await _docs(session, "settings") == before
    assert not await _docs(session, "custom")


# --- viewing ---------------------------------------------------------------------------------


async def test_views_filters_search_and_opening_an_item(client, session):
    await _loaded(session)
    await _user(client, session, editor=False)
    r = await client.get(URL + "/ws", params={"filter": "dormant"}, headers=HX)
    assert "Not needed now" in r.text and ">41<" in r.text
    r = await client.get(URL + "/ws", params={"q": "lum-01"}, headers=HX)
    assert 'data-code="LUM-01"' in r.text and 'data-code="LUM-02"' not in r.text
    r = await client.get(URL + "/ws", params={"q": "1"}, headers=HX)  # an item number matches exactly
    assert 'data-code="LUM-01"' in r.text
    r = await client.get(URL + "/ws", params={"filter": "none"}, headers=HX)
    assert 'data-code="LUM-01"' not in r.text
    r = await client.get(URL + "/ws", params={"view": "sup"}, headers=HX)
    assert 'id="sup-view"' in r.text and "Contract Furnishings Mart" in r.text
    r = await client.get(URL + "/ws", params={"toggle": "LUM-01"}, headers=HX)
    assert 'class="detail"' in r.text and "How the quantity is counted" in r.text
    st = _state(r.text)
    assert json.loads(st["open"]) == ["LUM-01"] and "LUM-01" in json.loads(st["order"])
    r = await client.get(URL + "/ws", params={**st, "toggle": "LUM-01"}, headers=HX)
    assert json.loads(_state(r.text)["open"]) == []


# --- editing ---------------------------------------------------------------------------------


async def test_editor_changes_settings_and_prices(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    html = await _post(client, {"act": "homes", "value": "8"})
    assert "Order total, 8 homes" in html
    assert (await _docs(session, "settings"))["main"]["homes"] == 8
    await _post(client, {"act": "homes", "value": "0"})  # refused, as the page did
    assert (await _docs(session, "settings"))["main"]["homes"] == 8
    await _post(client, {"act": "mode", "mode": "preferred"})
    await _post(client, {"act": "tol", "value": "12.5"})
    main = (await _docs(session, "settings"))["main"]
    assert main["mode"] == "preferred" and main["tol"] == 12.5 and main["updatedAt"].endswith("Z")

    book = await _book(session)
    pick = book.choose()
    x = pick["LUM-01"]
    before, _ = book.totals(pick)
    await _post(client, {"act": "opt", "id": x.option["id"], "f": "price", "value": "-1"})  # refused
    await _post(client, {"act": "opt", "id": x.option["id"], "f": "price", "value": "0"})
    book = await _book(session)
    after, _ = book.totals(book.choose())
    assert after == pytest.approx(before - x.cost.cost)


async def test_editor_adds_and_removes_options_and_bulk_prices(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    html = await _post(client, {"act": "addopt", "code": "LUM-01"})
    assert "Option added. Fill in the supplier and price." in html
    focus = re.search(r'data-focus="o-([a-z0-9]{20})-supplier"', html)
    assert focus, "the new option's supplier field takes the cursor"
    oid = focus.group(1)
    assert json.loads(_state(html)["open"]) == ["LUM-01"]
    opt = (await _docs(session, "options"))[oid]
    assert opt["code"] == "LUM-01" and opt["kind"] == "single" and opt["price"] is None
    st = _state(html)
    html = await _post(client, {"act": "addbulk", "id": oid}, st)
    bulk = [i for i, d in (await _docs(session, "options")).items() if d.get("of") == oid]
    assert len(bulk) == 1 and f'data-focus="o-{bulk[0]}-bulkQty"' in html
    html = await _post(client, {"act": "delopt", "id": oid}, st)
    assert "Option and its bulk prices removed." in html
    left = await _docs(session, "options")
    assert oid not in left and bulk[0] not in left and len(left) == 544


async def test_options_and_bulk_prices_keep_their_order_while_the_item_is_open(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)

    def rows(html: str) -> list[str]:
        return re.findall(r'data-opt="([a-z0-9]+)"', html)

    html = await _post(client, {"act": "addopt", "code": "LUM-01"})
    line = re.search(r'data-focus="o-([a-z0-9]{20})-supplier"', html).group(1)
    bulks = []
    for _ in range(2):
        html = await _post(client, {"act": "addbulk", "id": line}, _state(html))
        bulks.append(re.search(r'data-focus="o-([a-z0-9]{20})-bulkQty"', html).group(1))
    was = rows(html)
    assert was[-3:] == [line, *bulks], "new ones go last, in the order they were added"
    # a lower quantity on the second, and the cheapest price of all on the new line: nothing trades places
    for oid, f, v in ((bulks[0], "bulkQty", "50"), (bulks[1], "bulkQty", "10"), (line, "price", "0.01")):
        html = await _post(client, {"act": "opt", "id": oid, "f": f, "value": v}, _state(html))
        assert rows(html) == was
    # opened afresh, they are sorted
    html = await _get(client, toggle="LUM-01")
    assert rows(html) != was and rows(html).index(bulks[1]) < rows(html).index(bulks[0])


async def test_editor_edits_items_site_stock_suppliers_and_adds_items(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    await _post(client, {"act": "item", "code": "LUM-01", "f": "where", "value": "both"})
    assert (await _docs(session, "items"))["LUM-01"]["where"] == "both"
    site_code = next(iter(_bundle()["list"]["site"]["lines"]))
    html = await _post(client, {"act": "site", "code": site_code, "value": "-2"})
    assert "Site stock must be a number of 0 or more" in html
    await _post(client, {"act": "site", "code": site_code, "value": "7"})
    assert (await _docs(session, "items"))[site_code]["siteStock"] == 7
    await _post(client, {"act": "site", "code": site_code, "value": ""})
    assert (await _docs(session, "items"))[site_code]["siteStock"] is None

    html = await _post(client, {"act": "delsup", "id": "hd"})
    assert "still has buying options" in html
    html = await _post(client, {"act": "addsup", "ns_name": "Local yard", "ns_rank": "", "ns_day": "Mon", "ns_win": "06:30"})
    assert "Supplier added." in html
    sups = await _docs(session, "suppliers")
    new = next(i for i, d in sups.items() if d["name"] == "Local yard")
    assert sups[new]["rank"] is None and sups[new]["day"] == "Mon"
    await _post(client, {"act": "sup", "id": new, "f": "rank", "value": "6"})
    assert (await _docs(session, "suppliers"))[new]["rank"] == 6
    await _post(client, {"act": "delsup", "id": new})
    assert new not in await _docs(session, "suppliers")

    book = await _book(session)
    n = book.next_number()
    html = await _post(client, {"act": "additem", "ni_cat": "Electrical", "ni_item": "Extra box", "ni_qty": "3"})
    assert f"Item {n} added." in html
    (cid, c), = (await _docs(session, "custom")).items()
    assert c["n"] == n and c["cat"] == "electrical" and c["qtyHome"] == 3 and c["base"] == "each"
    book = await _book(session)
    added = next(i for i in book.all_items() if i["code"] == f"custom/{cid}")
    assert added["qtyPod"] == 12 and book.need(added) == 12


def _listed(html: str) -> list[str]:
    return re.findall(r'<tr class="item" data-code="([^"]*)"', html)


async def _get(client: AsyncClient, **params: str) -> str:
    r = await client.get(URL + "/ws", params=params, headers=HX)
    assert r.status_code == 200
    return r.text


async def test_an_item_stays_listed_in_its_place_while_its_first_option_is_filled_in(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    none = {"filter": "none", "q": ""}
    html = await _get(client, **none)
    before = _listed(html)
    priced = re.search(r'id="s-priced">([^<]*)<', html).group(1)
    first, second = before[3], before[5]

    html = await _post(client, {"act": "addopt", "code": first}, {**none, **_state(html)})
    assert _listed(html) == before, "the item keeps its place in the list"
    oid = re.search(r'data-focus="o-([a-z0-9]{20})-supplier"', html).group(1)
    assert f'id="o-{oid}-supplier"' in html, "the field that takes the cursor is on the page"
    assert re.search(r'id="s-priced">([^<]*)<', html).group(1) == priced, "no price yet, so not counted"

    for f, v in (("supplier", "hd"), ("price", "12.5"), ("sku", "https://example.com/part")):
        html = await _post(client, {"act": "opt", "id": oid, "f": f, "value": v}, {**none, **_state(html)})
        assert _listed(html) == before and f'id="o-{oid}-{f}"' in html
    assert re.search(r'id="s-priced">([^<]*)<', html).group(1) == "213 / 288"
    assert 'href="https://example.com/part"' in html

    # a second item held beside it, and the first one closed: both stay until the filter changes
    html = await _post(client, {"act": "addopt", "code": second}, {**none, **_state(html)})
    assert _listed(html) == before and json.loads(_state(html)["open"]) == [first, second]
    html = await _get(client, **{**none, **_state(html), "toggle": first})
    assert _listed(html) == before and json.loads(_state(html)["open"]) == [second]

    # the CSV never followed the filter: every item, the new option in its row
    lines = (await client.get(URL + ".csv")).text.split("\n")
    assert len(lines) == 289 and "12.5" in next(x for x in lines if f'"{first}"' in x)

    # another filter and back: the filter tells the truth again
    html = await _get(client, **{**none, **_state(html), "filter": "all"})
    assert len(_listed(html)) == 288
    html = await _get(client, **{**none, **_state(html)})
    assert _listed(html) == [c for c in before if c not in (first, second)]


async def test_what_ends_a_hold(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    none = {"filter": "none", "q": ""}
    html = await _get(client, **none)
    before = _listed(html)
    code = before[0]
    held = {**none, **_state(await _post(client, {"act": "addopt", "code": code}, {**none, **_state(html)}))}
    gone = [c for c in before if c != code]
    assert code in _listed(await _get(client, **held))
    # a search, or the other tab and back
    html = await _get(client, **{**held, "q": "a"})
    assert code not in _listed(html)
    html = await _get(client, **{**held, **_state(html), "q": ""})
    assert _listed(html) == gone
    html = await _get(client, **{**held, "view": "sup"})
    html = await _get(client, **{**held, **_state(html), "view": "items"})
    assert _listed(html) == gone
    # a hold that does not read is no hold
    for bad in ("", "x", "[]", "{}", '{"for": ["items", "none", ""], "codes": 7}'):
        assert _listed(await _get(client, **{**held, "held": bad})) == gone
    html = await _get(client, **{**held, "held": '{"for": ["items", "none", ""], "codes": ["nosuch", 7, null]}'})
    assert _listed(html) == gone


async def test_removing_the_new_option_leaves_the_item_listed(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    none = {"filter": "none", "q": ""}
    html = await _get(client, **none)
    before = _listed(html)
    html = await _post(client, {"act": "addopt", "code": before[1]}, {**none, **_state(html)})
    oid = re.search(r'data-focus="o-([a-z0-9]{20})-supplier"', html).group(1)
    html = await _post(client, {"act": "delopt", "id": oid}, {**none, **_state(html)})
    assert _listed(html) == before and "No buying options yet" in html
    assert _listed(await _get(client, **none)) == before


async def test_every_edit_holds_its_item_and_opening_one_does_not(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    # "Used in": changing what the filter filters on
    flt = {"filter": "factory", "q": ""}
    before = _listed(await _get(client, **flt))
    html = await _post(client, {"act": "item", "code": before[2], "f": "where", "value": "site"}, flt)
    assert _listed(html) == before
    assert before[2] not in _listed(await _get(client, **flt))
    # the supplier, under "No supplier yet"
    await _post(client, {"act": "addopt", "code": before[0]})
    docs = await _docs(session, "options")
    for oid, d in docs.items():
        if d["code"] == before[0] and d.get("supplier"):
            await store.put_doc(session, KEY, "options", oid, {**d, "supplier": ""})
    await session.commit()
    flt = {"filter": "nosup", "q": ""}
    html = await _get(client, **{**flt, "toggle": before[0]})
    was = _listed(html)
    assert before[0] in was
    st = {**flt, **_state(html)}
    oid = next(i for i, d in docs.items() if d["code"] == before[0] and d["kind"] != "bulk")
    html = await _post(client, {"act": "opt", "id": oid, "f": "supplier", "value": "hd"}, st)
    assert _listed(html) == was
    # the same change made elsewhere: an item that is only open follows the filter
    assert before[0] not in _listed(await _get(client, **st))
    # site stock and a bulk price hold too
    site = next(iter(_bundle()["list"]["site"]["lines"]))
    for act in ({"act": "site", "code": site, "value": "3"}, {"act": "addbulk", "id": oid}):
        want = site if act["act"] == "site" else before[0]
        assert json.loads(_state(await _post(client, act))["held"])["codes"] == [want]


async def test_a_refused_reader_holds_nothing(client, session):
    await _loaded(session)
    await _user(client, session, editor=False)
    html = await _post(client, {"act": "addopt", "code": "LUM-01"}, {"filter": "none", "q": ""})
    assert "LUM-01" not in _listed(html) and json.loads(_state(html)["held"])["codes"] == []


async def test_a_pasted_link_picks_its_supplier_when_none_is_chosen(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    uline = next(i for i, d in (await _docs(session, "suppliers")).items() if d["name"] == "ULINE")

    async def paste(link: str, **first: str) -> dict:
        html = await _post(client, {"act": "addopt", "code": "LUM-01"})
        oid = re.search(r'data-focus="o-([a-z0-9]{20})-supplier"', html).group(1)
        for f, v in {**first, "sku": link}.items():
            html = await _post(client, {"act": "opt", "id": oid, "f": f, "value": v}, _state(html))
        doc = (await _docs(session, "options"))[oid]
        chosen = re.search(rf'id="o-{oid}-supplier".*?</select>', html, re.S).group(0)
        assert (f'value="{doc["supplier"]}" selected' in chosen) == bool(doc["supplier"])
        return doc

    d = await paste("https://www.homedepot.com/p/2x6/123")
    assert d["supplier"] == "hd" and d["sku"] == "https://www.homedepot.com/p/2x6/123"
    assert (await paste("www.uline.com/Product/S-1", price="4", notes="x"))["supplier"] == uline
    assert (await paste("https://homedepot.com/p/1", supplier=uline))["supplier"] == uline  # chosen: left alone
    for no in ("https://nothomedepot.com/p", "https://homedepot.com.evil.com/p", "https://www.mcmaster.com/91251A", "GV0388"):
        assert (await paste(no))["supplier"] == ""  # McMaster is known but not on the list
    assert len(await _docs(session, "suppliers")) == 5
    # the supplier cleared again, then the link saved once more
    oid = next(i for i, o in (await _docs(session, "options")).items() if o.get("sku") == d["sku"] and o["createdAt"] == d["createdAt"])
    await _post(client, {"act": "opt", "id": oid, "f": "supplier", "value": ""})
    await _post(client, {"act": "opt", "id": oid, "f": "price", "value": "3"})
    assert (await _docs(session, "options"))[oid]["supplier"] == ""


async def test_supplier_websites(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)

    def shown(html: str, sid: str) -> str:
        return re.search(rf'id="s-{sid}-website"[^>]* value="([^"]*)"', html).group(1)

    sup = {"view": "sup"}
    html = await _get(client, **sup)
    assert shown(html, "hd") == "homedepot.com" and "cfmfloors.com" in html and "supplyhouse.com" in html
    # another field saved does not fix the known website in place
    await _post(client, {"act": "sup", "id": "hd", "f": "rank", "value": "1"}, sup)
    assert "website" not in (await _docs(session, "suppliers"))["hd"]

    options = await _docs(session, "options")
    html = await _post(client, {"act": "sup", "id": "hd", "f": "website", "value": "https://www.HomeDepot.com/p/1, hdsupply.com"}, sup)
    assert shown(html, "hd") == "homedepot.com, hdsupply.com"
    assert await _docs(session, "options") == options, "options already there are left alone"
    html = await _post(client, {"act": "sup", "id": "hd", "f": "website", "value": "home depot"}, sup)
    assert "home is not a website." in html and shown(html, "hd") == "homedepot.com, hdsupply.com"
    other = next(i for i, d in (await _docs(session, "suppliers")).items() if d["name"] == "Undecided")
    html = await _post(client, {"act": "sup", "id": other, "f": "website", "value": "hdsupply.com"}, sup)
    assert "HD already has hdsupply.com." in html and shown(html, other) == ""

    # blank is an answer too
    html = await _post(client, {"act": "sup", "id": "hd", "f": "website", "value": ""}, sup)
    assert shown(html, "hd") == "" and (await _docs(session, "suppliers"))["hd"]["website"] == ""

    html = await _post(client, {"act": "addsup", "ns_name": "Yard", "ns_website": "<b>"}, sup)
    assert "&lt;b&gt; is not a website." in html and len(await _docs(session, "suppliers")) == 5
    await _post(client, {"act": "addsup", "ns_name": "Yard", "ns_website": "http://www.yard.com/"}, sup)
    await _post(client, {"act": "addsup", "ns_name": "McMaster-Carr"}, sup)
    docs = {d["name"]: d for d in (await _docs(session, "suppliers")).values()}
    assert docs["Yard"]["website"] == "yard.com" and "website" not in docs["McMaster-Carr"]
    assert 'value="mcmaster.com"' in await _get(client, **sup)


async def test_csv_has_a_row_per_item(client, session):
    await _loaded(session)
    await _user(client, session, editor=False)
    r = await client.get(URL + ".csv")
    assert r.status_code == 200
    assert 'filename="pod-materials-cheapest.csv"' in r.headers["content-disposition"]
    lines = r.text.split("\n")
    assert lines[0].startswith("item_no,code,category,item,spec,single_unit,need_exact")
    assert len(lines) == 289
    assert lines[1].startswith('"1","LUM-01","lumber"')


# --- feedback on an item -------------------------------------------------------------------------


async def _note(client: AsyncClient, code: str, text: str, nid: str = "a" * 20, **more: str) -> str:
    return await _post(client, {"act": "note", "code": code, "text": text, "nid": nid, **more})


async def test_a_note_keeps_what_was_typed_and_what_the_row_showed(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    order = [u async for u in _order(session)]
    csv = (await client.get(URL + ".csv")).text
    html = await _get(client, filter="none", q="", note="HVAC-RET-ELL-8x10")
    code = "HVAC-RET-ELL-8x10"
    assert f'data-focus="fb-{code}-text"' in html and 'aria-label="Feedback on Elbow 8 x 10 in"' in html
    assert json.loads(_state(html)["held"])["codes"] == [code]
    nid = re.search(r'name="nid" value="([a-z0-9]{20})"', html).group(1)
    html = await _note(client, code, "Wrong size?\r\n<script>x</script>", nid, filter="none", q="", **_state(html))
    assert 'id="status" role="status">Sent.<' in html and "<textarea" not in html and 'class="dot"' in html
    (i, d), = (await _docs(session, "notes")).items()
    assert d["text"] == "Wrong size?\n<script>x</script>" and d["code"] == code and d["n"] == 309
    assert d["item"] == "Elbow 8 x 10 in" and d["design_key"] == KEY and d["by"] == settings.factory_editor_email
    assert d["filter"] == "none" and d["q"] == "" and d["readAt"] is None and d["createdAt"].endswith("Z")
    assert d["shown"] == {"need": "4 piece", "buy": "", "cost": "—"}
    # shown again, escaped
    html = await _get(client, note=code)
    assert "Wrong size?\n&lt;script&gt;x&lt;/script&gt;" in html and "<script>x" not in html
    # an open item's options go with it
    html = await _get(client, toggle="LUM-01")
    await _note(client, "LUM-01", "dear", **_state(html))
    d = next(d for d in (await _docs(session, "notes")).values() if d["code"] == "LUM-01")
    assert d["shown"]["buy"] == "HD, 480 × piece" and d["shown"]["cost"] == "$2,558.40"
    assert [o["chosen"] for o in d["shown"]["options"] if not o.get("bulk")].count(True) == 1
    # nothing else changed
    assert [u async for u in _order(session)] == order and (await client.get(URL + ".csv")).text == csv


async def _order(session: AsyncSession):
    book = await _book(session)
    total, by = book.totals(book.choose())
    yield total, by, book.next_number()


async def test_the_same_note_twice_is_kept_once(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    for _ in range(2):
        assert "Sent." in await _note(client, "LUM-01", "hello")
    (i, d), = (await _docs(session, "notes")).items()
    await store.put_doc(session, KEY, "notes", i, {**d, "reply": "done", "readAt": "x"})
    await session.commit()
    await _note(client, "LUM-01", "hello")  # a late repeat does not undo the answer
    assert (await _docs(session, "notes"))[i]["reply"] == "done"
    await _note(client, "LUM-01", "hello, more")  # changed after a send that was never answered
    await _note(client, "LUM-01", "hello", nid="b" * 20)  # said again on purpose
    assert len(await _docs(session, "notes")) == 3


async def test_notes_that_are_refused(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    html = await _note(client, "LUM-01", "x" * 4001, notes='["LUM-01"]')
    assert "A note can be 4,000 characters; this one is 4,001." in html and "<textarea" in html
    assert "Write the note first." in await _note(client, "LUM-01", "  \n ")
    await _note(client, "nosuch", "x")
    assert await _docs(session, "notes") == {}
    await _note(client, "LUM-01", "\r\n".join(["x" * 1999] * 2) + "\x00y")  # 4,000 once line ends are one character
    assert len(next(iter((await _docs(session, "notes")).values()))["text"]) == 4000
    # an account that may not edit: no button, no note
    await _user(client, session, editor=False)
    html = await _get(client, note="LUM-01")
    assert 'class="fb"' not in html and "<textarea" not in html
    assert "You can view this page but not change it." in await _note(client, "LUM-02", "x")
    # nobody signed in
    client.cookies.clear()
    client.headers.pop("X-API-Key", None)
    r = await client.post(URL + "/ws", data={"act": "note", "code": "LUM-01", "text": "x"}, headers=HX, follow_redirects=False)
    assert "Sent." not in r.text
    assert len(await _docs(session, "notes")) == 1


async def test_a_note_on_an_item_not_needed_now(client, session):
    await _loaded(session)
    await _user(client, session, editor=True)
    code = _bundle()["list"]["dormant"][0]["code"]
    html = await _get(client, filter="dormant", note=code)
    assert f'id="fb-{code}-text"' in html
    html = await _note(client, code, "why gone?", filter="dormant", **_state(html))
    assert 'class="dot"' in html
    (d,) = (await _docs(session, "notes")).values()
    assert d["shown"]["dormant"] is True and d["shown"]["left"]


async def test_notes_are_read_and_answered_with_the_key(client, session, api_key):
    await _loaded(session)
    await _user(client, session, editor=True)
    await _note(client, "LUM-01", "one")
    await _note(client, "LUM-01", "two")
    await _note(client, "LUM-02", "w" * 200)
    base = f"/api/factory/plans/{KEY}/materials"
    client.headers.pop("X-API-Key", None)
    notes = (await client.get(base + "/db")).json()["notes"]
    ids = {d["text"][:3]: i for i, d in notes.items()}
    one = f"{base}/notes/{ids['one']}"
    assert (await client.put(one, json={"read": True})).status_code == 403  # the page's own account is not the key

    cookies = dict(client.cookies)
    client.cookies.clear()
    key = {"X-API-Key": api_key}
    r = await client.put(one, json={"read": True, "reply": "Fixed <b>now</b>"}, headers=key)
    assert r.status_code == 200 and r.json()["readAt"] and r.json()["text"] == "one"
    for bad in ({}, {"read": "yes"}, {"reply": 3}, {"reply": "x" * 1001}, {"text": "mine"}):
        assert (await client.put(one, json=bad, headers=key)).status_code == 422
    assert (await client.put(base + "/notes/nosuch", json={"read": True}, headers=key)).status_code == 404
    assert (await client.put(base + "/notes", json={"read": [ids["two"], "nosuch"]}, headers=key)).status_code == 404
    assert (await client.put(base + "/notes", json={"read": "x"}, headers=key)).status_code == 422
    assert not (await _docs(session, "notes"))[ids["two"]]["readAt"], "all or none"

    client.cookies.update(cookies)
    dot = re.compile(r'id="fb-LUM-01".*?</button>', re.S)
    assert "dot" in dot.search(await _get(client)).group(0)
    client.cookies.clear()
    assert (await client.put(base + "/notes", json={"read": [ids["two"]]}, headers=key)).status_code == 200
    client.cookies.update(cookies)
    html = await _get(client, note="LUM-01")
    assert "dot" not in dot.search(html).group(0)
    assert "Fixed &lt;b&gt;now&lt;/b&gt;" in html and html.index(">two<") < html.index(">one<")
    assert "<summary>" + "w" * 140 + "…" in await _get(client, note="LUM-02")


async def test_notes_are_read_by_the_editor_and_the_key_only(client, session, api_key):
    await _loaded(session)
    await _user(client, session, editor=True)
    await _note(client, "LUM-01", "private")
    client.headers.pop("X-API-Key", None)
    db = f"/api/factory/plans/{KEY}/materials/db"
    assert len((await client.get(db)).json()["notes"]) == 1
    await _user(client, session, editor=False)
    other = await client.get(db)
    assert other.status_code == 200 and "private" not in other.text and "notes" not in other.json()
    assert len(other.json()["options"]) == 544
    client.cookies.clear()
    assert len((await client.get(db, headers={"X-API-Key": api_key})).json()["notes"]) == 1


async def test_the_factory_key_reads_and_changes_the_materials_page_only(client, session, monkeypatch):
    key = "f" * 40
    monkeypatch.setattr(settings, "factory_api_key", key)
    await _loaded(session)
    await _user(client, session, editor=True)
    await _note(client, "LUM-01", "one")
    client.cookies.clear()
    client.headers["X-API-Key"] = key
    base = f"/api/factory/plans/{KEY}/materials"
    assert len((await client.get(base + "/list")).json()["items"]) == 288
    assert (await client.get(base + "/order")).status_code == 200
    (nid,) = (await client.get(base + "/db")).json()["notes"]
    assert (await client.put(base + "/notes", json={"read": [nid]})).status_code == 200
    assert (await client.put(f"{base}/notes/{nid}", json={"reply": "done"})).json()["reply"] == "done"

    # the page, and its edits, as the editor has them
    page = await client.get(URL)
    assert page.status_code == 200 and 'data-can-write="yes"' in page.text
    assert (await client.get(URL + ".csv")).status_code == 200
    before = await _docs(session, "options")
    await _post(client, {"act": "addopt", "code": "LUM-01"})
    (oid,) = set(await _docs(session, "options")) - set(before)
    await _post(client, {"act": "opt", "id": oid, "f": "price", "value": "12.5"})
    assert (await _docs(session, "options"))[oid]["price"] == 12.5
    await _post(client, {"act": "delopt", "id": oid})
    assert await _docs(session, "options") == before
    await _note(client, "LUM-02", "from the agent")
    assert "Factory agent" in {d["by"] for d in (await _docs(session, "notes")).values()}
    assert (await client.put(base + "/list", json={**_bundle()["list"], "source": "agent"})).status_code == 200
    assert await _docs(session, "options") == before

    shut = [
        ("DELETE", f"{base}/notes/{nid}"), ("POST", base + "/db"), ("GET", base + "/db/../../../costs"),
        ("GET", "/api/factory/costs"), ("PUT", "/api/factory/costs/default"), ("GET", "/api/projects"),
        ("GET", "/api/users"), ("GET", "/api/flats/lookup?q=1"), ("GET", "/mcp"), ("GET", "/flats/plans"),
        ("GET", f"/flats/plans/{KEY}"), ("GET", "/flats/lots"), ("GET", "/deals"), ("GET", "/settings"),
        ("POST", URL), ("DELETE", URL + "/ws"), ("GET", URL + "/ws/../../../../settings"),
    ]
    for method, path in shut:
        r = await client.request(method, path, json={} if method == "PUT" else None, follow_redirects=False)
        assert r.status_code in (303, 401, 403), (method, path, r.status_code)  # 303: to the sign-in page

    for bad in ("g" * 40, key[:-1], ""):
        assert (await client.get(base + "/list", headers={"X-API-Key": bad})).status_code == 401
        assert (await client.post(URL + "/ws", data={}, headers={"X-API-Key": bad})).status_code == 303
    for off in ("", "short"):  # no key, or one too short to be one, opens nothing
        monkeypatch.setattr(settings, "factory_api_key", off)
        assert (await client.get(base + "/list", headers={"X-API-Key": off})).status_code == 401


# --- the API -----------------------------------------------------------------------------------


async def test_publish_takes_the_api_key_and_a_sound_list(client, session, api_key):
    await _user(client, session, editor=True)
    lst = _bundle()["list"]
    r = await client.put(f"/api/factory/plans/{KEY}/materials/list", json=lst)
    assert r.status_code == 403  # a browser session, even the editor's, does not publish
    client.cookies.clear()
    client.headers["X-API-Key"] = api_key
    r = await client.put("/api/factory/plans/nosuch@1/materials/list", json=lst)
    assert r.status_code == 404
    r = await client.put(f"/api/factory/plans/{KEY}/materials/list", json={**lst, "units": 0})
    assert r.status_code == 422
    dup = {**lst, "items": lst["items"] + [lst["items"][0]]}
    r = await client.put(f"/api/factory/plans/{KEY}/materials/list", json=dup)
    assert r.status_code == 422 and "appears twice" in r.text
    r = await client.put(f"/api/factory/plans/{KEY}/materials/list", json={**lst, "source": "Factory-Sim abc123"})
    assert r.status_code == 200, r.text
    assert r.json()["items"] == 288 and r.json()["dormant"] == 41 and r.json()["site_lines"] == 152
    got = (await client.get(f"/api/factory/plans/{KEY}/materials/list")).json()
    assert got["source"] == "Factory-Sim abc123" and len(got["items"]) == 288
    # publishing again keeps Steph's documents
    await store.put_doc(session, KEY, "suppliers", "hd", {"name": "HD"})
    await session.commit()
    assert (await client.put(f"/api/factory/plans/{KEY}/materials/list", json=lst)).status_code == 200
    assert "hd" in (await client.get(f"/api/factory/plans/{KEY}/materials/db")).json()["suppliers"]


async def test_read_api_gives_the_documents_and_the_order(client, session, api_key):
    await _loaded(session)
    client.headers["X-API-Key"] = api_key
    db = (await client.get(f"/api/factory/plans/{KEY}/materials/db")).json()
    assert len(db["options"]) == 544 and len(db["suppliers"]) == 5 and db["settings"]["main"]["homes"] == 4
    order = (await client.get(f"/api/factory/plans/{KEY}/materials/order")).json()
    assert order["settings"] == {"mode": "cheapest", "homes": 4, "tol": 5}
    assert order["total"] == pytest.approx(266261.0804, abs=1e-6)
    assert order["priced"] == 212 and len(order["items"]) == 288
    eight = (await client.get(f"/api/factory/plans/{KEY}/materials/order", params={"homes": 8, "mode": "simple"})).json()
    assert eight["settings"]["homes"] == 8 and eight["total"] > order["total"]
    assert (await client.get(f"/api/factory/plans/{KEY}/materials/order", params={"mode": "x"})).status_code == 400
    assert (await client.get("/api/factory/plans/pod80x25@2/materials/order")).status_code == 404
    assert (await client.get("/api/factory/plans/bad key/materials/db")).status_code == 400


async def test_reading_the_api_needs_a_key_or_a_session(client, session):
    await _loaded(session)
    client.headers.pop("X-API-Key", None)
    r = await client.get(f"/api/factory/plans/{KEY}/materials/list")
    assert r.status_code == 401


# --- the import command and the editor check --------------------------------------------------


async def test_import_refuses_to_overwrite_without_replace(session):
    await _loaded(session)
    with pytest.raises(RuntimeError, match="already has"):
        await load(session, KEY, _bundle(), source="again")
    await session.rollback()
    got = await load(session, KEY, _bundle(), source="again", replace=True)
    await session.commit()
    assert got["items"] == 288 and got["db_options"] == 544
    n = len((await session.execute(select(FactoryMaterialDoc).where(FactoryMaterialDoc.design_key == KEY))).all())
    assert n == 544 + 5 + 1


async def test_read_frozen_reads_the_page_and_its_documents(tmp_path: Path):
    b = _bundle()
    html = "<script>\nconst DATA = " + json.dumps(b["list"]) + ";\nconst DAYS = [];\n</script>"
    (tmp_path / "materials-page-live.html").write_text(html, encoding="utf-8")
    for coll in ("options", "suppliers", "settings", "items"):
        (tmp_path / "materials" / coll).mkdir(parents=True)
    (tmp_path / "materials" / "options" / "abc.json").write_text(json.dumps({"code": "LUM-01"}), encoding="utf-8")
    (tmp_path / "materials" / "settings" / "main.json").write_text(json.dumps({"homes": 4}), encoding="utf-8")
    (tmp_path / "materials" / "items" / "custom_zz.json").write_text(json.dumps({"where": "site"}), encoding="utf-8")
    got = read_frozen(tmp_path)
    assert summary(got)["items"] == 288 and got["db"]["options"] == {"abc": {"code": "LUM-01"}}
    assert got["db"]["items"] == {"custom/zz": {"where": "site"}}


async def test_only_the_editor_account_edits(session, monkeypatch):
    _org, user = await seed_org(session)
    user.email = "  " + settings.factory_editor_email.upper() + " "
    user.email_verified = True
    user.is_active = True
    assert is_editor(user)
    user.email_verified = False
    assert not is_editor(user)
    user.email_verified = True
    user.is_active = False
    assert not is_editor(user)
    user.is_active = True
    user.email = "someone@example.com"
    assert not is_editor(user)
    assert not is_editor(None)
    monkeypatch.setattr(settings, "factory_editor_email", "someone@example.com")
    assert is_editor(user)
    monkeypatch.setattr(settings, "factory_editor_email", "")
    assert not is_editor(user)
