"""The drive's grade, from the street to the court (lane drive-grade, 2026-12-10).

Four held codes cap a private driveway's grade along its length:

* Beaverton EDM 210.21.G.1 and Standard Drawing 211 -- 15% rising, 12%
  falling from the right of way (held at 12);
* West Linn CDC 46.150(A)(15) and 48.030(B)(3) -- 15% along the centreline,
  and 12% over "the last 18 feet in front of the garage"; 48.030(E)(5), for
  multifamily drives, "not exceed 10 percent on average, with a maximum of
  15 percent";
* Oregon City OCMC 16.12.035(K)(3) -- 15% "without approval of the city
  engineer";
* Sandy SDC 17.98.100(D) -- 15% "at any point along the driveway length,
  measured from the right-of-way line";
* Happy Valley LDC 16.41.030(B)(6) -- no driveway traverses a slope of 12%
  without the fire district's approval, never over 15% without a design
  exception.

The plan the fit draws stands a ``lane`` beside the building from the room's
street end -- the front setback line -- to the court. The drive itself runs on
straight across the front yard to the street (:attr:`flats.fit.draw.Drawing.
approach`), and that front stretch, where a raised front yard banks up off the
sidewalk, is often the steepest of it. :func:`drive_line` is the whole drive's
centreline, from the lot's street line to the court; :meth:`flats.fit.slope.
Terrain.profile` reads the ground along it; the functions below read a
profile the three ways the codes cap it:

* :func:`steepest` -- the steepest stretch of one run (``run_ft``) anywhere
  along it ("at any point", "maximum");
* :func:`average` -- the fall end to end over the length ("on average");
* :func:`end_grade` -- the fall over the last ``run_ft`` before the court
  (West Linn's last 18 feet).

What is read is the GROUND's fall, not the finished drive's: a drive can be
cut or filled to grade, so a drive steeper than a cap is held out of GREEN,
never failed (:func:`flats.score.screen._drive_grade`).
"""

from __future__ import annotations

import math
from typing import Sequence

import shapely
from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry

#: How far past the lane's street end the centreline is run on to find the
#: lot's edge: longer than any lot (as :data:`flats.fit.draw.APPROACH_REACH_FT`).
REACH_FT = 5000.0

Profile = Sequence[tuple[float, float]]


def _axis(lane: BaseGeometry) -> tuple[Point, Point, float] | None:
    """The lane's two end midpoints and its width: the short sides of its
    minimum rotated rectangle. None for a lane with no length."""
    rect = lane.minimum_rotated_rectangle
    if rect.geom_type != "Polygon":
        return None
    pts = list(rect.exterior.coords)[:4]
    sides = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    lengths = [math.dist(a, b) for a, b in sides]
    short = 0 if lengths[0] <= lengths[1] else 1
    width = lengths[short]
    if width <= 0 or lengths[1 - short] <= 0:
        return None
    ends = [sides[short], sides[short + 2]]
    mids = [Point((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) for a, b in ends]
    return mids[0], mids[1], width


def drive_line(
    lane: BaseGeometry | None,
    court: BaseGeometry | None,
    lot: BaseGeometry | None,
) -> tuple[LineString, float] | None:
    """The drawn drive's centreline from the lot's street line to the court,
    street end first, and the lane's width, feet; None where it cannot be
    drawn: no lane, no court to say which end is the street's, no lot, or a
    centreline the lot does not hold from the court end outward."""
    if lane is None or lane.is_empty or court is None or court.is_empty:
        return None
    if lot is None or lot.is_empty:
        return None
    got = _axis(lane)
    if got is None:
        return None
    a, b, width = got
    court_end, street_end = (a, b) if a.distance(court) <= b.distance(court) else (b, a)
    dx, dy = street_end.x - court_end.x, street_end.y - court_end.y
    run = math.hypot(dx, dy)
    if run <= 0:
        return None
    far = Point(street_end.x + dx / run * REACH_FT, street_end.y + dy / run * REACH_FT)
    ray = LineString([court_end, far])
    inside = ray.intersection(lot)
    parts = [g for g in shapely.get_parts(inside) if g.geom_type == "LineString" and g.length > 0]
    hold = [g for g in parts if g.distance(court_end) < 0.5]
    if len(hold) != 1:
        return None
    piece = hold[0]
    # The point of the piece farthest from the court end is where the drive
    # leaves the lot: its street line.
    ends = [Point(piece.coords[0]), Point(piece.coords[-1])]
    edge = max(ends, key=lambda p: p.distance(court_end))
    if edge.distance(court_end) < run - 0.5:
        # The lot ends before the lane does: the lane is not held by the lot.
        return None
    return LineString([edge, court_end]), width


def length(profile: Profile) -> float:
    return profile[-1][0] - profile[0][0] if len(profile) >= 2 else 0.0


def _grade(p0: tuple[float, float], p1: tuple[float, float]) -> float:
    run = p1[0] - p0[0]
    return abs(p1[1] - p0[1]) / run * 100.0 if run > 0 else 0.0


def steepest(profile: Profile, run_ft: float, up: bool | None = None) -> float | None:
    """The steepest fall over any ``run_ft`` of the profile, percent; None
    where the profile is shorter than one run. ``up``: only the stretches that
    climb from the street, or only those that fall."""
    if length(profile) < run_ft - 1e-6:
        return None
    best = 0.0
    j = 0
    for i in range(len(profile)):
        while j < len(profile) and profile[j][0] - profile[i][0] < run_ft - 1e-6:
            j += 1
        if j >= len(profile):
            break
        if up is None or (profile[j][1] >= profile[i][1]) is up:
            best = max(best, _grade(profile[i], profile[j]))
    return best


def average(profile: Profile) -> float | None:
    """The fall from the street end to the court end over the length,
    percent; None for a profile of one station."""
    if len(profile) < 2 or length(profile) <= 0:
        return None
    return _grade(profile[0], profile[-1])


def end_grade(profile: Profile, run_ft: float) -> float | None:
    """The fall over the last ``run_ft`` before the court (the profile's
    last station), percent; None where the profile is shorter than that."""
    if length(profile) < run_ft - 1e-6:
        return None
    last = profile[-1]
    start = next(
        (p for p in reversed(profile) if last[0] - p[0] >= run_ft - 1e-6),
        None,
    )
    return None if start is None else _grade(start, last)
