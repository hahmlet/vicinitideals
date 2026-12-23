"""Hold the federal map's streams that Washington County's drainage flags miss
(FOLLOWUPS 349, item 4).

An unincorporated lot within 250 ft of a stream is held by one of three stream
maps (Lot Analysis/quadfit/config/overlays.yaml ``washington_drainage_hazard``,
``_metro``, ``_nhd``), which is why Clean Water Services' own 200 ft
(``cws_offmap_nhd``; "If Water Quality Sensitive Areas appear on or within
200 feet of a site", flats/provenance/docs/or/cws.dc-standards.ch3.txt#L186-L188)
is not asked of it. The federal high-resolution map draws streams none of the
three do, and a lot beside one had only its habitat flag.
:func:`flats.ingest.quadfit.washington_habitat_released` keeps the flag there.

Writes ``role: stream``, every part of that map's streams more than 50 ft from a
line of the three (a lot within 200 ft of the rest is within their 250 ft) and
within 1,500 ft of an unincorporated lot, and ``role: coverage``, the ground the
map was asked for. Coordinates are rounded to 0.1 ft. Run on LXC 137::

    python scripts/flats_washington_streams_off_map.py --quadfit <data/quadfit_relN> --out <file>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

FEDERAL = "cws_offmap_nhd"
THREE = ("washington_drainage_hazard", "washington_drainage_hazard_metro", "washington_drainage_hazard_nhd")
SAME_FT, NEAR_FT, SQUARE_FT = 50.0, 1500.0, 1000.0


def main() -> int:
    import pyarrow.parquet as pq
    import shapely
    from pyproj import Transformer
    from shapely.geometry import box, mapping, shape

    from flats.ingest.sources import load_pipeline

    ap = argparse.ArgumentParser()
    ap.add_argument("--quadfit", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    def read(layer: str):
        data = json.loads((a.quadfit / "raw" / f"overlay_{layer}.geojson").read_text(encoding="utf-8"))
        return shapely.union_all([shape(f["geometry"]) for f in data["features"] if f.get("geometry")])

    parts = pq.read_table(a.quadfit / "s4_lots.parquet", columns=["TLID", "jurisdiction", "wkb"]).to_pandas()
    lots = shapely.from_wkb(parts.wkb[parts.jurisdiction == "washington_unincorporated"].values)
    centres = shapely.get_coordinates(shapely.centroid(lots)) // SQUARE_FT
    ground = shapely.union_all(
        [
            shapely.box(x * SQUARE_FT, y * SQUARE_FT, (x + 1) * SQUARE_FT, (y + 1) * SQUARE_FT)
            for x, y in sorted({(int(x), int(y)) for x, y in centres})
        ]
    ).buffer(NEAR_FT)
    three = shapely.STRtree(shapely.get_parts(shapely.union_all([read(n) for n in THREE])))
    kept = []
    for part in shapely.get_parts(shapely.intersection(read(FEDERAL), ground)):
        near = three.geometries[three.query(part, predicate="dwithin", distance=SAME_FT)]
        kept.append(part.difference(shapely.union_all(shapely.buffer(near, SAME_FT))))
    whole = shapely.set_precision(shapely.union_all(kept), 0.1)
    west, south, east, north = load_pipeline().datasets[f"overlay_{FEDERAL}"].bbox_4326
    asked = box(west, south, east, north).segmentize(0.01)
    asked = shapely.transform(asked, Transformer.from_crs(4326, 2913, always_xy=True).transform, interleaved=False)
    features = [
        {"type": "Feature", "properties": {"role": "stream"}, "geometry": mapping(p)}
        for p in shapely.get_parts(whole)
        if not p.is_empty
    ]
    features.append(
        {"type": "Feature", "properties": {"role": "coverage"}, "geometry": mapping(shapely.set_precision(asked, 0.1))}
    )
    out = {
        "type": "FeatureCollection",
        "name": "washington_federal_streams_off_the_drainage_maps",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "federal": FEDERAL,
            "less": list(THREE),
            "same_within_ft": SAME_FT,
            "quadfit": a.quadfit.name,
            "script": "scripts/flats_washington_streams_off_map.py",
        },
        "features": features,
    }
    a.out.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(len(lots), "lots,", len(features) - 1, "streams,", round(whole.length), "ft,", a.out.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
