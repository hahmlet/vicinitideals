"""Build FLATS' held copy of ODOT's state highways (FOLLOWUPS 343).

Writes ``flats/config/areas/or/state-highways.geojson``: every line of ODOT's
own state highway inventory around the three counties, with the figures OAR
734-051-4020's spacing tables are read by (highway class, expressway, posted
speed, traffic volume), each from ODOT's public map services, joined by the
highway's own key and mileposts. Read by :mod:`flats.geom.state_highway`.

The inventory holds only what the state owns: a stretch handed to a city (82nd
Avenue north of Clatsop, Powell in Gresham, Sandy in Gresham) is not in it.
The build checks that against ODOT's separate ownership layer and refuses a
stretch that layer gives to anyone else.

    uv run python scripts/flats_state_highways.py            # fetch and build
    uv run python scripts/flats_state_highways.py --raw DIR   # keep the fetched layers there

A layer already in ``--raw`` is read, not fetched again.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "flats" / "config" / "areas" / "or" / "state-highways.geojson"
CATALOG = "https://gis.odot.state.or.us/arcgis1006/rest/services/transgis/catalog/MapServer/{}"
LAYERS = {
    "hwy": "https://gis.odot.state.or.us/arcgis1006/rest/services/data_layers/state_highways/MapServer/0",
    "own": CATALOG.format(349),
    "speed": CATALOG.format(158),
    "aadt": CATALOG.format(159),
    "class": CATALOG.format(176),
    "expwy": CATALOG.format(175),
}
#: Multnomah, Clackamas and Washington counties, with a margin.
BOX = "-123.5,44.85,-121.6,45.95"
#: Two mileposts closer than this are one place.
MP_TOL = 0.005
STATE_OWNER = "ODOT"


def ask(url: str, **query: Any) -> dict[str, Any]:
    data = urllib.parse.urlencode(query).encode()
    with urllib.request.urlopen(urllib.request.Request(url + "/query", data=data), timeout=180) as got:
        out = json.load(got)
    if "error" in out:
        raise RuntimeError(f"{url}: {out['error']}")
    return out


def fetch(url: str) -> list[dict[str, Any]]:
    """Every feature of one layer in :data:`BOX`, as GeoJSON features."""
    ids = ask(
        url, where="1=1", geometry=BOX, geometryType="esriGeometryEnvelope", inSR=4326,
        spatialRel="esriSpatialRelIntersects", returnIdsOnly="true", f="json",
    ).get("objectIds") or []
    out: list[dict[str, Any]] = []
    for i in range(0, len(ids), 200):
        some = ",".join(str(x) for x in sorted(ids)[i : i + 200])
        for f in ask(url, objectIds=some, outFields="*", returnGeometry="true", outSR=4326, f="json")["features"]:
            paths = (f.get("geometry") or {}).get("paths")
            out.append({
                "type": "Feature",
                "properties": f["attributes"],
                "geometry": {"type": "MultiLineString", "coordinates": [[p[:2] for p in x] for x in paths]} if paths else None,
            })
    if len(out) != len(ids):
        raise RuntimeError(f"{url}: {len(ids)} features listed, {len(out)} read")
    return out


def spans(features: Sequence[Mapping[str, Any]], field: str) -> dict[str, list[tuple[float, float, Any]]]:
    out: dict[str, list[tuple[float, float, Any]]] = {}
    for f in features:
        p = f["properties"]
        if p.get("LRS_KEY") and p.get(field) is not None:
            out.setdefault(p["LRS_KEY"], []).append((float(p["BEGMP"]), float(p["ENDMP"]), p[field]))
    return out


def over(held: Mapping[str, Sequence[tuple[float, float, Any]]], key: str, a: float, b: float) -> list[Any]:
    """Each value of ``held`` on the stretch ``a`` to ``b`` of highway ``key``."""
    a, b = min(a, b), max(a, b)
    return [v for lo, hi, v in held.get(key, ()) if min(b, hi) - max(a, lo) > min(MP_TOL, (b - a) / 2.0)]


def build(raw: Mapping[str, Sequence[Mapping[str, Any]]]) -> tuple[list[dict[str, Any]], int]:
    """The merged features (EPSG:2913), and how many stretches were left out
    as another's by the ownership layer."""
    import shapely
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform

    to = Transformer.from_crs("EPSG:4326", "EPSG:2913", always_xy=True).transform
    owner, speed = spans(raw["own"], "OWNER_NM"), spans(raw["speed"], "SPEED")
    volume, cls = spans(raw["aadt"], "AADT"), spans(raw["class"], "SCS")
    fast = spans(raw["expwy"], "HWYNUMB")
    groups: dict[tuple[Any, ...], list[Any]] = {}
    dropped = 0
    for f in raw["hwy"]:
        if not f["geometry"]:
            continue
        p = f["properties"]
        at = (p["LRS_KEY"], float(p["BEGMP"]), float(p["ENDMP"]))
        owners = over(owner, *at)
        if owners and not any(str(o).startswith(STATE_OWNER) for o in owners):
            dropped += 1
            continue
        speeds, volumes, classes = over(speed, *at), over(volume, *at), over(cls, *at)
        key = (
            p["HWYNUMB"], p["HWYNAME"], p["RDWY_TYP"],
            classes[0] if len(set(classes)) == 1 else None,
            bool(over(fast, *at)),
            max(speeds) if speeds else None,
            max(volumes) if volumes else None,
        )
        groups.setdefault(key, []).append(transform(to, shape(f["geometry"])))
    out = []
    for key, geoms in sorted(groups.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
        line = shapely.line_merge(shapely.union_all(geoms))
        line = shapely.set_precision(shapely.simplify(line, 0.25), 0.1)
        number, name, kind, scs, express, mph, aadt = key
        out.append({
            "type": "Feature",
            "properties": {
                "HWYNUMB": number, "HWYNAME": name, "RDWY_TYP": kind, "CLASS": scs,
                "EXPRESSWAY": express, "SPEED": mph, "AADT": aadt,
            },
            "geometry": json.loads(shapely.to_geojson(line)),
        })
    return out, dropped


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, default=None, help="folder of the fetched layers, one <name>.geojson each")
    parser.add_argument("--fetched", default=date.today().isoformat(), help="the day the raw layers were fetched")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    raw: dict[str, list[dict[str, Any]]] = {}
    for name, url in LAYERS.items():
        held = args.raw / f"{name}.geojson" if args.raw else None
        if held is not None and held.is_file():
            raw[name] = json.loads(held.read_text(encoding="utf-8"))["features"]
        else:
            raw[name] = fetch(url)
            if held is not None:
                held.write_text(json.dumps({"type": "FeatureCollection", "features": raw[name]}), encoding="utf-8")
        print(f"{name}: {len(raw[name]):,} features")
    features, dropped = build(raw)
    source = {
        "map": "ODOT State Highways (the state's highway inventory), with class, expressway, posted speed and AADT joined by LRS key and milepost",
        "fetched": args.fetched,
        "layers": {
            name: {
                "url": url,
                "effective_year": sorted({str(f["properties"].get("EFFECTV_DT")) for f in raw[name]})[-1],
                "processed": sorted({str(f["properties"].get("GIS_PRC_DT")) for f in raw[name]})[-1],
            }
            for name, url in LAYERS.items()
        },
        "left_out": f"{dropped} stretches the ownership layer gives to another owner",
        "built_by": "scripts/flats_state_highways.py",
    }
    head = {
        "type": "FeatureCollection", "name": "state_highways",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": source,
    }
    body = ",\n".join(json.dumps(f, separators=(",", ":")) for f in features)
    text = json.dumps(head, separators=(",", ":"))[:-1] + ',"features":[\n' + body + "\n]}\n"
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out} ({len(features):,} lines, {len(text) / 1e6:.1f} MB; {dropped} left out)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
