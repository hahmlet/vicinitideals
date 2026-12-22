"""What a stored plan paves, rebuilt from its rings (FOLLOWUPS 319).

Several facts are measured on the fit's first placement, off the shapes
:func:`flats.fit.draw.draw` hands back (the stalls and aisle ``rows``, what
the plan ``paved``, the lane's ``approach`` to the street), which the stored
drawing does not keep. A later pass of the screen may then stand the plan
elsewhere and keep its rings only. This module rebuilds those shapes from the
rings of the plan KEPT, the way ``draw`` laid them out, so a fact can be read
again on the plan a lot shows.

Pure geometry: it reads a drawing (rings of ``[x, y]``) and the figures the
fit charged, and colours nothing. The rings are stored to a tenth of a foot,
so every shape here is good to about that.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import shapely
from shapely import affinity
from shapely.geometry import LineString, Polygon
from shapely.ops import nearest_points

#: How far a lane's run to the street, or a band of parking whose drive is
#: not drawn, is carried: past any lot line (the lot clips it).
REACH_FT = 5000.0
#: A lane's run overlaps its first half foot, as :func:`flats.fit.draw.draw`
#: draws it, so the run and the lane are one piece.
OVERLAP_FT = 0.5
#: The most a court's near edge may stand inside its building and still be
#: read as behind it, feet: the rings' rounding.
BEHIND_TOL_FT = 0.6
#: A street line shorter than this is a sliver of the outline, not a frontage
#: a yard is measured along.
LINE_MIN_FT = 1.0
#: The shortest piece of a front line whose bearing is read as the street's
#: (:func:`yard_paved_pct`), feet.
FRONTAGE_MIN_FT = 15.0
#: How far apart the places of :func:`row_spots` are, feet.
SPOT_FT = 1.0

Line = tuple[float, float, float, float]


def polygon(ring: Any) -> Any | None:
    """A stored ring as a polygon, or None where none is stored."""
    if not ring or len(ring) < 4:
        return None
    got = Polygon(ring)
    return got if got.is_valid else got.buffer(0)


@dataclasses.dataclass(frozen=True)
class KeptPlan:
    """A drawing's rings, and the same turned so its court lies up the y axis
    from its building (``turn_deg`` about the origin)."""

    building: Any
    court: Any
    lane: Any | None
    drive: Any | None
    turn_deg: float
    building_up: Any
    court_up: Any
    lane_up: Any | None

    def world(self, shape: Any) -> Any:
        return affinity.rotate(shape, -self.turn_deg, origin=(0.0, 0.0))

    @property
    def angle_deg(self) -> float:
        """The bearing of the building's front wall, 0 to 180."""
        return -self.turn_deg % 180.0


def read(drawing: Mapping[str, Any] | None) -> KeptPlan | None:
    """``drawing`` as a plan with its court behind its building, or None:
    nothing fitting drawn, no court, or a court that stands beside."""
    if not drawing or not drawing.get("fits"):
        return None
    building, court = polygon(drawing.get("building")), polygon(drawing.get("court"))
    if building is None or court is None or building.is_empty or court.is_empty:
        return None
    lane = polygon(drawing.get("lane"))
    (ax, ay), (bx, by) = list(building.exterior.coords)[:2]
    base = -math.degrees(math.atan2(by - ay, bx - ax))
    best: tuple[float, float] | None = None
    for quarter in (0.0, 90.0, 180.0, 270.0):
        turn = base + quarter
        b = affinity.rotate(building, turn, origin=(0.0, 0.0)).bounds
        c = affinity.rotate(court, turn, origin=(0.0, 0.0)).bounds
        gap = c[1] - b[3]  # the court's near edge past the building's far wall
        if best is None or gap > best[0] + 1e-9:
            best = (gap, turn)
    assert best is not None
    if best[0] < -BEHIND_TOL_FT:
        return None
    turn = best[1]

    def at(shape: Any | None) -> Any | None:
        return None if shape is None else affinity.rotate(shape, turn, origin=(0.0, 0.0))

    return KeptPlan(building, court, lane, polygon(drawing.get("drive")), turn, at(building), at(court), at(lane))


def parking_rows(plan: KeptPlan, *, paved_ft: float, gap_ft: float, whole_band: bool = False) -> tuple[Any, ...]:
    """The stalls and aisle of ``plan``, one shape per legal way to stand the
    row, as :attr:`flats.fit.draw.Drawing.rows`: ``paved_ft`` wide (no wider
    than the court drawn), clear of the ``gap_ft`` standoff off the building's
    rear wall, against the lane's outer edge where a lane is drawn, else at
    either side of the court. ``whole_band``: a court fed across a side yard,
    whose row may stand anywhere across it."""
    x0, _, x1, far = plan.court_up.bounds
    near = plan.building_up.bounds[3] + gap_ft
    if far - near <= 0:
        return ()
    wide = x1 - x0 if whole_band else min(paved_ft, x1 - x0)
    if plan.lane_up is not None and not whole_band:
        lx0, _, lx1, _ = plan.lane_up.bounds
        right = (lx0 + lx1) / 2 > plan.building_up.centroid.x
        lefts = [lx1 - wide if right else lx0]
    else:
        lefts = [x0, x1 - wide]
    out = []
    for left in dict.fromkeys(round(min(max(v, x0), x1 - wide), 6) for v in lefts):
        out.append(plan.world(shapely.box(left, near, left + wide, far)))
    return tuple(out)


def approach(plan: KeptPlan) -> Any | None:
    """The lane run on straight past its street end, far beyond any lot line
    (:attr:`flats.fit.draw.Drawing.approach`); None where no lane is drawn."""
    if plan.lane_up is None:
        return None
    x0, y0, x1, _ = plan.lane_up.bounds
    return plan.world(shapely.box(x0, y0 - REACH_FT, x1, y0 + OVERLAP_FT))


def run_in(plan: KeptPlan, lot: Any, lines: Iterable[Line], *, tol_ft: float) -> Any | None:
    """The ground the lane runs straight on over to the street, on the lot;
    None where no lane is drawn, or where either edge or the middle of the run
    leaves the lot anywhere but at one of the street ``lines`` (within
    ``tol_ft``)."""
    run = approach(plan)
    if run is None or lot is None or lot.is_empty:
        return None
    street = shapely.MultiLineString([[(x1, y1), (x2, y2)] for x1, y1, x2, y2 in lines])
    if street.is_empty:
        return None
    x0, y0, x1, _ = plan.lane_up.bounds
    inset = min(tol_ft, (x1 - x0) / 4)
    ground = lot.buffer(tol_ft)
    for x in (x0 + inset, (x0 + x1) / 2, x1 - inset):
        start = plan.world(shapely.Point(x, y0))
        if start.distance(street) <= tol_ft:
            continue
        ray = plan.world(LineString([(x, y0), (x, y0 - REACH_FT)]))
        first = [g for g in shapely.get_parts(ray.intersection(ground)) if g.distance(start) <= tol_ft]
        if not first or shapely.Point(first[0].coords[-1]).distance(street) > 3 * tol_ft:
            return None
    pieces = shapely.get_parts(run.intersection(lot))
    return max(pieces, key=lambda g: g.area, default=Polygon()) if len(pieces) else Polygon()


def row_spots(plan: KeptPlan, rows: Sequence[Any], row_ft: float) -> list[Any]:
    """The places a row ``row_ft`` wide may stand across a court fed over a
    side yard, whose drawn width is the room it may stand in (:func:`fed_ends`),
    :data:`SPOT_FT` apart, both ends included."""
    x0, _, x1, _ = plan.court_up.bounds
    wide = min(row_ft, x1 - x0)
    spare = x1 - x0 - wide
    lefts = [x0 + i * SPOT_FT for i in range(math.ceil(spare / SPOT_FT))] + [x1 - wide]
    out = []
    for row in rows:
        _, y0, _, y1 = affinity.rotate(row, plan.turn_deg, origin=(0.0, 0.0)).bounds
        out += [plan.world(shapely.box(left, y0, left + wide, y1)) for left in lefts]
    return out


def fed_ends(plan: KeptPlan, rows: Sequence[Any], lot: Any, fed_from: Iterable[Line], row_ft: float) -> list[Any]:
    """For a court fed across a side yard with no drive drawn: the ground its
    stalls and aisle take, ``row_ft`` wide at an end of the court drawn, with
    the way straight out of that end, for each end whose way out meets one of
    ``fed_from`` (the streets and alleys) before any other lot line. The court
    drawn is the whole room the row may stand in, not pavement: the rest of
    it is open ground (FOLLOWUPS 319, 1S2E07DB  -04600: an 80 ft court for a
    36 ft row)."""
    lines = [LineString([(x1, y1), (x2, y2)]) for x1, y1, x2, y2 in fed_from]
    if not lines or lot is None:
        return []
    feeds = shapely.union_all(lines)
    x0, _, x1, _ = plan.court_up.bounds
    out = []
    for row in rows:
        _, y0, _, y1 = affinity.rotate(row, plan.turn_deg, origin=(0.0, 0.0)).bounds
        wide, mid = min(row_ft, x1 - x0), (y0 + y1) / 2
        for inner, end, far in ((x0 + wide, x0, x0 - REACH_FT), (x1 - wide, x1, x1 + REACH_FT)):
            way = plan.world(LineString([((inner + end) / 2, mid), (far, mid)]))
            first = shapely.Point(way.coords[0])
            met = way.intersection(lot.boundary)
            if met.is_empty or not lot.covers(first):
                continue
            if nearest_points(met, first)[0].distance(feeds) <= LINE_MIN_FT:
                out.append(plan.world(shapely.box(min(inner, far), y0, max(inner, far), y1)))
    return out


def paved(
    plan: KeptPlan, rows: Sequence[Any], *, whole_band: bool = False, ends: Sequence[Any] = ()
) -> list[tuple[Any, ...]]:
    """What each way of standing the row takes off the lot, the building with
    it: the row, the lane on to the row past the standoff, and the drive
    where the plan draws one. A court fed across a side yard paves the row
    at either of its ``ends`` (:func:`fed_ends`), or, where none is given and
    no drive is drawn, so that neither is known to meet a street or an alley, its whole depth band
    from lot line to lot line, as :func:`flats.fit.draw.draw` reads it."""
    if whole_band and ends and plan.lane_up is None:
        return [(plan.building, end, plan.drive) for end in ends]
    out: list[tuple[Any, ...]] = []
    for row in rows:
        if plan.lane_up is not None:
            x0, y0, x1, y1 = plan.lane_up.bounds
            near = affinity.rotate(row, plan.turn_deg, origin=(0.0, 0.0)).bounds[1]
            out.append((plan.building, row, plan.world(shapely.box(x0, y0, x1, max(y1, near))), plan.drive))
        elif plan.drive is not None or not whole_band:
            out.append((plan.building, row, plan.drive))
        else:
            _, y0, _, y1 = affinity.rotate(row, plan.turn_deg, origin=(0.0, 0.0)).bounds
            cx = plan.court_up.centroid.x
            out.append((plan.building, plan.world(shapely.box(cx - REACH_FT, y0, cx + REACH_FT, y1))))
    return out


def _frontages(lines: Iterable[Line]) -> list[Line]:
    """The ``lines`` whose bearing is a street's: a curve is drawn in short
    pieces, and a piece's own bearing says nothing of the street's, so only
    pieces of :data:`FRONTAGE_MIN_FT` are read, or the longest there is."""
    pieces = [(math.hypot(x2 - x1, y2 - y1), (x1, y1, x2, y2)) for x1, y1, x2, y2 in lines]
    floor = max(LINE_MIN_FT, min(FRONTAGE_MIN_FT, max((length for length, _ in pieces), default=0.0)))
    return [line for length, line in pieces if length >= floor]


def _yard(line: Line, building: Any, past: float) -> Any | None:
    """The land between ``line`` and the building line parallel to it, run
    ``past`` feet beyond each end; None where the building is on the line."""
    x1, y1, x2, y2 = line
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    nx, ny = -uy, ux
    at = building.centroid
    if (at.x - x1) * nx + (at.y - y1) * ny < 0:
        nx, ny = -nx, -ny
    depth = min((px - x1) * nx + (py - y1) * ny for px, py in shapely.get_coordinates(building).tolist())
    if depth <= LINE_MIN_FT:
        return None
    ax, ay, bx, by = x1 - ux * past, y1 - uy * past, x2 + ux * past, y2 + uy * past
    return Polygon([(ax, ay), (bx, by), (bx + nx * depth, by + ny * depth), (ax + nx * depth, ay + ny * depth)])


def in_street_yards(shape: Any, lines: Iterable[Line], building: Any) -> Any:
    """The part of ``shape`` nearer one of the street ``lines`` than the
    building is, the yard's full width: "a yard extending the full width of
    the lot, the depth of which is the minimum distance from the front lot
    line to the main building" (OCMC 17.04.1515,
    ``oregon-city/17.zoning.txt#L3852-L3855``)."""
    yards = [y for line in _frontages(lines) if (y := _yard(line, building, REACH_FT)) is not None]
    return shape.intersection(shapely.union_all(yards)) if yards else Polygon()


def yard_paved_pct(
    lot: Any, lines: Iterable[Line], building: Any, taken: Sequence[Any | None], run: Any | None = None
) -> tuple[float, float] | None:
    """The share, in percent, of a street yard that ``taken`` paves -- the
    land between the lot line and the building line, which runs parallel to
    the lot line as far off it as the nearest part of the building (PCC
    33.910.030 "Building Line", ``portland/33.910/33.910.030.txt#L61``) -- at
    the least and at the most:

    * the least: the land straight in from the line itself, and what the plan
      draws on it;
    * the most: every part of the lot between the two lines, each run on past
      its ends (a lot wider than its frontage has ground beside the line too),
      with ``run``, the way the plan's drive may take on to the street.

    None where there is no such land (a building on the line). Of several
    lines each is read against its own building line, and the largest of
    each is answered."""
    if lot is None or building is None or building.is_empty:
        return None
    drawn = [g for g in taken if g is not None and not g.is_empty]
    shown = shapely.union_all(drawn) if drawn else Polygon()
    every = shown if run is None else shapely.union_all([shown, run])
    worst: tuple[float, float] | None = None
    for line in _frontages(lines):
        shares = []
        for past, paving in ((0.0, shown), (REACH_FT, every)):
            yard = _yard(line, building, past)
            if yard is None:
                break
            land = yard.intersection(lot)
            shares.append(100.0 * land.intersection(paving).area / land.area if land.area > 0 else 0.0)
        if not shares:
            continue
        least, most = shares[0], max(shares)
        worst = (least, most) if worst is None else (max(worst[0], least), max(worst[1], most))
    return worst


def moved_ft(ring: Any, other: Any) -> float:
    """How far apart two stored rings' centres stand, feet: which of several
    stands is nearest the plan already drawn."""
    a, b = polygon(ring), polygon(other)
    if a is None or b is None:
        return math.inf
    return float(a.centroid.distance(b.centroid))


__all__ = [
    "KeptPlan", "approach", "in_street_yards", "moved_ft", "paved", "parking_rows", "polygon", "read", "run_in",
    "yard_paved_pct",
]
