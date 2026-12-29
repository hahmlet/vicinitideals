"""Fill ``flats.lot_flags`` for runs loaded before the table existed (FOLLOWUPS 594).

The Lots page's "State waiver", "Windows" and "Only tight fits" filters read this
table; the bridge loader fills it for every new run. Writes only
``flats.lot_flags`` and ``flats.runs.lot_flag_codes``. Dry run by default:

    python scripts/flats_backfill_lot_flags.py            # prints the runs it would fill
    python scripts/flats_backfill_lot_flags.py --write
    python scripts/flats_backfill_lot_flags.py --write --run 172

Fills the runs the pages can show (complete or candidate) that were not filled
for every code of today, the newest first, unless ``--run`` names them. One
transaction a run; pages go on reading. Safe to run again.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.services import flats_lot_flags  # noqa: E402

LACKING_SQL = (
    "SELECT id FROM flats.runs WHERE status IN ('complete', 'candidate') "
    "AND NOT COALESCE(lot_flag_codes @> $1::text[], false) ORDER BY id DESC"
)


def _dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def backfill(db_url: str, run_ids: list[int] | None = None, *, write: bool = False) -> dict[str, Any]:
    """Fill each run that lacks rows (or each one named); returns counts per run."""
    import asyncpg

    report: dict[str, Any] = {"write": write, "runs": {}}
    conn = await asyncpg.connect(_dsn(db_url))
    try:
        targets = run_ids or [r["id"] for r in await conn.fetch(LACKING_SQL, list(flats_lot_flags.CODES))]
        for run_id in targets:
            entry: dict[str, Any] = {}
            if write:
                started = time.monotonic()
                async with conn.transaction():
                    entry["written"] = await flats_lot_flags.refresh(conn, run_id)
                entry["seconds"] = round(time.monotonic() - started, 1)
            report["runs"][run_id] = entry
        if write and targets:
            await conn.execute("ANALYZE flats.lot_flags")
    finally:
        await conn.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", type=int, action="append", help="flats.runs id (repeatable); default: runs not filled")
    parser.add_argument("--write", action="store_true", help="write the rows (default is a dry run)")
    parser.add_argument("--db-url", default=None, help="default: the app settings database_url")
    args = parser.parse_args(argv)
    db_url = args.db_url
    if db_url is None:
        from app.config import settings

        db_url = settings.database_url
    print(json.dumps(asyncio.run(backfill(db_url, args.run, write=args.write)), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
