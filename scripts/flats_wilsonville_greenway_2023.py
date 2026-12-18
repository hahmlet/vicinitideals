"""Add to Wilsonville's held Willamette River Greenway what the city's June 2023
greenway map draws and the city's published layer leaves out (FOLLOWUPS 263, D15).

WDC 4.504: the greenway boundaries "shall be defined on the City of Wilsonville
Zoning and Comprehensive Plan Maps" (or/clackamas/wilsonville/4/4.504.txt#L2).
The held file (``willamette-river-greenway.geojson``, rel14-b) is the city's GIS
layer (``HOW: city``) unioned with the faces where the state's 1976 line runs
upland of it (``HOW: lens``). The city's June 2023 map "for use with ... Sections
4.500 - 4.515" (``willamette-river-greenway-2023-06.map-only.pdf``, a vector PDF)
draws the greenway south of the river further south-west than the layer: it
takes in Curry Dr, Illahee Dr and Illahee Ct down to the I-5 edge, about 15 ac
the layer (re-fetched 2026-12-13, unchanged since 2026-11-18) stops short of
with a straight east-west line. Where the two disagree the union is held, as
for the state's line.

How: the map's greenway outline is the 4.08 pt stroke in RGB (56, 168, 0) (its
hatching is 0.96 pt; the legend swatch is dropped by position). Its paths are
polygonized in PDF points, then registered to the held ``HOW: city`` boundary
by an affine fit (iterated nearest-point least squares, the worst 20 percent of
pairs trimmed each round, so the part that differs does not pull the fit). The
fit's median residual is about 3 ft and its 80th percentile about 5 ft. The
piece kept is the registered map polygon less the held file, in the components
that reach more than ``FAR_FT`` past it (the rest is the fit's own noise). Its
``EDGE_FT`` is half the outline's printed width on the ground plus the 80th
percentile residual: a lot within that distance of the piece is read as touching.

Run::

    uv run --extra flats python scripts/flats_wilsonville_greenway_2023.py
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from shapely import affinity
from shapely.geometry import LineString, mapping, shape
from shapely.ops import polygonize, unary_union

ROOT = Path(__file__).resolve().parents[1]
AREAS = ROOT / "flats/config/areas/or/clackamas/wilsonville"
PDF = AREAS / "willamette-river-greenway-2023-06.map-only.pdf"
HELD = AREAS / "willamette-river-greenway.geojson"

OUTLINE_RGB = (56, 168, 0)
OUTLINE_PT = 4.08
#: The legend swatch sits in the legend panel, below the map frame.
LEGEND_BELOW_PT = 400.0
#: A difference component is kept only where it reaches this far past the
#: held area; anything thinner is the registration's own noise.
FAR_FT = 25.0
HOW = "map2023"


def _outline_paths() -> list[LineString]:
    doc = pdfium.PdfDocument(str(PDF))
    page = doc[0]
    lines: list[LineString] = []

    def walk(objs) -> None:
        for o in objs:
            if o.type == pdfium_c.FPDF_PAGEOBJ_FORM:
                walk(o.get_objects())
                continue
            if o.type != pdfium_c.FPDF_PAGEOBJ_PATH:
                continue
            r, g, b, a = (ctypes.c_uint() for _ in range(4))
            pdfium_c.FPDFPageObj_GetStrokeColor(o.raw, r, g, b, a)
            w = ctypes.c_float()
            pdfium_c.FPDFPageObj_GetStrokeWidth(o.raw, w)
            if (r.value, g.value, b.value) != OUTLINE_RGB or round(w.value, 2) != OUTLINE_PT:
                continue
            m = pdfium_c.FS_MATRIX()
            pdfium_c.FPDFPageObj_GetMatrix(o.raw, m)
            pts = []
            for i in range(pdfium_c.FPDFPath_CountSegments(o.raw)):
                seg = pdfium_c.FPDFPath_GetPathSegment(o.raw, i)
                x, y = ctypes.c_float(), ctypes.c_float()
                pdfium_c.FPDFPathSegment_GetPoint(seg, x, y)
                pts.append((m.a * x.value + m.c * y.value + m.e, m.b * x.value + m.d * y.value + m.f))
            if len(pts) > 1 and min(p[1] for p in pts) > LEGEND_BELOW_PT:
                lines.append(LineString(pts))

    walk(page.get_objects())
    return lines


def _densify(geom, step: float) -> np.ndarray:
    out = []
    for ls in getattr(geom, "geoms", [geom]):
        n = max(2, int(ls.length / step))
        out += [ls.interpolate(i * ls.length / n).coords[0] for i in range(n + 1)]
    return np.array(out)


def _nearest(q: np.ndarray, h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ds, ix = [], []
    for i in range(0, len(q), 500):
        d2 = ((q[i : i + 500, None, :] - h[None, :, :]) ** 2).sum(-1)
        j = d2.argmin(1)
        ix.append(j)
        ds.append(np.sqrt(d2[np.arange(len(j)), j]))
    return np.concatenate(ds), np.concatenate(ix)


def _round(c):
    if isinstance(c[0], (int, float)):
        return [round(c[0], 1), round(c[1], 1)]
    return [_round(x) for x in c]


def main() -> None:
    # Parsed first, so `--help` prints and stops before the held file is rewritten.
    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    ).parse_args()
    held = json.loads(HELD.read_text(encoding="utf-8"))
    held["features"] = [f for f in held["features"] if f["properties"].get("HOW") != HOW]
    city = unary_union([shape(f["geometry"]) for f in held["features"] if f["properties"]["HOW"] == "city"])
    held_all = unary_union([shape(f["geometry"]) for f in held["features"]])

    lines = _outline_paths()
    polys = list(polygonize(unary_union(lines)))
    pts = _densify(unary_union(lines), 1.0)
    ref = _densify(city.boundary, 10.0)

    # Start from the scale bar (0.5 mile over ~319 pt) and the south polygon,
    # the one that closes inside the map frame.
    scale = 2640.0 / 319.0
    south_pdf = min(polys, key=lambda g: g.centroid.y)
    south_city = min(getattr(city, "geoms", [city]), key=lambda g: g.centroid.y)
    a = np.eye(2) * scale
    t = np.array(south_city.centroid.coords[0]) - a @ np.array(south_pdf.centroid.coords[0])
    for _ in range(60):
        d, idx = _nearest(pts @ a.T + t, ref)
        keep = d < np.percentile(d, 80)
        m = np.hstack([pts[keep], np.ones((int(keep.sum()), 1))])
        sol, *_ = np.linalg.lstsq(m, ref[idx[keep]], rcond=None)
        a, t = sol[:2].T, sol[2]
    d, _ = _nearest(pts @ a.T + t, ref)
    p50, p80 = float(np.percentile(d, 50)), float(np.percentile(d, 80))
    ft_per_pt = math.sqrt(abs(np.linalg.det(a)))

    drawn = unary_union(
        [affinity.affine_transform(g, [a[0, 0], a[0, 1], a[1, 0], a[1, 1], t[0], t[1]]) for g in polys]
    )
    diff = drawn.difference(held_all)
    far = drawn.difference(held_all.buffer(FAR_FT))
    piece = unary_union([g for g in getattr(diff, "geoms", [diff]) if g.intersection(far).area > 500])
    edge = round(OUTLINE_PT * ft_per_pt / 2 + p80)

    held["features"].append(
        {
            "type": "Feature",
            "properties": {
                "EDGE_FT": float(edge),
                "HOW": HOW,
                "AREA_SQFT": round(piece.area),
                "FIT_MEDIAN_FT": round(p50, 1),
                "FIT_P80_FT": round(p80, 1),
            },
            "geometry": {"type": piece.geom_type, "coordinates": _round(mapping(piece)["coordinates"])},
        }
    )
    held["source"]["map2023"] = (
        "City of Wilsonville, Willamette River Greenway map, June 2023, 'to be used in conjunction "
        "with written code provided in Sections 4.500 - 4.515', stored as "
        "flats/config/areas/or/clackamas/wilsonville/willamette-river-greenway-2023-06.map-only.pdf "
        "(sha256 298c1f21408ade5f3176bd493f578577478e2d540987e53b6ec32b70b3b4aabb, retrieved "
        "2026-12-13). Its 4.08 pt outline registered to the city layer by affine fit (median "
        f"residual {p50:.1f} ft, 80th percentile {p80:.1f} ft, {ft_per_pt:.2f} ft per pt); the "
        f"HOW {HOW} feature is the map's greenway outside this file's other features, "
        f"{piece.area / 43560:.1f} ac south of the river from Curry Dr to Illahee Ct, which the city's "
        "layer (re-fetched 2026-12-13, unchanged) leaves out. EDGE_FT is half the outline's width "
        "on the ground plus the 80th percentile residual. Made by "
        "scripts/flats_wilsonville_greenway_2023.py (FOLLOWUPS 263 D15, 2026-12-13)."
    )
    HELD.write_text(json.dumps(held, separators=(",", ":")), encoding="utf-8")
    print(f"piece {piece.area / 43560:.2f} ac, EDGE_FT {edge}, fit p50 {p50:.1f} p80 {p80:.1f}, {ft_per_pt:.3f} ft/pt")


if __name__ == "__main__":
    main()
