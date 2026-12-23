"""Measure Clackamas County's stream corridors (ZDO 709) toward the lots s5o
flags for them (FOLLOWUPS 349, item 5).

ZDO 709.02 reaches "all parcels containing a Water Quality Resource Area"
(flats/provenance/docs/or/clackamas/_unincorporated/zdo.709.txt#L7), and Table
709-1 (#L27-L34) makes that 50 ft from a primary stream, river, lake or wetland
where the ground beside it slopes under 25 percent, 50 ft past the break where it
is steeper for less than 150 ft, and 200 ft where it is steeper for 150 ft or
more. quadfit flags every lot within 200 ft (225 from a centreline), the slope
unread. This reads it off the 1 m ground model.

The slope is taken as the table's first note asks (#L36), "in 25-foot increments
away from the water resource until slope is less than 25 percent or a point 150
feet from the starting point of measurement is reached", from the resource toward
the lot, and wider than it asks at every choice: from a point every 10 ft along
the resource (not three at 100 ft), along a line to every 20 ft of the lot's
edge, at every start of a 25 ft step (not end to end), up or down, the first
steep step allowed to start up to 25 ft past the channel's edge, and one gentle
step ridden over where the code stops at it. The end of the last steep step is
the break; every resource is read as primary; the widest corridor any line finds
is the resource's all along. From a centreline the channel's edge may be anywhere
in the first 25 ft (overlays.yaml ``clackamas_wqra_nhd``), so the 50 and 200 ft
start there; a wetland's delineated edge is given the same 25 ft past the edge
the state's maps draw.

Only lots wholly in the Oak Lodge district and off Clackamas County Service
District No. 1 are measured. 709.02 does not reach that district or the Surface
Water Management Agency, whose own Buffer Standards (Water Environment Services,
April 2023, 2.2) ask for a boundary verification on every parcel "within 200-feet
of a water resource located on an adjacent parcel", and the Agency's boundary is
not held; Oak Lodge lies across the Willamette from it.

Writes one feature a lot measured: ``gap_ft``, how far the lot stands outside the
corridor of every resource near it (negative: inside), ``state_gap_ft``, the same
for the state's 100 ft (125 from a centreline: :mod:`flats.ingest.stream_setback`,
which no flag carries for streams here), and each resource's own distance and
corridor. A corridor is the lot's own: the widest reading toward one lot is not
laid on its neighbours. A lot on ground the model misses is left out. Run on LXC
137::

    python scripts/flats_clackamas_wqra_measured.py --quadfit <data/quadfit_relN> --out <file>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

#: The federal map, and Metro's and Washington County's stream maps, which reach
#: this ground too: 709.02 says some of the areas are on no map.
LINES = ("clackamas_wqra_nhd", "washington_drainage_hazard_metro", "washington_drainage_hazard")
WETLANDS = ("dsl_lwi_wetlands", "dsl_nwi_wetlands")
AREAS = ("clackamas_wqra_nhd_area", "clackamas_wqra_nhd_lake", *WETLANDS)
#: For the state's 100 ft alone: rivers, lakes and reservoirs, and the mapped
#: wetlands, which the state counts as part of the corridor beside the water
#: (OAR 660-023-0090(1)(c)); one far from any water is held to it too.
STATE_AREAS = ("clackamas_wqra_nhd_area", "state_riparian_nhd_lake", *WETLANDS)
FLAGS = ("clackamas_wqra_nhd", "clackamas_wqra_nhd_area", "clackamas_wqra_nhd_lake", "clackamas_wqra_lwi", "clackamas_wqra_nwi")
#: Table 709-1 and its first note.
STEEP_PCT, STEP_FT, STEEP_FAR_FT, PAST_BREAK_FT, WIDEST_FT = 25.0, 25.0, 150.0, 50.0, 200.0
#: The coordinator margin for the half channel (2026-11-30), and for a mapped
#: wetland's edge against the delineated one (2026-12-23).
HALF_CHANNEL_FT = 25.0
#: How far a resource can matter: past the widest corridor, the half channel
#: and the release's own 10 ft.
NEAR_FT = 240.0
ALONG_FT, EDGE_FT, READ_FT = 10.0, 20.0, 2.5
SERVES, NOT_SERVES = "Oak Lodge Sanitary District", "Clackamas County Service District #1"


def _points(geom, every: float) -> list[tuple[float, float]]:
    """Points along ``geom``'s lines (a polygon's edges), ends included."""
    import shapely

    out: list[tuple[float, float]] = []
    for part in shapely.get_parts(geom.boundary if geom.geom_type.endswith("Polygon") else geom):
        if part.geom_type == "Polygon":
            part = part.boundary
        if part.geom_type not in ("LineString", "LinearRing") or not part.length:
            continue
        n = max(int(part.length // every) + 1, 1)
        out += [part.interpolate(part.length * i / n).coords[0][:2] for i in range(n + 1)]
    return out


def corridor_ft(terrain, resource, lot, start_ft: float) -> float | None:
    """How far from the shape drawn the corridor ends (its channel's edge is
    ``start_ft`` from it at most), the widest any line from it to ``lot`` reads;
    None where the ground model misses any of it."""
    import numpy as np
    import shapely

    from flats.fit.slope import FT_PER_M, _bilinear

    away = np.arange(0.0, start_ft + STEEP_FAR_FT + STEP_FT + 1e-6, READ_FT)
    ground = shapely.union_all([resource, lot]).envelope.buffer(float(away[-1]) + 5.0)
    bounds = terrain._to(ground, terrain._fwd).bounds
    got = terrain._fine((bounds[0] - 3, bounds[1] - 3, bounds[2] + 3, bounds[3] + 3), strict=False)
    if got is None:
        return None
    z, tf = got
    k = int(round(STEP_FT / READ_FT))
    widest = start_ft + PAST_BREAK_FT
    ends = np.asarray(_points(lot, EDGE_FT))
    for x, y in _points(resource, ALONG_FT):
        run = ends - (x, y)
        far = np.hypot(run[:, 0], run[:, 1])
        run = run[far > 1.0] / far[far > 1.0][:, None]
        xs, ys = x + run[:, :1] * away, y + run[:, 1:] * away
        mx, my = terrain._fwd.transform(xs, ys)
        rise = _bilinear(z, tf, np.asarray(mx), np.asarray(my))  # None where a cell is missing
        if rise is None:
            return None
        pct = np.abs(rise[:, k:] - rise[:, :-k]) * FT_PER_M / STEP_FT * 100.0
        reach = np.full(len(pct), start_ft + STEP_FT)  # where the next steep step may start
        broke = np.zeros(len(pct))
        for i in range(pct.shape[1]):
            goes = (pct[:, i] >= STEEP_PCT) & (away[i] <= reach)
            broke[goes] = away[i + k]
            reach[goes] = away[i + k] + STEP_FT
        far_out = float(broke.max(initial=0.0))
        if far_out >= STEEP_FAR_FT:
            return start_ft + WIDEST_FT
        if far_out:
            widest = max(widest, far_out + PAST_BREAK_FT)
    return widest


def main() -> int:
    import pyarrow.parquet as pq
    import shapely
    from shapely.geometry import mapping, shape

    from flats.fit.slope import Terrain
    from flats.ingest.stream_setback import AREA_FT, LINE_FT

    ap = argparse.ArgumentParser()
    ap.add_argument("--quadfit", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    raw = a.quadfit / "raw"

    def read(name: str) -> list:
        data = json.loads((raw / f"{name}.geojson").read_text(encoding="utf-8"))
        return [(f.get("properties") or {}, shape(f["geometry"])) for f in data["features"] if f.get("geometry")]

    districts = read("util_sewer_district_clackamas")
    serves = shapely.union_all([g.buffer(0) for p, g in districts if p.get("SEWER_DIST") == SERVES])
    other = shapely.union_all([g.buffer(0) for p, g in districts if p.get("SEWER_DIST") == NOT_SERVES])
    assert not serves.is_empty and not other.is_empty

    cols = [f"ovl_{k}" for k in FLAGS]
    flags = pq.read_table(a.quadfit / "s5o_lots.parquet", columns=["TLID", *cols]).to_pandas()
    flagged = set(flags.TLID[flags[cols].fillna(False).astype(bool).any(axis=1)])
    lots = pq.read_table(a.quadfit / "s4_lots.parquet", columns=["TLID", "wkb"]).to_pandas()
    lots = lots[lots.TLID.isin(flagged)]
    lots = {t: g for t, g in zip(lots.TLID, shapely.from_wkb(lots.wkb.values)) if serves.covers(g) and not other.intersects(g)}

    water = [("line", n, g) for n in LINES for _, g in read(f"overlay_{n}")]
    water += [("area", n, g if g.is_valid else g.buffer(0)) for n in AREAS for _, g in read(f"overlay_{n}")]
    state = [(LINE_FT, g) for role, _, g in water if role == "line"]
    state += [(AREA_FT, g) for n in STATE_AREAS for _, g in read(f"overlay_{n}")]
    tree, state_tree = shapely.STRtree([w[2] for w in water]), shapely.STRtree([s[1] for s in state])

    terrain = Terrain(raw / "dem")
    feats, missed = [], 0
    for tlid, lot in sorted(lots.items()):
        rows, gaps = [], [NEAR_FT]
        for i in sorted(tree.query(lot.buffer(NEAR_FT), predicate="intersects")):
            role, layer, geom = water[i]
            pad = HALF_CHANNEL_FT if role == "line" or layer in WETLANDS else 0.0
            width = corridor_ft(terrain, geom.intersection(lot.buffer(NEAR_FT)), lot, pad)
            if width is None:
                break
            away = lot.distance(geom)
            gaps.append(away - width)
            rows.append([layer, round(away, 1), round(width, 1)])
        else:
            state_gaps = [lot.distance(state[i][1]) - state[i][0] for i in state_tree.query(lot.buffer(NEAR_FT))]
            feats.append({
                "type": "Feature",
                "properties": {
                    "tlid": tlid,
                    "gap_ft": round(min(gaps), 1),
                    "state_gap_ft": round(min([NEAR_FT, *state_gaps]), 1),
                    "water": rows,
                },
                "geometry": mapping(shapely.set_precision(lot, 0.1)),
            })
            continue
        missed += 1
    out = {
        "type": "FeatureCollection",
        "name": "clackamas_wqra_measured",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}},
        "source": {
            "water": [*LINES, *AREAS], "state": [*LINES, *STATE_AREAS], "ground": "1 m ground model (raw/dem)",
            "quadfit": a.quadfit.name, "script": "scripts/flats_clackamas_wqra_measured.py",
        },
        "features": feats,
    }
    a.out.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(len(lots), "lots,", missed, "unmeasured,", a.out.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
