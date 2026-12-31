"""Two car parks for a building stood end-on to the street with its drive down
one long side, and whether each car can use its stall there (FOLLOWUPS 660).

Both stand in the strip between the building's long wall and the far side lot
line, entirely behind the building's street end:

* ``along``: the stalls in line along the far lot line, parallel to the drive
  like street parking, and a turning space at the back that runs on behind the
  building. Every car drives in nose first, turns behind and leaves nose first.
* ``end``: the stalls side by side across the back of the strip, nose in, with
  the ground in front of them to turn on, and a narrow drive to the street down
  the strip's outer edge.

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

from flats.fit.parallel import ARRIVALS, DEPARTURES, HEADINGS, parked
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
)

ALONG = "along"
END = "end"

#: How far the drive runs on toward the street from the building's street end:
#: the car starts and finishes on it, straight.
APPROACH_FT = 26.0
#: A sliver of shared edge, so the search does not lose a car that touches one.
_TOUCH_FT = 1e-3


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

    @property
    def across_ft(self) -> float:
        """The strip of lot beside the building: the gap and the paving."""
        return self.gap_ft + self.strip_ft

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
        return shapely.union_all([
            shapely.box(far - self.drive_ft, 0.0, far, max(front, 0.0) + _TOUCH_FT),
            shapely.box(self.gap_ft, max(front, 0.0), far, self.long_ft),
        ])

    def drawn(self) -> tuple[BaseGeometry, BaseGeometry | None]:
        """The court as the plan draws it, the wall's clear strip with it, and
        the drive down to it where one runs past open ground (``end``)."""
        if self.kind == ALONG:
            return shapely.union_all([self.paving(), shapely.box(0.0, 0.0, self.gap_ft, self.long_ft)]), None
        front = max(self.long_ft - self.stall_deep_ft - self.turn_ft, 0.0)
        far = self.across_ft
        return shapely.box(0.0, front, far, self.long_ft), shapely.box(far - self.drive_ft, 0.0, far, front)

    def approach(self) -> BaseGeometry:
        """The drive between the building's street end and the street."""
        left = self.gap_ft if self.kind == ALONG else self.across_ft - self.drive_ft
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


def usable(court: DriveCourt, i: int, *, quick: bool = True) -> bool:
    """Whether a car can use stall ``i`` with every other stall taken: in by
    four moves or fewer and out the same, nose first onto the street."""
    stall, ground = court.stall(i), court.ground(i)
    start, toward = court.street_end(), court.exit_toward()

    def there(ok: Callable[[Pose], bool], pose: Pose, phases: Sequence[int]) -> bool:
        return _found(ground, start, ok, phases, toward=(pose.x, pose.y), quick=quick)

    def back(pose: Pose, phases: Sequence[int]) -> bool:
        return _found(ground, pose, court.gone, phases, toward=toward, quick=quick)

    if court.kind == ALONG:
        for heading in HEADINGS:
            ok, pose = parked(stall, heading + math.pi / 2)
            if ok(pose) and any(there(ok, pose, a) for a in ARRIVALS) and any(back(pose, d) for d in DEPARTURES):
                return True
        return False
    for nose_out, arrive, depart in ((False, DRIVE_IN, THREE_POINT), (True, BACK_IN, DRIVE_OUT)):
        pose = parked_pose(stall, nose_out=nose_out)
        if there(parked_in(stall, pose.heading), pose, arrive) and back(pose, depart):
            return True
    return False


def every_stall(court: DriveCourt) -> bool:
    """Whether every stall of ``court`` is usable, each on its own."""
    return all(usable(court, i) for i in range(court.stalls))
