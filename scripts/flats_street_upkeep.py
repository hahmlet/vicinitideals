"""Fetch who keeps up each street in Portland, by the city's own map (FOLLOWUPS 608).

PBOT publishes the pavement of every street with its owner and who maintains it.
Portland allows no fourplex on a lot whose only street no city, county or state
maintains (33.110.265.E), so :mod:`flats.geom.street_upkeep` reads this copy at
the assign step. Every segment is kept, the maintained ones too: a street that
is on the map nowhere is a street nobody has read.

    uv run python scripts/flats_street_upkeep.py            # write the file
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from flats_street_surface import _write, fetch  # noqa: E402

LAYER = "https://www.portlandmaps.com/arcgis/rest/services/Public/BDS_Layers/MapServer/56"
FIELDS = "OBJECTID,AssetID,Owner,MaintResp,Streetname,BegLocation,EndLocation"
OUT = Path(__file__).resolve().parents[1] / "flats/config/areas/or/multnomah/portland/street-upkeep.geojson"


def collection(rows: list[dict], fetched: str) -> dict:
    features = []
    for row in sorted(rows, key=lambda r: str(r["attributes"]["AssetID"])):
        a = row["attributes"]
        for path in (row.get("geometry") or {}).get("paths", []):
            features.append({
                "type": "Feature",
                "properties": {
                    "ASSET": a["AssetID"], "STREET": " ".join((a["Streetname"] or "").split()),
                    "OWNER": a["Owner"], "KEPT_BY": a["MaintResp"],
                },
                "geometry": {"type": "LineString", "coordinates": [[round(x, 1), round(y, 1)] for x, y, *_ in path]},
            })
    raw = json.dumps(rows, sort_keys=True).encode("utf-8")
    return {
        "type": "FeatureCollection",
        "name": "portland_street_upkeep",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "map": "Portland Bureau of Transportation, 'Pavement - Maintained and Non-Maintained' (BDS_Layers layer 56)",
            "url": LAYER,
            "fetched": fetched,
            "raw_sha256": hashlib.sha256(raw).hexdigest(),
            "rows": f"{len(rows):,} segments, every row of the layer; coordinates rounded to 0.1 ft.",
            "words": "OWNER and KEPT_BY are the record's Owner and MaintResp. The layer's own legend calls PDXTRANS / PDXTRANS 'City "
                     "Maintained', a county / PDXTRANS 'County Pocket Maintained', ODOT / ODOT 'State', and a county / PRIVATE "
                     "'County Pocket Non-Maintained'. PDXTRANS / PRIVATE is a public street the city does not maintain. 'Other' is SE "
                     "Clatsop St on the city line, whose comments say the city or Multnomah County keeps the northern half and Happy "
                     "Valley or Clackamas County the southern.",
            "dated": "The layer says 'Update Frequency: Continually'; it carries no date of its own.",
            "read_by": "flats/geom/street_upkeep.py (FOLLOWUPS 608)",
        },
        "features": features,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    _write(collection(fetch(LAYER, "1=1", FIELDS), dt.date.today().isoformat()), args.out)


if __name__ == "__main__":
    main()
