"""List the GREENs whose plan stands on one of Portland's Heritage Trees (FOLLOWUPS 671).

A Heritage Tree may not be cut, pruned or injured without the city's consent (PCC 11.20.060 F and H),
and the roots of a tree that stays are guarded for one foot round the trunk per inch of its thickness:
nothing new closer than half of that, and less than a quarter of the ground covered (PCC 11.60.030
C.1.a). This reads the city's public tree map and a finished run's answers, and prints each GREEN with a
trunk, a half zone or a quarter of a zone under the building, the car park, the drive or the drive's
last stretch over the strip by the street. It changes no colour: a person reads each lot on a photo and
types it in ``flats/config/reader_holds.yaml`` or ``reader_notes.csv``. Run it on every new release::

    python scripts/flats_heritage_trees.py --answers <run>/lots.parquet [--trees trees.json] [--all]

The tree stands where the map says, but a lot of ``flats/config/map_shift.csv`` is drawn some feet off the
ground it means: take the shift out before believing a distance (9038 N Fortune). ``--all`` prints the
lots a person has already held or noted too. Only Portland's trees are asked for; Beaverton's were read
by hand, and no other city with a GREEN was found to publish a map of them.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import shapely
from shapely.geometry.base import BaseGeometry

LAYER = (
    "https://www.portlandmaps.com/arcgis/rest/services/Public/Parks_Misc/MapServer/21/query"
    "?where=1%3D1&outFields=COMMON,SITE_ADDRESS,DIAMETER&outSR=2913&f=json&resultRecordCount=1000"
)
ITEM = 671
STREET_FT = 25.0  # the drawing stops at the lot line; the strip and walk beyond it are about this deep
LANE_FT = 40.0  # a lane beside the building stops at the yard line, a front yard short of the lot line
UNKNOWN_IN = 60.0  # three trees have no trunk size on the map: taken thick, so they are looked at
PARTS = ("building", "court", "lane", "drive")


def fetch() -> list[dict[str, Any]]:
    """The city's trees: where, what, how thick. The map names owners too; they are not asked for."""
    with urllib.request.urlopen(LAYER, timeout=60) as got:  # noqa: S310 -- one fixed public address
        doc = json.load(got)
    if doc.get("exceededTransferLimit") or not doc.get("features"):
        raise SystemExit("the city's tree map came back short or empty")
    return [
        {**f["geometry"], "name": f["attributes"]["COMMON"], "addr": f["attributes"]["SITE_ADDRESS"], "dia": f["attributes"]["DIAMETER"]}
        for f in doc["features"]
    ]


def _shape(rings: Any) -> BaseGeometry | None:
    if not rings:
        return None
    if isinstance(rings[0][0], (int, float)):
        return shapely.Polygon(rings).buffer(0)
    return shapely.union_all([g for g in map(_shape, rings) if g is not None])


def mouth(way: BaseGeometry, court: BaseGeometry, reach: float) -> BaseGeometry:
    """The ground a car crosses past the end of the drawn ``way``: its edge farthest from the car
    park, carried ``reach`` feet on."""
    pts = list(way.exterior.coords)
    edges = [(a, b) for a, b in zip(pts, pts[1:], strict=False) if math.dist(a, b) > 1]
    a, b = max(edges, key=lambda e: court.distance(shapely.Point((e[0][0] + e[1][0]) / 2, (e[0][1] + e[1][1]) / 2)))
    w = math.dist(a, b)
    nx, ny = (b[1] - a[1]) / w, (a[0] - b[0]) / w
    c = way.centroid
    if (c.x - a[0]) * nx + (c.y - a[1]) * ny > 0:
        nx, ny = -nx, -ny
    return shapely.Polygon([a, b, (b[0] + nx * reach, b[1] + ny * reach), (a[0] + nx * reach, a[1] + ny * reach)]).buffer(0)


def parts(drawing: Mapping[str, Any]) -> dict[str, BaseGeometry]:
    got = {k: g for k in PARTS if (g := _shape(drawing.get(k))) is not None and not g.is_empty}
    way = got.get("drive") or got.get("lane")
    if way is not None and "court" in got and way.geom_type == "Polygon":
        got["mouth"] = mouth(way, got["court"], STREET_FT if "drive" in got else LANE_FT)
    return got


def clash(plan: Mapping[str, BaseGeometry], tree: Mapping[str, Any]) -> dict[str, Any] | None:
    """How ``plan`` meets one tree: ``trunk`` touched, inside the ``half`` zone, over a ``quarter`` of
    the whole zone, or merely in the ``zone``; None when it is clear. Feet from the trunk's face."""
    dia = float(tree["dia"] or UNKNOWN_IN)
    at, trunk = shapely.Point(tree["x"], tree["y"]), dia / 24
    part, near = min(((k, g.distance(at) - trunk) for k, g in plan.items()), key=lambda p: p[1])
    if near >= dia:
        return None
    zone = at.buffer(trunk + dia)
    share = shapely.union_all(list(plan.values())).intersection(zone).area / zone.area
    how = "trunk" if near <= 0 else "half" if near < dia / 2 else "quarter" if share >= 0.25 else "zone"
    return {"how": how, "part": part, "feet": round(max(near, 0.0), 1), "share": round(100 * share), "zone_ft": dia}


def hits(rows: Iterable[tuple[str, str]], trees: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """``rows`` of (TLID, drawing JSON) against every tree, worst first."""
    index = shapely.STRtree([shapely.Point(t["x"], t["y"]) for t in trees])
    reach = max(float(t["dia"] or UNKNOWN_IN) for t in trees) * 25 / 24
    out = []
    for tlid, drawing in rows:
        plan = parts(json.loads(drawing)) if drawing else {}
        if not plan:
            continue
        for i in index.query(shapely.union_all(list(plan.values())).buffer(reach)):
            if (c := clash(plan, trees[i])) is not None:
                out.append({"tlid": tlid, **c, "tree": trees[i]["name"], "tree_at": trees[i]["addr"]})
    order = ("trunk", "half", "quarter", "zone")
    return sorted(out, key=lambda h: (order.index(h["how"]), h["feet"], h["tlid"]))


def read_already() -> set[str]:
    """The lots a person has held or noted for this item, or for a tree under another item."""
    from flats.ingest import reader_holds, reader_notes

    said = [*reader_notes.load().items(), *reader_holds.load().items()]
    return {t for t, why in said if f"FOLLOWUPS {ITEM}" in why or "Heritage Tree" in why}


def main(argv: Sequence[str] | None = None) -> int:
    import pyarrow.parquet as pq

    ap = argparse.ArgumentParser(description="GREENs whose plan stands on a Portland Heritage Tree.")
    ap.add_argument("--answers", type=Path, required=True, help="a run's lots.parquet (TLID, colour, drawing)")
    ap.add_argument("--trees", type=Path, help="a saved copy of the trees, where the city's map cannot be reached")
    ap.add_argument("--all", action="store_true", help="also the lots a person has already read")
    args = ap.parse_args(argv)
    trees = json.loads(args.trees.read_text(encoding="utf-8")) if args.trees else fetch()
    got = pq.read_table(args.answers, columns=["TLID", "drawing"], filters=[("colour", "=", "green")]).to_pydict()
    done = set() if args.all else read_already()
    found = [h for h in hits(zip(got["TLID"], got["drawing"], strict=True), trees) if h["tlid"].rstrip() not in done]
    print(f"{len(trees)} trees, {len(got['TLID'])} GREENs, {len({h['tlid'] for h in found})} lots to read")
    for h in found:
        print("{tlid!r} {how}: {part} {feet} ft from the trunk, {share}% of a {zone_ft:.0f} ft zone; {tree}, {tree_at}".format(**h))
    return 1 if any(h["how"] != "zone" for h in found) else 0


if __name__ == "__main__":
    sys.exit(main())
