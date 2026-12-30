"""An aerial photo laid on the lot lines, for measuring by hand (FOLLOWUPS 586).

The lots are drawn in EPSG:2913 (NAD83 HARN, Oregon North, feet). **Never ask
the state's photo server for a photo in 2913.** It holds its photos in Oregon
Lambert (EPSG:6557) and web mercator; asked for 2913 it goes by way of WGS84 and
applies a datum step on one leg only, so the picture comes back drawn 3.6 ft too
far west and 2.1 ft too far north. Measured 2026-12-28 at 13 places in the three
counties, 2022 and 2024 flights, both services: 3.61 to 3.63 ft and 2.06 to 2.10
every time. HARN and NAD83(2011) agree to about an inch here, so the
right step between the two is none (:func:`harn_to`). pyproj's own default for
the pair can pick the same wrong step; it is not used.

    python scripts/flats_air_photo.py --at 7677540,677200 --half 120 --out lot.png
    python scripts/flats_air_photo.py --photo state-2022 --at 7639186,593804 --out canby.png

What may be measured on, best first:

* ``city-winter-2024`` -- PortlandMaps, leaf-off, 2913 right as asked: equal to
  Oregon City's own 2913 photo at four places, to 0.0 ft. Reaches most of the
  three counties, not Canby, and comes back blank past its edge.
* ``state-2022``, ``state-2024`` -- OSIP, laid here. Right on average (0.3 ft
  over 65 places) but 1 to 5 ft out in places, so not for a figure a colour
  hangs on where a city photo reaches.

Esri's World Imagery is out by about 5 ft as asked, and unevenly: look, do not measure.
"""

from __future__ import annotations

import argparse
import functools
import io
import math
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

LOTS_EPSG = 2913
#: The state's photos in the coordinates they are held in, never the lots'.
STATE_EPSG = 6557
_STATE = "https://imagery.oregonexplorer.info/arcgis/rest/services/OSIP_{0}/OSIP_{0}_SL/ImageServer/exportImage"
_CITY = "https://www.portlandmaps.com/arcgis/rest/services/Public/Aerial_Photos_{0}/MapServer/export"
#: name: address, the coordinates it is asked in, feet a pixel asked for.
PHOTOS: dict[str, tuple[str, int, float]] = {
    "city-winter-2024": (_CITY.format("Winter_2024"), LOTS_EPSG, 0.25),
    "state-2022": (_STATE.format(2022), STATE_EPSG, 0.5),
    "state-2024": (_STATE.format(2024), STATE_EPSG, 0.25),
}
#: A server's largest picture, pixels a side.
_MOST_PX = 4000


@functools.cache
def harn_to(epsg: int) -> Callable[[Any, Any], tuple[Any, Any]]:
    """2913 to ``epsg`` with the two datums taken as one: no step between them."""
    from pyproj import CRS, Transformer

    lots, other = CRS.from_epsg(LOTS_EPSG), CRS.from_epsg(epsg)
    down = Transformer.from_crs(lots.geodetic_crs, lots, always_xy=True)
    up = Transformer.from_crs(other.geodetic_crs, other, always_xy=True)
    return lambda x, y: up.transform(*down.transform(x, y, direction="INVERSE"))


def _ask(url: str, params: dict[str, str]) -> bytes:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "land-screen/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 -- the addresses above
        return r.read()


def photo(name: str, x: float, y: float, half_ft: float, px: int = 1000,
          ask: Callable[[str, dict[str, str]], bytes] = _ask) -> Any:
    """The square ``half_ft`` round (x, y) in 2913, north up, ``px`` a side."""
    import numpy as np
    from PIL import Image

    url, epsg, ft = PHOTOS[name]
    step = 2 * half_ft / px
    along = (np.arange(px) + 0.5) * step - half_ft
    east, north = np.meshgrid(x + along, y - along)
    if epsg != LOTS_EPSG:
        east, north = (np.asarray(v) for v in harn_to(epsg)(east, north))
    x0, y1 = east.min() - 2 * ft, north.max() + 2 * ft
    w, h = math.ceil((east.max() + 2 * ft - x0) / ft), math.ceil((y1 - north.min() + 2 * ft) / ft)
    if max(w, h) > _MOST_PX:
        raise ValueError(f"{2 * half_ft:.0f} ft across is over the server's {_MOST_PX} pixels at {ft} ft")
    got = Image.open(io.BytesIO(ask(url, {
        "bbox": f"{x0:.4f},{y1 - h * ft:.4f},{x0 + w * ft:.4f},{y1:.4f}", "bboxSR": str(epsg), "imageSR": str(epsg),
        "size": f"{w},{h}", "format": "png", "f": "image"}))).convert("RGB")
    if got.size != (w, h):
        raise ValueError(f"asked {name} for {w} x {h} pixels, got {got.size}")
    a = np.asarray(got, dtype=float)
    # pixel centres: the first lies half a pixel inside the corner
    c, r = (east - x0) / ft - 0.5, (y1 - north) / ft - 0.5
    j, i = np.clip(c.astype(int), 0, w - 2), np.clip(r.astype(int), 0, h - 2)
    fx, fy = (c - j)[..., None], (r - i)[..., None]
    out = (a[i, j] * (1 - fx) + a[i, j + 1] * fx) * (1 - fy) + (a[i + 1, j] * (1 - fx) + a[i + 1, j + 1] * fx) * fy
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype("uint8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--photo", choices=sorted(PHOTOS), default="city-winter-2024")
    ap.add_argument("--at", required=True, help="x,y in EPSG:2913, feet: the middle of the picture")
    ap.add_argument("--half", type=float, default=100.0, help="feet from the middle to an edge")
    ap.add_argument("--px", type=int, default=1200)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    x, y = (float(v) for v in args.at.split(","))
    photo(args.photo, x, y, args.half, args.px).save(args.out)
    print(f"{args.out}: {args.photo}, {2 * args.half:g} ft across, north up, middle at {x:g},{y:g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
