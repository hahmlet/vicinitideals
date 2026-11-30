"""Hold Clackamas County's habitat conservation areas near the lots s5o flags.

quadfit flags a lot ``clackamas_hca`` where it touches any polygon of Metro's
Title 13 layer, the stand-in for the county's adopted HCA Map, and that layer
carries ``NO HCA`` polygons as well as the High, Moderate and Low ones
(Lot Analysis/quadfit/config/overlays.yaml ``clackamas_hca`` has no
``keep_where``; its own carve ``clackamas_hca_core`` keeps the three). ZDO 706
reaches only the HCA District: "all parcels containing a Habitat Conservation
Area (HCA)" and "any area that is less than 100 feet outside the boundary of an
HCA" (flats/provenance/docs/or/clackamas/_unincorporated/zdo.706.txt#L7). A lot
holding no High, Moderate or Low HCA and standing 100 ft or more from every one
is outside the district, and Section 706 asks nothing of it.

This script writes those polygons, clipped to 120 ft around every lot s5o
flags, and the ground they were clipped to (``role: coverage``), so the bridge
can measure a flagged lot against them
(:func:`flats.ingest.quadfit.clackamas_hca_released`). A lot whose 100 ft reach
leaves the coverage is not measured and keeps its flag. Coordinates are rounded
to 0.1 ft. Run on LXC 137, where the layer and s5o live::

    python -I scripts/flats_clackamas_hca_near.py \\
        --title13 /root/code/vicinitideals/data/flats/sources/2026-11-10/overlay_metro_title13.geojson \\
        --s5o /root/code/vicinitideals/data/quadfit_rel14/s5o_lots.parquet --out /tmp/hca.geojson
"""

from __future__ import annotations

import argparse
import json

KEEP = ("HIGH", "MODERATE", "LOW")
CLIP_FT = 120.0


def _round(geom, nd: int = 1):
    import shapely

    return shapely.set_precision(geom, 10.0**-nd)


def main() -> int:
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    import shapely
    from shapely.geometry import mapping, shape

    ap = argparse.ArgumentParser()
    ap.add_argument("--title13", required=True)
    ap.add_argument("--s5o", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--retrieved", default="2026-11-10")
    a = ap.parse_args()

    lots = []
    pf = pq.ParquetFile(a.s5o)
    for b in pf.iter_batches(batch_size=50000, columns=["TLID", "wkb", "ovl_clackamas_hca"]):
        t = pa.Table.from_batches([b])
        t = t.filter(pc.fill_null(t["ovl_clackamas_hca"], False))
        lots.extend(shapely.from_wkb(w) for w in t["wkb"].to_pylist() if w)
    cover = shapely.union_all([g.buffer(CLIP_FT) for g in lots])
    shapely.prepare(cover)
    feats, counts = [], {}
    with open(a.title13, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip().rstrip(",")
            if not line.startswith('{"type":"Feature"'):
                continue
            f = json.loads(line)
            value = (f.get("properties") or {}).get("HCA_VALUE")
            if value not in KEEP:
                continue
            g = shape(f["geometry"])
            if not cover.intersects(g):
                continue
            g = _round(g.buffer(0).intersection(cover))
            if g.is_empty:
                continue
            counts[value] = counts.get(value, 0) + 1
            feats.append({"type": "Feature", "properties": {"HCA_VALUE": value, "role": "hca"}, "geometry": mapping(g)})
    feats.append({"type": "Feature", "properties": {"role": "coverage"}, "geometry": mapping(_round(cover))})
    out = {
        "type": "FeatureCollection",
        "name": "clackamas_hca_near_flagged_lots",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "layer": "Metro Title 13 Habitat Conservation Areas (quadfit source overlay_metro_title13, "
            "Metro RLIS Title_13_Habitat_Conservation_Areas/FeatureServer/0), HCA_VALUE HIGH, MODERATE, LOW",
            "retrieved": a.retrieved,
            "clipped_to": f"{CLIP_FT:g} ft around each of {len(lots)} lots s5o flags ovl_clackamas_hca ({a.s5o})",
            "polygons": counts,
            "script": "scripts/flats_clackamas_hca_near.py",
        },
        "features": feats,
    }
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    print(len(lots), "lots;", counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
