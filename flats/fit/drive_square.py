"""How square a drawn drive meets its street, and the same drive drawn square
(FOLLOWUPS 505).

Some places print the angle a driveway meets the street at
(``flats/config/drive_angle.yaml``). The drawn drive runs along one of the
building's two axes, so a building stood askew to the street brings its drive
in at a slant. Pure geometry over the drawing's rings; it colours nothing.

* :func:`off_square_deg` measures it: the drive's own bearing (the axis it
  leaves the parking along) against the street line it comes in over. Where the
  mouth takes in more than one piece of a line that bends, the street there is
  the chord across the mouth.
* :func:`squared` draws the same drive again to leave the street square: on
  from the parking the way it ran, then one turn, then straight out to the line
  at a right angle, as wide as ever and wholly on the lot. Whether a car
  takes the turn is :mod:`flats.fit.drive_bend`'s question.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Iterator, Sequence
from typing import Any

import shapely
from shapely import affinity
from shapely.geometry import LineString, Point

from flats.geom.edges import bearing_deg, bearing_delta

Line = tuple[float, float, float, float]

#: A drawn ring is rounded to a tenth of a foot and may stop this short of its
#: street line (:data:`flats.fit.front_drive.LINE_FT`).
LINE_FT = 0.5
#: Two pieces of street line this near are one mouth, and turn no more than
#: this between them: past it they are two streets' lines.
JOIN_FT, JOIN_TURN_DEG = 0.6, 45.0
#: Less street line than this under a drive is a graze, not a mouth, feet.
GRAZE_FT = 0.3
#: How near the parking the end of a drive that leaves it stands, feet.
SEAM_FT = 0.3
#: A lane run on starts this far off the drawn lane or nearer, feet (rounding
#: and the strip it is swept along); a drive further off reaches no parking.
GAP_FT = 1.0
#: The least a drive drawn square runs square, both its edges, before its turn:
#: a tire's length and more on the lot past the line. No code prints one.
SQUARE_FT = 3.0
#: Its width is read across it this far in from the line, feet, and may fall
#: short by the rounding of a ring: a side lot line may not cut it narrower.
ACROSS_FT, NARROW_FT = (1.0, SQUARE_FT), 0.2
#: Where along the drive the turn is tried, feet apart.
STEP_FT = 2.0
#: Longer than any drive, feet.
REACH_FT = 1000.0
#: Ground off the lot, or under the building, a drive may touch: the rounding
#: of a ring, square feet and feet.
OFF_SQFT, OFF_FT = 2.0, 0.6


@dataclasses.dataclass(frozen=True)
class Mouth:
    """Where a drive comes in: the middle of it on the street line, the
    street's bearing there and how much of the line it takes."""

    x: float
    y: float
    street_deg: float
    length_ft: float


def mouth(run: Any, streets: Sequence[Line]) -> Mouth | None:
    """Where ``run`` meets ``streets``; None where it meets none."""
    near = run.buffer(LINE_FT)
    met = []
    for line in streets:
        on = near.intersection(LineString((line[:2], line[2:])))
        if on.length > GRAZE_FT:
            met.append((on.length, bearing_deg(*line), on))
    if not met:
        return None
    met.sort(key=lambda m: -m[0])
    mine, rest = [met[0]], met[1:]
    grown = True
    while grown:
        grown = False
        for piece in list(rest):
            turned = bearing_delta(piece[1], met[0][1]) > JOIN_TURN_DEG
            if not turned and any(piece[2].distance(m[2]) < JOIN_FT for m in mine):
                mine.append(piece)
                rest.remove(piece)
                grown = True
    points = [c[:2] for m in mine for part in shapely.get_parts(m[2]) for c in part.coords]
    a, b = max(((p, q) for p in points for q in points), key=lambda ends: math.dist(*ends))
    street = met[0][1] if len(mine) == 1 else bearing_deg(*a, *b)
    return Mouth((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, street, sum(m[0] for m in mine))


def drive_deg(run: Any, parking: Any, building: Any) -> float | None:
    """The bearing the straight drive ``run`` leaves ``parking`` along: the one
    of ``building``'s two axes square to the edge they share. None where they
    share none: the drive reaches no parking, and nothing is read of it."""
    if (gap := run.distance(parking)) > GAP_FT:
        return None
    a, b = list(building.exterior.coords)[:2]
    axis, at = bearing_deg(*a, *b), building.centroid

    def bounds(shape: Any) -> tuple[float, float]:
        x0, y0, x1, y1 = affinity.rotate(shape, -axis, origin=at).bounds
        return x1 - x0, y1 - y0

    out = [p for p in shapely.get_parts(run.difference(parking)) if p.area > GRAZE_FT]
    if not out:
        # The parking stands on the line: its last half foot is the drive.
        along, across = bounds(run)
        return axis if along < across else axis + 90.0
    shared = shapely.union_all(out).boundary.intersection(parking.buffer(gap + SEAM_FT))
    if shared.is_empty:
        return None
    along, across = bounds(shared)
    return axis if along <= across else axis + 90.0


def off_square_deg(run: Any, parking: Any, building: Any, streets: Sequence[Line]) -> float | None:
    """How far off a right angle the straight drive ``run`` meets its street,
    degrees; None where it meets none, or leaves no parking."""
    at = mouth(run, streets)
    if at is None or (deg := drive_deg(run, parking, building)) is None:
        return None
    return 90.0 - bearing_delta(deg, at.street_deg)


def squared(
    run: Any, parking: Any, building: Any, land: Any, streets: Sequence[Line], wide: float, straight_ft: float = 0.0
) -> Iterator[Any]:
    """The straight drive ``run``, ``wide`` across, drawn to meet its street
    square (module docstring), each place its turn may stand, the one nearest
    the parking first: the longest square stretch. Its first ``straight_ft``
    off the parking stay as they were, a widening at the court's end included."""
    at, deg = mouth(run, streets), drive_deg(run, parking, building)
    if at is None or deg is None:
        return
    turn = math.radians(90.0 - bearing_delta(deg, at.street_deg))
    if turn <= 0.0 or turn > math.pi / 3:
        return
    # Out along the drive, and out square to the street, both away from the parking.
    ux, uy = away(deg, at, parking)
    nx, ny = away(at.street_deg + 90.0, at, parking)
    if ux * nx + uy * ny <= 0.0:
        return
    back = LineString(((at.x - ux * REACH_FT, at.y - uy * REACH_FT), (at.x, at.y)))
    met = [c for part in shapely.get_parts(parking.intersection(back)) for c in getattr(part, "coords", ())]
    if not met:
        return
    length = min(math.dist((at.x, at.y), c[:2]) for c in met)
    half, corner = wide / 2.0, (wide / 2.0) * math.tan(turn / 2.0)
    ground = shapely.make_valid(land)
    room = ground.buffer(OFF_FT, join_style="mitre")
    street = shapely.union_all([LineString((s[:2], s[2:])) for s in streets])
    kept = None
    if straight_ft:
        ends = [(at.x - ux * d, at.y - uy * d) for d in (length, length - straight_ft)]
        kept = run.intersection(LineString(ends).buffer(REACH_FT, cap_style="flat"))
    before = straight_ft + corner
    while before < length:
        left = (length - before) * math.cos(turn)
        if left - corner < SQUARE_FT:
            return
        px, py = at.x - ux * (length - before), at.y - uy * (length - before)
        first = (px - ux * (before + SEAM_FT), py - uy * (before + SEAM_FT))
        last = (px + nx * (left + 2 * wide), py + ny * (left + 2 * wide))
        before += STEP_FT
        way = LineString((first, (px, py), last)).buffer(half, cap_style="flat", join_style="mitre")
        way = way if kept is None else way.union(kept)
        cut = shapely.get_parts(way.intersection(room))
        parts = [p for p in cut if p.area > 0.0 and p.distance(Point(px, py)) < half]
        drive = shapely.union_all(parts) if parts else None
        if drive is None or drive.geom_type != "Polygon":
            continue
        # Cut at the street line itself, its whole width on it, and off nothing else.
        end = mouth(drive, streets)
        if end is None or end.length_ft < wide - OFF_FT or bearing_delta(end.street_deg, at.street_deg) > 1.0:
            continue
        lost = way.difference(room)
        inside = [p for p in shapely.get_parts(lost) if p.area > OFF_SQFT and p.distance(street) > OFF_FT + LINE_FT]
        if inside or drive.intersection(building).area > OFF_SQFT:
            continue
        drive = max(shapely.get_parts(drive.intersection(ground)), key=lambda p: p.area, default=None)
        if drive is not None and drive.geom_type == "Polygon" and _wide_at_the_street(drive, at, (nx, ny), wide):
            yield drive


def _wide_at_the_street(drive: Any, at: Mouth, out: tuple[float, float], wide: float) -> bool:
    """Whether ``drive`` is ``wide`` across where it comes in at ``at``, the
    street lying ``out`` from the lot."""
    (nx, ny), far = out, 2 * wide
    for back in ACROSS_FT:
        x, y = at.x - nx * back, at.y - ny * back
        across = LineString(((x - ny * far, y + nx * far), (x + ny * far, y - nx * far)))
        if across.intersection(drive).length < wide - NARROW_FT:
            return False
    return True


def away(deg: float, at: Mouth, parking: Any) -> tuple[float, float]:
    """The bearing ``deg`` as a step out from ``parking`` toward the mouth ``at``."""
    x, y = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    c = parking.centroid
    return (x, y) if (at.x - c.x) * x + (at.y - c.y) * y >= 0.0 else (-x, -y)


__all__ = ["Mouth", "SQUARE_FT", "away", "drive_deg", "mouth", "off_square_deg", "squared"]
