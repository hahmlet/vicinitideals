"""A driveway's distance from the corner of its own block, read off the
block's lots (FOLLOWUPS 616).

Portland spaces a driveway from "the corner of a lot where two streets
intersect" (TRN-10.40 D.1), and Table 1 gives one distance for a subject
street whatever street crosses it. The check in
:mod:`flats.geom.driveway_spacing` stands that corner off the centrelines: a
station where two of them meet and half the crossing street's width. Where the
streets bend, knuckle or end, no centreline runs beside the whole frontage and
no station can be placed, so the lot stayed unread though its corners are drawn
in plain sight: the block's own outline turns there.

:func:`needs` follows that outline from both ends of a frontage. The private
lots about it are joined into the block they make, and every place its line
turns OUTWARD (the block coming to a point between two streets) within the
distance asked is a corner the drive is spaced from, a rounded one from both
ends of its curve ("must not be placed within the curve"). The outside of a
bend turns inward and is no corner: the lot faces the bend as a lot faces the
top of a "T" (rulings.yaml 2026-12-09-pdx-t-across-let-through). Everything
that breaks the block's line makes a corner of itself -- a lane, a walk, a lot
set back -- so a doubt only ever adds one.

It refuses (None) where a drawn street or private road runs into the block's
own ground near the frontage (a lot drawn over a road, a road on private
ground): the outline does not show that corner.

:func:`joint_ranks` reads the class of a frontage where streets join end to end
under two names or round a bend: where every one of them reads the same, that
is its class whichever the frontage is on, and where they differ a lot with no
other street takes the one that asks the larger distance.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from flats.geom.driveway_spacing import Fabric
    from flats.geom.durham_apron import StreetNetwork
    from flats.geom.street_class import ClassMap

#: None of these is a code figure.
#: The outline turning outward this much is a corner,
CORNER_DEG = 20.0
#: taken over this length of it: a rounded corner's whole curve.
CURVE_FT = 45.0
#: Lots parted by less than this are drafted as one block.
SEAM_FT = 0.25
#: The outline's drafting wiggle.
SMOOTH_FT = 0.5
#: A frontage's points lie on the outline within this.
ON_LINE_FT = 1.5
#: A centreline this deep in the block's ground is a road drawn over it.
DEEP_FT = 6.0
#: No lot line further than this from every centreline is read by
#: :func:`joint_ranks`: the reach every other reading takes a street from
#: (:data:`flats.geom.corridor.FRONT_REACH_FT`). A 60 ft street's square bend
#: puts its outside corner 42 ft off; a centreline drawn round the bend, 48
#: (1S2E04DB  -00400 SE Mill St, 1N2E35AB  -06800 NE 135th Ave).
JOINT_REACH_FT = 60.0


@dataclasses.dataclass(frozen=True)
class BlockCorner:
    """An entry's ``block_corner``: the code measures from the corner of the
    lot or block (``quote`` prints ``words``), one figure for a frontage's
    class whatever street crosses it."""

    cite: str
    quote: str
    words: str
    ruling: str


def _outline(front: Any, fabric: Fabric, reach: float) -> Any | None:
    """The block's outline ring the frontage lies on, its ground on the left;
    and the block."""
    from shapely.geometry.polygon import orient
    from shapely.ops import unary_union

    near = [fabric.polys[int(i)] for i in fabric.tree.query(front, predicate="dwithin", distance=reach)]
    if not near:
        return None
    joined = unary_union([p.buffer(SEAM_FT, join_style="mitre") for p in near]).buffer(-SEAM_FT, join_style="mitre")
    best: tuple[float, Any, Any] | None = None
    middle = front.interpolate(0.5, normalized=True)
    for part in getattr(joined, "geoms", [joined]):
        if part.geom_type != "Polygon":
            continue
        part = orient(part.simplify(SMOOTH_FT))
        for ring in (part.exterior, *part.interiors):
            off = float(ring.distance(middle))
            if best is None or off < best[0]:
                best = (off, ring, part)
    if best is None or best[0] > ON_LINE_FT:
        return None
    return best[1], best[2]


def _corners(ring: Any, lo: float, hi: float) -> list[tuple[float, float]]:
    """``(from, to)`` along ``ring`` (its ground on the left) of every outward
    turn between ``lo`` and ``hi``, which may run past the ring's ends."""
    pts = list(ring.coords)[:-1]
    n, total = len(pts), float(ring.length)
    at, turn, run = [], [], 0.0
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        turned = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]))
        at.append(run)
        turn.append((turned + 180.0) % 360.0 - 180.0)
        run += math.dist(b, c)
    laps = range(math.floor(lo / total) - 1, math.ceil(hi / total) + 2)
    every = sorted((a + lap * total, t) for lap in laps for a, t in zip(at, turn))
    every = [(a, t) for a, t in every if lo <= a <= hi]
    out: list[tuple[float, float]] = []
    for i, (start, _) in enumerate(every):
        turned = 0.0
        for stop, t in every[i:]:
            if stop - start > CURVE_FT:
                break
            turned += t
            if turned >= CORNER_DEG:
                out.append((start, stop))
    return out


def needs(
    chain: Sequence[Any], figure_ft: float, network: StreetNetwork | None, fabric: Fabric | None
) -> list[tuple[float, float]] | None:
    """``(station along the frontage, feet)`` for each corner of the block a
    drive on ``chain`` keeps ``figure_ft`` from, both ends of a rounded one;
    None where the outline does not settle it (see the module)."""
    from shapely.geometry import LineString, Point

    if network is None or network.tree is None or fabric is None or not chain:
        return None
    if any(math.dist((a.x2, a.y2), (b.x1, b.y1)) > SMOOTH_FT for a, b in zip(chain, chain[1:])):
        return None
    front = LineString([(chain[0].x1, chain[0].y1), *((e.x2, e.y2) for e in chain)])
    walk = figure_ft + CURVE_FT
    got = _outline(front, fabric, 2.0 * walk)
    if got is None:
        return None
    ring, block = got
    if any(ring.distance(Point(p)) > ON_LINE_FT for p in front.coords):
        return None
    deep = block.buffer(-DEEP_FT)
    for i in network.tree.query(front, predicate="dwithin", distance=walk):
        inside = network.geoms[int(i)].intersection(deep)
        if not inside.is_empty and float(inside.distance(front)) <= walk:
            return None
    total, length = float(ring.length), float(front.length)
    a, b = float(ring.project(Point(front.coords[0]))), float(ring.project(Point(front.coords[-1])))
    middle = float(ring.project(front.interpolate(0.5, normalized=True)))
    ahead = (b - a) % total
    onward = (middle - a) % total <= ahead
    start, span = (a, ahead) if onward else (b, (a - b) % total)
    if abs(span - length) > max(2.0 * ON_LINE_FT, 0.02 * length):
        return None
    out: list[tuple[float, float]] = []
    for lo, hi in _corners(ring, start - walk, start + span + walk):
        for at in (lo, hi):
            along = at - start if onward else start + span - at
            out.append((along, figure_ft))
    return sorted(set(out))


def joint_ranks(chain: Sequence[Any], cmap: ClassMap | None) -> frozenset[int]:
    """The class ranks the streets about a frontage read, where streets join
    end to end beside it; empty on any doubt. One rank is the frontage's
    class; of several it is one, not said which.

    :func:`flats.geom.one_class_around.rank_around` with the part-frontage
    refusal lifted, for a frontage whose spacing is read off the block's own
    outline: every street within its reach is a public surface street with a
    class, none of them stops short there (a lot line past a street's end is
    not beside it), and no point of the frontage is further than
    :data:`JOINT_REACH_FT` from one."""
    from shapely.geometry import LineString, Point

    from flats.geom.corridor import _along
    from flats.geom.one_class_around import AROUND_FT, SURFACE_TYPES, _points_on
    from flats.geom.street_class import COINCIDE_FT, RLIS_LOCAL, _osm_agrees

    if cmap is None or cmap.by_name or not cmap.types or not chain:
        return frozenset()
    front = LineString([(chain[0].x1, chain[0].y1), *((e.x2, e.y2) for e in chain)])
    streets = cmap.streets.near(front, AROUND_FT)
    if not streets or any(cmap.types[s] not in SURFACE_TYPES for s in streets):
        return frozenset()
    typed = [i for i in cmap.lines.near(front, AROUND_FT) if not (cmap.untyped and cmap.untyped[i])]
    ranks = {cmap.ranks[i] for i in typed}
    for s in streets:
        line = cmap.streets.lines[s]
        for p in _points_on(line, front):
            if any(cmap.lines.lines[i].distance(p) <= COINCIDE_FT for i in typed):
                continue
            if cmap.unlisted is None or cmap.types[s] not in RLIS_LOCAL:
                return frozenset()
            if cmap.unlisted_osm and not _osm_agrees([p], _along(line, p), [s], cmap):
                return frozenset()
            ranks.add(cmap.unlisted)
        for end in (line.coords[0], line.coords[-1]):
            tip = Point(end)
            if tip.distance(front) <= AROUND_FT and not any(
                o != s and cmap.streets.lines[o].distance(tip) <= 1.0 for o in cmap.streets.near(tip, 5.0)
            ):
                return frozenset()
    if not ranks or None in ranks:
        return frozenset()
    steps = max(1, int(front.length // 5.0))
    for k in range(steps + 1):
        p = front.interpolate(k / steps, normalized=True)
        if min(cmap.streets.lines[s].distance(p) for s in streets) > JOINT_REACH_FT:
            return frozenset()
    return frozenset(ranks)


__all__ = ["BlockCorner", "joint_ranks", "needs"]
