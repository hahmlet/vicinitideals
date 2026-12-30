"""A parking court ahead of a building line that runs the lot's full width
(FOLLOWUPS 322).

A code that keeps parking behind a building line, or out of a front yard it
draws "between side lot lines ... to the nearest point of the building", draws
one line across the whole lot. :func:`flats.fit.draw.court_between` reads it
over the stretch of each lot line the court faces, cut at that lot line's own
ends. A street line that is short (an L-shaped lot's arm) or bends (a
cul-de-sac bulb, drawn as chords) stops before the court does, so a court
standing off to one side of it, far nearer the street than the building, read
clear.

:func:`court_ahead` reads the street whole. It wants two measures to agree,
because each alone misreads a shape the other gets right:

* the straight distance to the street line. On an L-shaped lot a court level
  with the building can be nearer the end of a short street line than the
  building is;
* the distance out from the street, square to it, the line carried on past its
  ends. On a bend, one chord carried on cuts back across the lot.

It only ever adds a hold.
"""

from __future__ import annotations

import math
from collections.abc import Collection
from typing import Any

import shapely
from shapely.geometry import LineString

from flats.fit.frontage import street_chains
from flats.geom.edges import Edge, EdgeClass, LotEdges

#: Feet the court may stand past the front building line of a lot with one
#: street before it counts: an inch is not a failure, and the drawing rounds
#: both shapes to 0.1 ft.
AHEAD_TOL_FT = 0.2
#: A chord shorter than this has no direction worth measuring square to.
MIN_CHORD_FT = 1.0

Line = tuple[float, float, float, float]


def _line(edge: Edge) -> Line:
    return (edge.x1, edge.y1, edge.x2, edge.y2)


def front_lines(edges: LotEdges | None) -> tuple[Line, ...]:
    """The front lot lines of ``edges``, street by street.

    A rounded street corner is drawn as short chords, and one lying along the
    side street can carry the front's class. A building line drawn off that
    chord is the side street's, so a street counts as a front only where most
    of its length is front.
    """
    if edges is None:
        return ()
    lines: list[Line] = []
    for chain in street_chains(edges):
        front = [e for e in chain if e.cls is EdgeClass.front]
        if sum(e.length_ft for e in front) > sum(e.length_ft for e in chain) / 2:
            lines.extend(_line(e) for e in front)
    return tuple(lines)


def _out(shape: Any, line: Line, inward: Any) -> float:
    """How far ``shape`` stands out from ``line`` carried on both ways, on the
    side ``inward`` lies."""
    x1, y1, x2, y2 = line
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    if (inward.y - y1) * ux - (inward.x - x1) * uy < 0:
        ux, uy = -ux, -uy
    return min((y - y1) * ux - (x - x1) * uy for x, y in shape.exterior.coords)


def ahead_of_street(building: Any, court: Any, street: Collection[Line], tol: float) -> bool:
    """Whether ``court`` stands more than ``tol`` feet nearer ``street`` (the
    lines of one street) than ``building`` does, straight to it and square to
    it (module docstring)."""
    lines = [ln for ln in street if math.hypot(ln[2] - ln[0], ln[3] - ln[1]) >= MIN_CHORD_FT]
    if not lines:
        return False
    whole = shapely.union_all([LineString([ln[:2], ln[2:]]) for ln in lines])
    if court.distance(whole) >= building.distance(whole) - tol:
        return False
    inward = building.centroid
    return any(_out(court, ln, inward) < _out(building, ln, inward) - tol for ln in lines)


def court_ahead(
    building: Any,
    court: Any,
    lot_edges: Collection[LotEdges | None],
    lines: Collection[Line],
    tol: float,
    roads: Collection[Collection[Line]] = (),
) -> bool:
    """Whether ``court`` stands ahead of the building line of any street whose
    lines are among ``lines``, each street read whole. ``lot_edges`` are the
    plan's readings of the lot's own lines, which hold no line of ``roads``:
    the private roads beside it the street file misses, each read whole too
    (:mod:`flats.ingest.side_roads`)."""
    if any(ahead_of_street(building, court, road, tol) for road in roads):
        return True
    if not lines:
        return False
    wanted = set(lines)
    for edges in lot_edges:
        if edges is None:
            continue
        for chain in street_chains(edges):
            street = [_line(e) for e in chain if _line(e) in wanted]
            if street and ahead_of_street(building, court, street, tol):
                return True
    return False
