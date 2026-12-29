"""Turning circles a fire engine can stand in, read off drawn curbs
(FOLLOWUPS 358).

:mod:`flats.fit.fire` starts the hose 10 ft out from the near curb where a
curb is published and at the street's centre line where none is, and stands
no engine more than 50 ft from a centre line (``MAX_GAP_FT``: our own
cut-off, borrowed from the distance at which quadfit calls a lot line a
street's; no code or ruling sets it). Round the end of a dead-end street
both go wrong the same way. The centre line stops in the middle of the
turning circle, so the lot line stands 40 to 80 ft from it, and the drawn
curb is refused because it is far wider than the street that leads in
(:mod:`flats.geom.curbs`, ``AGREE_FT``). The hose is then started from the
middle of the circle, or from nowhere.

This module finds the circle and starts the hose where the ruling puts it,
10 ft in from the curb (rulings.yaml ``2026-10-05-fire-hose-from-curb``).
A circle counts only where the drawn curbs prove it:

* a public street ends there (a named private road's end does not count);
* a full fire-code circle fits inside the drawn curbs round that end:
  :data:`CODE_RADIUS_FT`, the outside turning radius of a 20-foot road (OFC
  503.2.4 and D103.3, ``or/ofc.2025.applications-guide.txt#L204-L205``). An
  engine can drive all the way round it, so it can stand anywhere in it. A
  planted island, or a curb line inside it, leaves no such circle;
* the curb is drawn round it: a line out from its middle meets a curb in at
  least :data:`CLOSED_SHARE` of all directions, the rest being the street
  that leads in. A missing curb is not an open space.

A smaller circle, a circle on a private road, and an end with no curb drawn
(everywhere outside Portland today) change nothing: the hose starts where it
did. The circle never lets an engine onto a dead end it could not drive
(:class:`flats.fit.fire_roads.Walks`): that question is asked first.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Sequence

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry

from flats.fit.fire import CURB_START_FT, tied_roads, truck_lines
from flats.fit.fire_roads import SNAP_FT, TURN_RADIUS_FT

if TYPE_CHECKING:
    from flats.fit.fire_roads import Walks
    from flats.geom.curbs import StreetEdges

Line = tuple[float, float, float, float]
#: How far past each street point the hose starts (:func:`flats.fit.fire.point_offset`).
Offset = Callable[[np.ndarray], np.ndarray]

#: OFC 503.2.4 / D103.3: the outside turning radius of a 20-foot road, 48 ft
#: (``or/ofc.2025.applications-guide.txt#L204-L205``): a circle 96 ft across.
CODE_RADIUS_FT = TURN_RADIUS_FT
#: The farthest a lot line on a turning circle stands from its middle, and
#: the farthest a circle's own curb is looked for: the largest circle quadfit
#: reads a lot line on (``lotdims._BULB_MAX_RADIUS_FT``).
REACH_FT = 80.0
#: The share of directions out of the middle in which a curb is drawn. The
#: street leading in takes the rest: 36 ft of road and its curb returns at
#: 48 ft out is about a fifth of the circle.
CLOSED_SHARE = 0.75
#: How finely the middle is looked for, and how many directions are asked.
GRID_FT = 2.0
RAYS = 72
#: RLIS TYPE of a named private road.
PRIVATE_ROAD_TYPE = 1700
#: A point of a lot line faces the circle where the way to the road's end
#: keeps within 45 degrees of square out of the line, as the wide-road
#: reading asks.
FACED_COS = math.cos(math.radians(45.0))
#: How far off a lot line's middle the lot is looked for, nearest first. The
#: line is a chord: on a circle the lot's true edge bows into the lot, and a
#: foot off the chord both sides can be street.
SIDE_PROBES_FT = (1.0, 3.0, 5.0)
_ON_LINE_FT = 0.5


@dataclass(frozen=True)
class Circle:
    """The largest circle inside the drawn curbs at a street's end."""

    x: float
    y: float
    radius_ft: float


def outward(line: Line, lot: BaseGeometry) -> tuple[float, float] | None:
    """The unit normal of ``line`` on the side off the lot; None where the
    lot lies on both sides of it or on neither."""
    x1, y1, x2, y2 = line
    length = math.hypot(x2 - x1, y2 - y1)
    if not length:
        return None
    nx, ny = (y2 - y1) / length, -(x2 - x1) / length
    mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    for ft in SIDE_PROBES_FT:
        one, other = shapely.contains_xy(lot, [mx + ft * nx, mx - ft * nx], [my + ft * ny, my - ft * ny])
        if one != other:
            return (-nx, -ny) if one else (nx, ny)
        if one:
            return None
    return None


def street_ends(lines: Sequence[BaseGeometry], kinds: Sequence[float]) -> np.ndarray:
    """Where the public truck roads end, (n, 2): the ends no other truck
    road touches, a named private road's own left out."""
    parts, private = [], []
    for g, k in zip(lines, kinds):
        for part in getattr(g, "geoms", [g]):
            if not part.is_empty and part.length > 0:
                parts.append(part)
                private.append(int(k) == PRIVATE_ROAD_TYPE)
    if not parts:
        return np.zeros((0, 2))
    geoms = np.asarray(parts, dtype=object)
    ends = np.vstack(
        [shapely.get_coordinates(shapely.get_point(geoms, i)) for i in (0, -1)]
    )
    own = np.tile(np.arange(len(geoms)), 2)
    ends, own = ends[~np.tile(private, 2)], own[~np.tile(private, 2)]
    if not len(ends):
        return ends
    pi, gi = shapely.STRtree(geoms).query(shapely.points(ends), predicate="dwithin", distance=SNAP_FT)
    met = np.zeros(len(ends), dtype=bool)
    np.logical_or.at(met, pi, gi != own[pi])
    # A road that loops back on itself ends nowhere.
    closed = shapely.distance(shapely.get_point(geoms, 0), shapely.get_point(geoms, -1)) <= SNAP_FT
    return ends[~met & ~closed[own]]


def circle_at(end: Sequence[float], curbs: Sequence[BaseGeometry]) -> Circle | None:
    """The largest circle inside ``curbs`` that holds the road's ``end``, of
    any size; None where no curb is near or the curbs do not go round it."""
    here = np.asarray(end, dtype=float)[:2]
    drawn = [g for g in curbs if g is not None and not g.is_empty]
    if not drawn:
        return None
    wall = shapely.unary_union(drawn)

    def best(cx: float, cy: float, span: float, step: float) -> tuple[float, float, float] | None:
        k = np.arange(-span, span + 1e-9, step)
        xy = np.stack(np.meshgrid(cx + k, cy + k), axis=-1).reshape(-1, 2)
        room = shapely.distance(shapely.points(xy), wall)
        # The road's end lies in the circle, and the way in from it crosses
        # no curb.
        room[np.hypot(*(xy - here).T) > room] = -math.inf
        for i in np.argsort(-room):
            if not math.isfinite(room[i]):
                return None
            if not shapely.intersects(shapely.linestrings([here, xy[i]]), wall):
                return float(xy[i, 0]), float(xy[i, 1]), float(room[i])
        return None

    shapely.prepare(wall)
    rough = best(here[0], here[1], REACH_FT, GRID_FT)
    if rough is None:
        return None
    x, y, radius = best(rough[0], rough[1], GRID_FT, GRID_FT / 8.0) or rough
    if radius > REACH_FT:
        return None
    turn = np.linspace(0.0, 2.0 * math.pi, RAYS, endpoint=False)
    out = np.stack([x + REACH_FT * np.cos(turn), y + REACH_FT * np.sin(turn)], axis=1)
    rays = shapely.linestrings(np.stack([np.tile([x, y], (RAYS, 1)), out], axis=1))
    if shapely.intersects(rays, wall).mean() < CLOSED_SHARE:
        return None
    return Circle(x, y, radius)


@dataclass(frozen=True)
class Circles:
    """The street ends of a run and the curbs drawn round them; each end's
    circle is worked out the first time a lot asks for it."""

    ends: np.ndarray
    curbs: np.ndarray
    _ends: shapely.STRtree | None = field(init=False, repr=False, compare=False, default=None)
    _curbs: shapely.STRtree | None = field(init=False, repr=False, compare=False, default=None)
    _known: dict[int, Circle | None] = field(init=False, repr=False, compare=False, default_factory=dict)

    def __post_init__(self) -> None:
        if len(self.ends) and len(self.curbs):
            object.__setattr__(self, "_ends", shapely.STRtree(shapely.points(self.ends)))
            object.__setattr__(self, "_curbs", shapely.STRtree(self.curbs))

    def near(self, lines: Sequence[Line]) -> tuple[Circle, ...]:
        """The code-size circles at a street end within :data:`REACH_FT` of
        any of ``lines``."""
        if self._ends is None or not len(lines):
            return ()
        segs = shapely.linestrings([[(x1, y1), (x2, y2)] for x1, y1, x2, y2 in lines])
        _, found = self._ends.query(segs, predicate="dwithin", distance=REACH_FT)
        out = []
        for i in sorted(set(found.tolist())):
            if i not in self._known:
                at = shapely.points(self.ends[i])
                by = self._curbs.query(at, predicate="dwithin", distance=2.0 * REACH_FT)
                self._known[i] = circle_at(self.ends[i], self.curbs[by])
            circle = self._known[i]
            if circle is not None and circle.radius_ft >= CODE_RADIUS_FT:
                out.append(circle)
        return tuple(out)


def load(roads: Path, edges: StreetEdges | None) -> Circles | None:
    """The street ends of quadfit s1's street file, with the drawn curbs of
    ``edges``; None where no curb is held."""
    if edges is None or not len(edges.curb_geoms):
        return None
    return Circles(street_ends(*truck_lines(roads, edges)), np.asarray(edges.curb_geoms, dtype=object))


@dataclass(frozen=True)
class OnLot:
    """The turning circles one lot's street lines stand on, and the lines
    that may look onto one."""

    circles: tuple[Circle, ...] = ()
    faced: tuple[tuple[Line, tuple[float, float]], ...] = ()

    @classmethod
    def of(
        cls, held: Circles | None, streets: Sequence[Line], public: Sequence[Line], lot: BaseGeometry | None
    ) -> OnLot:
        """Those of ``held`` near ``streets``, the lot's every street line;
        ``public`` are the ones on a public road."""
        found = held.near(streets) if held is not None and lot is not None else ()
        if not found:
            return cls()
        return cls(found, tuple((x, n) for x in public if (n := outward(x, lot)) is not None))

    def round(
        self, base: Offset, tree: shapely.STRtree, geoms: Sequence[BaseGeometry], walks: Walks | None,
        start_ft: float = CURB_START_FT,
    ) -> Offset:
        """:func:`offset` on these circles; ``base`` itself where there are
        none."""
        return offset(base, self.circles, self.faced, tree, geoms, walks, start_ft=start_ft)


def offset(
    base: Offset,
    circles: Sequence[Circle],
    faced: Sequence[tuple[Line, tuple[float, float]]],
    centrelines: shapely.STRtree,
    geoms: Sequence[BaseGeometry],
    walks: Walks | None = None,
    *,
    start_ft: float = CURB_START_FT,
) -> Offset:
    """``base`` (:func:`flats.fit.fire.point_offset`) with the hose started
    ``start_ft`` in from the curb of a turning circle, on the points that
    look onto one.

    The hose keeps the way it had, straight from the lot line to the nearest
    truck road; only where the engine stands on it moves. That road's nearest
    point must lie in the circle and the engine must be able to stand on it
    (``walks``). A point ``base`` stands no engine off, past its 50 ft, is
    given one only on a public street line that faces the circle (``faced``:
    each line and its :func:`outward` normal), and never past
    :data:`REACH_FT`."""
    if not circles:
        return base

    def read(points: np.ndarray) -> np.ndarray:
        was = np.asarray(base(points), dtype=float)
        if not len(points):
            return was
        # Every road as near as the nearest: whether the engine stands there
        # is not the road file's order to say (FOLLOWUPS 595).
        at, idx = tied_roads(shapely.points(points), centrelines, geoms)
        out, was = was, was[at]
        pts = shapely.points(np.asarray(points, dtype=float)[at])
        lines = np.asarray(geoms, dtype=object)[idx]
        ways = shapely.get_coordinates(shapely.shortest_line(pts, lines)).reshape(-1, 2, 2)
        way = ways[:, 1] - ways[:, 0]
        gap = np.hypot(way[:, 0], way[:, 1])
        ok = gap <= REACH_FT
        if walks is not None:
            ok &= walks.stand[idx]
        beyond = ~np.isfinite(was)
        looks = np.zeros(len(pts), dtype=bool)
        for (x1, y1, x2, y2), (nx, ny) in faced:
            on = shapely.distance(pts, shapely.linestrings([(x1, y1), (x2, y2)])) <= _ON_LINE_FT
            looks |= on & (way[:, 0] * nx + way[:, 1] * ny >= FACED_COS * gap)
        ok &= ~beyond | looks
        got = was.copy()
        for c in circles:
            foot = np.hypot(ways[:, 1, 0] - c.x, ways[:, 1, 1] - c.y)
            into = _enters(ways[:, 0], way, gap, c, c.radius_ft - start_ft)
            use = ok & (foot <= c.radius_ft) & np.isfinite(into)
            got[use] = np.minimum(got[use], into[use])
        np.minimum.at(out, at, got)
        return out

    return read


def _enters(start: np.ndarray, way: np.ndarray, gap: np.ndarray, c: Circle, radius: float) -> np.ndarray:
    """How far along each way (``start`` plus ``way``, ``gap`` long) it comes
    within ``radius`` of the circle's middle; infinite where it never does."""
    out = np.full(len(start), math.inf)
    rel = start - np.array([c.x, c.y])
    far = np.hypot(rel[:, 0], rel[:, 1])
    out[far <= radius] = 0.0
    live = (far > radius) & (gap > 0)
    unit = np.zeros_like(way)
    unit[live] = way[live] / gap[live, None]
    b = (rel * unit).sum(axis=1)
    disc = b * b - (far * far - radius * radius)
    hit = live & (disc >= 0)
    at = -b[hit] - np.sqrt(disc[hit])
    out[hit] = np.where((at >= 0) & (at <= gap[hit]), at, math.inf)
    return out


__all__ = [
    "CLOSED_SHARE",
    "CODE_RADIUS_FT",
    "Circle",
    "Circles",
    "OnLot",
    "REACH_FT",
    "circle_at",
    "load",
    "offset",
    "outward",
    "street_ends",
]
