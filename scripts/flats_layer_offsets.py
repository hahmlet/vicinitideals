"""How far each stored map layer sits off the tax lots (FOLLOWUPS 398).

A layer fetched through the wrong datum step lands one to four feet from the
tax lots, too little to see and enough to touch a lot it should not or, worse,
to miss one it should. Most city and county layers are drawn on lot lines or
street centrelines somewhere, so the offset can be measured: a sample of the
layer's edges is compared with the reference edges running parallel beside them,
and the shift that lays the most edges on a reference edge (within 0.2 ft) is
the layer's offset. A layer drawn on the lots peaks sharply, near zero.

    python scripts/flats_layer_offsets.py --lots <s4_lots.parquet> <layer.geojson> ...
    python scripts/flats_layer_offsets.py --lines <streets.geojson> <layer.geojson> ...

``--lines`` takes any other layer as the reference: street centrelines for a
street layer, another agency's copy of the same shapes for one (wetlands, flood)
that follows no lot line. Prints one line a layer: the shift to ADD so it lies on
the reference, the share of edges on a reference edge after and before it, and

* ``OFF`` -- over 1 ft, and the evidence is clear: declare it in
  flats/config/pipeline.yaml (``fetch_srid`` or ``shift_ft``) and re-fetch;
* ``ok`` -- within 1 ft;
* ``?`` -- the layer follows the reference too little to say. That is not
  "ok": compare it with a layer that shares its shapes.

Exits 1 when any layer is ``OFF``. Reads files only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from shapely.strtree import STRtree

#: How far a layer may sit off before it is reported, feet.
LIMIT_FT = 1.0
#: The furthest shift searched, the step searched in, and how near an edge must
#: lie to a reference edge to count as on it, feet.
REACH_FT, STEP_FT, ON_FT = 8.0, 0.1, 0.2
#: Edges sampled a layer, and the shortest that says which way it runs, feet.
SAMPLE, SHORTEST_FT = 12_000, 15.0
#: Clear evidence: at least this many edges, this share of them on a reference
#: edge at the best shift, and this many times the share as stored.
MIN_EDGES, MIN_SHARE, MIN_GAIN = 30, 0.02, 2.0


def read_shapes(path: Path) -> np.ndarray:
    """Every geometry of a GeoJSON file, or of a parquet's ``wkb`` column."""
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq

        shapes = shapely.from_wkb(pq.read_table(path, columns=["wkb"]).column("wkb").to_numpy(zero_copy_only=False))
    else:
        features = json.loads(path.read_text(encoding="utf-8"))["features"]
        shapes = shapely.from_geojson(
            [json.dumps(f["geometry"]) for f in features if f.get("geometry") and f["geometry"].get("coordinates")],
            on_invalid="ignore",
        )
    return shapely.force_2d(shapes[~shapely.is_missing(shapes)])


def edges(shapes: np.ndarray, shortest_ft: float) -> np.ndarray:
    """``(n, 4)`` straight edges (x0, y0, x1, y1) of polygons' rings and of lines."""
    parts = shapely.get_parts(shapes)
    kind = shapely.get_type_id(parts)
    lines = np.concatenate([shapely.get_rings(parts[kind == 3]), parts[(kind == 1) | (kind == 2)]])
    xy, owner = shapely.get_coordinates(lines, return_index=True)
    if len(xy) < 2:
        return np.zeros((0, 4))
    same = owner[1:] == owner[:-1]
    out = np.column_stack([xy[:-1][same], xy[1:][same]])
    return out[np.hypot(out[:, 2] - out[:, 0], out[:, 3] - out[:, 1]) >= shortest_ft]


def offset(layer: np.ndarray, reference: np.ndarray, seed: int = 398) -> dict[str, Any]:
    """The shift that lays ``layer``'s edges on ``reference``'s, and how well."""
    if len(layer) > SAMPLE:
        layer = np.random.default_rng(seed).choice(layer, SAMPLE, replace=False)
    out: dict[str, Any] = {"edges": len(layer), "dx": 0.0, "dy": 0.0, "best": 0.0, "stored": 0.0}
    if not len(layer) or not len(reference):
        return out
    middle = (layer[:, :2] + layer[:, 2:]) / 2
    along = _unit(layer)
    tree = STRtree(shapely.linestrings(reference.reshape(-1, 2, 2)))
    i, j = tree.query(shapely.points(middle), predicate="dwithin", distance=REACH_FT + 1.0)
    v = _unit(reference[j])
    parallel = np.abs(v[:, 0] * along[i, 1] - v[:, 1] * along[i, 0]) < 0.02
    i, j, v = i[parallel], j[parallel], v[parallel]
    normal = np.column_stack([-v[:, 1], v[:, 0]])
    # A shift s lays edge i on reference j when s . normal = short
    short = -((middle[i] - reference[j, :2]) * normal).sum(1)
    order = np.argsort(i, kind="stable")
    i, normal, short = i[order], normal[order], short[order]
    if not len(i):
        return out
    first = np.flatnonzero(np.r_[True, i[1:] != i[:-1]])
    grid = np.round(np.arange(-REACH_FT, REACH_FT + STEP_FT / 2, STEP_FT), 1)
    share = np.zeros((len(grid), len(grid)))
    for k, dx in enumerate(grid):
        on = np.abs(normal[:, :1] * dx + normal[:, 1:] * grid[None, :] - short[:, None]) < ON_FT
        share[k] = np.maximum.reduceat(on, first, axis=0).sum(0) / len(layer)
    a, b = np.unravel_index(share.argmax(), share.shape)
    zero = len(grid) // 2
    return out | {
        "dx": float(grid[a]), "dy": float(grid[b]),
        "best": round(float(share[a, b]), 3), "stored": round(float(share[zero, zero]), 3),
    }


def _unit(e: np.ndarray) -> np.ndarray:
    d = e[:, 2:] - e[:, :2]
    return d / np.hypot(d[:, 0], d[:, 1])[:, None]


def verdict(found: dict[str, Any]) -> str:
    if found["edges"] < MIN_EDGES or found["best"] < MIN_SHARE:
        return "?"
    if np.hypot(found["dx"], found["dy"]) <= LIMIT_FT:
        return "ok"
    return "OFF" if found["best"] >= MIN_GAIN * found["stored"] else "?"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    ref = ap.add_mutually_exclusive_group(required=True)
    ref.add_argument("--lots", type=Path, help="quadfit's s4_lots.parquet")
    ref.add_argument("--lines", type=Path, help="any other layer (GeoJSON) to measure against")
    ap.add_argument("layers", type=Path, nargs="+")
    args = ap.parse_args(argv)
    reference = edges(read_shapes(args.lots or args.lines), 8.0)
    off = 0
    for path in args.layers:
        found = offset(edges(read_shapes(path), SHORTEST_FT if args.lots else 8.0), reference)
        said = verdict(found)
        off += said == "OFF"
        print(
            f"{said:3} {path.stem}: add ({found['dx']:+.1f}, {found['dy']:+.1f}) ft; "
            f"{found['best']:.1%} of {found['edges']:,} edges on it there, {found['stored']:.1%} as stored"
        )
    return 1 if off else 0


if __name__ == "__main__":
    sys.exit(main())
