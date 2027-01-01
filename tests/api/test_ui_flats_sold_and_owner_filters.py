"""Two filters on the Lots page that Steph approved on 2026-12-31, and no colour or
price they move: lots that sold lately for less than the price shown (FOLLOWUPS 652),
and churches, nonprofits and public owners left out (FOLLOWUPS 620)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flats import FlatsLotBest, FlatsLotOwner, FlatsLotPrice
from scripts import flats_owner_types as job
from tests.api.test_ui_flats_lot_best_table import _fill
from tests.api.test_ui_flats_lots import _login, _seed
from tests.api.test_ui_flats_price import A, B, C, _price, _refresh, _rows
from tests.api.test_ui_flats_vacant import _lot, _table

pytestmark = pytest.mark.asyncio

THIS_MONTH = f"{date.today():%Y-%m}"


async def _kept(client: AsyncClient, **params) -> set[str]:
    return set(_rows(_table((await client.get("/flats/lots", params=params)).text)))


async def _sold(session: AsyncSession, tlid: str, amount: int, month: str = THIS_MONTH, lots: int = 1) -> None:
    row = (
        await session.execute(select(FlatsLotPrice).where(FlatsLotPrice.lot_id == (await _lot(session, tlid)).id))
    ).scalar_one()
    row.recent_sale, row.recent_sale_month, row.recent_sale_lots = amount, month, lots
    await session.commit()


@pytest.fixture(params=[False, True], ids=["grouped", "stored"])
def stored(request) -> bool:
    """Whether the run's best colours are stored, as on the live site, or worked out."""
    return request.param


async def _priced(session: AsyncSession, stored: bool, a: int = 600_000, b: int = 500_000):
    run = await _seed(session)
    await _price(session, A, {"total_value": a})
    await _price(session, B, {"total_value": b})
    await _refresh(session)
    await session.commit()
    if stored:
        await _fill(session, run.id)
        assert (await session.execute(select(FlatsLotBest.lot_id))).first() is not None
    return run


async def test_sold_lately_keeps_lots_shown_over_the_line_that_sold_at_or_under_it(
    client: AsyncClient, session: AsyncSession, stored: bool
):
    await _login(client, session)
    await _priced(session, stored)
    assert await _kept(client, soldlow="1") == set()  # no sale at all
    await _sold(session, A, 400_000)  # exactly $100,000 a home
    await _sold(session, B, 400_001)
    assert await _kept(client, soldlow="1") == {A}
    assert await _kept(client) == {A, B, C}
    # The price itself did not move, and neither did the price filter.
    before = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()
    assert before["price"]["per_home"] == 150_000 and before["price"]["amount"] == 600_000
    assert A not in await _kept(client, ppu="1")
    page = (await client.get("/flats/lots", params={"soldlow": "1", "ppu": "1"})).text
    assert _rows(_table(page)) == [] and 'id="sold-low-and-price"' in page
    # It goes with the colour buttons, the sort and a chosen design.
    assert await _kept(client, soldlow="1", colour="green") == {A}
    assert await _kept(client, soldlow="1", colour="red") == set()
    assert await _kept(client, soldlow="1", sort="ppu") == {A}
    assert await _kept(client, soldlow="1", design="pod56x36@2") == {A}
    page = (await client.get("/flats/lots", params={"soldlow": "1"})).text
    assert "soldlow=1" in page.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0]


async def test_a_lot_already_cheap_a_slip_and_an_unknown_price_are_left_out(
    client: AsyncClient, session: AsyncSession, stored: bool
):
    await _login(client, session)
    await _priced(session, stored, b=400_000)
    await _sold(session, B, 300_000)  # shown at $100,000 a home: the price filter has it already
    await _sold(session, A, 200_000, month="2099-05")  # a date typed wrong
    assert await _kept(client, soldlow="1") == set()
    assert 'class="ppu-sold-lower"' not in _table((await client.get("/flats/lots", params={"q": A})).text)
    await _sold(session, A, 200_000)
    assert await _kept(client, soldlow="1") == {A}
    row = (
        await session.execute(select(FlatsLotPrice).where(FlatsLotPrice.lot_id == (await _lot(session, A)).id))
    ).scalar_one()
    row.unknown_why = "partial"
    await session.commit()
    assert await _kept(client, soldlow="1") == set()


async def test_the_list_and_the_lot_page_say_when_it_sold_and_for_how_much(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _priced(session, True)
    await _sold(session, A, 200_000, month="2026-09", lots=2)
    await _sold(session, B, 900_000)  # dearer than the county: it is the price, and no news
    rows = _table((await client.get("/flats/lots", params={"q": "MATCHES NOTHING"})).text)
    assert "sold for less" not in rows
    rows = _table((await client.get("/flats/lots")).text)
    said = rows.split(A, 1)[1].split("</tr>", 1)[0]
    assert "sold for less in September 2026: $200,000, $50,000 a home (its share of one sale of 2 lots)" in said
    assert "sold for less" not in rows.split(B, 1)[1].split("</tr>", 1)[0]
    page = (await client.get(f"/flats/lots/multnomah/{A}")).text
    said = page.split('id="lot-price-sold-lower"', 1)[1].split("</div>", 1)[0]
    assert "It sold for $200,000 (its share of one sale of 2 lots) in September 2026, about $50,000 a home" in said
    assert "We still use the higher price" in said
    assert "lot-price-sold-lower" not in (await client.get(f"/flats/lots/multnomah/{B}")).text


async def _own(session: AsyncSession, run, tlid: str, kind: str) -> None:
    session.add(FlatsLotOwner(lot_id=(await _lot(session, tlid)).id, snapshot_id=run.snapshot_id, kind=kind))
    await session.commit()


async def test_the_owner_filter_leaves_out_what_is_known_and_keeps_the_rest(
    client: AsyncClient, session: AsyncSession, stored: bool
):
    await _login(client, session)
    run = await _priced(session, stored)
    page = (await client.get("/flats/lots", params={"skipowners": "1"})).text
    assert set(_rows(_table(page))) == {A, B, C} and 'id="owners-not-read"' in page
    colour = (await client.get(f"/api/flats/lot/multnomah/{A}")).json()["colour"]
    await _own(session, run, A, "church")
    await _own(session, run, C, "public")

    page = (await client.get("/flats/lots", params={"skipowners": "1"})).text
    assert set(_rows(_table(page))) == {B} and 'id="owners-not-read"' not in page
    assert "skipowners=1" in page.split('id="lot-counts"', 1)[1].split('id="lot-table"', 1)[0]
    assert await _kept(client) == {A, B, C}
    assert await _kept(client, skipowners="1", design="pod56x36@2") == {B}
    # With the other one: a church's lot that sold low goes too.
    await _sold(session, A, 200_000)
    assert await _kept(client, soldlow="1") == {A}
    assert await _kept(client, soldlow="1", skipowners="1") == set()
    # A note on the lot's own page, the type only; its colour stands.
    said = (await client.get(f"/flats/lots/multnomah/{A}")).text.split('id="lot-owner-type"', 1)[1].split("</div>", 1)[0]
    assert "records show a church or other religious organization owns this lot" in said
    assert "lot-owner-type" not in (await client.get(f"/flats/lots/multnomah/{B}")).text
    assert (await client.get(f"/api/flats/lot/multnomah/{A}")).json()["colour"] == colour


async def test_the_load_writes_a_type_a_lot_and_can_be_run_again(
    tmp_path: Path, session: AsyncSession, _test_db_url: str
):
    run = await _seed(session)
    ids = {t: (await _lot(session, t)).id for t in (A, B, C)}
    path = tmp_path / "owners.csv"
    job.write({("multnomah", A): "church", ("clackamas", C): "public", ("multnomah", "9N9E99AA  -00001"): "public"}, path)
    tried = await job.load(_test_db_url, snapshot_id=run.snapshot_id, path=path, dry_run=True)
    assert (tried["listed"], tried["written"]) == (3, 2)
    assert (await session.execute(select(FlatsLotOwner))).all() == []
    for removed in (0, 2):
        done = await job.load(_test_db_url, snapshot_id=run.snapshot_id, path=path)
        assert (done["written"], done["removed"]) == (2, removed)
    rows = (await session.execute(select(FlatsLotOwner.lot_id, FlatsLotOwner.kind))).all()
    assert {(r.lot_id, r.kind) for r in rows} == {(ids[A], "church"), (ids[C], "public")}
    path.write_text("county,tlid,type\nmultnomah,x,JANE DOE\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="does not name"):
        await job.load(_test_db_url, snapshot_id=run.snapshot_id, path=path)
