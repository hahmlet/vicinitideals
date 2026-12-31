"""A second building shown to fit beside the first (FOLLOWUPS 561): the price per
home is over both buildings' homes, only while the lot is GREEN, unmarked and the
size it was; the page says what was shown; and no colour moves."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from httpx import AsyncClient
from sqlalchemy import inspect, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.flats import FlatsLot, FlatsLotHomes, FlatsLotMark, FlatsLotPrice, FlatsLotResult, FlatsLotVacant
from app.services import flats_price
from flats.score import price as price_calc
from scripts import flats_second_buildings as loader
from tests.api.test_ui_flats_lots import _login, _seed
from tests.api.test_ui_flats_price import A, B, C, _price, _priced, _refresh, _rows
from tests.conftest import seed_org

pytestmark = pytest.mark.asyncio

ROOT = Path(__file__).resolve().parents[2]
PAGE = "/flats/lots/multnomah/1S2E08BA%20%20-09500"
REPORT = "/api/flats/lot/multnomah/1S2E08BA%20%20-09500"


async def _lot(session: AsyncSession, tlid: str) -> FlatsLot:
    return (await session.execute(select(FlatsLot).where(FlatsLot.tlid == tlid))).scalar_one()


async def _proven(session: AsyncSession, tlid: str, homes: int = 8, **extra) -> None:
    lot = await _lot(session, tlid)
    session.add(FlatsLotHomes(lot_id=lot.id, snapshot_id=lot.snapshot_id, homes=homes,
                              area_sqft=extra.pop("area_sqft", lot.area_sqft), **extra))
    await session.commit()


async def _colours(client: AsyncClient) -> dict[str, tuple[str, str]]:
    out = {}
    text = (await client.get("/flats/lots")).text
    for tlid in (A, B, C):
        row = text.split(tlid, 1)[1].split("ppu-cell", 1)[0]
        out[tlid] = row.split('col-right', 1)[1].split("</tr>", 1)[0]
    return out


async def test_eight_homes_shown_to_fit_halve_the_price_and_move_no_colour(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    before = await _colours(client)
    results = {(r.run_id, r.lot_id, r.design_key): (r.tier, json.dumps(r.checks, sort_keys=True))
               for r in (await session.execute(select(FlatsLotResult))).scalars()}
    for tlid in (A, B, C):
        await _proven(session, tlid)

    assert await _colours(client) == before
    session.expire_all()
    assert results == {(r.run_id, r.lot_id, r.design_key): (r.tier, json.dumps(r.checks, sort_keys=True))
                       for r in (await session.execute(select(FlatsLotResult))).scalars()}
    text = (await client.get("/flats/lots")).text
    row = {t: text.split(t, 1)[1].split("</tr>", 1)[0] for t in (A, B)}
    assert "$75,000" in row[A] and "best estimate, over the 8 homes shown to fit" in row[A]
    # B is yellow: nothing is shown to fit there, so it stays at four.
    assert "$25,000" in row[B] and "if 4 homes work here" in row[B]
    # The filter and the sort use the same price; C, with nothing on file, is left out (636).
    assert set(_rows((await client.get("/flats/lots?ppu=1&ppu_max=75000")).text)) == {A, B}
    assert set(_rows((await client.get("/flats/lots?ppu=1&ppu_max=74999")).text)) == {B}

    page = (await client.get(PAGE)).text.split('id="lot-price"', 1)[1]
    assert "Two buildings of four were placed here together" in page
    assert "Only one building has been tried here" not in page and "fire truck" not in page
    price = (await client.get(REPORT)).json()["price"]
    assert price["homes"] == price["second_building"]["homes"] == 8 and round(price["per_home"]) == 75_000


async def test_the_answer_falls_back_to_four_when_the_lot_changes(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    await _proven(session, A)
    lot = await _lot(session, A)

    async def homes() -> tuple[int, bool]:
        """On the lot page, and whether the Lots filter prices it over eight."""
        listed = A in (await client.get("/flats/lots?ppu=1&ppu_max=75000")).text
        return (await client.get(REPORT)).json()["price"]["homes"], listed

    assert await homes() == (8, True)
    mark = FlatsLotMark(lot_id=lot.id, kind="trees", note="Big oak", created_by=(await seed_org(session))[1].id)
    session.add(mark)
    await session.commit()
    assert await homes() == (4, False)
    await session.delete(mark)
    lot.area_sqft = 14_500
    await session.commit()
    await _refresh(session)
    await session.commit()
    assert await homes() == (4, False)


async def test_the_page_says_why_eight_do_not_fit_and_when_a_truck_uses_the_drive(
    client: AsyncClient, session: AsyncSession
):
    await _login(client, session)
    await _seed(session)
    await _priced(session)

    async def words() -> str:
        text = (await client.get(PAGE)).text
        return text.split('id="lot-second-building">', 1)[1].split("</span>", 1)[0]

    assert await words() == "Only one building has been tried here, however big the lot is."
    await _proven(session, A, 4, why="second_building", detail="behind: fit_ft short by 10.0")
    assert await words() == (
        "A second building was tried here and not shown to fit: no room for a second building with its parking."
    )
    row = (await session.execute(select(FlatsLotHomes))).scalar_one()
    row.why = "noise_overlay"
    await session.commit()
    assert (await words()).startswith("A second building was not tried here: ")
    row.homes, row.why, row.measured = 8, None, {"fire_truck_on_drive": True}
    await session.commit()
    assert "A fire truck would have to pull into the lot" in await words()


async def test_the_theoretical_maximum_shows_only_above_the_homes_shown(client: AsyncClient, session: AsyncSession):
    await _login(client, session)
    await _seed(session)
    await _priced(session)
    lot = await _lot(session, A)
    lot.zone, lot.area_sqft = "RM2", 15_195
    await session.commit()
    await _refresh(session)
    await session.commit()
    most = (await client.get(REPORT)).json()["price"]["maximum"]["homes"]
    assert most > 4
    await _proven(session, A)
    assert (await client.get(REPORT)).json()["price"]["maximum"] == (None if most <= 8 else pytest.approx(most))


async def test_sql_and_python_agree_on_a_proven_second_building(session: AsyncSession):
    await _seed(session)
    await _price(session, A, {"total_value": 360_000})
    await _refresh(session)
    lot, cfg = await _lot(session, A), price_calc.settings()
    row = FlatsLotHomes(lot_id=lot.id, snapshot_id=lot.snapshot_id, homes=8, area_sqft=lot.area_sqft)
    session.add(row)
    for homes, area in ((8, lot.area_sqft), (4, lot.area_sqft), (8, 9_999), (8, None)):
        row.homes, row.area_sqft = homes, area
        await session.flush()
        for rank in range(4):
            column = flats_price.homes_column(cfg, literal(rank))
            sql = (await session.execute(
                select(column, flats_price.per_home_column(column)).select_from(FlatsLotPrice)
                .outerjoin(FlatsLotHomes, FlatsLotHomes.lot_id == FlatsLotPrice.lot_id)
                .outerjoin(FlatsLotVacant, FlatsLotVacant.lot_id == FlatsLotPrice.lot_id)
                .where(FlatsLotPrice.lot_id == lot.id)
            )).one()
            want = price_calc.price_per_home(
                lot.area_sqft, lot.facts, cfg, placed=rank <= 1,
                proven=flats_price.proven_homes(row, lot.area_sqft, green=rank == 0),
            )
            assert (sql[0], Decimal(sql[1])) == (want.homes, want.per_home), (homes, area, rank)
            assert want.homes == (8 if homes == 8 and area == lot.area_sqft and rank == 0 else 4)
    await session.rollback()


def _found(lot: FlatsLot, **change) -> dict:
    ring = '{"building":[[0,0],[80,0],[80,25],[0,25],[0,0]]}'
    return {"TLID": lot.tlid, "zone": lot.zone, "homes": 8, "why": None, "detail": None, "how": "one car park for both",
            "first_drawing": ring, "second_drawing": ring, "measured": json.dumps({"lot_sqft": float(lot.area_sqft)}),
            **change}


async def test_the_loader_checks_the_file_and_replaces_only_its_own_rows(session: AsyncSession, _test_db_url, tmp_path):
    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq

    await _seed(session)
    a, b = await _lot(session, A), await _lot(session, B)
    snapshot = a.snapshot_id

    async def run(*found: dict, dry_run: bool = False) -> dict:
        pq.write_table(pa.Table.from_pylist(list(found)), tmp_path / "second_building.parquet")
        assert loader.export(tmp_path / "second_building.parquet", tmp_path / "f.csv.gz") == len(found)
        return await loader.load(_test_db_url, file=tmp_path / "f.csv.gz", snapshot_id=snapshot, code_sha="abc",
                                 checked_on=date(2026, 12, 28), dry_run=dry_run)

    four = _found(b, homes=4, why="first_building", detail="fit_ft short by 9", first_drawing=None, second_drawing=None,
                  measured=None)
    good = (_found(a), four)
    assert (await run(*good, dry_run=True))["homes"] == {8: 1, 4: 1}
    assert (await session.execute(select(FlatsLotHomes))).all() == []
    await session.commit()
    for removed in (0, 2):
        report = await run(*good)
        assert (report["written"], report["removed"]) == (2, removed)
    rows = {r.lot_id: r for r in (await session.execute(select(FlatsLotHomes))).scalars()}
    assert rows[a.id].homes == 8 and set(rows[a.id].plan) == {"first", "second"} and rows[a.id].area_sqft == a.area_sqft
    assert (rows[b.id].homes, rows[b.id].why, rows[b.id].plan) == (4, "first_building", None)
    await session.commit()

    for bad in (
        _found(a, TLID="1S2E99ZZ  -00100"),
        _found(a, zone="RM1"),
        _found(a, second_drawing=None),
        _found(a, measured=json.dumps({"lot_sqft": float(a.area_sqft) * 1.1})),
        _found(a, homes=12),
    ):
        with pytest.raises(SystemExit, match="NOT LOADED"):
            await run(bad)
    assert len((await session.execute(select(FlatsLotHomes))).all()) == 2


async def test_the_migration_goes_down_and_up_to_what_the_model_says(session: AsyncSession):
    path = next((ROOT / "alembic" / "versions").glob("0173_*.py"))
    spec = importlib.util.spec_from_file_location("m0173", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def shape(sync) -> dict[str, tuple[str, bool]]:
        found = inspect(sync)
        if not found.has_table("lot_homes", schema="flats"):
            return {}
        assert [i["name"] for i in found.get_indexes("lot_homes", schema="flats")] == [module.INDEX]
        return {c["name"]: (str(c["type"]), c["nullable"]) for c in found.get_columns("lot_homes", schema="flats")}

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
