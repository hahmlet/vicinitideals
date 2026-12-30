"""Vacant lots checked again (FOLLOWUPS 550): the label says "not confirmed"
where nobody could tell, nearby land sales stand beside the county's value, a
parking lot is priced off them where they say more, and no colour moves.

Ruling 2026-12-27-vacant-means-no-economic-value."""

from __future__ import annotations

import csv
import gzip
import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from httpx import AsyncClient
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flats import FlatsLot, FlatsLotOccupancy, FlatsLotVacant
from scripts import flats_vacant_lots
from tests.api.test_ui_flats_lots import _login, _seed
from tests.api.test_ui_flats_price import A, B, C, _price, _refresh, _rows

pytestmark = pytest.mark.asyncio

ROOT = Path(__file__).resolve().parents[2]


def _table(html: str) -> str:
    return html.split('id="lot-table"', 1)[1]


async def _lot(session: AsyncSession, tlid: str) -> FlatsLot:
    return (await session.execute(select(FlatsLot).where(FlatsLot.tlid == tlid))).scalar_one()


async def _vacant(session: AsyncSession, run, tlid: str, status: str | None = "vacant", **extra) -> None:
    lot = await _lot(session, tlid)
    session.add(FlatsLotOccupancy(lot_id=lot.id, snapshot_id=run.snapshot_id, label="vacant"))
    if status:
        near = extra.pop("near", None)
        if near:
            extra.update(near_amount=near, near_low=near * 0.4, near_high=near * 3.5, near_count=8,
                         near_miles=0.6, near_as_of="2026-05")
        session.add(FlatsLotVacant(lot_id=lot.id, snapshot_id=run.snapshot_id, status=status,
                                   reason=extra.pop("reason", "records_agree"), checked_on=date(2026, 12, 27), **extra))
    await session.commit()


async def test_vacant_means_confirmed_and_an_unchecked_lot_says_so(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _vacant(session, run, A)
    await _vacant(session, run, B, None)
    await _vacant(session, run, C, "not_vacant", reason="permit")

    kept = {
        choice: set(_rows(_table((await client.get("/flats/lots", params={"occupancy": choice})).text)))
        for choice in ("vacant", "vacant_unconfirmed", "not_vacant")
    }
    assert kept == {"vacant": {A}, "vacant_unconfirmed": {B}, "not_vacant": {C}}
    # FOLLOWUPS 620: the lot report never calls C vacant beside "not vacant after all".
    built = (await client.get(f"/api/flats/lot/clackamas/{C}")).json()["occupancy"]
    assert (built["label"], built["short"]) == ("not_vacant", "Not vacant after all")
    assert built["words"] == built["vacancy"]["words"]
    assert (await client.get(f"/api/flats/lot/multnomah/{A}")).json()["occupancy"]["label"] == "vacant"

    report = (await client.get(f"/api/flats/lot/multnomah/{B}")).json()
    assert report["occupancy"]["vacancy"]["status"] == "vacant_unconfirmed"
    assert report["occupancy"]["vacancy"]["reason"] == "not_checked"
    page = await client.get(f"/flats/lots/multnomah/{B}")
    block = page.text.split('id="lot-occupancy"', 1)[1]
    assert "Vacant, not confirmed" in block and "not checked against newer records yet" in block


async def test_the_nearby_figure_stands_beside_the_county_s_and_filters(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _price(session, A, {"total_value": 600_000})
    await _price(session, B, {"total_value": 100_000})
    await _refresh(session)
    before = {t: (await client.get(f"/api/flats/lot/multnomah/{t}")).json() for t in (A, B)}
    await _vacant(session, run, A, near=640_000, agrees=True)
    await _vacant(session, run, B, near=300_000, agrees=False)

    backed = await client.get("/flats/lots?nearby=1")
    assert set(_rows(_table(backed.text))) == {A}
    assert "nearby=1&colour=green" in backed.text  # the colour buttons keep the filter
    assert "checked" in backed.text.split('id="nearby-filter"', 1)[1][:40]

    page = (await client.get(f"/flats/lots/multnomah/{A}")).text
    block = page.split('id="lot-nearby"', 1)[1].split('id="lot-occupancy"', 1)[0]
    assert "$640,000" in block and "$256,000" in block and "$2,240,000" in block
    assert "8 lots sold" in block and "2026-05" in block and "agrees with the county" in block
    other = (await client.get(f"/flats/lots/multnomah/{B}")).text.split('id="lot-nearby"', 1)[1]
    assert "check the asking price" in other and "price doubtful" not in other.split("</div>", 1)[0]

    # The county's value stays the figure, and no colour moves.
    for tlid in (A, B):
        after = (await client.get(f"/api/flats/lot/multnomah/{tlid}")).json()
        assert after["price"]["per_home"] == before[tlid]["price"]["per_home"]
        assert after["price"]["asking"] is None
        for key in ("colour", "verdict", "designs"):
            assert after[key] == before[tlid][key]


async def test_a_parking_lot_is_priced_off_nearby_sales_in_the_label_the_filter_and_the_sort(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    run = await _seed(session)
    await _price(session, A, {"total_value": 600_000})  # $150,000 a home
    await _price(session, B, {"total_value": 40_000})  # the county: $10,000 a home
    await _refresh(session)
    await _vacant(session, run, B, near=800_000, agrees=False, parking=True, next_door=True)

    rows = _table((await client.get("/flats/lots")).text)
    row = rows.split(B, 1)[0].rsplit("<tr", 1)[1] + rows.split(B, 1)[1].split("</tr>", 1)[0]
    assert "$200,000" in row and "Nearby land sales" in row and "price doubtful" in row
    assert "used by the building next door" in row and "parking lot" in row
    capped = await client.get("/flats/lots?ppu=1&ppu_max=150000")
    assert B not in _table(capped.text) and A in _table(capped.text)
    cheapest = _table((await client.get("/flats/lots?sort=ppu")).text)
    assert cheapest.index(A) < cheapest.index(B)


async def test_a_parking_lot_keeps_the_county_s_value_where_that_is_the_higher(
    client: AsyncClient, session: AsyncSession
):
    """FOLLOWUPS 620: 2830 NE 111th, a church car park the county values at $384,500."""
    await _login(client, session)
    run = await _seed(session)
    await _price(session, B, {"total_value": 384_500})
    await _refresh(session)
    await _vacant(session, run, B, near=219_132, agrees=True, parking=True)

    row = _table((await client.get("/flats/lots")).text).split(B, 1)[1].split("</tr>", 1)[0]
    assert "$96,125" in row and "County real market value" in row
    assert B not in _table((await client.get("/flats/lots?ppu=1&ppu_max=96000")).text)
    page = (await client.get(f"/flats/lots/multnomah/{B}")).text
    assert "$219,132" in page.split('id="lot-nearby"', 1)[1]  # still beside it


async def test_a_parking_lot_with_too_few_sales_nearby_is_doubtful(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    run = await _seed(session)
    await _price(session, B, {"total_value": 40_000})
    await _refresh(session)
    await _vacant(session, run, B, parking=True)

    page = (await client.get(f"/flats/lots/multnomah/{B}")).text
    assert "price doubtful" in page.split('id="lot-nearby"', 1)[1].split("</div>", 1)[0]
    assert "$10,000" in page.split('id="lot-price"', 1)[1]


async def test_the_load_writes_one_row_per_vacant_lot_and_can_be_run_again(
    tmp_path: Path, session: AsyncSession, _test_db_url: str
):
    run = await _seed(session)
    await _price(session, A, {"total_value": 600_000})
    await _refresh(session)
    for tlid in (A, B):
        await _vacant(session, run, tlid, None)
    lot = await _lot(session, A)
    x, y = (
        await session.execute(select(FlatsLot.geom.ST_Centroid().ST_X(), FlatsLot.geom.ST_Centroid().ST_Y())
                              .where(FlatsLot.id == lot.id))
    ).one()
    evidence = ["county", "tlid", "roll_building", "prop_code"]
    with gzip.open(tmp_path / flats_vacant_lots.EVIDENCE_FILE, "wt", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([evidence, ["multnomah", A, "0", "100"]])
    with (tmp_path / flats_vacant_lots.PHOTO_FILE).open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerow(["county", "tlid", "reading", "next_door"])
    with (tmp_path / flats_vacant_lots.SALES_FILE).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["county", "tlid", "x", "y", "area_sqft", "price", "ym", "zone_class"])
        w.writerows([["multnomah", f"S{i}", x + i, y, float(lot.area_sqft), 610_000, 202605, 0] for i in range(6)])

    dry = await flats_vacant_lots.load(
        _test_db_url, snapshot_id=run.snapshot_id, data_dir=tmp_path, dry_run=True
    )
    assert dry["lots"] == 2 and "written" not in dry
    assert (await session.execute(select(FlatsLotVacant.lot_id))).all() == []
    await session.commit()

    for removed in (0, 2):
        report = await flats_vacant_lots.load(_test_db_url, snapshot_id=run.snapshot_id, data_dir=tmp_path)
        assert report["written"] == 2 and report["removed"] == removed
    rows = {r.lot_id: r for r in (await session.execute(select(FlatsLotVacant))).scalars()}
    a, b = rows[lot.id], rows[(await _lot(session, B)).id]
    assert (a.status, a.near_amount, a.near_count, a.near_as_of) == ("vacant", Decimal("610000.00"), 6, "2026-05")
    assert a.agrees is True and a.near_low < a.near_amount < a.near_high
    assert (b.status, b.reason) == ("vacant_unconfirmed", "not_checked")


async def test_the_migration_goes_down_and_up_to_what_the_model_says(session: AsyncSession):
    path = next((ROOT / "alembic" / "versions").glob("0172_*.py"))
    spec = importlib.util.spec_from_file_location("m0172", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def shape(sync) -> dict[str, tuple[str, bool]]:
        found = inspect(sync)
        if not found.has_table("lot_vacant", schema="flats"):
            return {}
        assert [i["name"] for i in found.get_indexes("lot_vacant", schema="flats")] == [module.INDEX]
        return {c["name"]: (str(c["type"]), c["nullable"]) for c in found.get_columns("lot_vacant", schema="flats")}

    def down_and_up(sync) -> None:
        before = shape(sync)
        with Operations.context(MigrationContext.configure(sync)):
            module.downgrade()
            assert shape(sync) == {}
            module.upgrade()
        assert before and shape(sync) == before

    connection = await session.connection()
    await connection.run_sync(down_and_up)
    await session.rollback()


async def test_the_recent_sale_columns_go_down_and_up_to_what_the_model_says(session: AsyncSession):
    path = next((ROOT / "alembic" / "versions").glob("0175_*.py"))
    spec = importlib.util.spec_from_file_location("m0175", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def shape(sync) -> dict[str, tuple[str, bool]]:
        return {
            c["name"]: (str(c["type"]), c["nullable"]) for c in inspect(sync).get_columns("lot_prices", schema="flats")
        }

    def down_and_up(sync) -> None:
        before = shape(sync)
        with Operations.context(MigrationContext.configure(sync)):
            module.downgrade()
            assert set(before) - set(shape(sync)) == {"recent_sale", "recent_sale_month", "recent_sale_lots"}
            module.upgrade()
        assert shape(sync) == before

    connection = await session.connection()
    await connection.run_sync(down_and_up)
    await session.rollback()
