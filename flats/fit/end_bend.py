"""Can a car follow a drive into the end of a court that turns once on its way
from the street? (FOLLOWUPS 505.)

A court with no lane is driven into along its aisle, and the ledger that says a
car uses every stall there (:mod:`flats.score.drive_mouth`) was written for a
drive that runs straight on for :data:`flats.fit.turning.END_RUN_FT`. A drive
drawn to leave its street square (:func:`flats.fit.drive_square.squared`) turns
on the way. The same car (:mod:`flats.fit.turning`) is asked of the drive as it
is drawn, two ways:

* **In two legs** that meet on the straight (:func:`in_two_legs`), where the
  drive runs straight off the court as far as the ledger's own and stands where
  it was found to serve: the court's end is the ledger's answer, and only the turn is asked, forward only, from the
  ledger's two ends -- the pose it starts a car coming in at, and rear axle at
  the court's end, nose out, where it lets one go.
* **The whole way**, street to stall and back, every stall (:func:`every_stall`,
  with the drive-in and three-point moves of :func:`flats.fit.turning.usable`),
  where it does not.

The approach over the street line is square, :data:`flats.fit.drive_bend.
APRON_FT` long, as wide as the drive. True is a path every pose of which was
tested; False errs toward refusing.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, box

from flats.fit import drive_square
from flats.fit.drive_bend import APRON_FT, LENGTH_AHEAD_FT, _stall_used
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
#: Poses the finer second look at a stall may try: the far stall of a court
#: with a 14 ft dead end is found at some 600,000 (1S2E11AA  -04500).
FINE_POSES = 1_000_000


@dataclasses.dataclass(frozen=True)
class Row:
    """One way a court may hold its cars, in feet: the aisle ``lo .. hi``
    across its depth from its edge by the building, the stalls on its far side
    (``past``) or between it and the building, the first stall's near edge
    ``start`` along the row from the drive's end, each ``pitch`` on from the
    last."""

    lo: float
    hi: float
    past: bool
    start: float
    pitch: float
    stalls: int
    wide: float
    deep: float


@dataclasses.dataclass(frozen=True)
class _Way:
    """The drive and its approach with the court's end on ``x = 0``, the drive
    out along ``+x`` and the building's side of the court on ``y = 0``."""

    drive: Any
    apron: Any
    mouth: tuple[float, float]
    out: float
    #: The court, in the same frame: its length along the row, and its depth.
    length: float
    depth: float

    def past(self, p: Pose) -> float:
        return (p.x - self.mouth[0]) * math.cos(self.out) + (p.y - self.mouth[1]) * math.sin(self.out)

    def paved(self, *more: Any) -> Any:
        whole = shapely.union_all([self.drive, self.apron, *more])
        return whole.buffer(SEAM_FT, join_style="mitre").buffer(-SEAM_FT, join_style="mitre")


def _laid(run: Any, parking: Any, building: Any, streets: Sequence[Line]) -> _Way | None:
    deg, at = drive_square.drive_deg(run, parking, building), drive_square.mouth(run, streets)
    if deg is None or at is None:
        return None
    ux, uy = drive_square.away(deg, at, parking)
    turn = -math.degrees(math.atan2(uy, ux))
    out, court, pod = (affinity.rotate(g, turn, origin=(0.0, 0.0)) for g in (run, parking, building))
    x0, y0, x1, y1 = court.bounds
    # The building's side of the court down.
    up = 1.0 if pod.centroid.y <= (y0 + y1) / 2 else -1.0
    move = [1, 0, 0, up, -x1, -y0 if up > 0 else y1]

    def here(shape: Any) -> Any:
        return affinity.affine_transform(shape, move)

    middle = here(affinity.rotate(Point(at.x, at.y), turn, origin=(0.0, 0.0)))
    way = up * math.radians(at.street_deg + 90.0 + turn)
    way = way if math.cos(way) >= 0.0 else way + math.pi
    c, s = math.cos(way), math.sin(way)
    # As wide as the line it crosses, less what the measure reaches past each edge.
    half = at.length_ft / 2.0 - drive_square.LINE_FT
    mx, my = middle.x, middle.y
    apron = LineString(((mx - c, my - s), (mx + c * APRON_FT, my + s * APRON_FT))).buffer(half, cap_style="flat")
    return _Way(here(out), apron, (mx, my), way, x1 - x0, y1 - y0)


def in_two_legs(run: Any, parking: Any, building: Any, streets: Sequence[Line]) -> bool:
    """Whether a car comes in and goes out over the drive ``run`` (module
    docstring); False where it runs straight from the court for less than the
    ledger's own drive, or meets no street."""
    way = _laid(run, parking, building, streets)
    if way is None:
        return False
    across = way.drive.intersection(LineString(((END_RUN_FT - 0.5, -1e6), (END_RUN_FT - 0.5, 1e6))))
    if across.is_empty or len(shapely.get_parts(across)) != 1:
        return False
    lo, hi = across.bounds[1] + SEAM_FT, across.bounds[3] - SEAM_FT
    if box(0.0, lo, END_RUN_FT, hi).difference(way.drive.buffer(SEAM_FT)).area > 0.5:
        return False
    whole = way.paved(box(-AISLE_FT, lo, SEAM_FT, hi))
    if whole.geom_type != "Polygon":
        return False
    (mx, my), c, s = way.mouth, math.cos(way.out), math.sin(way.out)

    def in_street(p: Pose) -> bool:
        return way.past(p) >= LENGTH_AHEAD_FT and facing(p.heading, way.out + math.pi, 10.0)

    def gone(p: Pose) -> bool:
        return way.past(p) >= 4.0 and facing(p.heading, way.out, 10.0)

    # Coming in is sought backward from the court: the same path driven the other way.
    middle = (lo + hi) / 2.0
    start = Pose(END_RUN_FT - REAR_OVERHANG_FT - 1.0, middle, math.pi)
    if not finds(whole, start, in_street, (-1,), toward=(mx + c * LENGTH_AHEAD_FT, my + s * LENGTH_AHEAD_FT)):
        return False
    slant = math.radians(SLANT_DEG)
    for dy, t in ((0.0, 0.0), *((o, a) for o in (-OFF_FT, OFF_FT) for a in (-slant, slant))):
        leave = Pose(0.5, middle + dy, t)
        stands = whole.buffer(SEAM_FT).contains(bodies(*(np.array([v]) for v in (leave.x, leave.y, leave.heading)))[0])
        if (stands or not dy) and not finds(whole, leave, gone, (1,), toward=(mx, my)):
            return False
    return True


@dataclasses.dataclass(frozen=True)
class _Parked:
    """What :func:`flats.fit.drive_bend._stall_used` reads of a way: ``way``
    with the court's ``row``, turned over where the stalls stand by the
    building (the search parks a car north of its aisle)."""

    way: _Way
    row: Row

    def _over(self, shape: Any) -> Any:
        return shape if self.row.past else affinity.scale(shape, 1.0, -1.0, origin=(0.0, 0.0))

    @property
    def mouth(self) -> tuple[float, float]:
        return self.way.mouth if self.row.past else (self.way.mouth[0], -self.way.mouth[1])

    @property
    def out(self) -> float:
        return self.way.out if self.row.past else -self.way.out

    @property
    def court(self) -> _Parked:
        return self

    def past(self, p: Pose) -> float:
        return self.way.past(p if self.row.past else Pose(p.x, -p.y, -p.heading))

    def stall(self, i: int) -> Any:
        r = self.row
        x1 = -r.start - i * r.pitch
        y0 = r.hi if r.past else r.lo - r.deep
        return self._over(box(x1 - r.wide, y0, x1, y0 + r.deep))

    def ground(self, i: int) -> Any:
        aisle = box(-self.way.length, self.row.lo, SEAM_FT, self.row.hi)
        return self._over(self.way.paved(aisle)).union(self.stall(i))


def every_stall(run: Any, parking: Any, building: Any, streets: Sequence[Line], rows: Sequence[Row]) -> bool:
    """Whether a car uses every stall of one of ``rows`` over the drive
    ``run``, driven the whole way from the street and back."""
    way = _laid(run, parking, building, streets)
    if way is None:
        return False
    for row in rows:
        parked = _Parked(way, row)
        if parked.ground(0).geom_type != "Polygon":
            continue
        # The quick look at every stall before the finer one at those it missed.
        missed = [i for i in _ends_first(row.stalls) if not _stall_used(parked, i)]
        if len(missed) < row.stalls and all(_stall_used(parked, i, fine=True, max_poses=FINE_POSES) for i in missed):
            return True
    return False


def _ends_first(stalls: int) -> tuple[int, ...]:
    return tuple(dict.fromkeys((0, stalls - 1, *range(1, stalls - 1))))


def fits(run: Any, parking: Any, building: Any, streets: Sequence[Line], rows: Sequence[Row], held: bool) -> bool:
    """Whether a car uses the court ``parking`` over ``run`` (module
    docstring); ``held``: the ledger found every stall used where ``run`` meets
    the court (:func:`flats.ingest.side_drive.mouth_open`)."""
    if held and in_two_legs(run, parking, building, streets):
        return True
    return every_stall(run, parking, building, streets, rows)


__all__ = ["Row", "every_stall", "fits", "in_two_legs"]
