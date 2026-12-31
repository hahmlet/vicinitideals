"""Download every county account on every lot, and store them (FOLLOWUPS 636).

The county copy's tax roll holds one account a lot and lags the county by weeks to
months, so a price read off it can be a part of the true one. ``fetch`` downloads
four free public map layers (:mod:`flats.ingest.county_accounts` names them; no
login, no owner names) into one small file; ``load`` replaces
``flats.county_accounts`` with it, in one transaction. Then
``scripts/flats_backfill_lot_prices.py --snapshot N`` works the prices out again.
Run all three once a month, and after the October tax roll comes out.

    python scripts/flats_county_accounts.py fetch --out data/flats/county_accounts/<date>.csv.gz
    docker compose run --rm api python scripts/flats_county_accounts.py load \\
        --file data/flats/county_accounts/<date>.csv.gz [--dry-run]

``fetch`` takes about 5 minutes and stops, writing nothing, when a layer answers
with fewer rows than it says it holds or has lost a field. ``load`` stops when the
file holds under 90 percent of the lots already stored for any county.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import json
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from flats.ingest import county_accounts  # noqa: E402

PAGE = 2000
#: A county that comes back with under this share of what is stored is a broken download.
KEEP_SHARE = 0.9

Ask = Callable[[str, dict[str, Any]], dict[str, Any]]


def _ask(url: str, params: dict[str, Any]) -> dict[str, Any]:
    """One request to a map layer, tried five times."""
    data = urllib.parse.urlencode({"f": "json", **params}).encode()
    request = urllib.request.Request(url.replace(" ", "%20"), data=data, headers={"User-Agent": "lot-research"})
    error: Any = None
    for turn in range(5):
        if turn:
            time.sleep(3 * turn)
        try:
            with urllib.request.urlopen(request, timeout=120) as answer:  # noqa: S310 -- fixed https layers
                got = json.load(answer)
        except (OSError, ValueError) as exc:
            error = exc
            continue
        if "error" not in got:
            return got
        error = got["error"]
    raise SystemExit(f"{url} did not answer: {error}")


def download(layer: county_accounts.Layer, ask: Ask = _ask) -> list[dict[str, Any]]:
    """Every row of one layer, checked against the count the layer gives."""
    url = f"{layer.url}/query"
    count = int(ask(url, {"where": layer.where, "returnCountOnly": "true"})["count"])
    ends = [{"statisticType": k, "onStatisticField": layer.oid, "outStatisticFieldName": k} for k in ("min", "max")]
    found = ask(url, {"where": layer.where, "outStatistics": json.dumps(ends)})["features"][0]["attributes"]
    span = {str(k).lower(): int(v) for k, v in found.items()}

    def page(start: int) -> list[dict[str, Any]]:
        where = f"({layer.where}) AND {layer.oid}>={start} AND {layer.oid}<{start + PAGE}"
        fields = ",".join(layer.fields)
        got = ask(url, {"where": where, "outFields": fields, "returnGeometry": "false"})
        return [feature["attributes"] for feature in got["features"]]

    with ThreadPoolExecutor(4) as pool:
        rows = [row for part in pool.map(page, range(span["min"], span["max"] + 1, PAGE)) for row in part]
    if len(rows) < count:
        raise SystemExit(f"{layer.name}: the layer holds {count} rows and {len(rows)} came back")
    if missing := [f for f in layer.fields if rows and f not in rows[0]]:
        raise SystemExit(f"{layer.name}: the layer no longer holds {missing}")
    return rows


def fetch(out: Path, as_of: date, ask: Ask = _ask) -> dict[str, Any]:
    layers = {layer.name: download(layer, ask) for layer in county_accounts.LAYERS}
    lots = county_accounts.combine(layers)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    with gzip.open(part, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=county_accounts.COLUMNS)
        writer.writeheader()
        for key in sorted(lots):
            writer.writerow(lots[key].row(as_of.isoformat()))
    part.replace(out)
    return {
        "file": str(out),
        "layers": {name: len(rows) for name, rows in layers.items()},
        "lots": dict(Counter(lot.county for lot in lots.values())),
        "more_than_one_account": sum(lot.accounts > 1 for lot in lots.values()),
        "with_a_sale": sum(lot.sale_price is not None for lot in lots.values()),
    }


def read_rows(path: Path) -> list[tuple[Any, ...]]:
    from decimal import Decimal

    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return [
            (
                r["county"], r["tlid"], Decimal(r["land_value"]), Decimal(r["building_value"]), int(r["accounts"]),
                r["exempt"] == "True", Decimal(r["sale_price"]) if r["sale_price"] else None,
                r["sale_month"] or None, r["sale_deal"] or None, date.fromisoformat(r["as_of"]),
            )
            for r in csv.DictReader(handle)
        ]


class _DryRun(Exception):
    pass


async def load(db_url: str, path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Replace the whole table with the file's rows, or leave it as it was."""
    import asyncpg

    rows = read_rows(path)
    new = Counter(row[0] for row in rows)
    report: dict[str, Any] = {"file": str(path), "dry_run": dry_run, "lots": dict(new)}
    conn = await asyncpg.connect(db_url.replace("postgresql+asyncpg://", "postgresql://", 1))
    try:
        async with conn.transaction():
            old = dict(await conn.fetch("SELECT county, count(*) FROM flats.county_accounts GROUP BY 1"))
            report["replaced"] = old
            if short := {c: (new[c], n) for c, n in old.items() if new[c] < KEEP_SHARE * n}:
                raise SystemExit(f"STOPPED, nothing written: the file holds far fewer lots than are stored: {short}")
            await conn.execute("DELETE FROM flats.county_accounts")
            await conn.copy_records_to_table(
                "county_accounts", schema_name="flats", columns=list(county_accounts.COLUMNS), records=rows
            )
            if dry_run:
                raise _DryRun
            await conn.execute("ANALYZE flats.county_accounts")
    except _DryRun:
        report["rolled_back"] = True
    finally:
        await conn.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="step", required=True)
    get = sub.add_parser("fetch", help="download the four layers into one file")
    get.add_argument("--out", type=Path, default=None)
    put = sub.add_parser("load", help="replace flats.county_accounts with a fetched file")
    put.add_argument("--file", type=Path, required=True)
    put.add_argument("--db-url", default=None, help="default: app settings' database_url")
    put.add_argument("--dry-run", action="store_true", help="do the work in a transaction and roll it back")
    args = parser.parse_args(argv)
    if args.step == "fetch":
        today = date.today()
        out = args.out or REPO_ROOT / "data" / "flats" / "county_accounts" / f"{today.isoformat()}.csv.gz"
        report = fetch(out, today)
    else:
        db_url = args.db_url
        if db_url is None:
            from app.config import settings

            db_url = settings.database_url
        report = asyncio.run(load(db_url, args.file, dry_run=args.dry_run))
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
