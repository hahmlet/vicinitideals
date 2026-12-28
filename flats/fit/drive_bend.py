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
holds the court to answers it for a lane run 36 ft straight, and the ledger
here (:func:`prove`) lists the courts it was answered for again with only the
drawn lane's :data:`LANE_FT` straight, the car starting square in the lane and
coming back to it square, nose at the building's street face. The street end is
asked here, on the plan: from those same poses to the street and back, forward
only, so no trip gains a move.

A drive that joins the parking at the court's far end and not at the lane is
asked whole, from the street into every stall and back, over the court as the
plan draws it less the other stalls (:class:`AtCourt`). The screen charges only
the row and its aisle as paved, so the caller says first that the lot keeps its
ground with the whole drawn court paved (``court_paved``).

**The street end.** The paving goes on past the lot line, the drive's width,
:data:`APRON_FT` out: first square to the line, the way an approach is built
in a public street, and the only way where the place prints it (``square_only``:
Portland "Driveway entrances must be perpendicular to the public
right-of-way"; Clackamas County Standard Drawings D400 and D500, 80 to 100
and 90 degrees). Elsewhere the code read is silent and an approach carried on
the way the drive runs serves too.

Where the two legs do not meet the car is driven whole too (:func:`fits`): the
ledger holds a few places across the lane, not every one, and a car need not
stand square in the lane at all.

True is a path every pose of which was tested; False is no path found by any
of the searches, which errs toward refusing (:mod:`flats.fit.turning`). None
where the plan cannot be laid out to ask: a court of two facing rows, one not in
the ledger or not fed by a lane behind the building, a drive that joins it at its far end with the
court not all paved, or one that meets no street line.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box

from flats.fit import kept_plan
from flats.fit.turning import (
    FRONT_OVERHANG_FT,
    WAYS,
    WHEELBASE_FT,
    Court,
    Pose,
    drive,
    facing,
    finds,
    parked_in,
    parked_pose,
)
from flats.fit.two_rows import TwoRowCourt

Line = tuple[float, float, float, float]
#: From the rear axle to the nose.
LENGTH_AHEAD_FT = WHEELBASE_FT + FRONT_OVERHANG_FT
#: How far past the lot line the approach's paving is carried: the car wholly
#: past the line, and as much again to straighten.
APRON_FT = 36.0
#: Where on it a car asked for a drive into the court's far end starts.
START_FT = 18.0
#: Poses tried a search there, and one search only, the first of
#: :data:`flats.fit.turning.SEARCHES`: every stall measured on the seven lots
#: it was set on was found by that one inside 150,000. Running out is a "no",
#: which only refuses; ten times as many took an hour to say it.
MAX_POSES = 200_000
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
#: Where across the lane the car may stand coming in, feet from the lane's
#: inner edge: its middle, and nearer one edge or the other.
MIDDLE_X = 6.0
IN_X = (MIDDLE_X, 7.5, 4.5, 8.0, 4.0, 7.0, 5.0, 8.4)
#: The standoff the ledger's courts have behind the building.
GAP_FT = 5.0
#: The ledger of :func:`prove`, one row a court.
LEDGER = Path(__file__).resolve().parents[1] / "config" / "court_lane_end.json"


def key_of(court: Court) -> str:
    """Stalls, stall width and depth, aisle, standoff, lane, the ground past
    the row's far end, and how far the lane stands outside its near end where it
    does."""
    return "|".join(
        f"{v:g}"
        for v in (
            court.stalls, court.stall_w_ft, court.stall_d_ft, court.aisle_ft, court.gap_ft, court.lane_ft, court.extra_ft,
            *((court.inset_ft,) if court.inset_ft else ()),
        )
    )


@functools.lru_cache(maxsize=1)
def _ledger() -> Mapping[str, tuple[tuple[float, ...], ...]]:
    held = json.loads(LEDGER.read_text(encoding="utf-8"))["courts"]
    return {key: tuple(tuple(at) for at in stalls) for key, stalls in held.items()}


def proven(court: Court) -> tuple[tuple[float, ...], ...]:
    """For each stall of ``court``, where the car may stand coming in to use
    it (:data:`IN_X`): any one of them will do. Empty where a stall was proven
    from nowhere, or the court was never asked.

    A court standing further behind the building than :data:`GAP_FT` is the
    ledger's own moved back, with that much more straight lane before it
    (:attr:`Way.deeper_ft`); one nearer is not held."""
    if court.gap_ft < GAP_FT:
        return ()
    stalls = _ledger().get(key_of(dataclasses.replace(court, gap_ft=GAP_FT)), ())
    return stalls if all(stalls) else ()


def prove(court: Court, i: int, at_x: Sequence[float] = IN_X) -> tuple[float, ...]:
    """Those of ``at_x`` stall ``i`` is used from with only :data:`LANE_FT` of
    straight lane, and left by back to :func:`in_lane`. Minutes a stall: what
    the ledger was written by, which stops at the lane's middle where that
    serves."""
    court = dataclasses.replace(court, lane_len_ft=LANE_FT)
    ground, stall = court.ground(i), court.stall(i)
    ways = []
    for come, leave, nose_out in WAYS:
        at = parked_pose(stall, nose_out=nose_out)
        if finds(ground, at, lambda p: in_lane(p, court.lane_ft), leave, toward=(court.lane_ft / 2, OUT_Y - 2.0)):
            ways.append((come, at))
    return tuple(
        x
        for x in at_x
        if any(
            finds(ground, Pose(x, IN_Y, math.pi / 2), parked_in(stall, at.heading), come, toward=(at.x, at.y))
            for come, at in ways
        )
    )


def joins_court(plan: kept_plan.KeptPlan, run: Any) -> bool:
    """Whether ``run`` joins the parking at the drawn court and not at its lane."""
    near = 2 * SEAM_FT
    return run.distance(plan.court) <= near and (plan.lane is None or run.distance(plan.lane) > near)


def in_lane(p: Pose, lane_ft: float) -> bool:
    """Whether a car leaving is back in the lane, square and in its middle."""
    return abs(p.y - OUT_Y) <= 0.75 and abs(p.x - lane_ft / 2) <= OFF_FT and facing(
        p.heading, -math.pi / 2, SLANT_DEG
    )


@dataclasses.dataclass(frozen=True)
class Way:
    """A bent drive laid out in the court's frame (:class:`flats.fit.turning.Court`):
    the paving, the middle of its mouth on the lot line, and the way out."""

    lane_ft: float
    #: Where across the lane it may come in for each stall (:func:`proven`).
    at: tuple[tuple[float, ...], ...]
    paved: Any
    mouth: tuple[float, float]
    out: float
    court: Court

    @property
    def deeper_ft(self) -> float:
        """How much nearer the court than the ledger's the two legs meet."""
        return self.court.gap_ft - GAP_FT

    def past(self, p: Pose) -> float:
        """How far past the lot line the rear axle is."""
        return (p.x - self.mouth[0]) * math.cos(self.out) + (p.y - self.mouth[1]) * math.sin(self.out)

    def ground(self, i: int) -> Any:
        """All the car may use with stall ``i`` its own: the drive, the lane
        and the court's aisle."""
        return self.paved.union(dataclasses.replace(self.court, lane_len_ft=1.0).ground(i))


@dataclasses.dataclass(frozen=True)
class AtCourt(Way):
    """A drive that joins the parking at the court's far end: ``court``'s
    stalls, and ``paved`` the drive, the lane and the drawn court."""

    def ground(self, i: int) -> Any:
        others = shapely.union_all([self.court.stall(j) for j in range(self.court.stalls) if j != i])
        return self.paved.difference(others)


def ways(
    drawing: Mapping[str, Any] | None,
    run: Any,
    lot: Any,
    streets: Sequence[Line],
    court: Court | TwoRowCourt,
    *,
    square_only: bool = False,
    court_paved: bool = False,
) -> list[Way]:
    """``run``, the drive ``drawing`` paves from a street to its parking, laid
    out with each approach it may have; empty where it cannot be.

    Two facing rows (:class:`flats.fit.two_rows.TwoRowCourt`) never can: the
    ledger holds one row, and :func:`_stall_used` parks every car nose away
    from the building, as the near row's do not (FOLLOWUPS 569)."""
    if not isinstance(court, Court):
        return []
    plan = kept_plan.read(drawing)
    if plan is None or plan.lane_up is None or court.end_fed or run is None or run.is_empty or lot is None:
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
    at = proven(court)
    far = joins_court(plan, run)
    if not (court_paved if far else at):
        return []
    lane = shapely.union_all([here(plan.lane), box(0.0, -1.0, wide, court.gap_ft)])
    paved = shapely.union_all([lane, drive_here, *([here(plan.court)] if far else [])])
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
            return []  # the drive joins neither
        got.append((AtCourt if far else Way)(wide, at, whole, (mid.x, mid.y), out, court))
    return got


def comes_in_at(way: Way, x: float) -> bool:
    """Whether a car from the street comes into the lane square at ``x``
    across it, forward only: sought backward from the lane, the same path
    driven the other way."""

    def in_street(p: Pose) -> bool:
        return way.past(p) >= LENGTH_AHEAD_FT and facing(p.heading, way.out + math.pi, 10.0)

    c, s = math.cos(way.out), math.sin(way.out)
    toward = (way.mouth[0] + c * LENGTH_AHEAD_FT, way.mouth[1] + s * LENGTH_AHEAD_FT)
    return finds(way.paved, Pose(x, IN_Y + way.deeper_ft, math.pi / 2), in_street, (-1,), toward=toward)


def goes_out_from(way: Way, dx: float, turn: float) -> bool:
    """Whether a car back in the lane, ``dx`` off its middle and ``turn`` off
    square, reaches the street forward only."""

    def gone(p: Pose) -> bool:
        return way.past(p) >= 4.0 and facing(p.heading, way.out, 10.0)

    start = Pose(way.lane_ft / 2 + dx, OUT_Y + way.deeper_ft, -math.pi / 2 + turn)
    return finds(way.paved, start, gone, (1,), toward=way.mouth)


def in_two_legs(way: Way) -> bool:
    """Whether the ledger's court end and this drive meet in the lane, both
    ways: in where each stall is used from (:func:`proven`), out wherever in
    :func:`in_lane`'s leeway the car stands."""
    come = functools.cache(lambda x: comes_in_at(way, x))
    if not all(any(come(x) for x in stall) for stall in way.at):
        return False
    slant = math.radians(SLANT_DEG)
    starts = [(0.0, 0.0), (-OFF_FT, -slant), (-OFF_FT, slant), (OFF_FT, -slant), (OFF_FT, slant)]
    return all(goes_out_from(way, dx, turn) for dx, turn in starts)


def _stall_used(way: Way, i: int) -> bool:
    """:func:`flats.fit.turning.usable` of stall ``i`` from the street and
    back, the nose out first: the quicker to answer."""
    c, s = math.cos(way.out), math.sin(way.out)
    start = Pose(way.mouth[0] + c * START_FT, way.mouth[1] + s * START_FT, way.out + math.pi)

    def gone(p: Pose) -> bool:
        return way.past(p) >= 4.0 and facing(p.heading, way.out, 10.0)

    ground, stall = way.ground(i), way.court.stall(i)
    for come, leave, nose_out in reversed(WAYS):
        at = parked_pose(stall, nose_out=nose_out)
        if drive(ground, at, gone, leave, toward=way.mouth, max_poses=MAX_POSES) and drive(
            ground, start, parked_in(stall, at.heading), come, toward=(at.x, at.y), max_poses=MAX_POSES
        ):
            return True
    return False


def fits(way: Way, legs_only: bool = False) -> bool:
    """The two legs first, a fraction of a second. Where they do not meet, the
    car is driven the whole way, street to stall and back, before the answer is
    no: one that never stands square in the lane may still get by, as on
    Washington County 1S102DC00300. That takes a minute and more to say no, so
    a search with many places to read asks for the ``legs_only``."""
    if not isinstance(way, AtCourt) and in_two_legs(way):
        return True
    return not legs_only and all(_stall_used(way, i) for i in reversed(range(way.court.stalls)))


def car_fits(
    drawing: Mapping[str, Any] | None,
    run: Any,
    lot: Any,
    streets: Sequence[Line],
    court: Court | TwoRowCourt,
    *,
    square_only: bool = False,
    court_paved: bool = False,
    legs_only: bool = False,
) -> bool | None:
    """Whether a car uses every stall by the drive ``run`` (module docstring),
    or, ``legs_only``, is quickly seen to (:func:`fits`); None where it cannot
    be asked."""
    laid = ways(drawing, run, lot, streets, court, square_only=square_only, court_paved=court_paved)
    return any(fits(way, legs_only) for way in laid) if laid else None


__all__ = [
    "APRON_FT", "AtCourt", "Way", "car_fits", "fits", "in_lane", "in_two_legs", "joins_court", "prove", "proven", "ways",
]
