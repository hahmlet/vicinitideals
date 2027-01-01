"""Steep ground on a lot, and the grade under a plan (FOLLOWUPS 38).

Steph, 2026-10-04: "slope-based lot elimination should happen before pod
placement ... for any small lot, 16% slope on any part of it likely
eliminates it. The more thorough way would be to measure how much of the
lot is sloped like that and subtract it and see if there's even enough land
for the pod." And for the ground the plan does stand on: up to 5% is GREEN,
5 to 15% is a closer look (a stepped foundation or retaining walls, a cost
to price), over 15% is RED.

Two measurements, both off the bare-earth elevation models quadfit already
holds (s0's USGS 3DEP 1 m lidar tiles; the State's own lidar, warped to the
same 1 m grid, where no federal 1 m product exists -- Gresham, Troutdale,
Fairview, Wood Village, Happy Valley's east and the eastern third of Portland,
FOLLOWUPS 501; and the ~10 m national DEM where neither was flown). One
reading never mixes two surveys: the federal one where it covers the whole
window, else the State's where that does, else the 10 m model.

* :meth:`Terrain.steep` -- the part of a lot steeper than a grade, taken off
  the ground the pod and its parking may use, the same way a hillside
  overlay's carve is. A slope is read over a RUN (``run_m``: the 1 m
  elevations averaged over a square that wide, about 16 ft), never pixel
  to pixel: the 1 m model resolves curbs, ditches and the cut round a
  basement, and pixel slope read every flat Portland lot at twice its real
  grade (FOLLOWUPS 38: 5.9% mean on 1 m against 3.1% on 10 m). The run
  averages the lot's OWN ground only: a neighbour's bank or a raised road
  just over the line is not averaged in, where it spread a 4-5 ft bank on
  the line into a strip of "steep" ground up to 13 ft deep across a flat
  lot (FOLLOWUPS 49(f): 58 flat lots red on run 65). A bank's height is
  read the same way: on the lot's own ground, straight up and down the
  slope (:data:`BANK_WALK_M`), never along it -- where a taxlot line drawn
  a metre or two off the ground puts the toe of that bank inside the lot,
  the toe is the height the lot's own ground rises, not the fall of the
  road it runs beside. The 10 m model is read cell to cell -- a cell is
  already wider than the run.
* :meth:`Terrain.grade` -- the fall across the ground a plan's building and
  court stand on: the plane that best fits every elevation under them, its
  steepest direction as a percentage. One number for the whole pad, which
  is what a builder grades to; micro-relief inside it averages out.

Both return the model that answered (:data:`ONE_M`, :data:`STATE_1M` or
:data:`TEN_M`) so the
screen can say how much a number is worth. None where neither model covers
the ground.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from flats.geom.dem_window import elevations
from flats.geom.ground_grid import from_ground, to_ground

#: The working CRS every geometry here arrives and leaves in (feet).
CRS_WORKING = "EPSG:2913"
#: Which model answered.
ONE_M = "dem_1m"
STATE_1M = "dem_1m_state"
TEN_M = "dem_10m"
#: The lidar models, one metre a cell: what either answers, the ground is.
FINE = (ONE_M, STATE_1M)
#: Steep patches smaller than this are dropped, square feet: a single
#: smoothed cell over the line is a wall or a bank, not a hillside.
MIN_PATCH_SQFT = 100.0
SQFT_PER_SQM = 10.763910416709722
FT_PER_M = 3.280839895013123
#: How far a bank's height is read each way from each of its cells, metres:
#: straight up and down the cell's slope, over the lot's own steep 1 m
#: cells, stopping at its line and at the top and toe of the steep ground.
#: The fall over that walk -- not the highest cell of a steep patch less its
#: lowest -- is the bank's height ``min_bank_ft`` rules on. A patch's
#: highest-less-lowest ran ALONG it too: a neighbour's bank toe that a
#: taxlot line drawn a metre or two off the ground puts inside a flat lot
#: is a strip along the line, and it read the fall of the road beside it as
#: the bank's (FOLLOWUPS 49(f) bound, 2026-10-07: 1N2E20DB -00100, 3 ft of
#: neighbour's bank over two edge cells, now none). Walked across, the toe
#: is the height the lot's own ground rises, and the lot's own bank on its
#: line is its full height (21E26AD02702, 8 ft in its outer 2 m; 1S2E07BB
#: -22400, a flat lot whose own ground rises 7 ft in the 3 m inside its
#: line, stays steep there). Stopping at the toe keeps the gentle ground
#: beyond out of it: walked on into the lot, a short toe on a lot rising 5%
#: gained the whole rise. Twelve metres end to end: ground just over the
#: 15% line falls 5.9 ft across it, so a hillside is never a short bank.
BANK_WALK_M = 6.0


#: How often a drive's profile is read along it, metres (:meth:`Terrain.
#: profile`): the 1 m model's own cell, so no elevation is skipped.
PROFILE_STEP_M = 1.0


def _bilinear(z: Any, tf: Any, xs: Any, ys: Any) -> Any:
    """``z`` (a north-up grid, transform ``tf``) read bilinearly at the
    model-CRS points ``xs, ys``; None where any point falls off the grid or
    on a cell with no elevation."""
    import numpy as np

    col = (np.asarray(xs) - tf.c) / tf.a - 0.5
    row = (np.asarray(ys) - tf.f) / tf.e - 0.5
    c0, r0 = np.floor(col).astype(int), np.floor(row).astype(int)
    if (c0 < 0).any() or (r0 < 0).any() or (c0 + 1 >= z.shape[1]).any() or (r0 + 1 >= z.shape[0]).any():
        return None
    fc, fr = col - c0, row - r0
    got = (
        z[r0, c0] * (1 - fc) * (1 - fr)
        + z[r0, c0 + 1] * fc * (1 - fr)
        + z[r0 + 1, c0] * (1 - fc) * fr
        + z[r0 + 1, c0 + 1] * fc * fr
    )
    if np.isnan(got).any():
        return None
    return got


def _cells(geom: Any, shape: tuple[int, int], tf: Any) -> Any:
    """The grid cells whose centres fall inside ``geom``."""
    import numpy as np
    from rasterio.features import geometry_mask

    if geom.is_empty:
        return np.zeros(shape, dtype=bool)
    return geometry_mask([geom.__geo_interface__], out_shape=shape, transform=tf, invert=True)


#: Steph's slope ruling (HUMAN-OWNED).
RULES_PATH = Path(__file__).resolve().parents[1] / "config" / "slope.yaml"


@dataclass(frozen=True, slots=True)
class SlopeRules:
    """``flats/config/slope.yaml``: Steph's cut-offs of 2026-10-04."""

    steep_over_pct: float
    grade_green_max_pct: float
    grade_red_over_pct: float
    run_m: float
    coarse_red_is_closer_look: bool
    #: A steep patch whose ground falls less than this from its top to its
    #: bottom, feet, is a bank to regrade, not land lost; 0 counts every one.
    min_bank_ft: float = 0.0
    #: Whether steep ground inside the setbacks comes off the court's ground
    #: too, or only steep ground where the building may stand counts.
    steep_in_setbacks: bool = True

    def band(self, pct: float, source: str) -> str:
        """``green``, ``closer`` or ``red`` for a grade read off ``source``."""
        if pct <= self.grade_green_max_pct:
            return "green"
        if pct > self.grade_red_over_pct and not (
            source not in FINE and self.coarse_red_is_closer_look
        ):
            return "red"
        return "closer"


@lru_cache(maxsize=None)
def load_rules(path: Path = RULES_PATH) -> SlopeRules:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    got = SlopeRules(
        steep_over_pct=float(raw["steep_over_pct"]),
        grade_green_max_pct=float(raw["grade_green_max_pct"]),
        grade_red_over_pct=float(raw["grade_red_over_pct"]),
        run_m=float(raw["run_m"]),
        coarse_red_is_closer_look=bool(raw["coarse_red_is_closer_look"]),
        min_bank_ft=float(raw.get("min_bank_ft", 0.0)),
        steep_in_setbacks=bool(raw.get("steep_in_setbacks", True)),
    )
    if not 0 < got.grade_green_max_pct <= got.grade_red_over_pct:
        raise ValueError(f"{path}: the green line must sit at or under the red one")
    if got.run_m < 1:
        raise ValueError(f"{path}: run_m is metres over a 1 m model, at least 1")
    if got.min_bank_ft < 0:
        raise ValueError(f"{path}: min_bank_ft is a height, 0 or more")
    return got


@dataclass(frozen=True, slots=True)
class Steep:
    """The steep part of one lot."""

    #: The ground steeper than the grade asked, in the working CRS; empty
    #: where none of the lot is.
    geom: Any
    #: Its area, square feet.
    sqft: float
    #: The model that answered.
    source: str
    #: Square feet of the lot at or steeper than each grade the caller asked
    #: (``areas_over``), every short bank and small patch included: the
    #: figure a code's "slopes over 25 percent" deducts, not the ground the
    #: pod gives up.
    areas: dict[float, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Grade:
    """The fall across the ground one plan stands on."""

    pct: float
    source: str
    #: How many elevation cells the plane was fitted to.
    cells: int


@dataclass(frozen=True, slots=True)
class Regrade:
    """What grading one piece of ground down to a limit takes."""

    #: The fall across it today (:attr:`Grade.pct`) and the model that read it.
    pct: float
    source: str
    #: The most earth cut or filled, feet: the deeper of the two ends' difference
    #: where one end stays put, and the deepest cell where cut and fill balance.
    #: 0 where the ground is inside the limit already.
    depth_ft: float


def _box_mean(a: Any, k: int) -> Any:
    """Each cell's mean over the k x k square centred on it (k odd), NaN
    where the square reaches past the array."""
    import numpy as np

    h, w = a.shape
    out = np.full(a.shape, np.nan, dtype=np.float64)
    if h < k or w < k:
        return out
    c = np.zeros((h + 1, w + 1), dtype=np.float64)
    c[1:, 1:] = np.cumsum(np.cumsum(a, axis=0), axis=1)
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    r = k // 2
    out[r : r + h - k + 1, r : r + w - k + 1] = s / (k * k)
    return out


def _own_grade(raw: Any, keep: Any, k: int, dx: float, dy: float) -> tuple[Any, Any, Any]:
    """Slope % at each cell over the run, read off the ``keep`` cells only,
    and the rise per metre east and per metre south it is made of.

    Each cell's elevation is the mean over the ``keep`` cells of the k x k
    square centred on it (k odd) -- ``_box_mean`` where the square is whole
    -- and is the ground at THEIR centroid, not at the cell's: where the
    square is cut short by the edge of ``keep`` the centroid moves inward,
    and the slope is solved from the two pairs of neighbours' rises over
    the distances between their centroids. Where every square is whole
    that is ``np.gradient`` of the box mean, exactly; across the edge it is
    the ground of ``keep`` carried on, never what lies beyond it, and a
    plane reads its own grade right up to the edge. A cell whose
    neighbours' centroids fall in a line (no square, or a sliver of
    ``keep``) takes the grade of the nearest cell that was read
    (:func:`_carried`); with none read at all, every cell is read the old
    way, over all the ground. ``dx``/``dy``: the cell's width and height in
    metres."""
    import numpy as np

    r = k // 2

    def window_sums(x: Any) -> Any:
        p = np.pad(x, r)
        c = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
        c[1:, 1:] = np.cumsum(np.cumsum(p, axis=0), axis=1)
        return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]

    def across(a: Any, axis: int) -> Any:
        out = np.full(a.shape, np.nan)
        if axis == 1:
            out[:, 1:-1] = a[:, 2:] - a[:, :-2]
        else:
            out[1:-1, :] = a[2:, :] - a[:-2, :]
        return out

    keep = keep & ~np.isnan(raw)
    rows, cols = np.indices(raw.shape, dtype=np.float64)
    n = window_sums(keep.astype(np.float64))
    with np.errstate(invalid="ignore", divide="ignore"):
        per = np.where(n > 0, 1.0 / np.where(n > 0, n, 1.0), np.nan)
        z = window_sums(np.where(keep, raw, 0.0)) * per
        east = window_sums(np.where(keep, cols, 0.0)) * per * dx
        south = window_sums(np.where(keep, rows, 0.0)) * per * dy
        u1, v1, h1 = across(east, 1), across(south, 1), across(z, 1)
        u2, v2, h2 = across(east, 0), across(south, 0), across(z, 0)
        det = u1 * v2 - v1 * u2
        solved = np.isfinite(det) & (np.abs(det) >= dx * dy) & np.isfinite(h1) & np.isfinite(h2)
        safe = np.where(solved, det, 1.0)
        a = (h1 * v2 - v1 * h2) / safe
        b = (u1 * h2 - h1 * u2) / safe
        pct = np.hypot(a, b) * 100.0
    if not solved.any():
        gy, gx = np.gradient(_box_mean(raw, k), dy, dx)
        return np.hypot(gx, gy) * 100.0, gx, gy
    return _carried(pct, solved, a, b)


def _across(raw: Any, keep: Any, east: Any, south: Any, dx: float, dy: float, reach_m: float) -> Any:
    """At each ``keep`` cell, the rise from the lowest to the highest
    ``keep`` cell met walking ``reach_m`` each way along the cell's slope
    (``east``/``south``: its rise per metre each way), stopping where
    ``keep`` ends; 0 where the cell is level, NaN off ``keep``."""
    import numpy as np

    out = np.full(raw.shape, np.nan)
    rows, cols = np.nonzero(keep & ~np.isnan(raw))
    if not len(rows):
        return out
    ge, gs = east[rows, cols], south[rows, cols]
    g = np.hypot(ge, gs)
    level = ~np.isfinite(g) | (g == 0)
    ue = np.where(level, 0.0, ge / np.where(level, 1.0, g))
    us = np.where(level, 0.0, gs / np.where(level, 1.0, g))
    lo = raw[rows, cols].copy()
    hi = lo.copy()
    h, w = raw.shape
    step = min(dx, dy)
    for sign in (1.0, -1.0):
        alive = ~level
        for i in range(1, int(math.ceil(reach_m / step)) + 1):
            d = sign * i * step
            r = np.rint(rows + us * d / dy).astype(np.int64)
            c = np.rint(cols + ue * d / dx).astype(np.int64)
            rr, cc = np.clip(r, 0, h - 1), np.clip(c, 0, w - 1)
            alive &= (r == rr) & (c == cc) & keep[rr, cc] & ~np.isnan(raw[rr, cc])
            if not alive.any():
                break
            z = raw[rr, cc]
            lo = np.where(alive, np.fmin(lo, z), lo)
            hi = np.where(alive, np.fmax(hi, z), hi)
    out[rows, cols] = hi - lo
    return out


def _carried(pct: Any, solved: Any, *more: Any) -> Any:
    """``pct`` with each cell not ``solved`` given the steepest grade of the
    solved cells beside it, ring by ring outward from them; with ``more``,
    ``(pct, *more)``, each of ``more`` carried from that same cell."""
    import numpy as np

    pct = np.where(solved, pct, np.nan)
    more = [np.where(solved, m, np.nan) for m in more]

    def beside(a: Any) -> Any:
        p = np.pad(a, 1, constant_values=np.nan)
        return np.stack([p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]])

    for _ in range(sum(pct.shape)):
        gap = np.isnan(pct)
        if not gap.any():
            break
        near = beside(pct)
        found = gap & ~np.isnan(near).all(axis=0)
        pick = np.argmax(np.where(np.isnan(near), -np.inf, near), axis=0)[None]
        pct = np.where(found, np.take_along_axis(near, pick, 0)[0], pct)
        more = [np.where(found, np.take_along_axis(beside(m), pick, 0)[0], m) for m in more]
    return (pct, *more) if more else pct


class Terrain:
    """The elevation models, opened once per process.

    ``dem_dir`` holds the 1 m tiles (s0's ``raw/dem``); ``coarse`` is the
    ~10 m model warped to the same CRS (s0's ``raw/dem10_utm``, a file or the
    directory holding it). Either may be missing: a lot neither covers gets
    None from every measurement. ``state`` holds the State's lidar tiles
    (``raw/dem_state``, FOLLOWUPS 501), asked where the federal ones do not
    cover the whole of a window.
    """

    def __init__(
        self, dem_dir: Path | None, coarse: Path | None = None, *, state: Path | None = None,
        run_m: float | None = None,
    ) -> None:
        import rasterio

        self.run_m = float(run_m if run_m is not None else load_rules().run_m)

        self.tiles = []
        if dem_dir is not None and Path(dem_dir).is_dir():
            self.tiles = [rasterio.open(p) for p in sorted(Path(dem_dir).glob("*.tif"))]
        self.state = []
        if state is not None and Path(state).is_dir():
            self.state = [rasterio.open(p) for p in sorted(Path(state).glob("*.tif"))]
        self.coarse = None
        if coarse is not None:
            path = Path(coarse)
            found = sorted(path.glob("*.tif")) if path.is_dir() else [path]
            if found and found[0].exists():
                self.coarse = rasterio.open(found[0])
        first = next(iter([*self.tiles, *self.state]), self.coarse)
        crs = first.crs if first is not None else None
        self._fwd = self._back = None
        if crs is not None:
            self._fwd, self._back = to_ground(crs), from_ground(crs)

    # -- reading --------------------------------------------------------------

    def _to(self, geom: Any, tf: Any) -> Any:
        import numpy as np
        import shapely

        def fn(xy: Any) -> Any:
            x, y = tf.transform(xy[:, 0], xy[:, 1])
            return np.column_stack([x, y])

        return shapely.transform(geom, fn)

    def _read(self, ds: Any, bounds: tuple[float, float, float, float]) -> tuple[Any, Any] | None:
        """Elevations inside ``bounds`` (model CRS) from one dataset, NaN
        off it, and the window's transform."""
        import numpy as np
        from rasterio.windows import from_bounds

        win = from_bounds(*bounds, transform=ds.transform).round_offsets().round_lengths()
        if win.width < 1 or win.height < 1:
            return None
        a = elevations(ds, win)
        nodata = ds.nodata
        if nodata is not None and not (isinstance(nodata, float) and math.isnan(nodata)):
            a[a == nodata] = np.nan
        a[a < -1000] = np.nan
        return a, ds.window_transform(win)

    def _fine(
        self, bounds: tuple[float, float, float, float], *, strict: bool = True, tiles: Any = None
    ) -> tuple[Any, Any] | None:
        """1 m elevations over ``bounds``, stitched across the federal tiles
        (or ``tiles``); None where any cell is uncovered (``strict``; else
        the gaps stay NaN)."""
        import numpy as np

        left, bottom, right, top = bounds
        hit = [
            ds for ds in (self.tiles if tiles is None else tiles)
            if ds.bounds.left < right and ds.bounds.right > left
            and ds.bounds.bottom < top and ds.bounds.top > bottom
        ]
        if not hit:
            return None
        base = self._read(hit[0], bounds)
        if base is None:
            return None
        a, tf = base
        for ds in hit[1:]:
            more = self._read(ds, bounds)
            if more is None or more[0].shape != a.shape:
                continue
            gap = np.isnan(a)
            a[gap] = more[0][gap]
        if strict and np.isnan(a).any():
            return None
        return a, tf

    def _lidar(self, bounds: tuple[float, float, float, float]) -> tuple[Any, Any, str] | None:
        """Lidar elevations over the whole of ``bounds`` from ONE survey, and
        which: the federal tiles, else the State's; None where neither covers
        every cell. The two are never stitched: a step between two flights
        would read as a bank."""
        for source, tiles in ((ONE_M, self.tiles), (STATE_1M, self.state)):
            got = self._fine(bounds, tiles=tiles) if tiles else None
            if got is not None:
                return *got, source
        return None

    def _slope_pct(self, geom_m: Any) -> tuple[Any, Any, str, Any, tuple[Any, Any]] | None:
        """Slope % over the box round ``geom_m`` (model CRS), read over the
        run on 1 m -- the run averaging only the cells whose centres fall
        inside ``geom_m``, so ground beyond its edge never reads as its
        slope -- and cell to cell on 10 m; the grid's transform; the model;
        the elevations as read, before any averaging; the rise per metre
        east and south each slope is made of."""
        import numpy as np

        k = max(int(round(self.run_m)) | 1, 3)
        pad = k + 2.0
        b = geom_m.bounds
        got = self._lidar((b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad))
        if got is not None:
            raw, tf, source = got
            pct, east, south = _own_grade(raw, _cells(geom_m, raw.shape, tf), k, tf.a, abs(tf.e))
            if pct.shape[0] < 3 or pct.shape[1] < 3:
                return None
            return pct, tf, source, raw, (east, south)
        elif self.coarse is not None:
            res = self.coarse.res[0]
            got = self._read(self.coarse, (b[0] - 2 * res, b[1] - 2 * res, b[2] + 2 * res, b[3] + 2 * res))
            if got is None or np.isnan(got[0]).all():
                return None
            z, tf = got
            raw = z
            source = TEN_M
        else:
            return None
        if z.shape[0] < 3 or z.shape[1] < 3:
            return None
        gy, gx = np.gradient(z, abs(tf.e), tf.a)
        return np.hypot(gx, gy) * 100.0, tf, source, raw, (gx, gy)

    # -- measuring ------------------------------------------------------------

    def steep(
        self,
        lot: Any,
        over_pct: float,
        *,
        min_bank_ft: float = 0.0,
        areas_over: tuple[float, ...] = (),
    ) -> Steep | None:
        """The part of ``lot`` (working CRS) steeper than ``over_pct``.

        A patch whose ground, inside the lot, falls less than ``min_bank_ft``
        is left out: a raised front yard or a terrace wall, which the run
        reads as a strip of steep ground but a builder regrades. On 1 m the
        fall is read across the bank, straight up and down its slope over
        the lot's own steep cells (:data:`BANK_WALK_M`), the most any of its
        cells sees; on 10 m, from the highest cell the patch touches to its
        lowest.

        ``areas_over`` asks, off the same reading, how much of the lot is at
        or steeper than each of those grades (:attr:`Steep.areas`): the cells
        whose centres fall inside the lot, counted.
        """
        import numpy as np
        import shapely
        from rasterio.features import geometry_mask, shapes
        from shapely.geometry import shape

        if self._fwd is None or lot is None or lot.is_empty:
            return None
        lot_m = self._to(lot, self._fwd)
        got = self._slope_pct(lot_m)
        if got is None:
            return None
        pct, tf, source, raw, (east, south) = got
        grades = np.nan_to_num(pct, nan=0.0)
        areas: dict[float, float] = {}
        if areas_over:
            on_lot = geometry_mask(
                [lot_m.__geo_interface__], out_shape=grades.shape, transform=tf, invert=True
            )
            cell_sqft = abs(tf.a * tf.e) * SQFT_PER_SQM
            for at in areas_over:
                areas[at] = float(np.count_nonzero(on_lot & (grades >= at))) * cell_sqft
        mask = grades > over_pct
        if not mask.any():
            return Steep(shapely.Polygon(), 0.0, source, areas)
        polys = [
            shape(g) for g, v in shapes(mask.astype(np.uint8), mask=mask, transform=tf) if v == 1
        ]
        steep_m = shapely.union_all(polys).intersection(lot_m)
        if min_bank_ft > 0 and not steep_m.is_empty:
            # On 1 m, the fall is the lot's own (steep cells centred inside
            # it), read across the bank; a patch no steep cell of the lot's
            # own sits in is the ground over the line. A 10 m cell is wider
            # than most patches, so every cell touched, highest to lowest.
            across = None
            if source in FINE:
                inside = _cells(lot_m, raw.shape, tf) & mask
                across = _across(raw, inside, east, south, tf.a, abs(tf.e), BANK_WALK_M)

            def fall_ft(part: Any) -> float:
                touched = geometry_mask(
                    [part.__geo_interface__], out_shape=raw.shape, transform=tf,
                    invert=True, all_touched=True,
                ) & ~np.isnan(raw)
                if across is not None:
                    own = touched & inside
                    return float(np.nanmax(across[own])) * FT_PER_M if own.any() else 0.0
                if not touched.any():
                    return 0.0
                return float(np.nanmax(raw[touched]) - np.nanmin(raw[touched])) * FT_PER_M

            tall = [
                p for p in getattr(steep_m, "geoms", [steep_m])
                if p.area > 0 and fall_ft(p) >= min_bank_ft
            ]
            steep_m = shapely.union_all(tall) if tall else shapely.Polygon()
        steep = self._to(steep_m, self._back).buffer(0)
        parts = [p for p in getattr(steep, "geoms", [steep]) if p.area >= MIN_PATCH_SQFT]
        steep = shapely.union_all(parts) if parts else shapely.Polygon()
        return Steep(steep, float(steep.area), source, areas)

    def grade(self, ground: Iterable[Any]) -> Grade | None:
        """The fall across ``ground`` (working-CRS polygons: a plan's
        building and court), as the steepest direction of the plane that
        best fits the elevations under it."""
        import numpy as np
        import shapely
        from rasterio.features import geometry_mask

        if self._fwd is None:
            return None
        pad = shapely.union_all([g for g in ground if g is not None and not g.is_empty])
        if pad.is_empty:
            return None
        pad_m = self._to(pad, self._fwd)
        b = pad_m.bounds
        got = self._lidar((b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1))
        if got is None and self.coarse is not None:
            # A pad is two or three 10 m cells across: read every cell the
            # pad's box touches, and its neighbours, so the plane is fitted
            # to the hillside the pad sits in rather than to three points.
            res = self.coarse.res[0]
            got = self._read(self.coarse, (b[0] - res, b[1] - res, b[2] + res, b[3] + res))
            if got is not None:
                z, tf = got
                inside = ~np.isnan(z)
                return self._plane(z, tf, inside, TEN_M)
        if got is None:
            return None
        z, tf, source = got
        inside = geometry_mask(
            [pad_m.__geo_interface__], out_shape=z.shape, transform=tf, invert=True, all_touched=True
        ) & ~np.isnan(z)
        return self._plane(z, tf, inside, source)

    def regrade(self, ground: Any, max_pct: float) -> Regrade | None:
        """What it takes to grade ``ground`` (a working-CRS polygon) to a plane
        no steeper than ``max_pct``, falling the way it falls today. None where
        no lidar covers it: the 10 m model cannot say how deep."""
        import numpy as np
        from rasterio.features import geometry_mask

        if self._fwd is None or ground is None or ground.is_empty:
            return None
        pad = self._to(ground, self._fwd)
        b = pad.bounds
        got = self._lidar((b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1))
        if got is None:
            return None
        z, tf, source = got
        rows, cols = np.nonzero(
            geometry_mask([pad.__geo_interface__], out_shape=z.shape, transform=tf, invert=True, all_touched=True)
        )
        if rows.size < 4:
            return None
        x, y, up = cols * tf.a, rows * tf.e, z[rows, cols]
        a = np.column_stack([x - x.mean(), y - y.mean(), np.ones_like(x)])
        (gx, gy, mid), *_ = np.linalg.lstsq(a, up, rcond=None)
        pct = float(math.hypot(gx, gy) * 100.0)
        if pct <= max_pct:
            return Regrade(pct, source, 0.0)
        keep = max_pct / pct
        along = a[:, 0] * gx + a[:, 1] * gy  # today's rise at each cell, off the middle
        one_end = float(np.ptp(along)) * (1.0 - keep)
        deepest = float(np.abs(up - mid - along * keep).max())
        return Regrade(pct, source, max(one_end, deepest) * FT_PER_M)

    def profile(self, line: Any, width_ft: float) -> tuple[tuple[float, float], ...] | None:
        """The ground along ``line`` (a working-CRS LineString: a drive's
        centreline, street end first), as ``(station, elevation)`` pairs in
        feet every :data:`PROFILE_STEP_M`: at each station, the mean of the
        1 m model read bilinearly across the drive's width (``width_ft``), so
        its cross-fall and a curb's lip average out and the fall ALONG the
        drive is what is left. Fine model only: a 10 m cell is longer than
        the stretch a code caps (West Linn's last 18 ft), so where the 1 m
        model misses any of it, None (the caller falls back to the plane)."""
        import numpy as np

        if self._fwd is None or not (self.tiles or self.state) or line is None or line.is_empty:
            return None
        line_m = self._to(line, self._fwd)
        length = float(line_m.length)
        if length <= 0:
            return None
        half = max(width_ft / FT_PER_M / 2.0 - 0.5, 0.0)
        b = line_m.buffer(half + 1.0).bounds
        got = self._lidar((b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2))
        if got is None:
            return None
        z, tf, _ = got
        n = max(int(math.floor(length / PROFILE_STEP_M)), 1)
        stations = np.linspace(0.0, length, n + 1)
        offsets = np.arange(-half, half + 1e-9, 1.0) if half > 0 else np.zeros(1)
        out: list[tuple[float, float]] = []
        for s in stations:
            p = line_m.interpolate(float(s))
            q = line_m.interpolate(float(min(s + 0.5, length)))
            r = line_m.interpolate(float(max(s - 0.5, 0.0)))
            dx, dy = q.x - r.x, q.y - r.y
            norm = math.hypot(dx, dy)
            if norm == 0:
                return None
            nx, ny = -dy / norm, dx / norm
            xs, ys = p.x + offsets * nx, p.y + offsets * ny
            got_z = _bilinear(z, tf, xs, ys)
            if got_z is None:
                return None
            out.append((float(s) * FT_PER_M, float(got_z.mean()) * FT_PER_M))
        return tuple(out)

    def coarse_profile(self, line: Any) -> tuple[tuple[float, float], ...] | None:
        """:meth:`profile` off the 10 m model alone, along the line itself: a
        drive is about one cell long, so it says how the hillside falls and no
        more. For a climb no lidar covers (:mod:`flats.ingest.climb`); never a
        code's cap on a short stretch. None where that model misses it."""
        import numpy as np

        if self._fwd is None or self.coarse is None or line is None or line.is_empty:
            return None
        line_m = self._to(line, self._fwd)
        length = float(line_m.length)
        if length <= 0:
            return None
        res, b = self.coarse.res[0], line_m.bounds
        got = self._read(self.coarse, (b[0] - 2 * res, b[1] - 2 * res, b[2] + 2 * res, b[3] + 2 * res))
        if got is None:
            return None
        stations = np.linspace(0.0, length, max(int(length // PROFILE_STEP_M), 1) + 1)
        at = [line_m.interpolate(float(s)) for s in stations]
        z = _bilinear(*got, np.array([p.x for p in at]), np.array([p.y for p in at]))
        if z is None:
            return None
        return tuple((float(s) * FT_PER_M, float(v) * FT_PER_M) for s, v in zip(stations, z, strict=True))

    def surface(self, lot: Any) -> "Surface | None":
        """The elevations under ``lot`` (a working-CRS polygon) read once,
        to grade many pads on it (:class:`Surface`); None where no model
        covers it or it is too big to hold."""
        if self._fwd is None or lot is None or lot.is_empty:
            return None
        return Surface.read(self, lot)

    @staticmethod
    def _plane(z: Any, tf: Any, inside: Any, source: str) -> Grade | None:
        import numpy as np

        rows, cols = np.nonzero(inside)
        if rows.size < 4:
            return None
        x = tf.c + (cols + 0.5) * tf.a
        y = tf.f + (rows + 0.5) * tf.e
        a = np.column_stack([x - x.mean(), y - y.mean(), np.ones_like(x)])
        (gx, gy, _), *_ = np.linalg.lstsq(a, z[rows, cols], rcond=None)
        return Grade(float(math.hypot(gx, gy) * 100.0), source, int(rows.size))


#: A lot whose elevations would run past this many cells is not held whole.
SURFACE_MAX_CELLS = 6_000_000


class Surface:
    """One lot's elevations, read once, so that many candidate pads can be
    graded without a file read each (FOLLOWUPS 57).

    :meth:`grade` answers what :meth:`Terrain.grade` answers for the same
    pad -- the same cells, the same plane -- cut from the held window: the
    federal lidar where it covers every cell round the pad, else the
    State's, else the 10 m model.
    It ranks candidates; the plan that is kept is graded again by
    :meth:`Terrain.grade` itself.
    """

    def __init__(self, terrain: Terrain, fine: Any, coarse: Any, state: Any = None) -> None:
        self._terrain = terrain
        self._fine = fine
        self._state = state
        self._coarse = coarse

    @classmethod
    def read(cls, terrain: Terrain, lot: Any) -> "Surface | None":
        import numpy as np

        lot_m = terrain._to(lot, terrain._fwd)
        b = lot_m.bounds
        fine = state = coarse = None
        if terrain.tiles or terrain.state:
            if (b[2] - b[0] + 6) * (b[3] - b[1] + 6) > SURFACE_MAX_CELLS:
                return None
            around = (b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3)
            fine = terrain._fine(around, strict=False)
            if terrain.state and (fine is None or np.isnan(fine[0]).any()):
                state = terrain._fine(around, strict=False, tiles=terrain.state)
        if terrain.coarse is not None:
            res = terrain.coarse.res[0]
            coarse = terrain._read(
                terrain.coarse, (b[0] - 3 * res, b[1] - 3 * res, b[2] + 3 * res, b[3] + 3 * res)
            )
        if fine is None and state is None and coarse is None:
            return None
        return cls(terrain, fine, coarse, state)

    @staticmethod
    def _cut(held: Any, bounds: tuple[float, float, float, float]) -> tuple[Any, Any] | None:
        from rasterio.windows import from_bounds

        z, tf = held
        win = from_bounds(*bounds, transform=tf).round_offsets().round_lengths()
        r0, c0, h, w = int(win.row_off), int(win.col_off), int(win.height), int(win.width)
        if h < 1 or w < 1 or r0 < 0 or c0 < 0 or r0 + h > z.shape[0] or c0 + w > z.shape[1]:
            return None
        return z[r0 : r0 + h, c0 : c0 + w], tf * tf.translation(c0, r0)

    def grade(self, ground: Iterable[Any]) -> Grade | None:
        import numpy as np
        import shapely
        from rasterio.features import geometry_mask

        pad = shapely.union_all([g for g in ground if g is not None and not g.is_empty])
        if pad.is_empty:
            return None
        pad_m = self._terrain._to(pad, self._terrain._fwd)
        b = pad_m.bounds
        for source, held in ((ONE_M, self._fine), (STATE_1M, self._state)):
            if held is None:
                continue
            got = self._cut(held, (b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1))
            if got is not None and not np.isnan(got[0]).any():
                z, tf = got
                inside = geometry_mask(
                    [pad_m.__geo_interface__], out_shape=z.shape, transform=tf, invert=True,
                    all_touched=True,
                )
                return Terrain._plane(z, tf, inside, source)
        if self._coarse is not None and self._terrain.coarse is not None:
            res = self._terrain.coarse.res[0]
            got = self._cut(self._coarse, (b[0] - res, b[1] - res, b[2] + res, b[3] + res))
            if got is not None:
                z, tf = got
                return Terrain._plane(z, tf, ~np.isnan(z), TEN_M)
        return None
