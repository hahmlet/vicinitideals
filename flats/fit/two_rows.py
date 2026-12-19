"""Can a car use every stall of a court of TWO FACING ROWS? (FOLLOWUPS 282.)

The pod's rear court is one row of stalls behind an aisle, reached by a lane
down the building's flank (:class:`flats.fit.turning.Court`). Where a city
charges more than four stalls the row gets long -- Molalla's ten at 8.5 ft
are 85 ft -- and a narrow lot cannot hold it. Two rows facing each other
across the same aisle are half as long: the FAR row behind the aisle, as
before, and a NEAR row between the aisle and the building, its cars nosing
toward the rear wall. This module asks the car about that court, exactly as
:mod:`flats.fit.turning` asks it about the one row: the same car, the same
search, the same four-move rule (Steph 2026-10-02, rulings.yaml
``2026-10-02-three-point-turn``), each stall used with every other taken.

**The frame** is :class:`flats.fit.turning.Court`'s: ``x`` across the lot
with the lane on the ``+`` side, ``y`` into the lot, the building's rear wall
on ``y = 0``. The lane runs ``lane_ft`` wide from ``x = 0`` back to the
street and on past the near row, to the aisle. The near row stands behind
the standoff (``gap_ft``), its right end against the lane's inner edge, its
stalls running toward ``-x``; the aisle runs behind it, across both rows and
``extra_ft`` past the longer one's far end; the far row stands behind the
aisle, its right end against the lane's outer edge, as the one row does.
The near row's cars face ``-y``: :func:`parked_pose` turns
:func:`flats.fit.turning.parked_pose` round for them.

**What is ground.** The lane, the aisle and the stall being used -- nothing
else: not the standoff beside the lane, not the other stalls (taken), not
the strip past the shorter row's end. As :class:`flats.fit.turning.Court`,
a "no" errs toward refusing (four searches, a no only when all four say so).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import shapely
from shapely.geometry.base import BaseGeometry

from flats.fit.turning import (
    BACK_IN,
    DRIVE_IN,
    DRIVE_OUT,
    FRONT_OVERHANG_FT,
    REAR_OVERHANG_FT,
    THREE_POINT,
    WHEELBASE_FT,
    Pose,
    facing,
    finds,
    parked_in,
)


@dataclass(frozen=True, slots=True)
class TwoRowCourt:
    """Two facing rows on one aisle, in :class:`flats.fit.turning.Court`'s
    frame (the module docstring). Stalls ``0 .. far - 1`` are the far row,
    counted from the lane's end; ``far .. far + near - 1`` the near row, also
    from the lane's end."""

    far: int = 3
    near: int = 3
    stall_w_ft: float = 9.0
    stall_d_ft: float = 18.0
    aisle_ft: float = 24.0
    gap_ft: float = 5.0
    lane_ft: float = 12.0
    lane_len_ft: float = 36.0
    extra_ft: float = 0.0

    @property
    def stalls(self) -> int:
        return self.far + self.near

    @property
    def aisle_y(self) -> float:
        """Where the aisle starts: the standoff and the near row behind the wall."""
        return self.gap_ft + self.stall_d_ft

    def north(self, i: int) -> bool:
        """Whether stall ``i`` is in the far row (its car faces ``+y``)."""
        return i < self.far

    def stall(self, i: int) -> BaseGeometry:
        """Stall ``i`` (the class docstring)."""
        if self.north(i):
            right = self.lane_ft - i * self.stall_w_ft
            y = self.aisle_y + self.aisle_ft
            return shapely.box(right - self.stall_w_ft, y, right, y + self.stall_d_ft)
        j = i - self.far
        right = -j * self.stall_w_ft
        return shapely.box(right - self.stall_w_ft, self.gap_ft, right, self.aisle_y)

    def ground(self, i: int) -> BaseGeometry:
        """Where the car may be while stall ``i`` is its own and the rest are taken."""
        left = min(
            self.lane_ft - self.far * self.stall_w_ft,
            -self.near * self.stall_w_ft,
        ) - self.extra_ft
        lane = shapely.box(0.0, -self.lane_len_ft, self.lane_ft, self.aisle_y)
        aisle = shapely.box(left, self.aisle_y, self.lane_ft, self.aisle_y + self.aisle_ft)
        return shapely.union_all([lane, aisle, self.stall(i)])

    def street_end(self) -> Pose:
        """Coming down the lane toward the court."""
        return Pose(self.lane_ft / 2, -self.lane_len_ft + REAR_OVERHANG_FT + 1.0, math.pi / 2)

    def exit_toward(self) -> tuple[float, float]:
        """Where a car leaving is headed: the search's guide, nothing more."""
        return (self.lane_ft / 2, -self.lane_len_ft + 10.0)

    def gone(self, p: Pose) -> bool:
        """Driving up the lane toward the street, nose first."""
        return p.y < -self.lane_len_ft + 25.0 and facing(p.heading, -math.pi / 2, 10.0)


def parked_pose(court: TwoRowCourt, i: int, *, nose_out: bool = False) -> Pose:
    """Stall ``i`` parked, centred, a quarter foot off its back end: nose in
    unless ``nose_out`` (backed in, the rear bumper at that end). The far row
    as :func:`flats.fit.turning.parked_pose`; the near row turned round, its
    back end toward the building."""
    x0, y0, x1, y1 = court.stall(i).bounds
    mid = (x0 + x1) / 2
    if court.north(i):
        if nose_out:
            return Pose(mid, y1 - 0.25 - REAR_OVERHANG_FT, -math.pi / 2)
        return Pose(mid, y1 - 0.25 - WHEELBASE_FT - FRONT_OVERHANG_FT, math.pi / 2)
    if nose_out:
        return Pose(mid, y0 + 0.25 + REAR_OVERHANG_FT, math.pi / 2)
    return Pose(mid, y0 + 0.25 + WHEELBASE_FT + FRONT_OVERHANG_FT, -math.pi / 2)


def arrives(court: TwoRowCourt, i: int, phases: tuple[int, ...], *, nose_out: bool = False) -> bool:
    """Whether a car coming down the lane gets into stall ``i``."""
    stall = court.stall(i)
    goal = parked_pose(court, i, nose_out=nose_out)
    return finds(
        court.ground(i), court.street_end(), parked_in(stall, goal.heading), phases, toward=(goal.x, goal.y)
    )


def leaves(court: TwoRowCourt, i: int, phases: tuple[int, ...], *, nose_out: bool = False) -> bool:
    """Whether a car parked in stall ``i`` gets up the lane nose first."""
    start = parked_pose(court, i, nose_out=nose_out)
    return finds(court.ground(i), start, court.gone, phases, toward=court.exit_toward())


def usable(court: TwoRowCourt, i: int) -> bool:
    """:func:`flats.fit.turning.usable` for stall ``i`` of the two rows: in
    and out with no trip over four moves, parked nose in or backed in."""
    if arrives(court, i, DRIVE_IN) and leaves(court, i, THREE_POINT):
        return True
    return arrives(court, i, BACK_IN, nose_out=True) and leaves(court, i, DRIVE_OUT, nose_out=True)


def hardest_first(court: TwoRowCourt) -> list[int]:
    """The stalls in the order most likely to fail first: each row's far end
    (the dead end), then the near row's stall beside the lane (the tightest
    swing), then the rest from the far ends in."""
    far = list(reversed(range(court.far)))
    near = list(reversed(range(court.far, court.stalls)))
    order = [far[0]] if far else []
    order += [near[0]] if near else []
    order += [court.far] if court.near else []
    rest = [i for i in far + near if i not in order]
    return order + rest
