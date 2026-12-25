"""Fetch the streets Portland's own records call gravel or impassable (FOLLOWUPS 540).

PBOT publishes the surface of every street it has inspected. This keeps the two
kinds that are not pavement, GRAVEL and UNKNOWN (drawn "Impassable" on the
city's map), in the repo, where :mod:`flats.geom.street_surface` reads them,
with every stretch on the city's list of gravel streets its crews regrade.

    uv run python scripts/flats_street_surface.py            # write both files
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

LAYER = "https://www.portlandmaps.com/arcgis/rest/services/Public/PBOT_Assets/MapServer/140"
WHERE = "SurfaceType IN ('GRAVEL','UNKNOWN')"
FIELDS = "OBJECTID,AssetID,Streetname,BegLocation,EndLocation,SurfaceType,PaveWidth,LastInspectionDate"
#: The gravel streets the city's crews regrade, every row of it.
UPKEEP = "https://www.portlandmaps.com/arcgis/rest/services/Public/PBOT_Maintenance/MapServer/7"
UPKEEP_FIELDS = "OBJECTID,streetname,beglocation,endlocation,finishwork"
PAGE, PAUSE_S = 1000, 3.0
OUT = Path(__file__).resolve().parents[1] / "flats/config/areas/or/multnomah/portland/street-surface.geojson"
UPKEEP_OUT = OUT.with_name("gravel-street-upkeep.geojson")


def _ask(layer: str, **params: object) -> dict:
    body = urllib.parse.urlencode({"f": "json", **params}).encode()
    req = urllib.request.Request(f"{layer}/query", body, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as got:
        doc = json.load(got)
    if "error" in doc:
        raise RuntimeError(doc["error"])
    return doc


def fetch(layer: str = LAYER, where: str = WHERE, fields: str = FIELDS) -> list[dict]:
    want = int(_ask(layer, where=where, returnCountOnly="true")["count"])
    rows: list[dict] = []
    while len(rows) < want:
        page = _ask(
            layer, where=where, outFields=fields, outSR=2913, orderByFields="OBJECTID",
            resultOffset=len(rows), resultRecordCount=PAGE,
        )["features"]
        if not page:
            raise RuntimeError(f"the layer says {want} rows and gave {len(rows)}")
        rows += page
        time.sleep(PAUSE_S)
    return rows


def _day(ms: int | None) -> str | None:
    return None if ms is None else (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=ms)).date().isoformat()


def collection(rows: list[dict], fetched: str) -> dict:
    features = []
    for row in sorted(rows, key=lambda r: str(r["attributes"]["AssetID"])):
        a = row["attributes"]
        for path in (row.get("geometry") or {}).get("paths", []):
            features.append({
                "type": "Feature",
                "properties": {
                    "ASSET": a["AssetID"], "STREET": a["Streetname"],
                    "FROM": a["BegLocation"], "TO": a["EndLocation"],
                    "SURFACE": a["SurfaceType"], "WIDTH_FT": a["PaveWidth"], "INSPECTED": _day(a["LastInspectionDate"]),
                },
                "geometry": {"type": "LineString", "coordinates": [[round(x, 1), round(y, 1)] for x, y, *_ in path]},
            })
    raw = json.dumps(rows, sort_keys=True).encode("utf-8")
    return {
        "type": "FeatureCollection",
        "name": "portland_street_surface_unpaved",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "map": "Portland Bureau of Transportation, 'Street Surface' (PBOT_Assets layer 140): pavement surface as "
                   "recorded in the city's pavement management system",
            "url": LAYER,
            "fetched": fetched,
            "raw_sha256": hashlib.sha256(raw).hexdigest(),
            "rows": f"{len(rows):,} segments, every one whose SurfaceType is GRAVEL or UNKNOWN; coordinates rounded to 0.1 ft.",
            "surface": "SURFACE is the record's word. The layer's own description: 'Streets which are passable but have a "
                       "dirt or gravel surface are identified as Unpaved. Where street segments are mapped, but no passable "
                       "road surface exists, the surface is identified as Impassable.' GRAVEL is the first, UNKNOWN the second.",
            "width": "WIDTH_FT is the record's PaveWidth, a figure it keeps for these streets too: it is no pavement.",
            "dated": "INSPECTED is the record's LastInspectionDate, 2002 to 2018 and mostly 2003 to 2013: a street may have "
                     "been paved since.",
            "read_by": "flats/geom/street_surface.py (FOLLOWUPS 540)",
        },
        "features": features,
    }


def upkeep(rows: list[dict], fetched: str) -> dict:
    features = []
    for row in sorted(rows, key=lambda r: int(r["attributes"]["OBJECTID"])):
        a = row["attributes"]
        for path in (row.get("geometry") or {}).get("paths", []):
            features.append({
                "type": "Feature",
                "properties": {
                    "ID": a["OBJECTID"], "STREET": " ".join((a["streetname"] or "").split()),
                    "FROM": a["beglocation"], "TO": a["endlocation"], "WORKED": _day(a["finishwork"]),
                },
                "geometry": {"type": "LineString", "coordinates": [[round(x, 1), round(y, 1)] for x, y, *_ in path]},
            })
    return {
        "type": "FeatureCollection",
        "name": "portland_gravel_street_upkeep",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "map": "Portland Bureau of Transportation, 'Gravel Street Maintenance' (PBOT_Maintenance layer 7)",
            "url": UPKEEP,
            "fetched": fetched,
            "raw_sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest(),
            "rows": f"{len(rows):,} stretches, every row of the layer; coordinates rounded to 0.1 ft.",
            "list": "The layer's own description: 'PBOT MO crews re-surface and grade identified gravel streets across "
                    "Portland during the winter months.'",
            "dated": "WORKED is the layer's finishwork: the day a crew finished this winter, empty where none has yet. The "
                     "list itself is the city's current one on the day it was fetched.",
            "read_by": "flats/geom/street_surface.py (FOLLOWUPS 540)",
        },
        "features": features,
    }


def _write(doc: dict, out: Path) -> None:
    head = {k: v for k, v in doc.items() if k != "features"}
    lines = ",\n".join(json.dumps(f, separators=(",", ":"), ensure_ascii=False) for f in doc["features"])
    text = json.dumps(head, ensure_ascii=False)[:-1] + ', "features": [\n' + lines + "\n]}\n"
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"{out}: {len(doc['features']):,} lines")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--upkeep-out", type=Path, default=UPKEEP_OUT)
    args = ap.parse_args()
    today = dt.date.today().isoformat()
    _write(collection(fetch(), today), args.out)
    _write(upkeep(fetch(UPKEEP, "1=1", UPKEEP_FIELDS), today), args.upkeep_out)


if __name__ == "__main__":
    main()
