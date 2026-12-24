"""Redraw the owner-of-record list: who owns a lot, by KIND, never by name.

The region's public tax lot layer carries the assessor's newest owner of
record for the three counties. This script reads it whole, answers each
owner's KIND (``flats/config/owner_records.yaml`` ``kinds``) and writes
``flats/config/owner_records.csv``. A row is written only where
:mod:`flats.geom.owner_record` has a use for it:

* every lot of the lot table an association, a public body, a housing
  authority, or a school, hospital, utility or railroad owns;
* a privately owned lot only where the roll or a map outline makes the lot
  RED today, and the record is worth something.

    python scripts/flats_owner_records.py \\
        --lots <normalized>/lots.parquet --institutional <institutional dir>
    (add --dry-run to count only)

Run at each county refresh and after a ``kinds`` pattern changes, then set
``retrieved`` in the config. The file is on GitHub: a name is read to be
sorted and dropped, on the line that reads it, and neither a name nor a
street address is ever written. Parcel numbers hold spaces; they are read and
written whole.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flats.geom import owner_record, roll  # noqa: E402

SERVICE = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0/query"
COUNTIES = {"M": "multnomah", "C": "clackamas", "W": "washington"}
ASKED = ("OBJECTID", "TLID", "COUNTY", "OWNER1", "LEGAL_DESC", "SITEADDR", "TOTALVAL1")
PAGE = 4000
TRIES = 6
#: The lot table's columns a roll reading asks (:func:`flats.geom.roll.read`).
LOT_COLUMNS = (
    "county", "tlid", "PROP_CODE", "LANDVAL", "BLDGVAL", "TOTALVAL", "ASSESSVAL", "BLDGSQFT", "YEARBUILT",
    "site_address", "condo_reason", "jurisdiction", "zone", "area_sqft",
)

Key = tuple[str, str]
#: One lot's record while it is gathered: kind, value, has an address.
Seen = tuple[str, float, bool]


def _post(params: Mapping[str, Any]) -> dict[str, Any]:
    data = urllib.parse.urlencode({**params, "f": "json"}).encode()
    request = urllib.request.Request(SERVICE, data=data, headers={"User-Agent": "taxlot-list-client"})
    for tried in range(1, TRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 (fixed https URL)
                got = json.load(response)
        except (OSError, ValueError):
            got = {}
        if "features" in got:
            return got
        time.sleep(5 * tried)
    raise SystemExit("the taxlot service did not answer")


def layer() -> Iterator[Mapping[str, Any]]:
    """Every record of the layer, in OBJECTID order."""
    last = 0
    while features := _post(
        {
            "where": f"OBJECTID>{last}", "outFields": ",".join(ASKED), "orderByFields": "OBJECTID",
            "resultRecordCount": PAGE, "returnGeometry": "false",
        }
    )["features"]:
        for feature in features:
            yield feature["attributes"]
        last = features[-1]["attributes"]["OBJECTID"]


def gather(records: Iterable[Mapping[str, Any]], rules: owner_record.Rules) -> dict[Key, Seen]:
    """``(county, parcel number)`` -> what the layer says, names dropped. A
    parcel with several records keeps the smallest value and an address only
    if each has one; records that disagree on the kind make it ``unknown``."""
    out: dict[Key, Seen] = {}
    for r in records:
        county, tlid = COUNTIES.get(str(r.get("COUNTY") or "").strip().upper()), str(r.get("TLID") or "").rstrip()
        if county is None or not tlid:
            continue
        got = (
            owner_record.kind_of(r.get("OWNER1"), rules, r.get("LEGAL_DESC")),
            float(r.get("TOTALVAL1") or 0),
            roll.real_address({"site_address": r.get("SITEADDR")}),
        )
        if (old := out.get((county, tlid))) is not None:
            got = (got[0] if got[0] == old[0] else owner_record.UNKNOWN, min(got[1], old[1]), got[2] and old[2])
        out[county, tlid] = got
    return out


def rows(
    lots: Iterable[Mapping[str, Any]],
    seen: Mapping[Key, Seen],
    outlined: Iterable[Key],
    rules: owner_record.Rules,
    roll_rules: roll.RollRules,
) -> list[dict[str, Any]]:
    """The list's rows, one per lot :mod:`flats.geom.owner_record` can use."""
    red = set(outlined)
    out: dict[Key, dict[str, Any]] = {}
    for lot in lots:
        key = (str(lot["county"]), str(lot["tlid"]).rstrip())
        if key not in seen or (kind := seen[key][0]) not in owner_record.LISTED:
            continue
        _kind, value, address = seen[key]
        area = float(lot.get("area_sqft") or 0)
        if kind == owner_record.PRIVATE:
            record = owner_record.Record(kind, value, address, area)
            if not owner_record.worth(record, rules) or (key not in red and roll.read(lot, roll_rules) is None):
                continue
        out[key] = {
            "county": key[0], "tlid": key[1], "kind": kind, "value": round(value), "address": "yes" if address else "",
            "area_sqft": round(area), "class": roll.property_code(lot),
        }
    return [out[key] for key in sorted(out)]


def _lots(path: Path) -> Iterator[dict[str, Any]]:
    import pyarrow.parquet as pq

    file = pq.ParquetFile(path)
    names = [c for c in LOT_COLUMNS if c in file.schema_arrow.names]
    for batch in file.iter_batches(batch_size=20_000, columns=names):
        yield from batch.to_pylist()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lots", type=Path, required=True, help="the normalize stage's lots.parquet")
    parser.add_argument("--institutional", type=Path, required=True, help="the institutional reading the last run used")
    parser.add_argument("--dry-run", action="store_true", help="count, write nothing")
    args = parser.parse_args()

    from flats.ingest.institutional import read_file

    rules = owner_record.load_rules()
    frame = read_file(args.institutional)
    seen = gather(layer(), rules)
    print(f"{len(seen):,} parcels read: {dict(sorted(Counter(k for k, _v, _a in seen.values()).items()))}")
    got = rows(_lots(args.lots), seen, zip(frame["county"], frame["TLID"], strict=True), rules, roll.load_rules())
    print(f"{len(got):,} lots listed: {dict(sorted(Counter(r['kind'] for r in got).items()))}")
    if args.dry_run:
        return 0
    out = owner_record.CONFIG.parent / "owner_records.csv"
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, owner_record.FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(got)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
