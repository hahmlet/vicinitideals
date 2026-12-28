"""Load what the second-building check found into ``flats.lot_homes``.

FOLLOWUPS 561. The check itself runs on the scan machines (``python -m
flats.ingest.quadfit ... --second-building --tlid-file <lots>``) and leaves
``second_building.parquet``: 8 homes or 4, and why, for each lot it was given.
``export`` writes that as a file the api container can read (it holds no
parquet reader). ``load`` replaces one county copy's rows of ``flats.lot_homes``
with it. It reads the lots and writes nothing else: no lot, result, run or colour.

Every lot in the file must be in the copy, in the same zone, and an 8 must be the
size it was when looked at; otherwise nothing is written. Run it again after a
new county copy or a new second-building run. Until then the lots of a new copy
read as four homes.

Usage (``export`` where the run is, ``load`` in the api container)::

    python scripts/flats_second_buildings.py export --file second_building.parquet --out second_building.csv.gz
    docker compose run --rm api python scripts/flats_second_buildings.py load \\
        --file second_building.csv.gz --snapshot <flats.snapshots id> \\
        --code-sha <commit> --checked-on 2026-12-28 [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from flats.score import second_building as rules8  # noqa: E402

COLUMNS = (
    "lot_id", "snapshot_id", "homes", "why", "detail", "how", "plan", "measured", "zone", "area_sqft", "code_sha",
    "checked_on",
)
LOTS_SQL = """
SELECT id, tlid, zone, jurisdiction, area_sqft FROM flats.lots
WHERE snapshot_id = $1 AND jurisdiction = $2 AND tlid = ANY($3::text[])
"""
FIELDS = ("TLID", "zone", "homes", "why", "detail", "how", "first_drawing", "second_drawing", "measured")
#: The drawn lot and the stored area may differ by this share.
AREA_SHARE = 0.02


def _dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def export(file: Path, out: Path) -> int:
    """``second_building.parquet`` as a gzipped CSV; how many lots."""
    import pyarrow.parquet as pq

    rows = pq.read_table(file, columns=list(FIELDS)).to_pylist()
    with gzip.open(out, "wt", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def read(file: Path) -> list[dict[str, Any]]:
    with gzip.open(file, "rt", newline="", encoding="utf-8") as fh:
        return [{k: v or None for k, v in r.items()} | {"homes": int(r["homes"])} for r in csv.DictReader(fh)]


def rows_for(
    found: Sequence[Mapping[str, Any]], lots: Sequence[Mapping[str, Any]], snapshot_id: int, code_sha: str, checked_on: date
) -> list[tuple[Any, ...]]:
    """One ``flats.lot_homes`` row per answer. SystemExit, naming the lots, where
    an answer does not match the copy it is going into."""
    by_tlid = {lot["tlid"]: lot for lot in lots}
    homes, wrong, out = int(rules8.load()["homes"]), [], []
    for r in found:
        lot = by_tlid.get(r["TLID"])
        if lot is None:
            wrong.append(f"{r['TLID']} is not in the copy")
            continue
        measured = json.loads(r["measured"]) if r["measured"] else None
        if lot["zone"] != r["zone"]:
            wrong.append(f"{r['TLID']} is zoned {lot['zone']} there, {r['zone']} in the file")
        if r["homes"] == homes:
            drawn, stored = float((measured or {}).get("lot_sqft") or 0), float(lot["area_sqft"] or 0)
            if r["why"] or not (r["first_drawing"] and r["second_drawing"]):
                wrong.append(f"{r['TLID']} says {homes} homes without both drawings")
            if abs(drawn - stored) > AREA_SHARE * stored or not stored:
                wrong.append(f"{r['TLID']} is {stored:.0f} sq ft there, {drawn:.0f} when looked at")
        elif r["homes"] != homes // 2 or not rules8.reason_words(r["why"]):
            wrong.append(f"{r['TLID']} says {r['homes']} homes")
        plan = (
            f'{{"first":{r["first_drawing"]},"second":{r["second_drawing"]}}}' if r["homes"] == homes else None
        )
        out.append((
            lot["id"], snapshot_id, int(r["homes"]), r["why"], r["detail"], r["how"], plan, r["measured"], lot["zone"],
            lot["area_sqft"], code_sha, checked_on,
        ))
    if wrong:
        raise SystemExit(f"NOT LOADED, {len(wrong)} do not match: " + "; ".join(wrong[:10]))
    return out


async def load(
    db_url: str, *, file: Path, snapshot_id: int, code_sha: str, checked_on: date, dry_run: bool = False
) -> dict[str, Any]:
    """Replace ``flats.lot_homes`` for one county copy."""
    import asyncpg

    found = read(file)
    if not found or len({r["TLID"] for r in found}) != len(found):
        raise SystemExit("the file is empty or names a lot twice")
    conn = await asyncpg.connect(_dsn(db_url))
    try:
        if await conn.fetchval("SELECT 1 FROM flats.snapshots WHERE id = $1", snapshot_id) is None:
            raise SystemExit(f"no flats.snapshots row {snapshot_id}")
        lots = await conn.fetch(LOTS_SQL, snapshot_id, rules8.load()["place"], [r["TLID"] for r in found])
        rows = rows_for(found, lots, snapshot_id, code_sha, checked_on)
        report: dict[str, Any] = {
            "snapshot_id": snapshot_id,
            "dry_run": dry_run,
            "lots": len(rows),
            "homes": dict(Counter(r[2] for r in rows)),
            "why": dict(Counter(r[3] for r in rows if r[3])),
        }
        if not dry_run:
            async with conn.transaction():
                gone = await conn.execute("DELETE FROM flats.lot_homes WHERE snapshot_id = $1", snapshot_id)
                report["removed"] = int(gone.split()[-1])
                marks = ", ".join(f"${i}" + ("::jsonb" if c in ("plan", "measured") else "") for i, c in enumerate(COLUMNS, 1))
                await conn.executemany(f"INSERT INTO flats.lot_homes ({', '.join(COLUMNS)}) VALUES ({marks})", rows)
                report["written"] = len(rows)
    finally:
        await conn.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("export", help="turn a run's second_building.parquet into the file load reads")
    ex.add_argument("--file", type=Path, required=True)
    ex.add_argument("--out", type=Path, required=True)
    ld = sub.add_parser("load", help="replace one county copy's flats.lot_homes rows (needs asyncpg)")
    ld.add_argument("--file", type=Path, required=True, help="what export wrote")
    ld.add_argument("--snapshot", type=int, required=True, help="flats.snapshots id the lots belong to")
    ld.add_argument("--code-sha", required=True, help="the commit the check ran at")
    ld.add_argument("--checked-on", type=date.fromisoformat, required=True, help="the day it ran")
    ld.add_argument("--db-url", default=None, help="default: app settings' database_url")
    ld.add_argument("--dry-run", action="store_true", help="check the file against the copy and report, write nothing")
    args = parser.parse_args(argv)
    if args.command == "export":
        print(f"{export(args.file, args.out)} lots written to {args.out}")
        return 0
    db_url = args.db_url
    if db_url is None:
        from app.config import settings

        db_url = settings.database_url
    report = asyncio.run(load(
        db_url, file=args.file, snapshot_id=args.snapshot, code_sha=args.code_sha, checked_on=args.checked_on,
        dry_run=args.dry_run,
    ))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
