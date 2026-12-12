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
  the structure above (``#L303-L304``). The pod's ground storey is 9 ft 2 in,
  but D exempts development that includes a residential use until January 1,
  2029 (``#L301-L302``), and an excused building counts as meeting D (Steph
  2026-12-07, rulings.yaml 2026-12-07-northwest-excused-building-counts-flag):
  before that day the court and lane must stand behind the building from
  every main-street line (:func:`nw_parking_misses`, a miss held, never RED),
  and the lot carries a flag naming the sunset; from that day every such site
  is a miss again.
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

**Hollywood (33.536).** 210.B prohibits "Single-Dwelling residential
development" in Subdistrict A (``33.536.txt#L106-L108``), a term 33.910 does
not define; Steph 2026-12-07 (rulings.yaml
2026-12-07-hollywood-subdistrict-a-fourplex-green-flag): the pod is read as a
fourplex under the middle-housing rules, so the prohibition does not bind it,
and a Subdistrict A lot carries a flag to confirm with the city
(:func:`in_hollywood_a`). The other Subdistrict A rule the hold carried, the
1 to 1 minimum FAR (240.C, ``33.536/33.536.240.txt#L5-L7``), is read in the
zone file as a ``min_far`` variant on the drawn area ``hollywood_min_far``,
in CM2 and CM3 only (:data:`HOLLYWOOD_A_READ`); a Subdistrict A lot in any
other zone (the OS, RM4 and CM1 slivers) keeps the hold. Everywhere:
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

**West Portland Multicultural (33.595; pdx-plan-measures-3).** The trace
holds every Subdistrict A and B lot, CM2 and CM3 lots on a commercial
corridor, and RM1-RM3 lots in Subdistrict C that are not corner lots and are
over 100 ft deep.

* 100.B.1 prohibits residential uses in the Employment Focus Area of Map
  595-2 (``33.595.txt#L89``), which no city layer holds; read off the map
  sheet it is strips between Barbur Boulevard and I-5 reaching about 500 ft
  from the freeway. A Subdistrict A or B lot, or a CM2 or CM3 lot, within
  :data:`WP_I5_FT` of the I-5 centrelines (``west-portland-i5.geojson``)
  keeps the hold: the Barbur Transit Center streets (250.B, not in the
  corridor layer) and the 20 ft I-5 freeway setback (270.C, ``#L450-L456``)
  lie inside that reach too.
* 210.C, the 1.5 to 1 minimum FAR in Subdistricts A and B but not in the
  single-dwelling or RM1 zones (``#L171-L174``): a ``min_far`` variant on the
  drawn area ``west-portland-min-far.geojson`` (the more-pods ruling decides
  YELLOW or RED). 210.B's Map 595-4 maximum FARs: the 0.5 to 1 areas are a
  ``max_far`` variant (``west-portland-max-far-half.geojson``); every lot in
  the 0.6, 0.8 and 1 to 1 areas is 11,238 sq ft or more, where the pod is at
  most .36 to 1.
* 270.B, the Subdistrict C rear setback of 25 percent of the site's depth,
  no more than half of it vehicle area, corner lots and lots up to 100 ft
  deep exempt (``#L437-L447``): RM1-RM3 variants on the drawn area
  ``west-portland-subdistrict-c.geojson``, as the Eastern Pattern Area's
  twin rule is read (33.120.220.B.2). The 10 percent outdoor common area
  exemption (``#L448-L449``) is not taken.
* 250.C, on a CM2 or CM3 site abutting a Map 595-3 commercial corridor
  (``west-portland-corridors.geojson``), no more than 30 percent of that
  frontage used for vehicle area (``#L393-L397``):
  :func:`flats.geom.pdx_overlays.vehicle_share` on the corridor's streets.
  250.D-F (trees, windows, entrances) are design (rulings.yaml
  2026-10-14-unchecked-design-details).
* 260, on a site abutting a residential corridor (``#L424-L432``): one
  driveway from the corridor (C), and attached houses take all parking and
  vehicle access from an alley or shared court (D). Any court, lane or drive
  coming in from a street line on such a site is a miss (the townhouse form
  is attached houses; a court reached from a street is not read as the
  shared court the code means).

**Powell Boulevard (33.567).** 040 (``33.567.txt#L23-L38``): a solid 8 ft
wall the whole length of every lot line parallel to Powell that abuts an R
zone, and of every street lot line across a local street south of and
parallel to Powell from an R zone, with a 5 ft L3 strip on its street side;
only a building 10 ft high or less may be part of it. :func:`powell_misses`
reads a non-street line within :data:`POWELL_PARALLEL_DEG` of Powell's
bearing as walled where the neighbour reading finds an R zone across it, or
cannot read it; and on a lot south of Powell, every street line that
parallel and not plainly on Powell (what lies across the street is not
read). A court, lane or drive through a walled line, the building within
:data:`POWELL_WALL_FT` of one (plus the 5 ft strip on a street line), or a
lot whose every street line is walled, is a miss.

**Columbia South Shore (33.515).** The trace holds every lot. A lot near a
mapped feature keeps the hold (``columbia-south-shore-held.geojson``): the
Airport Way 25 ft landscaped setback (205-210, 300 ft of Airport Way east of
I-205), the Marine Drive streetscape (215, 200 ft), a major public trail
(260), archaeological sensitivity and confirmation testing (262), a view
corridor height of 30 ft or less (230, Map 515-3) and the plan district's
environmental zones and their transition areas (265-280). Elsewhere: 257
puts every development under the EG2 pedestrian standards
(``33.515.txt#L530-L531``), a 6 ft walk (33.140.240): CE
``driveway_walkway_ft`` 6 on the drawn area ``columbia-south-shore.geojson``.
235 rooftops is design; 240 display and 255 sumps never reach the pod. Nothing
is measured on the drawn plan (:data:`NO_PLAN`).

**Kenton (33.538).** 220.B, the Map 538-3 minimum FAR of 1 to 1
(``33.538.txt#L65-L67``): a ``min_far`` variant on ``kenton-min-far.geojson``.
250.B, no motor vehicle access through a Map 538-6 frontage
(``#L153-L154``, ``kenton-access-restricted-frontages.geojson``):
:func:`kenton_misses`, with no exception. 230, the Map 538-4 building lines:
the lots plainly on one are the drawn fact ``pdx_kenton_building_line``
(RED); a lot within :data:`KN_LINE_NEAR_FT` of one keeps the hold. Map 538-2
heights are 55 ft or more or the base zone's.

**Glendoveer (33.530).** The trace holds R7 lots that may be flag lots. The
Glendoveer flag-lot rule is read in ``flats/config/flag_lot.yaml``
(``glendoveer-lr75.geojson``, R7 at 70 ft; pdx-gaps-1204), and a lot not
plainly a flag lot is held on ``pdx_flag_lot`` there; the 25 ft flag-lot
height clears the pod. Nothing else rides the hold (:data:`NO_PLAN`).

**Left held (the reason is said in :data:`HELD`).** Macadam: 220.B's 40 ft
from the centreline of the potential light rail line (``33.550.txt#L106-L117``)
is drawn only on the Map 550-1 sheet; no city layer holds it. Central City,
Central City and South Auditorium, South Auditorium: see :data:`HELD`.
Johnson Creek and Albina have no rule on this hold: Johnson Creek's is its
own fact (``pdx_johnson_creek_unmeasured``), and the few Albina lots on it
are edge lots of the districts above.

A lot is read in a district only where it lies at least
:data:`flats.geom.drawn.INSIDE_SHARE` inside that one district, so no other
district's rule rides on its answer.
"""

from __future__ import annotations

import json
import math
from datetime import date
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
SOUTH_SHORE_HELD = "or/multnomah/portland/columbia-south-shore-held.geojson"
WP_CORRIDORS = "or/multnomah/portland/west-portland-corridors.geojson"
WP_I5 = "or/multnomah/portland/west-portland-i5.geojson"
KENTON_LINES = "or/multnomah/portland/kenton-required-building-lines.geojson"
KENTON_FRONTAGES = "or/multnomah/portland/kenton-access-restricted-frontages.geojson"

NORTHWEST = "NP"
NORTH_INTERSTATE = "NI"
MACADAM = "MA"
HOLLYWOOD = "HW"
SANDY = "SD"
HAYDEN_ISLAND = "HI"
LOMBARD = "LB"
WEST_PORTLAND = "WP"
POWELL = "PB"
SOUTH_SHORE = "SS"
KENTON = "KN"
GLENDOVEER = "GL"
CENTRAL_CITY = "CC"
CENTRAL_SOUTH_AUDITORIUM = "CCSA"
SOUTH_AUDITORIUM = "SA"
#: The districts read here, by ``PLDIST``.
#: Macadam and the Central City districts are not among them: their lots keep
#: the hold (:data:`HELD`).
READ = (
    NORTHWEST,
    NORTH_INTERSTATE,
    HOLLYWOOD,
    SANDY,
    HAYDEN_ISLAND,
    LOMBARD,
    WEST_PORTLAND,
    POWELL,
    SOUTH_SHORE,
    KENTON,
    GLENDOVEER,
)
#: Read districts with no rule on the drawn plan: the hold is answered where
#: :func:`answers` says so, and nothing is measured on the plan.
NO_PLAN = (SOUTH_SHORE, GLENDOVEER)

NAMES = {
    NORTHWEST: "Northwest (PCC 33.562.240.E-F)",
    NORTH_INTERSTATE: "North Interstate (PCC 33.561.300.B)",
    MACADAM: "Macadam (PCC 33.550.220)",
    HOLLYWOOD: "Hollywood (PCC 33.536.280.C.2, 300.C)",
    SANDY: "Sandy Boulevard (PCC 33.575.110.C)",
    HAYDEN_ISLAND: "Hayden Island (PCC 33.532.220.C)",
    LOMBARD: "Lombard Subdistrict B (PCC 33.545.100.C)",
    WEST_PORTLAND: "West Portland Multicultural (PCC 33.595.250.C, 260.C-D)",
    POWELL: "Powell Boulevard (PCC 33.567.040)",
    SOUTH_SHORE: "Columbia South Shore (PCC 33.515)",
    KENTON: "Kenton (PCC 33.538.250)",
    GLENDOVEER: "Glendoveer (PCC 33.530.050)",
}
#: Each district's held words for what is measured here.
QUOTES = {
    NORTHWEST: "or/multnomah/portland/33.562.txt#L301-L304,L310-L324",
    NORTH_INTERSTATE: "or/multnomah/portland/33.561.txt#L197-L198",
    MACADAM: "or/multnomah/portland/33.550.txt#L87-L117",
    HOLLYWOOD: "or/multnomah/portland/33.536.txt#L409-L411,L462-L466",
    SANDY: "or/multnomah/portland/33.575.txt#L62-L69",
    HAYDEN_ISLAND: "or/multnomah/portland/33.532.txt#L111-L114,L138-L147",
    LOMBARD: "or/multnomah/portland/33.545.txt#L33-L38",
    WEST_PORTLAND: "or/multnomah/portland/33.595.txt#L393-L397,L424-L432",
    POWELL: "or/multnomah/portland/33.567.txt#L23-L38",
    SOUTH_SHORE: "or/multnomah/portland/33.515.txt#L200-L207,L283-L285,L494-L495,L530-L538,L646-L655,L1050-L1052",
    KENTON: "or/multnomah/portland/33.538.txt#L153-L154",
    GLENDOVEER: "or/multnomah/portland/33.530.txt#L16-L63",
}
#: Why a district's lots keep the hold whatever is measured here.
HELD = {
    MACADAM: (
        "Macadam 33.550.220.B sets buildings 40 ft from the centreline of the potential light "
        "rail line, drawn only on the Map 550-1 sheet (or/multnomah/portland/33.550.txt#L106-L117); "
        "no city layer holds the line"
    ),
    CENTRAL_CITY: (
        "Central City 33.510 sets rules printed only on its maps -- minimum FAR (Map 510-2), "
        "heights and the shadow study (Map 510-3), required building lines (215), active ground "
        "floors with no residential exemption (225), residential density (230, Map 510-6), the "
        "West Burnside and Park Block lines (253) and its parking rules -- none measured here "
        "(or/multnomah/portland/33.510.txt)"
    ),
    CENTRAL_SOUTH_AUDITORIUM: (
        "South Auditorium 33.580.130 puts the removal of any tree 6 in or more across under design "
        "review, and no tree inventory is held; the Map 580-3 malls are not held either "
        "(or/multnomah/portland/33.580.txt#L39-L82)"
    ),
    SOUTH_AUDITORIUM: (
        "South Auditorium 33.580.130 puts the removal of any tree 6 in or more across under design "
        "review, and no tree inventory is held; the Map 580-3 malls are not held either "
        "(or/multnomah/portland/33.580.txt#L39-L82)"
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
#: Northwest 240.D.1's floor to structure above (``33.562.txt#L303-L304``).
NW_ACTIVE_FLOOR_FT = 12.0
#: Northwest 240.D: "Development that includes a residential use is exempt
#: from this standard until January 1, 2029" (``33.562.txt#L301-L302``). Before
#: it the pod's building counts as meeting D (Steph 2026-12-07, rulings.yaml
#: :data:`NW_EXCUSED_RULING`). The same day as
#: :data:`flats.geom.pdx_overlays.ACTIVE_USE_FROM`, whose run-key label already
#: splits the screen's cache there.
NW_EXEMPT_UNTIL = date(2029, 1, 1)
NW_EXCUSED_RULING = "2026-12-07-northwest-excused-building-counts-flag"
#: Hollywood Subdistrict A: a lot more than this share inside is in it
#: (:func:`in_hollywood_a`).
HOLLYWOOD_A_SHARE = 0.1
#: The zones whose Subdistrict A lots :func:`answers` releases: those whose
#: zone file reads 240.C's 1 to 1 minimum FAR on ``hollywood_min_far``.
HOLLYWOOD_A_READ: frozenset[str] = frozenset({"CM2", "CM3"})
HOLLYWOOD_FOURPLEX_RULING = "2026-12-07-hollywood-subdistrict-a-fourplex-green-flag"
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
#: West Portland: a Subdistrict A or B lot, or a CM2 or CM3 lot, this near
#: the I-5 centrelines may lie in the Employment Focus Area (Map 595-2, about
#: 500 ft from the freeway at most, read off the sheet) or abut a Barbur
#: Transit Center street.
WP_I5_FT = 700.0
#: West Portland 250.C: vehicle area on at most this share of the corridor
#: frontage (``33.595.txt#L396-L397``).
WP_CORRIDOR_PCT = 30.0
#: Powell: a lot line this near Powell's bearing is parallel to it.
POWELL_PARALLEL_DEG = 20.0
#: Powell: the building this near a walled line stands in the wall's way
#: (a wall's thickness and a margin); on a street line add the 5 ft
#: landscaped strip on the street side (``33.567.txt#L32-L33``).
POWELL_WALL_FT = 1.0
POWELL_STRIP_FT = 5.0
#: Kenton: a lot this near a Map 538-4 building line keeps the hold (the
#: lots plainly on one are RED by the drawn fact).
KN_LINE_NEAR_FT = 10.0
#: Kenton: a street line runs along a Map 538-6 frontage where at least this
#: much of the frontage lies within :data:`ON_FT` of it and within
#: :data:`ON_DEG` of its bearing.
KN_FRONTAGE_FT = 10.0
#: Columbia South Shore: a lot this near a held feature keeps the hold (a
#: trail: :data:`SS_TRAIL_FT`).
SS_NEAR_FT = 1.0
SS_TRAIL_FT = 25.0
#: Powell: zones read as an R zone across a lot line.
R_ZONE_PREFIXES = ("R", "IR")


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


@lru_cache(maxsize=None)
def south_shore_held() -> tuple[tuple[str, Any], ...]:
    """The Columbia South Shore features that keep a lot on the hold, as
    ``(held, geometry)`` (``columbia-south-shore-held.geojson``)."""
    from shapely.ops import unary_union

    parts: dict[str, list[Any]] = {}
    for f in _features(SOUTH_SHORE_HELD):
        g = _shape(f["geometry"])
        parts.setdefault(f["properties"]["held"], []).append(g if "Line" in g.geom_type else g.buffer(0))
    return tuple((k, unary_union(v)) for k, v in sorted(parts.items()))


@lru_cache(maxsize=None)
def wp_corridors(commercial: bool) -> Any:
    """The West Portland Map 595-3 commercial (``True``) or residential
    corridors' centrelines, one geometry."""
    from shapely.ops import unary_union

    return unary_union(
        [
            _shape(f["geometry"])
            for f in _features(WP_CORRIDORS)
            if (str((f.get("properties") or {}).get("TYPE") or "") != "RESIDENTIAL CORRIDOR") == commercial
        ]
    )


@lru_cache(maxsize=None)
def wp_i5() -> Any:
    from shapely.ops import unary_union

    return unary_union([_shape(f["geometry"]) for f in _features(WP_I5)])


@lru_cache(maxsize=None)
def wp_ab() -> Any:
    from shapely.ops import unary_union

    got = [
        g
        for g in (subdistrict(WEST_PORTLAND, "SUBDISTRICT A"), subdistrict(WEST_PORTLAND, "SUBDISTRICT B"))
        if g is not None
    ]
    return unary_union(got) if got else None


@lru_cache(maxsize=None)
def powell_blvd() -> Any:
    """SE Powell Blvd's centreline (``transit-streets.geojson``)."""
    from shapely.ops import unary_union

    return unary_union(
        [
            _shape(f["geometry"])
            for f in _features(TRANSIT_STREETS)
            if str((f.get("properties") or {}).get("StreetName") or "").upper() == "SE POWELL BLVD"
        ]
    )


@lru_cache(maxsize=None)
def kenton_lines() -> Any:
    """The Kenton Map 538-4 building line areas."""
    from shapely.ops import unary_union

    return unary_union([_shape(f["geometry"]).buffer(0) for f in _features(KENTON_LINES)])


@lru_cache(maxsize=None)
def kenton_frontages() -> tuple[Any, ...]:
    """The Kenton Map 538-6 parking access restricted frontages, each a line."""
    return tuple(_shape(f["geometry"]) for f in _features(KENTON_FRONTAGES))


def in_hollywood_a(lot_geom: Any) -> bool:
    """Whether more than :data:`HOLLYWOOD_A_SHARE` of the lot lies in
    Hollywood Subdistrict A (``plan-subdistricts.geojson``)."""
    a = subdistrict(HOLLYWOOD, "SUBDISTRICT A")
    return a is not None and lot_geom.intersection(a).area > HOLLYWOOD_A_SHARE * lot_geom.area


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
        # 210.B's prohibition does not bind the pod (Steph 2026-12-07,
        # HOLLYWOOD_FOURPLEX_RULING); 240.C's minimum FAR is read only in
        # the zones of HOLLYWOOD_A_READ.
        if in_hollywood_a(lot_geom) and zone.upper() not in HOLLYWOOD_A_READ:
            return False, (
                "Hollywood Subdistrict A sets a 1 to 1 minimum floor area ratio (33.536.240.C, "
                "or/multnomah/portland/33.536/33.536.240.txt#L5-L7), read in the zone file only "
                "for CM2 and CM3"
            )
        return True, ""
    if district in (SANDY, HAYDEN_ISLAND, LOMBARD, POWELL, GLENDOVEER):
        return True, ""
    if district == WEST_PORTLAND:
        ab = wp_ab()
        in_ab = ab is not None and lot_geom.intersection(ab).area > 0.1 * lot_geom.area
        if (in_ab or zone.upper() in ("CM2", "CM3")) and lot_geom.distance(wp_i5()) <= WP_I5_FT:
            return False, (
                "the lot lies within 700 ft of I-5, where the Map 595-2 Employment Focus Area "
                "(residential uses prohibited, 33.595.100.B.1), the Barbur Transit Center streets "
                "(33.595.250.B) and the I-5 freeway setback (33.595.270.C) may reach it; no layer "
                "holds the first two (or/multnomah/portland/33.595.txt#L89,L393-L395,L450-L454)"
            )
        return True, ""
    if district == SOUTH_SHORE:
        for held, geom in south_shore_held():
            if lot_geom.distance(geom) <= (SS_TRAIL_FT if held == "trail" else SS_NEAR_FT):
                return False, (
                    f"the lot touches a Columbia South Shore {held.replace('_', ' ')} feature "
                    "(columbia-south-shore-held.geojson), a rule not measured here"
                )
        return True, ""
    if district == KENTON:
        if lot_geom.distance(kenton_lines()) <= KN_LINE_NEAR_FT:
            return False, (
                "the lot lies within 10 ft of a Map 538-4 required building line (33.538.230, walls "
                "at least 25 ft high); the lots plainly on one are RED"
            )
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
    *,
    zone: str = "",
    edges: Any = None,
    drawing: Mapping[str, Any] | None = None,
    r_lines: Sequence[tuple[float, float, float, float]] | None = None,
    on: date | None = None,
) -> list[str]:
    """What keeps the drawn plan from being read clear of ``district``'s
    measured rules; empty where it is clear. ``parts`` are the named vehicle
    areas (court, lane, drive); ``street_lines`` the lot's street lines
    (front and side street, not alleys); ``other_lines`` its alleys and
    private roads. ``zone``, ``edges`` (the lot's
    :class:`~flats.fit.frontage.LotEdges`) and ``drawing`` serve West
    Portland's corridor share; ``r_lines`` are the lot's non-street lines an
    R zone may abut (Powell; None: every non-street line may); ``on`` the
    day whose law the screen applies (Northwest's 2029 sunset;
    :func:`flats.rules.loader.law_on` when None)."""
    from flats.fit.draw import court_between

    court = next((p for n, p in parts if n == "court"), None)
    out: list[str] = []
    if district == NORTHWEST:
        named = named_streets(NORTHWEST)
        fronts = nw_parking_fronts(lot_geom, street_lines)
        if fronts and not nw_excused(on):
            out.append(
                "the site is over 10,000 sq ft with frontage on a main street or the streetcar, where "
                "surface parking must be separated from it by buildings meeting 33.562.240.D "
                f"({NW_ACTIVE_FLOOR_FT:g} ft floor to structure), which the pod's 9 ft 2 in storey does not, "
                "and the exemption for residential development ended on January 1, 2029"
            )
        elif fronts:
            out += nw_parking_misses(building, parts, fronts)
        out += access_misses(named, street_lines, other_lines, parts, "a main street or the streetcar")
    elif district == NORTH_INTERSTATE:
        out += access_misses(named_streets(NORTH_INTERSTATE), street_lines, other_lines, parts, "Interstate Avenue")
    elif district == HOLLYWOOD:
        out += access_misses(
            named_streets(HOLLYWOOD), street_lines, other_lines, parts, "an Enhanced Pedestrian Street"
        )
        if any(line_on(ln, sandy_blvd()) != OFF for ln in street_lines):
            from flats.geom.pdx_plan_parking import beside_between

            for name, part in parts:
                if part is None or part.is_empty:
                    continue
                if court_between(building, part, street_lines):
                    out.append(f"the {name} stands between the building and a street on a Sandy Boulevard site")
                elif beside_between(building, part, street_lines):
                    # 33.536.300.C (33.536.txt#L462-L466) uses Gateway's words,
                    # "Vehicle areas ... between the building and" the street:
                    # read as Gateway (Steph 2026-12-06, "Same as Gateway
                    # (red)", 2026-12-06-east-corridor-hollywood-same-as-gateway).
                    # A hold here; :func:`barred` makes the fail.
                    out.append(
                        f"the {name} stands beside the building between it and a street on a Sandy "
                        "Boulevard site (2026-12-06-east-corridor-hollywood-same-as-gateway)"
                    )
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
    elif district == WEST_PORTLAND:
        out += wp_misses(zone, lot_geom, parts, street_lines, edges, drawing)
    elif district == POWELL:
        out += powell_misses(lot_geom, building, parts, street_lines, r_lines)
    elif district == KENTON:
        out += kenton_misses(parts, street_lines)
    return out


def nw_excused(on: date | None = None) -> bool:
    """Whether, on ``on`` (:func:`flats.rules.loader.law_on` when None),
    Northwest 240.D still exempts development that includes a residential
    use, so the pod's building counts as meeting it (:data:`NW_EXEMPT_UNTIL`,
    :data:`NW_EXCUSED_RULING`)."""
    if on is None:
        from flats.rules.loader import law_on

        on = law_on()
    return on < NW_EXEMPT_UNTIL


def nw_parking_fronts(
    lot_geom: Any, street_lines: Sequence[tuple[float, float, float, float]]
) -> list[tuple[float, float, float, float]]:
    """The street lines 240.E keeps surface parking from: every line on (or
    maybe on) a Map 562-7 main street or the streetcar, on a site over
    :data:`NW_SITE_SQFT`; empty where 240.E does not reach the site."""
    if lot_geom.area <= NW_SITE_SQFT:
        return []
    named = named_streets(NORTHWEST)
    return [ln for ln in street_lines if line_on(ln, named) != OFF]


def nw_parking_misses(
    building: Any,
    parts: Sequence[tuple[str, Any]],
    fronts: Sequence[tuple[float, float, float, float]],
) -> list[str]:
    """Northwest 240.E.1 with the pod's building counted as meeting D (Steph
    2026-12-07, :data:`NW_EXCUSED_RULING`): the surface parking -- the court
    and the lane -- must be separated from every main-street or streetcar
    line in ``fronts`` by the building, so neither may stand between the
    building and such a line, in front of it or beside it toward the line
    (:func:`flats.fit.draw.court_between`,
    :func:`flats.geom.pdx_plan_parking.beside_between`, as Gateway is read).
    The drive is access, 240.F's (:func:`access_misses`)."""
    from flats.fit.draw import court_between
    from flats.geom.pdx_plan_parking import beside_between

    out: list[str] = []
    for name, part in parts:
        if name not in ("court", "lane") or part is None or part.is_empty:
            continue
        if court_between(building, part, fronts) or beside_between(building, part, fronts):
            out.append(
                f"the {name} is not separated from the main street or streetcar frontage by the "
                "building (33.562.240.E.1, or/multnomah/portland/33.562.txt#L314-L316)"
            )
    return out


def barred(
    district: str,
    building: Any,
    parts: Iterable[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
    other_lines: Sequence[tuple[float, float, float, float]] = (),
) -> list[str]:
    """What makes a Hollywood plan fail outright under 33.536.300.C read as
    Gateway (Steph 2026-12-06, rulings.yaml
    ``2026-12-06-east-corridor-hollywood-same-as-gateway``): "Vehicle areas
    are prohibited between the building and Sandy Boulevard"
    (``33.536.txt#L462-L466``). On a lot whose street lines are one
    frontage, read on Sandy Boulevard (not a line that only may be), with no
    alley or private road (``other_lines``), every placement parks the car in
    front of the building or brings it in past its side, so a vehicle area
    between (:func:`flats.fit.draw.court_between` or
    :func:`flats.geom.pdx_plan_parking.beside_between`) fails. The section
    grants no exception. Empty for every other district or lot."""
    from flats.fit.draw import court_between
    from flats.geom.pdx_plan_parking import beside_between, one_frontage

    if district != HOLLYWOOD or other_lines or not one_frontage(street_lines):
        return []
    if not all(line_on(ln, sandy_blvd()) == ON for ln in street_lines):
        return []
    out: list[str] = []
    for name, part in parts:
        if part is None or part.is_empty:
            continue
        if court_between(building, part, street_lines) or beside_between(building, part, street_lines):
            out.append(f"the {name} stands between the building and Sandy Boulevard, the lot's only street")
    return out


def _touching(parts: Iterable[tuple[str, Any]], lines: Sequence[tuple[float, float, float, float]]) -> list[str]:
    """The names of the vehicle areas within :data:`TOUCH_FT` of any of
    ``lines``."""
    from shapely.geometry import LineString

    got: list[str] = []
    for name, part in parts:
        if part is None or part.is_empty:
            continue
        if any(part.distance(LineString([ln[:2], ln[2:]])) <= TOUCH_FT for ln in lines):
            got.append(name)
    return got


def wp_misses(
    zone: str,
    lot_geom: Any,
    parts: Sequence[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
    edges: Any,
    drawing: Mapping[str, Any] | None,
) -> list[str]:
    """West Portland 250.C and 260.C-D (``33.595.txt#L393-L397,L424-L432``)."""
    out: list[str] = []
    commercial = wp_corridors(True)
    if zone.upper() in ("CM2", "CM3") and any(line_on(ln, commercial) != OFF for ln in street_lines):
        share = None
        if edges is not None and drawing is not None:
            from flats.fit.frontage import street_chains
            from flats.geom.pdx_overlays import vehicle_share

            only = [
                any(line_on((e.x1, e.y1, e.x2, e.y2), commercial) != OFF for e in chain)
                for chain in street_chains(edges)
            ]
            share = vehicle_share(lot_geom, edges, drawing, only) if any(only) else None
        if share is None:
            out.append(
                "the site abuts a Map 595-3 commercial corridor and the vehicle area's share of that "
                "frontage (at most 30 percent, 33.595.250.C) is not measured"
            )
        elif share[0] > WP_CORRIDOR_PCT:
            out.append(
                f"vehicle areas take {share[0]:.0f} percent of the commercial corridor frontage, over "
                f"the {WP_CORRIDOR_PCT:g} percent of 33.595.250.C"
            )
    residential = wp_corridors(False)
    near = [ln for ln in street_lines if line_on(ln, residential) != OFF]
    if near:
        named = _touching(parts, street_lines)
        if named:
            out.append(
                "the site abuts a Map 595-3 residential corridor, where attached houses take all parking "
                f"and vehicle access from an alley or shared court (33.595.260.D); the {', '.join(named)} "
                "come in from a street"
            )
        drives = [p for n, p in parts if n == "drive" and _touching([(n, p)], near)]
        if len(drives) > 1:
            out.append("more than one driveway comes in from the residential corridor (33.595.260.C)")
    return out


def _south_of(lot_geom: Any, street: Any) -> bool:
    """Whether ``lot_geom`` lies south of the nearest point of ``street``."""
    from shapely.ops import nearest_points

    c = lot_geom.centroid
    return c.y < nearest_points(c, street)[1].y


def powell_misses(
    lot_geom: Any,
    building: Any,
    parts: Sequence[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
    r_lines: Sequence[tuple[float, float, float, float]] | None,
) -> list[str]:
    """Powell Boulevard 33.567.040's 8 ft wall (``33.567.txt#L23-L38``).

    ``r_lines`` are the non-street lot lines an R zone may abut; None reads
    every non-street line of the lot that way (the lot's lines are then
    taken from ``lot_geom`` less the street lines)."""
    from shapely.geometry import LineString

    powell = powell_blvd()
    if powell is None or powell.is_empty:
        return ["Powell Boulevard's centreline is not held, so the 33.567.040 wall is not read"]

    def parallel(ln: tuple[float, float, float, float]) -> bool:
        mx, my = (ln[0] + ln[2]) / 2.0, (ln[1] + ln[3]) / 2.0
        tangent = _tangent_at(powell, mx, my)
        return tangent is not None and _diff(_bearing(*ln), tangent) <= POWELL_PARALLEL_DEG

    if r_lines is None:
        ring = list(lot_geom.exterior.coords)
        r_lines = [
            (a[0], a[1], b[0], b[1])
            for a, b in zip(ring, ring[1:])
            if not any(
                LineString([a, b]).distance(LineString([ln[:2], ln[2:]])) <= TOUCH_FT
                and _diff(_bearing(a[0], a[1], b[0], b[1]), _bearing(*ln)) <= ON_DEG
                for ln in street_lines
            )
        ]
    side = [ln for ln in r_lines if parallel(ln)]
    south = _south_of(lot_geom, powell)
    street = [ln for ln in street_lines if south and parallel(ln) and line_on(ln, powell) != ON]
    out: list[str] = []
    if street and len(street) == len(street_lines):
        out.append("every street line of the lot takes the 33.567.040 wall, so nothing reaches the street")
    named = _touching(parts, [*side, *street])
    if named:
        out.append(f"the {', '.join(named)} comes through a lot line 33.567.040 walls its whole length")
    if building is not None and not building.is_empty:
        if any(building.distance(LineString([ln[:2], ln[2:]])) <= POWELL_WALL_FT for ln in side):
            out.append("the building stands on a lot line 33.567.040 walls, and is higher than 10 ft")
        if any(building.distance(LineString([ln[:2], ln[2:]])) <= POWELL_WALL_FT + POWELL_STRIP_FT for ln in street):
            out.append("the building stands in the 33.567.040 wall and its 5 ft landscaped strip on a street line")
    return out


def kenton_misses(
    parts: Sequence[tuple[str, Any]],
    street_lines: Sequence[tuple[float, float, float, float]],
) -> list[str]:
    """Kenton 250.B: no motor vehicle access through a Map 538-6 frontage
    (``33.538.txt#L153-L154``)."""
    from shapely.geometry import LineString

    restricted: list[tuple[float, float, float, float]] = []
    for ln in street_lines:
        reach = LineString([ln[:2], ln[2:]]).buffer(ON_FT, cap_style="flat")
        for front in kenton_frontages():
            inside = front.intersection(reach)
            if inside.is_empty or inside.length < KN_FRONTAGE_FT:
                continue
            first = next(iter(getattr(front, "geoms", [front])))
            coords = list(first.coords)
            if _diff(_bearing(*ln), _bearing(*coords[0], *coords[-1])) <= ON_DEG:
                restricted.append(ln)
                break
    named = _touching(parts, restricted)
    if named:
        return [f"the {', '.join(named)} comes in through a Map 538-6 frontage, where 33.538.250 bars it"]
    return []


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
    "barred",
    "FACT",
    "HELD",
    "HOLLYWOOD_A_READ",
    "HOLLYWOOD_FOURPLEX_RULING",
    "NAMES",
    "NW_EXCUSED_RULING",
    "NW_EXEMPT_UNTIL",
    "QUOTES",
    "READ",
    "SERVES",
    "access_misses",
    "answers",
    "district_of",
    "far_misses",
    "in_hollywood_a",
    "line_on",
    "kenton_misses",
    "lombard_misses",
    "misses",
    "nw_excused",
    "nw_parking_fronts",
    "nw_parking_misses",
    "powell_misses",
    "sandy_misses",
    "wp_misses",
]
