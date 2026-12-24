"""Does a county GeoPDF sheet lie where its own position tag says? (FOLLOWUPS 382)

A GeoPDF's ``/VP`` viewport names the ground its map frame covers. A trace
fitted to that tag is only as good as the tag: Washington County reissued
Aloha's Map 7.2 on another sheet's tag, 5,000 ft west and 8,500 ft north of
the land it draws, and the fit's residual (1.09 ft) could not show it. This
slides the county's taxlot lines over the printed page and says where they
meet the printed ones best.

    python scripts/flats_sheet_placement.py maps.pdf 21 lots.geojson X,Y [X,Y ...]

``lots.geojson`` holds taxlot polygons in EPSG:2913; each ``X,Y`` is the middle
of a 3,000 ft window to test. A sheet is placed when its windows' best match
is at the tag; trust a match only where it stands well clear of the next best.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

SCALE = 6  # 432 dpi
HALF_FT = 1500.0


def viewport(pdf: Path, page: int, name: str) -> tuple[np.ndarray, np.ndarray, float]:
    """The main frame's corners on the page (points) and on the ground (ft), and the page height."""
    from pypdf import PdfReader
    from pyproj import Transformer

    to_ground = Transformer.from_crs(4152, 2913, always_xy=True)
    sheet = PdfReader(pdf).pages[page - 1]
    for ref in sheet.get("/VP") or []:
        v = ref.get_object()
        if "Inset" in str(v.get("/Name")) or name not in str(v.get("/Name")):
            continue
        m = v["/Measure"].get_object()
        gpts, lpts = [float(x) for x in m["/GPTS"]], [float(x) for x in m["/LPTS"]]
        x0, y0, x1, y1 = (float(x) for x in v["/BBox"])
        ground = [to_ground.transform(gpts[k + 1], gpts[k]) for k in range(0, len(gpts), 2)]
        points = [(x0 + lpts[k] * (x1 - x0), y0 + lpts[k + 1] * (y1 - y0)) for k in range(0, len(lpts), 2)]
        return np.array(points), np.array(ground), float(sheet.mediabox[3])
    raise SystemExit(f"page {page} has no '{name}' viewport")


def main() -> None:
    import pypdfium2
    from PIL import Image, ImageDraw
    from shapely.geometry import box, shape

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("page", type=int)
    ap.add_argument("lots", type=Path)
    ap.add_argument("windows", nargs="+")
    ap.add_argument("--frame", default="", help="part of the viewport's name, where the page has several")
    a = ap.parse_args()

    points, ground, high = viewport(a.pdf, a.page, a.frame)
    pixels = np.column_stack([points[:, 0] * SCALE, (high - points[:, 1]) * SCALE, np.ones(len(points))])
    fit, *_ = np.linalg.lstsq(pixels, ground, rcond=None)
    turn, back = fit[:2].T, np.linalg.inv(fit[:2].T)
    c0, r0 = pixels[:, :2].min(0).astype(int) + 4
    c1, r1 = pixels[:, :2].max(0).astype(int) - 4
    page = pypdfium2.PdfDocument(str(a.pdf))[a.page - 1].render(scale=SCALE).to_pil().convert("RGB")
    ink = np.asarray(page)[r0:r1, c0:c1].min(axis=2).astype(int)
    around = (np.roll(ink, 6, 0) + np.roll(ink, -6, 0) + np.roll(ink, 6, 1) + np.roll(ink, -6, 1)) / 4
    lines = (around - ink > 25).astype(np.float32)  # darker than what lies round it
    size = tuple(int(2 ** np.ceil(np.log2(n))) for n in lines.shape)
    page_f = np.fft.rfft2(lines, size)
    lots = [shape(f["geometry"]) for f in json.loads(a.lots.read_text())["features"] if f["geometry"]]
    print(f"page {a.page}: tag residual {np.abs(pixels @ fit - ground).max():.2f} ft (says nothing of the tag)")
    for w in a.windows:
        x, y = (float(v) for v in w.split(","))
        near = [g for g in lots if g.intersects(box(x - HALF_FT, y - HALF_FT, x + HALF_FT, y + HALF_FT))]
        rings = [
            (np.array(p.exterior.coords)[:, :2] - fit[2]) @ back.T - [c0, r0]
            for g in near for p in getattr(g, "geoms", [g])
        ]
        if not rings:
            print(f"  {w}: no lots")
            continue
        stack = np.vstack(rings)
        at = np.floor(stack.min(0)).astype(int) - 5
        drawn = Image.new("L", (size[1], size[0]))
        pen = ImageDraw.Draw(drawn)
        for q in rings:
            pen.line([tuple(p) for p in q - at], fill=1)
        mine = np.asarray(drawn).astype(np.float32)
        score = np.fft.irfft2(page_f * np.conj(np.fft.rfft2(mine, size)), size) / mine.sum()
        wide, tall = (stack.max(0) - at).astype(int)
        score = score[: max(1, lines.shape[0] - tall), : max(1, lines.shape[1] - wide)]
        r, c = np.unravel_index(np.argmax(score), score.shape)
        best = float(score[r, c])
        here = score[max(0, at[1] - 2): at[1] + 3, max(0, at[0] - 2): at[0] + 3]
        rest = score.copy()
        rest[max(0, r - 12): r + 13, max(0, c - 12): c + 13] = 0
        east, north = -(turn @ (np.array([c, r]) - at))
        print(f"  {w}: {len(near)} lots; at the tag {here.max() if here.size else 0:.2f}, best {best:.2f} "
              f"(next {rest.max():.2f}); the sheet lies {east:.0f} ft E, {north:.0f} ft N of its tag")


if __name__ == "__main__":
    main()
