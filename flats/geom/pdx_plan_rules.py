"""The smaller Portland plan districts' rules on the drawn plan
(FACT-PDX-PLAN-DISTRICT-UNMEASURED; pdx-plan-measures-2, 2026-12-05).

:mod:`flats.geom.pdx_plan_parking` measures Gateway and East Corridor. This
module measures the rest of the districts the plan-district trace holds
(``plan-district-unmeasured-lots.geojson``), each by its own rule, and says
for each lot whether every rule the trace holds it for is now answered
(:func:`answers`). Where it is, the bridge answers the hold False
(:func:`flats.ingest.quadfit._plan_parking`) and the drawn plan carries the
question (:func:`flats.ingest.quadfit.plan_parking_checked`); a miss is
MEASURE-PDX-PLAN-RULE, YELLOW, never RED. Where it is not, the hold stays and
the reason is said here.

**Northwest (33.562).** The trace holds CM2 lots, CM3 lots near a main
street or the streetcar, lots on one with two or more street faces or over
10,000 sq ft, and the Map 562-4 0 ft height area.

* 220.B, the 1.5 to 1 minimum FAR (``33.562.txt#L180-L186``): read in the
  zone file as a ``min_far`` variant on two drawn areas
  (``northwest-min-far-cm2.geojson``, ``northwest-min-far-cm3.geojson``), so
  the screen's minimum-FAR check measures it (YELLOW where more pods could
  meet it, RED where clearly not: rulings.yaml
  2026-11-04-min-floor-area-more-pods).
* 240.E, location of parking on sites over 10,000 sq ft with frontage on a
  main street or the streetcar (``#L310-L321``): surface parking only where
  separated from that frontage "by buildings that meet the ground floor active
  use standard of Subsection D", whose first standard is 12 ft from floor to
  the structure above (``#L301``). The pod's ground storey is 9 ft 2 in, so
  its building never separates: every such site is a miss (held, never RED:
  that the residential exemption from D until 2029 (``#L302-L303``) does not
  make the pod's building one that "meets" D is the reading taken, the tight
  one).
* 240.F, no motor vehicle access from a main street or the streetcar unless
  the site has no other street frontage (``#L322-L324``): :func:`access_misses`.
* 210 heights (Map 562-4): every Northwest height is 45 ft or more, or the
  base zone's, except two 0 ft open-space areas on the Good Samaritan campus
  (``northwest-zero-height.geojson``). A lot touching one keeps the hold.
* 100.B (residential at most 20 percent, Map 562-2) is its own drawn area,
  ``northwest_residential_limited`` (RED inside, YELLOW cut); nothing rides
  the hold for it.

**North Interstate (33.561).** 270, required building lines
(``33.561.txt#L148-L165``): on the streets drawn on Map 561-4 the building
extends to the street lot line and its walls are at least 25 ft high, which
the 19 ft 1 in pod is not; a lot plainly on a drawn stretch takes
``min_building_height_ft`` 25 in the zone file and is RED (as Kenton's
33.538.230 is), and a lot near a stretch that is not plainly on it keeps the
hold. Multi-dwelling zones are exempt (``#L149-L151``). 300.B, no motor
vehicle access from Interstate Avenue unless the site has no other street
frontage (``#L197-L198``): :func:`access_misses`.

**Hollywood (33.536).** Subdistrict A keeps the hold: 210.B prohibits
"Single-Dwelling residential development" there (``33.536.txt#L106-L108``),
a term 33.910 does not define, and four attached homes on their own lots may
be it (the townhouse form); with it the 1 to 1 minimum FAR (240.C). Elsewhere:
280.C.2, no motor vehicle access from an Enhanced Pedestrian Street (Map
536-3, ``enhanced-pedestrian-streets.geojson``) unless the site has no other
street frontage (``#L409-L411``); 300.C, on a site with frontage on Sandy
Boulevard no vehicle area between the building and Sandy or any other transit
street (``#L462-L466``), measured against every street line, as Gateway's is.

**Sandy Boulevard (33.575).** 110.C (``33.575.txt#L62-L69``): on a site with
frontage on Sandy, the walls that can be seen from the Sandy lot line are
parallel to it, or stepped with every outside corner the same distance from
it. The pod is one rectangle: :func:`sandy_misses` asks that every wall
facing a Sandy lot line be within :data:`PARALLEL_DEG` of parallel to it, and
the line itself within :data:`SANDY_LINE_DEG` of Sandy's mapped centreline.
The end walls, square to the line, face no part of it and are not read as
"seen from" it (the section's title: "Building Facades Facing Sandy").

**Hayden Island (33.532).** The trace holds every commercial lot for the
height step near R zones, the Jantzen Beach maximum FAR and coverage, and the
maximum setbacks. 230.C caps height at 25 ft near an R zone
(``33.532.txt#L171-L176``): the pod is 20 ft (its cautious height for
maxima), so it never binds. 220.C caps FAR at .75 to 1 in the Jantzen Beach
subdistrict (``#L111-L114``), with bonus FAR for a payment to the Affordable
Housing Fund (``#L138-L147``), at most .75 more inside the pedestrian district
(``#L116-L117``): :func:`far_misses` holds a lot where the pod's floor area is
over .75 of the site (YELLOW, never RED, even past 1.5: the pedestrian
district's part of the subdistrict is not stored). 220.D's 300,000 sq ft of buildings is a
total for each subarea (``#L153-L156``), shared out only through a land
division (F), never a limit one pod on an existing lot can miss. 245 applies
the Pedestrian District maximum setbacks to every commercial site
(``#L225-L227``): in the zone file, CE takes the Pedestrian District reading
(``corner_every``) on ``hayden_island`` lots; the CM zones read it so already.

**Lombard (33.545).** Subdistrict B (``33.545.txt#L33-L38``): the street
facing facades within 10 ft of both street lot lines, and no surface parking
area within 40 ft of the corner: :func:`lombard_misses`. A parking area is
the standing and manoeuvring area, not the driveway (33.910,
``33.910/33.910.030.txt#L667-L668``), so the court is asked.

**Left held (the reason is said in :data:`HELD`).** Macadam: 220.B's 40 ft
from the centreline of the potential light rail line (``33.550.txt#L106-L117``)
is drawn only on the Map 550-1 sheet; no city layer holds it. West Portland,
Powell Boulevard, Columbia South Shore, Central City, Kenton, South
Auditorium, Johnson Creek, Glendoveer, Albina: not measured in this lane.

A lot is read in a district only where it lies at least
:data:`flats.geom.drawn.INSIDE_SHARE` inside that one district, so no other
district's rule rides on its answer.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from typing import Any, Iterable, Mapping, Sequence

from flats.geom.corridor import CORRIDOR_REACH_FT
from flats.geom.drawn import INSIDE_SHARE
from flats.rules.loader import AREAS_ROOT

SERVES = "or/multnomah/portland"
FACT = "pdx_plan_district_unmeasured"
DISTRICTS = "or/multnomah/portland/plan-districts.geojson"
SUBDISTRICTS = "or/multnomah/portland/plan-subdistricts.geojson"
MAIN_STREETS = "or/multnomah/portland/main-street-corridors.geojson"
STREETCAR = "or/multnomah/portland/streetcar-lines.geojson"
TRANSIT_STREETS = "or/multnomah/portland/transit-streets.geojson"
BUILDING_LINES = "or/multnomah/portland/required-building-lines.geojson"
PEDESTRIAN_STREETS = "or/multnomah/portland/enhanced-pedestrian-streets.geojson"
ZERO_HEIGHT = "or/multnomah/portland/northwest-zero-height.geojson"

NORTHWEST = "NP"
NORTH_INTERSTATE = "NI"
MACADAM = "MA"
HOLLYWOOD = "HW"
SANDY = "SD"
HAYDEN_ISLAND = "HI"
LOMBARD = "LB"
#: The districts read here, by ``PLDIST``.
#: Macadam is not among them: its lots keep the hold (:data:`HELD`).
READ = (NORTHWEST, NORTH_INTERSTATE, HOLLYWOOD, SANDY, HAYDEN_ISLAND, LOMBARD)

NAMES = {
    NORTHWEST: "Northwest (PCC 33.562.240.E-F)",
    NORTH_INTERSTATE: "North Interstate (PCC 33.561.300.B)",
    MACADAM: "Macadam (PCC 33.550.220)",
    HOLLYWOOD: "Hollywood (PCC 33.536.280.C.2, 300.C)",
    SANDY: "Sandy Boulevard (PCC 33.575.110.C)",
    HAYDEN_ISLAND: "Hayden Island (PCC 33.532.220.C)",
    LOMBARD: "Lombard Subdistrict B (PCC 33.545.100.C)",
}
#: Each district's held words for what is measured here.
QUOTES = {
    NORTHWEST: "or/multnomah/portland/33.562.txt#L301,L310-L324",
    NORTH_INTERSTATE: "or/multnomah/portland/33.561.txt#L197-L198",
    MACADAM: "or/multnomah/portland/33.550.txt#L87-L117",
    HOLLYWOOD: "or/multnomah/portland/33.536.txt#L409-L411,L462-L466",
    SANDY: "or/multnomah/portland/33.575.txt#L62-L69",
    HAYDEN_ISLAND: "or/multnomah/portland/33.532.txt#L111-L114,L138-L147",
    LOMBARD: "or/multnomah/portland/33.545.txt#L33-L38",
}
#: Why a district's lots keep the hold whatever is measured here.
HELD = {
    MACADAM: (
        "Macadam 33.550.220.B sets buildings 40 ft from the centreline of the potential light "
        "rail line, drawn only on the Map 550-1 sheet (or/multnomah/portland/33.550.txt#L106-L117); "
        "no city layer holds the line"
    ),
}

#: A lot street line this near a named street's centreline (both ends and the
#: middle) and this near parallel to it is on that street: the widest half
#: street the districts' named streets have (Interstate Avenue, about 50 ft)
#: and a margin, the 75 ft the plan-district trace took.
ON_FT = 75.0
ON_DEG = 30.0
#: A line farther than this from every named centreline, or crossing it at
#: this angle or more, is not on it (:data:`flats.geom.pdx_transit.CLEAR_FT`,
#: ``CROSS_DEG``).
CLEAR_FT = CORRIDOR_REACH_FT
CROSS_DEG = 60.0
#: A vehicle area this near a street line comes in from it.
TOUCH_FT = 1.5
#: The walls seen from Sandy are parallel to it within this.
PARALLEL_DEG = 0.5
#: A Sandy lot line this near the bearing of Sandy's mapped centreline is read
#: as parallel to Sandy, so a wall parallel to the line is parallel to Sandy;
#: farther off (a chamfer, a curve, a line that only runs near Sandy), the
#: walls are not read as parallel to Sandy.
SANDY_LINE_DEG = 2.0

#: Northwest 240.E reaches sites larger than this (``33.562.txt#L312-L313``).
NW_SITE_SQFT = 10_000.0
#: Northwest 240.D.1's floor to structure above (``33.562.txt#L301``).
NW_ACTIVE_FLOOR_FT = 12.0
#: North Interstate: a lot this near a Map 561-4 centreline may front it.
NI_LINE_NEAR_FT = ON_FT
#: Multi-dwelling zones, exempt from 33.561.270 (``33.561.txt#L149-L151``).
MULTI_DWELLING = frozenset({"RM1", "RM2", "RM3", "RM4", "RX"})
#: Hayden Island Jantzen Beach maximum FAR (``33.532.txt#L112``).
HI_MAX_FAR = 0.75
#: Lombard Subdistrict B: facades within this of both street lot lines, and
#: no surface parking area within that of the corner (``33.545.txt#L36-L38``).
LB_FACADE_FT = 10.0
LB_CORNER_FT = 40.0


def _shape(geom: Mapping[str, Any]) -> Any:
    from shapely.geometry import shape

    return shape(geom)


def _features(file: str) -> list[dict]:
    return json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))["features"]


@lru_cache(maxsize=None)
def outlines(file: str = DISTRICTS) -> Mapping[str, Any]:
    """Every plan district outline, by ``PLDIST``, EPSG:2913."""
    from shapely.ops import unary_union

    parts: dict[str, list[Any]] = {}
    for f in _features(file):
        key = (f.get("properties") or {}).get("PLDIST")
        if key:
            parts.setdefault(key, []).append(_shape(f["geometry"]).buffer(0))
    return {k: unary_union(v) for k, v in parts.items()}


@lru_cache(maxsize=None)
def subdistrict(pldist: str, name: str) -> Any:
    """One plan subdistrict's outline (``plan-subdistricts.geojson``), or None."""
    from shapely.ops import unary_union

    got = [
        _shape(f["geometry"]).buffer(0)
        for f in _features(SUBDISTRICTS)
        if (f.get("properties") or {}).get("PLDIST") == pldist
        and str((f.get("properties") or {}).get("SUBDIST") or "").strip() == name
    ]
    return unary_union(got) if got else None


@lru_cache(maxsize=None)
def named_streets(district: str) -> Any:
    """The centrelines of the streets ``district``'s access rule names, one
    geometry, or None.

    Northwest: the Map 562-7 main streets (``main-street-corridors.geojson``
    NP) and the streetcar lines within 300 ft of the district. North
    Interstate: Interstate Avenue (``transit-streets.geojson``). Hollywood:
    the Map 536-3 Enhanced Pedestrian Streets."""
    from shapely.ops import unary_union

    got: list[Any] = []
    if district == NORTHWEST:
        got += [
            _shape(f["geometry"])
            for f in _features(MAIN_STREETS)
            if (f.get("properties") or {}).get("PLDIST") == NORTHWEST
        ]
        near = outlines()[NORTHWEST].buffer(300.0)
        got += [
            _shape(f["geometry"]).intersection(near)
            for f in _features(STREETCAR)
            if _shape(f["geometry"]).intersects(near)
        ]
    elif district == NORTH_INTERSTATE:
        got += [
            _shape(f["geometry"])
            for f in _features(TRANSIT_STREETS)
            if str((f.get("properties") or {}).get("StreetName") or "").upper() == "N INTERSTATE AVE"
        ]
    elif district == HOLLYWOOD:
        got += [
            _shape(f["geometry"])
            for f in _features(PEDESTRIAN_STREETS)
            if (f.get("properties") or {}).get("PLDIST") == HOLLYWOOD
        ]
    got = [g for g in got if g is not None and not g.is_empty]
    return unary_union(got) if got else None


@lru_cache(maxsize=None)
def sandy_blvd() -> Any:
    """NE Sandy Blvd's centreline (``transit-streets.geojson``), read in the
    Sandy and Hollywood districts."""
    from shapely.ops import unary_union

    return unary_union(
        [
            _shape(f["geometry"])
            for f in _features(TRANSIT_STREETS)
            if str((f.get("properties") or {}).get("StreetName") or "").upper() in ("NE SANDY BLVD", "SE SANDY BLVD")
        ]
    )


@lru_cache(maxsize=None)
def ni_building_lines() -> Any:
    """The Map 561-4 stretches (``required-building-lines.geojson`` PLDIST
    NI), drawn on the street centrelines."""
    from shapely.ops import unary_union

    return unary_union(
        [
            _shape(f["geometry"])
            for f in _features(BUILDING_LINES)
            if (f.get("properties") or {}).get("PLDIST") == NORTH_INTERSTATE
        ]
    )


@lru_cache(maxsize=None)
def zero_height() -> Any:
    """The Northwest Map 562-4 0 ft areas."""
    from shapely.ops import unary_union

    return unary_union([_shape(f["geometry"]).buffer(0) for f in _features(ZERO_HEIGHT)])


def district_of(lot_geom: Any, districts: Mapping[str, Any] | None = None) -> str:
    """The district of :data:`READ` that holds at least
    :data:`~flats.geom.drawn.INSIDE_SHARE` of ``lot_geom``, or ""."""
    if lot_geom is None or lot_geom.is_empty or lot_geom.area <= 0:
        return ""
    districts = outlines() if districts is None else districts
    lot = lot_geom if lot_geom.is_valid else lot_geom.buffer(0)
    for key in READ:
        area = districts.get(key)
        if area is not None and lot.intersects(area) and lot.intersection(area).area / lot.area >= INSIDE_SHARE:
            return key
    return ""


def answers(district: str, lot_geom: Any, zone: str) -> tuple[bool, str]:
    """Whether every rule the plan-district trace holds a lot of ``district``
    for is answered here or in the zone file, and if not, why."""
    if district in HELD:
        return False, HELD[district]
    if district == NORTHWEST:
        if lot_geom.distance(zero_height()) <= 1.0:
            return False, "the lot touches a Map 562-4 0 ft height area (northwest-zero-height.geojson)"
        return True, ""
    if district == NORTH_INTERSTATE:
        if zone.upper() in MULTI_DWELLING:
            return True, ""
        if lot_geom.distance(ni_building_lines()) <= NI_LINE_NEAR_FT:
            return False, (
                "the lot lies within 75 ft of a Map 561-4 required building line "
                "(33.561.270, walls at least 25 ft high); the lots plainly on one are RED"
            )
        return True, ""
    if district == HOLLYWOOD:
        a = subdistrict(HOLLYWOOD, "SUBDISTRICT A")
        if a is not None and lot_geom.intersection(a).area > 0.1 * lot_geom.area:
            return False, (
                "Hollywood Subdistrict A prohibits single-dwelling residential development, a term "
                "33.910 does not define (33.536.210.B, or/multnomah/portland/33.536.txt#L106-L108)"
            )
        return True, ""
    if district in (SANDY, HAYDEN_ISLAND, LOMBARD):
        return True, ""
    return False, "not measured"


# ----------------------------------------------------------------- geometry


def _bearing(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0


def _diff(a: float, b: float) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def _tangent_at(line_geom: Any, x: float, y: float) -> float | None:
    """The bearing of ``line_geom`` at its nearest point to ``(x, y)``."""
    from shapely.geometry import LineString, Point

    best: tuple[float, float] | None = None
    for part in getattr(line_geom, "geoms", [line_geom]):
        if not isinstance(part, LineString):
            continue
        pt = Point(x, y)
        d = part.distance(pt)
        if best is None or d < best[0]:
            s = part.project(pt)
            a = part.interpolate(max(0.0, s - 5.0))
            b = part.interpolate(min(part.length, s + 5.0))
            if a.distance(b) < 1e-6:
                continue
            best = (d, _bearing(a.x, a.y, b.x, b.y))
    return None if best is None else best[1]


ON = "on"
OFF = "off"
MAYBE = "maybe"


def line_on(line: tuple[float, float, float, float], named: Any) -> str:
    """Whether the lot line ``line`` is on the street ``named`` (centrelines):
    :data:`ON` where both ends and the middle lie within :data:`ON_FT` and it
    runs within :data:`ON_DEG` of it; :data:`OFF` where it lies farther than
    :data:`CLEAR_FT` or crosses it at :data:`CROSS_DEG` or more; else
    :data:`MAYBE`."""
    from shapely.geometry import Point

    if named is None or named.is_empty:
        return OFF
    x1, y1, x2, y2 = line
    mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    d_mid = named.distance(Point(mx, my))
    if d_mid > CLEAR_FT:
        return OFF
    tangent = _tangent_at(named, mx, my)
    angle = 90.0 if tangent is None else _diff(_bearing(x1, y1, x2, y2), tangent)
    if angle >= CROSS_DEG:
        return OFF
    ends = max(named.distance(Point(x1, y1)), named.distance(Point(x2, y2)))
    if max(d_mid, ends) <= ON_FT and angle <= ON_DEG:
        return ON
    return MAYBE


def access_misses(
    named: Any,
    street_lines: Sequence[tuple[float, float, float, float]],
    other_lines: Sequence[tuple[float, float, float, float]],
    parts: Iterable[tuple[str, Any]],
    what: str,
) -> list[str]:
    """Why the drawn vehicle areas ``parts`` may take access from the named
    street ``named``, where the code allows it only on a site with no other
    street frontage; empty where they are clear.

    ``street_lines`` are the lot's street lines, ``other_lines`` its alleys
    and private roads (frontage that is not the named street). The site has
    no other frontage only where every line is surely on the named street.
    Otherwise a court, lane or drive within :data:`TOUCH_FT` of a line that
    is on it, or may be, comes in from it."""
    from shapely.geometry import LineString

    reads = [(ln, line_on(ln, named)) for ln in street_lines]
    near = [ln for ln, c in reads if c != OFF]
    if not near:
        return []
    if not other_lines and all(c == ON for _, c in reads):
        return []
    out: list[str] = []
    for name, part in parts:
        if part is None or part.is_empty:
            continue
        for ln in near:
            if part.distance(LineString([ln[:2], ln[2:]])) <= TOUCH_FT:
                out.append(f"the {name} comes in from {what}, and the site has other street frontage")
                break
    return out


def facing_sides(building: Any) -> list[tuple[tuple[float, float], tuple[float, float], float, tuple[float, float]]]:
    """The building's walls: ``(start, end, length, outward unit normal)``."""
    ring = building.exterior
    if not ring.is_ccw:
        coords = list(ring.coords)[::-1]
    else:
        coords = list(ring.coords)
    out = []
    for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 0.5:
            continue
        # Counter-clockwise ring: the outside is to the right of travel.
        out.append(((x1, y1), (x2, y2), length, ((y2 - y1) / length, -(x2 - x1) / length)))
    return out


def _toward(line: tuple[float, float, float, float], side: Any) -> float:
    """How squarely the wall ``side`` faces ``line``: the cosine between its
    outward normal and the way to the line square from it (positive where the
    line lies in front)."""
    (sx1, sy1), (sx2, sy2), _length, (nx, ny) = side
    x1, y1, x2, y2 = line
    lx, ly = x2 - x1, y2 - y1
    norm = math.hypot(lx, ly) or 1.0
    # The way square to the line, pointed from the wall's middle at the line.
    px, py = -ly / norm, lx / norm
    mx, my = (sx1 + sx2) / 2.0, (sy1 + sy2) / 2.0
    if (x1 - mx) * px + (y1 - my) * py < 0:
        px, py = -px, -py
    return nx * px + ny * py


def sandy_misses(building: Any, sandy_lines: Sequence[tuple[float, float, float, float]]) -> list[str]:
    """Why the walls of ``building`` seen from a Sandy lot line are not
    parallel to it (33.575.110.C.1); empty where every one is."""
    out: list[str] = []
    seen_cos = math.sin(math.radians(PARALLEL_DEG))
    for ln in sandy_lines:
        bearing = _bearing(*ln)
        for side in facing_sides(building):
            if _toward(ln, side) <= seen_cos:
                continue
            (x1, y1), (x2, y2), _l, _n = side
            off = _diff(_bearing(x1, y1, x2, y2), bearing)
            if off > PARALLEL_DEG:
                out.append(f"a wall seen from the Sandy lot line is {off:.1f} deg off parallel to it")
                break
    return out


def _cross(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> tuple[float, float] | None:
    x1, y1, x2, y2 = a
    x3, y3, x4, y4 = b
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-9:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    return x1 + t * (x2 - x1), y1 + t * (y2 - y1)


def _line_dist(px: float, py: float, line: tuple[float, float, float, float]) -> float:
    x1, y1, x2, y2 = line
    norm = math.hypot(x2 - x1, y2 - y1) or 1.0
    return abs((x2 - x1) * (y1 - py) - (x1 - px) * (y2 - y1)) / norm


def lombard_misses(
    building: Any,
    court: Any,
    street_lines: Sequence[tuple[float, float, float, float]],
) -> list[str]:
    """Why the drawn plan breaks Lombard Subdistrict B's corner standards
    (33.545.100.C): the street-facing facade within :data:`LB_FACADE_FT` of
    both street lot lines, the court (the surface parking area) at least
    :data:`LB_CORNER_FT` from the corner. A site that is not plainly a
    two-street corner is a miss: "both street lot lines" and "the corner" are
    not read on it."""
    from shapely.geometry import Point

    streets: list[tuple[float, float, float, float]] = []
    for ln in street_lines:
        if not any(_diff(_bearing(*ln), _bearing(*s)) <= 10.0 and _line_dist(ln[0], ln[1], s) <= 5.0 for s in streets):
            streets.append(ln)
    if len(streets) != 2 or _diff(_bearing(*streets[0]), _bearing(*streets[1])) < 45.0:
        return ["the site is not plainly a two-street corner, so the corner standards are not read on it"]
    out: list[str] = []
    for ln in streets:
        facing = [s for s in facing_sides(building) if _toward(ln, s) > 0.7]
        if not facing:
            out.append("no wall of the building faces a street lot line")
            continue
        far = max(max(_line_dist(*s[0], ln), _line_dist(*s[1], ln)) for s in facing)
        if far > LB_FACADE_FT:
            out.append(f"the street-facing facade stands {far:.0f} ft from a street lot line, over {LB_FACADE_FT:g} ft")
    corner = _cross(streets[0], streets[1])
    if corner is None:
        out.append("the corner is not read")
    elif court is not None and not court.is_empty:
        gap = court.distance(Point(*corner))
        if gap < LB_CORNER_FT:
            out.append(f"the court is {gap:.0f} ft from the corner, within {LB_CORNER_FT:g} ft")
    return out


def misses(
    district: str,
    lot_geom: Any,
    building: Any,
    parts: Sequence[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
    other_lines: Sequence[tuple[float, float, float, float]] = (),
    floor_area_sqft: float | None = None,
) -> list[str]:
    """What keeps the drawn plan from being read clear of ``district``'s
    measured rules; empty where it is clear. ``parts`` are the named vehicle
    areas (court, lane, drive); ``street_lines`` the lot's street lines
    (front and side street, not alleys); ``other_lines`` its alleys and
    private roads."""
    from flats.fit.draw import court_between

    court = next((p for n, p in parts if n == "court"), None)
    out: list[str] = []
    if district == NORTHWEST:
        named = named_streets(NORTHWEST)
        fronts = [ln for ln in street_lines if line_on(ln, named) != OFF]
        if fronts and lot_geom.area > NW_SITE_SQFT:
            out.append(
                "the site is over 10,000 sq ft with frontage on a main street or the streetcar, where "
                "surface parking must be separated from it by buildings meeting 33.562.240.D "
                f"({NW_ACTIVE_FLOOR_FT:g} ft floor to structure), which the pod's 9 ft 2 in storey does not"
            )
        out += access_misses(named, street_lines, other_lines, parts, "a main street or the streetcar")
    elif district == NORTH_INTERSTATE:
        out += access_misses(named_streets(NORTH_INTERSTATE), street_lines, other_lines, parts, "Interstate Avenue")
    elif district == HOLLYWOOD:
        out += access_misses(
            named_streets(HOLLYWOOD), street_lines, other_lines, parts, "an Enhanced Pedestrian Street"
        )
        if any(line_on(ln, sandy_blvd()) != OFF for ln in street_lines):
            for name, part in parts:
                if part is not None and not part.is_empty and court_between(building, part, street_lines):
                    out.append(f"the {name} stands between the building and a street on a Sandy Boulevard site")
    elif district == SANDY:
        reads = [(ln, line_on(ln, sandy_blvd())) for ln in street_lines]
        if any(c == MAYBE for _, c in reads):
            out.append("a street line may be on Sandy Boulevard and is not read as on it or off it")
        on = [ln for ln, c in reads if c == ON]
        for ln in on:
            mx, my = (ln[0] + ln[2]) / 2.0, (ln[1] + ln[3]) / 2.0
            tangent = _tangent_at(sandy_blvd(), mx, my)
            if tangent is None or _diff(_bearing(*ln), tangent) > SANDY_LINE_DEG:
                out.append("a Sandy lot line is not read as parallel to Sandy Boulevard's centreline")
                break
        out += sandy_misses(building, on)
    elif district == HAYDEN_ISLAND:
        out += far_misses(lot_geom, floor_area_sqft)
    elif district == LOMBARD:
        b = subdistrict(LOMBARD, "SUBDISTRICT B")
        if b is not None and lot_geom.intersects(b) and lot_geom.intersection(b).area > 0.1 * lot_geom.area:
            out += lombard_misses(building, court, street_lines)
    return out


@lru_cache(maxsize=None)
def jantzen_beach() -> Any:
    from shapely.ops import unary_union

    got = [
        _shape(f["geometry"]).buffer(0)
        for f in _features(SUBDISTRICTS)
        if (f.get("properties") or {}).get("PLDIST") == HAYDEN_ISLAND
        and str((f.get("properties") or {}).get("SUBDIST") or "").strip() == "JANTZEN BEACH"
    ]
    return unary_union(got) if got else None


def far_misses(lot_geom: Any, floor_area_sqft: float | None) -> list[str]:
    """Hayden Island 220.C: in the Jantzen Beach subdistrict the pod's floor
    area over .75 of the site (bonus floor area may be bought, so held)."""
    jb = jantzen_beach()
    if jb is None or not lot_geom.intersects(jb) or lot_geom.intersection(jb).area <= 0.1 * lot_geom.area:
        return []
    if floor_area_sqft is None:
        return ["no building drawn, so the Jantzen Beach .75 to 1 maximum FAR is not measured"]
    far = floor_area_sqft / lot_geom.area
    if far > HI_MAX_FAR:
        return [f"the pod's FAR is {far:.2f} to 1, over the Jantzen Beach {HI_MAX_FAR:g} to 1 (bonus floor area by fee)"]
    return []


__all__ = [
    "FACT",
    "HELD",
    "NAMES",
    "QUOTES",
    "READ",
    "SERVES",
    "access_misses",
    "answers",
    "district_of",
    "far_misses",
    "line_on",
    "lombard_misses",
    "misses",
    "sandy_misses",
]
