"""The yard a row of buildings owes at each end of a street line, where the
zone draws its yards by compass direction (FOLLOWUPS 399).

:func:`flats.score.screen._pods_to_fill` counts how many buildings would fill
a street "inside the two end yards". A zone that answers its side yard with
Clackamas ZDO 1005.02(L) states the side EQUAL TO the north separation, the
number a reader that knows no bearing must take, and the count took it at both
ends: 34.6 ft off the south end of a street too, where 1005.02(L) owes nothing
("The minimum distance on a north-south axis between any building and a site
area line north of said building", ``or/clackamas/_unincorporated/1005/
1005.02.txt#L126``). The envelope never did (:mod:`flats.geom.bearing`). Here
each end takes the yard of the lot line it meets: its class's, and what that
line owes by the way it faces.

A rough count stays a rough count: the lines read are the ones a building at
the minimum front setback stands beside, and what they answer only ever holds
a lot YELLOW where one building was short (Steph 2026-10-21,
``2026-10-21-wide-lot-frontage-more-pods``), never GREEN.
"""

from __future__ import annotations

import math
from collections.abc import Iterator

from flats.fit.frontage import street_chains
from flats.geom.edges import Edge, EdgeClass, LotEdges
from flats.geom.envelope import Setbacks

#: A lot line running this near the way the street does bounds no end of it.
ALONG_DEG = 30.0


def end_yards(
    edges: LotEdges | None, setbacks: Setbacks | None, deep_ft: float
) -> tuple[tuple[float, float] | None, ...]:
    """What each of the lot's streets (:func:`flats.fit.frontage.street_chains`,
    in its order) loses at its two ends, in feet along the street; None for a
    street one end of which no line here bounds. Empty where the zone draws no
    yard by direction: every other zone's end yards are its side yards.

    ``deep_ft`` is the depth of the building counted: the lot lines beside it
    are the ones within the front setback and that depth of the street."""
    if edges is None or setbacks is None or not setbacks.by_bearing:
        return ()
    ring = edges.edges
    at = {id(e): i for i, e in enumerate(ring)}
    turn = _turn(ring)
    out: list[tuple[float, float] | None] = []
    for chain in street_chains(edges):
        first, last = at[id(chain[0])], at[id(chain[-1])]
        reach = setbacks.for_edge(chain[0]) + deep_ft
        a = _end(ring, first, -1, reach, setbacks, turn)
        b = _end(ring, last, 1, reach, setbacks, turn)
        out.append(None if a is None or b is None else (a, b))
    return tuple(out)


def _turn(ring: tuple[Edge, ...]) -> float:
    """1.0 where the ring runs counter-clockwise, -1.0 where clockwise."""
    area = sum((e.x1 - ring[0].x1) * (e.y2 - ring[0].y1) - (e.x2 - ring[0].x1) * (e.y1 - ring[0].y1) for e in ring)
    return 1.0 if area > 0 else -1.0


def _beside(ring: tuple[Edge, ...], start: int, step: int, reach: float) -> Iterator[Edge]:
    """The lot lines round the corner from ``ring[start]``, out to ``reach``."""
    gone = 0.0
    for n in range(1, len(ring)):
        e = ring[(start + step * n) % len(ring)]
        yield e
        gone += e.length_ft
        if gone >= reach:
            return


def _end(
    ring: tuple[Edge, ...], start: int, step: int, reach: float, setbacks: Setbacks, turn: float
) -> float | None:
    street = ring[start]
    ux, uy = (street.x2 - street.x1) * step, (street.y2 - street.y1) * step
    long = math.hypot(ux, uy)
    if long <= 0:
        return None
    lost = [
        _owed(e, setbacks, turn) / across
        for e in _beside(ring, start, step, reach)
        if (across := _across(e, ux / long, uy / long, turn)) > math.sin(math.radians(ALONG_DEG))
    ]
    return max(lost) if lost else None


def _outward(e: Edge, turn: float) -> tuple[float, float]:
    """The way ``e`` faces, off the lot, as a unit vector."""
    long = math.hypot(e.x2 - e.x1, e.y2 - e.y1) or 1.0
    return turn * (e.y2 - e.y1) / long, -turn * (e.x2 - e.x1) / long


def _across(e: Edge, ux: float, uy: float, turn: float) -> float:
    """How squarely ``e`` closes off the street's own direction, 1.0 square."""
    mx, my = _outward(e, turn)
    return mx * ux + my * uy


def _owed(e: Edge, setbacks: Setbacks, turn: float) -> float:
    """The distance a building keeps off ``e``, square to it: its class's yard,
    or what it owes north and east or west (:func:`flats.geom.bearing.
    bearing_cut`, on both norths, with a public road's relief)."""
    mx, my = _outward(e, turn)
    road = e.public_road and e.cls in (EdgeClass.front, EdgeClass.street_side)
    north = max(0.0, setbacks.north_ft - setbacks.north_street_credit_ft) if road else setbacks.north_ft
    sideways = 0.0 if road else setbacks.east_west_ft
    owed = [setbacks.for_edge(e)]
    for az in {0.0, setbacks.true_north_deg or 0.0}:
        r = math.radians(az)
        owed.append(north * max(0.0, mx * math.sin(r) + my * math.cos(r)))
        owed.append(sideways * abs(mx * math.cos(r) - my * math.sin(r)))
    return max(owed)


__all__ = ["end_yards"]
