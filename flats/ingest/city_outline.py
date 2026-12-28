"""GREENs whose outline the city's own map has moved since: held YELLOW (FOLLOWUPS 562).

:mod:`flats.ingest.lot_map` lays every measured lot over the newest *region* lot map we
hold. That map is a quarterly copy, and Portland's own is ahead of it: a lot split, or cut
back for a street, shows there first. In rel36 the front of a building stood in a street
strip the city had since taken. A person found four such lots by eye; this asks the city's
map about every GREEN, and reads the answer the way ``lot_map`` does.

    python -m flats.ingest.city_outline --assign <assign run> --normalized <normalized dir>

runs in the county refresh once the colours are known, and before a release
(docs/ops/flats-county-refresh.md, step 9b). It writes ``flats/config/city_outline.csv``,
one row for each lot whose outline moved, and the assign step holds the ``gone`` and
``cut`` ones on every run. The lots already listed are asked again each time, so one comes
off when our copy catches up.

The city's map covers the three counties, but only Multnomah's lots are the city's; the
other two are the region's own copy, so there it says whether ours is a release behind.
The map is drawn on another grid, and brought to ours its lines sit a constant few feet
off. The shift is measured on the lots that did not change and taken away; what is left
is under 0.2 ft. The layer holds owners' names, which are never asked for.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flats.ingest.lot_map import COLUMNS, compare

CONFIG = Path(__file__).resolve().parents[1] / "config" / "city_outline.csv"
URL = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0/query"
PER_CALL = 200

#: A changed lot of the same area lies further off than this once the shift is taken away.
OFF_FT = 0.5
#: The two copies' areas agree this closely on a lot that did not change.
SAME_SQFT = 2.0
#: The fewest unchanged lots the shift between the two grids is measured on.
FIT_LOTS = 20

FIELDS = (*COLUMNS, "our_sqft", "city_sqft", "read")
#: A lot measured again on the outline the city now shows has the city's area this closely.
AGAIN_SQFT = 10.0
HEADER = """\
# Lots whose outline on the city's current map is not the one we measured (FOLLOWUPS 562).
# Written whole by `python -m flats.ingest.city_outline`, never by hand. The assign step holds
# the `gone` and `cut` ones YELLOW (flats/ingest/lot_map.py says what each kind is).
"""


def polygon(rings: Sequence[Sequence[Sequence[float]]]) -> Any:
    """An Esri polygon's rings as one shape: a ring inside another is a hole."""
    import shapely

    out = shapely.Polygon()
    for ring in rings:
        out = out.symmetric_difference(shapely.make_valid(shapely.Polygon(ring)))
    return out


def fitted(ours: Mapping[str, Any], city: Mapping[str, Any]) -> dict[str, Any]:
    """``city``'s shapes moved by the shift the unchanged lots show. The shift drifts by
    inches across the counties, so it is a plane, not one number."""
    import numpy as np
    import shapely

    same = [t for t in city if t in ours and abs(ours[t].area - city[t].area) < SAME_SQFT]
    if len(same) < FIT_LOTS:
        raise SystemExit(f"only {len(same)} lots agree with the city's map: the shift between the two cannot be measured")
    at = np.array([[ours[t].centroid.x, ours[t].centroid.y] for t in same])
    off = at - np.array([[city[t].centroid.x, city[t].centroid.y] for t in same])
    mid = at.mean(axis=0)
    for _ in range(3):  # a changed lot of the same area is no part of the shift
        fit, *_ = np.linalg.lstsq(np.c_[np.ones(len(at)), at - mid], off, rcond=None)
        keep = np.hypot(*(off - np.c_[np.ones(len(at)), at - mid] @ fit).T) < OFF_FT
        if keep.all() or keep.sum() < FIT_LOTS:
            break
        at, off = at[keep], off[keep]

    def move(shape: Any) -> Any:
        c = shape.centroid
        dx, dy = np.array([1.0, c.x - mid[0], c.y - mid[1]]) @ fit
        return shapely.transform(shape, lambda xy: xy + [dx, dy])

    return {t: move(s) for t, s in city.items()}


def moved(ours: Any, city: Mapping[str, Any]) -> Any:
    """The lots of ``ours`` (county, TLID, geom) the city's map draws otherwise, as
    :func:`flats.ingest.lot_map.compare` says it. A lot of ``city`` that is not one of
    ours is what may stand on the ground of one that is gone."""
    import pandas as pd

    there = fitted(dict(zip(ours["TLID"], ours["geom"])), city)
    county = dict(zip(ours["TLID"], ours["county"]))
    new = pd.DataFrame([(county.get(t, "multnomah"), t, g) for t, g in there.items()], columns=["county", "TLID", "geom"])
    got = compare(ours, new)
    was, now = dict(zip(ours["TLID"], ours["geom"])), there
    return got.assign(
        our_sqft=[round(was[t].area) for t in got["TLID"]],
        city_sqft=[round(now[t].area) if t in now else None for t in got["TLID"]],
    ).astype({"city_sqft": "Int64"})


def rows(path: Path = CONFIG) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as src:
        return list(csv.DictReader(x for x in src if not x.startswith("#")))


def load(path: Path = CONFIG) -> tuple[dict[tuple[str, str], dict[str, str]], str]:
    """The list as :func:`flats.ingest.lot_map.held` reads it, and the day the city's map was read."""
    got = rows(path)
    return {(r["county"], r["TLID"].rstrip()): r for r in got}, max((r["read"] for r in got), default="")


def still_old(readings: Mapping[tuple[str, str], dict[str, str]], frame: Any) -> dict[tuple[str, str], dict[str, str]]:
    """The ``readings`` but for a lot the scan behind ``frame`` measured again since, on
    the outline the city now shows: its answer is true of the lot as it is."""
    again = {str(t).rstrip(): float(a) for t, a in zip(frame["TLID"], frame["lot_sqft"]) if a is not None and a == a} if "lot_sqft" in frame else {}

    def measured(r: Mapping[str, str]) -> bool:
        area = again.get(r["TLID"].rstrip())
        if area is None or not r.get("city_sqft"):
            return False
        city = float(r["city_sqft"])
        return abs(area - city) <= AGAIN_SQFT < abs(float(r["our_sqft"]) - city)

    return {k: r for k, r in readings.items() if not measured(r)}


def dump(found: Any, read: str) -> str:
    return HEADER + found.assign(read=read)[list(FIELDS)].sort_values(["county", "TLID"]).to_csv(index=False, lineterminator="\n")


def _post(data: Mapping[str, str]) -> Mapping[str, Any]:
    import requests

    for wait in (2, 10, 30, None):
        try:
            said = requests.post(URL, data=data, timeout=120, headers={"User-Agent": "Mozilla/5.0"}).json()
            if "features" in said:
                return said
            why: object = said
        except (requests.RequestException, ValueError) as e:
            why = e
        if wait is None:
            raise SystemExit(f"the city's map did not answer: {str(why)[:300]}")
        time.sleep(wait)
    raise AssertionError


#: What is asked of each lot: its number and its outline. The layer holds owners' names too.
WANT = {"outFields": "TLID", "returnGeometry": "true", "outSR": "2913", "f": "json"}


def _shapes(said: Mapping[str, Any]) -> list[tuple[str, Any]]:
    if said.get("exceededTransferLimit"):
        raise SystemExit("the city's map cut its answer short")
    return [(str(f["attributes"]["TLID"]).rstrip(), polygon(f["geometry"]["rings"])) for f in said["features"]]


def fetch(tlids: Sequence[str], post: Callable[[Mapping[str, str]], Mapping[str, Any]] = _post) -> dict[str, Any]:
    """The city's outline of each lot it knows. An answer cut short stops the run: a lot
    it left out would read as gone."""
    import shapely

    out: dict[str, Any] = {}
    asks = sorted(set(tlids))
    if odd := [t for t in asks if not t.replace(" ", "").replace("-", "").isalnum()]:
        raise SystemExit(f"not tax lot numbers: {odd[:5]}")
    for i in range(0, len(asks), PER_CALL):
        some = ",".join(f"'{t}'" for t in asks[i:i + PER_CALL])
        for t, shape in _shapes(post({"where": f"TLID IN ({some})", **WANT})):
            out[t] = shapely.union_all([out[t], shape]) if t in out else shape
    return out


def standing(ground: Mapping[str, Any], post: Callable[[Mapping[str, str]], Mapping[str, Any]] = _post) -> dict[str, Any]:
    """The lots the city's map shows on the middle of each of these grounds."""
    out: dict[str, Any] = {}
    for shape in ground.values():
        at = shape.representative_point()
        where = {"geometry": f"{at.x},{at.y}", "geometryType": "esriGeometryPoint", "inSR": "2913",
                 "spatialRel": "esriSpatialRelIntersects"}
        out.update(_shapes(post({"where": "1=1", **where, **WANT})))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    import pandas as pd
    import shapely

    ap = argparse.ArgumentParser(description="Compare our lot outlines with the city's current ones.")
    ap.add_argument("--assign", type=Path, required=True, help="an assign run's directory; its GREEN lots are asked about")
    ap.add_argument("--normalized", type=Path, required=True, help="the lot table that run was measured from")
    ap.add_argument("--out", type=Path, default=CONFIG)
    args = ap.parse_args(argv)
    lots = pd.read_parquet(args.assign / "lots.parquet", columns=["TLID", "colour"])
    asks = {str(t).rstrip() for t in lots.loc[lots["colour"] == "green", "TLID"]}
    if args.out.exists():
        asks |= {r["TLID"].rstrip() for r in rows(args.out)}
    ours = pd.read_parquet(args.normalized / "lots.parquet", columns=["county", "tlid", "wkb"], filters=[("tlid", "in", sorted(asks))])
    ours = pd.DataFrame({
        "county": ours["county"],
        "TLID": ours["tlid"].str.rstrip(),
        "geom": [shapely.make_valid(shapely.from_wkb(bytes(w))) for w in ours["wkb"]],
    }).drop_duplicates("TLID", keep=False)  # a number two counties share cannot be asked about by number
    if left := asks - set(ours["TLID"]):
        print(f"not asked, the lot table has no single lot of the number: {sorted(left)[:10]}", file=sys.stderr)
    city = fetch(ours["TLID"])
    city |= standing({t: g for t, g in zip(ours["TLID"], ours["geom"]) if t not in city})
    found = moved(ours, city)
    args.out.write_text(dump(found, datetime.now(timezone.utc).date().isoformat()), encoding="utf-8", newline="\n")
    print(f"{len(ours):,} lots asked: " + (", ".join(f"{k} {n}" for k, n in found["kind"].value_counts().items()) or "none moved"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
