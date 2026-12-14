"""Can a car get into a PARALLEL stall of the court, and out again, with every
other stall taken? (FOLLOWUPS 92; Steph 2026-12-13, rulings.yaml
``2026-12-13-parallel-stalls-along-back-wall``: "Yes, build it".)

The court is the rear court of :class:`flats.fit.turning.Court` in its own
frame -- the lane down the building's flank, the standoff off the rear wall,
the aisle across the lot behind it, a dead end at the far side -- with the
row of stalls standing PARALLEL to the aisle, like street parking: each stall
is ``stall_w_ft`` long along the aisle (the code's curb length) and
``stall_d_ft`` deep away from it. :class:`~flats.fit.turning.Court` already
draws that row as boxes of those sides, so the frame and the ground are its
own; what differs is how the car sits in a stall: along the row, facing
either way (:func:`parked`).

**Each car on its own** (Steph 2026-12-13, rulings.yaml
``2026-12-13-tandem-not-sellable``). The ground the car may use while stall
``i`` is its own is :meth:`flats.fit.turning.Court.ground`: the lane, the
aisle and that one stall. Every other stall is taken, so a stall that a car
could reach only by another car moving first -- a tandem pair, or a slot it
must swing through a neighbour's box to enter -- is not usable.

**The rule** is the 90-degree court's (rulings.yaml
``2026-10-02-three-point-turn``, *"THREE POINT is acceptable for now"*): no
trip in or out takes more than four moves. In: drive in with one back-up to
straighten (:data:`~flats.fit.turning.DRIVE_IN`), or drive past and back in
(:data:`~flats.fit.turning.BACK_IN`) -- the parallel-parking manoeuvre. Out:
a three-point turn (:data:`~flats.fit.turning.THREE_POINT`) or nose first
with one back-up (:data:`~flats.fit.turning.DRIVE_OUT`), up the lane nose
first either way (:meth:`~flats.fit.turning.Court.gone`). The same car, the
same four-way search (:data:`~flats.fit.turning.SEARCHES`): a path found is a
real one, and a "no" needs every search to say so, so a "no" errs toward
refusing.

**What it found (2026-12-08, the FOLLOWUPS 219 trial; 2026-12-13 here).** At
the codes' minimum curb lengths (20-22.5 ft) the car does not get into the
row's near stalls under the four-move rule: a 17 ft 3 in car needs more of a
slot than that to reverse into with a neighbour at each end. A 26 ft stall
on a 24 ft aisle off a 12 ft lane is usable at every stall; on a 20 ft aisle
the far stall is not. A 12 ft aisle -- the court FOLLOWUPS 92's sizing
assumed -- fails at the near stall, and still fails with a 12 ft turning
pocket beside the lane's mouth; a 16 ft aisle with that pocket saves the
near stall but not the far one (2026-12-13, four 26 x 9 ft stalls, 12 ft
lane, 5 ft standoff). A 9 ft lane fails the far stall even on a 24 ft aisle.
The court is given what the car needs the same way the 90-degree court is
(:mod:`flats.score.parallel_court`): the stalls longer, the aisle deeper, or
the aisle run on past the row's far end.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
from shapely.geometry.base import BaseGeometry

from flats.fit.turning import (
    BACK_IN,
    CAR_LENGTH_FT,
    DRIVE_IN,
    DRIVE_OUT,
    FRONT_OVERHANG_FT,
    THREE_POINT,
    WHEELBASE_FT,
    Court,
    Pose,
    bodies,
    facing,
    finds,
)

#: The two ways a car sits in a parallel stall: nose away from the lane
#: (toward ``-x``, the row's far end) and nose toward it.
HEADINGS: tuple[float, ...] = (math.pi, 0.0)
#: The ways in, and the ways out (the module docstring).
ARRIVALS = (DRIVE_IN, BACK_IN)
DEPARTURES = (THREE_POINT, DRIVE_OUT)


def is_parallel(stall_w_ft: float, stall_d_ft: float) -> bool:
    """Whether a stall this long along the aisle and this deep is a parallel
    one: longer along the aisle than it is deep. No 90-degree stall in the
    corpus is (8-10 ft by 16-20 ft); every parallel one is (20-26 ft by 8-9)."""
    return stall_w_ft > stall_d_ft


def parked(stall: BaseGeometry, heading: float) -> tuple[Callable[[Pose], bool], Pose]:
    """The test that the car is parked in ``stall`` facing ``heading`` (within
    3 degrees, wholly inside it), and the pose it is parked at: centred in the
    stall both ways."""
    x0, y0, x1, y1 = stall.bounds

    def ok(p: Pose) -> bool:
        if not facing(p.heading, heading, 3.0):
            return False
        return bool(stall.contains(bodies(np.array([p.x]), np.array([p.y]), np.array([p.heading]))[0]))

    # The body's centre stands this far ahead of the rear axle.
    ahead = (WHEELBASE_FT + FRONT_OVERHANG_FT) - CAR_LENGTH_FT / 2
    pose = Pose((x0 + x1) / 2 - math.cos(heading) * ahead, (y0 + y1) / 2 - math.sin(heading) * ahead, heading)
    return ok, pose


def usable(court: Court, i: int, **kw: object) -> bool:
    """Whether stall ``i`` of ``court`` (a row of parallel stalls,
    :func:`is_parallel`) can be used under the four-move rule with every other
    stall taken: in by one of :data:`ARRIVALS` and out by one of
    :data:`DEPARTURES`, parked along the row facing either way."""
    stall = court.stall(i)
    ground = court.ground(i)
    for heading in HEADINGS:
        ok, pose = parked(stall, heading)
        if not ok(pose):
            # The car does not fit the stall at all.
            continue
        if not any(
            finds(ground, court.street_end(), ok, phases, toward=(pose.x, pose.y), **kw)
            for phases in ARRIVALS
        ):
            continue
        if any(finds(ground, pose, court.gone, phases, toward=court.exit_toward(), **kw) for phases in DEPARTURES):
            return True
    return False
