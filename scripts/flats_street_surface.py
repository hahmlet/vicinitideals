"""Fetch the streets Portland's own record calls gravel or impassable (FOLLOWUPS 540).

PBOT publishes the surface of every street it has inspected. This keeps the two
kinds that are not pavement, GRAVEL and UNKNOWN (drawn "Impassable" on the
city's map), in the repo, where :mod:`flats.geom.street_surface` reads them.

    uv run python scripts/flats_street_surface.py            # write the file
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
PAGE, PAUSE_S = 1000, 3.0
OUT = Path(__file__).resolve().parents[1] / "flats/config/areas/or/multnomah/portland/street-surface.geojson"


def _ask(**params: object) -> dict:
    body = urllib.parse.urlencode({"f": "json", **params}).encode()
    req = urllib.request.Request(f"{LAYER}/query", body, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as got:
        doc = json.load(got)
    if "error" in doc:
        raise RuntimeError(doc["error"])
    return doc


def fetch() -> list[dict]:
    want = int(_ask(where=WHERE, returnCountOnly="true")["count"])
    rows: list[dict] = []
    while len(rows) < want:
        page = _ask(
            where=WHERE, outFields=FIELDS, outSR=2913, orderByFields="OBJECTID",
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    doc = collection(fetch(), dt.date.today().isoformat())
    head = {k: v for k, v in doc.items() if k != "features"}
    lines = ",\n".join(json.dumps(f, separators=(",", ":"), ensure_ascii=False) for f in doc["features"])
    text = json.dumps(head, ensure_ascii=False)[:-1] + ', "features": [\n' + lines + "\n]}\n"
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"{args.out}: {len(doc['features']):,} lines")


if __name__ == "__main__":
    main()
