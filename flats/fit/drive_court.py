"""Two car parks for a building stood end-on to the street with its drive down
one long side, and whether each car can use its stall there (FOLLOWUPS 660).

Both stand in the strip between the building's long wall and the far side lot
line, entirely behind the building's street end:

* ``along``: the stalls in line along the far lot line, parallel to the drive
  like street parking, and a turning space at the back that runs on behind the
  building. Every car drives in nose first, turns behind and leaves nose first.
* ``end``: the stalls side by side across the back of the strip, nose in, with
  the ground in front of them to turn on, and a narrow drive to the street down
  the strip's outer edge, or (``near``) down its edge on the building's side,
  where the code keeps a drive well off the lot line (Gladstone, FOLLOWUPS 665).

Each car on its own, as every court here (rulings.yaml
``2026-12-13-tandem-not-sellable``): the ground a car may use while stall ``i``
is its own is the drive, the turning space and that one stall, every other
stall taken. The car, the four-move rule (``2026-10-02-three-point-turn``) and
the search are :mod:`flats.fit.turning`'s, so a stall passed is one a real path
was found for, in and out.

The frame: ``x`` across the lot from the building's drive-side wall (the
building is at ``x`` below 0), ``y`` into the lot from its street end.
"""

from __future__ import annotations

import math
from typing import Callable, NamedTuple, Sequence

import shapely
from shapely.geometry.base import BaseGeometry

from flats.fit.parallel import ARRIVALS, parked
from flats.fit.turning import (
    BACK_IN,
    DRIVE_IN,
    DRIVE_OUT,
    REAR_OVERHANG_FT,
    THREE_POINT,
    Pose,
    drive,
    facing,
    finds,
    parked_in,
    parked_pose,
    route,
)

ALONG = "along"
END = "end"

#: How far the drive runs on toward the street from the building's street end:
#: the car starts and finishes on it, straight.
APPROACH_FT = 26.0
#: A sliver of shared edge, so the search does not lose a car that touches one.
_TOUCH_FT = 1e-3
#: Poses one leg of a trip is searched for; running out is a "no".
_LEG_POSES = 500_000


class DriveCourt(NamedTuple):
    """One of the two car parks, by its sizes in feet."""

    kind: str
    #: The clear strip along the wall (the steps and the walk), never driven.
    gap_ft: float
    #: The paved strip past it, across the lot.
    strip_ft: float
    #: The building's length along the drive.
    deep_ft: float
    #: The strip's far end, from the building's street end.
    long_ft: float
    #: The drive in front of the building's street end.
    drive_ft: float
    #: A stall: its length along the row, its depth off it, and how many.
    stall_ft: float
    stall_deep_ft: float
    stalls: int = 4
    #: ``along``: the row's near end, from the building's street end.
    start_ft: float = 1.0
    #: ``along``: the turning space behind the building: how far it reaches in
    #: from the drive-side wall, and how far off the back wall it starts.
    behind_ft: float = 0.0
    off_back_ft: float = 5.0
    #: ``end``: the room to turn in front of the row.
    turn_ft: float = 0.0
    #: ``end``: whether the drive runs down the building's side of the strip.
    near: bool = False

    @property
    def across_ft(self) -> float:
        """The strip of lot beside the building: the gap and the paving."""
        return self.gap_ft + self.strip_ft

    @property
    def _drive_left_ft(self) -> float:
        """The drive's edge on the building's side."""
        return self.gap_ft if self.near or self.kind == ALONG else self.across_ft - self.drive_ft

    def stall(self, i: int) -> BaseGeometry:
        """Stall ``i``: from the street end (``along``), from the drive (``end``)."""
        far = self.across_ft
        if self.kind == ALONG:
            y = self.start_ft + i * self.stall_ft
            return shapely.box(far - self.stall_deep_ft, y, far, y + self.stall_ft)
        return shapely.box(
            far - (i + 1) * self.stall_ft, self.long_ft - self.stall_deep_ft, far - i * self.stall_ft, self.long_ft
        )

    def paving(self) -> BaseGeometry:
        """Everything paved behind the building's street end: stalls, drive
        and turning space."""
        far = self.across_ft
        if self.kind == ALONG:
            return shapely.union_all([
                shapely.box(self.gap_ft, 0.0, far, self.long_ft),
                shapely.box(-self.behind_ft, self.deep_ft + self.off_back_ft, far, self.long_ft),
            ])
        front = self.long_ft - self.stall_deep_ft - self.turn_ft
        left = self._drive_left_ft
        return shapely.union_all([
            shapely.box(left, 0.0, left + self.drive_ft, max(front, 0.0) + _TOUCH_FT),
            shapely.box(self.gap_ft, max(front, 0.0), far, self.long_ft),
        ])

    def drawn(self) -> tuple[BaseGeometry, BaseGeometry | None]:
        """The court as the plan draws it, the wall's clear strip with it, and
        the drive: down to it past open ground (``end``), or through it past
        the parked cars (``along``)."""
        if self.kind == ALONG:
            court = shapely.union_all([self.paving(), shapely.box(0.0, 0.0, self.gap_ft, self.long_ft)])
            return court, shapely.box(self.gap_ft, 0.0, self.gap_ft + self.drive_ft, self.deep_ft)
        front = max(self.long_ft - self.stall_deep_ft - self.turn_ft, 0.0)
        far = self.across_ft
        left = self._drive_left_ft
        return shapely.box(0.0, front, far, self.long_ft), shapely.box(left, 0.0, left + self.drive_ft, front)

    def approach(self) -> BaseGeometry:
        """The drive between the building's street end and the street."""
        left = self._drive_left_ft
        return shapely.box(left, -APPROACH_FT, left + self.drive_ft, _TOUCH_FT)

    def ground(self, i: int) -> BaseGeometry:
        """Where the car may be while stall ``i`` is its own and the rest are taken."""
        taken = shapely.union_all([self.stall(j) for j in range(self.stalls) if j != i])
        return shapely.union_all([self.paving(), self.approach()]).difference(taken).buffer(_TOUCH_FT, join_style="mitre")

    def street_end(self) -> Pose:
        x0, _, x1, _ = self.approach().bounds
        return Pose((x0 + x1) / 2, -APPROACH_FT + REAR_OVERHANG_FT + 1.0, math.pi / 2)

    def exit_toward(self) -> tuple[float, float]:
        at = self.street_end()
        return (at.x, at.y)

    def gone(self, p: Pose) -> bool:
        """The whole car in front of the building's street end, on the drive,
        nose to the street."""
        return p.y < -REAR_OVERHANG_FT and facing(p.heading, -math.pi / 2, 10.0)


def _found(ground: BaseGeometry, start: Pose, ok: Callable[[Pose], bool], phases: Sequence[int], *, quick: bool, **kw: object) -> bool:
    """:func:`flats.fit.turning.finds`; ``quick`` asks the one search that
    finds a path soonest where there is one. A path found is real either way,
    so ``quick`` can only refuse a court the rest would pass."""
    if quick:
        return bool(drive(ground, start, ok, phases, greed=3.0, max_poses=250_000, **kw))
    return finds(ground, start, ok, phases, **kw)


def _leg(ground: BaseGeometry, start: Pose, ok: Callable[[Pose], bool], phases: Sequence[int], toward: tuple[float, float]) -> Pose | None:
    """Where one leg of a trip ends, or None: the next leg starts from there,
    so the legs together are one real path."""
    for greed in (3.0, 1.0):
        path = route(ground, start, ok, phases, toward=toward, greed=greed, max_poses=_LEG_POSES)
        if path:
            return path[-1]
    return None


def _along_in(court: DriveCourt, i: int) -> bool:
    """In to stall ``i``, nose away from the street: four moves or fewer."""
    ok, pose = parked(court.stall(i), math.pi / 2)
    return ok(pose) and any(
        _leg(court.ground(i), court.street_end(), ok, phases, (pose.x, pose.y)) is not None for phases in ARRIVALS
    )


def _along_out(court: DriveCourt, i: int) -> bool:
    """Out of stall ``i``: up the aisle to the turning space, round in it, and
    down to the street nose first, in four moves or fewer all told."""
    stall, ground = court.stall(i), court.ground(i)
    _, pose = parked(stall, math.pi / 2)
    mid = court.gap_ft + (court.strip_ft - court.stall_deep_ft) / 2
    up = stall.bounds[1] + court.stall_deep_ft + 11.0
    last = i == court.stalls - 1

    def on_aisle(p: Pose) -> bool:
        return facing(p.heading, math.pi / 2, 6.0) and abs(p.x - mid) < 3.0 and p.y > up

    def round_again(p: Pose) -> bool:
        return p.y < court.deep_ft - 5.0 and facing(p.heading, -math.pi / 2, 10.0) and p.x < court.gap_ft + court.drive_ft + 2.0

    # Straight out of the stall, or backing a little first; the turn itself is
    # forward, back and forward, its first forward the one that left the stall.
    for off in ((1,), (-1, 1)):
        # The last stall is beside the turning space: it turns from where it stands.
        at = pose if last else _leg(ground, pose, on_aisle, off, (mid, up + 4.0))
        if at is None:
            continue
        phases = (*off, -1, 1) if last else DRIVE_OUT
        turned = _leg(ground, at, round_again, phases, (court.gap_ft + court.drive_ft - 4.0, court.deep_ft - 25.0))
        if turned is not None and _leg(ground, turned, court.gone, (1,), court.exit_toward()) is not None:
            return True
    return False


def usable(court: DriveCourt, i: int, *, quick: bool = True) -> bool:
    """Whether a car can use stall ``i`` with every other stall taken: in by
    four moves or fewer and out the same, nose first onto the street."""
    if court.kind == ALONG:
        return _along_in(court, i) and _along_out(court, i)
    stall, ground = court.stall(i), court.ground(i)
    start, toward = court.street_end(), court.exit_toward()
    for nose_out, arrive, depart in ((False, DRIVE_IN, THREE_POINT), (True, BACK_IN, DRIVE_OUT)):
        pose = parked_pose(stall, nose_out=nose_out)
        if _found(
            ground, start, parked_in(stall, pose.heading), arrive, toward=(pose.x, pose.y), quick=quick
        ) and _found(ground, pose, court.gone, depart, toward=toward, quick=quick):
            return True
    return False


def every_stall(court: DriveCourt) -> bool:
    """Whether every stall of ``court`` is usable, each on its own."""
    return all(usable(court, i) for i in range(court.stalls))
