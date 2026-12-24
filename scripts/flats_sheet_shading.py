"""How much of each lot does a plan sheet shade, under its labels too? (FOLLOWUPS 508)

A sheet that draws its shading as vector paths still holds the ground its
street names, symbols and boundary lines cover on the printed page. This
renders the page with every object but the shading's own fill switched off,
places it by the frame's position tag (check the tag first with
``flats_sheet_placement.py``) and prints each lot's shaded share, taken 6 ft in
from its lines.

    python scripts/flats_sheet_shading.py maps.pdf 17 lots.geojson --fill 85,255,0

``lots.geojson`` holds lots in EPSG:2913 with a ``TLNO`` property. A sheet that
is one raster image keeps no path to read, and the script says so.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
from pathlib import Path

import numpy as np

if str(Path(__file__).parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).parent))

from flats_sheet_placement import SCALE, viewport  # noqa: E402

INSET_FT = 6.0
STEP_FT = 3.0
NEAR = 30


def shading(pdf: Path, page: int, fill: tuple[int, int, int]) -> np.ndarray:
    """The page's pixels under paths filled near ``fill``, whatever is drawn over them."""
    import pypdfium2
    import pypdfium2.raw as raw

    sheet = pypdfium2.PdfDocument(str(pdf))[page - 1]
    kept = 0
    for obj in sheet.get_objects(max_depth=10):
        if obj.type == raw.FPDF_PAGEOBJ_FORM:
            continue
        rgba = [ctypes.c_uint() for _ in range(4)]
        mode, stroke = ctypes.c_int(), ctypes.c_int()
        ours = False
        if obj.type == raw.FPDF_PAGEOBJ_PATH:
            raw.FPDFPageObj_GetFillColor(obj.raw, *[ctypes.byref(c) for c in rgba])
            raw.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(mode), ctypes.byref(stroke))
            ours = bool(mode.value) and all(abs(c.value - f) <= NEAR for c, f in zip(rgba, fill))
        if ours:
            kept += 1
        elif not raw.FPDFPageObj_SetIsActive(obj.raw, 0):
            raise SystemExit("an object could not be switched off, so the shading cannot be read alone")
    if not kept:
        raise SystemExit(f"page {page} has no path filled {fill}: it may be one raster image")
    return np.asarray(sheet.render(scale=SCALE).to_pil().convert("L")) < 250


def main() -> None:
    import shapely
    from shapely.geometry import shape

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("page", type=int)
    ap.add_argument("lots", type=Path)
    ap.add_argument("--fill", required=True, help="the shading's fill colour, R,G,B")
    ap.add_argument("--frame", default="", help="part of the viewport's name, where the page has several")
    a = ap.parse_args()

    points, ground, high = viewport(a.pdf, a.page, a.frame)
    pixels = np.column_stack([points[:, 0] * SCALE, (high - points[:, 1]) * SCALE, np.ones(len(points))])
    fit, *_ = np.linalg.lstsq(pixels, ground, rcond=None)
    back = np.linalg.inv(fit[:2].T)
    c0, r0 = pixels[:, :2].min(0)
    c1, r1 = pixels[:, :2].max(0)
    lands = shading(a.pdf, a.page, tuple(int(v) for v in a.fill.split(",")))
    for f in json.loads(a.lots.read_text())["features"]:
        if not f["geometry"]:
            continue
        lot = shape(f["geometry"]).buffer(0)
        core = lot.buffer(-INSET_FT)
        core = lot if core.is_empty else core
        x0, y0, x1, y1 = core.bounds
        x, y = (v.ravel() for v in np.meshgrid(np.arange(x0, x1, STEP_FT), np.arange(y0, y1, STEP_FT)))
        on = shapely.contains_xy(core, x, y)
        spot = (np.column_stack([x[on], y[on]]) - fit[2]) @ back.T
        framed = (spot >= [c0, r0]).all(axis=1) & (spot <= [c1, r1]).all(axis=1)
        if not len(spot) or not framed.all():
            continue  # the frame does not cover the whole lot, so it cannot answer for it
        cell = np.floor(spot).astype(int)
        print(f["properties"].get("TLNO"), round(float(lands[cell[:, 1], cell[:, 0]].mean()), 3))


if __name__ == "__main__":
    main()
