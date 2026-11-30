"""The Factory tab under FLATS (Factory-Sim, DECISIONS O-pages): running costs, what-ifs, publish API.

The frozen Running Costs page's inputs (tests/fixtures/factory) are published under the default
key; the tab then shows the plan in force with the old page's figures, and every what-if the old
page allowed works through the HTMX workspace without writing anything. Publishing takes the API
key and refuses inputs whose sums disagree with the calculator's totals.
"""

from __future__ import annotations

import copy
import html
import json
import re
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.factory import costs as rc
from app.factory import costs_store
from scripts.factory_costs_import import read_page
from tests.conftest import seed_org, set_client_auth

pytestmark = pytest.mark.asyncio

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "factory"
INPUTS = FIX / "running-costs-inputs.json"
LIVE = FIX / "running-costs-page-live.html"
URL = "/flats/factory"
WS = URL + "/ws"
HX = {"HX-Request": "true"}


def _data() -> dict:
    return json.loads(INPUTS.read_text(encoding="utf-8"))


async def _user(client: AsyncClient, session: AsyncSession, *, editor: bool = False):
    _org, user = await seed_org(session)
    user.email = settings.factory_editor_email if editor else f"someone-{user.id.hex[:6]}@example.com"
    user.email_verified = True
    await session.commit()
    set_client_auth(client, user.id)
    return user


async def _published(session: AsyncSession, data: dict | None = None, key: str = "default") -> dict:
    data = data or _data()
    await costs_store.publish_inputs(session, key, data, "test inputs")
    await session.commit()
    return data


def _form(page: str) -> dict[str, str]:
    """The hidden what-if state a page or swap hands back."""
    out = {}
    for name in ("inputs", "state", "view", "added"):
        m = re.search(rf'<input type="hidden" name="{name}" value="([^"]*)"', page)
        assert m, name
        out[name] = html.unescape(m.group(1))
    m = re.search(r'<select id="add-grade" name="add_grade">(.*?)</select>', page, re.S)
    sel = re.search(r'<option value="([^"]+)" selected', m.group(1)) if m else None
    out["add_grade"] = sel.group(1) if sel else "assembler"
    return out


async def _post(client: AsyncClient, page: str, **data) -> str:
    r = await client.post(WS, data={**_form(page), **{k: str(v) for k, v in data.items()}}, headers=HX)
    assert r.status_code == 200, r.text[:300]
    assert r.text.lstrip().startswith('<div id="rc-ws"')
    return r.text


def _state(page: str) -> dict:
    return json.loads(_form(page)["state"])


def _chips(page: str) -> list[str]:
    return [html.unescape(c) for c in re.findall(r'<span class="chip">([^<]*)</span>', page)]


def _year(page: str) -> str:
    return re.search(r'id="total-year">([^<]*)<', page).group(1)


# --- the tab ---------------------------------------------------------------------------------


async def test_nothing_published_shows_nothing(client, session):
    await _user(client, session)
    r = await client.get(URL)
    assert r.status_code == 200
    assert 'id="rc-none"' in r.text and 'id="rc-ws"' not in r.text
    assert 'id="nav-flats-factory"' in r.text


async def test_the_tab_shows_the_plan_in_force(client, session):
    await _user(client, session)
    data = await _published(session)
    r = await client.get(URL)
    assert r.status_code == 200
    page = r.text
    assert 'id="rc-ws"' in page and 'id="selfcheck"' not in page
    assert re.search(r'id="nav-flats-factory" class="nav-item active"', page)
    plan = rc.all_cases(data, rc.plan_state(data))
    likely = plan["cases"]["likely"]
    assert _year(page) == rc.usd(likely["totals"]["year"]) == "$875,484"
    assert "This is the plan in force: nothing changed on this page." in page
    assert "Fair range a year: " + rc.usd(plan["range"]["low"]) + " to " + rc.usd(plan["range"]["high"]) in html.unescape(page)
    assert "9 on the payroll" in page
    assert 'id="case-likely" aria-pressed="true"' in page
    # every person on the plan, both staff, every machine and every group of lines
    for p in data["plan"]["people"]:
        assert f'<span class="name">{p["name"]}</span>' in page
    assert "Plant manager" in page and "Swing person" in page
    for m in data["machines"]:
        assert html.escape(m["label"], quote=False) in page
    assert page.count('<tr class="group">') == 6 + 1 + 2  # 6 groups + total, 2 forklift sets
    assert "Inputs published" in page and "test inputs" in page


async def test_a_wrong_calculator_total_shows_the_warning(client, session):
    await _user(client, session)
    data = _data()
    data["check"]["year"]["low"] += 5
    await _published(session, data)
    page = (await client.get(URL)).text
    assert 'id="selfcheck"' in page and "(low case)" in page


async def test_what_ifs_change_the_figures_and_save_nothing(client, session):
    await _user(client, session)  # not the editor: what-ifs need no saved state
    data = await _published(session)
    before = copy.deepcopy((await costs_store.get_inputs(session, "default")).data)
    page = (await client.get(URL)).text

    page = await _post(client, page, act="case", case="high")
    assert 'id="case-high" aria-pressed="true"' in page and "View: high" in page
    assert _year(page) == rc.usd(rc.running_costs(data, rc.plan_state(data), "high")["totals"]["year"])

    page = await _post(client, page, act="case", case="likely")
    page = await _post(client, page, act="remove", i=0)
    assert "Removed W1" in _chips(page)
    page = await _post(client, page, add_grade="qc", act="add")
    assert "Added New 1, quality checker" in _chips(page)
    assert _form(page)["added"] == "1" and _form(page)["add_grade"] == "qc"
    page = await _post(client, page, act="person", i=0, field="grade", value="loader")
    assert "E1 now loader, forklift" in _chips(page)
    page = await _post(client, page, act="person", i=0, field="extra", value="1.5")
    assert "E1 extra $1.50 an hour" in _chips(page)
    page = await _post(client, page, act="person", i=1, field="lead")  # unticked: no value
    assert "Q1 no longer lead" in _chips(page)
    page = await _post(client, page, act="staff", key="swing")
    assert "No swing person" in _chips(page)
    assert "Plant manager pay" in page  # one staff member left: the line takes their title
    page = await _post(client, page, act="switch", key="van")
    assert "The van left out" in _chips(page)
    page = await _post(client, page, act="fork_fuel", value="propane")
    page = await _post(client, page, act="fork_count", by="1")
    page = await _post(client, page, act="fork_hours", value="20")
    assert {"Forklift propane", "Forklifts 1 to 2", "Forklift 20 hours a week"} <= set(_chips(page))
    page = await _post(client, page, act="machine_hours", key="component_saw", value="12.5")
    st = _state(page)
    assert st["machines"]["component_saw"]["hours"] == 12.5
    assert st["machines"]["saw_dust_collector"]["hours"] == 12.5  # the collector runs with its saw
    assert "Component saw 12.5 hours a week" in _chips(page)
    assert not any(c.startswith("Dust collector, component saw") for c in _chips(page))
    page = await _post(client, page, act="count", key="gantry", by="-1")
    assert "Gantries 2 to 1" in _chips(page)
    page = await _post(client, page, act="pods_chip", n=22)
    assert "Pods a week 1 to 0.92" in _chips(page)
    page = await _post(client, page, act="pods", value="0.01")  # floored at 0.1, as on the old page
    assert _state(page)["pods"] == 0.1

    # the page's figures are the sums for the state it now carries
    st = _state(page)
    assert _year(page) == rc.usd(rc.running_costs(data, st, "likely")["totals"]["year"])
    assert st["forklift"] == {"count": 2, "fuel": "propane", "hours": 20}
    assert st["staff"] == {"plant_manager": True, "swing": False}

    page = await _post(client, page, act="reset")
    assert "This is the plan in force" in page and _state(page) == data["plan"]
    assert _form(page)["added"] == "0"

    session.expire_all()
    assert (await costs_store.get_inputs(session, "default")).data == before


async def test_bad_numbers_are_ignored_and_a_bad_state_falls_back_to_the_plan(client, session):
    await _user(client, session)
    data = await _published(session)
    page = (await client.get(URL)).text
    page = await _post(client, page, act="fork_hours", value="abc")
    assert _state(page) == data["plan"]
    page = await _post(client, page, act="fork_hours", value="-4")
    assert _state(page)["forklift"]["hours"] == 0
    page = await _post(client, page, act="person", i=99, field="grade", value="qc")
    page = await _post(client, page, act="person", i=0, field="grade", value="nosuch")
    assert _state(page)["people"][0]["grade"] == data["plan"]["people"][0]["grade"]
    r = await client.post(WS, data={"inputs": "default", "state": "{not json", "view": "low", "act": "case", "case": "high"}, headers=HX)
    assert r.status_code == 200 and 'id="case-high" aria-pressed="true"' in r.text
    assert _state(r.text) == data["plan"]
    r = await client.post(WS, data={"inputs": "nosuch", "act": "reset"}, headers=HX)
    assert r.status_code == 404


async def test_other_keys_are_listed_and_shown(client, session):
    await _user(client, session)
    data = await _published(session)
    other = copy.deepcopy(data)
    await _published(session, other, key="two-crews")
    page = (await client.get(URL)).text
    assert 'href="/flats/factory?key=two-crews"' in page
    page = (await client.get(URL, params={"key": "two-crews"})).text
    assert 'name="inputs" value="two-crews"' in page and "two-crews" in page
    assert 'id="rc-none"' in (await client.get(URL, params={"key": "nothing-here"})).text


# --- the API -----------------------------------------------------------------------------------


async def test_publish_takes_the_api_key_and_sound_inputs(client, session, api_key):
    await _user(client, session, editor=True)
    data = _data()
    r = await client.put("/api/factory/costs/default", json=data)
    assert r.status_code == 403  # a browser session, even the editor's, does not publish
    client.cookies.clear()
    client.headers["X-API-Key"] = api_key
    assert (await client.put("/api/factory/costs/Bad Key", json=data)).status_code == 400
    r = await client.put("/api/factory/costs/default", json={k: v for k, v in data.items() if k != "check"})
    assert r.status_code == 422 and "check is missing" in r.text
    bent = copy.deepcopy(data)
    bent["cases"]["likely"]["trash_year"] += 100
    r = await client.put("/api/factory/costs/default", json=bent)
    assert r.status_code == 422 and "disagree with the calculator" in r.text and "likely" in r.text
    gone = copy.deepcopy(data)
    gone["plan"]["machines"].pop("gantry")
    assert (await client.put("/api/factory/costs/default", json=gone)).status_code == 422
    r = await client.put("/api/factory/costs/default", json={**data, "source": "Factory-Sim abc123"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["people"] == 7 and got["machines"] == 8
    assert got["year"]["likely"] == pytest.approx(data["check"]["year"]["likely"], abs=1e-6)
    read = (await client.get("/api/factory/costs/default")).json()
    assert read["source"] == "Factory-Sim abc123" and read["data"] == data and read["published_at"]
    keys = (await client.get("/api/factory/costs")).json()["keys"]
    assert [k["key"] for k in keys] == ["default"]
    totals = (await client.get("/api/factory/costs/default/totals")).json()
    assert totals["agrees_with_calculator"] is True
    assert totals["range"]["low"] == pytest.approx(data["check"]["range"]["low"], abs=1e-6)
    for c in rc.CASES:
        assert totals["cases"][c]["totals"]["year"] == pytest.approx(data["check"]["year"][c], abs=1e-6)
    assert (await client.get("/api/factory/costs/other")).status_code == 404
    assert (await client.get("/api/factory/costs/other/totals")).status_code == 404


async def test_reading_the_costs_api_needs_a_key_or_a_session(client, session):
    await _published(session)
    client.headers.pop("X-API-Key", None)
    assert (await client.get("/api/factory/costs/default")).status_code == 401


async def test_the_import_reads_the_frozen_page():
    assert read_page(LIVE) == _data()
    assert costs_store.check_inputs(_data()) == []
