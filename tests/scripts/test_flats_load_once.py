"""One load per release: every check inside it, and nothing left when one fails.

The old way loaded the county twice and read the drift, the fingerprint and
the hold list after the second load had been saved. ``flats_load_once`` asks
all of it before saving. So the test that matters is not that a good bundle
lands, but that after each miss the database is what it was, row for row.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.flats_refresh import drift, promote_run, rollback_run, run_in_use
from scripts.flats_load_bridge import RUN_FILE, export, load
from scripts.flats_load_once import Expected, Stop, fingerprint, load_once, main, read_expected
from tests.scripts.test_flats_load_bridge import LOT_A, LOT_B, _make_run, _snapshot

pd = pytest.importorskip("pandas")

KEY_A, KEY_B = "1S2E05DA01900", "1N1E29DD05600"
MOVES = (f"{KEY_A},green,yellow",)
#: Lot A goes GREEN to YELLOW between the two bundles; lot B stays RED.
GOOD = Expected(1, fingerprint(list(MOVES)), {"green": 0, "yellow": 1, "red": 1}, (KEY_A, KEY_B), MOVES)
TABLES = ("designs", "runs", "snapshots", "lots", "lot_prices", "lot_results", "lot_best", "lot_works_as", "lot_flags")


async def _rows(session: AsyncSession) -> dict[str, list[str]]:
    """Every row of every table a load writes, as text."""
    await session.rollback()  # a fresh look, not the session's open one
    out = {}
    for table in TABLES:
        out[table] = list((await session.execute(text(f"SELECT t::text FROM flats.{table} t ORDER BY 1"))).scalars())
    await session.rollback()
    return out


def _edit_run(bundle: Path, **over: Any) -> None:
    run = json.loads((bundle / RUN_FILE).read_text(encoding="utf-8"))
    (bundle / RUN_FILE).write_text(json.dumps({**run, **over}), encoding="utf-8")


async def _release(tmp_path: Path, session: AsyncSession, url: str) -> tuple[Path, int, int]:
    """A copy in use with its run, and the bundle of a re-screen of it."""
    run_dir, s4, s5o, results = _make_run(tmp_path)
    live = tmp_path / "live"
    export(run_dir, live, s4=s4, s5o=s5o, quadfit_results=results)
    copy = await _snapshot(session)
    from_run = (await load(live, url, snapshot_id=copy))["run_id"]

    lots = pd.read_parquet(run_dir / "lots.parquet")
    lots.loc[(lots["TLID"] == LOT_A) & (lots["if_signed"] == "green"), "if_signed"] = "yellow"
    lots["forms"] = json.dumps({"apartment": {"colour": "green"}, "townhomes": {"colour": "red"}})
    lots.to_parquet(run_dir / "lots.parquet", index=False)
    ground = pd.read_parquet(s4)
    ground.loc[ground["TLID"] == LOT_A, ["SITEADDR", "area_sqft"]] = ["1236 SE MAIN ST", 5100.0]
    ground.to_parquet(s4, index=False)
    bundle = tmp_path / "bundle"
    export(run_dir, bundle, s4=s4, s5o=s5o, quadfit_results=results, source_id="the re-screen", rules_ver="b" * 64)
    _edit_run(bundle, status="candidate")
    return bundle, copy, from_run


async def test_a_good_bundle_is_saved_once_as_a_candidate_ready_to_promote_and_to_undo(
    tmp_path: Path, session: AsyncSession, _test_db_url: str
) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)

    report = await load_once(
        bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD, reports=tmp_path / "reports"
    )

    assert report["stopped"] == []
    assert report["committed"] is True and "rolled_back" not in report
    assert report["moves"] == {"count": 1, "fingerprint": GOOD.fingerprint, "by_kind": {"green to yellow": 1}}
    assert report["lots_by_colour"] == {"green": 0, "yellow": 1, "red": 1, "none": 0}
    assert report["holds"] == {"listed": 2, "found": 2, "green": 0}
    assert (report["drift"]["by_cause"]["rules"], report["drift"]["unexplained"]) == (1, 0)
    assert (report["blocks"], report["warnings"]) == ([], [])
    assert (tmp_path / "reports" / "moves.csv").read_text() == MOVES[0] + "\n"
    assert "**unexplained 0**" in (tmp_path / "reports" / "drift.md").read_text()
    assert json.loads((tmp_path / "reports" / "report.json").read_text())["committed"] is True

    new = report["run_id"]
    assert (await run_in_use(session, copy)).id == from_run, "loaded is not live"
    await promote_run(session, new, by="agent")  # refuses without a clean gate and this run's own drift report
    await session.commit()
    assert (await run_in_use(session, copy)).id == new
    await rollback_run(session, new, by="agent", reason="the way back")
    await session.commit()
    assert (await run_in_use(session, copy)).id == from_run


async def test_one_load_leaves_what_the_old_two_step_way_leaves(
    tmp_path: Path, session: AsyncSession, _test_db_url: str
) -> None:
    async def seen(run_id: int) -> dict[str, list[str]]:
        """The tables without what differs between any two loads: ids and clock times."""
        await session.rollback()
        out = {}
        for name, sql in {
            "lots": "SELECT concat_ws('|', tlid, county, jurisdiction, zone_raw, zone, site_address, area_sqft, "
            "condo_verdict, facts, geom::bytea, centroid::bytea, first_seen_run_id) FROM flats.lots",
            "prices": "SELECT p::text FROM flats.lot_prices p",
            "results": "SELECT concat_ws('|', lot_id, design_key, tier, slack_ft, binding, checks) FROM flats.lot_results WHERE run_id = :r",
            "best": "SELECT concat_ws('|', lot_id, jurisdiction, zone, tlid, site_address, best_verdict, best_colour) FROM flats.lot_best WHERE run_id = :r",
            "works": "SELECT concat_ws('|', lot_id, design_key, apartment_green, townhomes_green) FROM flats.lot_works_as WHERE run_id = :r",
            "flags": "SELECT concat_ws('|', code, reason, lot_id, design_key) FROM flats.lot_flags WHERE run_id = :r",
            "run": "SELECT concat_ws('|', status, code_version, rules_version, screen_version, design_keys, counties, params, notes, snapshot_id) FROM flats.runs WHERE id = :r",
            "snapshot": "SELECT concat_ws('|', checks, counts, (report #- '{drift,computed_at}') #- '{drift,to_run}') FROM flats.snapshots",
        }.items():
            rows = await session.execute(text(sql + " ORDER BY 1"), {"r": run_id} if ":r" in sql else {})
            out[name] = list(rows.scalars())
        await session.rollback()
        return out

    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    once = await load_once(bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD)
    new_way = await seen(once["run_id"])

    # Back to the start: the run gone, the live bundle's own lots again.
    for table in ("lot_flags", "lot_works_as", "lot_best", "lot_results"):
        await session.execute(text(f"DELETE FROM flats.{table} WHERE run_id = :r"), {"r": once["run_id"]})
    await session.execute(text("DELETE FROM flats.runs WHERE id = :r"), {"r": once["run_id"]})
    await session.execute(text("UPDATE flats.runs SET status = 'candidate'"))
    await session.execute(text("UPDATE flats.snapshots SET report = '{}'::jsonb"))
    await session.commit()
    await load(tmp_path / "live", _test_db_url, snapshot_id=copy)
    await session.execute(text("UPDATE flats.runs SET status = 'complete'"))
    await session.commit()

    assert (await load(bundle, _test_db_url, snapshot_id=copy, dry_run=True))["rolled_back"] is True
    twice = await load(bundle, _test_db_url, snapshot_id=copy)
    await drift(session, from_run=from_run, to_run=twice["run_id"])
    await session.commit()

    assert await seen(twice["run_id"]) == new_way


def _other(**over: Any) -> Expected:
    return Expected(**{**GOOD.__dict__, "move_lines": None, **over})


@pytest.mark.parametrize(
    ("expected", "reason"),
    [
        (_other(moves=2), "1 lots moved, expected 2"),
        (_other(fingerprint="0" * 32), "moves fingerprint"),
        (_other(colours={"green": 1, "yellow": 0, "red": 1}), "colour totals"),
        (_other(holds=(KEY_A, "9Z9Z")), r"1 lots of the hold list are not in the run: \['9Z9Z'\]"),
    ],
    ids=["moves", "fingerprint", "totals", "hold-missing"],
)
async def test_a_move_a_total_or_a_hold_nobody_expected_undoes_the_load(
    expected: Expected, reason: str, tmp_path: Path, session: AsyncSession, _test_db_url: str
) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    before = await _rows(session)

    report = await load_once(
        bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=expected, reports=tmp_path / "reports"
    )

    assert report["committed"] is False and report["rolled_back"] is True
    assert len(report["stopped"]) == 1
    assert re.search(reason, report["stopped"][0])
    assert await _rows(session) == before
    # The rows are gone, so what moved must still be readable.
    assert (tmp_path / "reports" / "moves.csv").read_text() == MOVES[0] + "\n"


async def _stopped(bundle: Path, url: str, copy: int, from_run: int, session: AsyncSession, expected: Expected = GOOD) -> list[str]:
    """Why the load was undone, having shown that it was."""
    before = await _rows(session)
    report = await load_once(bundle, url, snapshot_id=copy, from_run=from_run, expected=expected)
    assert report["committed"] is False and report["rolled_back"] is True
    assert await _rows(session) == before
    return report["stopped"]


async def test_a_held_lot_that_is_green_undoes_the_load(tmp_path: Path, session: AsyncSession, _test_db_url: str) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    # The live bundle again, as a new run: lot A is GREEN in it and nothing moves.
    _edit_run(tmp_path / "live", status="candidate", source_id="again", rules_version="b" * 64)
    nothing = Expected(0, fingerprint([]), {"green": 1, "yellow": 0, "red": 1}, (KEY_A,), ())

    assert await _stopped(tmp_path / "live", _test_db_url, copy, from_run, session, nothing) == [
        f"1 lots of the hold list are GREEN: ['{KEY_A}']"
    ]


async def test_a_warning_undoes_the_load_as_a_block_does(tmp_path: Path, session: AsyncSession, _test_db_url: str) -> None:
    """The release chain stopped on either; the promotion gate stops only on a block."""
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    _edit_run(bundle, new_zones={"or/multnomah/portland": {"QQ9": 1}})
    assert await _stopped(bundle, _test_db_url, copy, from_run, session) == [
        "warning: new_zones -- or/multnomah/portland: QQ9 (1)"
    ]

    _edit_run(bundle, new_zones={})
    await session.execute(
        text("UPDATE flats.snapshots SET counts = CAST(:c AS jsonb)"),
        {"c": json.dumps({"measured": 2, "datasets": {"zoning_portland": {"status": "acquired", "features": 5, "unfetched": 2}}})},
    )
    await session.commit()
    assert await _stopped(bundle, _test_db_url, copy, from_run, session) == [
        "block: layers_incomplete -- zoning_portland: 2 features never fetched"
    ]


async def test_a_move_nothing_explains_undoes_the_load(tmp_path: Path, session: AsyncSession, _test_db_url: str) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    live = json.loads((tmp_path / "live" / RUN_FILE).read_text(encoding="utf-8"))
    _edit_run(bundle, rules_version=live["rules_version"], screen_version=live["screen_version"])
    assert await _stopped(bundle, _test_db_url, copy, from_run, session) == ["drift: 1 moves nothing explains"]


async def test_every_reason_is_given_at_once(tmp_path: Path, session: AsyncSession, _test_db_url: str) -> None:
    """A second try costs ten minutes; it should not be needed to find the second fault."""
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    _edit_run(bundle, new_zones={"or/multnomah/portland": {"QQ9": 1}})
    stopped = await _stopped(bundle, _test_db_url, copy, from_run, session, _other(moves=7, holds=("9Z9Z",)))
    assert [s.split(" ")[0] for s in stopped] == ["warning:", "1", "1"]


async def test_the_loaders_own_count_check_undoes_the_load(tmp_path: Path, session: AsyncSession, _test_db_url: str) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    run = json.loads((bundle / RUN_FILE).read_text(encoding="utf-8"))
    _edit_run(bundle, counts={**run["counts"], "if_signed": {"green": 4}})
    (reason,) = await _stopped(bundle, _test_db_url, copy, from_run, session)
    assert reason.startswith("VERIFY FAILED: if_signed")


async def test_a_load_that_should_not_start_does_not(tmp_path: Path, session: AsyncSession, _test_db_url: str) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)

    async def why(at: int = copy, against: int = from_run) -> str:
        (reason,) = await _stopped(bundle, _test_db_url, at, against, session)
        return reason

    assert await why(against=from_run + 5) == f"the run in use is {from_run}, not {from_run + 5}"
    assert (await why(at=copy + 5)).startswith(f"snapshot {copy + 5} is missing")
    _edit_run(bundle, status="complete")
    assert "only a candidate is loaded here" in await why()
    _edit_run(bundle, status="candidate")
    await session.execute(text("SELECT pg_advisory_lock(hashtext('flats_load_once'))"))
    try:
        # _rows() would end the session's transaction, not its lock: a session lock outlives it.
        report = await load_once(bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD)
        assert report["stopped"] == ["another flats_load_once is running"]
    finally:
        await session.execute(text("SELECT pg_advisory_unlock(hashtext('flats_load_once'))"))
        await session.commit()

    reports = tmp_path / "reports"
    ask = {"snapshot_id": copy, "from_run": from_run, "expected": GOOD, "reports": reports}
    done = await load_once(bundle, _test_db_url, **ask)
    assert done["committed"] is True
    kept = {p.name: p.read_bytes() for p in reports.iterdir()}
    assert (await load_once(bundle, _test_db_url, **ask))["committed"] is False
    assert {p.name: p.read_bytes() for p in reports.iterdir()} == kept, "a refusal wiped the record of the run that is loaded"
    assert await why() == f"this bundle is already loaded, as run {done['run_id']} (candidate); nothing to load again"


async def test_a_run_promoted_while_the_load_ran_undoes_it(
    tmp_path: Path, session: AsyncSession, _test_db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The moves were counted against a run that is no longer the one in use."""
    import scripts.flats_load_once as once

    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    real = once._write

    async def and_meanwhile(*args: Any, **kwargs: Any) -> None:
        await session.execute(
            text(
                "INSERT INTO flats.runs (started_at, status, design_keys, counties, params, notes, snapshot_id) "
                "SELECT now(), 'complete', design_keys, counties, '{}'::jsonb, '', snapshot_id FROM flats.runs WHERE id = :r"
            ),
            {"r": from_run},
        )
        await session.commit()
        await real(*args, **kwargs)

    monkeypatch.setattr(once, "_write", and_meanwhile)
    report = await load_once(bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD)
    assert report["committed"] is False
    assert any("the run in use became" in s for s in report["stopped"])


async def test_a_dry_run_makes_every_check_and_keeps_nothing(tmp_path: Path, session: AsyncSession, _test_db_url: str) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    before = await _rows(session)
    report = await load_once(bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD, dry_run=True)
    assert (report["stopped"], report["committed"], report["rolled_back"]) == ([], False, True)
    assert report["drift"]["unexplained"] == 0 and report["holds"]["found"] == 2
    assert await _rows(session) == before


async def test_a_load_killed_half_way_leaves_nothing_and_pages_read_on_meanwhile(
    tmp_path: Path, session: AsyncSession, _test_db_url: str
) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    before = await _rows(session)
    (tmp_path / "hold.txt").write_text(f"{KEY_A}\n{KEY_B}\n")

    async def loaders(which: str = "true") -> int:
        await session.execute(text("SELECT pg_stat_clear_snapshot()"))  # or a transaction sees its first look for ever
        return (
            await session.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() "
                    f"AND query ILIKE '%INTO flats.lot_prices%' AND {which}"
                )
            )
        ).scalar_one()

    # Hold one price row, so the load stops half way: its lots written, not its prices.
    await session.execute(text("SELECT 1 FROM flats.lot_prices LIMIT 1 FOR UPDATE"))
    loader = subprocess.Popen(
        [
            sys.executable, "scripts/flats_load_once.py", "--bundle", str(bundle), "--db-url", _test_db_url,
            "--snapshot", str(copy), "--from-run", str(from_run), "--expect-moves", "1",
            "--expect-fingerprint", GOOD.fingerprint, "--expect-colours", "green=0,yellow=1,red=1",
            "--hold-list", str(tmp_path / "hold.txt"), "--expect-holds", "2",
        ],
        cwd=Path(__file__).resolve().parents[2],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        waiting = 0
        for _ in range(240):
            waiting = await loaders("wait_event_type = 'Lock'")
            if waiting or loader.poll() is not None:
                break
            await asyncio.sleep(0.5)
        assert waiting == 1, "the load never reached the prices"
        # What a page reads meanwhile: at once, and as it was.
        seen = (await session.execute(text("SELECT site_address FROM flats.lots WHERE tlid = :t"), {"t": LOT_A})).scalar_one()
        assert seen == "1234 SE MAIN ST"
        assert (await run_in_use(session, copy)).id == from_run
    finally:
        loader.kill()
        loader.wait()

    # The database notices within seconds, although the statement is still waiting.
    until = time.monotonic() + 30
    left = 1
    while left and time.monotonic() < until:
        await asyncio.sleep(0.5)
        left = await loaders()
    assert left == 0, "the killed load still holds its rows"
    assert await _rows(session) == before
    done = await load_once(bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD)
    assert done["committed"] is True, "and nothing it left is in the way of the next"


async def test_only_a_lot_the_bundle_changes_is_written_and_every_price_is(
    tmp_path: Path, session: AsyncSession, _test_db_url: str
) -> None:
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    # A price a rule has since moved, on the lot the bundle does not change.
    await session.execute(
        text("UPDATE flats.lot_prices SET cap_max_units = 99 WHERE lot_id = (SELECT id FROM flats.lots WHERE tlid = :t)"),
        {"t": LOT_B},
    )
    await session.commit()

    report = await load_once(bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD)

    assert report["stopped"] == []
    assert (report["lots_inserted"], report["lots_updated"], report["lots_unchanged"]) == (0, 1, 1)
    assert report["lot_prices_written"] == 2
    by = dict((await session.execute(text("SELECT tlid, updated_run_id FROM flats.lots"))).tuples().all())
    assert by == {LOT_A: report["run_id"], LOT_B: from_run}
    stale = await session.execute(text("SELECT count(*) FROM flats.lot_prices WHERE cap_max_units = 99"))
    assert stale.scalar_one() == 0


@pytest.mark.parametrize(
    "change",
    [
        "jurisdiction = 'or/multnomah/gresham'", "zone_raw = 'R7'", "zone = NULL", "site_address = NULL",
        "area_sqft = area_sqft + 0.1", "condo_verdict = 'suspect'", "facts = facts || '{\"stack_count\": 1.0}'::jsonb",
        "geom = ST_Translate(geom, 0.001, 0)", "centroid = ST_Translate(centroid, 0.0000001, 0)", "first_seen_run_id = NULL",
    ],
    ids=lambda c: c.split(" ")[0],
)
async def test_a_row_that_differs_in_any_column_is_written(
    change: str, tmp_path: Path, session: AsyncSession, _test_db_url: str
) -> None:
    """Every column a bundle writes: one left out would keep an old fact on the page for good."""
    bundle, copy, from_run = await _release(tmp_path, session, _test_db_url)
    row = text(
        "SELECT jurisdiction, zone_raw, zone, site_address, area_sqft::text, condo_verdict, facts::text, "
        "geom::bytea, centroid::bytea FROM flats.lots WHERE tlid = :t"
    )
    right = tuple((await session.execute(row, {"t": LOT_B})).one())
    await session.execute(text(f"UPDATE flats.lots SET {change} WHERE tlid = :t"), {"t": LOT_B})
    await session.commit()

    report = await load_once(bundle, _test_db_url, snapshot_id=copy, from_run=from_run, expected=GOOD)

    assert (report["stopped"], report["lots_updated"]) == ([], 2)
    assert tuple((await session.execute(row, {"t": LOT_B})).one()) == right
    none = await session.execute(text("SELECT count(*) FROM flats.lots WHERE first_seen_run_id IS NULL"))
    assert none.scalar_one() == 0


# --- the command line -------------------------------------------------------


def test_the_expectations_are_weighed_against_their_files(tmp_path: Path) -> None:
    holds, moves = tmp_path / "hold.txt", tmp_path / "fingerprint.txt"
    holds.write_text("1S2E05DA  -01900\n1N1E29DD  -05600\n\n")
    moves.write_text("\n".join([GOOD.fingerprint, *MOVES]) + "\n")
    right = {
        "moves": 1, "fingerprint_md5": GOOD.fingerprint, "colours": "green=0,yellow=1,red=1",
        "hold_list": holds, "holds": 2, "moves_list": moves,
    }
    got = read_expected(**right)
    assert (got.moves, got.fingerprint, got.colours, set(got.holds), got.move_lines) == (
        1, GOOD.fingerprint, GOOD.colours, {KEY_A, KEY_B}, MOVES
    )
    for wrong in (
        {"holds": 3}, {"moves": 2}, {"fingerprint_md5": "0" * 32}, {"fingerprint_md5": "3bd0"},
        {"colours": "green=0,yellow=1"}, {"colours": "green=0,yellow=1,red=x"},
    ):
        with pytest.raises(Stop):
            read_expected(**{**right, **wrong})


def test_the_fingerprint_is_the_release_recipe() -> None:
    """rel37's, as packed: sorted lines, each ended by a newline."""
    import hashlib

    assert fingerprint(["B,red,yellow", "A,green,red"]) == hashlib.md5(b"A,green,red\nB,red,yellow\n").hexdigest()


def test_a_stop_before_the_database_says_nothing_was_loaded(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "hold.txt").write_text("1S1E\n")
    code = main(
        [
            "--bundle", str(tmp_path), "--db-url", "postgresql://nobody@127.0.0.1:1/none", "--snapshot", "4", "--from-run", "1",
            "--expect-moves", "0", "--expect-fingerprint", "0" * 32, "--expect-colours", "green=0,yellow=0,red=0",
            "--hold-list", str(tmp_path / "hold.txt"), "--expect-holds", "9",
        ]
    )
    assert code == 1
    assert "NOTHING LOADED" in capsys.readouterr().err
