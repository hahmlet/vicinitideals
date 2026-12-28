"""Promote a refreshed county copy, roll one back, or read the verdict drift first.

The refresh runbook (``docs/ops/flats-county-refresh.md``) ends here. A
candidate run has been loaded beside the copy in use; the delta summary and
the gate checks are on its snapshot row. This script writes the third
report, reads the gate, and does the one flip Steph's rule governs:

    "Me, when clean; you, when warned."  (2026-09-19)

A clean gate -- every check quiet, both reports present, no unexplained
verdict move -- may be promoted by the agent on that standing word. A gate
with anything standing waits for Steph, or is promoted over with a written
reason that the row keeps.

One row warns without standing in the way (Steph, 2026-09-22): a zone code
nobody has ruled on. It prints ``??`` instead of ``!!``, the gate still reads
clean, and the agent promotes and writes the code down within the week --
only that code's lots sit, as a new zone under evaluation, while the rest of
the county goes live.

Usage (inside the api container):

    python scripts/flats_promote.py status
    python scripts/flats_promote.py drift --from-run 2 --to-run 4 [--out /app/data/flats/reports/2026-09-18/drift.md]
    python scripts/flats_promote.py promote --snapshot 3 --by "agent, standing word 2026-09-19" [--override "..."] [--dry-run]
    python scripts/flats_promote.py promote --run 12 --by "agent, standing word 2026-09-19" [--override "..."] [--dry-run]
    python scripts/flats_promote.py rollback --by "Steph" --reason "..." [--dry-run]
    python scripts/flats_promote.py rollback --run 12 --by "Steph" --reason "..." [--dry-run]
    python scripts/flats_promote.py prune [--keep 1] [--dry-run]
    python scripts/flats_promote.py prune-runs [--keep 3] [--write]

``drift`` stores its report on the candidate's snapshot (``report.drift``)
and prints it; ``promote`` refuses a standing gate unless ``--override``
says why; ``rollback`` puts the previous copy back in use; ``prune`` drops
the lot rows of retired copies older than the ``--keep`` most recent, so the
database holds the copy in use, the one before it, and any candidates;
``prune-runs`` drops the results of every complete run but the ``--keep``
newest (Steph, 2026-10-01: keep the last 3) and retires them, then clears the
Lots page's lookup rows ("Works as" and best colours) of every dropped run,
earlier ones included, in batches.
``prune-runs`` is a dry run unless ``--write`` is given.

A re-screen of the copy in use (the rules or the screen changed, the ground
did not) is a candidate RUN on the current copy, not a candidate copy:
``drift --from-run <in use> --to-run <new>`` reads it against the run in
use, ``promote --run <new>`` makes it the Lots pages' default through the
same gate (the run it replaces stays reachable by ``?run=``), and
``rollback --run <new>`` puts the earlier run back.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config import settings  # noqa: E402
from app.models.flats import FlatsRun, FlatsSnapshot  # noqa: E402
from app.services.flats_refresh import (  # noqa: E402
    LOOKUP_TABLES,
    PromotionBlocked,
    PromotionError,
    candidate_run,
    clear_lookup,
    drift,
    drift_markdown,
    gate,
    lookup_leftovers,
    promote,
    promote_run,
    prune,
    prune_runs,
    rollback,
    rollback_run,
)


def _mark(row: dict) -> str:
    """Two characters per gate row: it blocks, it only warns, or it is quiet."""
    if row["blocking"]:
        return "!!"
    return "??" if row["tripped"] else "ok"


def _verdict(rows: list[dict], *, it: bool = False) -> str:
    """The one line above the gate: what the agent may do with it.

    A warn-only row (a zone code nobody has ruled on) is said out loud and
    still leaves the gate clean -- Steph, 2026-09-22.
    """
    standing = [g["code"] for g in rows if g["blocking"]]
    warned = [g["code"] for g in rows if g["tripped"] and not g["blocking"]]
    if standing:
        return "WARNED -- " + ", ".join(standing) + "; Steph reads the report"
    clean = f"clean -- the agent may promote {'it ' if it else ''}on the standing word"
    return clean + (f" (warned, not held: {', '.join(warned)})" if warned else "")


async def _status(session: AsyncSession) -> int:
    snapshots = (
        await session.execute(select(FlatsSnapshot).order_by(FlatsSnapshot.snapshot_date.desc(), FlatsSnapshot.id.desc()))
    ).scalars().all()
    runs = (await session.execute(select(FlatsRun).order_by(FlatsRun.id.desc()))).scalars().all()
    if not snapshots:
        print("no snapshots registered")
        return 0
    for snap in snapshots:
        counts = snap.counts or {}
        print(
            f"snapshot {snap.id:>3}  {snap.snapshot_date.isoformat()}  {snap.host:<5} {snap.status:<10} "
            f"RLIS {snap.rlis_release or '?':<8} lots {counts.get('lots') or 0:>8,}  measured {counts.get('measured') or 0:>8,}"
            + (f"  promoted {snap.promoted_at.date().isoformat()} by {snap.promoted_by}" if snap.promoted_at else "")
        )
        for run in runs:
            if run.snapshot_id == snap.id:
                print(
                    f"    run {run.id:>3}  {run.status:<10} rules {run.rules_version or '?'}  code {run.code_version or '?'}"
                    f"  screen {run.screen_version or '?'}  source {(run.params or {}).get('source_id') or '?'}"
                )
        if snap.status == "candidate":
            print("    gate: " + _verdict(gate(snap)))
            for g in gate(snap):
                print(f"      {_mark(g)} {g['code']:<18} {g['detail']}")
        elif snap.status == "current":
            rerun = await candidate_run(session, snap.id)
            if rerun is not None:
                print(f"    re-screen waiting: run {rerun.id}; gate " + _verdict(gate(snap, rerun), it=True))
                for g in gate(snap, rerun):
                    print(f"      {_mark(g)} {g['code']:<18} {g['detail']}")
    return 0


async def _drift(session: AsyncSession, args: argparse.Namespace) -> int:
    try:
        doc = await drift(session, from_run=args.from_run, to_run=args.to_run, examples=args.examples)
    except PromotionError as exc:
        print(f"refused: {exc}")
        return 2
    md = drift_markdown(doc)
    print(md)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(md, encoding="utf-8")
        print(f"wrote {args.out}")
    if args.dry_run:
        await session.rollback()
        print("dry run, rolled back (the report was not stored)")
    else:
        await session.commit()
        print(f"stored on snapshot {doc['to_snapshot']} as report.drift")
    return 0


async def _promote_run(session: AsyncSession, args: argparse.Namespace) -> int:
    try:
        done = await promote_run(session, args.run, by=args.by, override=args.override)
    except PromotionBlocked as exc:
        print(f"refused: {exc}")
        run = await session.get(FlatsRun, args.run)
        snap = await session.get(FlatsSnapshot, run.snapshot_id) if run is not None and run.snapshot_id else None
        if snap is not None:
            for g in gate(snap, run):
                print(f"  {_mark(g)} {g['code']:<18} {g['detail']}")
        return 3
    except PromotionError as exc:
        print(f"refused: {exc}")
        return 2
    print(
        f"run {done.run.id} is complete and the Lots pages' default on snapshot {done.snapshot.id} "
        f"({done.snapshot.snapshot_date.isoformat()}, the copy in use)"
        + (f"; run {done.previous.id} stays reachable by ?run=" if done.previous else "")
    )
    if done.blocks:
        print(f"promoted OVER {', '.join(done.blocks)} by {done.by}: {args.override}")
    else:
        print(f"gate clean; promoted by {done.by}")
    if args.dry_run:
        await session.rollback()
        print("dry run, rolled back")
    else:
        await session.commit()
    return 0


async def _promote(session: AsyncSession, args: argparse.Namespace) -> int:
    if args.run is not None:
        return await _promote_run(session, args)
    try:
        done = await promote(session, args.snapshot, by=args.by, override=args.override)
    except PromotionBlocked as exc:
        print(f"refused: {exc}")
        snap = await session.get(FlatsSnapshot, args.snapshot)
        if snap is not None:
            for g in gate(snap):
                print(f"  {_mark(g)} {g['code']:<18} {g['detail']}")
        return 3
    except PromotionError as exc:
        print(f"refused: {exc}")
        return 2
    print(
        f"snapshot {done.snapshot.id} ({done.snapshot.snapshot_date.isoformat()}) is the copy in use; "
        f"run {done.run.id} is complete and the Lots pages' default"
    )
    if done.previous is not None:
        print(f"snapshot {done.previous.id} ({done.previous.snapshot_date.isoformat()}) retired; its run stays reachable by ?run=")
    if done.blocks:
        print(f"promoted OVER {', '.join(done.blocks)} by {done.by}: {args.override}")
    else:
        print(f"gate clean; promoted by {done.by}")
    print(f"{done.flagged:,} review decisions marked 'look again'")
    if args.dry_run:
        await session.rollback()
        print("dry run, rolled back")
    else:
        await session.commit()
    return 0


async def _rollback(session: AsyncSession, args: argparse.Namespace) -> int:
    if args.run is not None:
        try:
            undone = await rollback_run(session, args.run, by=args.by, reason=args.reason)
        except PromotionError as exc:
            print(f"refused: {exc}")
            return 2
        print(
            f"run {undone.demoted.id} is a candidate again; run {undone.restored.id} is the Lots pages' default "
            f"on snapshot {undone.snapshot.id} ({undone.snapshot.snapshot_date.isoformat()})"
        )
        if args.dry_run:
            await session.rollback()
            print("dry run, rolled back")
        else:
            await session.commit()
        return 0
    try:
        done = await rollback(session, by=args.by, reason=args.reason)
    except PromotionError as exc:
        print(f"refused: {exc}")
        return 2
    print(
        f"snapshot {done.restored.id} ({done.restored.snapshot_date.isoformat()}) is the copy in use again; "
        f"snapshot {done.demoted.id} ({done.demoted.snapshot_date.isoformat()}) is a candidate"
        + (f" and run {done.demoted_run.id} with it" if done.demoted_run else "")
    )
    if args.dry_run:
        await session.rollback()
        print("dry run, rolled back")
    else:
        await session.commit()
    return 0


async def _prune(session: AsyncSession, args: argparse.Namespace) -> int:
    pruned = await prune(session, keep=args.keep)
    if not pruned:
        print("nothing to prune")
    for row in pruned:
        print(f"snapshot {row['snapshot_id']} ({row['snapshot_date']}): {row['lots']:,} lot rows dropped, {row['runs']} runs retired")
    if args.dry_run:
        await session.rollback()
        print("dry run, rolled back")
    else:
        await session.commit()
        if pruned:
            print("run VACUUM (FULL, ANALYZE) flats.lots; VACUUM (FULL, ANALYZE) flats.lot_results; to give the space back")
    return 0


async def _prune_runs(session: AsyncSession, args: argparse.Namespace) -> int:
    pruned = await prune_runs(session, keep=args.keep)
    if not pruned:
        print("nothing to prune")
    for row in pruned:
        print(f"run {row['run_id']} (snapshot {row['snapshot_id']}): {row['results']:,} results dropped, retired")
    # Read with the runs above already retired, so a dry run counts theirs too.
    leftovers = {table: await lookup_leftovers(session, table) for table in LOOKUP_TABLES}
    for table, rows in leftovers.items():
        for row in rows:
            print(f"run {row['run_id']}: {row['rows']:,} {LOOKUP_TABLES[table]} rows of a dropped run to clear")
    if not args.write:
        await session.rollback()
        print("DRY RUN, rolled back: nothing was deleted. Add --write to do it.")
        return 0
    await session.commit()
    for table, rows in leftovers.items():
        for row in rows:
            cleared = await clear_lookup(session, table, row["run_id"])
            print(f"run {row['run_id']}: {cleared:,} {LOOKUP_TABLES[table]} rows cleared")
    if pruned:
        print("run VACUUM (FULL, ANALYZE) flats.lot_results; to give the space back")
    for table, rows in leftovers.items():
        if rows:
            print(f"run VACUUM (ANALYZE) flats.{table}; so the space is used again")
    return 0


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db-url", default=settings.database_url)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="every snapshot, its runs, and the gate on each candidate")

    dr = sub.add_parser("drift", help="compare the run in use with a candidate run and store the report")
    dr.add_argument("--from-run", type=int, required=True, help="the run in use (the Lots pages' default)")
    dr.add_argument("--to-run", type=int, required=True, help="the candidate run")
    dr.add_argument("--examples", type=int, default=20, help="unexplained moves to list")
    dr.add_argument("--out", type=Path, help="also write the report as markdown here")
    dr.add_argument("--dry-run", action="store_true")

    pr = sub.add_parser("promote", help="make a candidate copy the copy in use, or a re-screen the run in use")
    which = pr.add_mutually_exclusive_group(required=True)
    which.add_argument("--snapshot", type=int, help="the candidate copy")
    which.add_argument("--run", type=int, help="a candidate run on the copy in use (a re-screen)")
    pr.add_argument("--by", required=True, help='who: "Steph" or "agent, standing word 2026-09-19"')
    pr.add_argument("--override", default=None, help="promote over a standing gate, with this reason (Steph's call)")
    pr.add_argument("--dry-run", action="store_true")

    rb = sub.add_parser("rollback", help="put the previous copy back in use, or (--run) the run before a re-screen")
    rb.add_argument("--run", type=int, default=None, help="undo a re-screen's promotion: this run back to candidate")
    rb.add_argument("--by", required=True)
    rb.add_argument("--reason", required=True)
    rb.add_argument("--dry-run", action="store_true")

    pn = sub.add_parser("prune", help="drop the lot rows of retired copies older than the most recent --keep")
    pn.add_argument("--keep", type=int, default=1, help="retired copies to keep whole (default 1: the one before the copy in use)")
    pn.add_argument("--dry-run", action="store_true")

    pr_runs = sub.add_parser("prune-runs", help="drop the results of every complete run but the newest --keep")
    pr_runs.add_argument("--keep", type=int, default=3, help="complete runs to keep whole (default 3, Steph 2026-10-01)")
    how = pr_runs.add_mutually_exclusive_group()
    how.add_argument("--write", action="store_true", help="do it (default is a dry run)")
    how.add_argument("--dry-run", action="store_true", help="the default: say what would go, delete nothing")

    args = parser.parse_args(argv)
    engine = create_async_engine(args.db_url, echo=False, future=True)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with Session() as session:
            if args.command == "status":
                return await _status(session)
            if args.command == "drift":
                return await _drift(session, args)
            if args.command == "promote":
                return await _promote(session, args)
            if args.command == "rollback":
                return await _rollback(session, args)
            if args.command == "prune-runs":
                return await _prune_runs(session, args)
            return await _prune(session, args)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
