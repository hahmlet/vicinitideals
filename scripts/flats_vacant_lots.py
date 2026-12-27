"""Check the lots the building map calls vacant, and price them off nearby land sales.

FOLLOWUPS 550 (:mod:`flats.ingest.vacant`). LABELS, never a colour. ``load``
takes every lot of one county copy whose ``flats.lot_occupancy`` label is
``vacant``, judges it against the newer records in ``data/flats/vacant``
(tax roll, permits, demolitions, parking and playground outlines, and photos
somebody read), works out the nearby-sales figure, and replaces that copy's
rows of ``flats.lot_vacant``. It reads lots, labels and prices and writes
nothing else. Run it after ``flats_lot_occupancy.py load`` and after each new
county copy.

Usage (in the api container)::

    docker compose run --rm api python scripts/flats_vacant_lots.py load \\
        --snapshot <flats.snapshots id> [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from flats.ingest import vacant  # noqa: E402

DATA_DIR = REPO_ROOT / "data" / "flats" / "vacant"
EVIDENCE_FILE = "evidence_2026-12.csv.gz"
SALES_FILE = "land_sales_2026-12.csv"
PHOTO_FILE = "photo_reads.csv"
CHECKED_ON = date(2026, 12, 27)
SOURCE = "Metro tax lots of November 2026, land sales to August 2026, city permits, OpenStreetMap, 2025 aerial photos"

COLUMNS = (
    "lot_id", "snapshot_id", "status", "reason", "parking", "next_door", "near_amount", "near_low", "near_high",
    "near_count", "near_miles", "near_as_of", "agrees", "source", "checked_on",
)

LOTS_SQL = """
SELECT l.id, l.county, l.tlid, l.zone, l.area_sqft, p.amount,
       ST_X(ST_Centroid(l.geom)) AS x, ST_Y(ST_Centroid(l.geom)) AS y
FROM flats.lot_occupancy o
JOIN flats.lots l ON l.id = o.lot_id
LEFT JOIN flats.lot_prices p ON p.lot_id = l.id
WHERE o.snapshot_id = $1 AND o.label = 'vacant'
ORDER BY l.id
"""

Key = tuple[str, str]


def _dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def _by_lot(path: Path) -> dict[Key, dict[str, str]]:
    opened = gzip.open(path, "rt", newline="", encoding="utf-8") if path.suffix == ".gz" else path.open(newline="", encoding="utf-8")
    with opened as fh:
        return {(r["county"], r["tlid"]): r for r in csv.DictReader(fh)}


def read_sales(path: Path) -> dict[str, list[vacant.Sale]]:
    """The land sales by county."""
    out: dict[str, list[vacant.Sale]] = defaultdict(list)
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[r["county"]].append(
                vacant.Sale(
                    float(r["x"]), float(r["y"]), float(r["area_sqft"]), float(r["price"]), int(r["ym"]),
                    int(r["zone_class"]), f"{r['county']}|{r['tlid']}",
                )
            )
    return out


def rows_for(
    lots: Sequence[Mapping[str, Any]],
    snapshot_id: int,
    evidence: Mapping[Key, Mapping[str, str]],
    photos: Mapping[Key, Mapping[str, str]],
    sales: Mapping[str, Sequence[vacant.Sale]],
) -> list[tuple[Any, ...]]:
    """One ``flats.lot_vacant`` row per lot. A lot that turned out not vacant is
    not priced: land sales say nothing about a lot with a building on it."""
    newest = max((s.ym for of_county in sales.values() for s in of_county), default=0)
    out = []
    for lot in lots:
        key = (lot["county"], lot["tlid"])
        said = vacant.judge(lot["county"], evidence.get(key), photos.get(key))
        near = None
        if said.status != "not_vacant" and lot["x"] is not None:
            near = vacant.nearby(
                lot["x"], lot["y"], float(lot["area_sqft"] or 0), lot["zone"], sales.get(lot["county"], ()),
                as_of_ym=newest, lot="|".join(key),
            )
        figure = (
            (round(near.amount, 2), round(near.low, 2), round(near.high, 2), near.count, round(near.miles, 2), near.as_of)
            if near
            else (None,) * 6
        )
        out.append(
            (lot["id"], snapshot_id, said.status, said.reason, said.parking, said.next_door, *figure,
             vacant.agrees(lot["amount"], near.amount) if near else None, SOURCE, CHECKED_ON)
        )
    return out


async def load(db_url: str, *, snapshot_id: int, data_dir: Path = DATA_DIR, dry_run: bool = False) -> dict[str, Any]:
    """Replace ``flats.lot_vacant`` for one county copy."""
    import asyncpg

    evidence, photos = _by_lot(data_dir / EVIDENCE_FILE), _by_lot(data_dir / PHOTO_FILE)
    sales = read_sales(data_dir / SALES_FILE)
    conn = await asyncpg.connect(_dsn(db_url))
    try:
        if await conn.fetchval("SELECT 1 FROM flats.snapshots WHERE id = $1", snapshot_id) is None:
            raise SystemExit(f"no flats.snapshots row {snapshot_id}")
        rows = rows_for(await conn.fetch(LOTS_SQL, snapshot_id), snapshot_id, evidence, photos, sales)
        if not rows:
            raise SystemExit(f"copy {snapshot_id} has no lot labelled vacant; run flats_lot_occupancy.py load first")
        report: dict[str, Any] = {
            "snapshot_id": snapshot_id,
            "dry_run": dry_run,
            "lots": len(rows),
            "status": dict(Counter(r[2] for r in rows)),
            "reasons": dict(Counter(r[3] for r in rows)),
            "parking": sum(r[4] for r in rows),
            "priced_off_nearby_sales": sum(r[6] is not None for r in rows),
            "agrees": sum(r[12] is True for r in rows),
            "disagrees": sum(r[12] is False for r in rows),
        }
        if not dry_run:
            async with conn.transaction():
                gone = await conn.execute("DELETE FROM flats.lot_vacant WHERE snapshot_id = $1", snapshot_id)
                report["removed"] = int(gone.split()[-1])
                await conn.copy_records_to_table("lot_vacant", schema_name="flats", records=rows, columns=list(COLUMNS))
                report["written"] = len(rows)
    finally:
        await conn.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    ld = sub.add_parser("load", help="replace one county copy's flats.lot_vacant rows (needs asyncpg)")
    ld.add_argument("--snapshot", type=int, required=True, help="flats.snapshots id the lots belong to")
    ld.add_argument("--db-url", default=None, help="default: app settings' database_url")
    ld.add_argument("--dry-run", action="store_true", help="work it out and report, write nothing")
    args = parser.parse_args(argv)
    db_url = args.db_url
    if db_url is None:
        from app.config import settings

        db_url = settings.database_url
    print(json.dumps(asyncio.run(load(db_url, snapshot_id=args.snapshot, dry_run=args.dry_run)), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
