"""Redraw the case-site list: the lots an institution owns inside its own land use site.

Portland's case map draws the site of every land use case. A school's lot
inside the school's own site may not take four homes without a review, whatever
the county taxes it (PCC 33.815.040; ``flats/config/owner_records.yaml``
``hold.case_sites``, FOLLOWUPS 609). This script asks two public layers and
writes ``flats/config/case_site_lots.csv``:

1. the region's tax lot layer: every Portland R-zone lot a school, a hospital
   or a church owns;
2. the city's case map: each case drawn over such a lot;
3. the tax lot layer again: who owns the ground inside each case.

A lot is listed only where the case is its owner's OWN site: the same owner
holds two lots or more and over half the ground in it. A home or a church
merely drawn inside somebody else's case is not listed, nor is a lot in a plan
that takes in a whole district. A church's site is ``church_school`` where one
of the church's lots in it is read as a school, else ``church``.

    python scripts/flats_case_sites.py \\
        --lots <normalized>/lots.parquet --institutional <institutional dir>

Run at each county refresh, then set ``retrieved`` in the config. The file is
on GitHub: an owner's name is read to be compared and dropped, and never
written or printed.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flats.geom import owner_record, roll  # noqa: E402

REST = "https://www.portlandmaps.com/arcgis/rest/services/Public"
TAXLOTS = f"{REST}/Taxlots/MapServer/0/query"
CASES = f"{REST}/BDS_Layers/MapServer/41/query"
PORTLAND = "or/multnomah/portland"
SRID = 2913
PAGE = 4000
TRIES = 6
#: A lot counts as inside a case with this share of its ground in it; map lines wander a few feet.
INSIDE = 0.8
#: Words that say nothing about WHICH owner a name is.
EMPTY = {"THE", "OF", "AND", "A", "INC", "CHURCH", "CORP", "PORTLAND", "OREGON", "OR", "ET", "AL"}

#: One lot inside a case: its number, its owner's words, its ground in sq ft.
Inside = tuple[str, tuple[str, ...], float]


def ask(url: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    data = urllib.parse.urlencode({"f": "geojson", "outSR": SRID, **params}).encode()
    request = urllib.request.Request(url, data=data, headers={"User-Agent": "taxlot-list-client"})
    for tried in range(1, TRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 (fixed https URL)
                got = json.load(response)
        except (OSError, ValueError):
            got = {}
        if "features" in got:
            return got["features"]
        time.sleep(3 * tried)
    raise SystemExit("the map service did not answer")


def words(owner: Any) -> tuple[str, ...]:
    """The first two words that tell one owner from another ("LEWIS & CLARK
    COLLEGE" and "LEWIS AND CLARK COLLEGE" are one)."""
    return tuple([w for w in re.findall(r"[A-Z]+", str(owner or "").upper()) if w not in EMPTY][:2])


def site(tlid: str, kind: str, inside: Iterable[Inside], schools: frozenset[str]) -> tuple[str, int, float] | None:
    """What the case is to the lot: ``(site kind, the owner's lots in it, their
    share of its ground)`` where it is the owner's own site, else None."""
    lots = list(inside)
    mine = next((who for t, who, _a in lots if t == tlid), ())
    same = [(t, a) for t, who, a in lots if mine and who == mine]
    total = sum(a for _t, _w, a in lots)
    if len(same) < 2 or not total or (share := sum(a for _t, a in same) / total) <= 0.5:
        return None
    if kind == "church" and any(t in schools for t, _a in same):
        kind = "church_school"
    return kind, len(same), round(share, 2)


def rows(owned: Mapping[str, str], cases: Mapping[str, list[tuple[str, list[Inside]]]], schools: frozenset[str]) -> list[dict[str, Any]]:
    """The list's rows: per lot, the own site with the largest share."""
    out = []
    for tlid in sorted(owned):
        found = [(*got, label) for label, inside in cases.get(tlid, []) if (got := site(tlid, owned[tlid], inside, schools))]
        if found:
            kind, count, share, label = max(found, key=lambda f: (f[0] == "church_school", f[2], f[1], f[3]))
            out.append({"county": "multnomah", "tlid": tlid, "site": kind, "case": label, "lots": count, "share": share})
    return out


def _owned(rules: owner_record.Rules) -> dict[str, str]:
    """Portland-side lots by owner: school, hospital or church. Names dropped."""
    church = rules.case_sites.church
    out: dict[str, str] = {}
    last = 0
    while features := ask(
        TAXLOTS,
        {
            "where": f"COUNTY='M' AND OBJECTID>{last}", "outFields": "OBJECTID,TLID,OWNER1,LEGAL_DESC", "orderByFields": "OBJECTID",
            "resultRecordCount": PAGE, "returnGeometry": "false", "f": "json",
        },
    ):
        for f in (f["attributes"] for f in features):
            tlid, kind = str(f["TLID"] or "").rstrip(), owner_record.kind_of(f["OWNER1"], rules, f["LEGAL_DESC"])
            if kind == "institution" and church.search(str(f["OWNER1"] or "").upper()):
                kind = "church"
            if tlid and kind in ("school", "hospital", "church"):
                out[tlid] = kind
        last = features[-1]["attributes"]["OBJECTID"]
    return out


def _shapes(path: Path, owned: Mapping[str, str], zones: re.Pattern[str]) -> dict[str, Any]:
    import pyarrow.parquet as pq

    out: dict[str, Any] = {}
    for batch in pq.ParquetFile(path).iter_batches(batch_size=20_000, columns=["county", "tlid", "jurisdiction", "zone", "wkb"]):
        for row in batch.to_pylist():
            tlid = str(row["tlid"]).rstrip()
            if tlid in owned and row["jurisdiction"] == PORTLAND and zones.match(str(row["zone"] or "")):
                out[tlid] = roll.geometry(row)
    return {t: g for t, g in out.items() if g is not None}


def _inside(shape: Any) -> list[Inside]:
    """The lots of one case."""
    import shapely
    from shapely.geometry import shape as read

    case = shapely.make_valid(shape)
    # Drawn in a little, so the lots across the street are not fetched.
    tight = case.buffer(-6).simplify(2)
    if tight.is_empty:
        return []
    rings = [[list(c) for c in r.coords] for p in getattr(tight, "geoms", [tight]) for r in (p.exterior, *p.interiors)]
    got = ask(
        TAXLOTS,
        {
            "geometry": json.dumps({"rings": rings, "spatialReference": {"wkid": SRID}}), "geometryType": "esriGeometryPolygon", "inSR": SRID,
            "spatialRel": "esriSpatialRelIntersects", "outFields": "TLID,OWNER1", "returnGeometry": "true",
        },
    )
    out = []
    for f in got:
        tlid = str(f["properties"]["TLID"] or "").rstrip()
        if not tlid or not f["geometry"]:
            continue
        lot = shapely.make_valid(read(f["geometry"]))
        if lot.area and lot.intersection(case).area / lot.area >= INSIDE:
            out.append((tlid, words(f["properties"]["OWNER1"]), float(lot.area)))
    return out


def _cases(shapes: Mapping[str, Any]) -> dict[str, list[tuple[str, list[Inside]]]]:
    from shapely.geometry import shape as read

    def over(tlid: str) -> tuple[str, list[dict[str, Any]]]:
        p = shapes[tlid].representative_point()
        return tlid, ask(
            CASES,
            {
                "geometry": json.dumps({"x": p.x, "y": p.y}), "geometryType": "esriGeometryPoint", "inSR": SRID,
                "spatialRel": "esriSpatialRelIntersects", "outFields": "OBJECTID,CASE_LABEL", "returnGeometry": "true",
            },
        )

    with ThreadPoolExecutor(4) as pool:
        drawn = dict(pool.map(over, sorted(shapes)))
        # A case no larger than the lot holds no second lot.
        cases = {
            f["properties"]["OBJECTID"]: read(f["geometry"])
            for t, found in drawn.items() for f in found
            if f["geometry"] and read(f["geometry"]).area > 1.1 * shapes[t].area
        }
        inside = dict(zip(cases, pool.map(_inside, cases.values()), strict=True))
    return {
        t: [(str(f["properties"]["CASE_LABEL"] or "").strip(), inside[f["properties"]["OBJECTID"]]) for f in found if f["properties"]["OBJECTID"] in inside]
        for t, found in drawn.items()
    }


def _schools(institutional: Path) -> frozenset[str]:
    """The lots read as a school: by the map's outline, or by name in the roll's rules."""
    from flats.ingest.institutional import read_file

    frame = read_file(institutional)
    drawn = {str(t).rstrip() for t, c in zip(frame["TLID"], frame["category"], strict=True) if c == "school"}
    rules = roll.load_rules()
    named = {t for key in ("private_school", "preschool") for (_county, t) in rules.tier(key).lots}
    return frozenset(drawn | named)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lots", type=Path, required=True, help="the normalize stage's lots.parquet")
    parser.add_argument("--institutional", type=Path, required=True, help="the institutional reading the last run used")
    parser.add_argument("--out", type=Path, default=owner_record.CONFIG.parent / "case_site_lots.csv")
    args = parser.parse_args()

    rules = owner_record.load_rules()
    owned = _owned(rules)
    shapes = _shapes(args.lots, owned, rules.case_sites.zones)
    print(f"{len(shapes):,} Portland lots: {dict(sorted(Counter(owned[t] for t in shapes).items()))}")
    got = rows({t: owned[t] for t in shapes}, _cases(shapes), _schools(args.institutional))
    print(f"{len(got):,} inside their owner's own case site: {dict(sorted(Counter(r['site'] for r in got).items()))}")
    with args.out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, owner_record.CASE_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(got)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
