"""The state's lidar ground for the east side, where no federal 1 m tile was made (FOLLOWUPS 501).

USGS's 1 m product stops at about 122.49 W on this side of the metro, so outer
Portland, Gresham, Fairview, Wood Village, Troutdale, Happy Valley's east side
and Sandy were read off the 10 m model. DOGAMI's bare-earth mosaic covers them.
This fetches ONE survey of that mosaic, not whichever is on top:

* **OLC Metro 2014** (``METRO_2014``, raster 90 of the mosaic), flown July 9 to
  September 7 2014, average 12.24 pulses a square metre, 3 ft cells, NAD83
  (2011) Oregon statewide Lambert, heights in INTERNATIONAL FEET above NAVD88
  (Geoid 12A), hydroflattened 2015. Vendor RMSE 0.03 m on 3,606 points; the
  state checked it on 2,425 more. Report:
  https://pubs.oregon.gov/dogami/ldq/reports/OLC_Metro_2014_Data_Report-and_Hydroflattening_Project.pdf
* copyright Oregon Department of Geology and Mineral Industries, free to
  download; its disclaimer: "for informational purposes and may not have been
  prepared for or be suitable for legal, engineering, surveying, or site
  specific purposes" (oregon.gov/dogami/lidar, read 2026-12-24).

What is written (``--out``, quadfit's ``raw/dem_state``) is what the screen
reads the federal tiles as: metres, UTM 10N, 1 m cells, on USGS's own 10 km
squares, no-data -999999. The state's cells come down untouched (its own 3 ft
grid, lossless) and are taken to the 1 m grid once, here, bilinear.

**Half a cell sideways.** The survey's cells lie half a cell north-west of the
ground, against the federal tiles and against the State's own 2019 survey
(:data:`SHIFT_FT`, measured 2026-12-24); they are laid where they belong.

**No data stays no data.** The service sends 0 for ground the survey did not
cover, with nothing to say so; read as a height it is a flat plain at sea
level. A 0 is a hole here, a cell beside a hole is never averaged with it, and
a tile's holes are counted and printed. The mosaic's heights are never read
without naming the survey: the older flights under it sit up to 0.3 ft off.

Only the ground lots stand on is kept: each 1 km block holding any lot of
``--s4`` no federal tile covers, or any block beside one. Nothing is fetched for
ground the federal tiles hold beyond that ring.

    python scripts/flats_fetch_state_dem.py --s4 .../s4_lots.parquet \\
        --federal .../raw/dem --cache /root/dogami_cache --out .../raw/dem_state

Resumable: a piece already in ``--cache`` is not fetched again.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SERVICE = (
    "https://gis.dogami.oregon.gov/arcgis/rest/services/lidar/DIGITAL_TERRAIN_MODEL_MOSAIC/ImageServer/exportImage"
)
#: The survey's raster in the mosaic, and its name there (checked before a fetch).
SURVEY_ID, SURVEY_NAME = 90, "OLC_METRO_2014_BARE_EARTH_OGIC_2011"
SOURCE_CRS = "EPSG:6557"  # NAD83(2011) Oregon GIC Lambert, international feet
#: The survey's cells: 3 ft, edges at 1.5 ft past a multiple of 3 (read off the service).
CELL_FT, EDGE_FT = 3.0, 1.5
#: What puts the survey's cells on the ground the federal tiles hold, feet east
#: and north: half a cell. Matched on 122 lots both cover, the 2014 heights fit
#: best 0.45 m further east and 0.35 m further south (the middle half of the
#: lots: 0.36 to 0.53 and 0.19 to 0.50), and 0.42 and 0.42 against the State's
#: 2019 survey in the service's own cells; heights agree to 0.05 ft.
SHIFT_FT = (1.5, -1.5)
#: NAD83(2011) UTM 10N: the frame USGS's tiles are made in, though they are labelled 26910.
#: Warping to it moves nothing sideways; warping to 26910 lets PROJ pick a shift.
GRID_CRS, LABEL_CRS = "EPSG:6339", "EPSG:26910"
M_PER_FT = 0.3048
NODATA = -999999.0
SQUARE_M, OVER_M = 10_000, 6  # a USGS tile: 10 km and 6 m round it
PIECE_M = 2_000
BLOCK_M = 1_000


def tile_name(x: int, y: int) -> str:
    return f"DOGAMI_1M_10_x{x}y{y}_OR_OLCMetro_2014.tif"


def heights_m(feet: Any) -> Any:
    """The service's cells as metres, NaN where the survey holds nothing."""
    import numpy as np

    z = np.asarray(feet, dtype=np.float32)
    held = np.isfinite(z) & (z != 0.0) & (z > -200.0) & (z < 12_000.0)
    return np.where(held, z * np.float32(M_PER_FT), np.float32(np.nan))


def snapped(bounds: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """``bounds`` (feet) grown to the survey's own cell edges."""
    x0, y0, x1, y1 = bounds

    def down(v: float) -> float:
        return math.floor((v - EDGE_FT) / CELL_FT) * CELL_FT + EDGE_FT

    def up(v: float) -> float:
        return math.ceil((v - EDGE_FT) / CELL_FT) * CELL_FT + EDGE_FT

    return down(x0), down(y0), up(x1), up(y1)


def fetch(bounds: tuple[float, float, float, float], tries: int = 6) -> bytes:
    x0, y0, x1, y1 = bounds
    q = {
        "bbox": f"{x0},{y0},{x1},{y1}", "bboxSR": 6557, "imageSR": 6557,
        "size": f"{round((x1 - x0) / CELL_FT)},{round((y1 - y0) / CELL_FT)}",
        "format": "tiff", "pixelType": "F32", "interpolation": "RSP_NearestNeighbor", "compression": "LZ77",
        "mosaicRule": json.dumps({"mosaicMethod": "esriMosaicLockRaster", "lockRasterIds": [SURVEY_ID]}),
        "f": "image",
    }
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{SERVICE}?{urllib.parse.urlencode(q)}", timeout=300) as r:
                got = r.read()
            if got[:2] in (b"II", b"MM"):
                return got
            raise OSError(f"not a tiff: {got[:200]!r}")
        except OSError as exc:
            if i == tries - 1:
                raise
            print(f"  again ({exc})", file=sys.stderr, flush=True)
            time.sleep(5 * (i + 1))
    raise AssertionError


def check_survey() -> None:
    q = {"where": f"OBJECTID={SURVEY_ID}", "outFields": "Name", "returnGeometry": "false", "f": "json"}
    url = SERVICE.replace("exportImage", "query") + "?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=120) as r:
        names = [f["attributes"]["Name"] for f in json.load(r)["features"]]
    if names != [SURVEY_NAME]:
        raise SystemExit(f"raster {SURVEY_ID} of the mosaic is {names}, not {SURVEY_NAME}: read the catalogue again")


def blocks_wanted(s4: Path, federal: Path) -> set[tuple[int, int]]:
    """The 1 km blocks (their south-west corners, km) to hold."""
    import numpy as np
    import pandas as pd
    import rasterio
    import shapely
    from pyproj import Transformer

    b = shapely.bounds(shapely.from_wkb(pd.read_parquet(s4, columns=["wkb"]).wkb.values))
    to = Transformer.from_crs("EPSG:2913", LABEL_CRS, always_xy=True)
    x, y = to.transform((b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2)
    open_ = np.isfinite(x) & np.isfinite(y)
    for path in sorted(Path(federal).glob("*.tif")):
        with rasterio.open(path) as ds:
            on = np.flatnonzero(
                open_ & (x > ds.bounds.left) & (x < ds.bounds.right) & (y > ds.bounds.bottom) & (y < ds.bounds.top)
            )
            if on.size:
                # by row, so the file's blocks are read once each
                on = on[np.argsort(-y[on])]
                held = np.array([v[0] for v in ds.sample(list(zip(x[on], y[on]))) ]) != ds.nodata
                open_[on[held]] = False
    out: set[tuple[int, int]] = set()
    for cx, cy in {(int(a // BLOCK_M), int(c // BLOCK_M)) for a, c in zip(x[open_], y[open_])}:
        out |= {(cx + i, cy + j) for i in (-1, 0, 1) for j in (-1, 0, 1)}
    print(f"{int(open_.sum()):,} lots no federal tile covers; {len(out):,} blocks of 1 km", flush=True)
    return out


def piece(px: int, py: int, cache: Path) -> Path:
    """One 2 km piece of the survey, native cells, as a file in ``cache``."""
    import numpy as np
    from pyproj import Transformer

    out = cache / f"olcmetro2014_{px}_{py}.tif"
    if not out.exists():
        to = Transformer.from_crs(GRID_CRS, SOURCE_CRS, always_xy=True)
        m, xs, ys = 30.0, [], []
        for t in np.linspace(0, 1, 9):
            for a, c in ((t, 0), (t, 1), (0, t), (1, t)):
                u, v = to.transform(px - m + a * (PIECE_M + 2 * m), py - m + c * (PIECE_M + 2 * m))
                xs.append(u)
                ys.append(v)
        got = fetch(snapped((min(xs), min(ys), max(xs), max(ys))))
        part = out.with_suffix(".part")
        part.write_bytes(got)
        part.replace(out)
    return out


def on_grid(raw: bytes | Path, px: int, py: int, size_m: int = PIECE_M) -> Any:
    """A native piece taken to the 1 m grid whose south-west corner is
    ``px, py``: metres, NaN where the survey holds nothing."""
    import numpy as np
    import rasterio
    from affine import Affine
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling, reproject

    with rasterio.open(io.BytesIO(raw) if isinstance(raw, bytes) else raw) as ds:
        z, tf = heights_m(ds.read(1)), Affine.translation(*SHIFT_FT) * ds.transform
    dst = np.full((size_m, size_m), np.nan, dtype=np.float32)
    kw = {
        "src_transform": tf, "src_crs": SOURCE_CRS, "dst_transform": from_origin(px, py + size_m, 1, 1),
        "dst_crs": GRID_CRS, "src_nodata": np.nan, "dst_nodata": np.nan, "tolerance": 0.05,
    }
    reproject(z, dst, resampling=Resampling.bilinear, **kw)
    # A cell one of whose four neighbours is a hole is a hole: GDAL would carry
    # the ground it does hold across the gap's edge.
    hole = np.zeros_like(dst)
    reproject(np.isnan(z).astype(np.float32), hole, resampling=Resampling.bilinear, **kw)
    dst[~(hole <= 0.0)] = np.nan
    return dst


def main(argv: list[str] | None = None) -> int:
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--s4", type=Path, required=True)
    ap.add_argument("--federal", type=Path, required=True, help="quadfit raw/dem: the USGS tiles")
    ap.add_argument("--cache", type=Path, required=True, help="the service's own cells, kept to resume")
    ap.add_argument("--out", type=Path, required=True, help="quadfit raw/dem_state")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args(argv)
    args.cache.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    check_survey()
    blocks = blocks_wanted(args.s4, args.federal)
    k = PIECE_M // BLOCK_M
    pieces = sorted({(x // k * PIECE_M, y // k * PIECE_M) for x, y in blocks})
    print(f"{len(pieces)} pieces of {PIECE_M / 1000:g} km", flush=True)
    with ThreadPoolExecutor(args.jobs) as ex:
        for i, _ in enumerate(ex.map(lambda p: piece(*p, args.cache), pieces), 1):
            if i % 20 == 0 or i == len(pieces):
                print(f"  fetched {i}/{len(pieces)}", flush=True)
    # A tile holds 6 m of its neighbours' ground, as USGS's do: a block is
    # written into every tile it reaches.
    tiles: dict[tuple[int, int], set[tuple[int, int]]] = {}
    for px, py in pieces:
        for x in {(px - OVER_M) // SQUARE_M, (px + PIECE_M + OVER_M) // SQUARE_M}:
            for y in {(py - OVER_M) // SQUARE_M, (py + PIECE_M + OVER_M) // SQUARE_M}:
                tiles.setdefault((x, y + 1), set()).add((px, py))
    side = SQUARE_M + 2 * OVER_M
    listing: dict[str, Any] = {}
    for (tx, ty), ours in sorted(tiles.items()):
        left, top = tx * SQUARE_M - OVER_M, ty * SQUARE_M + OVER_M
        z = np.full((side, side), np.nan, dtype=np.float32)
        asked = np.zeros((side, side), dtype=bool)
        for px, py in sorted(ours):
            got = on_grid(args.cache / f"olcmetro2014_{px}_{py}.tif", px, py)
            for x, y in ((px // BLOCK_M + i, py // BLOCK_M + j) for i in range(k) for j in range(k)):
                if (x, y) not in blocks:
                    continue
                r0, c0 = top - (y + 1) * BLOCK_M, x * BLOCK_M - left
                a, b = max(r0, 0), min(r0 + BLOCK_M, side)
                c, d = max(c0, 0), min(c0 + BLOCK_M, side)
                if a >= b or c >= d:
                    continue
                gr, gc = py + PIECE_M - (y + 1) * BLOCK_M, x * BLOCK_M - px
                z[a:b, c:d] = got[gr + a - r0 : gr + b - r0, gc + c - c0 : gc + d - c0]
                asked[a:b, c:d] = True
        if not np.isfinite(z).any():
            continue
        name = tile_name(tx, ty)
        out = np.where(np.isnan(z), np.float32(NODATA), z)
        part = args.out / f"{name}.part"
        with rasterio.open(
            part, "w", driver="GTiff", width=side, height=side, count=1, dtype="float32", crs=LABEL_CRS,
            transform=from_origin(left, top, 1, 1), nodata=NODATA, tiled=True, blockxsize=256, blockysize=256,
            compress="deflate", predictor=3, num_threads=2,
        ) as ds:
            ds.write(out, 1)
            ds.update_tags(
                SURVEY="OLC Metro 2014 (Oregon Lidar Consortium)", FLOWN="2014-07-09 to 2014-09-07",
                PUBLISHER="Oregon Department of Geology and Mineral Industries", SERVICE=SERVICE,
                RASTER=SURVEY_NAME, SOURCE_CELL="3 ft", SOURCE_VERTICAL="NAVD88 (Geoid 12A), international feet",
                HEIGHTS="metres, NAVD88 (Geoid 12A)", SHIFTED_FT=f"{SHIFT_FT[0]:g} east, {-SHIFT_FT[1]:g} south", FETCHED=time.strftime("%Y-%m-%d"),
            )
        part.replace(args.out / name)
        size = (args.out / name).stat().st_size
        holes = int((asked & np.isnan(z)).sum())
        listing[name] = {"bytes": size, "km2_held": round(float(np.isfinite(z).sum()) / 1e6, 2),
                         "m2_the_survey_lacks": holes}
        print(name, listing[name], flush=True)
    (args.out / "SOURCE.json").write_text(json.dumps({
        "survey": SURVEY_NAME, "flown": "2014-07-09 to 2014-09-07", "service": SERVICE,
        "fetched": time.strftime("%Y-%m-%d"), "tiles": listing}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
