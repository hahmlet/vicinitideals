"""Where the Gateway and East Corridor plan districts let the pod park, read
off the drawn plan (FACT-PDX-PLAN-DISTRICT-UNMEASURED; pdx-plan-measures,
2026-12-05).

Every Gateway and East Corridor lot the plan-district trace held
(``plan-district-unmeasured-lots.geojson``: lots with two or more street
faces, lots near a MAX line, lots near E Burnside) was held for one section
each, the location of vehicle areas:

* **Gateway, PCC 33.526.340.C** (``or/multnomah/portland/33.526.txt#L714-L726``):
  "1. Vehicle areas are not allowed between a primary structure and any
  street", except vehicle areas beside one or two Local Service Transit
  Streets on through lots, three-frontage sites and full blocks (C.1.a-b),
  and a driveway straight into parking inside the building (C.1.c); "2.
  Vehicle areas are not allowed on the portion of the site within 100 feet
  of a street that is a light rail alignment."
* **East Corridor, PCC 33.521.290.C** (``or/multnomah/portland/33.521.txt#L302-L308,L313-L338``):
  "1. Parking and loading areas are not allowed between a primary structure
  and any street" (the same two exceptions); "2. For sites with frontage on
  a light rail alignment, parking and loading areas are not allowed on the
  portion of the site within 100 feet of a light rail alignment", unless a
  building with a primary use stands between, a garage of 24 by 24 ft or
  less, or structured parking in C zones; "3.a ... driveways providing
  access from a light rail alignment are not allowed" unless it is the only
  frontage.

A vehicle area is "All the area on a site where vehicles may circulate or
park including parking areas, driveways" (33.910,
``or/multnomah/portland/33.910/33.910.030.txt#L1090``). The pod's vehicle
areas are the drawn court, its lane and the drive out to the street.

**Measured, the tight side of each:**

* *Between* is read as the screen reads it everywhere (:func:`flats.fit.draw.
  court_between`, rulings.yaml ``2026-11-08-no-front-yard-parking-silent-codes``
  and ``2026-12-05-gateway-lane-between-coordinator-call``): a vehicle area
  stands between the building and a street where, over the stretch of the
  street line both face, it comes nearer that line than the building. Every
  street line of the lot is asked -- front, side street, a through lot's far
  end, and a private road a car may come in from -- and the lane and drive as
  well as the court, in both districts (East Corridor's C.1 names parking and
  loading only, and C.3.b allows a straight driveway between; asking the lane
  can only hold more). The Local Service Transit exceptions are not taken:
  they can only allow more.
* *Within 100 ft of a light rail alignment* is read from the alignment's
  centreline (:data:`MAX_LINES`, the city's MAX Lines layer), so the 100 ft
  is taken from the farthest a street edge may sit from its centreline
  (:data:`flats.geom.corridor.CORRIDOR_REACH_FT`, 150 ft; the same reach
  33.415.300.B's 100 ft is read with, :data:`flats.geom.pdx_transit.BAN_CLEAR_FT`):
  a vehicle area :data:`BAND_FT` or more from every centreline is clear, and
  a nearer one is held, never failed (the street may be narrower; another
  placement may stand clear; a building between may excuse it in East
  Corridor). East Corridor's C.2 and C.3.a reach only sites with frontage on
  a light rail alignment, so an East Corridor lot farther than
  :data:`FRONTS_FT` from every centreline is not asked; every Gateway lot is.
  The drive within the band covers C.3.a: a drive that comes in from a light
  rail alignment lies on it.

**East Corridor's parking behind the building (FOLLOWUPS 605; rulings.yaml**
``2026-12-30-east-corridor-parking-behind-building-coordinator-call``**).**
C.2.a (``33.521/33.521.290.txt#L20``) lets surface parking "separated from a
light rail alignment by buildings containing a primary use" stand inside the
100 ft. Figure 521-2 of the same section draws how far that goes: the ground
squarely behind the building, and not the strip beside that ground, where it
says "not allowed" until 100 ft from the street. An alignment is the "public
right-of-way ... that has a light rail line in it" (33.910.030 "Light Rail
Alignment", ``33.910/33.910.030.txt#L459``), so where the lot's one street is
the only way to the rail the 100 ft starts at the lot's own street line
(:func:`rail_clear`), with :data:`RAIL_SPARE_FT` more for a line that is
traced. Its driveway is no part of a parking area (``33.910/33.910.030.txt#
L661-L662``), is allowed off the alignment where that is the only frontage
(C.3.a(2), ``33.521/33.521.290.txt#L27``) and runs straight to the parking
(C.3.b, :func:`straight_enough`). A second street, an alley, a private road,
rail anywhere but across that street, or a bent drive: held as before. Gateway
prints no such exception.

**Beside the building is between too (Steph 2026-12-05, rulings.yaml
``2026-12-05-gateway-side-drive-is-between``).** "A drive or lane from a
street, running past the side of the building to parking behind it, IS
between the building and that street" -- the between half of the
coordinator call above is overruled (the light-rail band stands). So in
Gateway a vehicle area also stands between where, in a street line's frame,
it comes nearer that line than the building's far face does
(:func:`beside_between`, past the 3 ft sliver the screen ignores
everywhere, ``2026-11-28-corner-court-sliver-3ft``). On a lot with one
street frontage (:func:`one_frontage`), no alley and no private road, every
placement brings the pod's car in past the building or parks it in front:
the code bars it outright and no measurement can clear it, so the lot is RED
(:func:`barred`; check :data:`flats.score.screen.PDX_PLAN_VEHICLE_AREA`).
Where a second street, an alley or a private road gives another way in, the
C.1.a-b exceptions or a drive from the other side may clear it, and the
miss stays the YELLOW hold. The 33.526.340.C.1.c driveway is to parking
inside the building, which the pod has none of.

**East Corridor the same as Gateway (Steph 2026-12-06, rulings.yaml**
``2026-12-06-east-corridor-hollywood-same-as-gateway``**; it replaces the
coordinator call** ``2026-12-05-east-corridor-side-court-between-coordinator-call``**).**
33.521.290.C.1 uses the same words for parking and loading areas ("not
allowed between a primary structure and any street", ``33.521.txt#L303-L304``),
so a court beside the building is between there too. Its driveways read
differently, as its text grants: C.3.b (``33.521.txt#L332-L336``) allows a
driveway between a building and a street where it is a straight line
connection to allowed parking, "not more than 20 feet longer or 120 percent
of the straight line distance from the property line to the parking",
whichever is less (:func:`straight_enough`); a lane past the side not read
straight is between. On one frontage with no alley and no private road a plan
so drawn is RED (:func:`barred`), elsewhere the miss is the YELLOW hold. That
RED says what the drawn plan does, not that no plan can: C.3.b leaves one
lawful, the court wholly behind the building with a straight driveway past
its side, and :mod:`flats.ingest.pdx_lane_past` looks for it (FOLLOWUPS 383).

**One frontage is one line (FOLLOWUPS 383; rulings.yaml**
``2026-12-23-east-corridor-whole-frontage-coordinator-call``**).** A street
front that bends is drawn in pieces, and from a short piece turned off the
rest a court square behind the building reads as beside it
(1N2E35DB  -04000). In East Corridor "beside" is read from the whole of a
lot's only frontage, end to end (:func:`whole_frontage`); a court in front of
the building from any one piece is between all the same. Gateway is read from
every piece, as before.

**A street at an angle to the building (same entry).** Where the building
stands at an angle to its street, a court squarely behind it still comes
nearer the street at one corner than the building's far corner does, and
reads as beside. Whether that is "between" no ruling says, so in East
Corridor such a court (:func:`parted`) is held YELLOW and not failed.

A lot is read here only where it lies at least :data:`flats.geom.drawn.INSIDE_SHARE`
inside the two districts' outlines together (``plan-districts.geojson``
GA and EC), so no other plan district's rule rides on its hold; the bridge
then answers the hold False and the drawn plan carries the question
(:func:`flats.ingest.quadfit.plan_parking_checked`).
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from typing import Any, Iterable, Mapping, Sequence

from flats.geom.corridor import CORRIDOR_REACH_FT
from flats.geom.drawn import INSIDE_SHARE
from flats.rules.loader import AREAS_ROOT

#: The bridge's layer id for Portland.
SERVES = "or/multnomah/portland"
#: The hold this module answers.
FACT = "pdx_plan_district_unmeasured"
#: The plan district outlines (BPS_Zoning_Code_Layers layer 0), under
#: ``flats/config/areas``.
DISTRICTS = "or/multnomah/portland/plan-districts.geojson"
#: The city's MAX Lines layer (Portland Maps Public/Transit/MapServer/4),
#: under ``flats/config/areas``.
MAX_LINES = "or/multnomah/portland/max-lines.geojson"

GATEWAY = "GA"
EAST_CORRIDOR = "EC"
#: The districts read here, by ``PLDIST``.
READ = (GATEWAY, EAST_CORRIDOR)
#: Each district's held words.
QUOTES = {
    GATEWAY: "or/multnomah/portland/33.526.txt#L714-L726",
    EAST_CORRIDOR: "or/multnomah/portland/33.521.txt#L302-L308,L313-L338",
}
NAMES = {GATEWAY: "Gateway (PCC 33.526.340.C)", EAST_CORRIDOR: "East Corridor (PCC 33.521.290.C)"}

#: The code's 100 ft from a light rail alignment.
BAN_FT = 100.0
#: Read from the centreline: the 100 ft past the widest a street may sit
#: from it.
BAND_FT = BAN_FT + CORRIDOR_REACH_FT
#: An East Corridor lot this far or farther from every MAX centreline fronts
#: no light rail alignment.
FRONTS_FT = CORRIDOR_REACH_FT

#: How far past the 100 ft East Corridor's parking stands clear of the street
#: line (:func:`rail_clear`): that line is traced, not surveyed.
RAIL_SPARE_FT = 1.0
#: The most of a court that may read inside the 100 ft and past the ground
#: behind the building (sq ft): drawn rings are rounded to a tenth of a foot.
RAIL_SLIVER_SQFT = 2.0

#: A vehicle area nearer a street than the building's far face by less than
#: this is not read beside-between (rulings.yaml
#: ``2026-11-28-corner-court-sliver-3ft``; the sliver a street a degree or
#: two off square leaves).
SIDE_SLIVER_FT = 3.0
#: Street lines whose bearings stay this close to one another, joined end to
#: end, are one frontage (a curved or kinked street front drawn in pieces); a
#: corner's side street turns about 90 degrees.
ONE_FRONTAGE_TURN_DEG = 45.0
#: 33.521.290.C.3.b: "not more than 20 feet longer or 120 percent of the
#: straight line distance from the property line to the parking or loading
#: area, whichever is less" (``33.521.txt#L332-L336``).
STRAIGHT_EXTRA_FT = 20.0
STRAIGHT_RATIO = 1.2
#: A lane drawn as a rectangle fills this share or more of its smallest
#: enclosing rectangle; a bent lane does not.
STRAIGHT_FILL = 0.9
#: Drawn rings are rounded to a tenth of a foot (:func:`parted`).
PARTED_TOL_FT = 0.2
#: The rulings.yaml entries this module rests on.
STEPH_RULING = "2026-12-05-gateway-side-drive-is-between"
EC_CALL = "2026-12-05-east-corridor-side-court-between-coordinator-call"
#: Steph's ruling that replaced the East Corridor and Hollywood coordinator
#: calls: "Same as Gateway (red)".
SAME_AS_GATEWAY = "2026-12-06-east-corridor-hollywood-same-as-gateway"
#: The coordinator call for East Corridor's one frontage.
EC_WHOLE = "2026-12-23-east-corridor-whole-frontage-coordinator-call"
#: The coordinator call for its parking inside the 100 ft, behind the building.
EC_BEHIND = "2026-12-30-east-corridor-parking-behind-building-coordinator-call"


@lru_cache(maxsize=None)
def outlines(file: str = DISTRICTS) -> Mapping[str, Any]:
    """The outline of each district in :data:`READ`, one shapely geometry
    each, EPSG:2913."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    parts: dict[str, list[Any]] = {k: [] for k in READ}
    for f in data["features"]:
        key = (f.get("properties") or {}).get("PLDIST")
        if key in parts:
            parts[key].append(shape(f["geometry"]).buffer(0))
    return {k: unary_union(v) for k, v in parts.items() if v}


@lru_cache(maxsize=None)
def max_lines(file: str = MAX_LINES) -> Any:
    """Every MAX centreline, one shapely geometry, EPSG:2913."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    return unary_union([shape(f["geometry"]) for f in data["features"]])


def district_of(lot_geom: Any, districts: Mapping[str, Any] | None = None) -> str:
    """The district (:data:`GATEWAY` or :data:`EAST_CORRIDOR`) ``lot_geom``
    is read in, or "" where it lies less than
    :data:`~flats.geom.drawn.INSIDE_SHARE` inside the two together (a lot
    with ground in another plan district, or none) or has no shape. A lot in
    both takes the one holding more of it; both read alike."""
    if lot_geom is None or lot_geom.is_empty or lot_geom.area <= 0:
        return ""
    districts = outlines() if districts is None else districts
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    shares = {k: lot.intersection(a).area / lot.area for k, a in districts.items()}
    if not shares or sum(shares.values()) < INSIDE_SHARE:
        return ""
    return max(shares, key=lambda k: shares[k])


def _framed(line: tuple[float, float, float, float], *shapes: Any) -> list[Any]:
    """``shapes`` turned into ``line``'s own frame: along it from its first
    end, and out from it, flipped so the first shape stands on the positive
    side."""
    from shapely import affinity

    x1, y1, x2, y2 = line
    turn = -math.degrees(math.atan2(y2 - y1, x2 - x1))
    out = [affinity.rotate(affinity.translate(g, -x1, -y1), turn, origin=(0.0, 0.0)) for g in shapes]
    if out and out[0].centroid.y < 0:
        out = [affinity.scale(g, 1.0, -1.0, origin=(0.0, 0.0)) for g in out]
    return out


def beside_between(
    building: Any,
    part: Any,
    lines: Sequence[tuple[float, float, float, float]],
    sliver: float = SIDE_SLIVER_FT,
) -> bool:
    """Whether ``part`` stands between ``building`` and one of the street
    ``lines`` as Steph read Gateway (rulings.yaml ``2026-12-05-gateway-side-
    drive-is-between``): in the line's frame, out from it into the lot, the
    part comes nearer the line than the building's far face by more than
    ``sliver`` -- in front of the building, or beside it, as a lane running
    past its side to a court behind does. A part wholly behind the
    building's far face is not between."""
    if building is None or building.is_empty or part is None or part.is_empty:
        return False
    for line in lines:
        x1, y1, x2, y2 = line
        if math.hypot(x2 - x1, y2 - y1) <= 1.0:
            continue
        b, p = _framed(line, building, part)
        if p.bounds[3] > 0.0 and max(p.bounds[1], 0.0) < b.bounds[3] - sliver:
            return True
    return False


def one_frontage(lines: Sequence[tuple[float, float, float, float]]) -> bool:
    """Whether the street ``lines`` are one street frontage: joined end to
    end into one line whose pieces all run within
    :data:`ONE_FRONTAGE_TURN_DEG` of the first. A corner (a side street),
    a through lot (two fronts apart) or no street line at all is not."""
    from shapely.geometry import LineString
    from shapely.ops import linemerge

    pieces = [(x1, y1, x2, y2) for x1, y1, x2, y2 in lines if math.hypot(x2 - x1, y2 - y1) > 1e-6]
    if not pieces:
        return False
    first = math.atan2(pieces[0][3] - pieces[0][1], pieces[0][2] - pieces[0][0])
    for x1, y1, x2, y2 in pieces:
        turn = abs(math.degrees(math.atan2(y2 - y1, x2 - x1) - first)) % 180.0
        if min(turn, 180.0 - turn) > ONE_FRONTAGE_TURN_DEG:
            return False
    merged = linemerge([LineString([(x1, y1), (x2, y2)]) for x1, y1, x2, y2 in pieces])
    return merged.geom_type == "LineString"


def whole_frontage(
    lines: Sequence[tuple[float, float, float, float]]
) -> tuple[float, float, float, float] | None:
    """The street ``lines`` of :func:`one_frontage` as the one line from
    their joined run's one end to its other, or None where they are not one
    frontage or their ends all but meet."""
    from shapely.geometry import LineString
    from shapely.ops import linemerge

    if not one_frontage(lines):
        return None
    run = linemerge([
        LineString([(x1, y1), (x2, y2)]) for x1, y1, x2, y2 in lines if math.hypot(x2 - x1, y2 - y1) > 1e-6
    ])
    (x1, y1), (x2, y2) = run.coords[0][:2], run.coords[-1][:2]
    return (x1, y1, x2, y2) if math.hypot(x2 - x1, y2 - y1) > 1.0 else None


def _beside_lines(
    district: str, lines: Sequence[tuple[float, float, float, float]]
) -> Sequence[tuple[float, float, float, float]]:
    """The lines "beside the building" is read from: every piece, but in East
    Corridor the whole of a lot's one frontage (module docstring)."""
    whole = whole_frontage(lines) if district == EAST_CORRIDOR else None
    return lines if whole is None else (whole,)


def parted(building: Any, court: Any, lines: Sequence[tuple[float, float, float, float]]) -> bool:
    """Whether the line of ``building``'s rear wall -- the one looking away
    from the whole of the one frontage ``lines`` are, to within 45 degrees --
    has ``court`` wholly on its far side and every street line wholly on its
    near one: the court squarely behind the building, though the street runs
    at an angle to the two and the court's near corner stands nearer it than
    the building's far one. Neither beside the building nor read as behind it
    by anyone: held, not failed (module docstring)."""
    whole = whole_frontage(lines)
    if whole is None or building is None or building.is_empty or court is None or court.is_empty:
        return False
    b, c, *streets = _framed(whole, building, court, *(_line(ln) for ln in lines))
    ring = list(b.minimum_rotated_rectangle.exterior.coords)[:4]
    mid = b.centroid
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        long = math.hypot(x2 - x1, y2 - y1)
        if long <= 0:
            return False
        nx, ny = (y2 - y1) / long, -(x2 - x1) / long
        if nx * (mid.x - x1) + ny * (mid.y - y1) > 0:
            nx, ny = -nx, -ny
        if ny <= math.cos(math.radians(45.0)):
            continue

        def off(shape: Any, x1: float = x1, y1: float = y1, nx: float = nx, ny: float = ny) -> list[float]:
            points = shape.exterior.coords if shape.geom_type == "Polygon" else shape.coords
            return [nx * (p[0] - x1) + ny * (p[1] - y1) for p in points]

        return min(off(c)) >= -PARTED_TOL_FT and all(max(off(st)) <= PARTED_TOL_FT for st in streets)
    return False


def _line(line: tuple[float, float, float, float]) -> Any:
    from shapely.geometry import LineString

    return LineString([line[:2], line[2:]])


def straight_enough(
    lane: Any, court: Any, lines: Sequence[tuple[float, float, float, float]]
) -> bool:
    """Whether ``lane`` reads as East Corridor's straight line connection
    (33.521.290.C.3.b, ``33.521.txt#L332-L336``) from a street line it
    touches to ``court``: drawn straight (it fills at least
    :data:`STRAIGHT_FILL` of its smallest enclosing rectangle) and no longer
    than the less of 20 ft more and 120 percent of the straight line
    distance from that line to the court. A lane touching no street line,
    or with no court, is not read straight."""
    from shapely.geometry import LineString

    if lane is None or lane.is_empty or court is None or court.is_empty:
        return False
    run = lane.difference(court)
    if run.is_empty or run.area <= 0:
        return True
    box_ = run.minimum_rotated_rectangle
    if box_.area <= 0 or run.area / box_.area < STRAIGHT_FILL:
        return False
    corners = list(box_.exterior.coords)[:4]
    sides = [math.dist(corners[i], corners[(i + 1) % 4]) for i in range(4)]
    length = max(sides)
    for x1, y1, x2, y2 in lines:
        street = LineString([(x1, y1), (x2, y2)])
        if lane.distance(street) > 1.0:
            continue
        far = court.distance(street)
        if far > 0 and length <= min(far + STRAIGHT_EXTRA_FT, STRAIGHT_RATIO * far) + 1e-6:
            return True
    return False


def rail_clear(
    building: Any, court: Any, lines: Sequence[tuple[float, float, float, float]], rail: Any
) -> bool:
    """Whether East Corridor's C.2 lets ``court`` stand where it does (module
    docstring): every part of it is squarely behind ``building`` from the one
    frontage ``lines`` are, or :data:`BAN_FT` and :data:`RAIL_SPARE_FT` from
    that frontage. False where the lines are not one frontage, or where any
    rail near enough to ask about is not across it."""
    import shapely
    from shapely import affinity
    from shapely.geometry import box

    whole = whole_frontage(lines)
    if whole is None or building is None or building.is_empty or court is None or court.is_empty:
        return False
    b, c, near, *streets = _framed(
        whole, building, court, rail.intersection(court.buffer(BAND_FT)), *(_line(ln) for ln in lines)
    )
    reach = BAN_FT + RAIL_SPARE_FT
    if not near.is_empty and near.bounds[3] > min(st.bounds[1] for st in streets):
        return False
    x0, _, x1, y1 = c.bounds
    inside = c.intersection(
        shapely.union_all([box(x0 - 1.0, -reach, x1 + 1.0, reach), *(st.buffer(reach) for st in streets)])
    )
    far = affinity.translate(b, 0.0, max(y1, b.bounds[3]) + 1.0)
    # A building's drawn outline is a rectangle: what is straight back of it is
    # the hull of itself and itself moved back.
    return inside.difference(shapely.union_all([b, far]).convex_hull).area <= RAIL_SLIVER_SQFT


def connection(parts: Iterable[tuple[str, Any]]) -> Any | None:
    """The drawn run from the street to the court: every vehicle area that
    is not the court (the lane and the drive out to the street), joined, as
    C.3.b asks of the driveway whole; None where there is none."""
    from shapely.ops import unary_union

    runs = [p for n, p in parts if n != "court" and p is not None and not p.is_empty]
    return unary_union(runs) if runs else None


def barred(
    district: str,
    building: Any,
    parts: Iterable[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
    *,
    alley: bool,
    private_road: bool,
) -> list[str]:
    """What makes a Gateway or East Corridor plan fail outright under
    33.526.340.C.1 / 33.521.290.C.1 read as Steph read them (rulings.yaml
    ``2026-12-05-gateway-side-drive-is-between``,
    ``2026-12-06-east-corridor-hollywood-same-as-gateway``): a vehicle area
    between the building and a street, on a lot whose ``street_lines`` are
    :func:`one_frontage` with no alley and no private road. The C.1.a-b
    exceptions need two or more frontages, and in Gateway every placement
    there parks the car in front of the building or brings it in past its
    side: C.1.c's driveway serves parking inside the building, which the pod
    has none of. East Corridor's C.3.b grants a straight driveway between
    (``33.521.txt#L332-L336``): there a lane or drive counts only where it is
    not :func:`straight_enough` to the court, its court counts as in Gateway,
    and what is named is this plan's miss, not every plan's. Empty where the
    lot is not so placed or nothing is between."""
    from flats.fit.draw import court_between

    if district not in READ or alley or private_road or not one_frontage(street_lines):
        return []
    parts = list(parts)
    court = next((p for n, p in parts if n == "court" and p is not None and not p.is_empty), None)
    straight = district == EAST_CORRIDOR and straight_enough(connection(parts), court, street_lines)
    beside = _beside_lines(district, street_lines)
    out: list[str] = []
    for name, part in parts:
        if part is None or part.is_empty:
            continue
        if not (court_between(building, part, street_lines) or beside_between(building, part, beside)):
            continue
        if straight and name != "court":
            continue
        if (
            name == "court" and district == EAST_CORRIDOR and not court_between(building, part, street_lines)
            and parted(building, part, street_lines)
        ):
            continue
        out.append(f"the {name} stands between the building and the lot's only street")
    return out


def misses(
    district: str,
    lot_geom: Any,
    building: Any,
    parts: Iterable[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
    rail: Any | None = None,
    *,
    only_street: bool = False,
    parked: Any | None = None,
) -> list[str]:
    """What keeps the drawn vehicle areas ``parts`` (named shapely polygons:
    court, lane, drive) from being read clear of ``district``'s location
    rules, around ``building`` on ``lot_geom``; empty where they are clear.
    ``rail`` is the MAX centrelines (:func:`max_lines` when None; an empty
    shape asks nothing of them). ``only_street``: the lot has no alley and no
    private road, so that street lines of one frontage are its only one
    (:func:`rail_clear`). ``parked``: the part of the court that is paved,
    where the caller knows it; the court whole where it is None."""
    from flats.fit.draw import court_between

    rail = max_lines() if rail is None else rail
    asks_rail = district == GATEWAY or (
        lot_geom is not None and not lot_geom.is_empty and lot_geom.distance(rail) < FRONTS_FT
    )
    parts = list(parts)
    court = next((p for n, p in parts if n == "court" and p is not None and not p.is_empty), None)
    straight = district == EAST_CORRIDOR and straight_enough(connection(parts), court, street_lines)
    beside = _beside_lines(district, street_lines)
    if asks_rail and district == EAST_CORRIDOR and only_street and straight:
        asks_rail = not rail_clear(building, court if parked is None else parked, street_lines, rail)
    out: list[str] = []
    for name, part in parts:
        if part is None or part.is_empty:
            continue
        if street_lines and court_between(building, part, street_lines):
            out.append(f"the {name} stands between the building and a street")
        elif street_lines and district == GATEWAY and beside_between(building, part, beside):
            out.append(f"the {name} stands beside the building between it and a street ({STEPH_RULING})")
        elif street_lines and district == EAST_CORRIDOR and beside_between(building, part, beside):
            if name == "court" and parted(building, part, street_lines):
                out.append(
                    f"the {name} stands squarely behind the building, whose street runs at an angle to it, and one "
                    f"corner of the {name} is nearer that street than the building's far corner: not read ({EC_WHOLE})"
                )
            elif name == "court":
                out.append(f"the {name} stands beside the building between it and a street ({SAME_AS_GATEWAY})")
            elif not straight:
                out.append(
                    f"the {name} runs beside the building between it and a street and is not read as "
                    f"33.521.290.C.3.b's straight line connection ({SAME_AS_GATEWAY})"
                )
        if asks_rail:
            gap = part.distance(rail)
            if gap < BAND_FT:
                out.append(
                    f"the {name} is {gap:.0f} ft from a MAX centreline, within {BAND_FT:g} ft "
                    f"({BAN_FT:g} ft from the street edge, read from the centreline)"
                )
    return out


__all__ = [
    "BAND_FT",
    "BAN_FT",
    "DISTRICTS",
    "EAST_CORRIDOR",
    "EC_BEHIND",
    "EC_CALL",
    "EC_WHOLE",
    "FACT",
    "FRONTS_FT",
    "GATEWAY",
    "MAX_LINES",
    "NAMES",
    "ONE_FRONTAGE_TURN_DEG",
    "SAME_AS_GATEWAY",
    "QUOTES",
    "RAIL_SPARE_FT",
    "READ",
    "SERVES",
    "SIDE_SLIVER_FT",
    "STEPH_RULING",
    "STRAIGHT_EXTRA_FT",
    "STRAIGHT_FILL",
    "STRAIGHT_RATIO",
    "barred",
    "beside_between",
    "connection",
    "district_of",
    "max_lines",
    "misses",
    "one_frontage",
    "outlines",
    "parted",
    "rail_clear",
    "straight_enough",
    "whole_frontage",
]
