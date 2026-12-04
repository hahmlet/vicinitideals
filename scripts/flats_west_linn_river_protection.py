"""Build West Linn's Chapter 28 permit area: the Willamette and Tualatin River
Protection Area where it holds a Metro Habitat Conservation Area (FOLLOWUPS 105).

CDC 28.030.A.3: "if all, or any part, of a lot or parcel is in the Willamette
Greenway and Tualatin River Protection Area boundaries, and there are HCAs on
the lot or parcel, a Willamette and Tualatin River Protection Area permit shall
be required unless the development proposal is exempt per CDC 28.040."

Both maps are the city's published layers (geo.westlinnoregon.gov, EPSG:2913):

* Operational/WRG_TRP/MapServer/0 Willamette River Greenway Area and /1
  Tualatin River Protection Area -- the overlay zone 28.030.A names;
* Operational/HCA/MapServer/1 Habitat Conservation Area -- Metro's HCA map
  (CDC 02.030, "HCA Map"), HCA_VALUE HIGH / MODERATE / LOW; the "NO HCA"
  polygons (the "Habitat and Impact Areas Not Designated as HCAs" of 28.110.B)
  are left out.

The output is the protection area intersected with the HCAs, one feature per
HCA class. On the city's own taxlots (2026-11-29) the two readings agree
exactly: of the 387 taxlots the protection area reaches, 317 hold an HCA, and
every one of those holds it inside the protection area, so "the lot touches
protection area AND HCA" is "the lot touches their intersection". The
Planning Director's verified exceptions (HCA/MapServer/0) are NOT subtracted:
they can only clear a lot, and the clearing is the city's to confirm.

Run::

    uv run python scripts/flats_west_linn_river_protection.py
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely import get_parts
from shapely.validation import make_valid

BASE = "https://geo.westlinnoregon.gov/server/rest/services/Operational"
OUT = (
    Path(__file__).resolve().parents[1]
    / "flats/config/areas/or/clackamas/west-linn/ch28-river-protection-hca.geojson"
)
CLASSES = ("HIGH", "MODERATE", "LOW")


def _query(layer: str, offset: int = 0) -> dict:
    q = {
        "where": "1=1",
        "outFields": "*",
        "outSR": "2913",
        "f": "geojson",
        "resultOffset": str(offset),
        "resultRecordCount": "1000",
        "orderByFields": "OBJECTID" if "WRG_TRP" in layer else "OBJECTID_1",
    }
    req = urllib.request.Request(
        f"{BASE}/{layer}/query",
        data=urllib.parse.urlencode(q).encode(),
        headers={"User-Agent": "Mozilla/5.0"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.load(resp)


def _all(layer: str) -> list[dict]:
    feats: list[dict] = []
    while True:
        page = _query(layer, len(feats)).get("features", [])
        feats += page
        if len(page) < 1000:
            return feats


def _round(geom, nd: int = 2):
    def walk(c):
        if isinstance(c[0], (int, float)):
            return [round(c[0], nd), round(c[1], nd)]
        return [walk(x) for x in c]

    m = mapping(geom)
    return {"type": m["type"], "coordinates": walk(m["coordinates"])}


def _rounded_valid(geom):
    """Round to 0.01 ft, then repair what rounding pinches (a sliver vertex
    landing on its neighbour's edge) without moving any line further."""
    out = shape(_round(geom))
    if not out.is_valid:
        out = make_valid(out)
        parts = [g for g in get_parts(out) if g.geom_type in ("Polygon", "MultiPolygon")]
        out = unary_union([q for g in parts for q in get_parts(g)])
    return _round(out)


def main() -> None:
    import argparse

    argparse.ArgumentParser(description=__doc__.split(chr(10) * 2)[0]).parse_args()
    area = unary_union(
        [shape(f["geometry"]).buffer(0) for f in _all("WRG_TRP/MapServer/0") + _all("WRG_TRP/MapServer/1")]
    )
    hca = _all("HCA/MapServer/1")
    features = []
    for cls in CLASSES:
        parts = [shape(f["geometry"]).buffer(0) for f in hca if f["properties"]["HCA_VALUE"] == cls]
        got = unary_union(parts).intersection(area)
        got = got.buffer(0)
        if got.is_empty:
            continue
        polys = list(getattr(got, "geoms", [got]))
        polys = [p for p in polys if p.geom_type == "Polygon" and p.area > 1.0]
        geom = unary_union(polys)
        features.append({
            "type": "Feature",
            "properties": {
                "EDGE_FT": 0.0,
                "HOW": "published_layer",
                "HCA_VALUE": cls,
                "POLYGONS": len(polys),
                "AREA_SQFT": round(geom.area),
            },
            "geometry": _rounded_valid(geom),
        })
    doc = {
        "type": "FeatureCollection",
        "name": "west_linn_river_protection_hca",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "area": f"{BASE}/WRG_TRP/MapServer/0 (Willamette River Greenway Area) and /1 (Tualatin River Protection Area)",
            "hca": f"{BASE}/HCA/MapServer/1 (Habitat Conservation Area, Metro Resolution 04-3506A), HCA_VALUE HIGH, MODERATE, LOW",
            "fetched": "2026-11-29",
            "made": "scripts/flats_west_linn_river_protection.py: the protection area intersected with each HCA class",
            "quote": "or/clackamas/west-linn/28.river-protection.txt#L75",
            "says": (
                "if all, or any part, of a lot or parcel is in the Willamette Greenway and Tualatin River "
                "Protection Area boundaries, and there are HCAs on the lot or parcel, a Willamette and "
                "Tualatin River Protection Area permit shall be required"
            ),
            "edge": "EDGE_FT 0: published layers, taken as drawn; only lots of the city's own jurisdiction are asked",
            "not_subtracted": f"{BASE}/HCA/MapServer/0 Verified Habitat Exceptions (13 polygons): they can only clear a lot",
        },
        "features": features,
    }
    OUT.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    print(OUT, [(f["properties"]["HCA_VALUE"], f["properties"]["AREA_SQFT"]) for f in features])


if __name__ == "__main__":
    main()
