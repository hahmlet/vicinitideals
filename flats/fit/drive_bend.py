"""Can a car follow a driveway that bends on its way to the parking?
(FOLLOWUPS 378.)

Most drawn plans run the lane beside the building straight on to the street.
Where the lane points elsewhere the drive is routed over the lot
(:func:`flats.fit.front_drive.routed`), as wide as a drive and clear of the
building, with corners a raster makes. Nothing asked whether a car can take
them. This module asks the car of :mod:`flats.fit.turning` (the parking
design vehicle on the AASHTO passenger car's wheelbase and 24 ft turning
radius; its own docstring cites both), over what the plan paves and nothing
else: the bent drive and the lane.

**The question** is asked in two legs that meet in the drawn lane. The court
end is the court's own question (:func:`flats.fit.turning.usable`, Steph
2026-10-02, "THREE POINT is acceptable for now"): the ledger the screen already
holds the court to answers it for a lane run 36 ft straight, and
:data:`PROVEN` lists the courts it was answered for again with only the drawn
lane's :data:`LANE_FT` straight, the car starting square in the lane and coming
back to it square, nose at the building's street face. The street end is asked
here, on the plan: from those same poses to the street and back, forward only,
so no trip gains a move.

**The street end.** The paving goes on past the lot line, the drive's width,
:data:`APRON_FT` out: first square to the line, the way an approach is built
in a public street, and the only way where the place prints it (``square_only``:
Portland "Driveway entrances must be perpendicular to the public
right-of-way"; Clackamas County Standard Drawings D400 and D500, 80 to 100
and 90 degrees). Elsewhere the code read is silent and an approach carried on
the way the drive runs serves too.

True is a path every pose of which was tested; False is no path found by any
of the searches, which errs toward refusing (:mod:`flats.fit.turning`). None
where the plan cannot be laid out to ask: a court not in :data:`PROVEN` or not
fed by a lane behind the building, a drive that joins it elsewhere than at the
lane, or one that meets no street line.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping, Sequence
from typing import Any

import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box

from flats.fit import kept_plan
from flats.fit.turning import FRONT_OVERHANG_FT, WHEELBASE_FT, Court, Pose, facing, finds

Line = tuple[float, float, float, float]
#: From the rear axle to the nose.
LENGTH_AHEAD_FT = WHEELBASE_FT + FRONT_OVERHANG_FT
#: How far past the lot line the approach's paving is carried: the car wholly
#: past the line, and as much again to straighten.
APRON_FT = 36.0
#: The rings of a drawing are rounded to a tenth of a foot and a run starts at
#: the court's side of its lane: pieces twice this near are one piece.
SEAM_FT = 0.2
#: The straight lane the court end was proven with: the drawn lane beside the
#: building, 25 ft deep, less the rounding.
LANE_FT = 24.9
#: The rear axle's place in the lane coming in (the car just inside the lane's
#: street end) and going out (the nose there), measured back from the
#: building's rear wall.
IN_Y, OUT_Y = -20.65, -10.75
#: How near the middle of the lane, and how square, the car is brought back to
#: it going out: the way out is asked from both sides and both slants.
OFF_FT, SLANT_DEG = 0.5, 3.0
#: The courts whose every stall is used from those poses and back to them
#: (module docstring): stalls, stall width and depth, aisle, standoff, lane,
#: ground past the row's far end, feet. Each by the four full searches of
#: :data:`flats.fit.turning.SEARCHES`, 2026-12-23; the first is proven again
#: by ``flats/tests/test_drive_bend_378.py``.
PROVEN = frozenset(
    {
        (4, 9.0, 18.0, 28.0, 5.0, 12.0, 0.0),
        (4, 8.5, 18.0, 30.0, 5.0, 12.0, 1.0),
        (4, 9.0, 19.0, 27.0, 5.0, 12.0, 1.0),
        (4, 8.5, 18.5, 29.0, 5.0, 12.0, 1.0),
        (4, 9.0, 20.0, 27.0, 5.0, 12.0, 0.0),
        (4, 8.5, 18.0, 20.0, 5.0, 12.0, 16.0),
    }
)


def proven(court: Court) -> bool:
    """Whether the court end was answered for ``court`` (:data:`PROVEN`)."""
    return (
        court.stalls, court.stall_w_ft, court.stall_d_ft, court.aisle_ft, court.gap_ft, court.lane_ft, court.extra_ft
    ) in PROVEN


def in_lane(p: Pose, lane_ft: float) -> bool:
    """Whether a car leaving is back in the lane, square and in its middle."""
    return abs(p.y - OUT_Y) <= 0.75 and abs(p.x - lane_ft / 2) <= OFF_FT and facing(
        p.heading, -math.pi / 2, SLANT_DEG
    )


@dataclasses.dataclass(frozen=True)
class Way:
    """A bent drive laid out in the court's frame (:class:`flats.fit.turning.Court`):
    its paving, the middle of its mouth on the lot line, and the way out."""

    lane_ft: float
    paved: Any
    mouth: tuple[float, float]
    out: float

    def past(self, p: Pose) -> float:
        """How far past the lot line the rear axle is."""
        return (p.x - self.mouth[0]) * math.cos(self.out) + (p.y - self.mouth[1]) * math.sin(self.out)


def ways(
    drawing: Mapping[str, Any] | None, run: Any, lot: Any, streets: Sequence[Line], court: Court, *, square_only: bool = False
) -> list[Way]:
    """``run``, the drive ``drawing`` paves from a street to its parking, laid
    out with each approach it may have; empty where it cannot be."""
    plan = kept_plan.read(drawing)
    if plan is None or plan.lane_up is None or not proven(court) or run is None or run.is_empty or lot is None:
        return []
    bx0, _, bx1, rear = plan.building_up.bounds
    x0, _, x1, _ = plan.lane_up.bounds
    right = x0 + x1 > bx0 + bx1

    def here(shape: Any) -> Any:
        up = affinity.rotate(shape, plan.turn_deg, origin=(0.0, 0.0))
        return affinity.affine_transform(up, [1, 0, 0, 1, -x0, -rear] if right else [-1, 0, 0, 1, x1, -rear])

    drive_here, ground = here(run), here(lot)
    lines = [here(LineString((line[:2], line[2:]))) for line in streets if math.dist(line[:2], line[2:]) > 1.0]
    if not lines:
        return []
    near = drive_here.buffer(0.7)
    line = max(lines, key=lambda ln: near.intersection(ln).length)
    mouth = near.intersection(line)
    wide = court.lane_ft
    if mouth.length < wide / 2:
        return []
    mid = mouth.centroid
    (ax, ay), (bx, by) = line.coords[0], line.coords[-1]
    length = math.hypot(bx - ax, by - ay)
    nx, ny = (ay - by) / length, (bx - ax) / length
    if ground.contains(Point(mid.x + 3 * nx, mid.y + 3 * ny)):
        nx, ny = -nx, -ny
    outs = [math.atan2(ny, nx)]
    if not square_only:
        # The way the drive runs where it meets the line: from its middle ten
        # feet in to the mouth.
        inner = drive_here.intersection(line.buffer(12.0)).difference(line.buffer(8.0))
        if not inner.is_empty:
            c = inner.centroid
            along = math.atan2(mid.y - c.y, mid.x - c.x)
            if not facing(along, outs[0], 2.0) and facing(along, outs[0], 75.0):
                outs.append(along)
    lane = shapely.union_all([here(plan.lane), box(0.0, -1.0, wide, court.gap_ft)])
    paved = shapely.union_all([lane, drive_here])
    got = []
    for out in outs:
        c, s = math.cos(out), math.sin(out)
        hx, hy = -s * wide / 2, c * wide / 2
        back = 1.0 + (wide / 2) * abs(math.tan(out - outs[0]))
        near_xy, far_xy = (mid.x - c * back, mid.y - s * back), (mid.x + c * APRON_FT, mid.y + s * APRON_FT)
        apron = Polygon(
            [
                (near_xy[0] + hx, near_xy[1] + hy), (near_xy[0] - hx, near_xy[1] - hy),
                (far_xy[0] - hx, far_xy[1] - hy), (far_xy[0] + hx, far_xy[1] + hy),
            ]
        )
        # What the approach's square end laps back over the lot is no paving.
        apron = apron.difference(ground.buffer(-0.7).difference(drive_here))
        whole = shapely.union_all([paved, apron])
        whole = whole.buffer(SEAM_FT, join_style="mitre").buffer(-SEAM_FT, join_style="mitre")
        if whole.geom_type != "Polygon":
            return []  # the drive joins the parking somewhere other than its lane
        got.append(Way(wide, whole, (mid.x, mid.y), out))
    return got


def comes_in(way: Way) -> bool:
    """Whether a car from the street comes into the lane square, forward only:
    sought backward from the lane, the same path driven the other way."""

    def in_street(p: Pose) -> bool:
        return way.past(p) >= LENGTH_AHEAD_FT and facing(p.heading, way.out + math.pi, 10.0)

    c, s = math.cos(way.out), math.sin(way.out)
    toward = (way.mouth[0] + c * LENGTH_AHEAD_FT, way.mouth[1] + s * LENGTH_AHEAD_FT)
    return finds(way.paved, Pose(way.lane_ft / 2, IN_Y, math.pi / 2), in_street, (-1,), toward=toward)


def goes_out(way: Way) -> bool:
    """Whether a car back in the lane (:func:`in_lane`) reaches the street
    forward only, wherever in that leeway it stands."""

    def gone(p: Pose) -> bool:
        return way.past(p) >= 4.0 and facing(p.heading, way.out, 10.0)

    slant = math.radians(SLANT_DEG)
    starts = [(0.0, 0.0), (-OFF_FT, -slant), (-OFF_FT, slant), (OFF_FT, -slant), (OFF_FT, slant)]
    return all(
        finds(way.paved, Pose(way.lane_ft / 2 + dx, OUT_Y, -math.pi / 2 + turn), gone, (1,), toward=way.mouth)
        for dx, turn in starts
    )


def fits(way: Way) -> bool:
    return comes_in(way) and goes_out(way)


def car_fits(
    drawing: Mapping[str, Any] | None, run: Any, lot: Any, streets: Sequence[Line], court: Court, *, square_only: bool = False
) -> bool | None:
    """Whether a car uses every stall by the drive ``run`` (module docstring);
    None where it cannot be asked."""
    laid = ways(drawing, run, lot, streets, court, square_only=square_only)
    return any(fits(way) for way in laid) if laid else None


__all__ = ["APRON_FT", "PROVEN", "Way", "car_fits", "comes_in", "fits", "goes_out", "in_lane", "proven", "ways"]
