"""How far each of many axis-aligned boxes is from the nearest of a set of
points: a plan's building and court from the street (FOLLOWUPS 289).

:mod:`flats.fit.draw` asks it of every window a grid holds, which on a lot of
many acres is a million boxes against a thousand street points. Boxes that
stand close together have nearly the same nearest point, so they are read
a tile at a time: one box of the tile is measured to every point, and the
others only to the points that could be nearer to one of them. The answer is
the same, to the last bit, as measuring every box to every point.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

#: Largest box-by-point array built at once: what a processor's cache holds.
BLOCK_CELLS = 1 << 15
#: Side of a tile, in feet, by its boxes' low corners.
TILE_FT = 4.0
#: Boxes times points under which every box is measured to every point.
SMALL_CELLS = 1 << 15
#: Fewer boxes a tile than this, on the whole, and a tile saves nothing.
BOXES_A_TILE = 6
#: Added to how far off a point may be and still be measured: far more than
#: the arithmetic rounds by at any distance on a lot.
SLACK_FT = 1e-6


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


def box_distance(
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray, pts: np.ndarray
) -> np.ndarray:
    """Distance from each box to the nearest of ``pts`` (0 where one is inside).

    A box whose sides are each within ``a`` across and ``b`` along of another
    box's is within ``hypot(a, b)`` of it in its distance to ANY point. So
    with ``r`` the furthest any box of a tile is from the one measured, and
    ``d`` that one's distance to its nearest point, no box of the tile is
    further than ``d + r`` from that point, and a point past ``d + 2r`` is
    nearest to none of them.
    """
    n, px, py = len(x0), pts[:, 0], pts[:, 1]
    out = np.empty(n, dtype=float)

    def each() -> np.ndarray:
        for at in _blocks(n, len(pts)):
            out[at] = _least(x0[at], y0[at], x1[at], y1[at], px, py)
        return out

    if n * len(pts) <= SMALL_CELLS:
        return each()
    tx = np.floor((x0 - x0.min()) / TILE_FT).astype(np.int64)
    ty = np.floor((y0 - y0.min()) / TILE_FT).astype(np.int64)
    tile = ty * (int(tx.max()) + 1) + tx
    order = np.argsort(tile, kind="stable")
    ordered = tile[order]
    starts = np.concatenate(([0], np.nonzero(ordered[1:] != ordered[:-1])[0] + 1))
    if n < BOXES_A_TILE * len(starts):
        return each()
    ends = np.concatenate((starts[1:], [n]))
    a0, b0, a1, b1 = x0[order], y0[order], x1[order], y1[order]
    mid = (starts + ends) // 2
    which = np.repeat(np.arange(len(starts)), ends - starts)
    off_x = np.maximum(np.abs(a0 - a0[mid][which]), np.abs(a1 - a1[mid][which]))
    off_y = np.maximum(np.abs(b0 - b0[mid][which]), np.abs(b1 - b1[mid][which]))
    reach = np.maximum.reduceat(np.hypot(off_x, off_y), starts)
    got = np.empty(n, dtype=float)
    for tiles in _blocks(len(starts), len(pts)):
        at = mid[tiles]
        dx, dy = _gaps(a0[at], b0[at], a1[at], b1[at], px, py)
        far = np.sqrt(dx * dx + dy * dy)
        could = far <= (np.minimum.reduce(far, axis=1) + 2.0 * reach[tiles] + SLACK_FT)[:, None]
        for s, e, ask in zip(starts[tiles].tolist(), ends[tiles].tolist(), could):
            qx, qy = px[ask], py[ask]
            for part in _blocks(e - s, len(qx)):
                part = slice(s + part.start, min(e, s + part.stop))
                got[part] = _least(a0[part], b0[part], a1[part], b1[part], qx, qy)
    out[order] = got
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
