"""Build the light-rail station LAND file Hillsboro's station bands read.

Writes ``flats/config/areas/or/washington/hillsboro/lrt-station-land.geojson``
(EPSG:2913), read by :mod:`flats.geom.station_land`. Three public sources,
all fetched fresh on each run:

* Metro RLIS "Light_rail_stations" (the registry's ``transit_rail_stations``):
  the MAX station points, which name the traced stations and place the
  search. (A station not traced here still caps the measure through the
  lot's own point distance, ``lrt_station_ft``.)
* OpenStreetMap (Overpass API): light-rail platform polygons, transit-centre
  bus platforms and park-and-ride lots round the traced stations.
* PortlandMaps "Regional Taxlots" (Metro RLIS taxlots with the assessor's
  owner of record): Washington County taxlots owned by TriMet.

Run::

    uv run python scripts/flats_station_land.py

Re-run when a station opens or TriMet buys or sells station land; the file's
``source`` block records the date and the counts.
"""

from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

OUT = Path("flats/config/areas/or/washington/hillsboro/lrt-station-land.geojson")
STATIONS = (
    "https://services2.arcgis.com/McQ0OlIABe29rJJy/arcgis/rest/services/"
    "Light_rail_stations/FeatureServer/0/query"
)
OVERPASS = "https://overpass-api.de/api/interpreter"
TAXLOTS = "https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0/query"
#: The same feet as the lots' EPSG:2913 without its datum step: asked for in
#: 2913 the taxlot server moves a lot 4.2 ft off the held taxlots (FOLLOWUPS 398).
FETCH_SRID = 2269
#: OpenStreetMap's degrees do want the step: with it the platforms lie on the
#: ones three aerial photos show, without it 3.6 ft west and 2.1 ft north of
#: them (FOLLOWUPS 602).
OSM_FT_SRID = 2913
AGENT = {"User-Agent": "flats-station-land-client"}

#: The MAX stations whose land is traced: every station within reach of a
#: Hillsboro lot under its 2,600 ft bands, Hatfield Government Center east to
#: Elmonica/SW 170th Ave (RLIS STATION names).
TRACED = (
    "Hatfield Government Center",
    "Hillsboro Central/SE 3rd TC",
    "Hillsboro Health District",
    "Washington/SE 12th Ave",
    "Hillsboro Airport/Fairgrounds",
    "Hawthorn Farm",
    "Orenco",
    "Quatama",
    "Willow Creek/SW 185th Ave TC",
    "Elmonica/SW 170th Ave",
)
#: How far from a traced station's platform an OSM bus platform or
#: park-and-ride lot is still taken as that station's: the farthest such lot
#: on the line (Willow Creek's) begins about 300 ft off its platform.
REACH_FT = 1_500.0
#: A TriMet taxlot is station land where it holds (touches within this many
#: feet of) a platform, bus platform or park-and-ride lot.
TOUCH_FT = 5.0


def _get(url: str, params: dict[str, str]) -> dict:
    data = urllib.parse.urlencode(params).encode()
    request = urllib.request.Request(url, data=data, headers=AGENT)
    with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 (fixed https URLs)
        return json.loads(response.read().decode("utf-8"))


def build(today: str) -> dict:
    from pyproj import Transformer
    from shapely.geometry import LineString, Polygon, mapping, shape
    from shapely.ops import unary_union

    to_ft = Transformer.from_crs(4326, OSM_FT_SRID, always_xy=True)
    stations = _get(
        STATIONS,
        {
            "where": "STATUS='Existing' AND TYPE='MAX'",
            "outFields": "STATION",
            "outSR": "2913",
            "f": "geojson",
        },
    )["features"]
    points = {f["properties"]["STATION"]: shape(f["geometry"]) for f in stations}
    missing = [s for s in TRACED if s not in points]
    if missing:
        raise SystemExit(f"RLIS no longer names {missing}; update TRACED")
    traced = {s: points[s] for s in TRACED}

    to_deg = Transformer.from_crs(FETCH_SRID, 4326, always_xy=True)
    xs = [p.x for p in traced.values()]
    ys = [p.y for p in traced.values()]
    pad = REACH_FT + 500.0
    w, s = to_deg.transform(min(xs) - pad, min(ys) - pad)
    e, n = to_deg.transform(max(xs) + pad, max(ys) + pad)
    bbox = f"{s:.5f},{w:.5f},{n:.5f},{e:.5f}"
    query = (
        "[out:json][timeout:120];("
        f'way["railway"="platform"]({bbox});'
        f'way["public_transport"="platform"]({bbox});'
        f'way["amenity"="parking"]["park_ride"]({bbox});'
        ");out tags geom;"
    )
    osm = _get(OVERPASS, {"data": query})["elements"]

    def geom(element: dict):
        pts = [to_ft.transform(p["lon"], p["lat"]) for p in element.get("geometry") or []]
        if len(pts) >= 4 and pts[0] == pts[-1]:
            return Polygon(pts)
        return LineString(pts) if len(pts) >= 2 else None

    def nearest(g) -> tuple[str, float]:
        name, point = min(traced.items(), key=lambda kv: kv[1].distance(g))
        return name, point.distance(g)

    features: list[dict] = []
    platforms: list = []
    for el in osm:
        tags = el.get("tags") or {}
        if tags.get("light_rail") != "yes" or tags.get("train") == "yes":
            continue
        g = geom(el)
        if g is None:
            continue
        name, d = nearest(g)
        if d > 300.0:
            continue
        platforms.append(g)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "reading": "platform",
                    "station": name,
                    "source": f"osm way/{el['id']}",
                    "what": f"light-rail platform ({tags.get('name') or 'unnamed'})",
                },
                "geometry": mapping(g),
            }
        )
    platform_union = unary_union(platforms)
    stop_parts = list(platforms)
    for el in osm:
        tags = el.get("tags") or {}
        bus = tags.get("bus") == "yes" and tags.get("light_rail") != "yes"
        park = tags.get("amenity") == "parking" and tags.get("park_ride") not in (None, "no")
        if not (bus or park):
            continue
        g = geom(el)
        if g is None or g.distance(platform_union) > REACH_FT:
            continue
        stop_parts.append(g)
        name, _ = nearest(g)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "reading": "land",
                    "station": name,
                    "source": f"osm way/{el['id']}",
                    "what": "transit-centre bus platform" if bus else
                    f"park-and-ride lot ({tags.get('name') or 'unnamed'})",
                },
                "geometry": mapping(g),
            }
        )
    stop_union = unary_union(stop_parts)
    lots = _get(
        TAXLOTS,
        {
            "where": "COUNTY='W' AND (OWNER1 LIKE 'TRI-COUNTY MET%' OR OWNER1 LIKE 'TRI COUNTY MET%'"
            " OR OWNER1 LIKE 'TRIMET%' OR OWNER1 LIKE 'TRI-MET%' OR OWNER1 LIKE 'TRI MET%')",
            "outFields": "TLID,OWNER1",
            "outSR": str(FETCH_SRID),
            "inSR": str(FETCH_SRID),
            "geometryType": "esriGeometryEnvelope",
            "geometry": f"{min(xs) - pad},{min(ys) - pad},{max(xs) + pad},{max(ys) + pad}",
            "f": "geojson",
        },
    )["features"]
    held = 0
    for f in lots:
        g = shape(f["geometry"])
        if g.distance(stop_union) > TOUCH_FT:
            continue
        held += 1
        name, _ = nearest(g)
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "reading": "land",
                    "station": name,
                    "source": f"taxlot {str(f['properties']['TLID']).strip()}",
                    "what": f"taxlot owned by {f['properties']['OWNER1']} holding stop facilities",
                },
                "geometry": mapping(g),
            }
        )
    # The platforms are land too: every reading of the station holds them.
    for g in platforms:
        name, _ = nearest(g)
        features.append(
            {
                "type": "Feature",
                "properties": {"reading": "land", "station": name, "source": "platform", "what": "light-rail platform"},
                "geometry": mapping(g),
            }
        )
    return {
        "type": "FeatureCollection",
        "name": "lrt-station-land",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "built_by": "scripts/flats_station_land.py",
            "retrieved": today,
            "stations": f"{STATIONS} (STATUS='Existing' AND TYPE='MAX'), {len(points)} stations",
            "osm": f"{OVERPASS} (railway/public_transport platforms, amenity=parking with park_ride), (c) OpenStreetMap contributors, ODbL",
            "taxlots": f"{TAXLOTS} (COUNTY='W', TriMet owner names), {len(lots)} TriMet taxlots in the box, {held} holding stop facilities",
            "traced": list(TRACED),
            "readings": (
                "platform: the light-rail platforms, which every reading of 'station' holds, so the distance to "
                "them is the farthest the station can be. land: the platforms, transit-centre bus platforms, "
                "park-and-ride lots (shared lots included) and every TriMet taxlot holding one of them -- wider "
                "than Hillsboro's defined Transit Station (CDC 12.01.500, 12.01/12.01.500.txt#L654), so the "
                "distance to it is the nearest the station can be."
            ),
        },
        "features": features,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--retrieved", default=date.today().isoformat())
    args = parser.parse_args(argv)
    data = build(args.retrieved)
    args.out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for f in data["features"]:
        counts[f["properties"]["reading"]] = counts.get(f["properties"]["reading"], 0) + 1
    print(args.out, counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
