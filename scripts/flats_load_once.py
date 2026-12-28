"""Load a re-screen of the copy in use ONCE: one transaction, every release check inside it.

A release used to load its bundle twice -- ``flats_load_bridge.py load
--dry-run``, read by a person or an agent, then the same load for real -- and
to read the drift, the fingerprint and the hold list only after the second had
been saved. Here the bundle is written once and everything those steps looked
at is asked of the rows before they are saved. Any miss -- a block, a WARNING,
a move nobody expected, a held lot GREEN -- undoes the whole load: no run, no
changed lot or price, no lock left. The run it saves is a ``candidate``, not
live; ``flats_promote.py promote --run`` stays its own step.

What the release expects is given on the command line, from the files the
release was packed with::

    docker compose run --rm --name flats-load-once -T api python scripts/flats_load_once.py \\
        --bundle /app/data/flats/bridge/rel39 --snapshot 4 --from-run 172 \\
        --expect-moves 568 --expect-fingerprint 3bd01deed51f7e6a4ed803a7948c3591 \\
        --expect-colours green=15177,yellow=29541,red=543097 \\
        --hold-list /app/data/flats/bridge/rel39.expect/hold.txt --expect-holds 337 \\
        [--moves-list /app/data/flats/bridge/rel39.expect/fingerprint.txt] \\
        [--reports /app/data/flats/reports/rel39] [--dry-run] [--rewrite-all-lots]

``--reports`` keeps ``report.json``, ``drift.md`` and ``moves.csv`` (every lot
that moved) whether or not the load was saved: after a miss they are all there
is to read, because the rows are gone. ``scripts/flats_release_load.sh`` makes
this call with the disk and checksum checks before it and the vacuum after it.

The fingerprint is the release recipe: one ``tlid,old,new`` line per lot whose
best colour differs between the two runs (green before yellow before red
before none; the lot number without spaces and hyphens), sorted, each line
ended by a newline, md5. ``--moves-list`` is that file as packed: the md5 on
line 1, the lines after it.

A lot row the bundle repeats byte for byte is left as it is (nearly all of
them: a re-screen reads the same ground); ``--rewrite-all-lots`` writes them
all, as the old loader does. Prices, results and lookup rows are always
written for every lot.

``flats_load_bridge.py load`` (with or without ``--dry-run``) is unchanged and
is the way back. It is also the way in for a new county copy, which has no run
on its own snapshot to be weighed against.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from flats.designs.model import load_catalog  # noqa: E402
from scripts.flats_load_bridge import ANALYZE_LOOKUPS_SQL, RUN_FILE, _write  # noqa: E402

COLOURS = ("green", "yellow", "red")
_WORD = {0: "green", 1: "yellow", 2: "red"}

#: For this transaction only. A killed client is noticed within seconds, not
#: when the running statement ends; a client that hangs, or a lock nobody lets
#: go of, ends the load instead of holding its rows.
_SESSION_LIMITS = (
    "SET LOCAL client_connection_check_interval = '5s'",
    "SET LOCAL idle_in_transaction_session_timeout = '10min'",
    "SET LOCAL lock_timeout = '10min'",
)


class Stop(Exception):
    """A check that failed; the transaction is undone and the reasons printed."""

    def __init__(self, *reasons: str) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


@dataclass(frozen=True)
class Expected:
    """What the packed release says production must show."""

    moves: int
    fingerprint: str
    colours: dict[str, int]
    holds: tuple[str, ...]
    move_lines: tuple[str, ...] | None = None


def lot_key(tlid: str) -> str:
    """A lot number as the release files spell it: no spaces, no hyphens."""
    return re.sub(r"[\s-]", "", tlid)


def fingerprint(lines: list[str]) -> str:
    return hashlib.md5(("\n".join(sorted(lines)) + "\n").encode()).hexdigest()


def read_expected(
    *, moves: int, fingerprint_md5: str, colours: str, hold_list: Path, holds: int, moves_list: Path | None = None
) -> Expected:
    """The command line's expectations, each file weighed against its number."""
    wanted = fingerprint_md5.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{32}", wanted):
        raise Stop(f"--expect-fingerprint {fingerprint_md5!r} is not an md5")
    totals: dict[str, int] = {}
    for part in colours.split(","):
        name, _, number = part.strip().partition("=")
        if name not in COLOURS or name in totals or not number.isdigit():
            raise Stop(f"--expect-colours {colours!r}: want green=N,yellow=N,red=N")
        totals[name] = int(number)
    if set(totals) != set(COLOURS):
        raise Stop(f"--expect-colours {colours!r}: want green=N,yellow=N,red=N")
    held = sorted({lot_key(line) for line in hold_list.read_text(encoding="utf-8").splitlines() if line.strip()})
    odd = [h for h in held if not re.fullmatch(r"[0-9A-Z]+", h)]
    if odd:
        raise Stop(f"{hold_list}: not one lot number a line: {odd[:5]}")
    if len(held) != holds:
        raise Stop(f"{hold_list} names {len(held)} lots, --expect-holds says {holds}")
    lines: tuple[str, ...] | None = None
    if moves_list is not None:
        first, *rest = moves_list.read_text(encoding="utf-8").splitlines() or [""]
        lines = tuple(line.strip() for line in rest if line.strip())
        if first.strip() != wanted or fingerprint(list(lines)) != wanted or len(lines) != moves:
            raise Stop(
                f"{moves_list} holds {len(lines)} moves, {first.strip()} on line 1 and {fingerprint(list(lines))} "
                f"worked out; the command line says {moves}, {wanted}"
            )
    return Expected(moves, wanted, totals, tuple(held), lines)


async def _colour_checks(conn: Any, from_run: int, to_run: int, expected: Expected, report: dict[str, Any]) -> list[str]:
    """Moves, totals and holds as the rows just written show them: the reasons to stop, if any.

    Read from the results themselves, not from the Lots page's lookup table
    the loader worked out from them.
    """
    await conn.execute(
        f"""
        CREATE TEMP TABLE tmp_colours ON COMMIT DROP AS
        SELECT r.run_id, r.lot_id,
               MIN(CASE COALESCE(r.checks->>'colour', r.checks->>'if_signed')
                   WHEN 'green' THEN 0 WHEN 'yellow' THEN 1 WHEN 'red' THEN 2 ELSE 9 END)::int AS c
        FROM flats.lot_results r WHERE r.run_id IN ({int(from_run)}, {int(to_run)}) GROUP BY 1, 2
        """
    )
    await conn.execute("ANALYZE tmp_colours")
    out: list[str] = []

    totals = {
        _WORD.get(r["c"], "none"): r["n"]
        for r in await conn.fetch("SELECT c, count(*)::int AS n FROM tmp_colours WHERE run_id = $1 GROUP BY c", to_run)
    }
    report["lots_by_colour"] = {name: totals.get(name, 0) for name in (*COLOURS, "none")}
    shown = {name: totals.get(name, 0) for name in COLOURS}
    if shown != expected.colours:
        out.append(f"colour totals {shown}, expected {expected.colours}")

    rows = await conn.fetch(
        """
        SELECT l.tlid, o.c AS was, n.c AS now
        FROM (SELECT * FROM tmp_colours WHERE run_id = $1) o
        FULL JOIN (SELECT * FROM tmp_colours WHERE run_id = $2) n ON n.lot_id = o.lot_id
        JOIN flats.lots l ON l.id = COALESCE(o.lot_id, n.lot_id)
        WHERE o.c IS DISTINCT FROM n.c
        """,
        from_run,
        to_run,
    )
    moves = [(lot_key(r["tlid"]), _WORD.get(r["was"], "none"), _WORD.get(r["now"], "none")) for r in rows]
    lines = sorted(",".join(m) for m in moves)
    report["moves"] = {
        "count": len(lines),
        "fingerprint": fingerprint(lines),
        "by_kind": {f"{a} to {b}": n for (a, b), n in Counter(m[1:] for m in moves).most_common()},
    }
    report["_move_lines"] = lines
    if len(lines) != expected.moves:
        out.append(f"{len(lines)} lots moved, expected {expected.moves}")
    if report["moves"]["fingerprint"] != expected.fingerprint:
        out.append(f"moves fingerprint {report['moves']['fingerprint']}, expected {expected.fingerprint}")
        if expected.move_lines is not None:
            here, packed = set(lines), set(expected.move_lines)
            report["moves"]["only_in_production"] = sorted(here - packed)[:20]
            report["moves"]["only_in_the_bundle"] = sorted(packed - here)[:20]

    held = {
        r["key"]: r["c"]
        for r in await conn.fetch(
            r"""
            SELECT regexp_replace(l.tlid, '[[:space:]-]', '', 'g') AS key, MIN(t.c) AS c
            FROM tmp_colours t JOIN flats.lots l ON l.id = t.lot_id
            WHERE t.run_id = $1 AND regexp_replace(l.tlid, '[[:space:]-]', '', 'g') = ANY($2::text[])
            GROUP BY 1
            """,
            to_run,
            list(expected.holds),
        )
    }
    missing = sorted(set(expected.holds) - set(held))
    green = sorted(key for key, c in held.items() if c == 0)
    report["holds"] = {"listed": len(expected.holds), "found": len(held), "green": len(green)}
    if missing:
        out.append(f"{len(missing)} lots of the hold list are not in the run: {missing[:20]}")
    if green:
        out.append(f"{len(green)} lots of the hold list are GREEN: {green[:20]}")
    return out


def _before_writing(run: dict[str, Any], expected: Expected) -> None:
    """What the bundle alone can already say; eight minutes sooner than the rows."""
    if run.get("status") != "candidate":
        raise Stop(f"the bundle's run is {run.get('status')!r}: only a candidate is loaded here (anything else would be live at once)")
    counted = run["counts"].get("colour")
    if len(run["design_keys"]) == 1 and counted is not None:
        shown = {name: counted.get(name, 0) for name in COLOURS}
        if shown != expected.colours:
            raise Stop(f"the bundle counts {shown}, expected {expected.colours}")


async def load_once(
    bundle: Path,
    db_url: str,
    *,
    snapshot_id: int,
    from_run: int,
    expected: Expected,
    reports: Path | None = None,
    dry_run: bool = False,
    rewrite_all_lots: bool = False,
    batch_size: int = 20_000,
) -> dict[str, Any]:
    """Load, check, then save or undo. ``report["committed"]`` says which;
    ``report["stopped"]`` holds every reason it was undone."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.models.flats import FlatsSnapshot
    from app.services.flats_refresh import drift, drift_markdown, run_in_use

    began = time.monotonic()
    report: dict[str, Any] = {
        "dry_run": dry_run,
        "snapshot_id": snapshot_id,
        "from_run": from_run,
        "committed": False,
        "stopped": [],
        "seconds": {},
    }

    def lap(name: str) -> None:
        report["seconds"][name] = round(time.monotonic() - began - sum(report["seconds"].values()), 1)

    if reports is not None:
        reports.mkdir(parents=True, exist_ok=True)
    engine = create_async_engine(db_url.replace("postgresql://", "postgresql+asyncpg://", 1), poolclass=NullPool)
    drift_page: str | None = None
    started = False  # a load refused at the door leaves the last one's reports alone
    try:
        # One session, one connection, one transaction: the loader's raw
        # asyncpg calls and the drift report's queries see the same unsaved rows.
        async with AsyncSession(engine, expire_on_commit=False) as session:
            # SQLAlchemy opens its transaction at its first statement, not
            # before: a raw call made earlier would save itself at once.
            await session.execute(text("SELECT 1"))
            conn = (await (await session.connection()).get_raw_connection()).driver_connection
            if not conn.is_in_transaction():
                raise RuntimeError("no transaction is open; nothing may be written")
            try:
                for limit in _SESSION_LIMITS:
                    await conn.execute(limit)
                if not await conn.fetchval("SELECT pg_try_advisory_xact_lock(hashtext('flats_load_once'))"):
                    raise Stop("another flats_load_once is running")
                run = json.loads((bundle / RUN_FILE).read_text(encoding="utf-8"))
                _before_writing(run, expected)
                snapshot = await session.get(FlatsSnapshot, snapshot_id)
                if snapshot is None or snapshot.status != "current":
                    raise Stop(
                        f"snapshot {snapshot_id} is {'missing' if snapshot is None else snapshot.status}, not the copy "
                        f"in use; a new copy is loaded with flats_load_bridge.py load"
                    )
                in_use = await run_in_use(session, snapshot_id)
                if in_use is None or in_use.id != from_run:
                    raise Stop(f"the run in use is {in_use.id if in_use else None}, not {from_run}")
                there = await conn.fetchrow(
                    "SELECT id, status FROM flats.runs WHERE params->>'source_id' = $1", run["source_id"]
                )
                if there is not None:
                    raise Stop(f"this bundle is already loaded, as run {there['id']} ({there['status']}); nothing to load again")
                catalog = load_catalog(strict=False)
                for key in run["design_keys"]:
                    catalog.get(key)

                started = True
                for name in ("report.json", "drift.md", "moves.csv") if reports is not None else ():
                    (reports / name).unlink(missing_ok=True)  # an earlier try's must not be read as this one's
                try:
                    await _write(
                        conn, bundle, run, catalog, report,
                        snapshot_id=snapshot_id, batch_size=batch_size, changed_lots_only=not rewrite_all_lots,
                    )
                except SystemExit as exc:  # the loader's own refusals
                    raise Stop(str(exc)) from exc
                lap("write")
                stops: list[str] = []
                if report["run_id"] <= from_run:
                    stops.append(f"the new run is {report['run_id']}, not after {from_run}")
                for word in ("blocks", "warnings"):
                    stops += [f"{word[:-1]}: {code} -- {report['checks'][code]['detail']}" for code in report[word]]

                # Without fresh numbers on the new run the reads below, and the
                # Lots page after them, are planned as if it had no rows.
                await conn.execute("ANALYZE flats.lot_results")
                await conn.execute(ANALYZE_LOOKUPS_SQL)
                report["lookups_analyzed"] = True
                lap("analyze")
                stops += await _colour_checks(conn, from_run, report["run_id"], expected, report)
                lap("colours")

                session.expire_all()  # the loader changed the snapshot row under the session
                doc = await drift(session, from_run=from_run, to_run=report["run_id"])
                await session.flush()
                drift_page = drift_markdown(doc)
                report["drift"] = {k: doc[k] for k in ("compared", "moved", "by_cause", "unexplained", "only_in_new", "only_in_old")}
                if doc["unexplained"]:
                    stops.append(f"drift: {doc['unexplained']} moves nothing explains")
                lap("drift")

                # Minutes have passed: nobody may have promoted or rolled back meanwhile.
                in_use = await run_in_use(session, snapshot_id)
                if in_use is None or in_use.id != from_run:
                    stops.append(f"the run in use became {in_use.id if in_use else None} during the load")
                if stops:
                    raise Stop(*stops)
                _write_reports(reports, report, drift_page)  # a full disk stops the load, not the record of it
                if dry_run:
                    await session.rollback()
                    report["rolled_back"] = True
                else:
                    report["saving"] = True
                    await session.commit()
                    del report["saving"]
                    report["committed"] = True
                lap("save")
            except Stop as exc:
                await session.rollback()
                report["rolled_back"] = True
                report["stopped"] = exc.reasons
    finally:
        await engine.dispose()
    if started:
        _write_reports(reports, report, drift_page)
    report.pop("_move_lines", None)
    return report


def _write_reports(reports: Path | None, report: dict[str, Any], drift_page: str | None) -> None:
    if reports is None:
        return
    shown = {k: v for k, v in report.items() if not k.startswith("_")}
    (reports / "report.json").write_text(json.dumps(shown, indent=2, default=str), encoding="utf-8")
    if "_move_lines" in report:
        (reports / "moves.csv").write_text("".join(f"{line}\n" for line in report["_move_lines"]), encoding="utf-8")
    if drift_page is not None:
        (reports / "drift.md").write_text(drift_page, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--snapshot", type=int, required=True, help="flats.snapshots id of the copy in use")
    parser.add_argument("--from-run", type=int, required=True, help="the run in use, which the moves are counted against")
    parser.add_argument("--expect-moves", type=int, required=True, help="lots whose colour must differ from --from-run")
    parser.add_argument("--expect-fingerprint", required=True, help="md5 of those moves (the release recipe, above)")
    parser.add_argument("--expect-colours", required=True, metavar="green=N,yellow=N,red=N", help="lots of each colour in the new run")
    parser.add_argument("--hold-list", type=Path, required=True, help="lots that must be there and not GREEN, one a line")
    parser.add_argument("--expect-holds", type=int, required=True, help="how many lots --hold-list names")
    parser.add_argument("--moves-list", type=Path, default=None, help="the packed fingerprint file: names the lots a mismatch is about")
    parser.add_argument("--reports", type=Path, default=None, help="directory for report.json, drift.md and moves.csv, saved or not")
    parser.add_argument("--dry-run", action="store_true", help="make every check, then undo the load even if all pass")
    parser.add_argument("--rewrite-all-lots", action="store_true", help="write every lot row again, not only those the bundle changes")
    parser.add_argument("--db-url", default=None, help="default: app settings' database_url")
    parser.add_argument("--batch-size", type=int, default=20_000)
    args = parser.parse_args(argv)

    db_url = args.db_url
    if db_url is None:
        from app.config import settings

        db_url = settings.database_url
    report: dict[str, Any] = {}
    try:
        expected = read_expected(
            moves=args.expect_moves,
            fingerprint_md5=args.expect_fingerprint,
            colours=args.expect_colours,
            hold_list=args.hold_list,
            holds=args.expect_holds,
            moves_list=args.moves_list,
        )
        report = asyncio.run(
            load_once(
                args.bundle,
                db_url,
                snapshot_id=args.snapshot,
                from_run=args.from_run,
                expected=expected,
                reports=args.reports,
                dry_run=args.dry_run,
                rewrite_all_lots=args.rewrite_all_lots,
                batch_size=args.batch_size,
            )
        )
    except Stop as exc:
        report = {"committed": False, "stopped": exc.reasons}
    print(json.dumps(report, indent=2, default=str), flush=True)  # before the verdict, in a log that takes both
    if report["stopped"]:
        print("NOTHING LOADED. " + "\n  ".join(["Stopped on:", *report["stopped"]]), file=sys.stderr)
        return 1
    if report["committed"]:
        print(f"LOADED as run {report['run_id']}, every check passed; a candidate, not live until it is promoted", file=sys.stderr)
    else:
        print("DRY RUN: every check passed, nothing was kept", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
