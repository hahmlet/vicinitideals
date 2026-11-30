"""Fill empty Crexi listing facts (units, sqft, lot size, stories, ...) from
already-stored raw_json. No new API calls.

Crexi stopped sending ``summaryDetails`` around 2026-09-11; the same facts
moved to a label-keyed ``details`` dict the mapper did not read, so every
Crexi row since then landed with no units / building sqft / lot size. The
mapper now reads ``details`` (and the short "| 23 Units" description). This
script re-derives each Crexi row from its stored raw_json and fills only
columns that are currently NULL — it never overwrites a value.

Run (dry run first):
    docker exec vicinitideals-api python scripts/backfill_crexi_details.py
    docker exec vicinitideals-api python scripts/backfill_crexi_details.py --write
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from collections import Counter
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import AsyncSessionLocal  # noqa: E402
from app.models.scraped_listing import ScrapedListing  # noqa: E402
from app.tasks.scraper import _build_listing_values  # noqa: E402

# ORM attribute -> key in _build_listing_values output
FIELDS: dict[str, str] = {
    "unit_count": "units",
    "building_sqft": "gba_sqft",
    "net_rentable_sqft": "net_rentable_sqft",
    "lot_sqft": "lot_sqft",
    "year_built": "year_built",
    "year_renovated": "year_renovated",
    "stories": "stories",
    "buildings": "buildings",
    "parking_spaces": "parking_spaces",
    "zoning": "zoning",
    "class_": "class_",
    "apn": "apn",
    "apn_normalized": "apn_normalized",
    "occupancy_pct": "occupancy_pct",
    "tenancy": "tenancy",
    "asking_price": "asking_price",
    "asking_cap_rate_pct": "cap_rate",
    "noi": "noi",
    "price_per_sqft": "price_per_sqft",
    "price_per_unit": "price_per_unit",
    "price_per_sqft_land": "price_per_sqft_land",
    "sale_condition": "sale_condition",
    "ownership": "ownership",
}


async def main(write: bool) -> int:
    filled: Counter[str] = Counter()
    rows_touched = 0
    async with AsyncSessionLocal() as session:
        listings = (
            await session.execute(select(ScrapedListing).where(ScrapedListing.source == "crexi"))
        ).scalars().all()
        for listing in listings:
            raw = listing.raw_json
            if not isinstance(raw, dict):
                continue
            try:
                values = _build_listing_values(source="crexi", ingest_job_id=uuid.uuid4(), listing_payload=raw)
            except Exception as exc:  # noqa: BLE001
                print(f"skip {listing.id}: {exc}")
                continue
            touched = False
            for attr, key in FIELDS.items():
                if not hasattr(listing, attr) or getattr(listing, attr) is not None:
                    continue
                new = values.get(key)
                if new in (None, "", []):
                    continue
                filled[attr] += 1
                touched = True
                if write:
                    setattr(listing, attr, new)
            rows_touched += touched
        if write:
            await session.commit()
    print(f"{'WROTE' if write else 'DRY RUN'}: {len(listings)} crexi rows, {rows_touched} gained data")
    for attr, n in filled.most_common():
        print(f"  {attr}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--write" in sys.argv)))
