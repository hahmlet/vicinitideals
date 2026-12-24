"""Trace West Linn's wider Water Resource Area off the ground (CDC Table 32-2).

quadfit carves West Linn's mapped streams at row A's 65 ft (and row D's 100 ft
inside the riparian corridors), the narrowest width Table 32-2 gives a live
stream (flats/provenance/docs/or/clackamas/west-linn/32.water-resource-areas.txt#L365-L371).
Where the bank is steeper than 25 percent the WRA runs to the top of slope plus
50 ft (row B, 30 ft minimum) or 200 ft (row C), and a fish-bearing stream
(row G) takes 100 ft on gentle ground. Table 32-1 bars driveways and parking
lots from the WRA (#L112-L113), so the lane, court and drive must stay out of
the wider area as much as the building.

This script measures the bank on the 1 m bare-earth DEMs given (USGS's first,
the state's where that has a hole) and writes the
wider area as a traced closer-look area
(flats/config/areas/or/clackamas/west-linn/ch32-wra-steep-banks.geojson):

* every 25 ft along each mapped STREAM line (footnote 3, #L378, asks for a
  measurement at no more than 100 ft increments), on each side, a profile of
  ground heights every 5 ft out to 200 ft;
* the bank slope is the mean of the 5 ft step slopes over the first 50 ft
  (footnote 1, #L374: "the average slope in the first 50 feet");
* over 25 percent: the top of slope is the first point 30 ft or more out where
  every 5 ft step of the next 50 ft is under 15 percent (footnote 2, #L376); the width is
  that distance plus 50 ft (row B), or 200 ft where no top of slope is found
  within 150 ft (row C). Footnote 4's 25 ft (#L380) needs a geotechnical
  study, so it is not taken;
* 25 percent or less: 100 ft (row G). No list of fish-bearing reaches is held,
  so every stream is taken as possibly fish-bearing;
* a profile with a hole in the DEM in its first 50 ft is unmeasured and takes
  200 ft.

The mapped line stands in for the ordinary high water line the table measures
from. Run on LXC 137 (where the DEM and the stream layer live); it prints the
counts the file's ``source`` block records.
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import numpy as np
import rasterio
import shapely
from rasterio.merge import merge
from shapely.geometry import LineString, mapping, shape
from shapely.ops import substring

from flats.geom.ground_grid import to_ground

STEP_FT = 25.0
PROFILE_FT = 200.0
PROFILE_STEP_FT = 5.0
BANK_FT = 50.0
STEEP = 0.25
TOP_BREAK = 0.15
TOP_MIN_FT = 30.0
ROW_B_EXTRA_FT = 50.0
ROW_C_FT = 200.0
ROW_C_SEARCH_FT = 150.0
ROW_G_FT = 100.0
M_TO_FT = 3.280839895
SIMPLIFY_FT = 1.0
#: The file is padded outward this far and simplified by as much, so it
#: never shrinks inside the measured area, and held to whole feet.
PAD_FT = 10.0


def _bank_width(z: np.ndarray) -> tuple[float, str]:
    """The WRA width on one side from a profile of heights (ft) every 5 ft."""
    n_bank = int(BANK_FT / PROFILE_STEP_FT)
    bank = z[: n_bank + 1]
    if not np.all(np.isfinite(bank)):
        return ROW_C_FT, "unmeasured"
    steps = np.abs(np.diff(z)) / PROFILE_STEP_FT
    if float(np.mean(steps[:n_bank])) <= STEEP:
        return ROW_G_FT, "G"
    start = int(TOP_MIN_FT / PROFILE_STEP_FT)
    last = int(ROW_C_SEARCH_FT / PROFILE_STEP_FT)
    for i in range(start, last + 1):
        run = steps[i : i + n_bank]
        if len(run) < n_bank or not np.all(np.isfinite(run)):
            break
        if bool(np.all(run < TOP_BREAK)):
            return min(i * PROFILE_STEP_FT + ROW_B_EXTRA_FT, ROW_C_FT), "B"
    return ROW_C_FT, "C"


def build(streams: Path, dem_dirs: list[Path]) -> tuple[dict, dict]:
    feats = [
        f for f in json.loads(streams.read_text())["features"]
        if f.get("geometry") and (f.get("properties") or {}).get("TYPE") == "STREAM"
    ]
    lines: list[LineString] = []
    for f in feats:
        g = shape(f["geometry"])
        lines.extend(g.geoms if g.geom_type == "MultiLineString" else [g])
    to_m = to_ground(26910)
    minx, miny, maxx, maxy = shapely.union_all(lines).buffer(PROFILE_FT + 50).bounds
    (ax, bx), (ay, by) = to_m.transform([minx, maxx], [miny, maxy])
    tiles = [rasterio.open(p) for d in dem_dirs for p in sorted(glob.glob(str(d / "*.tif")))]  # first wins
    mosaic, tr = merge(tiles, bounds=(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)), nodata=np.nan)
    dem = mosaic[0].astype("float64")
    dem[dem < -1000] = np.nan
    inv = ~tr

    offsets = np.arange(0.0, PROFILE_FT + PROFILE_STEP_FT / 2, PROFILE_STEP_FT)
    pieces: list = []
    counts = {"G": 0, "B": 0, "C": 0, "unmeasured": 0}
    for line in lines:
        length = line.length
        if length < 1.0:
            continue
        for s in np.arange(0.0, length + STEP_FT / 2, STEP_FT):
            s = min(float(s), length)
            a = line.interpolate(max(s - 5.0, 0.0))
            b = line.interpolate(min(s + 5.0, length))
            dx, dy = b.x - a.x, b.y - a.y
            norm = (dx * dx + dy * dy) ** 0.5
            if norm == 0:
                continue
            nx, ny = -dy / norm, dx / norm
            p = line.interpolate(s)
            piece = substring(line, max(s - STEP_FT / 2, 0.0), min(s + STEP_FT / 2, length))
            for side in (1.0, -1.0):
                xs = p.x + side * nx * offsets
                ys = p.y + side * ny * offsets
                mx, my = to_m.transform(xs, ys)
                cols, rows = inv * (np.asarray(mx), np.asarray(my))
                cols, rows = np.floor(cols).astype(int), np.floor(rows).astype(int)
                ok = (rows >= 0) & (rows < dem.shape[0]) & (cols >= 0) & (cols < dem.shape[1])
                z = np.full(len(offsets), np.nan)
                z[ok] = dem[rows[ok], cols[ok]] * M_TO_FT
                width, row = _bank_width(z)
                counts[row] += 1
                if width > ROW_G_FT and piece.length > 0:
                    pieces.append(piece.buffer(side * width, single_sided=True))
    base = shapely.union_all([ln.buffer(ROW_G_FT) for ln in lines])
    steep = shapely.union_all(pieces).simplify(SIMPLIFY_FT) if pieces else shapely.Polygon()
    area = shapely.union_all([base, steep]).simplify(SIMPLIFY_FT)
    stats = {
        "stream_lines": len(lines),
        "stream_ft": round(sum(ln.length for ln in lines)),
        "profiles": sum(counts.values()),
        **{f"profiles_row_{k}": v for k, v in counts.items()},
        "area_sqft": round(area.area),
        "steep_sqft_past_100": round(steep.difference(base).area),
    }
    padded = shapely.set_precision(area.buffer(PAD_FT, join_style="mitre").simplify(PAD_FT), 1.0)
    return {"type": "Feature", "properties": {}, "geometry": mapping(padded)}, stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--streams", type=Path, required=True, help="overlay_west_linn_wra_stream.geojson (EPSG:2913)")
    ap.add_argument("--dem", type=Path, nargs="+", required=True, help="directories of 1 m DEM tiles (EPSG:26910), first wins")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    feature, stats = build(args.streams, args.dem)
    feature["properties"] = {"EDGE_FT": 0.0, "HOW": "dem_profile", **stats, "PAD_FT": PAD_FT}
    print(json.dumps(stats))
    crs = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::2913"}}
    doc = {"type": "FeatureCollection", "features": [feature], "crs": crs}
    args.out.write_text(json.dumps(doc, separators=(",", ":")))


if __name__ == "__main__":
    main()
