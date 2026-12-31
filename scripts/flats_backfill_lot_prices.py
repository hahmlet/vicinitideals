"""Fill ``flats.lot_prices`` for county copies loaded before the table existed.

The Lots page's price-per-home filter and sort read this table (FOLLOWUPS 66).
The bridge loader fills it for every new bundle; this one-shot fills a copy that
is already live, and refreshes it after a rules change moves a zone's cap. It
writes only ``flats.lot_prices`` -- no lot, result or run is touched --
and each snapshot is one transaction, so a failure leaves the table as it was.

    python scripts/flats_backfill_lot_prices.py --snapshot 3 --snapshot 4 --dry-run
    python scripts/flats_backfill_lot_prices.py --snapshot 3 --snapshot 4

Run it after migration 0145 to fill the cap and net-area columns, after 0175 to
fill the recent sales, and after 0177 and each load of the county accounts, the
occupancy labels or the new-home permits, which it reads (FOLLOWUPS 636). Safe to
run again.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from flats.ingest import lot_prices  # noqa: E402


def _dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def backfill(db_url: str, snapshot_ids: list[int], *, dry_run: bool = False) -> dict[str, Any]:
    """Write the price row of every lot in each snapshot; returns counts."""
    import asyncpg

    caps = lot_prices.current_caps()
    report: dict[str, Any] = {"dry_run": dry_run, "zone_caps": len(caps), "snapshots": {}}
    conn = await asyncpg.connect(_dsn(db_url))
    try:
        for snapshot_id in snapshot_ids:
            try:
                async with conn.transaction():
                    written = await lot_prices.refresh(conn, snapshot_id, caps)
                    lots = await conn.fetchval("SELECT count(*) FROM flats.lots WHERE snapshot_id = $1", snapshot_id)
                    stored = await conn.fetchrow(
                        "SELECT count(*)::int AS rows, count(amount)::int AS priced, "
                        "count(cap_du_per_acre)::int AS capped, "
                        "count(cap_max_units)::int AS max_units_capped, "
                        "count(*) FILTER (WHERE cap_du_per_acre_net)::int AS net_density_capped, "
                        "count(net_area_sqft)::int AS with_net_area, "
                        "count(recent_sale)::int AS sold_lately, "
                        "count(*) FILTER (WHERE recent_sale > amount)::int AS sold_above_county_value, "
                        "count(older_sale)::int AS sold_before_that, "
                        "count(*) FILTER (WHERE county_now > COALESCE(amount, 0))::int AS county_newest_is_higher, "
                        "count(price_note)::int AS with_a_caution "
                        "FROM flats.lot_prices WHERE snapshot_id = $1",
                        snapshot_id,
                    )
                    if stored["rows"] != lots:
                        raise SystemExit(f"VERIFY FAILED: snapshot {snapshot_id} has {lots} lots, {stored['rows']} price rows")
                    unknown = await conn.fetch(
                        "SELECT unknown_why, count(*)::int FROM flats.lot_prices "
                        "WHERE snapshot_id = $1 AND unknown_why IS NOT NULL GROUP BY 1 ORDER BY 1",
                        snapshot_id,
                    )
                    report["snapshots"][snapshot_id] = {
                        "lots": lots, "written": written, **dict(stored), "unknown": {r[0]: r[1] for r in unknown},
                    }
                    if dry_run:
                        raise _DryRun
            except _DryRun:
                report["snapshots"][snapshot_id]["rolled_back"] = True
    finally:
        await conn.close()
    return report


class _DryRun(Exception):
    pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--snapshot", type=int, action="append", required=True, help="flats.snapshots id (repeatable)")
    parser.add_argument("--db-url", default=None, help="default: app settings' database_url")
    parser.add_argument("--dry-run", action="store_true", help="do the work in a transaction and roll it back")
    args = parser.parse_args(argv)
    db_url = args.db_url
    if db_url is None:
        from app.config import settings

        db_url = settings.database_url
    print(json.dumps(asyncio.run(backfill(db_url, args.snapshot, dry_run=args.dry_run)), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
