"""The Lots filters that read ``flats.lot_flags`` find the lots the results' JSON
held (FOLLOWUPS 594).

"State waiver" took 12 to 38 s, "Windows" 6 to 24, "Only tight fits" 5 to 10,
"Only on hold" 9 and a design by name 17 to 21, on production's 590,000 lots. The
old questions stand here as they were asked, and every filter value is put both
ways, across designs and for each one.
"""

from __future__ import annotations

import asyncpg
import pytest
from httpx import AsyncClient
from sqlalchemy import event, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers import ui_flats as ui
from app.models.flats import (
    FlatsLot,
    FlatsLotBest,
    FlatsLotFlag,
    FlatsLotOccupancy,
    FlatsLotPrice,
    FlatsLotResult,
    FlatsRun,
)
from app.services import flats_lot_flags
from app.services import flats_refresh as refresh
from flats.ingest import lot_best
from scripts.flats_backfill_lot_flags import backfill
from tests.api.test_ui_flats_church_hold import _church
from tests.api.test_ui_flats_lots import DESIGNS, _box, _checks, _login, _seed

pytestmark = pytest.mark.asyncio

_SHORT, _HELD, _NEAR = "WINDOWS-SHORT", "WINDOWS-HELD", "WINDOWS-NEAR"


def _f(code: str, by: str | None = None) -> dict:
    return {"code": code, "key": "x", "severity": 1, **({"by": by} if by else {})}


#: What each lot carries on each design; None: no ``flags`` at all.
LOTS: dict[str, tuple[list | None, list | None]] = {
    "none": ([], None),
    "other": ([_f("DRIVE-STEEP", "X")], [_f("STATE-WAIVER-ELSE")]),
    "waiver-roof": ([_f("STATE-WAIVER", "STATE_WAIVER_ROOF")], []),
    "waiver-porch": ([], [_f("STATE-WAIVER", "STATE_WAIVER_PORCH"), _f(_NEAR, "WINDOWS_ESTIMATE")]),
    "waiver-offset": ([_f("STATE-WAIVER", "STATE_WAIVER_OFFSET")], [_f("STATE-WAIVER", "STATE_WAIVER_ROOF")]),
    "waiver-several": ([_f("STATE-WAIVER", "STATE_WAIVER_SEVERAL"), _f("STATE-WAIVER", "STATE_WAIVER_SEVERAL")], []),
    "waiver-unclear": ([_f("STATE-WAIVER-UNCLEAR", "STATE_WAIVER_UNCLEAR")], []),
    "waiver-bare": ([_f("STATE-WAIVER")], []),
    "unchecked": ([_f(_HELD, "WINDOWS_UNCHECKED")], [_f(_HELD, "WINDOWS_UNCHECKED")]),
    "unchecked-beside-short": ([_f(_HELD, "WINDOWS_UNCHECKED"), _f(_SHORT, "WINDOWS_FRONT")], []),
    "unchecked-one-design": ([_f(_HELD, "WINDOWS_UNCHECKED")], [_f(_SHORT, "WINDOWS_FRONT")]),
    "near-unchecked": ([_f(_NEAR, "WINDOWS_UNCHECKED"), _f(_SHORT, "WINDOWS_SHORT")], []),
    "short-bare": ([_f(_SHORT)], []),
    **{
        f"{code}-{by}": ([_f(code, by)], [])
        for code in (_SHORT, _HELD, _NEAR)
        for _words, by in ui._WINDOWS_CHOICES.values()
        if by
    },
}


async def _flagged(session: AsyncSession) -> FlatsRun:
    run = await _seed(session)
    for i, (name, per_design) in enumerate(LOTS.items()):
        lot = FlatsLot(
            tlid=f"LF-{i:03d}", county="multnomah", jurisdiction="or/multnomah/portland", zone_raw="R5", zone="R5",
            site_address=name, area_sqft=5000, geom=_box(7_800_000 + i * 100, 680_000, 50, 100),
            centroid="SRID=4326;POINT(-122.5 45.5)", condo_verdict="land", facts={"source": "quadfit"},
            first_seen_run_id=run.id, updated_run_id=run.id, snapshot_id=run.snapshot_id,
        )
        session.add(lot)
        await session.flush()
        for d, (key, flags) in enumerate(zip(DESIGNS, per_design, strict=True)):
            checks = {**_checks("yellow", tight=i % 3 == d), **({} if flags is None else {"flags": flags})}
            session.add(FlatsLotResult(lot_id=lot.id, design_key=key, run_id=run.id, tier="unknown",
                                       slack_ft=1, binding=[], checks=checks))
    await session.commit()
    return run


async def _fill(session: AsyncSession, url: str, run_id: int) -> int:
    session.expire_all()  # the pages in these tests share this session's rows
    conn = await asyncpg.connect(url.replace("postgresql+asyncpg://", "postgresql://", 1))
    try:
        async with conn.transaction():
            await conn.execute(lot_best.DELETE_SQL, run_id)
            await lot_best.refresh(conn, run_id)
            return await flats_lot_flags.refresh(conn, run_id)
    finally:
        await conn.close()


def _was_windows(run_id: int, design: str | None, choice: str):
    """The "Windows" question as the page asked it until FOLLOWUPS 594."""
    by = ui._WINDOWS_CHOICES[choice][1]
    flagged_by = [{"code": code, **({"by": by} if by else {})} for code in (_SHORT, _HELD, _NEAR)]
    if by is None:
        flagged_by = flagged_by[:2]
    stmt = select(FlatsLotResult.lot_id).where(
        FlatsLotResult.run_id == run_id,
        or_(*(FlatsLotResult.checks["flags"].contains([flag]) for flag in flagged_by)),
    )
    if by is None:
        for flag in flagged_by:
            stmt = stmt.where(~FlatsLotResult.checks["flags"].contains([{**flag, "by": "WINDOWS_UNCHECKED"}]))
    return stmt.where(FlatsLotResult.design_key == design) if design else stmt


def _was_waiver(run_id: int, design: str | None, choice: str):
    stmt = select(FlatsLotResult.lot_id).where(
        FlatsLotResult.run_id == run_id, FlatsLotResult.checks["flags"].contains([ui._WAIVER_CHOICES[choice][1]])
    )
    return stmt.where(FlatsLotResult.design_key == design) if design else stmt


def _was_tight(run_id: int, design: str | None):
    stmt = select(FlatsLotResult.lot_id).where(
        FlatsLotResult.run_id == run_id, FlatsLotResult.checks["fit"]["tight"].astext == "true"
    )
    return stmt.where(FlatsLotResult.design_key == design) if design else stmt


def _reads_results(sql: str) -> bool:
    return "lot_results" in sql


async def test_every_filter_value_finds_the_same_lots_from_the_table_and_from_the_json(
    client: AsyncClient, session: AsyncSession, _test_db_url: str, monkeypatch: pytest.MonkeyPatch
):
    await _login(client, session)
    run = await _flagged(session)
    run_id = run.id
    names = dict((await session.execute(select(FlatsLot.id, FlatsLot.site_address))).all())
    asked = [("windows", c, _was_windows) for c in ui._WINDOWS_CHOICES]
    asked += [("waiver", c, _was_waiver) for c in ui._WAIVER_CHOICES]
    asked += [("tight", "1", lambda r, d, _c: _was_tight(r, d))]
    statements: list[str] = []
    real = ui._flag_lots

    def kept(*args, **kwargs):
        stmt = real(*args, **kwargs)
        statements.append(str(stmt))
        return stmt

    monkeypatch.setattr(ui, "_flag_lots", kept)
    monkeypatch.setattr(ui, "_LOTS_PAGE", 500)
    before = {}
    for design in ("", *DESIGNS):
        for param, choice, was in asked:
            before[design, param, choice] = {names[i] for i in (await session.execute(was(run_id, design or None, choice))).scalars()}

    async def shown() -> dict:
        out = {}
        for design in ("", *DESIGNS):
            for param, choice, _was in asked:
                page = await client.get("/flats/lots", params={param: choice, "design": design})
                assert page.status_code == 200 and 'id="lots-failed"' not in page.text
                table = page.text.split('id="lot-table"', 1)[-1]
                out[design, param, choice] = {n for n in names.values() if f">{n}</a>" in table}
        return out

    await session.rollback()
    from_json = await shown()
    assert statements and all(_reads_results(s) for s in statements)
    statements.clear()
    await _fill(session, _test_db_url, run_id)
    await session.rollback()
    from_table = await shown()
    assert statements and not any(_reads_results(s) for s in statements)

    for key, lots in before.items():
        assert from_json[key] == lots and from_table[key] == lots, key
    # Not vacuous: every choice finds a lot, and the held-unread ones are not called short.
    assert all(lots for (design, _p, _c), lots in before.items() if design == "")
    assert before["", "windows", "short"].isdisjoint({"unchecked", "unchecked-beside-short"})
    assert "unchecked-one-design" in before["", "windows", "short"]
    assert {"waiver-bare", "waiver-roof"} <= before["", "waiver", "yes"]


async def test_the_page_does_not_read_a_runs_results_whole(
    client: AsyncClient, session: AsyncSession, _test_db_url: str
):
    """A filter's own question names ``lot_results`` only for the page's fifty lots."""
    await _login(client, session)
    run = await _flagged(session)
    run_id = run.id
    # Production's runs carry one design: naming it is asking for the best answer.
    await session.execute(text("DELETE FROM flats.lot_results WHERE design_key = :d"), {"d": DESIGNS[1]})
    await session.execute(update(FlatsRun).values(design_keys=[DESIGNS[0]]))
    await session.commit()
    await _fill(session, _test_db_url, run_id)
    seen: list[str] = []
    engine = session.bind.sync_engine if hasattr(session.bind, "sync_engine") else session.get_bind()

    def note(_conn, _cur, statement, *_rest):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        for query in (
            "", "windows=short", "waiver=yes", "tight=1", f"design={DESIGNS[0]}", "hold=1", "church=1",
            "jurisdiction=or/multnomah/portland", "sort=ppu", "ppu=1", "colour=yellow", f"design={DESIGNS[0]}&tight=1",
        ):
            seen.clear()
            assert (await client.get(f"/flats/lots?{query}")).status_code == 200
            assert seen, "the listener is on another engine"
            whole = [
                s for s in seen
                if "lot_results" in s and "LIMIT" not in s.upper() and "lot_results.lot_id IN" not in s
            ]
            assert whole == [], (query, whole)
    finally:
        event.remove(engine, "before_cursor_execute", note)


async def test_naming_the_only_design_lists_what_the_whole_run_does(
    client: AsyncClient, session: AsyncSession, _test_db_url: str
):
    await _login(client, session)
    run = await _flagged(session)
    run_id = run.id
    await session.execute(text("DELETE FROM flats.lot_results WHERE design_key = :d"), {"d": DESIGNS[1]})
    await session.execute(update(FlatsRun).values(design_keys=[DESIGNS[0]]))
    await session.commit()

    async def table(colour: str) -> str:
        page = await client.get("/flats/lots", params={"design": DESIGNS[0], "colour": colour})
        return page.text.split('id="lot-counts"', 1)[1]

    slow = [await table(c) for c in ("", "green", "yellow", "unknown", "red")]
    await _fill(session, _test_db_url, run_id)
    assert [await table(c) for c in ("", "green", "yellow", "unknown", "red")] == slow


async def test_a_run_filled_before_a_code_was_added_answers_from_the_json(session: AsyncSession, _test_db_url: str):
    run = await _flagged(session)
    await _fill(session, _test_db_url, run.id)
    await session.refresh(run)
    assert set(run.lot_flag_codes) == set(flats_lot_flags.CODES)
    run.lot_flag_codes = [c for c in flats_lot_flags.CODES if c != "STATE-WAIVER"]
    assert _reads_results(str(ui._flag_lots(run, None, [{"code": "STATE-WAIVER"}])))
    assert not _reads_results(str(ui._flag_lots(run, None, [{"code": "WINDOWS-NEAR"}])))
    run.lot_flag_codes = None
    assert _reads_results(str(ui._flag_lots(run, None, [{"code": "WINDOWS-NEAR"}])))


async def test_every_code_a_filter_asks_about_is_stored():
    asked = {*ui._WINDOWS_FLAGS, ui._WINDOWS_NEAR, flats_lot_flags.TIGHT}
    asked |= {flag["code"] for _words, flag in ui._WAIVER_CHOICES.values()}
    assert asked == set(flats_lot_flags.CODES)


async def test_the_backfill_fills_the_runs_that_can_be_shown_once(session: AsyncSession, _test_db_url: str):
    run = await _flagged(session)
    run_id = run.id
    session.add(FlatsRun(id=99, status="retired", snapshot_id=run.snapshot_id, design_keys=[], counties=[]))
    await session.commit()

    async def rows() -> int:
        await session.rollback()
        return len((await session.execute(select(FlatsLotFlag))).scalars().all())

    dry = await backfill(_test_db_url)
    assert dry == {"write": False, "runs": {run_id: {}}} and await rows() == 0
    done = await backfill(_test_db_url, write=True)
    assert done["runs"][run_id]["written"] == await rows() > 0
    assert (await backfill(_test_db_url, write=True))["runs"] == {}
    # Named outright it is filled again, not doubled.
    again = await backfill(_test_db_url, [run_id], write=True)
    assert again["runs"][run_id]["written"] == await rows() == done["runs"][run_id]["written"]


async def test_a_dropped_runs_rows_go_and_a_kept_runs_stay(session: AsyncSession, _test_db_url: str):
    run = await _flagged(session)
    kept = run.id
    lot_id = (await session.execute(select(FlatsLot.id).limit(1))).scalar_one()
    session.add(FlatsRun(id=99, status="retired", snapshot_id=run.snapshot_id, design_keys=[], counties=[]))
    await session.flush()
    session.add(FlatsLotFlag(run_id=99, code="STATE-WAIVER", reason="", lot_id=lot_id, design_key=DESIGNS[0]))
    await session.commit()
    await _fill(session, _test_db_url, kept)
    assert "lot_flags" in refresh.LOOKUP_TABLES
    assert await refresh.lookup_leftovers(session, "lot_flags") == [{"run_id": 99, "rows": 1}]
    assert await refresh.clear_lookup(session, "lot_flags", kept) == 0
    assert await refresh.clear_lookup(session, "lot_flags", 99) == 1
    assert {r.run_id for r in (await session.execute(select(FlatsLotFlag))).scalars()} == {kept}


async def test_on_hold_and_the_zone_box_read_the_same_off_the_narrow_tables(session: AsyncSession, _test_db_url: str):
    run = await _flagged(session)
    lots = (await session.execute(select(FlatsLot).order_by(FlatsLot.id))).scalars().all()
    for i, lot in enumerate(lots[:12]):
        lot.area_sqft = 43_559 + i % 3
        session.add(FlatsLotOccupancy(lot_id=lot.id, snapshot_id=run.snapshot_id, label=("larger", "house")[i % 2]))
    for lot in lots:
        session.add(FlatsLotPrice(lot_id=lot.id, snapshot_id=run.snapshot_id, area_sqft=lot.area_sqft))
    church = lots[2]
    cities = {lot.jurisdiction for lot in lots}
    run_id, copy = run.id, run.snapshot_id
    await session.commit()
    await _church(session, run, church.tlid)
    was = {
        lot.id for i, lot in enumerate(lots[:12])
        if i % 2 == 0 and lot.area_sqft >= 43_560 and lot.id != church.id
    }
    assert set((await session.execute(ui._hold_lots(copy))).scalars()) == was and was

    await _fill(session, _test_db_url, run_id)
    for city in cities:
        wide = await ui._zones_in(session, city, copy)
        assert wide and await ui._zones_in(session, city, copy, run_id=run_id) == wide
    assert (await session.execute(select(FlatsLotBest).limit(1))).first() is not None
