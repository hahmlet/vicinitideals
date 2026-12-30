"""Hold the federal map's streams, rivers and lakes near the lots s5o flags for
the state's 100 ft riparian setback (FOLLOWUPS 349).

OAR 660-046-0010(3)(a)(A)(iii) (flats/provenance/docs/or/660/660-046-0010.txt#L30)
asks a 100 ft setback "to Middle Housing developed along a riparian corridor".
quadfit flags the lot (Lot Analysis/quadfit/config/overlays.yaml, the
``state_riparian_*`` rows); :mod:`flats.ingest.stream_setback` measures the plan
drawn on it, and needs the shapes. This writes them from the same raw layers the
rows read, cut to whole 500 ft squares: every square within 160 ft of a flagged
lot, those squares being the ground the file answers for (``role: coverage``).
``role: line`` is a stream's centreline, ``role: area`` a river's, lake's, pond's
or reservoir's shape.

The rows read the federal map alone, which was enough to hold a lot and is not
enough to let one go. So the other stream maps held for the same ground are laid
beside it (:data:`OTHER_LINES`), and so is every mapped wetland within 100 ft of
the water: a riparian corridor "includes the water areas, fish habitat, adjacent
riparian areas, and wetlands within the riparian area boundary"
(660-023-0090.txt#L14). Metro draws a wide river by its two banks; a line in or
within 10 ft of a river's own shape is its bank, not its centre, and is written
``role: area``. Coordinates are rounded to 0.1 ft. Run on LXC 137::

    python scripts/flats_state_riparian_near.py --quadfit <data/quadfit_relN> --out <file>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

#: Each overlay row's raw layer, as ``overlay_<layer>.geojson``.
LINES = ("state_riparian_nhd", "clackamas_wqra_nhd", "nhd_flowline_canby", "nhd_flowline_sandy", "nhd_flowline_estacada")
AREAS = ("state_riparian_nhd_area", "clackamas_wqra_nhd_area", "nhd_river_area", "state_riparian_nhd_lake")
#: Streams on Metro's, Washington County's, the federal network's, Gresham's and
#: West Linn's own maps.
OTHER_LINES = (
    "washington_drainage_hazard_metro",
    "washington_drainage_hazard",
    "washington_drainage_hazard_nhd",
    "gresham_streams",
    "west_linn_wra_stream",
)
WETLANDS = ("dsl_nwi_wetlands", "dsl_lwi_wetlands", "metro_wetlands")
#: How near a river's shape a line is one of its banks.
BANK_FT = 10.0
#: The wetlands are drawn this much wide, then this coarsely, never inside their edge.
COARSE_FT = 3.0
#: The other maps' lines keep every point more than this off a straight run.
LINE_COARSE_FT = 1.0
SQUARE_FT = 500.0
#: The widest reach asked is 125 ft from the plan, which stands on the lot.
REACH_FT = 160.0


def main() -> int:
    import pyarrow.parquet as pq
    import shapely
    from shapely.geometry import box, mapping, shape

    from flats.ingest import stream_setback

    ap = argparse.ArgumentParser()
    ap.add_argument("--quadfit", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    s5o = a.quadfit / "s5o_lots.parquet"
    columns = [c for c in pq.ParquetFile(s5o).schema_arrow.names if stream_setback.measured_by_plan(c.removeprefix("ovl_"))]
    flags = pq.read_table(s5o, columns=["TLID", *columns]).to_pandas()
    flagged = set(flags.TLID[flags[columns].fillna(False).astype(bool).any(axis=1)])
    lots = pq.read_table(a.quadfit / "s4_lots.parquet", columns=["TLID", "wkb"]).to_pandas()
    lots = lots[lots.TLID.isin(flagged)]
    squares = set()
    for geom in shapely.from_wkb(lots.wkb.values):
        west, south, east, north = geom.buffer(REACH_FT).bounds
        for i in range(int(west // SQUARE_FT), int(east // SQUARE_FT) + 1):
            for j in range(int(south // SQUARE_FT), int(north // SQUARE_FT) + 1):
                squares.add((i, j))
    cover = shapely.union_all([
        box(i * SQUARE_FT, j * SQUARE_FT, (i + 1) * SQUARE_FT, (j + 1) * SQUARE_FT) for i, j in sorted(squares)
    ])
    shapely.prepare(cover)

    def read(layers: tuple[str, ...]):
        """The layers' shapes on the ground covered, as one."""
        near = []
        for layer in layers:
            data = json.loads((a.quadfit / "raw" / f"overlay_{layer}.geojson").read_text(encoding="utf-8"))
            for f in data["features"]:
                geom = shape(f["geometry"]) if f.get("geometry") else None
                if geom is None or geom.is_empty or not cover.intersects(geom):
                    continue
                if geom.geom_type.endswith("Polygon") and not geom.is_valid:
                    geom = geom.buffer(0)
                near.append(geom.intersection(cover))
        return shapely.union_all(near)

    lines, areas, wetlands = read(LINES), read(AREAS), read(WETLANDS)
    others = shapely.line_merge(read(OTHER_LINES)).simplify(LINE_COARSE_FT)
    rivers = areas.buffer(BANK_FT)
    lines = shapely.union_all([lines, others.difference(rivers)])
    banks = others.intersection(rivers)
    water = shapely.union_all([lines, areas, banks])
    shapely.prepare(water)
    wet = shapely.union_all([w for w in shapely.get_parts(wetlands) if w.distance(water) <= stream_setback.AREA_FT])
    wet = wet.buffer(COARSE_FT, quad_segs=2).simplify(COARSE_FT).intersection(cover)

    # Lines go 200 runs to a shape, which halves the file; polygons one each.
    shapes = [("area", p) for g in (areas, wet) for p in shapely.get_parts(shapely.set_precision(g, 0.1)) if p.area]
    for role, whole in (("line", lines), ("area", banks)):
        whole = shapely.line_merge(shapely.set_precision(whole, 0.1))
        runs = [p for p in shapely.get_parts(whole) if p.length]
        shapes += [(role, shapely.multilinestrings(runs[k : k + 200])) for k in range(0, len(runs), 200)]
    features = [{"type": "Feature", "properties": {"role": role}, "geometry": mapping(g)} for role, g in shapes]
    features.append({"type": "Feature", "properties": {"role": "coverage"}, "geometry": mapping(cover)})
    out = {
        "type": "FeatureCollection",
        "name": "state_riparian_near_flagged_lots",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "layers": {"line": [*LINES, *OTHER_LINES], "area": [*AREAS, *WETLANDS]},
            "of": "the raw layers flats/config/pipeline.yaml names overlay_<layer>",
            "quadfit": a.quadfit.name,
            "flagged_lots": len(flagged),
            "script": "scripts/flats_state_riparian_near.py",
        },
        "features": features,
    }
    a.out.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(len(flagged), "lots", len(squares), "squares", len(features), "shapes", a.out.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
