"""Clear-vision areas at street corners and at the drive (FOLLOWUPS 161).

A city keeps a triangle at a street corner clear of anything tall, and in
most of the region that bars a building (the jurisdiction YAML's
``clear_vision`` block, :class:`flats.rules.model.SightRule`, says which).
This module draws the areas; the bridge carves the corner's out of the
buildable envelope before the fit (:func:`flats.ingest.quadfit.screen_lot`)
and checks the drive's against the drawn building afterwards.

Two areas are drawn per corner (:class:`SightAreas`):

* ``high`` -- the largest the rule may be: the street lines AS the lot
  lines (the curb at the lot line, rulings.yaml
  2026-11-09-curb-position-middle-way), the largest figure the rule offers,
  both readings of an asymmetric or sight-distance rule. A fit outside it is
  clear.
* ``low`` -- what the rule surely keeps: the smallest figure, the reading
  every orientation shares, and, where the code measures from a curb or a
  pavement edge the maps do not hold, the curb a generous
  :data:`GENEROUS_CURB_OFFSET_FT` out from the lot line. A fit inside it
  does not stand: RED is earned only there. Unsettled rules
  (rulings.yaml 2026-11-09-sight-triangle-corner-check) keep nothing for
  sure: ``low`` is empty and the lot is never RED on it.

A fit in between is YELLOW with the area's reason -- except where the code
leaves the area's size to the city engineer and a ruling makes that GREEN
with a flag (``SightRule.engineer_set``; Oregon City, Hillsboro, Steph
2026-11-14): there the fit in between is GREEN with SIGHT-CORNER-ENGINEER.

Where a street meets an ALLEY (an alley lot line, :attr:`flats.geom.edges.
Edge.alley`) the corner is drawn too (:func:`alley_corners`), at the code's
alley figure where read (``SightRule.alley``), else at the street corner's
largest. It joins ``high`` only: where an alley's paving runs is not mapped,
so a building there is held YELLOW (``SIGHT_CORNER_ALLEY``), never RED.

A figure that turns on the streets' class (Tigard: 35 ft at an arterial, 30
otherwise) is chosen per corner from the ranks the lot lines carry
(``SightRule.class_map``); an unranked street leaves both figures as options.

Coordinates are the lot polygon's, in feet. The corners are where two of
the lot's streets (:func:`flats.fit.frontage.street_chains`, which merges a
rounded corner's chords into the streets they join) meet: the straight
lines near the corner are extended to their meeting point, which on a
rounded corner lies off the lot, as every code here measures it.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, replace
from typing import Any, Sequence

import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from flats.fit.frontage import faces_left, street_chains
from flats.geom.edges import Edge, EdgeClass, LotEdges

#: The curb's distance out from the lot line for the RED test where a code
#: measures from the curb or pavement edge (rulings.yaml
#: 2026-11-09-curb-position-middle-way: "red only if blocked even at a
#: generous offset"). A judgement, not a code figure: one figure for every
#: street, since no lot line here carries its street's type. Portland's
#: PBOT curb layer (data/flats/sources/2026-11-09-curb, 62.7% of GREENs)
#: puts the ordinary local street's curb 10-12 ft off the line (a 5-6 ft
#: sidewalk and a 4-6 ft planting strip); 15 ft is past that on every
#: local street and short of an arterial's, so a lot RED at 15 ft is
#: blocked wherever an ordinary curb stands.
GENEROUS_CURB_OFFSET_FT = 15.0
#: Where a sight line runs in the street: half a travel lane (an 11-12 ft
#: lane) out from the curb, the driver's eye and the oncoming car both.
WEDGE_LANE_HALF_FT = 6.0
#: The two street lines meet at a corner only between these angles: the
#: corner test's own floor (:data:`flats.geom.corner.CORNER_MIN_DEG`, 45)
#: less a margin for a skewed intersection.
CORNER_TURN_MIN_DEG = 40.0
#: The straight line near a corner: the first edge from the corner at least
#: this long (a rounded corner's chords are shorter), else the longest.
STRAIGHT_MIN_FT = 15.0
#: Two chain ends this close are one corner.
_MEET_TOL_FT = 1.0
#: Less than this of a building inside an area is a drawing's rounding.
OVERLAP_SQFT = 1.0


@dataclass(frozen=True)
class StreetLine:
    """One street's lot line near a corner: a point on it, the unit
    direction along it away from the corner, and the unit normal into the
    lot."""

    px: float
    py: float
    ux: float
    uy: float
    nx: float
    ny: float


@dataclass(frozen=True)
class Corner:
    a: StreetLine
    b: StreetLine
    #: Each street's TSP rank (:attr:`flats.geom.edges.Edge.street_rank`, the
    #: highest along it); None where any of its lines is unranked.
    ranks: tuple[int | None, int | None] = (None, None)
    #: Street ``b`` is an alley (:func:`alley_corners`).
    alley: bool = False
    #: Each street's measured right-of-way width (:func:`_chain_width`);
    #: None where any of its long lines is unmeasured.
    widths: tuple[float | None, float | None] = (None, None)


@dataclass(frozen=True)
class SightAreas:
    """The corner clear-vision areas on one lot (module docstring)."""

    low: BaseGeometry
    high: BaseGeometry
    #: :data:`flats.score.screen.SIGHT_CORNER_CURB` or ``..._UNSETTLED``:
    #: why a fit between the two is held YELLOW; ``..._ENGINEER``: the city
    #: engineer sizes the area, and a fit between is GREEN with a flag.
    reason: str
    cite: str

    @property
    def doubt(self) -> BaseGeometry:
        return self.high.difference(self.low)


def _inward(lot: BaseGeometry, e: Edge) -> tuple[float, float]:
    """The unit normal of street line ``e`` into the lot
    (:func:`flats.fit.frontage.faces_left`). Both sides of the line are read:
    where the lot bulges past a curved street's line, both are lot, and the
    left side alone laid a drive's area out in the street, clear of every
    building, and stood a corner's curb on the lot (FOLLOWUPS 346)."""
    n = math.hypot(e.x2 - e.x1, e.y2 - e.y1) or 1.0
    ux, uy = (e.x2 - e.x1) / n, (e.y2 - e.y1) / n
    x0, y0, x1, y1 = lot.bounds
    left = faces_left(lot, e, ux, uy, math.hypot(x1 - x0, y1 - y0))
    return (-uy, ux) if left else (uy, -ux)


def _line_at(lot: BaseGeometry, chain: Sequence[Edge], corner_end: str) -> StreetLine:
    """The straight street line near the chain's ``corner_end`` (``start``
    or ``end`` of the chain), pointing away from the corner."""
    order = list(chain) if corner_end == "start" else list(reversed(chain))
    pick = next((e for e in order if e.length_ft >= STRAIGHT_MIN_FT), None)
    if pick is None:
        pick = max(order, key=lambda e: e.length_ft)
    # Away from the corner: in ring order when the corner is the chain's start.
    if corner_end == "start":
        x0, y0, x1, y1 = pick.x1, pick.y1, pick.x2, pick.y2
    else:
        x0, y0, x1, y1 = pick.x2, pick.y2, pick.x1, pick.y1
    n = math.hypot(x1 - x0, y1 - y0) or 1.0
    nx, ny = _inward(lot, pick)
    return StreetLine(x0, y0, (x1 - x0) / n, (y1 - y0) / n, nx, ny)


def _chain_rank(chain: Sequence[Edge]) -> int | None:
    ranks = [e.street_rank for e in chain]
    if not ranks or any(r is None for r in ranks):
        return None
    return max(r for r in ranks if r is not None)


def _chain_width(chain: Sequence[Edge]) -> float | None:
    """A street's right-of-way width beside the lot (FOLLOWUPS 239): the
    narrowest :func:`flats.geom.row_width.full_width_ft` over its lines at
    least :data:`flats.geom.row_width.MIN_EDGE_FT` long (a rounded corner's
    chords are left out); None where any of them is unmeasured, or none is
    that long."""
    from flats.geom.row_width import MIN_EDGE_FT, full_width_ft

    widths = [full_width_ft(e.half_width_ft, e.row_gap_ft) for e in chain if e.length_ft >= MIN_EDGE_FT]
    if not widths or any(w is None for w in widths):
        return None
    return min(w for w in widths if w is not None)


def _turn_deg(a: StreetLine, b: StreetLine) -> float:
    dot = max(-1.0, min(1.0, a.ux * b.ux + a.uy * b.uy))
    return math.degrees(math.acos(dot))


def corners(lot: BaseGeometry, edges: LotEdges | None) -> tuple[Corner, ...]:
    """Where two of the lot's streets meet (module docstring)."""
    if edges is None or lot is None or lot.is_empty:
        return ()
    chains = street_chains(edges)
    if len(chains) < 2:
        return ()
    out: list[Corner] = []
    for i, ci in enumerate(chains):
        for cj in chains[i + 1 :]:
            for end_i, end_j, (xi, yi), (xj, yj) in (
                ("end", "start", (ci[-1].x2, ci[-1].y2), (cj[0].x1, cj[0].y1)),
                ("start", "end", (ci[0].x1, ci[0].y1), (cj[-1].x2, cj[-1].y2)),
            ):
                if math.hypot(xi - xj, yi - yj) > _MEET_TOL_FT:
                    continue
                a, b = _line_at(lot, ci, end_i), _line_at(lot, cj, end_j)
                # Two lines leaving a corner make an angle near 90 degrees;
                # the same street bending is near 180.
                turn = _turn_deg(a, b)
                if CORNER_TURN_MIN_DEG <= turn <= 180.0 - CORNER_TURN_MIN_DEG:
                    out.append(
                        Corner(
                            a,
                            b,
                            (_chain_rank(ci), _chain_rank(cj)),
                            widths=(_chain_width(ci), _chain_width(cj)),
                        )
                    )
    return tuple(out)


def alley_corners(lot: BaseGeometry, edges: LotEdges | None) -> tuple[Corner, ...]:
    """Where one of the lot's streets meets one of its alley lines: a street
    chain's end that is an end of an alley edge, the two lines at a corner's
    angle (:data:`CORNER_TURN_MIN_DEG`). Street ``a``, alley ``b``."""
    if edges is None or lot is None or lot.is_empty:
        return ()
    alleys = [e for e in edges.edges if e.alley and e.length_ft > 0]
    if not alleys:
        return ()
    out: list[Corner] = []
    for chain in street_chains(edges):
        ends = (("start", (chain[0].x1, chain[0].y1)), ("end", (chain[-1].x2, chain[-1].y2)))
        for end, (x, y) in ends:
            for e in alleys:
                for a_end, (ax, ay) in (("start", (e.x1, e.y1)), ("end", (e.x2, e.y2))):
                    if math.hypot(x - ax, y - ay) > _MEET_TOL_FT:
                        continue
                    a, b = _line_at(lot, chain, end), _line_at(lot, (e,), a_end)
                    if CORNER_TURN_MIN_DEG <= _turn_deg(a, b) <= 180.0 - CORNER_TURN_MIN_DEG:
                        out.append(Corner(a, b, (_chain_rank(chain), None), alley=True))
    return tuple(out)


def _shift(s: StreetLine, d: float) -> tuple[float, float]:
    """A point on the street line moved ``d`` ft out into the street."""
    return s.px - s.nx * d, s.py - s.ny * d


def apex(c: Corner, d: float = 0.0) -> tuple[float, float]:
    """Where the two street lines, each moved ``d`` ft into the street,
    meet (extended, on a rounded corner)."""
    (ax, ay), (bx, by) = _shift(c.a, d), _shift(c.b, d)
    den = c.a.ux * c.b.uy - c.a.uy * c.b.ux
    if abs(den) < 1e-9:
        return ax, ay
    t = ((bx - ax) * c.b.uy - (by - ay) * c.b.ux) / den
    return ax + c.a.ux * t, ay + c.a.uy * t


def triangle(c: Corner, leg_a: float, leg_b: float, d: float = 0.0) -> Polygon:
    """The triangle with legs ``leg_a`` along street a and ``leg_b`` along
    street b from the apex of the lines ``d`` ft out (unclipped)."""
    x, y = apex(c, d)
    return Polygon([
        (x, y),
        (x + c.a.ux * leg_a, y + c.a.uy * leg_a),
        (x + c.b.ux * leg_b, y + c.b.uy * leg_b),
    ])


def wedge(c: Corner, sight_ft: float, eye_back_ft: float, d: float = 0.0) -> Polygon:
    """A sight-distance area, street a the one looked along: the driver's
    eye ``eye_back_ft`` back along street b from street a's curb (``d`` ft
    out from the lot line), half a lane out in street b; the car seen
    ``sight_ft`` along street a, half a lane out in it. The area is what
    lies between that sight line and the corner (unclipped)."""
    x, y = apex(c, d)
    h = WEDGE_LANE_HALF_FT
    eye = (
        x + c.b.ux * eye_back_ft - c.b.nx * h,
        y + c.b.uy * eye_back_ft - c.b.ny * h,
    )
    seen = (x + c.a.ux * sight_ft - c.a.nx * h, y + c.a.uy * sight_ft - c.a.ny * h)
    return Polygon([(x, y), eye, seen])


def _shapes(c: Corner, rule: Any, legs: Sequence[float], d: float) -> list[Polygon]:
    """The rule's area at one corner, for one figure: every reading of an
    asymmetric or sight-distance rule (which street is which is not mapped)."""
    if rule.kind == "wedge":
        eye = float(rule.eye_back_ft or 0.0)
        flip = Corner(c.b, c.a)
        return [wedge(c, legs[0], eye, d), wedge(flip, legs[0], eye, d)]
    if rule.kind == "asymmetric":
        p, q = legs
        return [triangle(c, p, q, d), triangle(c, q, p, d)]
    # A triangle figure is one leg for both lines, or -- a corner sized by
    # each street's right-of-way width (:func:`_corner_figures`) -- a leg per
    # street, street a's first.
    return [triangle(c, legs[0], legs[-1], d)]


def _figures(rule: Any, zone: str | None) -> list[tuple[float, ...]]:
    if rule.kind == "wedge":
        return [(s,) for s in rule.sight_ft]
    legs = tuple(rule.zone_legs_ft.get(zone, rule.legs_ft) if zone else rule.legs_ft)
    if rule.kind == "asymmetric":
        return [legs]
    return [(v,) for v in legs]


def _corner_figures(
    rule: Any, c: Corner, figures: list[tuple[float, ...]]
) -> list[tuple[float, ...]]:
    """The figures at this corner: one, where the rule turns on the streets'
    class and both streets are ranked (the largest at a corner either of
    whose streets ranks ``class_rank_min`` or above, the smallest where both
    rank below), or on the right-of-way width and a street is measured (a
    leg per street, ``row_width_legs_ft``: each street's own leg on its own
    lot line, the largest figure on an unmeasured street's -- Steph
    2026-12-07, rulings.yaml 2026-12-07-gladstone-sight-each-street-own-side);
    every option otherwise."""
    table = getattr(rule, "row_width_legs_ft", ())
    if table and rule.kind == "triangle" and any(w is not None for w in c.widths):
        from flats.geom.row_width import leg_ft

        top = max(max(f) for f in figures)
        legs = [leg_ft(w, table) for w in c.widths]
        return [tuple(top if leg is None else leg for leg in legs)]
    cmin = getattr(rule, "class_rank_min", None)
    if cmin is None or len(figures) < 2 or any(r is None for r in c.ranks):
        return figures
    busy = max(r for r in c.ranks if r is not None) >= cmin
    pick = max if busy else min
    return [pick(figures, key=lambda f: max(f))]


def _alley_shapes(rule: Any, figures: list[tuple[float, ...]], found: Sequence[Corner]) -> list[Polygon]:
    """The areas at the alley corners: the code's alley figure where read,
    nothing where its area is at street corners only, else the street
    corner's largest figure drawn as the rule draws it."""
    how = getattr(rule, "alley", "unread")
    if how == "none" or not found:
        return []
    if how == "read":
        leg = max(rule.alley_legs_ft)
        return [triangle(c, leg, leg) for c in found]
    biggest = max(figures, key=lambda f: max(f))
    return [p for c in found for p in _shapes(c, rule, biggest, 0.0)]


def corner_areas(
    lot: BaseGeometry,
    edges: LotEdges | None,
    rule: Any,
    zone: str | None = None,
    *,
    generous_ft: float = GENEROUS_CURB_OFFSET_FT,
) -> SightAreas | None:
    """The corner clear-vision areas on this lot under ``rule`` (a
    :class:`flats.rules.model.SightRule`), clipped to the lot; None where
    the rule keeps nothing off it (no rule, ``status: none``, a zone it
    excepts, no corner, or nothing of either area on the lot)."""
    from flats.score.screen import (
        SIGHT_CORNER_ALLEY,
        SIGHT_CORNER_CURB,
        SIGHT_CORNER_ENGINEER,
        SIGHT_CORNER_UNSETTLED,
    )

    if rule is None or rule.status == "none" or (zone and zone in rule.except_zones):
        return None
    figures = _figures(rule, zone)
    if not figures or not all(figures):
        return None
    found = corners(lot, edges)
    by_alley = _alley_shapes(rule, figures, alley_corners(lot, edges))
    if not found and not by_alley:
        return None
    unsettled = rule.status == "unsettled" or bool(zone and zone in rule.unsettled_zones)
    curb = rule.basis != "lot_line"
    street_high = unary_union([
        p
        for c in found
        for p in _shapes(c, rule, max(_corner_figures(rule, c, figures), key=lambda f: max(f)), 0.0)
    ]).intersection(lot)
    if unsettled:
        low: BaseGeometry = Polygon()
        reason = SIGHT_CORNER_UNSETTLED
    else:
        d = generous_ft if curb else 0.0
        parts = []
        for c in found:
            smallest = min(_corner_figures(rule, c, figures), key=lambda f: max(f))
            shapes = _shapes(c, rule, smallest, d)
            sure = shapes[0]
            for p in shapes[1:]:
                sure = sure.intersection(p)
            parts.append(sure)
        low = unary_union(parts).intersection(lot)
        # A gap between the figures with the lot line as the basis is a
        # street class nobody mapped: as unsettled as an unread rule.
        reason = SIGHT_CORNER_CURB if curb else SIGHT_CORNER_UNSETTLED
    high = street_high
    if by_alley:
        high = unary_union([street_high, *by_alley]).intersection(lot)
        # Held for the alley corner alone where the street corners leave no
        # doubt of their own.
        if street_high.difference(low).area < OVERLAP_SQFT:
            reason = SIGHT_CORNER_ALLEY
    if high.is_empty or high.area < OVERLAP_SQFT:
        return None
    if unsettled and getattr(rule, "engineer_set", None):
        # The city engineer sizes the whole area, its alley corners too
        # ("street" includes alley): a lot held by it alone is GREEN with a
        # flag (rulings.yaml 2026-11-14-*-engineer-sight-area-green). On a
        # read rule only in its unsettled_zones (Cornelius CMU, 18.150.070
        # (C), 2026-12-09-cornelius-cmu-sight-case-by-case-green).
        reason = SIGHT_CORNER_ENGINEER
    return SightAreas(low=low, high=high, reason=reason, cite=rule.cite or "")


# --- the drive -----------------------------------------------------------


@dataclass(frozen=True)
class Mouth:
    """Where the drawn drive meets a street line: the centre point on the
    lot line, the unit direction along the street, the unit normal into
    the lot, and the drive's half-width."""

    cx: float
    cy: float
    tx: float
    ty: float
    nx: float
    ny: float
    half_ft: float
    #: The class rank of the street it is on, where a map gives one.
    rank: int | None = None


def drive_mouth(
    lane: BaseGeometry,
    lot: BaseGeometry,
    edges: LotEdges | None,
    roads: Sequence[tuple[float, float, float, float]] = (),
) -> Mouth | None:
    """The drawn drive's mouth on the nearest street line, or None (no
    drive, no street line within 2 ft of it). ``roads``: the lines of a
    private road a car may come in from, read as a street's where the drive
    meets no street line (FOLLOWUPS 373)."""
    if lane is None or lane.is_empty or edges is None:
        return None
    got = _mouth_on(street_chains(edges), lane, lot)
    if got is None and roads:
        got = _mouth_on(
            [
                [Edge(x1, y1, x2, y2, math.dist((x1, y1), (x2, y2)), 0.0, EdgeClass.front)]
                for x1, y1, x2, y2 in roads
            ],
            lane,
            lot,
        )
    return got


def _mouth_on(chains: Sequence[Sequence[Edge]], lane: BaseGeometry, lot: BaseGeometry) -> Mouth | None:
    """:func:`drive_mouth` on the streets ``chains``, each its lines in order."""
    best: tuple[float, Edge, list[tuple[Edge, LineString]]] | None = None
    for chain in chains:
        street = [(e, LineString([(e.x1, e.y1), (e.x2, e.y2)])) for e in chain if e.length_ft > 0]
        for e, seg in street:
            dist = seg.distance(lane)
            if best is None or dist < best[0]:
                best = (dist, e, street)
    if best is None or best[0] > 2.0:
        return None
    _, e, street = best
    # The lane's points on its street, which may meet it across the join of two
    # of the short pieces a curve is drawn in: the mouth is read on the piece
    # at its middle, the whole of it (FOLLOWUPS 355).
    # A drive drawn in more than one piece (cut by ground that is not the
    # lot's) is read whole: its points at the street are what count below.
    ring = [(x, y) for x, y in shapely.get_coordinates(getattr(lane, "exterior", lane)).tolist()]
    near = [(x, y) for x, y in ring if min(seg.distance(Point(x, y)) for _, seg in street) <= 3.0]
    if len(near) < 2:
        near = ring
    else:
        (ax, ay), (bx, by) = max(itertools.combinations(near, 2), key=lambda ends: math.dist(*ends))
        middle = Point((ax + bx) / 2, (ay + by) / 2)
        reach = min(seg.distance(middle) for _, seg in street)
        if LineString([(e.x1, e.y1), (e.x2, e.y2)]).distance(middle) > reach + 1e-6:
            e = min(street, key=lambda piece: piece[1].distance(middle))[0]
    tx, ty = (e.x2 - e.x1) / e.length_ft, (e.y2 - e.y1) / e.length_ft
    nx, ny = _inward(lot, e)
    # The lane's footprint along the street line: its points within 3 ft of
    # the street, projected.
    s = [(x - e.x1) * tx + (y - e.y1) * ty for x, y in near]
    lo, hi = min(s), max(s)
    mid = (lo + hi) / 2
    return Mouth(e.x1 + tx * mid, e.y1 + ty * mid, tx, ty, nx, ny, max((hi - lo) / 2, 0.0), e.street_rank)


#: Feet short of a rule's ``wide_from_ft`` a drawn drive mouth may measure and
#: still take the wide drive's area: the mouth is read off the drawing's
#: rounded ring (:func:`drive_mouth`), and a drive drawn at the code's 24 ft
#: must not read 23.9 and escape it. A wide area is added to the narrow one,
#: never put in its place, so the band costs nothing on a narrow drive but a
#: larger area.
WIDE_TOL_FT = 1.0


def driveway_area(
    m: Mouth,
    rule: Any,
    d: float = 0.0,
    *,
    front_setback_ft: float | None = None,
    drive_ft: float | None = None,
    zone: str | None = None,
) -> BaseGeometry:
    """The drive's clear-vision area under ``rule`` with the curb ``d`` ft
    out from the lot line (lot-line basis: ``d`` is ignored). Unclipped. A
    figure that turns on the lot's ``zone`` or the street's class is read as
    :func:`_drive_leg` reads it.

    A rule that sizes the area by the drive's width (``wide_from_ft``; West
    Linn CDC 42.040, an accessway 24 ft or wider, against 42.050's under 24)
    adds, for a drive that wide, an ``edge`` area with legs ``wide_legs_ft``
    to its own. The drive's width is the wider of the drawn mouth and
    ``drive_ft``, the width the code holds the plan's drive to
    (:func:`flats.score.paper.drive_width`): a drive drawn narrower than the
    code's minimum is built at the minimum, and the triangles stand off its
    built edges."""
    own = _driveway_shape(m, rule, d, front_setback_ft=front_setback_ft, zone=zone)
    wide = getattr(rule, "wide_from_ft", None)
    width = max(2 * m.half_ft, float(drive_ft or 0.0))
    if wide is None or width < float(wide) - WIDE_TOL_FT:
        return own
    if rule.basis == "lot_line":
        d = 0.0
    cx, cy = m.cx - m.nx * d, m.cy - m.ny * d
    built = replace(m, half_ft=width / 2) if width / 2 > m.half_ft else m
    return unary_union([own, _edge_area(built, cx, cy, max(rule.wide_legs_ft))])


def _drive_leg(m: Mouth, rule: Any, zone: str | None) -> float:
    """An ``edge`` rule's leg at this mouth: the zone's own figure where it
    states one (``zone_legs_ft``), and where the figure turns on the street's
    class (``class_rank_min``; Tigard 18.930.040, 35 ft at an arterial, 30
    otherwise) the smallest only on a street ranked below it. The largest
    everywhere else."""
    legs = rule.legs_ft
    if zone is not None:
        legs = (getattr(rule, "zone_legs_ft", None) or {}).get(zone, legs)
    if not legs:
        return 0.0
    least = getattr(rule, "class_rank_min", None)
    if least is not None and m.rank is not None and m.rank < least:
        return float(min(legs))
    return float(max(legs))


def _edge_area(m: Mouth, cx: float, cy: float, leg: float) -> BaseGeometry:
    """A triangle each side of the drive, legs ``leg`` along the drive's edge
    (into the lot) and along the street line (away from the drive)."""
    out = []
    for sgn in (1.0, -1.0):
        px, py = cx + sgn * m.tx * m.half_ft, cy + sgn * m.ty * m.half_ft
        out.append(Polygon([
            (px, py), (px + m.nx * leg, py + m.ny * leg),
            (px + sgn * m.tx * leg, py + sgn * m.ty * leg),
        ]))
    return unary_union(out)


def _driveway_shape(
    m: Mouth,
    rule: Any,
    d: float = 0.0,
    *,
    front_setback_ft: float | None = None,
    zone: str | None = None,
) -> BaseGeometry:
    """The area of ``rule``'s own ``kind`` (see :func:`driveway_area`)."""
    if rule.basis == "lot_line":
        d = 0.0
    cx, cy = m.cx - m.nx * d, m.cy - m.ny * d
    if rule.kind == "apex":
        base = float(rule.base_ft or 0.0)
        if rule.depth_from == "front_setback":
            depth = float(front_setback_ft or 0.0)
            ox, oy = m.cx, m.cy
        elif rule.depth_from == "lot_line":
            depth, ox, oy = float(rule.depth_ft or 0.0), m.cx, m.cy
        else:
            depth, ox, oy = float(rule.depth_ft or 0.0), cx, cy
        tip = (ox + m.nx * depth, oy + m.ny * depth)
        return Polygon([
            (cx - m.tx * base, cy - m.ty * base), (cx + m.tx * base, cy + m.ty * base), tip,
        ])
    if rule.kind == "wedge":
        sight = max(rule.sight_ft)
        eye = (cx + m.nx * float(rule.eye_back_ft or 0.0), cy + m.ny * float(rule.eye_back_ft or 0.0))
        h = WEDGE_LANE_HALF_FT
        out = []
        for sgn in (1.0, -1.0):
            seen = (cx + sgn * m.tx * sight - m.nx * h, cy + sgn * m.ty * sight - m.ny * h)
            out.append(Polygon([(cx, cy), eye, seen]))
        return unary_union(out)
    # edge: a triangle each side of the drive, legs along the drive's edge
    # (into the lot) and along the street line (away from the drive).
    return _edge_area(m, cx, cy, _drive_leg(m, rule, zone))


def reaches(area: BaseGeometry, building: BaseGeometry, lot: BaseGeometry | None = None) -> bool:
    """Whether more than :data:`OVERLAP_SQFT` of the building stands in the
    area (on the lot)."""
    if area is None or building is None or area.is_empty or building.is_empty:
        return False
    if lot is not None:
        area = area.intersection(lot)
    return area.intersection(building).area > OVERLAP_SQFT
