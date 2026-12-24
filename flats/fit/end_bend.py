"""Can a car follow a drive into the end of a court that turns once on its way
from the street? (FOLLOWUPS 505.)

A court with no lane is driven into along its aisle, and the ledger that says a
car uses every stall there (:mod:`flats.score.drive_mouth`) was written for a
drive that runs straight on for :data:`flats.fit.turning.END_RUN_FT`. A drive
drawn to leave its street square (:func:`flats.fit.drive_square.squared`) turns
past that. So the question is asked in two legs that meet on the straight: the
court's end is the ledger's, as long as that much of the drive is paved
straight; the turn is asked here, of the same car (:mod:`flats.fit.turning`),
forward only, from the ledger's own two ends: the pose it starts a car coming
in at, and rear axle at the court's end, nose out, where it lets one go. The
approach over the street line is square, :data:`flats.fit.drive_bend.APRON_FT`
long, as wide as the mouth.

True is a path every pose of which was tested; False errs toward refusing.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, box

from flats.fit import drive_square
from flats.fit.drive_bend import APRON_FT, LENGTH_AHEAD_FT
from flats.fit.turning import END_RUN_FT, REAR_OVERHANG_FT, Pose, bodies, facing, finds

Line = tuple[float, float, float, float]
#: Aisle paved ahead of the drive that a car standing on the drive may reach
#: into: the aisle runs on, deeper than this in every court.
AISLE_FT = 18.0
#: Where a car leaving the court may stand as it clears the row: feet off the
#: drive's middle and degrees off square, both ways.
OFF_FT, SLANT_DEG = 1.0, 5.0
#: The rounding of a drawing's rings, feet.
SEAM_FT = 0.2


def fits(run: Any, parking: Any, building: Any, streets: Sequence[Line]) -> bool:
    """Whether a car comes in and goes out over the drive ``run`` (module
    docstring); False where it runs straight from the court for less than the
    ledger's own drive, or meets no street."""
    deg, at = drive_square.drive_deg(run, parking, building), drive_square.mouth(run, streets)
    if deg is None or at is None:
        return False
    # The court's end on x = 0 and the drive out along +x.
    ux, uy = drive_square.away(deg, at, parking)
    turn = -math.degrees(math.atan2(uy, ux))
    out, court = (affinity.rotate(g, turn, origin=(0.0, 0.0)) for g in (run, parking))
    end = court.bounds[2]
    across = out.intersection(LineString(((end + END_RUN_FT - 0.5, -1e9), (end + END_RUN_FT - 0.5, 1e9))))
    if across.is_empty or len(shapely.get_parts(across)) != 1:
        return False
    lo, hi = across.bounds[1], across.bounds[3]
    half = (hi - lo) / 2.0 - SEAM_FT
    out = affinity.translate(out, -end, -(lo + hi) / 2.0)
    if box(0.0, -half, END_RUN_FT, half).difference(out.buffer(SEAM_FT)).area > 0.5:
        return False
    # The street square to its line at the mouth, going out.
    mx, my = affinity.rotate(shapely.Point(at.x, at.y), turn, origin=(0.0, 0.0)).coords[0]
    mx, my = mx - end, my - (lo + hi) / 2.0
    way = math.radians(at.street_deg + 90.0 + turn)
    way = way if math.cos(way) >= 0.0 else way + math.pi
    c, s = math.cos(way), math.sin(way)
    apron = LineString(((mx - c, my - s), (mx + c * APRON_FT, my + s * APRON_FT))).buffer(half, cap_style="flat")
    whole = shapely.union_all([box(-AISLE_FT, -half, SEAM_FT, half), out, apron])
    whole = whole.buffer(SEAM_FT, join_style="mitre").buffer(-SEAM_FT, join_style="mitre")
    if whole.geom_type != "Polygon":
        return False

    def past(p: Pose) -> float:
        return (p.x - mx) * c + (p.y - my) * s

    def in_street(p: Pose) -> bool:
        return past(p) >= LENGTH_AHEAD_FT and facing(p.heading, way + math.pi, 10.0)

    def gone(p: Pose) -> bool:
        return past(p) >= 4.0 and facing(p.heading, way, 10.0)

    # Coming in is sought backward from the court: the same path driven the other way.
    start = Pose(END_RUN_FT - REAR_OVERHANG_FT - 1.0, 0.0, math.pi)
    if not finds(whole, start, in_street, (-1,), toward=(mx + c * LENGTH_AHEAD_FT, my + s * LENGTH_AHEAD_FT)):
        return False
    slant = math.radians(SLANT_DEG)
    for dy, t in ((0.0, 0.0), *((o, a) for o in (-OFF_FT, OFF_FT) for a in (-slant, slant))):
        leave = Pose(0.5, dy, t)
        stands = whole.buffer(SEAM_FT).contains(bodies(*(np.array([v]) for v in (leave.x, leave.y, leave.heading)))[0])
        if (stands or not dy) and not finds(whole, leave, gone, (1,), toward=(mx, my)):
            return False
    return True


__all__ = ["fits"]
