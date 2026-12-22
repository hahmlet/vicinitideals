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
#: (:func:`front_paved_pct`), feet.
FRONTAGE_MIN_FT = 15.0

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


def paved(plan: KeptPlan, rows: Sequence[Any], *, whole_band: bool = False) -> list[tuple[Any, ...]]:
    """What each way of standing the row takes off the lot, the building with
    it: the row, the lane on to the row past the standoff, and the drive
    where the plan draws one. A court fed across a side yard with no drive
    drawn paves its whole depth band from lot line to lot line, as
    :func:`flats.fit.draw.draw` reads it."""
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


def front_paved_pct(
    lot: Any, front_lines: Iterable[Line], building: Any, taken: Sequence[Any | None]
) -> float | None:
    """The share, in percent, of the land between the front lot line and the
    front building line that ``taken`` paves; None where there is no such
    land (a building on its front line) or nothing to measure.

    The front building line runs parallel to the front lot line, as far off
    it as the nearest part of the building, across the whole lot. Of several
    front lines each is read against its own building line, and the largest
    share is answered."""
    paving = [g for g in taken if g is not None and not g.is_empty]
    if lot is None or building is None or building.is_empty:
        return None
    covered = shapely.union_all(paving) if paving else None
    worst: float | None = None
    lines = [(math.hypot(x2 - x1, y2 - y1), (x1, y1, x2, y2)) for x1, y1, x2, y2 in front_lines]
    # A curve is drawn in short pieces, and a piece's own bearing says nothing
    # of the street's: only frontages are read, or the longest piece there is.
    floor = min(FRONTAGE_MIN_FT, max((length for length, _ in lines), default=0.0))
    for length, (x1, y1, x2, y2) in lines:
        if length < max(floor, LINE_MIN_FT):
            continue
        depth = building.distance(LineString([(x1, y1), (x2, y2)]))
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        nx, ny = -uy, ux
        at = building.centroid
        if (at.x - x1) * nx + (at.y - y1) * ny < 0:
            nx, ny = -nx, -ny
        corners = shapely.get_coordinates(building)
        depth = min(depth, float(min((px - x1) * nx + (py - y1) * ny for px, py in corners)))
        if depth <= LINE_MIN_FT:
            continue
        strip = Polygon([
            (x1 - ux * REACH_FT, y1 - uy * REACH_FT),
            (x2 + ux * REACH_FT, y2 + uy * REACH_FT),
            (x2 + ux * REACH_FT + nx * depth, y2 + uy * REACH_FT + ny * depth),
            (x1 - ux * REACH_FT + nx * depth, y1 - uy * REACH_FT + ny * depth),
        ])
        land = strip.intersection(lot)
        if land.area <= 0:
            continue
        share = 0.0 if covered is None else 100.0 * land.intersection(covered).area / land.area
        worst = share if worst is None else max(worst, share)
    return worst


def moved_ft(ring: Any, other: Any) -> float:
    """How far apart two stored rings' centres stand, feet: which of several
    stands is nearest the plan already drawn."""
    a, b = polygon(ring), polygon(other)
    if a is None or b is None:
        return math.inf
    return float(a.centroid.distance(b.centroid))


__all__ = [
    "KeptPlan", "approach", "front_paved_pct", "moved_ft", "paved", "parking_rows", "polygon", "read",
]
