"""How far a fire hose walks from the street to the farthest wall (FOLLOWUPS 28).

OFC 2025 503.1.1 wants the fire apparatus road "within 150 feet of all
portions of the exterior wall of the first story of the building as measured
by an approved route around the exterior of the building". On a lot whose
street is the only such road, that is a distance from the street to the far
side of the building, walked: across the right-of-way, onto the lot over a
street lot line, and round the walls to the point farthest from it.

:func:`route_ft` measures it for one plan, and the number it returns is the
length of a route that EXISTS, never a shortcut no hose could take -- so it
is at least the shortest route, and a lot it clears is cleared. Everything
it leaves out can only lengthen it:

* the hose stays on the lot once it leaves the street (a neighbour's yard is
  nobody's approved route), entering only over a street lot line;
* it goes round the building, never through it, and reaches a wall point by
  way of a corner -- the wall facing the street, reached straight on, is
  never the farthest point, so nothing is lost there;
* the truck stands on the street's own pavement, and the hose is measured
  from :data:`CURB_START_FT` out from the near curb, never past the street's
  middle (Steph 2026-10-05, "stricter": a lane of parked cars between the
  truck and the curb; FOLLOWUPS 29). Where a curb line or a pavement width
  is published (:mod:`flats.geom.curbs`), the curb is where it says. Where
  none is, the street is taken as the narrowest a truck may use (OFC
  503.2.1, 20 ft; Steph 2026-10-05, "assume narrow"): its curb
  :data:`HALF_ROAD_FT` off the centreline, and the hose measured from the
  middle (:func:`hose_offsets`);
* the street lot line is walked at :data:`SOURCE_STEP_FT` points, and from the
  points of it nearest each building corner, not every point of it.

The shortest route is found on a visibility graph: the street points, the
lot's inward corners (:func:`_bends`; a route bends only at one) and the
building's, joined where the straight line between two of them stays on the
lot and off the building.
None where no route reaches the building at all -- an answer nobody measured,
which the screen holds out of GREEN rather than pass.
"""

from __future__ import annotations

import heapq
import math
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Sequence

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry

if TYPE_CHECKING:
    from flats.fit.fire_roads import Walks
    from flats.geom.curbs import StreetEdges

#: Half the narrowest fire apparatus road (OFC 503.2.1, 20 ft unobstructed).
HALF_ROAD_FT = 10.0
#: How far out from the near curb the hose is measured from: "Hose pull
#: measurements begin at a point in the street located 10 feet from the edge
#: of the curb" (Colton, Roseville, Riverside County and others; Steph
#: 2026-10-05 chose it over the curb itself, the stricter of the two).
CURB_START_FT = 10.0
#: The readings of where the hose starts: the one the screen holds
#: (``strict``), the hose measured from the curb itself (``curb``), which only
#: says whether a lot the strict reading fails would clear at the curb, and the
#: strict one from the nearer of two streets that meet at the lot (``nearer``),
#: which only says whether a lot the longer fails is proven RED
#: (:mod:`flats.ingest.tied_streets`). :func:`hose_offsets` gives the first two.
READINGS = ("strict", "curb", "nearer")
#: A street lot line point farther than this from every road a truck can use
#: is not on one: quadfit s4 calls a lot line a street's only within 50 ft of
#: its centreline (``street_threshold_ft``), and a line it called a street
#: for a road the truck may not take (an unnamed drive) is no place for the
#: hose to come on -- the straight line from it to some far road is not a
#: route anyone walks. Ours, not a code's or a ruling's: a lot line round a
#: turning circle stands farther out, and is read in
#: :mod:`flats.fit.turning_circle`.
MAX_GAP_FT = 50.0
#: RLIS STREETS TYPE codes a fire truck can stand on: highway, arterials,
#: collectors, local streets and NAMED private roads (1700, built to street
#: standard and signed off by the fire district with the subdivision); and
#: the same classes where a streetcar or MAX line runs in the street (5301
#: Grand, MLK, Broadway; 5401 Jefferson; 5451 NW 10th/11th, Moody; 5500;
#: 5501 SW 5th/6th, Yamhill, Morrison) -- streets cars and trucks drive.
#: Not freeways or ramps (11xx, x21-x23, x71), alleys (1600), unnamed drives
#: (1800), unimproved roads (2000: Leif Erikson Drive), 5402 (Tilikum
#: Crossing and Harbor Viaduct, transit only, beside two streets), forest
#: roads (9000), trails and unclassed lines -- a road left out can only send
#: the truck to a farther one.
TRUCK_TYPES: frozenset[int] = frozenset(
    {1200, 1300, 1400, 1450, 1500, 1550, 1560, 1700, 5301, 5401, 5451, 5500, 5501}
)
#: RLIS TYPE 2000 (unimproved, unmaintained access) is left out of
#: :data:`TRUCK_TYPES`, but Portland's PBOT pavement segments run beside
#: 287 of the 288 type-2000 streets a lot's fire route was lost to (2026-10-08:
#: 157th Ave, Alder St, 54th Ave -- paved streets, 22 to 66 ft wide); Leif
#: Erikson Drive is the one with no pavement. Such a line counts as a truck road where
#: recorded pavement :data:`TRUCK_MIN_WIDTH_FT` wide runs within
#: :data:`PAVED_REACH_FT` of at least :data:`PAVED_SHARE` of its length.
#: That record is a list of street segments, not of pavement: it keeps a width
#: for its gravel and impassable ones too, 1,113 of them, most beside a TYPE
#: 2000 line. They come in here with the rest, and
#: :mod:`flats.geom.street_surface` then says which are no pavement, so that no
#: truck is stood on one (:data:`flats.fit.fire_roads.GRAVEL`, FOLLOWUPS 540).
PAVED_IF_WIDE_TYPES: frozenset[int] = frozenset({2000})
#: The narrowest road a fire truck may use (the same 20 ft a street with no
#: recorded width is taken as).
TRUCK_MIN_WIDTH_FT = 20.0
PAVED_REACH_FT = 15.0
PAVED_SHARE = 0.5
#: How often the street lot line is sampled for where the hose comes on.
SOURCE_STEP_FT = 5.0
#: Slack on "stays on the lot": a lot line traced to the tenth of a foot, and a
#: building the fit may stand a cell past it (``Drawn.fits`` False).
ON_LOT_FT = 1.0
#: Two roads as near a street point as each other to this are tied: they meet
#: at the end the point looks to. Both are asked (:func:`hose_offsets`), so that
#: the order of the road file never says which one the truck is on (FOLLOWUPS
#: 595). No more than the rounding of a coordinate: a road truly farther is the
#: farther road.
TIED_FT = 0.01
#: How far inside the walls a line has to pass to be going THROUGH the
#: building rather than along it.
WALL_FT = 0.05
#: A lot traced with more corners than this is simplified first; a route's
#: length moves by less than the tolerance, and a few points of a hundred-
#: corner lot are not where a hose bends.
MAX_LOT_CORNERS = 120
SIMPLIFY_FT = 0.5


def street_offsets(
    points: np.ndarray,
    centrelines: shapely.STRtree | None,
    geoms: Sequence[BaseGeometry],
    max_gap_ft: float = MAX_GAP_FT,
) -> np.ndarray:
    """How far past each street lot line point the truck stands: the distance
    to the nearest centreline of a road it can use, less :data:`HALF_ROAD_FT`,
    never below zero; infinite past :data:`MAX_GAP_FT`. Zero for every point
    where no centreline is held -- the lot line itself, which is a SHORTER
    offset than the real one: callers that cannot supply centrelines get a
    measure that may clear a lot it should not, and only the tests do that.

    ``max_gap_ft`` is :data:`MAX_GAP_FT` for the code's reading; the
    wide-road reading (:func:`flats.ingest.quadfit._wide_road_read`), which
    stands the engine on the road a wide-road street line faces, asks
    farther."""
    if centrelines is None or not len(geoms) or not len(points):
        return np.zeros(len(points))
    pts = shapely.points(points)
    idx = centrelines.nearest(pts)
    gap = shapely.distance(pts, np.asarray(geoms, dtype=object)[idx])
    return np.where(gap > max_gap_ft, math.inf, np.maximum(gap - HALF_ROAD_FT, 0.0))


def tied_roads(
    pts: np.ndarray, centrelines: shapely.STRtree, geoms: Sequence[BaseGeometry]
) -> tuple[np.ndarray, np.ndarray]:
    """Each point with each road nearest it: ``(points, roads)``, a pair for
    every road within :data:`TIED_FT` of the nearest one, points in order."""
    first = centrelines.nearest(pts)
    gap = shapely.distance(pts, np.asarray(geoms, dtype=object)[first])
    at, road = centrelines.query(pts, predicate="dwithin", distance=gap + TIED_FT)
    order = np.lexsort((road, at))
    return at[order], road[order]


def load_truck_roads(
    path: Path, edges: "StreetEdges | None" = None
) -> tuple[shapely.STRtree, np.ndarray]:
    """quadfit s1's street centrelines a truck can stand on
    (:data:`TRUCK_TYPES`, and the paved :data:`PAVED_IF_WIDE_TYPES` where
    ``edges`` records the pavement), indexed: what :func:`street_offsets`
    reads."""
    geoms, _ = truck_lines(path, edges)
    return shapely.STRtree(geoms), geoms


def truck_lines(path: Path, edges: "StreetEdges | None" = None) -> tuple[np.ndarray, np.ndarray]:
    """The centrelines :func:`load_truck_roads` indexes, with each one's
    RLIS TYPE."""
    import pandas as pd

    frame = pd.read_parquet(path, columns=["type", "alley", "wkb"])
    kind = pd.to_numeric(frame["type"], errors="coerce")
    not_alley = ~frame["alley"].fillna(False).astype(bool)
    keep = kind.isin(TRUCK_TYPES) & not_alley
    geoms = shapely.from_wkb(frame.loc[keep, "wkb"].to_numpy())
    kinds = kind[keep].to_numpy(dtype=float)
    if edges is not None and len(edges.width_geoms):
        sel = kind.isin(PAVED_IF_WIDE_TYPES) & not_alley
        maybe = shapely.from_wkb(frame.loc[sel, "wkb"].to_numpy())
        ok = [i for i, g in enumerate(maybe) if _paved(g, edges)]
        if ok:
            geoms = np.concatenate([geoms, np.asarray([maybe[i] for i in ok], dtype=object)])
            kinds = np.concatenate([kinds, kind[sel].to_numpy(dtype=float)[ok]])
    return geoms, kinds


#: RLIS STREETS TYPE 1200: a state highway that is no freeway (McLoughlin
#: Blvd, Highway 213, Tualatin Valley Hwy). One of :data:`TRUCK_TYPES`: an
#: engine stands on one as on any other road (Steph 2026-11-19, of Highway
#: 213 beside Oregon City 32E16BB06000: "I'd say it's green"). Read apart
#: only to name it on the lots whose fire reading rests on one across a
#: wide right-of-way (:func:`flats.ingest.quadfit._wide_road_read`).
STATE_ROAD_TYPE = 1200


class TruckRoads(tuple):
    """The truck roads as :func:`point_offset` takes them -- (index,
    centrelines[, street edges[, walks]]) -- that also say which of them are
    state highways (``state_roads``: :func:`state_roads`, or None where
    nobody read the types)."""

    state_roads: "tuple[shapely.STRtree, np.ndarray] | None" = None


def state_roads(path: Path) -> tuple[shapely.STRtree, np.ndarray] | None:
    """quadfit s1's :data:`STATE_ROAD_TYPE` centrelines, indexed; None where
    the file holds none."""
    geoms, kinds = truck_lines(path)
    keep = np.asarray(geoms, dtype=object)[kinds == STATE_ROAD_TYPE]
    return (shapely.STRtree(keep), keep) if len(keep) else None


#: RLIS TYPE codes of the freeways and their ramps: no place to stand
#: (:data:`TRUCK_TYPES` leaves them out), but a road a truck drives, so a
#: street that runs onto one is no dead end there
#: (:func:`flats.fit.fire_roads.build`).
LINK_TYPES: frozenset[int] = frozenset(
    {1110, 1120, 1121, 1122, 1123, 1221, 1222, 1223, 1321, 1421, 1471, 1521}
)


def link_lines(path: Path) -> np.ndarray:
    """The :data:`LINK_TYPES` centrelines of quadfit s1's street file."""
    import pandas as pd

    frame = pd.read_parquet(path, columns=["type", "wkb"])
    kind = pd.to_numeric(frame["type"], errors="coerce")
    return shapely.from_wkb(frame.loc[kind.isin(LINK_TYPES), "wkb"].to_numpy())


def _paved(line: BaseGeometry, edges: "StreetEdges") -> bool:
    """Whether recorded pavement at least :data:`TRUCK_MIN_WIDTH_FT` wide runs
    beside half or more of ``line``."""
    if line.length <= 0:
        return False
    tree = edges._widths
    if tree is None:
        return False
    near = line.buffer(PAVED_REACH_FT)
    covered = 0.0
    for i in tree.query(near):
        if edges.width_ft[i] >= TRUCK_MIN_WIDTH_FT:
            covered = max(covered, near.intersection(edges.width_geoms[i]).length)
    return covered >= PAVED_SHARE * line.length


def _sources(lines: Sequence[tuple[float, float, float, float]]) -> np.ndarray:
    out: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in lines:
        n = max(1, math.ceil(math.hypot(x2 - x1, y2 - y1) / SOURCE_STEP_FT))
        out.extend((x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n) for k in range(n + 1))
    return np.asarray(out, dtype=float).reshape(-1, 2)


def _feet(lines: Sequence[tuple[float, float, float, float]], nodes: np.ndarray) -> np.ndarray:
    """The point of each street line nearest each node."""
    out: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in lines:
        dx, dy = x2 - x1, y2 - y1
        span = dx * dx + dy * dy
        for x, y in nodes:
            t = 0.0 if span == 0 else min(1.0, max(0.0, ((x - x1) * dx + (y - y1) * dy) / span))
            out.append((x1 + t * dx, y1 + t * dy))
    return np.asarray(out, dtype=float).reshape(-1, 2)


def _corners(geom: BaseGeometry) -> np.ndarray:
    polys = getattr(geom, "geoms", [geom])
    pts: list[tuple[float, float]] = []
    for p in polys:
        for ring in (p.exterior, *p.interiors):
            pts.extend(tuple(c[:2]) for c in list(ring.coords)[:-1])
    return np.asarray(pts, dtype=float).reshape(-1, 2)


def _bends(geom: BaseGeometry) -> np.ndarray:
    """The lot's corners a shortest route can bend at: the ones that point
    INTO the lot (an L's inside corner, the foot of a flag's pole), and every
    corner of a hole. A corner pointing out of the lot is never on a
    shortest route, so a rectangle lot adds none."""
    polys = getattr(geom, "geoms", [geom])
    pts: list[tuple[float, float]] = []
    for p in polys:
        ring = np.asarray(p.exterior.coords, dtype=float)[:-1, :2]
        if len(ring) >= 3:
            turn = 1.0 if shapely.is_ccw(p.exterior) else -1.0
            prev, nxt = np.roll(ring, 1, axis=0), np.roll(ring, -1, axis=0)
            a, b = ring - prev, nxt - ring
            cross = (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) * turn
            pts.extend(map(tuple, ring[cross < 0]))
        for hole in p.interiors:
            pts.extend(tuple(c[:2]) for c in list(hole.coords)[:-1])
    return np.asarray(pts, dtype=float).reshape(-1, 2)


def _lines(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return shapely.linestrings(np.stack([a, b], axis=1))


def _fresh(points: np.ndarray, start: int) -> np.ndarray:
    """Which of ``points[start:]`` are none of the points before them."""
    held = set(map(tuple, points[:start].tolist()))
    out = np.zeros(len(points) - start, dtype=bool)
    for i, point in enumerate(map(tuple, points[start:].tolist())):
        out[i] = point not in held
        held.add(point)
    return out


def _clear(a: np.ndarray, b: np.ndarray, on_lot: np.ndarray, inside: BaseGeometry) -> tuple[np.ndarray, np.ndarray]:
    """The pairs of ``on_lot`` whose straight line keeps out of the building."""
    ai, bi = np.nonzero(on_lot)
    if not len(ai):
        return ai, bi
    clear = ~shapely.intersects(_lines(a[ai], b[bi]), inside)
    return ai[clear], bi[clear]


class HoseGround:
    """What :func:`route_ft` reads of a lot and its street lines before any
    building stands on it: the ground a hose may lie on, the lot's inward
    corners, and which straight lines between those and the street points stay
    on the lot. One lot is measured for hundreds of plans, and a lot with
    many corners spent nearly all of its screen working these out again."""

    def __init__(self, lot: BaseGeometry, streets: Sequence[tuple[float, float, float, float]]) -> None:
        if len(_corners(lot)) > MAX_LOT_CORNERS:
            lot = lot.simplify(SIMPLIFY_FT, preserve_topology=True)
        self.bends = _bends(lot)
        self.sources = _sources(streets)
        self._free = lot.buffer(ON_LOT_FT)
        shapely.prepare(self._free)

    def on_lot(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        """Which of the straight lines from each of ``a`` to each of ``b``
        stay on the lot, ``(a, b)``."""
        ai, bi = np.repeat(np.arange(len(a)), len(b)), np.tile(np.arange(len(b)), len(a))
        return self._stays(a[ai], b[bi]).reshape(len(a), len(b))

    def _stays(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        return shapely.covers(self._free, _lines(a, b)) if len(a) else np.zeros(0, dtype=bool)

    @cached_property
    def from_street(self) -> np.ndarray:
        """Street points to the lot's corners, ``(sources, bends)``."""
        return self.on_lot(self.sources, self.bends)

    @cached_property
    def between(self) -> np.ndarray:
        """Corner to corner, once each way, ``(bends, bends)``."""
        out = np.zeros((len(self.bends), len(self.bends)), dtype=bool)
        ai, bi = np.triu_indices(len(self.bends), k=1)
        out[ai, bi] = self._stays(self.bends[ai], self.bends[bi])
        return out


def route_ft(
    building: BaseGeometry,
    lot: BaseGeometry,
    streets: Sequence[tuple[float, float, float, float]],
    offset: Callable[[np.ndarray], np.ndarray] | None = None,
    ground: HoseGround | None = None,
) -> float | None:
    """The length of a route from the street to the farthest point of the
    building's walls (module docstring), or None where no route reaches it.

    ``streets`` are the lot's street lot lines; ``offset`` maps an (n, 2)
    array of points on them to how far past each the truck stands
    (:func:`street_offsets`), zero where not given. ``ground`` is the
    :class:`HoseGround` of exactly this lot and these streets, where the
    caller holds it.
    """
    if building is None or building.is_empty or lot is None or lot.is_empty or not streets:
        return None
    if ground is None:
        ground = HoseGround(lot, streets)
    walls = np.asarray(building.exterior.coords, dtype=float)[:-1, :2]
    nodes = np.vstack([walls, ground.bends])
    k = len(walls)
    inside = building.buffer(-WALL_FT)
    shapely.prepare(inside)

    p = len(ground.sources)
    starts = np.vstack([ground.sources, _feet(streets, walls)])
    base = offset(starts) if offset is not None else np.zeros(len(starts))
    # Every street point to every node it sees. A point no truck stands off
    # starts no route, and one already asked starts no other.
    seen = np.zeros((len(starts), len(nodes)), dtype=bool)
    seen[:p, k:] = ground.from_street
    seen[:p, :k] = ground.on_lot(ground.sources, walls)
    feet = p + np.flatnonzero(_fresh(starts, p) & (base[p:] != math.inf))
    seen[feet] = ground.on_lot(starts[feet], nodes)
    si, ni = _clear(starts, nodes, seen, inside)
    reach = np.full(len(nodes), math.inf)
    if len(si):
        cost = base[si] + np.hypot(*(starts[si] - nodes[ni]).T)
        np.minimum.at(reach, ni, cost)
    # Node to node, once each way.
    linked = np.zeros((len(nodes), len(nodes)), dtype=bool)
    linked[k:, k:] = ground.between
    linked[:k] = np.triu(ground.on_lot(walls, nodes), 1)
    adj: list[list[tuple[int, float]]] = [[] for _ in nodes]
    for a, b in zip(*_clear(nodes, nodes, linked, inside)):
        d = float(math.hypot(*(nodes[a] - nodes[b])))
        adj[a].append((b, d))
        adj[b].append((a, d))
    heap = [(float(d), i) for i, d in enumerate(reach) if math.isfinite(d)]
    heapq.heapify(heap)
    done = np.zeros(len(nodes), dtype=bool)
    while heap:
        d, i = heapq.heappop(heap)
        if done[i]:
            continue
        done[i] = True
        for j, w in adj[i]:
            if d + w < reach[j]:
                reach[j] = d + w
                heapq.heappush(heap, (reach[j], j))
    corner = reach[:k]
    if not np.isfinite(corner).any():
        return None
    # Round the walls: the farthest point of each wall, reached from
    # whichever of its two corners is nearer by the route.
    far = 0.0
    for i in range(k):
        g1, g2 = corner[i], corner[(i + 1) % k]
        side = float(math.hypot(*(walls[(i + 1) % k] - walls[i])))
        if not (math.isfinite(g1) or math.isfinite(g2)):
            return None
        if abs(g1 - g2) <= side:
            far = max(far, (g1 + g2 + side) / 2.0)
        else:
            far = max(far, min(g1, g2) + side)
    return far


def hose_offsets(
    points: np.ndarray,
    centrelines: shapely.STRtree | None,
    geoms: Sequence[BaseGeometry],
    edges: StreetEdges | None = None,
    walks: Walks | None = None,
    max_gap_ft: float = MAX_GAP_FT,
) -> tuple[np.ndarray, np.ndarray]:
    """How far past each street lot line point the hose starts, read two
    ways: (strict, curb).

    Strict: :data:`CURB_START_FT` out from the near curb, capped at the
    street's middle (the centreline); curb: at the near curb. Where
    ``edges`` place no curb (or there are no ``edges``), the street is the
    narrowest a truck may use (Steph 2026-10-05, "assume narrow" until a
    width is measured): its curb :data:`HALF_ROAD_FT` off the centreline,
    where :func:`street_offsets` stands the truck, so the strict start is
    the middle. A curb placed by a width alone never puts the strict start
    nearer the lot than that curb (:mod:`flats.geom.curbs`). Infinite past
    :data:`MAX_GAP_FT`, zero where no centreline is held, as
    :func:`street_offsets`.

    ``walks`` (:func:`flats.fit.fire_roads.load`) says, for each of
    ``geoms``, whether a truck can stand on it at all (FOLLOWUPS 168: a
    street under 20 ft between its lots, a dead end past 150 ft with no room
    to turn). Where the nearest is one it cannot, both readings are the walk
    from the point to that centreline and along it to where a truck can
    stand (:func:`_walked`); infinite where none can.

    Where a point is as near one road as another (:func:`tied_roads`: two
    that meet at a junction) each is read, and the ones a truck can stand on
    speak before those it cannot. What is left, two both open to it or two
    neither is, is read the longer: nothing here says which the hose has. A
    recorded width says how far a road's paving runs to its sides, not past
    its end, so at a tie it is not read for a point off the end of its road;
    nor is a curb drawn there where one of the tied roads is one the truck
    cannot stand on, which may be that road's own edge (gravel past the end of
    the paving, Portland 1S2E12BD  -06801). The truck then stands at the end's
    middle.
    """
    strict, curb, _ = _starts(points, centrelines, geoms, edges, walks, max_gap_ft)
    return strict, curb


def _starts(
    points: np.ndarray,
    centrelines: shapely.STRtree | None,
    geoms: Sequence[BaseGeometry],
    edges: StreetEdges | None = None,
    walks: Walks | None = None,
    max_gap_ft: float = MAX_GAP_FT,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """:data:`READINGS`: :func:`hose_offsets`, and the strict reading from the
    nearer road where two the truck can use tie. There each road is read as it
    is where it stands alone, its recorded width with it, but for the tie with
    one the truck cannot use."""
    old = street_offsets(points, centrelines, geoms, max_gap_ft)
    if centrelines is None or not len(geoms) or not len(points):
        return old, old.copy(), old.copy()
    from flats.geom.curbs import PARALLEL_DEG, Source, off_square

    at, idx = tied_roads(shapely.points(points), centrelines, geoms)
    points, old = np.asarray(points, dtype=float)[at], old[at]
    pts = shapely.points(points)
    lines = np.asarray(geoms, dtype=object)[idx]
    feet = shapely.get_coordinates(shapely.shortest_line(pts, lines)).reshape(-1, 2, 2)[:, 1]
    gap = shapely.distance(pts, lines)
    if edges is None:
        src = lone = np.full(len(points), Source.none, dtype=np.int8)
        near = lone_near = old
    else:
        near, src = edges.near(points, feet, lines)
        lone = src
        tied = np.bincount(at)[at] > 1
        if tied.any():
            past = np.zeros(len(at), dtype=bool)
            past[tied] = off_square(points[tied], feet[tied], lines[tied]) > PARALLEL_DEG
            shut = np.zeros(len(at), dtype=bool)
            if walks is not None:
                shut = np.bincount(at, weights=~np.asarray(walks.stand)[idx])[at] > 0
            lone = np.where(past & shut, np.int8(Source.none), src)
            src = np.where(past & (shut | (src == Source.width)), np.int8(Source.none), src)
        lone_near = np.where(lone == Source.none, old, near)
        near = np.where(src == Source.none, old, near)

    def out_from(curb_at: np.ndarray, by: np.ndarray) -> np.ndarray:
        start = np.minimum(curb_at + CURB_START_FT, gap)
        return np.where(by == Source.width, np.maximum(start, old), start)

    strict, nearer = out_from(near, src), out_from(lone_near, lone)
    curb = np.minimum(near, gap)
    far = ~np.isfinite(old)
    strict, curb, nearer = (np.where(far, math.inf, x) for x in (strict, curb, nearer))
    if walks is not None:
        off = ~walks.stand[idx]
        if off.any():
            walked = np.where(far[off], math.inf, _walked(pts[off], lines[off], gap[off], walks, idx[off]))
            strict[off] = walked
            curb[off] = walked
            nearer[off] = walked
    stands = np.ones(len(idx), dtype=bool) if walks is None else np.asarray(walks.stand)[idx]
    longest = _of_tied(at, stands, strict)
    return longest, _of_tied(at, stands, curb), np.minimum(longest, -_of_tied(at, stands, -nearer))


def _of_tied(at: np.ndarray, stands: np.ndarray, start: np.ndarray) -> np.ndarray:
    """One start for each point off its tied roads' (``at``: the point of
    each): the longest of those the truck stands on, or of all where it
    stands on none."""
    n = int(at[-1]) + 1
    open_ = np.zeros(n, dtype=bool)
    np.logical_or.at(open_, at, stands)
    asked = stands | ~open_[at]
    out = np.full(n, -math.inf)
    np.maximum.at(out, at[asked], start[asked])
    return out


def _walked(
    pts: np.ndarray, lines: np.ndarray, gap: np.ndarray, walks: Walks, idx: np.ndarray
) -> np.ndarray:
    """The hose from each point across to its centreline (``gap``) and
    along it, whichever way is shorter, to where a truck stands."""
    along = shapely.line_locate_point(lines, pts)
    length = shapely.length(lines)
    return gap + np.minimum(along + walks.walk0[idx], (length - along) + walks.walk1[idx])


def point_offset(
    centrelines: shapely.STRtree | None,
    geoms: Sequence[BaseGeometry],
    edges: StreetEdges | None = None,
    walks: Walks | None = None,
    *,
    reading: str = "strict",
    max_gap_ft: float = MAX_GAP_FT,
) -> Callable[[np.ndarray], np.ndarray]:
    """:func:`hose_offsets` bound to one street index, as :func:`route_ft`
    takes it: the ``reading`` of :data:`READINGS` asked for."""
    if reading not in READINGS:
        raise ValueError(f"reading must be one of {READINGS}, not {reading!r}")
    pick = READINGS.index(reading)
    return lambda pts: _starts(pts, centrelines, geoms, edges, walks, max_gap_ft)[pick]


def starts_differ(
    lines: Sequence[tuple[float, float, float, float]],
    one: Callable[[np.ndarray], np.ndarray],
    other: Callable[[np.ndarray], np.ndarray],
) -> bool:
    """Whether two readings start the hose differently anywhere on ``lines``."""
    pts = _sources(lines)
    a, b = one(pts), other(pts)
    return bool((np.isfinite(b) & (a - np.where(np.isfinite(b), b, 0.0) > TIED_FT)).any())


def reachable(
    lines: Sequence[tuple[float, float, float, float]],
    offset: Callable[[np.ndarray], np.ndarray] | None = None,
    within: float | None = None,
) -> tuple[tuple[float, float, float, float], ...]:
    """The street lines a truck can come in over: those with a point the
    truck can stand off (a finite offset; no more than ``within`` where it
    is given -- a hose that starts past the limit serves nothing). Every
    line where no offset is given."""
    if offset is None:
        return tuple(lines)
    cap = math.inf if within is None else within
    return tuple(
        line for line in lines
        if (lambda o: (np.isfinite(o) & (o <= cap)).any())(offset(_sources([line])))
    )


__all__ = [
    "CURB_START_FT",
    "HALF_ROAD_FT",
    "HoseGround",
    "MAX_GAP_FT",
    "READINGS",
    "PAVED_IF_WIDE_TYPES",
    "STATE_ROAD_TYPE",
    "TRUCK_TYPES",
    "TruckRoads",
    "LINK_TYPES",
    "hose_offsets",
    "link_lines",
    "load_truck_roads",
    "point_offset",
    "reachable",
    "starts_differ",
    "route_ft",
    "state_roads",
    "street_offsets",
    "tied_roads",
    "truck_lines",
]
