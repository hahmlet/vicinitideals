"""How far each of many axis-aligned boxes is from the nearest of a set of
points: a plan's building and court from the street (FOLLOWUPS 289).

:mod:`flats.fit.draw` asks it of every window a grid holds, which on a lot of
many acres is a million boxes against a thousand street points. Boxes that
stand close together have nearly the same nearest point, so they are read
a tile at a time, and each is measured only to the points that could be the
nearest to a box of its tile. The answer is the same, to the last bit, as
measuring every box to every point.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

#: Largest box-by-point array built at once: what a processor's cache holds.
BLOCK_CELLS = 1 << 15
#: Sides of the tiles, in feet, by their boxes' low corners: the points a wide
#: tile leaves are the only ones a narrow one in it asks about.
TILES_FT = (32.0, 4.0)
#: Boxes times points under which every box is measured to every point.
SMALL_CELLS = 1 << 15
#: Fewer boxes a tile than this, on the whole, and a tile saves nothing.
BOXES_A_TILE = 6
#: How much further off, in square feet of the distance squared, a point must
#: be before it is left out: far more than the arithmetic rounds by at any
#: distance on a lot.
SLACK_SQFT = 1e-2


def _gaps(
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray, px: np.ndarray, py: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """How far each point is past each box, across and along: 0 within it."""
    dx = np.maximum(x0[:, None] - px, 0.0)
    np.maximum(dx, px - x1[:, None], out=dx)
    dy = np.maximum(y0[:, None] - py, 0.0)
    np.maximum(dy, py - y1[:, None], out=dy)
    return dx, dy


def _least(
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray, px: np.ndarray, py: np.ndarray
) -> np.ndarray:
    """Every box to every point.

    ``np.hypot`` is slow, so it is asked only of the points whose squared
    distance is the least, or so near the least (a million millionth, far
    more than either arithmetic rounds by) that it might be the nearest."""
    dx, dy = _gaps(x0, y0, x1, y1, px, py)
    square = dx * dx
    square += dy * dy
    box, near = (square <= np.minimum.reduce(square, axis=1)[:, None] * (1 + 1e-12)).nonzero()
    first = box.searchsorted(np.arange(len(square)))
    return np.minimum.reduceat(np.hypot(dx[box, near], dy[box, near]), first)


def _blocks(n: int, points: int) -> list[slice]:
    step = max(1, BLOCK_CELLS // max(1, points))
    return [slice(s, s + step) for s in range(0, n, step)]


def _tiled(x0: np.ndarray, y0: np.ndarray, side_ft: float) -> np.ndarray:
    """Which tile ``side_ft`` a side each box stands in, by its low corner."""
    tx = np.floor((x0 - x0.min()) / side_ft).astype(np.int64)
    ty = np.floor((y0 - y0.min()) / side_ft).astype(np.int64)
    return ty * (int(tx.max()) + 1) + tx


@dataclass(frozen=True, slots=True)
class _Near:
    """Of each tile, the points that may be the nearest to a box in it: tile
    ``i``'s are ``count[i]`` of ``points`` from ``start[i]``."""

    points: np.ndarray
    start: np.ndarray
    count: np.ndarray

    def rows(self, tiles: np.ndarray) -> np.ndarray:
        """The points of ``tiles``, a row each, a short one filled with its
        own last."""
        count = self.count[tiles][:, None]
        return self.points[self.start[tiles][:, None] + np.minimum(np.arange(int(count.max())), count - 1)]


def _could(
    lows: tuple[np.ndarray, ...], highs: tuple[np.ndarray, ...], px: np.ndarray, py: np.ndarray
) -> np.ndarray:
    """Which points may be the nearest to a box of each tile (a row each,
    ``px`` and ``py`` broadcast to it). A tile's boxes have their sides
    ``x0, y0, x1, y1`` between its ``lows`` and its ``highs``.

    A point is left out for another one that is nearer to every box a tile can
    hold. That is so where it is further off when each is measured to the best
    and to the worst place for it; and, of two points that stand on the same
    side of every box -- both past the same corner, or both square out from
    the same wall -- where it is further off at each extreme of the corner:
    the one distance squared less the other is a plain sum of the corner's
    place across and its place along, so it is least at an extreme. Square out
    from a wall only the depth counts, and the point nearest the wall is as
    near to each box as any there."""
    (x0a, y0a, x1a, y1a), (x0b, y0b, x1b, y1b) = (tuple(v[:, None] for v in w) for w in (lows, highs))
    sides = []
    for p, a0, b0, a1, b1 in ((px, x0a, x0b, x1a, x1b), (py, y0a, y0b, y1a, y1b)):
        near = np.maximum(np.maximum(a0 - p, p - b1), 0.0)
        far = np.maximum(np.maximum(b0 - p, p - a1), 0.0)
        sides.append((near * near, far * far, p <= a0, p >= b1, (p >= b0) & (p <= a1)))
    (xn, xf, *xs), (yn, yf, *ys) = sides
    worst = xf + yf
    keep = xn + yn <= np.minimum.reduce(worst, axis=1)[:, None] + SLACK_SQFT
    rows = np.arange(len(keep))
    for i, on_x in enumerate(xs):
        for j, on_y in enumerate(ys):
            if i == j == 2:
                continue  # over the boxes themselves
            here = keep & on_x & on_y
            if not here.any():
                continue
            best = np.argmin(np.where(here, worst, np.inf), axis=1)
            if 2 in (i, j):
                keep &= ~here
                some = here.any(axis=1)
                keep[rows[some], best[some]] = True
                continue
            more = np.minimum(xn - xn[rows, best][:, None], xf - xf[rows, best][:, None])
            more += np.minimum(yn - yn[rows, best][:, None], yf - yf[rows, best][:, None])
            keep &= ~(here & (more > SLACK_SQFT))
    return keep


def _nearing(
    boxes: tuple[np.ndarray, ...], starts: np.ndarray, px: np.ndarray, py: np.ndarray, of: np.ndarray, near: _Near
) -> _Near:
    """The points that may be the nearest of each tile of ``boxes`` (the first
    of each at ``starts``), of those its wider tile ``of`` left in ``near``."""
    lows = tuple(np.minimum.reduceat(v, starts) for v in boxes)
    highs = tuple(np.maximum.reduceat(v, starts) for v in boxes)
    order = np.argsort(near.count[of], kind="stable")
    wide = near.count[of][order]
    points, counts, at = [], np.empty(len(starts), dtype=np.int64), 0
    while at < len(order):
        # As many tiles at once as their longest row leaves room for.
        end = at + max(1, BLOCK_CELLS // int(wide[at]))
        while end - at > 1 and int(wide[min(end, len(order)) - 1]) * (min(end, len(order)) - at) > 2 * BLOCK_CELLS:
            end = at + (end - at) // 2
        tiles = order[at:end]
        rows = near.rows(of[tiles])
        keep = _could(tuple(v[tiles] for v in lows), tuple(v[tiles] for v in highs), px[rows], py[rows])
        # A short row's own last point stands in it more than once.
        keep &= np.arange(rows.shape[1]) < near.count[of[tiles]][:, None]
        points.append(rows[keep])
        counts[tiles] = keep.sum(axis=1)
        at = end
    start = np.empty(len(starts), dtype=np.int64)
    start[order] = np.concatenate(([0], np.cumsum(counts[order])[:-1]))
    return _Near(np.concatenate(points), start, counts)


def box_distance(
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray, pts: np.ndarray
) -> np.ndarray:
    """Distance from each box to the nearest of ``pts`` (0 where one is inside).

    Read a tile of boxes at a time, the wide tiles first: a tile leaves out
    each point another one is nearer than to every box in it
    (:func:`_could`), and a box is measured to the few that are left.
    """
    n, px, py = len(x0), pts[:, 0], pts[:, 1]
    out = np.empty(n, dtype=float)
    boxes = (x0, y0, x1, y1)
    # Every box in one tile, every point left in it.
    of = np.zeros(n, dtype=np.int64)
    near = _Near(np.arange(len(pts)), np.zeros(1, dtype=np.int64), np.array([len(pts)]))
    order = np.arange(n)
    if n * len(pts) > SMALL_CELLS:
        for side_ft in TILES_FT:
            tile = _tiled(x0, y0, side_ft)
            by = np.argsort(tile, kind="stable")
            starts = np.concatenate(([0], np.nonzero(np.diff(tile[by]))[0] + 1))
            if n < BOXES_A_TILE * len(starts):
                break
            near = _nearing(tuple(v[by] for v in boxes), starts, px, py, of[by][starts], near)
            of[by] = np.repeat(np.arange(len(starts)), np.diff(np.append(starts, n)))
        order = np.argsort(near.count[of], kind="stable")
    many = near.count[of[order]] if n else order
    at = 0
    while at < n:
        end = min(n, at + max(1, BLOCK_CELLS // int(many[at])))
        while end - at > 1 and int(many[end - 1]) * (end - at) > 2 * BLOCK_CELLS:
            end = at + (end - at) // 2
        some = order[at:end]
        rows = near.rows(of[some])
        out[some] = _least(x0[some], y0[some], x1[some], y1[some], px[rows], py[rows])
        at = end
    return out


class Asked:
    """One figure for each of ``n`` things, worked out the first time it is
    asked for: ``ask`` takes their places and gives theirs."""

    __slots__ = ("_ask", "_known", "_values")

    def __init__(self, n: int, ask: Callable[[np.ndarray], np.ndarray], dtype: type = float) -> None:
        self._ask = ask
        self._known = np.zeros(n, dtype=bool)
        self._values = np.zeros(n, dtype=dtype)

    def __call__(self, at: np.ndarray) -> np.ndarray:
        new = at[~self._known[at]]
        if len(new):
            self._values[new] = self._ask(new)
            self._known[new] = True
        return self._values[at]


def first_in_each(
    groups: np.ndarray, tests: Sequence[Callable[[np.ndarray], np.ndarray]]
) -> np.ndarray:
    """The first place of each group that none of ``tests`` rules out, in
    order; none for a group where each is ruled out. A group's places are
    asked about in order, a few at a time, and no more of them once one has
    stood; each test only of the places the ones before it left."""
    if not len(groups):
        return np.zeros(0, dtype=np.intp)
    order = np.argsort(groups, kind="stable")
    ordered = groups[order]
    starts = np.concatenate(([0], np.nonzero(ordered[1:] != ordered[:-1])[0] + 1))
    ends = np.concatenate((starts[1:], [len(order)]))
    found: list[np.ndarray] = []
    few = 1
    while len(starts):
        stops = np.minimum(starts + few, ends)
        sizes = stops - starts
        which = np.repeat(np.arange(len(starts)), sizes)
        at = order[np.arange(len(which)) - np.repeat(np.cumsum(sizes) - sizes, sizes) + starts[which]]
        for out in tests:
            if not len(at):
                break
            stands = ~out(at)
            at, which = at[stands], which[stands]
        done, first = np.unique(which, return_index=True)
        found.append(at[first])
        going = stops < ends
        going[done] = False
        starts, ends = stops[going], ends[going]
        few *= 4
    return np.sort(np.concatenate(found))
