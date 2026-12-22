"""Does the pod fit — and by how much.

The screen needs more than a yes. A lot that clears by four feet and one that
clears by four inches are different prospects, and a lot that misses by three
inches is worth a phone call while one that misses by thirty is not. So every
fit answers with a continuous margin: the deepest rectangle of the required
width the envelope will hold, minus the depth the design needs.

Rasterizing is the expensive step and it does not depend on the design, so it
happens once per lot and every design in the catalog queries the same grids.
That is what makes comparing ten pod designs cost roughly what comparing one
costs, and it is why :class:`Fitter` is an object rather than a function.

The margin is a lower bound — see :mod:`flats.fit.raster` for why every rounding
here shrinks the lot rather than the pod. A miss inside one cell is a
measurement artifact, and the ``fit_ft`` tolerance in the slack policy exists to
keep it from reading as RED -- since Steph's 2026-09-25 ruling the screen calls
a fit inside it, either way, GREEN with a ``tight_fit`` flag.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import math
from dataclasses import dataclass, field as _dc_field
from typing import Callable, Collection, Iterable, Iterator, Sequence

import numpy as np
from shapely.geometry.base import BaseGeometry

from flats.designs.model import Design, Orientation
from flats.fit.angles import angles_for, normalize
from flats.geom.edges import bearing_delta
from flats.fit.raster import (
    GRID_FT,
    MAX_CELLS,
    Grid,
    Ground,
    cells_for,
    court_windows,
    ground_for,
    l_windows,
    rasterize,
)

#: The one way round a fit may stand the building, while a plan is screened
#: turned (:mod:`flats.ingest.turned`); None searches both.
_ONLY: contextvars.ContextVar[Orientation | None] = contextvars.ContextVar("only_orientation", default=None)


@contextlib.contextmanager
def only_orientation(way: Orientation) -> Iterator[None]:
    """Fit every building ``way`` round alone. A footprint the code lets stand
    only the other way is still searched that way: the caller reads
    :attr:`Fit.orientation`."""
    token = _ONLY.set(way)
    try:
        yield
    finally:
        _ONLY.reset(token)


def orientation_held() -> Orientation | None:
    """The way round :func:`only_orientation` holds, None where both are open."""
    return _ONLY.get()


def _held_only(options: list[tuple[Orientation, float, float]]) -> list[tuple[Orientation, float, float]]:
    """``options`` the way round being screened, all where none is held."""
    way = _ONLY.get()
    return options if way is None else [o for o in options if o[0] is way]


@dataclass(frozen=True, slots=True)
class Fit:
    """The best placement found for one rectangle, and how close it was."""

    fits: bool
    width_ft: float
    depth_ft: float
    #: Deepest run the envelope holds at the winning orientation's *across*
    #: dimension, over every angle tried. Zero when nothing that wide fits.
    best_depth_ft: float
    #: ``best_depth_ft`` less what the winning orientation had to find.
    #: Negative is a shortfall in feet.
    slack_ft: float
    angle_deg: float | None = None
    orientation: Orientation | None = None
    #: Set only where ``best_depth_ft`` is zero -- no window as wide as the
    #: search asked for, at any depth, so the depth says nothing about how
    #: close the lot came. The feet by which the widest window the building's
    #: own depth fits falls short of ``across_ft``, never less than one grid
    #: step (a miss is a miss). The screen scores the miss by it, so the 1-ft near-miss rule sees the
    #: real distance instead of the floor of ``-required_ft``.
    width_short_ft: float | None = None
    #: Where ``width_short_ft`` is set, the deepest run this envelope does hold
    #: at the narrower width (``across_ft - width_short_ft``). ``None`` where
    #: the fit found depth at the asked width, or where older callers built a
    #: synthetic fit before this field existed.
    depth_at_short_width_ft: float | None = None
    #: What the envelope was searched for, across, in the winning orientation:
    #: the design's own side, or wider where the caller charged the drive lane
    #: beside the building or the parking court behind it (the court sits
    #: behind both, so it is the wider of building-plus-lane and court, never
    #: their sum). ``None`` on a fit built without the search -- the screen
    #: reads that as "the parking's width was never looked for", which is not
    #: the same as a court of no width.
    across_ft: float | None = None
    #: The winning rectangle in the lot's own coordinates, when asked for:
    #: ``across_ft`` wide and the building deep, so the lane or the court
    #: shows in it and the depth the court needs behind the building does not.
    placement: BaseGeometry | None = None
    #: How many stalls the caller found room for, when it looked
    #: (:func:`flats.score.screen.fit_for`): the most of the design's counts,
    #: floor to preferred, whose row the envelope holds beside the building
    #: at the depth the parking needs, in any orientation allowed. 0 when
    #: not even the floor holds. ``None`` on a fit built without the search
    #: -- not looked for, which is not the same as none.
    stalls: int | None = None
    #: The parking the depth was charged for is a column of stalls along a
    #: side alley, backing out into it (:func:`flats.score.paper.side_column`),
    #: not a row behind the building with its own aisle. Set by
    #: :func:`flats.score.screen.fit_for` on the fit it took for that plan:
    #: searched at the building's own side, since the column stands inside it.
    column: bool = False
    #: The parking the fit was searched for is a court BESIDE the building
    #: (:func:`flats.score.paper.side_court`), its row of stalls along the
    #: lot, not a row across it behind the building: ``across_ft`` is the
    #: building's side plus that court's band, and what the court runs past
    #: the rear wall is charged as depth by the screen. Set by
    #: :meth:`Fitter.fit_beside`.
    beside: bool = False
    #: The room to turn the court behind the building was given for this fit
    #: (:class:`flats.score.turns.Fix`: the aisle deeper, the stalls wider or
    #: the dead end), set by :func:`flats.score.screen.fit_for` on the fix it
    #: took. ``None`` on a fit built without it: the screen then charges the
    #: least paving of the fixes that work.
    court_fix: tuple[float, float, float] | None = None
    #: The same lot fit after reducing side-yard reach to what the code states.
    side_yard_stated_fit: Fit | None = _dc_field(default=None, compare=False, repr=False)
    #: THE L COURT (FOLLOWUPS 4(a), Steph 2026-11-30: "build the L-shaped
    #: parking court"). Set only by :meth:`Fitter.fit_l`: the court behind the
    #: building was searched at this width, narrower than ``across_ft`` (the
    #: building, its lane and any stair strip), standing against the lane's
    #: outer edge -- the plan :class:`flats.fit.turning.Court` already proves
    #: a car can use (lane, aisle and the row from the lane's edge, nothing
    #: else). ``None`` is the rectangle: the court as wide as the room.
    #: ``placement`` is then the building's strip alone, ``across_ft`` wide
    #: and the building deep, and ``best_depth_ft`` the building's depth plus
    #: the deepest run the court holds behind it at this width.
    court_across_ft: float | None = None

    @property
    def court_shape(self) -> str:
        """``"L"`` where the court behind is narrower than the room
        (:attr:`court_across_ft`), else ``"rect"``."""
        return "L" if self.court_across_ft is not None else "rect"

    @property
    def required_ft(self) -> float:
        """The depth that had to be found, for the orientation that won.

        Not always ``depth_ft``. A pod that will not stand broadside may stand
        end-on, and when that flip wins the envelope was searched at the *depth*
        as a width, so the run it had to hold is the design's **width**. The two
        recorded dimensions are the design's, unrotated, so a caller comparing
        ``best_depth_ft`` against ``depth_ft`` measures the wrong pair whenever
        the flip won — reading 50 ft of found depth against a 36 ft dimension as
        a comfortable pass on a lot where a 56 ft run was needed and never
        found. That is a false GREEN, and it was live in
        :func:`flats.score.screen._checks` until 2026-09-08.

        Recovered from ``slack_ft`` rather than re-derived, because ``slack_ft``
        is set from the requirement the search actually used and so cannot drift
        away from it.
        """
        return self.best_depth_ft - self.slack_ft


def res_for(envelope: BaseGeometry, res: float = GRID_FT) -> float:
    """The finest grid, in steps of ``res``, that keeps every rotation of the
    envelope under :data:`~flats.fit.raster.MAX_CELLS`.

    Past the cap a part rasterizes to nothing, and a farm-sized lot would
    read as fitting nothing at all -- a big lot measured as an empty one. A
    coarser grid answers it instead, and a coarser grid only ever shrinks
    the lot (every cell a boundary crosses is dropped), so the answer stays
    a lower bound. Every lot an infill pod is screened on stays at ``res``.
    """
    minx, miny, maxx, maxy = envelope.bounds
    # Any rotation's bounding box fits inside the square on the diagonal.
    diagonal = math.hypot(maxx - minx, maxy - miny) + 2 * res
    if (diagonal / res) ** 2 <= MAX_CELLS:
        return res
    return math.ceil(diagonal / math.sqrt(MAX_CELLS) / res) * res


class Fitter:
    """An envelope rasterized at every candidate angle, queryable by design.

    Construction does the work; queries are cheap. A lot with an empty envelope
    still produces a valid Fitter — it simply fits nothing, which is a result,
    not an error.

    ``ground`` is where a parking court may stand (FOLLOWUPS 33): the
    envelope and the rear yard, which the screen lets the court use
    (:func:`flats.score.screen._court_beyond_rear`). A query that says how
    far the court runs past the window it asks for (``over_ft``) is then
    answered only where that run lands on this ground -- past the window's
    far end, not off the lot or across a side yard. Without ``ground`` the
    run is not looked for: the window alone answers, as before 2026-10-02.
    """

    def __init__(
        self,
        envelope: BaseGeometry | None,
        angles: Iterable[float] | None = None,
        *,
        res: float = GRID_FT,
        ground: BaseGeometry | None = None,
    ) -> None:
        self.angles: tuple[float, ...] = tuple(angles) if angles is not None else angles_for()
        self.grids: list[Grid] = []
        self.res = res
        self.ground = ground
        self._grounds: dict[int, Ground] = {}
        #: The street directions the doors must face, and how far off them
        #: (:meth:`facing`); None where nothing binds the doors.
        self.doors: tuple[tuple[float, ...], float] | None = None
        if envelope is None or envelope.is_empty:
            return
        self.res = res_for(envelope, res)
        # One rotation origin for the whole lot, so placements from different
        # angles are expressed in the same frame.
        c = envelope.centroid
        origin = (c.x, c.y)
        for angle in self.angles:
            self.grids.extend(rasterize(envelope, angle, res=self.res, origin=origin))

    @property
    def empty(self) -> bool:
        return not self.grids

    def only(self, angles: Iterable[float]) -> "Fitter":
        """This Fitter confined to the grids at ``angles``: the same
        rasters and ground, no new work. The screen asks it for the fit a
        building facing the street would take (FOLLOWUPS 153), at the
        street directions the free sweep already rasterized."""
        out = object.__new__(Fitter)
        out.angles = tuple(normalize(a) for a in angles)
        out.grids = self._grids(out.angles)
        out.res = self.res
        out.ground = self.ground
        out._grounds = self._grounds
        out.doors = self.doors
        return out

    def turned(self) -> "Fitter":
        """This Fitter with every grid half a turn round (:meth:`flats.fit.
        raster.Grid.turned`), at angles 180 up: the same ground, listed from
        the other end. The drawing stands a lane that overlaps a side yard on
        its room's low-column side alone (:func:`flats.fit.draw.draw`,
        ``lane_overlap_ft``), so here on the lot's other flank: the plan
        mirrored (FOLLOWUPS 318)."""
        out = object.__new__(Fitter)
        out.grids = [g.turned() for g in self.grids]
        out.angles = tuple(a + 180.0 for a in self.angles)
        out.res = self.res
        out.ground = self.ground
        out._grounds = {}
        out.doors = self.doors
        return out

    def facing(self, bearings: Iterable[float], tol_deg: float) -> "Fitter":
        """This Fitter with the doors bound to face a street: every fit it
        finds stands the face carrying the doors -- the design's ``width``
        side -- within ``tol_deg`` of one of ``bearings``, the directions
        of the streets the lot abuts (:func:`flats.score.paper.door_limit`;
        FOLLOWUPS 153, rel4 move-read finding 2). Standing ``width_facing``
        at angle ``a`` that face runs at ``a``; ``depth_facing``, at
        ``a + 90``: either way the long face stands along the street, the
        lane beside the building (``width_facing``) or along its back or
        front (``depth_facing``), as the free search drew pods whose doors
        faced the street before rel4 (rel4 move-read finding 2: 2,187 lots
        lost). An orientation no grid angle stands that way is not
        searched. The same rasters and ground, no new work."""
        out = self.only(self.angles)
        out.grids = self.grids
        out.doors = (tuple(normalize(b) for b in bearings), max(0.0, float(tol_deg)))
        return out

    def door_angles(
        self, orientation: Orientation, angles: Iterable[float] | None = None
    ) -> tuple[float, ...] | None:
        """The angles ``orientation`` may be searched at under :meth:`facing`
        (of ``angles``, or this Fitter's own); ``angles`` itself (None: all)
        where nothing binds the doors."""
        if self.doors is None:
            return None if angles is None else tuple(angles)
        bearings, tol = self.doors
        turn = 0.0 if orientation is Orientation.width_facing else 90.0
        pool = self.angles if angles is None else tuple(angles)

        def near(x: float) -> bool:
            return any(bearing_delta(x, b) <= tol + 1e-6 for b in bearings)

        return tuple(a for a in pool if near(a + turn))

    def _grids(self, angles: Iterable[float] | None) -> list[Grid]:
        """The grids at these angles (folded into [0, 180)); all where None."""
        if angles is None:
            return self.grids
        wanted = [normalize(a) for a in angles]
        return [
            g
            for g in self.grids
            if any(abs(normalize(g.angle_deg) - a) < 1e-6 for a in wanted)
        ]

    def _ground(self, grid: Grid) -> Ground:
        key = id(grid)
        if key not in self._grounds:
            self._grounds[key] = ground_for(grid, self.ground)
        return self._grounds[key]

    def _over_cells(self, over_ft: float) -> int:
        """The court's run past the window, in whole cells (rounded up: a
        longer run is harder to hold); 0 where nothing is looked for."""
        if self.ground is None or over_ft <= 1e-9:
            return 0
        return cells_for(over_ft, self.res)

    def court_masks(
        self, grid: Grid, d_cells: int, w_cells: int, over_ft: float
    ) -> tuple[np.ndarray, np.ndarray] | None:
        """:func:`flats.fit.raster.court_windows` on one of this Fitter's
        grids: the windows whose court runs ``over_ft`` onto the ground past
        the high-row end, and past the low-row end."""
        return court_windows(grid, self._ground(grid), d_cells, w_cells, self._over_cells(over_ft))

    def _has(self, grid: Grid, d_cells: int, w_cells: int, over: int) -> bool:
        # The plain window first: without it there is no court to look for,
        # and the ground -- the costly raster -- is never built.
        if over <= 0:
            return grid.has_window(d_cells, w_cells)
        if not grid.has_window(d_cells, w_cells):
            return False
        got = court_windows(grid, self._ground(grid), d_cells, w_cells, over)
        return got is not None and bool(got[0].any() or got[1].any())

    def _depth_cells(
        self, grid: Grid, w_cells: int, over: int, *, top: int | None = None, floor: int = 1
    ) -> int:
        """:meth:`Grid.max_depth_cells` with the court's run past the window
        asked too. Still monotone: a window one row shallower at the street
        end keeps its run past the far end.

        ``top`` is the plain window's depth where already known -- the run
        only takes depth away. Below ``floor`` the answer is only "less":
        ``floor - 1``, the search spared every probe down there.
        """
        if top is None:
            top = grid.max_depth_cells(w_cells)
        if over <= 0 or top == 0:
            return top
        if self._has(grid, top, w_cells, over):
            return top
        lo, hi = min(floor, top) - 1, top - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self._has(grid, mid, w_cells, over):
                lo = mid
            else:
                hi = mid - 1
        return lo

    def _best(
        self, w_ft: float, angles: Iterable[float] | None = None, *, over_ft: float = 0.0
    ) -> tuple[float, Grid | None]:
        """Deepest achievable depth at this width, and the grid that achieved it.

        Every angle is scanned even after one clears the requirement: the margin
        is reported, ranked on, and compared across designs, so the best one is
        worth finding rather than the first one. ``angles`` confines the scan
        to the grids at those angles. ``over_ft`` asks the court's run past
        the window's far end too (see the class).
        """
        w_cells = cells_for(w_ft, self.res)
        over = self._over_cells(over_ft)
        grids = [g for g in self._grids(angles) if g.cols >= w_cells]
        best_cells, best_grid = 0, None
        if over <= 0:
            for grid in grids:
                got = grid.max_depth_cells(w_cells)
                if got > best_cells:
                    best_cells, best_grid = got, grid
            return best_cells * self.res, best_grid
        # With a run to hold, the plain depth bounds each grid's answer from
        # above: grids are tried deepest-plain first and the scan stops where
        # none left can win, so only a few ever build their ground. The
        # winner is the one the plain scan's rule picks -- the deepest, the
        # first in angle order among equals.
        plain = sorted(
            ((g.max_depth_cells(w_cells), i, g) for i, g in enumerate(grids)),
            key=lambda t: (-t[0], t[1]),
        )
        best_i = len(grids)
        for top, i, grid in plain:
            if top < best_cells:
                break
            if top == best_cells and i > best_i:
                continue
            got = self._depth_cells(grid, w_cells, over, top=top, floor=max(best_cells, 1))
            if got > best_cells or (got == best_cells > 0 and i < best_i):
                best_cells, best_grid, best_i = got, grid, i
        return best_cells * self.res, best_grid

    def holds(
        self,
        across_ft: float,
        depth_ft: float,
        *,
        angles: Iterable[float] | None = None,
        over_ft: float = 0.0,
        orientation: Orientation | None = None,
    ) -> bool:
        """Whether a rectangle this wide and this deep fits at any angle.

        A yes/no, not a margin: one window test per grid and the first hit
        ends it, where :meth:`fit` binary-searches every grid for the deepest
        run. That is what makes it cheap enough to ask several times per lot
        -- the screen asks it once per stall it counts beyond the floor.
        ``angles`` confines it to the grids at those angles; ``over_ft`` asks
        the court's run past the far end too. ``orientation`` names the way
        the building stands, which confines it further where the doors are
        bound to face a street (:meth:`facing`).
        """
        if orientation is not None:
            angles = self.door_angles(orientation, angles)
        w_cells, d_cells = cells_for(across_ft, self.res), cells_for(depth_ft, self.res)
        over = self._over_cells(over_ft)
        return any(self._has(grid, d_cells, w_cells, over) for grid in self._grids(angles))

    def widest(
        self,
        depth_ft: float,
        *,
        angles: Iterable[float] | None = None,
        over_ft: float = 0.0,
    ) -> float:
        """Widest rectangle this deep the envelope holds at any angle, in
        feet: :meth:`_best` with the two sides swapped. How much wider the
        building and its parking could be at the run they need (FOLLOWUPS
        37(ii)). ``angles`` and ``over_ft`` as for :meth:`holds`.

        With a run to hold, a narrower window keeps the run of a wider one
        (the same ground, less of it across), so each grid's answer is a
        binary search below its plain widest; grids are tried widest-plain
        first and the scan stops where none left can win.
        """
        d_cells = cells_for(depth_ft, self.res)
        over = self._over_cells(over_ft)
        grids = [g for g in self._grids(angles) if g.rows >= d_cells]
        best = 0
        if over <= 0:
            for grid in grids:
                best = max(best, grid.max_width_cells(d_cells))
            return best * self.res
        tops = sorted(
            ((g.max_width_cells(d_cells), i, g) for i, g in enumerate(grids)),
            key=lambda t: (-t[0], t[1]),
        )
        for top, _i, grid in tops:
            if top <= best:
                break
            if self._has(grid, d_cells, top, over):
                best = top
                continue
            lo, hi = best, top - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if self._has(grid, d_cells, mid, over):
                    lo = mid
                else:
                    hi = mid - 1
            best = lo
        return best * self.res

    def _width_short_and_depth(
        self,
        got_ft: float,
        across_ft: float,
        depth_ft: float,
        over_ft: float,
        angles: Iterable[float] | None = None,
    ) -> tuple[float | None, float | None]:
        """The width shortfall and depth at that narrower width.

        ``None`` where ``got_ft`` is not zero: a depth found measures the
        miss itself. Where it is zero the depth says nothing, and the width
        is the honest distance -- how much narrower than ``across_ft`` the
        widest window ``depth_ft`` deep is (:meth:`widest`). The paired depth
        is measured at ``across_ft - short``.
        """
        if got_ft > 0 or depth_ft <= 0:
            return None, None
        angles = None if angles is None else tuple(angles)
        short = max(self.res, across_ft - self.widest(depth_ft, angles=angles, over_ft=over_ft))
        # No window at all at the building's depth: no narrower width to measure.
        narrower_ft = across_ft - short
        depth_at_short_width_ft = (
            self._best(narrower_ft, angles, over_ft=over_ft)[0] if narrower_ft > 0 else 0.0
        )
        return short, depth_at_short_width_ft

    def fit(
        self,
        width_ft: float,
        depth_ft: float,
        *,
        allow_flip: bool = True,
        placement: bool = True,
        lane_ft: float = 0.0,
        court_width_ft: float = 0.0,
        over_ft: float = 0.0,
    ) -> Fit:
        """Best fit for one rectangle across every angle and orientation.

        ``lane_ft`` and ``court_width_ft`` are what the rectangle's parking
        asks across the lot: a drive lane down one flank of the building, and
        a row of stalls behind it. Each orientation is searched at the wider
        of the building plus its lane and the court -- the court sits behind
        both, so the lane is never added to it -- and the depth that has to be
        found stays the building's own. What the court needs *behind* the
        building is depth, charged by the screen against the rear yard, not
        here. Both default to zero, which is the bare rectangle.
        ``over_ft`` is how far the court runs past the depth found: where
        the Fitter holds ``ground``, only a window with that run onto it
        counts.
        """
        options: list[tuple[Orientation, float, float]] = [
            (Orientation.width_facing, max(width_ft + lane_ft, court_width_ft), depth_ft)
        ]
        if allow_flip and width_ft != depth_ft:
            options.append(
                (Orientation.depth_facing, max(depth_ft + lane_ft, court_width_ft), width_ft)
            )
        options = _held_only(options) or options[:1]

        best: Fit | None = None
        best_grid: Grid | None = None
        if self.doors is not None:
            # The doors bound to a street (:meth:`facing`): an orientation
            # no angle stands that way is not searched at all.
            options = [o for o in options if self.door_angles(o[0])] or options[:1]
        for orientation, across_ft, d_ft in options:
            angles = self.door_angles(orientation)
            got_ft, grid = self._best(across_ft, angles, over_ft=over_ft)
            slack = got_ft - d_ft
            short, depth_at_short = self._width_short_and_depth(
                got_ft, across_ft, d_ft, over_ft, angles
            )
            if (
                best is None
                or (
                    # Two orientations with no window at all: the nearer miss.
                    short < best.width_short_ft
                    if short is not None and best.width_short_ft is not None
                    else slack > best.slack_ft
                )
            ):
                best = Fit(
                    fits=got_ft >= d_ft,
                    width_ft=width_ft,
                    depth_ft=depth_ft,
                    best_depth_ft=got_ft,
                    slack_ft=slack,
                    angle_deg=grid.angle_deg if grid else None,
                    orientation=orientation,
                    across_ft=across_ft,
                    width_short_ft=short,
                    depth_at_short_width_ft=depth_at_short,
                )
                best_grid = grid

        assert best is not None
        if not (placement and best.fits and best_grid is not None):
            return best

        assert best.across_ft is not None
        d_ft = depth_ft if best.orientation is Orientation.width_facing else width_ft
        w_cells, d_cells = cells_for(best.across_ft, self.res), cells_for(d_ft, self.res)
        masks = self.court_masks(best_grid, d_cells, w_cells, over_ft)
        hits = None if masks is None else np.argwhere(masks[0] | masks[1])
        if hits is None or not len(hits):
            return best
        row, col = int(hits[0][0]), int(hits[0][1])
        return Fit(
            fits=best.fits,
            width_ft=best.width_ft,
            depth_ft=best.depth_ft,
            best_depth_ft=best.best_depth_ft,
            slack_ft=best.slack_ft,
            angle_deg=best.angle_deg,
            orientation=best.orientation,
            across_ft=best.across_ft,
            width_short_ft=best.width_short_ft,
            depth_at_short_width_ft=best.depth_at_short_width_ft,
            placement=best_grid.to_world(row, col, d_cells, w_cells),
        )

    def fit_beside(
        self,
        width_ft: float,
        depth_ft: float,
        *,
        band_ft: float,
        beyond: Callable[[float], float],
        angles: Iterable[float],
        allow_flip: bool = True,
        placement: bool = True,
        over: Callable[[float], float] | None = None,
    ) -> Fit | None:
        """Best fit for the building with a court BESIDE it.

        Each orientation is searched at the building's side plus ``band_ft``
        (the court's gap, aisle and stall), and the depth to find is the
        building's own; ``beyond(deep)`` is what that orientation's court
        asks past the rear wall, which the screen charges as depth, and it
        is what the orientations are ranked on here -- the court's length
        is fixed, so the shallower building can need more depth past its
        wall than the deeper one. An orientation whose ``beyond`` is
        infinite may not have the court at all. ``None`` where none may.

        Only at ``angles``, the street's directions: the court's aisle runs
        in from the street, so the building and its band have to stand side
        by side ALONG the street. Turned a quarter, the same rectangle is a
        building with its court behind it and no lane to reach it -- the
        arrangement the row search already refused. No angle, no court.

        ``over(deep)`` is how far that orientation's court runs past the
        window it asks for (the stretch credited to the rear yard): where
        the Fitter holds ``ground``, only a window with that run onto it
        counts, as for the court behind (FOLLOWUPS 33(a)).
        """
        angles = tuple(angles)
        if not angles:
            return None
        options: list[tuple[Orientation, float, float]] = [
            (Orientation.width_facing, width_ft, depth_ft)
        ]
        if allow_flip and width_ft != depth_ft:
            options.append((Orientation.depth_facing, depth_ft, width_ft))
        options = _held_only(options)
        best: tuple[float, Fit, Grid | None, float, float, float] | None = None
        for orientation, side, deep in options:
            extra = beyond(deep)
            if math.isinf(extra):
                continue
            run = 0.0 if over is None else over(deep)
            across_ft = side + band_ft
            these = self.door_angles(orientation, angles)
            if not these:
                continue
            got_ft, grid = self._best(across_ft, these, over_ft=run)
            room = got_ft - deep - extra
            short, depth_at_short = self._width_short_and_depth(
                got_ft, across_ft, deep, run, these
            )
            if best is None or (
                short < best[1].width_short_ft
                if short is not None and best[1].width_short_ft is not None
                else room > best[0]
            ):
                best = (
                    room,
                    Fit(
                        fits=got_ft >= deep + extra,
                        width_ft=width_ft,
                        depth_ft=depth_ft,
                        best_depth_ft=got_ft,
                        slack_ft=got_ft - deep,
                        angle_deg=grid.angle_deg if grid else None,
                        orientation=orientation,
                        across_ft=across_ft,
                        width_short_ft=short,
                        depth_at_short_width_ft=depth_at_short,
                        beside=True,
                    ),
                    grid,
                    deep,
                    extra,
                    run,
                )
        if best is None:
            return None
        _room, fit, grid, deep, extra, run = best
        if not (placement and fit.fits and grid is not None):
            return fit
        assert fit.across_ft is not None
        w_cells, d_cells = cells_for(fit.across_ft, self.res), cells_for(deep, self.res)
        if self._over_cells(run) > 0:
            # The window the court's run was found from, not the building's.
            need = cells_for(deep + extra, self.res)
            masks = self.court_masks(grid, need, w_cells, run)
            hits = None if masks is None else np.argwhere(masks[0] | masks[1])
            hit = None if hits is None or not len(hits) else (int(hits[0][0]), int(hits[0][1]))
        else:
            hit = grid.first_window(d_cells, w_cells)
        if hit is None:
            return fit
        return dataclasses.replace(fit, placement=grid.to_world(hit[0], hit[1], d_cells, w_cells))

    def l_masks(
        self,
        grid: Grid,
        b_d: int,
        b_w: int,
        c_d: int,
        c_w: int,
        over_ft: float,
        *,
        lane_high: bool,
    ) -> tuple[np.ndarray, np.ndarray] | None:
        """:func:`flats.fit.raster.l_windows` on one of this Fitter's grids:
        the building strip's windows (``b_d`` x ``b_w`` cells) whose court,
        ``c_w`` cells wide against the lane's edge (the strip's high-``x``
        side where ``lane_high``, else its low side), holds ``c_d`` more
        rows of envelope and then its run ``over_ft`` onto the court's
        ground, past the high-row end and past the low-row end."""
        off = b_w - c_w if lane_high else 0
        return l_windows(
            grid, self._ground(grid), b_d, b_w, c_d, c_w, self._over_cells(over_ft), off
        )

    def _l_has(
        self,
        grid: Grid,
        b_d: int,
        b_w: int,
        c_d: int,
        c_w: int,
        over_ft: float,
        sides: tuple[bool, ...],
    ) -> bool:
        for lane_high in sides:
            got = self.l_masks(grid, b_d, b_w, c_d, c_w, over_ft, lane_high=lane_high)
            if got is not None and bool(got[0].any() or got[1].any()):
                return True
        return False

    def fit_l(
        self,
        width_ft: float,
        depth_ft: float,
        *,
        lane_ft: float,
        court_width_ft: float,
        beyond_ft: float,
        over_ft: float,
        allow_flip: bool = True,
        placement: bool = True,
        lane_low_only: bool = False,
        skip: Collection[Orientation] = (),
    ) -> Fit | None:
        """The building and its lane in one strip, and the court behind it
        only as wide as the court -- an L, not the rectangle :meth:`fit`
        searches (FOLLOWUPS 4(a), Steph 2026-11-30).

        ``lane_ft`` is what the lane (and any stair strip) adds to the
        building's side, ``court_width_ft`` the court's width, both as
        :meth:`fit` takes them. The court stands against the lane's outer
        edge, so the lane runs straight onto its aisle: the plan the
        turning ledger (:class:`flats.fit.turning.Court`) models, and no
        other -- a court centred on the strip, or against the building's
        far end (a T, or a court the lane does not meet), is never tried.
        With no lane (``lane_ft`` 0: a row of stalls backing straight out
        into a rear alley, FOLLOWUPS 281) the court stands behind either end
        of the building; which windows stand it against the alley is the
        caller's to read (:func:`flats.fit.draw.stretch_window`).
        ``beyond_ft`` is the court's depth the envelope must hold behind
        the strip (:func:`flats.score.screen._court_beyond_rear`) and
        ``over_ft`` its run past that onto the rear-yard ground, as for
        :meth:`fit`. ``lane_low_only``: the lane or court is let into the
        side yard (:func:`flats.score.paper.side_yard_lane_overlap_ft`),
        which the drawing stands on the strip's low-``x`` side only.

        Only an orientation whose court is narrower than its strip is an L;
        one as wide is the rectangle, already answered. ``None`` where no
        orientation holds the L -- the caller keeps the rectangle and its
        miss. Where it holds, the deepest court run is reported, so the
        margin is real: ``best_depth_ft`` is the strip's depth plus the
        court's in-envelope run, both in whole cells (rounded up as the
        rasterizer always rounds -- never more ground than the lot has).

        ``skip`` holds orientations an earlier pass took an L in at this
        court width and the screen then refused on a later check
        (:func:`flats.ingest.quadfit.l_court_next`): never tried here, so
        the other orientation's L is reported, or none.
        """
        options: list[tuple[Orientation, float, float]] = [
            (Orientation.width_facing, width_ft, depth_ft)
        ]
        if allow_flip and width_ft != depth_ft:
            options.append((Orientation.depth_facing, depth_ft, width_ft))
        options = _held_only(options)
        if self.doors is not None:
            options = [o for o in options if self.door_angles(o[0])]
        if skip:
            options = [o for o in options if o[0] not in skip]
        sides = (False,) if lane_low_only else (True, False)
        best: tuple[int, Fit, Grid, int, int, int, int] | None = None
        for orientation, side, deep in options:
            strip_ft = side + lane_ft
            if court_width_ft <= 0 or court_width_ft >= strip_ft - 1e-9:
                continue
            b_w, b_d = cells_for(strip_ft, self.res), cells_for(deep, self.res)
            c_w = cells_for(court_width_ft, self.res)
            if c_w >= b_w:
                continue
            c_d = cells_for(beyond_ft, self.res) if beyond_ft > 1e-9 else 0
            if c_d == 0 and self._over_cells(over_ft) == 0:
                # No court behind the strip at all: not an L.
                continue
            angles = self.door_angles(orientation)
            for grid in self._grids(angles):
                if grid.cols < b_w or grid.rows < b_d + c_d:
                    continue
                if not grid.has_window(b_d, b_w):
                    continue
                if not self._l_has(grid, b_d, b_w, c_d, c_w, over_ft, sides):
                    continue
                # The deepest court run this grid holds: monotone in the
                # run (a shallower court keeps its ground), so a binary
                # search up from the run that held.
                lo, hi = c_d, grid.rows - b_d
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if self._l_has(grid, b_d, b_w, mid, c_w, over_ft, sides):
                        lo = mid
                    else:
                        hi = mid - 1
                if best is not None and lo <= best[0]:
                    continue
                got_ft = (b_d + lo) * self.res
                fit = Fit(
                    fits=True,
                    width_ft=width_ft,
                    depth_ft=depth_ft,
                    best_depth_ft=got_ft,
                    slack_ft=got_ft - deep,
                    angle_deg=grid.angle_deg,
                    orientation=orientation,
                    across_ft=strip_ft,
                    court_across_ft=court_width_ft,
                )
                best = (lo, fit, grid, b_d, b_w, c_d, c_w)
        if best is None:
            return None
        _lo, fit, grid, b_d, b_w, c_d, c_w = best
        if not placement:
            return fit
        for lane_high in sides:
            masks = self.l_masks(grid, b_d, b_w, c_d, c_w, over_ft, lane_high=lane_high)
            if masks is None:
                continue
            hits = np.argwhere(masks[0] | masks[1])
            if len(hits):
                row, col = int(hits[0][0]), int(hits[0][1])
                return dataclasses.replace(fit, placement=grid.to_world(row, col, b_d, b_w))
        return fit

    def fit_design(
        self,
        design: Design,
        *,
        axis_required: bool = False,
        placement: bool = True,
        lane_ft: float | None = None,
        court_width_ft: float | None = None,
        over_ft: float = 0.0,
    ) -> Fit:
        """Fit one catalog design. ``axis_required`` forbids the flipped orientation.

        The design's own lane and court width are charged unless the caller
        passes a city's -- ``flats.score.screen.fit_for`` does, from the
        zone's stall width, driveway minimum and parking cap. A design that
        parks on the street charges nothing across and this is the bare
        footprint.
        """
        return self.fit(
            design.footprint.width_ft,
            design.footprint.depth_ft,
            allow_flip=not axis_required,
            placement=placement,
            # A strip kept for the steps between the building and its lane
            # (:attr:`flats.designs.model.StairRoom.flank_ft`) widens the room.
            lane_ft=(design.parking.lane_width_ft if lane_ft is None else lane_ft)
            + design.flank_reserve_ft,
            court_width_ft=design.court_width_ft if court_width_ft is None else court_width_ft,
            over_ft=over_ft,
        )

    def frontier(self, widths_ft: Sequence[float]) -> tuple[float, ...]:
        """Deepest rectangle available at each width.

        Design-independent: it answers any future W×D question about this lot
        without re-rasterizing, which is what lets a new pod design be screened
        against an existing run.
        """
        return tuple(self._best(w)[0] for w in widths_ft)
