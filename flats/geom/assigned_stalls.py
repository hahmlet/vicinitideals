"""Stalls beside their own units, measured on the drawn plan (Hillsboro
12.50.360.A.2; Steph 2026-12-06, rulings.yaml
``2026-12-06-hillsboro-assigned-stalls``).

Hillsboro's parking design section reaches middle housing only "where
parking is provided in common parking areas", which are "for the shared use
of more than 2 dwelling units"
(``or/washington/hillsboro/12.50/12.50.360.txt#L7-L8``), and "Parking that is
provided to dwellings in individual garages, carports, or spaces, which are
adjacent and assigned to individual units, is subject only to the standards
of Subsection 12.50.360.C. regarding parking space dimensions" (#L9). So
four stalls, each beside its own townhouse and assigned to it, owe neither
F.3's planted perimeter strip nor F.4's planting islands.

**What "adjacent" is.** The code's own definition speaks to buildings or uses
on separate lots: "Adjacent. Buildings or uses are adjacent to each other if
they are sited on abutting parcels or lots, or across a street or alley, and
are not separated from each other by existing or planned intervening
buildings" (``or/washington/hillsboro/cdc.12.01.general.txt#L456-L458``). It
states no distance for a stall and a unit on the same lot. Kept from it: no
building between the stall and its unit. Added, a COORDINATOR CALL (lane
rulings-1205-strip, 2026-12-06), not code and not a Steph ruling: the stall
stands within its own unit's stretch of wall, facing it across no more than
:data:`ADJACENT_GAP_FT` -- the walk the screen already keeps between every
wall and the first stall (``Parking.building_gap_ft``) -- or, where the
screen's stair-room pass keeps room for the unit's precast steps
(:class:`flats.designs.model.StairRoom` ``court_ft``), no further than those
steps run out: the unit's own steps are not a building, so they do not
separate the stall from it in the definition's sense. A stall further off
than that, or beside a neighbour's stretch of wall, is not adjacent here.

**Measured on the drawing.** :func:`stalls_adjacent` reads the plan the
screen drew (:meth:`flats.fit.draw.Drawing.to_json`): the building's long
faces are the units' faces, cut into equal stretches, one per unit. The
assigned layout takes the face the drawn court stands against and spreads
the row along it, a stall (or the unit's share of stalls) inside each
unit's stretch, with the walk, the stall depth and the aisle behind it the
whole length of the face. Every foot of that band must stand on ground the
drawn plan already holds -- the room the fit found, the drawn court or the
drawn lane -- so nothing is paved where no check looked. Anything the
drawing does not say (no court, no building, a gap wider than the walk, a
unit stretch too short for its stalls) is not adjacent: the strip and the
islands stay owed, the conservative answer.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

#: The furthest a stall may face its own unit's wall and still be read as
#: adjacent to it: the walk the screen keeps between every wall and the first
#: stall (``flats.designs.model.Parking.building_gap_ft``, 5 ft). A
#: COORDINATOR CALL (lane rulings-1205-strip, 2026-12-06): Hillsboro's
#: definition of "adjacent" (cdc.12.01.general.txt#L456-L458) states no
#: distance for parts of one lot.
ADJACENT_GAP_FT = 5.0

#: A drawn ring is rounded to a tenth of a foot and the raster's cell is half
#: a foot: ground this near the band is the band's.
TOL_FT = 0.6

#: Band area off the drawn ground that is still rounding, per foot of face.
SLIVER_SQFT_PER_FT = 0.5


def _poly(ring: Any) -> Polygon | None:
    if not ring or len(ring) < 4:
        return None
    try:
        p = Polygon(ring)
    except (TypeError, ValueError):
        return None
    if not p.is_valid:
        p = p.buffer(0)
    return None if p.is_empty else p


def _long_faces(building: Polygon) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The building's two long faces, as the corners of its rectangle."""
    rect = building.minimum_rotated_rectangle
    pts = list(rect.exterior.coords)[:4]
    edges = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    lengths = [math.dist(a, b) for a, b in edges]
    longest = max(lengths)
    return [e for e, n in zip(edges, lengths) if n >= longest - TOL_FT]


def _band(
    face: tuple[tuple[float, float], tuple[float, float]], centre: tuple[float, float], deep_ft: float
) -> Polygon:
    """The ground ``deep_ft`` out from ``face``, away from the building."""
    (x1, y1), (x2, y2) = face
    length = math.dist(face[0], face[1])
    nx, ny = (y2 - y1) / length, -(x2 - x1) / length
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    if (centre[0] - mx) * nx + (centre[1] - my) * ny > 0:
        nx, ny = -nx, -ny
    return Polygon(
        [(x1, y1), (x2, y2), (x2 + nx * deep_ft, y2 + ny * deep_ft), (x1 + nx * deep_ft, y1 + ny * deep_ft)]
    )


def stalls_adjacent(
    drawing: Mapping[str, Any] | None,
    *,
    units: int,
    stalls: int,
    stall_ft: float,
    stall_depth_ft: float,
    aisle_ft: float,
    gap_ft: float,
    steps_ft: float = 0.0,
) -> bool:
    """Whether the drawn plan can park ``stalls`` cars each beside its own
    unit (Hillsboro 12.50.360.A.2), every stall facing its unit's stretch of
    a long face across at most :data:`ADJACENT_GAP_FT` (or the ``steps_ft``
    the unit's own steps are kept, where deeper), with the aisle behind
    the whole row, on ground the drawing already holds. False wherever the
    drawing does not say: never a pass on a guess."""
    if not drawing or not drawing.get("fits"):
        return False
    if units <= 0 or stalls <= 0 or stall_ft <= 0 or stall_depth_ft <= 0 or aisle_ft < 0:
        return False
    if gap_ft > max(ADJACENT_GAP_FT, steps_ft) + 1e-9:
        return False
    building = _poly(drawing.get("building"))
    court = _poly(drawing.get("court"))
    if building is None or court is None:
        return False
    ground_parts = [g for g in (_poly(drawing.get(k)) for k in ("room", "court", "lane")) if g is not None]
    ground = unary_union(ground_parts).buffer(TOL_FT)
    per_unit = math.ceil(stalls / units)
    centre = (building.centroid.x, building.centroid.y)
    deep = gap_ft + stall_depth_ft + aisle_ft
    for face in _long_faces(building):
        length = math.dist(face[0], face[1])
        if per_unit * stall_ft > length / units + 1e-9:
            return False
        # The face the drawn court stands against: the court reaches the
        # walk's edge of the band, not merely some corner of it.
        if court.distance(LineString(face)) > gap_ft + TOL_FT:
            continue
        band = _band(face, centre, deep)
        if court.intersection(band).area <= TOL_FT * length:
            continue
        if band.difference(ground).area <= SLIVER_SQFT_PER_FT * length and not band.intersects(
            building.buffer(-TOL_FT)
        ):
            return True
    return False
