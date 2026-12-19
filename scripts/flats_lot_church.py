"""Church land onto a county copy: load ``flats.ingest.church``'s reading into ``flats.lot_church``.

FOLLOWUPS 293. A TAG, never a colour: churches are not institutional land
(Steph 2026-10-06). Steph filters the Lots page on it, and a church lot is
never put on hold from the scans (:mod:`flats.ingest.sleep`). Matches on
``(snapshot_id, county, tlid)``; replaces the snapshot's rows; no lot, result
or run is touched.

Usage::

    # on LXC 137: the reading, from the snapshot's osm_worship and the copy's lot table
    python -m flats.ingest.church --lots <normalized>/lots.parquet --sources <snapshot> --out data/flats/church/<tag>
    # copy the folder to VM 114's /root/stacks/vicinitideals/data/flats/church/<tag>, then
    docker compose run --rm api python scripts/flats_lot_church.py load \\
        --church /app/data/flats/church/<tag> --snapshot <flats.snapshots id> [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flats.ingest.church import COLUMNS, read  # noqa: E402


def _dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def _records(path: Path) -> list[tuple[Any, ...]]:
    frame = read(path)
    assert frame is not None
    frame = frame[list(COLUMNS)].astype(object).where(frame[list(COLUMNS)].notna(), None)
    return [
        (str(r["county"]), str(r["TLID"]), str(r["how"]), None if r["share"] is None else float(r["share"]),
         None if r["source"] is None else str(r["source"])[:80], None if r["name"] is None else str(r["name"])[:255],
         None if r["religion"] is None else str(r["religion"])[:60])
        for r in frame.to_dict("records")
    ]


async def load(church_dir: Path, db_url: str, *, snapshot_id: int, dry_run: bool = False) -> dict[str, Any]:
    """Replace ``flats.lot_church`` for one snapshot from a church reading."""
    import asyncpg

    records = _records(church_dir)
    report: dict[str, Any] = {"snapshot_id": snapshot_id, "dry_run": dry_run, "file_rows": len(records)}
    conn = await asyncpg.connect(_dsn(db_url))
    try:
        tx = conn.transaction()
        await tx.start()
        try:
            if await conn.fetchrow("SELECT id FROM flats.snapshots WHERE id = $1", snapshot_id) is None:
                raise SystemExit(f"no flats.snapshots row {snapshot_id}")
            await conn.execute(
                "CREATE TEMP TABLE tmp_church (county text, tlid text, how text, share double precision, "
                "source text, name text, religion text) ON COMMIT DROP"
            )
            if records:
                await conn.copy_records_to_table(
                    "tmp_church", records=records, columns=["county", "tlid", "how", "share", "source", "name", "religion"]
                )
            report["removed"] = int(
                (await conn.execute("DELETE FROM flats.lot_church WHERE snapshot_id = $1", snapshot_id)).split()[-1]
            )
            # The lot table pads some TLIDs; the reading strips them. Match both ways.
            status = await conn.execute(
                """
                INSERT INTO flats.lot_church (lot_id, snapshot_id, how, share, source, name, religion)
                SELECT l.id, l.snapshot_id, t.how, t.share, t.source, t.name, t.religion
                FROM tmp_church t
                JOIN flats.lots l ON l.snapshot_id = $1 AND l.county = t.county AND rtrim(l.tlid) = t.tlid
                ON CONFLICT (lot_id) DO NOTHING
                """,
                snapshot_id,
            )
            report["written"] = int(status.split()[-1])
            report["file_rows_without_a_lot"] = len(records) - report["written"]
            hows = await conn.fetch(
                "SELECT how, count(*)::int AS n FROM flats.lot_church WHERE snapshot_id = $1 GROUP BY how ORDER BY how",
                snapshot_id,
            )
            report["by_how"] = {r["how"]: r["n"] for r in hows}
        except BaseException:
            await tx.rollback()
            raise
        if dry_run:
            await tx.rollback()
        else:
            await tx.commit()
    finally:
        await conn.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    ld = sub.add_parser("load", help="replace one snapshot's flats.lot_church rows (needs asyncpg)")
    ld.add_argument("--church", type=Path, required=True, help="a flats.ingest.church output folder (church.parquet)")
    ld.add_argument("--snapshot", type=int, required=True, help="flats.snapshots id the lots belong to")
    ld.add_argument("--db-url", default=None, help="default: app settings' database_url")
    ld.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    db_url = args.db_url
    if db_url is None:
        from app.config import settings

        db_url = settings.database_url
    report = asyncio.run(load(args.church, db_url, snapshot_id=args.snapshot, dry_run=args.dry_run))
    print(json.dumps(report, indent=2, default=str))
    return 0 if report.get("written") else 1


if __name__ == "__main__":
    sys.exit(main())
