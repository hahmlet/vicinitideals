"""New homes built, going up or applied for: the cities' permit maps onto a county copy.

FOLLOWUPS 635 (:mod:`flats.ingest.new_homes`). A note and a filter, never a
colour. ``fetch`` writes a dated copy of each city's public permit map into
``data/flats/new_homes`` (no applicant, builder or owner); ``load`` finds the lot
each permit belongs to in one county copy and replaces that copy's rows of
``flats.lot_new_homes``. It reads lots and writes nothing else, so it works on
the live copy with no scan. Run ``fetch`` when the list should be newer, and
``load`` after each new county copy.

``reads.csv`` holds the matches somebody read: a permit on the wrong lot is
dropped or moved (``to_tlid``) at every later load.

Usage::

    python scripts/flats_new_home_permits.py fetch
    docker compose run --rm api python scripts/flats_new_home_permits.py load \\
        --snapshot <flats.snapshots id> [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import io
import json
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from flats.ingest import new_homes as nh  # noqa: E402

DATA_DIR = REPO_ROOT / "data" / "flats" / "new_homes"
READS_FILE = "reads.csv"
SOURCE = "City of Portland and Oregon City public permit maps"

PDX_URL = "https://www.portlandmaps.com/arcgis/rest/services/Public/BDS_Permit/MapServer/22"
OC_URL = "https://maps.orcity.org/arcgis/rest/services/ENERGOV_OCMap_Data_PUBLIC/MapServer"
_SINCE = f"TIMESTAMP '{nh.SINCE.isoformat()} 00:00:00'"
PDX_WHERE = (
    "FOLDERTYPE IN ('RS','CO','MG','MI','MP') "
    "AND (NUMNEWUNITS > 0 OR WORK_DESCRIPTION LIKE '%New Construction%') "
    f"AND (CREATEDATE >= {_SINCE} OR FINALED >= {_SINCE} OR STATUS IN ('Issued','Under Inspection'))"
)
PDX_FIELDS = (
    "APPLICATION,STATUS,TYPE,WORK_DESCRIPTION,HOUSE,DIRECTION,PROPSTREET,STREETTYPE,STATEIDKEY,ISSUED,FINALED,"
    "CREATEDATE,NUMNEWUNITS,GIS_LOCATION_TYPE,DESCRIPTION"
)
OC_FIELDS = "PermitNumber,PermitYear,WorkClass,PermitStatus,Description,MainAddress,ApplicationDate,ISSUEDATE,FinaledDate"


# --- fetch ------------------------------------------------------------------------

def _query(url: str, params: Mapping[str, str]) -> dict[str, Any]:
    body = urllib.parse.urlencode({"f": "json", "outSR": "2913", **params}).encode()
    with urllib.request.urlopen(f"{url}/query", body, timeout=180) as reply:
        got = json.load(reply)
    if "error" in got:
        raise SystemExit(f"{url}: {got['error']}")
    return got


def _portland_rows() -> Iterable[dict[str, Any]]:
    offset = 0
    while True:
        got = _query(PDX_URL, {
            "where": PDX_WHERE, "outFields": PDX_FIELDS, "returnGeometry": "true", "orderByFields": "OBJECTID",
            "resultOffset": str(offset), "resultRecordCount": "2000",
        })
        for f in got["features"]:
            yield {**f["attributes"], **{k: (f.get("geometry") or {}).get(k) for k in ("x", "y")}}
        offset += len(got["features"])
        if not got["features"] or not (got.get("exceededTransferLimit") or len(got["features"]) == 2000):
            return


def _oregon_city_rows() -> Iterable[dict[str, Any]]:
    from shapely.geometry import Polygon

    for layer, classes in ((120, ("New Single Family", "ADU", "Manufactured Home")), (121, ("New",))):
        wanted = ",".join(f"'{c}'" for c in classes)
        for year in range(nh.SINCE.year - 2, date.today().year + 1):  # the map pages by nothing else
            got = _query(f"{OC_URL}/{layer}", {
                "where": f"WorkClass IN ({wanted}) AND PermitYear = '{year}'", "outFields": OC_FIELDS,
                "returnGeometry": "true",
            })
            if got.get("exceededTransferLimit"):
                raise SystemExit(f"Oregon City layer {layer}, {year}: more permits than one answer holds")
            for f in got["features"]:
                rings = (f.get("geometry") or {}).get("rings") or []
                at = max((Polygon(r) for r in rings if len(r) >= 4), key=lambda p: p.area, default=None)
                at = at.buffer(0).representative_point() if at is not None else None
                yield {**f["attributes"], "x": at and round(at.x, 1), "y": at and round(at.y, 1)}


def kept(rows: Iterable[Mapping[str, Any]], read: Callable[[Mapping[str, Any]], nh.Permit | None]) -> list[nh.Permit]:
    """The new homes among a city's rows, once each, none that finished before
    :data:`flats.ingest.new_homes.SINCE` or was applied for and left before it."""
    out: dict[str, nh.Permit] = {}
    for row in rows:
        permit = read(row)
        if permit is not None and permit.on >= nh.SINCE.isoformat():
            out.setdefault(permit.permit, permit)
    return sorted(out.values(), key=lambda p: p.permit)


def write_copy(path: Path, permits: Sequence[nh.Permit]) -> None:
    text = io.StringIO()
    writer = csv.DictWriter(text, nh.COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(nh.as_row(p) for p in permits)
    # No name or time inside, so the same rows make the same file.
    with path.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as fh:
        fh.write(text.getvalue().encode("utf-8"))


def fetch(data_dir: Path, on: date) -> dict[str, Any]:
    portland = list(_portland_rows())
    permits = [*nh.revised(kept(portland, nh.portland), portland), *kept(_oregon_city_rows(), nh.oregon_city)]
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / f"permits_{on.isoformat()}.csv.gz"
    write_copy(path, permits)
    return {"file": path.name, "permits": len(permits),
            "by": {" ".join(k): n for k, n in sorted(Counter((p.city, p.kind, p.stage) for p in permits).items())}}


# --- load -------------------------------------------------------------------------

def newest_copy(data_dir: Path) -> Path:
    found = sorted(data_dir.glob("permits_????-??-??.csv.gz"))
    if not found:
        raise SystemExit(f"no permit copy in {data_dir}; run fetch first")
    return found[-1]


def read_copy(path: Path) -> list[nh.Permit]:
    with gzip.open(path, "rt", newline="", encoding="utf-8") as fh:
        return [nh.from_row(r) for r in csv.DictReader(fh)]


def read_reads(path: Path) -> dict[str, dict[str, str]]:
    """What somebody read, by permit number."""
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as fh:
        rows = {r["permit"]: r for r in csv.DictReader(fh)}
    odd = sorted({r["verdict"] for r in rows.values()} - set(nh.READ_VERDICTS))
    if odd:
        raise SystemExit(f"{path.name}: unknown verdict {odd}")
    return rows


Found = Mapping[str, Mapping[str, Sequence[nh.Lot]]]


def match(
    permits: Sequence[nh.Permit], found: Found, reads: Mapping[str, Mapping[str, str]], moved: Mapping[tuple[str, str], nh.Lot]
) -> tuple[dict[int, list[nh.Permit]], Counter[str], dict[str, tuple[nh.Lot, str]]]:
    """Each lot's permits, how each was matched, and each permit's lot. ``found``:
    per permit, the lots its ``number``, ``address`` and ``point`` name."""
    lots: dict[int, list[nh.Permit]] = defaultdict(list)
    how: Counter[str] = Counter()
    of_permit: dict[str, tuple[nh.Lot, str]] = {}
    for p in permits:
        hits = found.get(p.permit, {})
        one = {k: next(iter(hits.get(k, ())), None) for k in ("number", "point")}
        got = nh.settle(p, one["number"], hits.get("address", ()), one["point"])
        read = reads.get(p.permit)
        if read and read["verdict"] != nh.READ_RIGHT:
            to = moved.get((read["to_county"], read["to_tlid"])) if read["to_tlid"] else None
            got = (to, "read") if to else None
            how[f"read: {read['verdict']}"] += 1
        if got is None:
            how["no lot"] += 1
            continue
        lots[got[0].id].append(p)
        of_permit[p.permit] = got
        how[got[1]] += 1
    return lots, how, of_permit


NUMBER_SQL = """
SELECT t.permit, l.id, l.county, l.tlid FROM unnest($2::text[], $3::text[]) AS t(permit, tlid)
JOIN flats.lots l ON l.snapshot_id = $1 AND l.tlid = t.tlid AND l.county = 'multnomah'
"""
POINT_SQL = """
SELECT t.permit, l.id, l.county, l.tlid
FROM unnest($2::text[], $3::float8[], $4::float8[]) AS t(permit, x, y)
JOIN flats.lots l ON l.snapshot_id = $1 AND ST_Contains(l.geom, ST_SetSRID(ST_MakePoint(t.x, t.y), 2913))
ORDER BY t.permit, l.area_sqft NULLS LAST, l.id
"""
#: The addresses come off a run's narrow rows: the lot rows are 5 GB.
ADDRESS_SQL = """
SELECT b.lot_id AS id, split_part(b.jurisdiction, '/', 2) AS county, b.tlid, b.site_address
FROM flats.lot_best b WHERE b.run_id = $1 AND b.site_address <> ''
"""
ADDRESS_WIDE_SQL = "SELECT id, county, tlid, site_address FROM flats.lots WHERE snapshot_id = $1 AND site_address <> ''"


async def look_up(conn: Any, snapshot_id: int, permits: Sequence[nh.Permit]) -> Found:
    """The lots each permit's number, address and point name in one county copy."""
    found: dict[str, dict[str, list[nh.Lot]]] = defaultdict(lambda: defaultdict(list))
    for said in ("map_lot", "was_lot"):
        numbered = [p for p in permits if getattr(p, said) and not found[p.permit]["number"]]
        for r in await conn.fetch(NUMBER_SQL, snapshot_id, [p.permit for p in numbered], [getattr(p, said) for p in numbered]):
            found[r["permit"]]["number"].append(nh.Lot(r["id"], r["county"], r["tlid"]))
    placed = [p for p in permits if p.x is not None and p.y is not None]
    for r in await conn.fetch(
        POINT_SQL, snapshot_id, [p.permit for p in placed], [float(p.x or 0) for p in placed], [float(p.y or 0) for p in placed]
    ):
        found[r["permit"]]["point"].append(nh.Lot(r["id"], r["county"], r["tlid"]))
    wanted: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for p in permits:
        for said, text in (("address", p.address), ("was_address", p.was_address)):
            if key := nh.address_key(text):
                wanted[key].append((p.permit, said))
    run = await conn.fetchval(
        "SELECT r.id FROM flats.runs r WHERE r.snapshot_id = $1 AND EXISTS "
        "(SELECT 1 FROM flats.lot_best b WHERE b.run_id = r.id) ORDER BY r.id DESC LIMIT 1", snapshot_id,
    )
    async with conn.transaction(readonly=True):
        args = (ADDRESS_SQL, run) if run is not None else (ADDRESS_WIDE_SQL, snapshot_id)
        async for r in conn.cursor(*args, prefetch=5000):
            for permit, said in wanted.get(nh.address_key(r["site_address"]), ()):
                found[permit][said].append(nh.Lot(r["id"], r["county"], r["tlid"]))
    for hits in found.values():
        hits["address"] = hits["address"] or hits["was_address"]
    return found


async def load(
    db_url: str, *, snapshot_id: int, data_dir: Path = DATA_DIR, dry_run: bool = False, matches: Path | None = None
) -> dict[str, Any]:
    """Replace ``flats.lot_new_homes`` for one county copy. ``matches``: also write
    each permit's lot to this file, to be read."""
    import asyncpg

    path = newest_copy(data_dir)
    as_of = date.fromisoformat(path.name[len("permits_"):][:10])
    permits, reads = read_copy(path), read_reads(data_dir / READS_FILE)
    conn = await asyncpg.connect(db_url.replace("postgresql+asyncpg://", "postgresql://", 1))
    try:
        if dry_run:
            await conn.execute("SET default_transaction_read_only = on")
        if await conn.fetchval("SELECT 1 FROM flats.snapshots WHERE id = $1", snapshot_id) is None:
            raise SystemExit(f"no flats.snapshots row {snapshot_id}")
        found = await look_up(conn, snapshot_id, permits)
        moved = {}
        for r in reads.values():
            if r["to_tlid"]:
                row = await conn.fetchrow(
                    "SELECT id, county, tlid FROM flats.lots WHERE snapshot_id = $1 AND county = $2 AND tlid = $3",
                    snapshot_id, r["to_county"], r["to_tlid"],
                )
                if row:
                    moved[(row["county"], row["tlid"])] = nh.Lot(**dict(row))
        lots, how, of_permit = match(permits, found, reads, moved)
        said = {lot_id: nh.summarise(of) for lot_id, of in lots.items()}
        report: dict[str, Any] = {
            "snapshot_id": snapshot_id, "dry_run": dry_run, "copy": path.name, "permits": len(permits),
            "matched_by": dict(how), "lots": len(said), "stages": dict(Counter(s.stage for s in said.values())),
        }
        if matches is not None:
            # The narrow rows name the city's county, which is not always the lot's own.
            county = dict(await conn.fetch("SELECT id, county FROM flats.lots WHERE id = ANY($1::bigint[])", list(said)))
            with matches.open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh, lineterminator="\n")
                w.writerow(("county", "tlid", "lot_id", "how", *nh.COLUMNS))
                for p in permits:
                    if p.permit in of_permit:
                        lot, by = of_permit[p.permit]
                        w.writerow((county[lot.id], lot.tlid, lot.id, by, *nh.as_row(p).values()))
        if not dry_run:
            rows = [
                (lot_id, snapshot_id, s.stage, s.kind, s.homes, date.fromisoformat(s.on), json.dumps(s.parts), SOURCE, as_of)
                for lot_id, s in sorted(said.items())
            ]
            async with conn.transaction():
                gone = await conn.execute("DELETE FROM flats.lot_new_homes WHERE snapshot_id = $1", snapshot_id)
                report["removed"] = int(gone.split()[-1])
                await conn.executemany(
                    "INSERT INTO flats.lot_new_homes (lot_id, snapshot_id, stage, kind, homes, stage_on, parts, source, as_of) "
                    "VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9)", rows,
                )
            report["written"] = len(rows)
    finally:
        await conn.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    ft = sub.add_parser("fetch", help="write a dated copy of the cities' permit maps")
    ft.add_argument("--data-dir", type=Path, default=DATA_DIR)
    ld = sub.add_parser("load", help="replace one county copy's flats.lot_new_homes rows (needs asyncpg)")
    ld.add_argument("--snapshot", type=int, required=True, help="flats.snapshots id the lots belong to")
    ld.add_argument("--data-dir", type=Path, default=DATA_DIR)
    ld.add_argument("--db-url", default=None, help="default: app settings' database_url")
    ld.add_argument("--matches", type=Path, default=None, help="also write every permit's lot to this file")
    ld.add_argument("--dry-run", action="store_true", help="work it out and report, write nothing")
    args = parser.parse_args(argv)
    if args.command == "fetch":
        print(json.dumps(fetch(args.data_dir, date.today()), indent=2))
        return 0
    db_url = args.db_url
    if db_url is None:
        from app.config import settings

        db_url = settings.database_url
    report = asyncio.run(load(db_url, snapshot_id=args.snapshot, data_dir=args.data_dir, dry_run=args.dry_run, matches=args.matches))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
