"""Turn a buildable envelope into something a rectangle query can run against.

The envelope is an arbitrary polygon; the question is whether an axis-aligned
W×D rectangle fits inside it. Rasterizing to a grid turns that into a question
about rows of cells: a W×D window is buildable exactly when D rows running each
hold the same W cells. :mod:`flats.fit.spans` holds the rows, reads them off
the envelope at every angle of the sweep together, and answers for them.

**Every approximation here errs toward the lot being smaller than it is.** A
cell counts as buildable only when all four of its corners are inside the
envelope, so a cell the boundary clips is discarded even though part of it is
usable, and a required size rounds *up* to whole cells. The result is that a
reported fit is real, while a reported miss may be off by several of these
roundings together, about three cells on the depth of a court. ``fit_ft`` in
``flats/config/slack.yaml`` allows one cell width of it, and a near miss is
measured again on a finer grid (:mod:`flats.fit.finer`). Neither the rounding
nor the finer grid can invent a GREEN.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry.base import BaseGeometry

from flats.fit import spans
from flats.fit.angles import normalize
from flats.fit.spans import Bits, Runs, Starts

#: Grid cell size in feet. Half a foot is finer than any setback is written and
#: matches the ``fit_ft`` tolerance in the slack policy.
GRID_FT = 0.5

#: A lot big enough to blow past this is a farm, not an infill site. Rasterizing
#: it would cost gigabytes for an answer that is obviously yes.
MAX_CELLS = 4_000_000

#: Envelope fragments below this are slivers — no pod fits in one, and grinding
#: through their rasters costs more than the lots are worth.
MIN_PART_SQFT = 100.0

#: How far outside the envelope's edge a cell corner may stand and still count,
#: in cells: a millionth, to settle the boundary against floating-point noise.
#: Each row of corners is read twice, half of this above and below its line,
#: and a corner counts where either reading puts it inside or within half of
#: this of an edge crossing. So no reading ever falls on a vertex or along an
#: edge (the cases a crossing count gets wrong), a corner ON the boundary
#: counts, and every corner counted lies within this of the polygon. Without
#: it a rectangular envelope would lose its outermost ring of cells to noise on
#: its own edge -- a foot in each dimension, invented out of arithmetic.
EDGE_EPS = 1e-6


@dataclass(frozen=True, slots=True)
class Grid:
    """One rotated envelope part, as its rows of buildable cells."""

    cells: Runs | Bits
    minx: float
    miny: float
    res: float
    angle_deg: float
    origin: tuple[float, float]
    #: :meth:`max_depth_cells` answers by width: a lot asks the same widths
    #: again for every design, fix and seat it tries.
    _depths: dict[int, int] = field(default_factory=dict, compare=False, repr=False)
    #: :meth:`max_width_cells` answers by depth, the same way.
    _widths: dict[int, int] = field(default_factory=dict, compare=False, repr=False)

    @property
    def rows(self) -> int:
        return self.cells.rows

    @property
    def cols(self) -> int:
        return self.cells.cols

    def turned(self) -> "Grid":
        """The same cells read half a turn round: this grid at
        ``angle_deg + 180``, its low column the other flank."""
        ox, oy = self.origin
        return Grid(
            cells=self.cells.turned(),
            minx=2.0 * ox - (self.minx + self.cols * self.res),
            miny=2.0 * oy - (self.miny + self.rows * self.res),
            res=self.res,
            angle_deg=self.angle_deg + 180.0,
            origin=self.origin,
        )

    def windows(self, d_cells: int, w_cells: int) -> np.ndarray | None:
        """Which windows of this size are all buildable, by the row and column
        they start on; None where the grid is smaller than the window."""
        got = self.cells.starts(d_cells, w_cells)
        return None if got is None else got.mask(self.cols - w_cells + 1)

    def has_window(self, d_cells: int, w_cells: int) -> bool:
        """Does an all-buildable window of this size exist anywhere?"""
        deep = self._depths.get(w_cells)
        if deep is not None:
            # A window stands inside every deeper one of its width.
            return 1 <= d_cells <= deep
        got = self.cells.starts(d_cells, w_cells)
        return got is not None and got.any()

    def first_window(self, d_cells: int, w_cells: int) -> tuple[int, int] | None:
        """Row/column of one fitting window, or None.

        The first hit in scan order, which puts the pod at the low corner of the
        envelope. Any fitting placement proves fitment; choosing among them
        (best solar, shortest driveway) is a site-planning question, not a
        screening one.
        """
        got = self.cells.starts(d_cells, w_cells)
        return None if got is None else got.first()

    def max_depth_cells(self, w_cells: int) -> int:
        """Deepest window of the given width that fits."""
        got = self._depths.get(w_cells)
        if got is None:
            got = self._depths[w_cells] = self.cells.deepest(w_cells)[0]
        return got

    def max_width_cells(self, d_cells: int) -> int:
        """Widest window of the given depth that fits: :meth:`max_depth_cells`
        turned a quarter. How much wider a pod could be at the run it needs
        (FOLLOWUPS 37(ii))."""
        got = self._widths.get(d_cells)
        if got is None:
            got = self._widths[d_cells] = self.cells.widest(d_cells)[0]
        return got

    def to_world(self, row: int, col: int, d_cells: int, w_cells: int):
        """The window as a polygon back in the lot's own coordinates."""
        x0 = self.minx + col * self.res
        y0 = self.miny + row * self.res
        rect = shapely.box(x0, y0, x0 + w_cells * self.res, y0 + d_cells * self.res)
        return affinity.rotate(rect, self.angle_deg, origin=self.origin)


def cells_for(length_ft: float, res: float = GRID_FT) -> int:
    """Whole cells needed to cover a length — always rounded up.

    Rounding down would let a pod claim to fit in less space than it occupies,
    which is the one direction of error this screen cannot tolerate.
    """
    return max(1, math.ceil(length_ft / res - 1e-9))


def rasterize(
    envelope: BaseGeometry,
    angle_deg: float,
    *,
    res: float = GRID_FT,
    origin: tuple[float, float] | None = None,
) -> list[Grid]:
    """Grids for one envelope at one rotation — one per disjoint part.

    The envelope is rotated by ``-angle_deg`` so that testing an axis-aligned
    rectangle is equivalent to testing a pod at ``angle_deg``. Parts are kept
    separate rather than rasterized together: a rectangle spanning the gap
    between two disjoint fragments would score as fitting when it does not.
    """
    return rasterize_all(envelope, (angle_deg,), res=res, origin=origin)


def rasterize_all(
    envelope: BaseGeometry,
    angles: Sequence[float],
    *,
    res: float = GRID_FT,
    origin: tuple[float, float] | None = None,
) -> list[Grid]:
    """:func:`rasterize` at each of ``angles`` in turn, as one list."""
    if envelope is None or envelope.is_empty:
        return []
    if res <= 0:
        raise ValueError(f"grid resolution must be positive, got {res}")

    if origin is None:
        c = envelope.centroid
        origin = (c.x, c.y)
    angles = tuple(angles)
    by_part: list[list[Grid | None]] = []
    for part in shapely.get_parts(envelope):
        # Turning a part moves its area by rounding alone, so only one standing
        # on the line itself is measured again at each angle.
        if part.geom_type != "Polygon" or part.area < MIN_PART_SQFT - 0.01 or not angles:
            continue
        near = part.area < MIN_PART_SQFT + 0.01
        by_part.append([
            None
            if got is None
            or (near and affinity.rotate(part, -angle, origin=origin).area < MIN_PART_SQFT)
            else Grid(*got, res, angle, origin)
            for angle, got in zip(angles, spans.sweep(part, angles, res, origin, res * EDGE_EPS, MAX_CELLS))
        ])
    return [grid for at in zip(*by_part) for grid in at if grid is not None]


@dataclass(frozen=True, slots=True)
class Ground:
    """The ground a parking court may stand on (FOLLOWUPS 33), on one
    :class:`Grid`'s own cell lines: the grid's cell ``(r, c)`` is this
    one's ``(r + row0, c + col0)``. Holds the grid's envelope and more --
    the strip the envelope lost at the rear."""

    cells: Runs | Bits
    row0: int
    col0: int

    def starts(self, grid: Grid, d_cells: int, w_cells: int, dr: int, dc: int) -> Starts | None:
        """Windows of this ground by ``grid``'s own rows and columns, moved
        ``dr`` rows and ``dc`` columns on."""
        got = self.cells.starts(d_cells, w_cells)
        return None if got is None else got.moved(grid.rows, grid.cols, self.row0 + dr, self.col0 + dc)


def grounds_for(grids: Sequence[Grid], ground: BaseGeometry | None) -> list[Ground]:
    """``ground`` rasterized on each grid's own lattice, at its angle; the
    grids share one envelope, so one origin and one cell size.

    Only the part of ``ground`` the grid's envelope stands in: a court may
    not leap a gap the envelope's part does not span either. Every way this
    can fail -- no ground, no part holding the envelope, a part past
    :data:`MAX_CELLS` -- answers the grid's own envelope, the court then
    held to the ground the building stands on: smaller, never larger.
    """
    out = [Ground(grid.cells, 0, 0) for grid in grids]
    if ground is None or ground.is_empty or not grids:
        return out
    res = grids[0].res
    middles = [spans.middle(grid.cells) for grid in grids]
    left = [i for i, middle in enumerate(middles) if middle is not None]
    for part in shapely.get_parts(ground):
        if part.geom_type != "Polygon" or not left:
            continue
        turned = spans.Turned(part, [grids[i].angle_deg for i in left], grids[0].origin)
        probes = shapely.points(
            [grids[i].minx + (middles[i][1] + 0.5) * res for i in left],
            [grids[i].miny + (middles[i][0] + 0.5) * res for i in left],
        )
        holds = shapely.covers(turned.polygons(), probes)
        minx, miny, maxx, maxy = turned.bounds()
        x0 = np.array([grids[i].minx for i in left])
        y0 = np.array([grids[i].miny for i in left])
        kx0 = np.floor((minx - x0) / res).astype(np.int64)
        ky0 = np.floor((miny - y0) / res).astype(np.int64)
        ncols = np.maximum(1, np.ceil((maxx - x0) / res).astype(np.int64) - kx0)
        nrows = np.maximum(1, np.ceil((maxy - y0) / res).astype(np.int64) - ky0)
        at = np.nonzero(holds & (ncols * nrows <= MAX_CELLS))[0]
        on = (x0[at] + kx0[at] * res, y0[at] + ky0[at] * res, ncols[at], nrows[at])
        for k, cells in zip(at.tolist(), turned.cells(at, on, res, res * EDGE_EPS)):
            out[left[k]] = Ground(cells, -int(ky0[k]), -int(kx0[k]))
        left = [i for i, held in zip(left, holds.tolist()) if not held]
    return out


#: Stacks of rows a :class:`Sweep` keeps at once: a lot asks one run of its
#: court, at many widths, before it asks another, and a big lot's are big.
STACKS_KEPT = 3


class Sweep:
    """Grids of one envelope asked one question together, and the ground a
    court may run onto under each of them. A sweep remembers what it was
    asked, so a grid's cells must never change once it is in one."""

    def __init__(
        self,
        grids: Sequence[Grid],
        ground: BaseGeometry | None = None,
        _grounds: dict[int, Ground] | None = None,
    ) -> None:
        self.grids = list(grids)
        self._onto = ground
        #: Under each grid, by its ``id``: shared with every :meth:`at`.
        self._grounds: dict[int, Ground] = {} if _grounds is None else _grounds
        self._at: dict[tuple[float, ...], Sweep] = {}
        #: By how far the court runs on: the grids answered together, by their
        #: place in :attr:`grids`, and the rows that answer.
        self._stacks: dict[int, list[tuple[np.ndarray, Runs | Bits]]] = {}
        self._best: dict[tuple[str, int, int], tuple[int, Grid | None]] = {}
        self._turned: Sweep | None = None

    def turned(self) -> "Sweep":
        """Every grid half a turn round (:meth:`Grid.turned`), on the same
        ground."""
        if self._turned is None:
            self._turned = Sweep([g.turned() for g in self.grids], self._onto)
        return self._turned

    def at(self, angles: Iterable[float]) -> "Sweep":
        """The grids at these angles, folded into [0, 180)."""
        key = tuple(angles)
        got = self._at.get(key)
        if got is None:
            wanted = np.array([normalize(a) for a in key], dtype=float)
            have = np.array([normalize(g.angle_deg) for g in self.grids], dtype=float)
            near = (np.abs(have[:, None] - wanted[None, :]) < 1e-6).any(axis=1)
            grids = [g for g, yes in zip(self.grids, near.tolist()) if yes]
            got = self._at[key] = Sweep(grids, self._onto, self._grounds)
        return got

    def ground(self, grid: Grid) -> Ground:
        got = self._grounds.get(id(grid))
        if got is None:
            [got] = grounds_for([grid], self._onto)
            self._grounds[id(grid)] = got
        return got

    def _stacked(self, over: int) -> list[tuple[np.ndarray, Runs | Bits]]:
        got = self._stacks.get(over)
        if got is not None:
            return got
        if over:
            left = [g for g in self.grids if id(g) not in self._grounds]
            self._grounds.update(zip(map(id, left), grounds_for(left, self._onto)))
        # Alike in kind and near in size, so little of a stack is padding;
        # bits no more at once than the processor's cache holds.
        alike: dict[tuple[bool, int], list[list[int]]] = {}
        for i, g in enumerate(self.grids):
            runs = isinstance(g.cells, Runs) and (not over or isinstance(self._grounds[id(g)].cells, Runs))
            many = len(self.grids) if runs else max(1, spans.BLOCK_WORDS * 64 // (g.rows * g.cols))
            blocks = alike.setdefault((runs, g.rows.bit_length()), [[]])
            if len(blocks[-1]) >= many:
                blocks.append([])
            blocks[-1].append(i)
        got = []
        for runs, places in ((runs, block) for (runs, _size), blocks in alike.items() for block in blocks):
            grids = [self.grids[i] for i in places]
            cells = [g.cells if runs else g.cells.bits() for g in grids]
            if not over:
                got.append((np.array(places), spans.stack(cells)))
                continue
            under = [self._grounds[id(g)] for g in grids]
            held = [(u.cells if runs else u.cells.bits(), u.row0, u.col0) for u in under]
            got.append((np.array(places * 2), spans.with_run(cells, held, over)))
        if len(self._stacks) >= STACKS_KEPT:
            del self._stacks[next(iter(self._stacks))]
        self._stacks[over] = got
        return got

    def _ask(self, what: str, cells: int, over: int) -> tuple[int, Grid | None]:
        key = (what, cells, over)
        got = self._best.get(key)
        if got is None:
            best, place = 0, len(self.grids)
            for places, rows in self._stacked(over):
                # As many as the best is enough only for an earlier grid.
                most, who = getattr(rows, what)(cells, best - int(best > 0 and places[0] < place))
                if most:
                    first = int(places[who].min())
                    place = min(place, first) if most == best else first
                    best = most
            got = self._best[key] = (best, self.grids[place] if best else None)
        return got

    def deepest(self, w_cells: int, over: int = 0) -> tuple[int, Grid | None]:
        """The deepest window ``w_cells`` wide any grid holds, and the first
        grid that holds it. ``over`` asks a court's run too: ``over`` more rows
        of the ground past one end of the window, the same width."""
        return self._ask("deepest", w_cells, over)

    def widest(self, d_cells: int, over: int = 0) -> tuple[int, Grid | None]:
        """:meth:`deepest` turned a quarter: the widest ``d_cells`` deep."""
        return self._ask("widest", d_cells, over)


def _met(inside: Starts, *others: Starts | None) -> Starts | None:
    """The windows of ``inside`` every other also holds; None where one of
    them has none at all."""
    rows = inside.x.shape[1]
    for other in others:
        if other is None:
            return None
        inside = inside.meet(Starts(other.x[:, :rows], other.bits))
    return inside


def court_starts(
    grid: Grid, ground: Ground, d_cells: int, w_cells: int, over_cells: int
) -> tuple[Starts | None, Starts | None] | None:
    """Which ``d_cells`` x ``w_cells`` windows of the envelope also have
    ``over_cells`` more of ``ground`` past one end, the same width: the
    court's run past the room (FOLLOWUPS 33). Two answers over the grid's
    windows: the run past the high-row end (the street at the low end), and
    past the low-row end; each None where there are none. None alone where no
    window of that size fits at all."""
    inside = grid.cells.starts(d_cells, w_cells)
    if inside is None:
        return None
    if over_cells <= 0:
        return inside, inside
    deep = d_cells + over_cells
    return (
        _met(inside, ground.starts(grid, deep, w_cells, 0, 0)),
        _met(inside, ground.starts(grid, deep, w_cells, -over_cells, 0)),
    )


def l_starts(
    grid: Grid,
    ground: Ground,
    b_d: int,
    b_w: int,
    c_d: int,
    c_w: int,
    over_cells: int,
    off: int,
) -> tuple[Starts | None, Starts | None] | None:
    """The L court (FOLLOWUPS 4(a)): which ``b_d`` x ``b_w`` windows of the
    envelope (the building and its lane) have, behind one end, a court
    ``c_w`` cells wide starting ``off`` cells in from the window's low-``x``
    side -- ``c_d`` rows of envelope and then ``over_cells`` more of
    ``ground`` (the run :func:`court_starts` asks of the rectangle).
    Two answers over the strip's windows, as :func:`court_starts`: the court
    past the high-row end (the street at the low end), and past the low-row
    end. None where no strip window of that size fits at all, or there is
    no court to stand."""
    inside = grid.cells.starts(b_d, b_w)
    if inside is None or c_w < 1 or c_d + over_cells < 1 or off < 0 or off + c_w > b_w:
        return None
    ends = []
    for court_at, run_at in ((b_d, b_d), (-c_d, -c_d - over_cells)):
        asked = [ground.starts(grid, c_d + over_cells, c_w, run_at, off)]
        if c_d > 0:
            court = grid.cells.starts(c_d, c_w)
            asked.append(None if court is None else court.moved(grid.rows, grid.cols, court_at, off))
        ends.append(_met(inside, *asked))
    return ends[0], ends[1]


def found(got: tuple[Starts | None, Starts | None] | None) -> bool:
    """Whether :func:`court_starts` or :func:`l_starts` found any window."""
    return got is not None and any(end is not None and end.any() for end in got)


def masks(
    got: tuple[Starts | None, Starts | None] | None, grid: Grid, d_cells: int, w_cells: int
) -> tuple[np.ndarray, np.ndarray] | None:
    """:func:`court_starts` or :func:`l_starts` as two masks over the grid's
    ``d_cells`` x ``w_cells`` windows."""
    if got is None:
        return None
    shape = (grid.rows - d_cells + 1, grid.cols - w_cells + 1)
    high, low = (np.zeros(shape, dtype=bool) if end is None else end.mask(shape[1]) for end in got)
    return high, low
