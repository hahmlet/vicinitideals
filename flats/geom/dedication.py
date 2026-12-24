"""Road land a lot gives up, or the extra yard it keeps, to reach a set
distance from the street's centre line -- and how far that takes its
building line back.

Eight codes in the screen's reach write the same idea two ways:

* **Dedication** -- the lot hands over the strip before its first building
  permit and its yards run from the new line. Washington County CDC 302-2.14
  C(1) (and 303 to 307, 375, 390): "Local street: 25 feet to centerline;
  Neighborhood route: 30 feet to centerline; Collector: 37 feet to
  centerline; Arterial: 45 feet to centerline", nothing where the road is
  already built to the county's final width. Oregon City 16.12.011.B: middle
  housing "shall provide any necessary dedications ... as identified in the
  transportation system plan and this chapter", to the right-of-way of Table
  16.12.016 for the street's class. Clackamas ZDO 1007.01(B): "Right-of-way
  dedications ... shall be required of all new developments, including ...
  quadplexes", half the street to the Roadway Standards' cross section for
  its class (225.5(b), Standard Drawings C110 to C140) or the Comprehensive
  Plan's wider one (Figures 5-1, the Chapter 10 plan-area streets).
* **Added setback** -- the lot keeps the strip but may not build on it.
  Sherwood 16.106.030 D: "Additional setbacks shall be measured at right
  angles from the centerline of the street" (26 / 32 / 32 / 37 / 61 ft by
  class); King City 16.80.060 A: the yard "shall be increased by the amount
  of right-of-way, measured from the street centerline, necessary" (33 / 30
  / 25 ft by named street); Milwaukie 19.501.2.A: "the minimum distance from
  the center line of the right-of-way to the closest point of any building is
  the distance listed in Table 19.501.2.A plus the yard requirement of the
  underlying zone" (25 / 30 / 40 ft by named street); Tigard 18.210.030.A.1:
  "Where the ultimate right-of-way width, as shown in the Transportation
  System Plan, is wider than the current right-of-way width, required
  setbacks are measured from the ultimate right-of-way width" -- the TSP
  leaves the widths to Title 18, so half the widest right-of-way of Table
  18.910.1 for the street's class (27 / 29 / 48 / 64 ft); West Linn CDC
  38.030 C: "The minimum distance from the wall of any structure to the
  centerline of an abutting street shall not be less than 25 feet plus the
  yard required by the zone" (one distance for every street: 38.030 B's
  "constrained" TSP cross-sections, read 2026-12-03, are never wider than
  50 ft, so half of each is within the 25; Highway 43 and the freeways,
  which Exhibits 6 to 9 do not draw, and private streets, which the code
  counts as streets, are held instead -- :data:`WIDTHS_UNREAD`).

Both come to the same line on the ground: the building stands the zone's
yard back from a line the stated distance off the centre line, or the yard
back from the lot line where the street is already that wide. So one
arithmetic serves both forms: the strip is the stated distance less the
measured half-width, never below zero, added to the line's setback
(:meth:`flats.geom.envelope.Setbacks.for_edge`). The forms differ in whether
the lot's AREA shrinks (a dedication) or not. The screen takes the strip
off the lot area its minimum lot area and coverage are measured on
(:func:`strip_sqft`, ``LotFacts.dedicated_sqft``; FOLLOWUPS 77) wherever a
distance applies: the dedication codes say the strip leaves the lot
(Sherwood's "Lot Area" is "exclusive of streets", SZCDC 16.10; Oregon City
16.12.015 and Tigard 18.910.030.A.3 ask the adjacent street brought to its
standard width), and where a code reads as a yard only (King City,
Milwaukie) its public-improvement chapter is not held, so the strip is
taken as handed over -- the conservative side. A code that measures the
minimum lot area BEFORE the dedication says so and keeps the whole lot for
that one check (:data:`LOT_AREA_FIELD`: Washington County 302-7.1 A to
307-7.1 A and 375's Table B footnote, Milwaukie 19.504.2).

**What is measured** (:func:`measure`, once per lot in the bridge). For each
street lot line: the distance to the street's centre line (Metro's RLIS
file) at the nine sample points the class rank is read at, the narrowest one
kept; the street's NAME there (for a code that lists streets by name); and
the street's CLASS on every TSP map a code here reads by class
(:data:`READS`). Where fewer than :data:`MIN_MEASURED` points have a
centreline running beside them (a stub, a curve), the nearest centreline of
any bearing within reach of every point is read instead -- never farther than
the street truly abutted -- and every street within reach counts as a name
the line might be on.

**Which side the centre line is on** (FOLLOWUPS 67 (b)). A tax lot drawn
over the road -- to the centre line, or past it -- has the centre line on
its own side of the lot line. The distance is then read as a NEGATIVE
half-width, so the strip is the stated distance PLUS it: the new line is the
stated distance off the centre line on the lot's side, wherever the lot line
was drawn. Read off the lot's shape (:func:`_inward`); a lot with no shape
keeps the unsigned reading.

**A stretch of a named street** (FOLLOWUPS 77). A row the code lists for one
stretch -- "Firwood Street (55th Ave. to Stanley Ave.)", "River Road (south
of Lark St.)", "131st Avenue (between Beef Bend Road and Fischer Road)" --
holds along the whole street unless the line is read OFF the stretch
(:func:`stretch_of`, :func:`_stretch_reading`): the stretch's end streets
each cross the named street at one place within :data:`STRETCH_REACH_FT`,
both on one unbroken run of it, and every sample point of the line lies
more than :data:`STRETCH_MARGIN_FT` past an end along that run. Anything
else -- an end street not found, crossing twice, a broken run, a point
beside no run -- leaves the row applying (the conservative side).

A short piece whose own class reading fails (a corner cut-off, a curve) but
whose street -- or each of its two streets -- is read with a class on
another line of the same lot takes the busiest class read for them
(:func:`_lot_ranks`); a piece with no name, or with any street read on no
other line of the lot, stays at the worst case.

**What is not.** A line no centreline reaches is *unmeasured* and gives up the
whole distance (the lot line on the centre line). A line whose class or
name is unread takes the deepest distance the zone states
(:meth:`Rule.deepest`). A street that is not public (RLIS TYPE 1700 / 1800,
a private road or drive) takes nothing: the codes widen public streets
(Tigard's chapter: "the term 'streets' shall mean 'public streets'",
18.910.020.E; a private street's design is "established by the City
Engineer", 18.910.030.T.1).

**The land on both sides.** Oregon City's table keys the row to the plan
designation of the land beside the street too, the wider where the two sides
differ. Nothing maps the designation; the lot's zone and the zones the rays
across the street found stand in for it (:meth:`Rule.standin`,
:data:`DESIGNATIONS`; Steph 2026-10-14, FOLLOWUPS 82), and a line where any
of that is unread keeps the widest row.

The distances are the rules' (``row_to_centerline_*``); this module holds
only how a class rank or a street name picks one.
"""

from __future__ import annotations

import dataclasses
import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Iterator, Mapping, Sequence

import yaml

from flats.geom.corridor import (
    COINCIDE_FT,
    CORRIDOR_REACH_FT,
    FRONT_REACH_FT,
    SAMPLES,
    STREET_CLASS,
    Lines,
    _abreast,
    fronts_of,
)
from flats.geom.street_class import (
    CLASS_MAPS,
    PRIVATE_RANK,
    ClassMap,
    _coincides,
    _rank_at,
    _samples,
    edge_rank,
    street_key,
)

if TYPE_CHECKING:
    from flats.rules.resolver import ZoneResolution

#: Layers whose lots are measured: every layer a zone with the distances can
#: reach, its own or through a pocket of another layer's zoning (Beaverton's
#: and Hillsboro's county land, King City's "(WC)" districts, the Milwaukie
#: R-MD lots the Clackamas roll still calls unincorporated, Happy Valley's
#: retained county districts). A test holds it to the rules
#: (`test_every_layer_a_dedication_reaches_is_measured`).
LAYERS: tuple[str, ...] = (
    "or/washington/_unincorporated",
    "or/washington/beaverton",
    "or/washington/hillsboro",
    "or/washington/king-city",
    "or/washington/sherwood",
    "or/washington/tigard",
    "or/clackamas/oregon-city",
    "or/clackamas/milwaukie",
    # CDC 38.030 C, 25 ft to every street's centre line (FOLLOWUPS 222).
    "or/clackamas/west-linn",
    # GDC A5.401 / A5.409, Table A5.501 by class (lane pws-gw, 2026-11-29).
    "or/multnomah/gresham",
    # 4.177(.02)C.1 to the TSP's Chapter 3 widths, drawn (lane pws-gw,
    # 2026-11-29), and (.02)C.3's arterial special setback.
    "or/clackamas/wilsonville",
    # ZDO 1007 (FOLLOWUPS 229), and the county districts Happy Valley's map
    # still prints (its VR57 lot takes the county's answer).
    "or/clackamas/_unincorporated",
    "or/clackamas/happy-valley",
    # Molalla's map prints the county's EFU and RRFF5 inside the city
    # (zone_rulings pockets, molalla-encode 2026-12-09); those lots take the
    # county's answer. Its own zones keep the yard behind the width of TSP
    # Table 14 and PWDS Table 2.1 by class (MDC Table 17-2.2.040.D; lane
    # molalla-streets, 2026-12-17), read off the TSP's traced Figure 8
    # (street_row_molalla).
    "or/clackamas/molalla",
    # GMC 17.50.040(1)(a) and (6), reached for middle housing by Ord. 1545,
    # and SDC 17.84.50 F.7.f / 17.84.90 E: the TSP's width by class (lane
    # dedicate-sandy-glad, 2026-11-30; ruling 2026-10-14-road-dedication),
    # the class read off each TSP's traced figure since FOLLOWUPS 263 D9.
    "or/clackamas/gladstone",
    "or/clackamas/sandy",
    # FGDC 17.8.610 A.2 and I, Table 8-7's width by the TSP's class, the
    # class read off quiet streets only (lane forest-grove-streets,
    # 2026-12-09).
    "or/washington/forest-grove",
    # MCC 39.4910(F) / 39.4782(E): the urban MR-4 and LR yards grow where the
    # street is narrower than its class's width (FOLLOWUPS 232).
    "or/multnomah/_unincorporated",
    # Its National Scenic Area pocket inside Troutdale takes the county's
    # zoning off the county map, so it is measured too (:data:`STREETS_FROM`).
    "or/multnomah/troutdale",
)

#: The class-distance fields, by the class name each code prints. A code
#: states the ones its own table holds; a class it does not state is read as
#: unread (the deepest distance), never as none.
CLASS_FIELDS: dict[str, str] = {
    "local": "row_to_centerline_local_ft",
    "neighborhood_route": "row_to_centerline_neighborhood_route_ft",
    "collector": "row_to_centerline_collector_ft",
    "neighborhood_collector": "row_to_centerline_neighborhood_collector_ft",
    "major_collector": "row_to_centerline_major_collector_ft",
    "arterial": "row_to_centerline_arterial_ft",
    "minor_arterial": "row_to_centerline_minor_arterial_ft",
    "major_arterial": "row_to_centerline_major_arterial_ft",
    "principal_arterial": "row_to_centerline_principal_arterial_ft",
}

#: The distances listed by street name (King City, Milwaukie, Hillsboro).
NAMED_FIELD = "row_to_centerline_named_ft"

#: Named rows the code prints as a WHOLE right-of-way width, not a distance
#: to the centre line, where the zone's other distances are distances
#: (Washington County's Cedar Hills - Cedar Mill ASC 12: "ROW shall be 98
#: feet" on three arterial stretches, where CDC 302-2.14 C(1) prints 45 feet
#: to the centre line). Held as printed, ``[street (stretch), width]``; half of
#: each joins :data:`NAMED_FIELD`'s rows, stretch reading and all.
NAMED_WIDTH_FIELD = "row_to_centerline_named_width_ft"

#: The distance for a street the named list leaves out, where the code states
#: one (King City's "All other city streets").
OTHER_FIELD = "row_to_centerline_other_ft"

#: The WHOLE right-of-way width the code requires of every street by
#: default, whatever its class or name, printed as a width (Milwaukie MMC
#: 19.708.2: the default is the "Full-Width Cross-Section", the sum of the
#: maximum dimensions of every street element, which Public Works Standards
#: 5.0030 prints as a right-of-way of up to 89 feet). Half of it is a floor
#: every street line reaches, a named one included: a yard listed by name is
#: measured to the building, the dedication moves the lot line, and the
#: deeper of the two governs.
EVERY_STREET_WIDTH_FIELD = "row_to_centerline_every_street_width_ft"

#: The every-street width BY CLASS, rows ``[class as the code prints it,
#: whole width]`` (Milwaukie PWS 5.0030's "Full-Width Right-of-Way
#: Dimension" column: Arterial 89, Collector 74, Neighborhood 68, Local 68,
#: Truck Route 89, Transit Route 89, each the top of the printed range).
#: Where held, a line whose class the map ``row_to_centerline_class_by``
#: names is read takes its row (and the route rows it lies on) in place of
#: :data:`EVERY_STREET_WIDTH_FIELD`, which an unread line keeps
#: (:meth:`Rule.floor_for`).
EVERY_STREET_BY_CLASS_FIELD = "row_to_centerline_every_street_width_by_class"

#: Whose TSP map ranks the classes the code reads.
CLASS_BY_FIELD = "row_to_centerline_class_by"

#: The WHOLE right-of-way width a street another government owns inside the
#: city is dedicated to, where the code sends such streets to that
#: government's standards (Milwaukie 19.708.1.D.1: "County facilities must
#: be designed consistent with County standards"; the county's widest class,
#: held as printed). A line :data:`COUNTY_FACILITY_MAPS`' map reads on such
#: a street, or reads nothing on, reaches half of it at the least
#: (:meth:`Rule.floor_for`); a line it reads off keeps the city's own rows.
COUNTY_FACILITY_FIELD = "row_to_centerline_county_facility_width_ft"

#: The most the code adds to a street's class row where a route map of
#: :data:`WIDENED_BY` draws it, whole width, both sides together (Milwaukie
#: PWS 5.0030 items 2 and 3; rulings.yaml 2026-12-23-milwaukie-bicycle-street-
#: width). Half of it goes on top of the line's rows. Where the field is not
#: held such a line keeps :data:`EVERY_STREET_WIDTH_FIELD`. The code prints
#: it in two figures, item 3's 6 ft and item 2's 2 for a lane between curbs;
#: each is held as printed and they are added here.
WIDENED_FIELD = "row_to_centerline_every_street_widened_ft"
WIDENED_CURB_FIELD = "row_to_centerline_every_street_widened_curb_ft"

#: ``row_to_centerline_class_by`` -> the route map (:data:`ROUTE_MAPS`)
#: drawing only the county's streets: Milwaukie's TSP roadway lines marked
#: JURISDIC COUNTY (FOLLOWUPS 229 leftover, 2026-12-05).
COUNTY_FACILITY_MAPS: dict[str, str] = {"milwaukie": "street_route_milwaukie_county"}

#: True where the class and named values are the printed WHOLE right-of-way
#: width (Oregon City Table 16.12.016, Tigard Table 18.910.1 and River
#: Terrace Boulevard's 110 feet): half of each is the distance.
WIDTH_FIELD = "row_to_centerline_stated_as_width"

#: The distance by the street's class AND the plan designation of the land
#: beside it (Oregon City Table 16.12.016), rows ``[class / designation,
#: feet]`` (:func:`_designation_rows`). Read only through the stand-in
#: (:meth:`Rule.standin`); the class fields hold each class's widest row.
DESIGNATION_FIELD = "row_to_centerline_by_designation"

#: True where the code measures the one-lot plan's minimum lot area on the
#: lot BEFORE the right-of-way strip is handed over (Washington County
#: 302-7.1 A: "based on lot size prior to any right-of-way dedications").
#: Read by the screen; the unit lots a plat makes are always measured after.
LOT_AREA_FIELD = "min_lot_sqft_before_dedication"

#: A special setback on every ARTERIAL line, as the code prints it: the
#: building at least so far from the street's centre line
#: (:data:`ARTERIAL_CENTRE_FIELD`) or so far behind the planned right-of-way
#: (:data:`ARTERIAL_ROW_FIELD`), whichever is greater (Wilsonville
#: 4.177(.02)C.3, 55 and 25 feet). Read per line as the least yard the line
#: takes behind its new lot line (:meth:`Rule.yard_floor`), never added on
#: top of the zone's own yard.
ARTERIAL_CENTRE_FIELD = "arterial_setback_from_centerline_ft"
ARTERIAL_ROW_FIELD = "arterial_setback_from_row_ft"

#: Every field this module reads.
FIELDS: tuple[str, ...] = (
    *CLASS_FIELDS.values(), NAMED_FIELD, OTHER_FIELD, CLASS_BY_FIELD, WIDTH_FIELD, DESIGNATION_FIELD,
    EVERY_STREET_WIDTH_FIELD, EVERY_STREET_BY_CLASS_FIELD, ARTERIAL_CENTRE_FIELD, ARTERIAL_ROW_FIELD,
    COUNTY_FACILITY_FIELD, WIDENED_FIELD, WIDENED_CURB_FIELD,
)

#: ``row_to_centerline_class_by`` -> each zone the city maps, spelled as its
#: layer screens it, -> the designation row of ``row_to_centerline_by_
#: designation`` the zone's land is read as (Steph 2026-10-14, FOLLOWUPS 82:
#: "use the measured zone across the street as a stand-in for the land-use
#: designation on that side"). A zone left out maps to no row, and a line
#: facing it keeps the widest.
#:
#: Oregon City: Table 17.06.030, "CITY LAND USE CLASSIFICATIONS", gives each
#: plan classification its zones (17.zoning.txt#L3988-L4007): low, medium and
#: high density residential R-10, R-8, R-6, R-5, R-3.5, R-2; general
#: commercial C; mixed-use downtown MUD, WFDD; mixed-use corridor NC, HC,
#: MUC-1, MUC-2; mixed-use employment MUE (all on 16.12.016's "Mixed Use,
#: Commercial or Public/Quasi Public" row); industrial CI, GI. Its I zone is
#: Public/Quasi-Public in the table but 17.39.010 calls it "consistent with
#: the public/quasi-public and park designations", and the street table has
#: no park row: I is left out.
DESIGNATIONS: dict[str, dict[str, str]] = {
    "oregon_city": {
        **dict.fromkeys(("R-10", "R-8", "R-6", "R-5", "R-3.5", "R-2"), "residential"),
        **dict.fromkeys(("C", "MUD", "WFDD", "NC", "HC", "MUC-1", "MUC-2", "MUE"), "commercial"),
        **dict.fromkeys(("CI", "GI"), "industrial"),
    },
}

#: ``row_to_centerline_class_by`` -> the registry dataset whose map ranks it.
CLASS_BY_MAP: dict[str, str] = {
    "washington_county": "street_class_washington",
    "sherwood": "street_class_sherwood",
    "oregon_city": "street_class_oregon_city",
    "tigard": "street_class_tigard",
    "milwaukie": "street_row_milwaukie",
    "clackamas_county": "street_row_clackamas",
    "multnomah_county": "street_class_multco",
    "gresham": "street_row_gresham",
    "wilsonville": "street_row_wilsonville",
    "gladstone": "street_row_gladstone",
    "sandy": "street_row_sandy",
    "forest_grove": "street_row_forest_grove",
    "molalla": "street_row_molalla",
}

#: ``row_to_centerline_class_by`` -> each printed row of
#: :data:`EVERY_STREET_BY_CLASS_FIELD` (lower case) -> the reading it is:
#: ``(map key, class)``, the class a :data:`BUCKETS` name for the class map
#: or :data:`ON_ROUTE` for a route map.
#:
#: Milwaukie PWS 5.0030 (pws.5-transportation.txt#L112-L130): "Arterial
#: (all subclassifications)", "Collector", "Neighborhood" (the TSP's
#: Neighborhood Routes), "Local", "Truck Route" (the freight map), "Transit
#: Route" (the transit map).
WIDTH_ROWS: dict[str, dict[str, tuple[str, str]]] = {
    "milwaukie": {
        "arterial (all subclassifications)": ("street_row_milwaukie", "arterial"),
        "collector": ("street_row_milwaukie", "collector"),
        "neighborhood": ("street_row_milwaukie", "neighborhood_route"),
        "local": ("street_row_milwaukie", "local"),
        "truck route": ("street_route_milwaukie_truck", "route"),
        "transit route": ("street_route_milwaukie_transit", "route"),
    },
    # Gresham Table A5.501, Right-of-Way Width (a5.000.public-facilities.txt
    # #L721-L761). The city's map says only "Local", so every local row --
    # Local Queuing 58, Local Transitional 64, Local Industrial 60, Local
    # Commercial 56, Minor Access Street 32 -- reads as the one class and the
    # line takes the widest of them (:func:`_width_rows`): which local type a
    # street is turns on volumes and block lengths nothing maps. Note 2's
    # extra 4 feet in Pleasant Valley, Springwater and Kelley Creek is printed
    # against the industrial and commercial rows only (64 and 60 with it), so
    # it never passes the 64.
    "gresham": {
        "major arterial": ("street_row_gresham", "major_arterial"),
        "standard arterial": ("street_row_gresham", "standard_arterial"),
        "minor arterial": ("street_row_gresham", "minor_arterial"),
        "major collector": ("street_row_gresham", "major_collector"),
        "standard collector": ("street_row_gresham", "standard_collector"),
        "minor collector": ("street_row_gresham", "minor_collector"),
        "local queuing": ("street_row_gresham", "local"),
        "local transitional": ("street_row_gresham", "local"),
        "local industrial": ("street_row_gresham", "local"),
        "local commercial": ("street_row_gresham", "local"),
        "minor access street": ("street_row_gresham", "local"),
    },
    # Wilsonville TSP Chapter 3, one row per Figure 3-2 class, each the
    # widest right-of-way any drawing prints for a street the map can rank
    # that class (the wilsonville.yaml cite gives figure, page and box).
    "wilsonville": {
        "major arterial": ("street_row_wilsonville", "major_arterial"),
        "minor arterial": ("street_row_wilsonville", "minor_arterial"),
        "collector": ("street_row_wilsonville", "collector"),
        "local street": ("street_row_wilsonville", "local"),
    },
    # Gladstone TSP (2017) Table 16, Right-of-way: Arterial, Collector,
    # Local (tsp.2017.cross-sections.txt#L19-L24), each read off the TSP's
    # Figure 9 as traced (street_row_gladstone); a highway or a line the
    # trace left unsettled is unread and takes the widest.
    "gladstone": {
        "arterial": ("street_row_gladstone", "arterial"),
        "collector": ("street_row_gladstone", "collector"),
        "local": ("street_row_gladstone", "local"),
    },
    # Sandy TSP (2023) Table 4, Total ROW (tsp.2023.cross-sections.txt
    # #L39-L46): a class's Standard and Minimum rows read as the one class,
    # so the line takes the wider (the Minimum is note B's 17.66 variance).
    # JUNKER STREET is one named downtown street, not a class: not read.
    "sandy": {
        "minor arterial – standard": ("street_row_sandy", "minor_arterial"),
        "minor arterial – minimum": ("street_row_sandy", "minor_arterial"),
        "collector – standard": ("street_row_sandy", "collector"),
        "collector – minimum": ("street_row_sandy", "collector"),
        "local": ("street_row_sandy", "local"),
    },
    # Forest Grove FGDC 17.8.610 Table 8-7 (17.8.610.txt#L65-L79): the Local
    # Street rows (58, 54, 50 ft by traffic) and the Cul-de-sac rows read as
    # one class, so the line takes the widest; Local Industrial too, where a
    # zone holds it (CC). The map reads only a quiet street (local); an
    # arterial, collector or neighborhood route line is unread and takes the
    # widest.
    "forest_grove": {
        "arterial": ("street_row_forest_grove", "arterial"),
        "collector": ("street_row_forest_grove", "collector"),
        "neighborhood route": ("street_row_forest_grove", "neighborhood_route"),
        "local street": ("street_row_forest_grove", "local"),
        "cul-de-sac": ("street_row_forest_grove", "local"),
        "local industrial": ("street_row_forest_grove", "local"),
    },
    # Molalla TSP (2018) Table 14, Right-of-way (tsp.2018.txt#L2711-L2716),
    # the rows PWDS Table 2.1 repeats by class (pwds.2020.2.streets.txt
    # #L40-L72), each read off the TSP's Figure 8 as traced
    # (street_row_molalla). A Neighborhood Street is the "Minor Collector/
    # Neighborhood Route" row (the TSP's definitions, tsp.2018.txt#L4257).
    # The Arterial rows are not read: an arterial line is unread and takes
    # the widest.
    "molalla": {
        "major collector": ("street_row_molalla", "major_collector"),
        "major collector (molalla forest road)": ("street_row_molalla", "major_collector"),
        "minor collector/neighborhood route": ("street_row_molalla", "minor_collector"),
        "local street": ("street_row_molalla", "local"),
    },
}

#: The class a route map reads on a line that lies on one of its routes
#: (:func:`on_route`); ``""`` where it lies on none.
ON_ROUTE = "route"

#: Maps that draw only the streets on a route (:attr:`flats.geom.
#: street_class.ClassSpec.every_line`), read by :func:`on_route`.
ROUTE_MAPS: frozenset[str] = frozenset({
    "street_route_milwaukie_truck",
    "street_route_milwaukie_transit",
    "street_route_milwaukie_bike",
    "street_route_milwaukie_county",
})

#: Route maps whose lines are streets, not routes along them: a line is off
#: one where SOME point abuts a street and none abuts a line the map draws
#: (a county road beside the lot is found wherever the lot line runs along
#: it), rather than only where every point abuts a street (:func:`on_route`).
#: A line where no point abuts a street is still unread.
SOME_POINT_MAPS: frozenset[str] = frozenset({"street_route_milwaukie_county"})

#: ``row_to_centerline_class_by`` -> route maps no row prints a width for
#: but on which the code widens the street past its class row, so a line on
#: one takes its row plus :data:`WIDENED_FIELD`, and a line unread on it the
#: wider of that and :data:`EVERY_STREET_WIDTH_FIELD`. Milwaukie PWS 5.0030
#: item 3 (pws.5-transportation.txt#L140-L141): "Where shared lanes or
#: bicycle boulevards are planned, up to an additional 6 ft of travel lane
#: width will be provided" -- the bicycle map. Until FOLLOWUPS 381 such a
#: line kept 89 ft whatever its class.
WIDENED_BY: dict[str, tuple[str, ...]] = {"milwaukie": ("street_route_milwaukie_bike",)}

#: ``row_to_centerline_class_by`` -> the zones whose streets the class rows
#: do not reach, so a line keeps :data:`EVERY_STREET_WIDTH_FIELD` where the
#: lot is in one or one is across the street. Milwaukie 19.708.1.C: in "the
#: downtown zones or on street sections shown in the PAR" the dedication
#: follows the Public Works Standards' downtown sections (PWS 5.0190,
#: Standard Drawing 506A, not held), and 19.708.1.D sends a non-downtown lot
#: on a PAR street section there too (19.700.public-facility-improvements.
#: txt#L677-L685). "The downtown zones are Downtown Mixed Use Zone DMU and
#: Open Space Zone OS" (19.304/19.304.1.txt#L3). The PAR's street sections
#: are not mapped; a street with a downtown zone across it stands in for
#: one, and a line whose zones across are unread keeps the widest too.
FULL_WIDTH_ZONES: dict[str, frozenset[str]] = {"milwaukie": frozenset({"DMU", "OS"})}

#: Each map's rank (:attr:`flats.geom.street_class.ClassSpec.rank`) -> the
#: class name its code's distance table uses. A rank left out (Oregon City's
#: Expressway and Freeway, which Table 16.12.016 has no row for) is unread.
BUCKETS: dict[str, dict[int, str]] = {
    # CDC 302-2.14 C(1) lists Local, Neighborhood route, Collector and
    # Arterial; the county map's Principal Arterial and Freeway are arterials
    # in that list.
    "street_class_washington": {
        0: "local",
        1: "neighborhood_route",
        2: "collector",
        3: "arterial",
        4: "arterial",
        5: "arterial",
    },
    # Table 16.12.016 rows: Major Arterial, Minor Arterial, Collector, Local.
    "street_class_oregon_city": {0: "local", 1: "collector", 2: "minor_arterial", 3: "major_arterial"},
    # 16.106.030 D: Principle Arterial (99W), Arterial, Collector,
    # Neighborhood Route, Local.
    "street_class_sherwood": {
        0: "local",
        1: "neighborhood_route",
        2: "collector",
        3: "arterial",
        4: "principal_arterial",
    },
    # PWS 5.0030 rows: Arterial (all subclassifications), Collector,
    # Neighborhood, Local.
    "street_row_milwaukie": {0: "local", 1: "neighborhood_route", 2: "collector", 3: "arterial"},
    # Clackamas Roadway Standard Drawings C110 (Local/Connector), C130
    # (Collector) and Comprehensive Plan Figures 5-1b/5-1a (Minor and Major
    # Arterial): a Connector takes the Local row it shares (FOLLOWUPS 229).
    "street_row_clackamas": {
        0: "local",
        1: "local",
        2: "collector",
        3: "minor_arterial",
        4: "major_arterial",
    },
    # Table A5.501 rows, each class its own (WIDTH_ROWS "gresham").
    "street_row_gresham": {
        0: "local",
        1: "minor_collector",
        2: "standard_collector",
        3: "major_collector",
        4: "minor_arterial",
        5: "standard_arterial",
        6: "major_arterial",
    },
    # TSP Figure 3-2 classes, each its own row (WIDTH_ROWS "wilsonville").
    "street_row_wilsonville": {0: "local", 1: "collector", 2: "minor_arterial", 3: "major_arterial"},
    # Gladstone TSP Figure 9 and Sandy TSP Figure 13, traced (FOLLOWUPS 263
    # D9): Table 16's and Table 4's classes, a street the figure leaves out
    # that Metro and OpenStreetMap both call local ranking 0 (``unlisted``).
    "street_row_gladstone": {0: "local", 1: "collector", 2: "arterial"},
    "street_row_sandy": {0: "local", 1: "collector", 2: "minor_arterial"},
    # Molalla TSP Figure 8, traced: Table 14's classes below the arterial;
    # Neighborhood Street (1) is the Minor Collector/Neighborhood Route row
    # (2), and a street the figure leaves out that Metro and OpenStreetMap
    # both call local ranks 0 (``unlisted``).
    "street_row_molalla": {0: "local", 1: "minor_collector", 2: "minor_collector", 3: "major_collector"},
    # Forest Grove: only a street Figure 8-1 leaves out that Metro and
    # OpenStreetMap both call local ranks (``unlisted`` 0); nothing else.
    "street_row_forest_grove": {0: "local"},
    # Forest Grove's road owners (OWNED_BOUND): a built street the City owns.
    "street_owner_forest_grove": {0: "city"},
    # Table 18.910.1 rows: Arterial, Collector, Neighborhood Route, Local.
    # The TSP's Principal Arterial (99W, Barbur Blvd) takes the Arterial row,
    # the only one the table prints for it; a Freeway has no row (unread). A
    # street the city calls PRIVATE and Metro public takes the Local row.
    # DCM Tables 2.2.1, 2.2.2 and 2.2.4 rows: Principal/Major Arterial (one
    # row for both), Minor Arterial, Major Collector, Neighborhood Collector,
    # Local (Residential, Commercial & Industrial). The county map's rural
    # classes (Table 2.2.5, not read) rank nothing, so a line on one is unread.
    "street_class_multco": {
        0: "local",
        1: "neighborhood_collector",
        2: "major_collector",
        3: "minor_arterial",
        4: "major_arterial",
        5: "principal_arterial",
    },
    # TSP Exhibits 6 to 9 (2016, Ord. 1646; Exhibit 9 as Ord. 1714 left it):
    # Local, Neighborhood Route, Collector, Minor Arterial. The map's Major
    # Arterial (Highway 43, whose cross-sections the TSP leaves to the OR 43
    # Conceptual Design Plan, not held) and Freeway (I-205) have no exhibit,
    # so a line on one is unread (FOLLOWUPS 222, CDC 38.030 B).
    "street_class_west_linn": {0: "local", 1: "neighborhood_route", 2: "collector", 3: "minor_arterial"},
    "street_class_tigard": {
        PRIVATE_RANK: "local",
        0: "local",
        1: "neighborhood_route",
        2: "collector",
        3: "arterial",
        4: "arterial",
    },
}

#: Which layers each class map is read for. A county-zoned pocket inside a
#: city reads the county's own map, as its code does (the county TSP draws its
#: classified roads countywide).
READS: dict[str, tuple[str, ...]] = {
    "street_class_washington": ("or/washington",),
    "street_class_oregon_city": ("or/clackamas/oregon-city",),
    "street_class_sherwood": ("or/washington/sherwood",),
    "street_class_tigard": ("or/washington/tigard",),
    "street_row_clackamas": ("or/clackamas/_unincorporated", "or/clackamas/happy-valley", "or/clackamas/molalla"),
    "street_class_multco": ("or/multnomah/_unincorporated", "or/multnomah/troutdale"),
    "street_row_gresham": ("or/multnomah/gresham",),
    "street_row_wilsonville": ("or/clackamas/wilsonville",),
    "street_row_gladstone": ("or/clackamas/gladstone",),
    "street_row_sandy": ("or/clackamas/sandy",),
    "street_row_molalla": ("or/clackamas/molalla",),
    "street_row_forest_grove": ("or/washington/forest-grove",),
    "street_owner_forest_grove": ("or/washington/forest-grove",),
    # Read for the class alone (FOLLOWUPS 222): West Linn's distance is one
    # figure for every street, but a line on Highway 43 or a freeway, or one
    # the map does not class, is held (:data:`WIDTHS_UNREAD`).
    "street_class_west_linn": ("or/clackamas/west-linn",),
    # The Milwaukie R-MD lots the county roll still calls unincorporated
    # (:data:`STREETS_FROM`) read the city's maps too.
    **dict.fromkeys(
        ("street_row_milwaukie", *sorted(ROUTE_MAPS)),
        ("or/clackamas/milwaukie", "or/clackamas/_unincorporated"),
    ),
}

#: A layer whose half-widths are read off a map other than the first one
#: serving it, and that map: the Clackamas County layer reads the county's own
#: road map, which keeps Metro's whole street file (``unlisted``), so its own
#: lots countywide and the Milwaukie R-MD pocket lots at the city's edge are
#: all measured (FOLLOWUPS 229; until then it was Milwaukie's map, whose
#: streets stop near the city). Happy Valley, which no class map serves,
#: reads the same streets for its county pocket lots. Troutdale's National
#: Scenic Area pocket of county zoning (its zone_rulings NSA) reads the
#: Multnomah County map (FOLLOWUPS 232).
STREETS_FROM: dict[str, str] = {
    "or/clackamas/_unincorporated": "street_row_clackamas",
    "or/clackamas/happy-valley": "street_row_clackamas",
    # Molalla's county pocket lots, the same way (molalla-encode 2026-12-09).
    "or/clackamas/molalla": "street_row_clackamas",
    "or/multnomah/troutdale": "street_class_multco",
    # Gladstone and Sandy read their traced figures, which keep Metro's whole
    # file (``unlisted``), so every street line is measured.
    "or/clackamas/gladstone": "street_row_gladstone",
    "or/clackamas/sandy": "street_row_sandy",
}

#: Layers whose code takes a right-of-way dedication on every street line at
#: building permit to widths only its own class map's streets have: a line
#: that map does not read (no class, or a road it leaves out) or a private
#: road has a strip no text or drawing held measures, and a lot with one is
#: held out of GREEN (:func:`flats.ingest.quadfit.row_width_unread_checked`;
#: lane pws-gw, coordinator 2026-11-29: "keep MEASURE-ROW-WIDTH-UNREAD only
#: for lines still unmeasurable: no class, a private road, or a state road").
#: Each value is ``(class map key, what the flag says)``.
#:
#: Wilsonville 4.177(.02)C.1 takes the dedication "in accordance with the
#: Transportation System Plan" before a building permit, and (.02)B the
#: widths from "the ranges provided in Chapter 3"
#: (4.planning.txt#L15746-L15753). The drawings' widths are held by class
#: (wilsonville.yaml ``row_to_centerline_every_street_width_by_class``,
#: ``drawn: true``) for the city's own streets (``street_row_wilsonville``,
#: Jurisdiction COW). An ODOT road takes the state's width and a county road
#: the county's (60th Avenue's Frog Pond drawing prints 76 and 82 feet where
#: the map ranks it Local), a private road none the plan sets: each is
#: unread on that map, takes the widest, and is held.
WIDTHS_UNREAD: dict[str, tuple[str, str]] = {
    # Forest Grove FGDC 17.8.610 (forest-grove-encode, 2026-12-09): "Whenever
    # existing rights-of-way adjacent to or within a tract are of less than
    # standard width, additional rights-of-way shall be provided at the time
    # of subdivision or development" (I, 17.8.610.txt#L129-L130), the
    # standard being Table 8-7's minimum right-of-way by street class (#L55-
    # L79: a local street 50 to 58 ft by traffic, a collector or arterial
    # 66, a principal arterial 90 to 96), the class set by the
    # Transportation System Plan (E.1.a, #L42-L43). The plan's Figure 8-1 is
    # traced (street_row_forest_grove) but its colours are not read as
    # classes: only a street it leaves out that Metro and OpenStreetMap both
    # call local is read (the Local rows). Every other line takes the widest,
    # 96 ft. That bounds every street the City owns (:data:`OWNED_BOUND`,
    # fg-street-width 2026-12-14), so such a line is not held; a line on a
    # county, state, private or unverified road, the 19th Avenue / Pacific
    # Avenue couplet, or a street Washington County's owner layer does not
    # draw, still holds the lot.
    "or/washington/forest-grove": (
        "street_row_forest_grove",
        "Forest Grove FGDC 17.8.610 I and Table 8-7: a right-of-way narrower than its class's "
        "standard is widened at development, to the class the Transportation System Plan sets; a "
        "street line the City does not own (a county, state or private road, or one Washington "
        "County's road-owner map does not draw), or on the 19th Avenue / Pacific Avenue boulevard "
        "couplet, may take a width no held text prints",
    ),
    "or/clackamas/wilsonville": (
        "street_row_wilsonville",
        "Wilsonville 4.177(.02)C.1: right-of-way dedicated to the Transportation System Plan "
        "width at building permit; a street line with no class on the city's map, or on a state, "
        "county or private road, has a width the plan does not print",
    ),
    # Gladstone GMC 17.50.040(1)(a) and Sandy SDC 17.84.50 F.7.f dedicate to
    # the TSP's width by functional class (lane dedicate-sandy-glad,
    # 2026-11-30). Each TSP's class figure is traced since FOLLOWUPS 263 D9
    # (street_row_gladstone, street_row_sandy). A line the figure classes
    # with no width row (a state highway: I-205, 99E, US 26), one the trace
    # left unsettled, a private road, or a street the figure leaves out that
    # Metro and OpenStreetMap do not both call local, takes the widest and
    # holds the lot.
    "or/clackamas/gladstone": (
        "street_row_gladstone",
        "Gladstone GMC 17.50.040(1)(a): right-of-way dedicated to the width Table 16 of the "
        "Transportation System Plan sets for the street's functional class; a street line on a "
        "highway or a private road, or one the plan's class map does not clearly class, has a "
        "class the screen cannot read",
    ),
    "or/clackamas/sandy": (
        "street_row_sandy",
        "Sandy SDC 17.84.50 F.7.f and 17.84.90 E: right-of-way dedicated to the width Table 4 of "
        "the Transportation System Plan sets for the street's class; a street line on Highway 26 "
        "or a private road, or one the plan's class map does not clearly class, has a class the "
        "screen cannot read",
    ),
    # West Linn CDC 38.030 (FOLLOWUPS 222, read 2026-12-03). C keeps every
    # wall 25 ft plus the zone's yard off an abutting street's centre line
    # (38.yards.txt#L27), held on every public street (``row_to_centerline_
    # other_ft``). B widens the yard where the right-of-way is narrower than
    # its class asks, to the zone's yard plus half the "constrained"
    # cross-section of TSP Exhibits 6 to 9 (#L25). The exhibits' drawings
    # print those right-of-ways as 50 ft (Minor Arterial), 46 (Collector),
    # 40 (Neighborhood Route) and 36 (Local) -- TSP pp. 101-104, R/W labels
    # in the drawings, which the stored text (tsp.cross-sections.txt#L65-L71,
    # L90-L96, L117-L122, L141-L149) carries only as captions; Ord. 1714
    # Exhibit A keeps Local Constrained at 36 -- so half of each is within
    # the 25 already held. Three kinds of line are not: Highway 43 (Major
    # Arterial), whose cross-sections the TSP leaves to the OR 43
    # Conceptual Design Plan (#L7-L8), not held; a freeway, with no exhibit;
    # and a private street, which CDC 02.030 counts as a street ("A public or
    # private right-of-way", 02/02.030.txt#L1390) so C reaches it, while the
    # strip measures no private road. A line the city's map does not class
    # may be any of them (the unranked-street ruling, 2026-10-14).
    "or/clackamas/west-linn": (
        "street_class_west_linn",
        "West Linn CDC 38.030 B and C: the building stays the zone's yard plus 25 ft, or half the "
        "TSP's constrained cross-section, off the centre line of every street, private ones "
        "included; a line on Highway 43, a freeway, a private street or a street the city's map "
        "does not class has a distance no held text measures",
    ),
    # Molalla MDC Table 17-2.2.040.D (molalla-encode, 2026-12-09): a lot on
    # a public street narrower than 17-3.6.020's standard keeps a setback
    # "sufficient to allow for the future widening of the right-of-way, plus
    # the minimum required yard setback" (17-2.2.040.txt#L293-L294), and
    # 17-3.6.020 sends every width to the Public Works Design Standards and
    # the Transportation System Plan (17-3.6.020.txt#L344). Both are held
    # since lane molalla-streets (2026-12-17): TSP Table 14 and PWDS Table
    # 2.1 print one right-of-way per class below the arterial, read off the
    # TSP's traced Figure 8 (street_row_molalla). An arterial line (OR 211,
    # OR 213, Molalla Avenue: widths by stretch, and the state's roadway
    # authority on its own roads, 17-3.6.020.txt#L465), an "Undrawn" or
    # "Private" one, a private road, and a street the figure leaves out that
    # Metro and OpenStreetMap do not both call local, takes the widest and
    # holds the lot.
    "or/clackamas/molalla": (
        "street_row_molalla",
        "Molalla MDC Table 17-2.2.040.D, Special Setback for Planned Street Improvements: the yard "
        "is kept behind the width the Transportation System Plan and Public Works Design Standards "
        "set for the street's class; a street line on an arterial (OR 211, OR 213, Molalla Avenue) "
        "or a private road, or one the plan's class map does not clearly class, has a width the "
        "screen cannot read",
    ),
}


#: Layers of :data:`WIDTHS_UNREAD` where a line whose class is unread is
#: still bounded, because the widest width the screen cuts it at is the widest
#: the code and plan print for any street the city owns, and another map says
#: who owns it: ``layer -> (owner map key, the bucket that map gives a street
#: the city owns)``. Such a line keeps the widest strip and is not held
#: (:func:`flats.ingest.quadfit.row_width_unread_checked`).
#:
#: Forest Grove (fg-street-width, 2026-12-14). The widest the code prints is
#: Table 8-7's Principal Arterial "90-96 feet" (17.8.610.txt#L65), the
#: ``row_to_centerline_every_street_width_ft`` an unread line takes. The
#: TSP, the approved street plan of E's "Unless otherwise indicated" (#L38)
#: and E.1.a's "Standards for specific streets" (#L43), prints its sample
#: sections narrower -- a three-lane arterial 70 ft, a collector 60-70, a
#: neighborhood route 54, a local street 50, a commercial or industrial
#: local street 60 (tsp.2014.cross-sections.txt#L17,L29,L47,L56,L85,L87) --
#: save the five-lane TV Highway's 100-112 (#L14-L16), an ODOT road, and the
#: 19th Avenue / Pacific Avenue couplet, a Metro Boulevard "with additional
#: features and requirements beyond the typical arterial cross-section"
#: (#L11-L12), which the owner file leaves unread. The TSP says only that the
#: other roads are the county's or the city's (tsp.2014.jurisdiction.txt
#: #L2-L6) and draws which as a picture (Figure 3-5); Washington County's
#: road maintenance jurisdiction layers say it per line
#: (``street_owner_forest_grove``). What is left is E.1's decision on a
#: "desired right-of-way width" above the printed minimum (#L41): a
#: judgement, which inside the UGB leaves the lot GREEN with CLEAR-OBJECTIVE
#: (rulings.yaml 2026-12-14-fg-city-street-widest-width, a coordinator call
#: by analogy to 2026-10-15-clear-objective-green-flag).
OWNED_BOUND: dict[str, tuple[str, str]] = {
    "or/washington/forest-grove": ("street_owner_forest_grove", "city"),
}


def owned_bound(layer_id: str | None) -> tuple[str, str] | None:
    """What :data:`OWNED_BOUND` holds for ``layer_id``'s place, or None."""
    for place, held in OWNED_BOUND.items():
        if layer_id and (layer_id == place or layer_id.startswith(f"{place}/")):
            return held
    return None


def widths_unread(layer_id: str | None) -> tuple[str, str] | None:
    """What :data:`WIDTHS_UNREAD` holds for ``layer_id``'s place, or None."""
    for place, held in WIDTHS_UNREAD.items():
        if layer_id and (layer_id == place or layer_id.startswith(f"{place}/")):
            return held
    return None


#: Right-of-way widths the code prints as a RANGE, whose top the
#: jurisdiction file holds (``flats/config/road_ranges.yaml``; coordinator
#: call 2026-12-04, rulings.yaml 2026-12-04-road-width-range). Read only
#: inside :func:`narrowed`: the screen cuts every lot at the top, and a plan
#: RED there is screened once more at the bottom of each range a READ class
#: takes (:func:`flats.ingest.quadfit.road_range_checked`) -- YELLOW where it
#: fits there, RED as before where it does not.
RANGES_PATH = Path(__file__).resolve().parents[1] / "config" / "road_ranges.yaml"


@dataclass(frozen=True, slots=True)
class Range:
    """One printed range: ``field`` (and its ``row`` as printed, for a
    by-class table) held at ``high``, printed down to ``low``."""

    field: str
    high: float
    low: float
    row: str | None = None
    cite: str = ""

    def __post_init__(self) -> None:
        if not 0 < self.low < self.high:
            raise ValueError(f"{self.field} {self.row or ''}: need 0 < low < high, got {self.low}, {self.high}")


def _row_key(label: object) -> str:
    return " ".join(str(label).lower().split())


@lru_cache(maxsize=1)
def ranges(path: Path = RANGES_PATH) -> dict[str, tuple[Range, ...]]:
    """``road_ranges.yaml``'s ``road_range`` block, by layer id."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, tuple[Range, ...]] = {}
    for layer, rows in (raw.get("road_range") or {}).items():
        out[layer] = tuple(
            Range(
                field=str(r["field"]), high=float(r["high"]), low=float(r["low"]),
                row=None if r.get("row") is None else str(r["row"]), cite=str(r.get("cite", "")),
            )
            for r in rows
        )
    return out


def ranges_for(layer_id: str | None) -> tuple[Range, ...]:
    """The printed ranges held for ``layer_id``'s place (none where none)."""
    for place, held in ranges().items():
        if layer_id and (layer_id == place or layer_id.startswith(f"{place}/")):
            return held
    return ()


#: How narrow :func:`narrowed` reads: every range at its printed bottom, or
#: that with a line the code widens past its row (:data:`WIDENED_BY`) at the
#: row's own printed top, a width in between.
BOTTOM = "bottom"
ROW_TOP = "row_top"
READINGS: tuple[str, ...] = (BOTTOM, ROW_TOP)

#: The reading of :data:`READINGS` while :func:`narrowed` is open, else "":
#: :func:`rule_of` then hands a READ class the bottom of its printed range.
_NARROW: ContextVar[str] = ContextVar("dedication_narrow", default="")


@contextmanager
def narrowed(reading: str = BOTTOM) -> Iterator[None]:
    """Every :func:`rule_of` inside reads each printed range at its bottom
    for a line whose class is read (:class:`Rule` ``narrow``,
    ``narrow_rows``); an unread line keeps the deepest the zone states. A
    line on a map that widens it takes no widening (the code adds "up to"
    so much), and with ``reading`` :data:`ROW_TOP` its rows' tops."""
    if reading not in READINGS:
        raise ValueError(f"narrowed reads {READINGS}, not {reading!r}")
    token = _NARROW.set(reading)
    try:
        yield
    finally:
        _NARROW.reset(token)


def _low_of(held: tuple[Range, ...], field: str, value: object, row: object = None) -> float | None:
    """The printed bottom for ``field`` (``row``) where the zone holds the
    range's top, else None: a zone that states its own number is not read
    as the range."""
    n = _number(value)
    if n is None:
        return None
    key = None if row is None else _row_key(row)
    for r in held:
        if r.field == field and (r.row is None if key is None else r.row is not None and _row_key(r.row) == key):
            if abs(r.high - n) < 1e-9:
                return r.low
    return None


#: A street Metro types as a private road or drive is not a public street.
PRIVATE_TYPES: frozenset[int] = frozenset({1700, 1800})

#: Fewest sample points (of :data:`SAMPLES`) that must have a centreline
#: beside them for a line to count as measured.
MIN_MEASURED = SAMPLES // 2 + 1

#: How far from the lot line a stretch's end streets are looked for: every
#: stretch the codes here list lies inside one small city (Milwaukie's
#: longest, Harrison Street, is under two miles). An end beyond it is not
#: found, and the row holds.
STRETCH_REACH_FT = 15_000.0

#: How far past a stretch's end street, along the named street, a point must
#: lie to be read off the stretch: beyond the widest half right-of-way any
#: of these tables states (40 ft), so a corner lot across the end street
#: stays on.
STRETCH_MARGIN_FT = FRONT_REACH_FT

#: The gap a crossing street's centreline may leave short of the named
#: street's and still meet it, and the spread of one crossing's pieces (a
#: divided road, an offset T) that still counts as one place.
_MEET_FT = 3.0
_ONE_CROSSING_FT = 150.0

#: Street types a code may leave off an end street's name ("Queen
#: Elizabeth"): such a name matches the street with any one of them.
_TYPE_WORDS = frozenset({"AVE", "BLVD", "CT", "DR", "HWY", "LN", "PKWY", "PL", "RD", "ST", "TER", "WAY", "EXPY", "CIR", "LOOP"})


@dataclass(frozen=True)
class Stretch:
    """The stretch a named-street row holds for, as the code prints it in
    brackets: ``between`` two end streets, or one ``side`` (``north``,
    ``south``, ``east``, ``west``) of one."""

    street: str
    kind: str
    ends: tuple[str, ...]


_BETWEEN = re.compile(r"(?:between\s+)?(?P<a>.+?)\s+(?:to|and)\s+(?P<b>.+)", re.IGNORECASE)
_SIDE = re.compile(r"(?P<side>north|south|east|west)\s+of\s+(?P<x>.+)", re.IGNORECASE)


@lru_cache(maxsize=4096)
def stretch_of(label: object) -> Stretch | None:
    """The stretch a printed row name limits itself to, or None where it
    holds the whole street or the bracket does not read as one of the two
    forms (the row then holds everywhere)."""
    m = re.search(r"\(([^)]*)\)", str(label or ""))
    if m is None:
        return None
    text = m.group(1).strip()
    street = street_key(label)
    side = _SIDE.fullmatch(text)
    if side is not None:
        x = street_key(side.group("x"))
        return Stretch(street, side.group("side").lower(), (x,)) if x and street else None
    two = _BETWEEN.fullmatch(text)
    if two is not None:
        a, b = street_key(two.group("a")), street_key(two.group("b"))
        if a and b and street and a != b:
            return Stretch(street, "between", (a, b))
    return None


@lru_cache(maxsize=65536)
def _named(name: str, wanted: str) -> bool:
    """Whether a centreline's name is the street ``wanted`` (keyed), allowing
    a code's name that leaves the street type off."""
    got = street_key(name)
    if got == wanted:
        return True
    if wanted.rsplit(" ", 1)[-1] in _TYPE_WORDS:
        return False
    head, _, last = got.rpartition(" ")
    return last in _TYPE_WORDS and head == wanted


def _pieces(streets: Lines, wanted: str, near: Any) -> tuple[int, ...]:
    """The lines of the street ``wanted`` near a point, by index."""
    return tuple(i for i in streets.near(near, STRETCH_REACH_FT) if _named(streets.names[i], wanted))


#: Readings :attr:`~flats.geom.corridor.Lines.memo` keeps for this module.
_MEMO_KEPT = 20_000


def _crossing(run: Any, cross: Sequence[Any]) -> Any | None:
    """Where the end street ``cross`` meets ``run``: one place, or None where
    it meets it nowhere or at two places apart."""
    if not cross:
        return None
    from shapely.ops import unary_union

    hit = run.intersection(unary_union(list(cross)).buffer(_MEET_FT))
    if hit.is_empty:
        return None
    if unary_union(list(getattr(hit, "geoms", [hit]))).buffer(_ONE_CROSSING_FT / 2).geom_type != "Polygon":
        return None
    return hit.centroid


def _stretch_reading(stretch: Stretch, points: Sequence[Any], streets: Lines) -> bool | None:
    """Whether a lot line (its sample ``points``) lies on ``stretch``: False
    where every point is read past an end by more than
    :data:`STRETCH_MARGIN_FT` along one unbroken run of the street, True
    where a point is read inside, None where any point is not read."""
    own = _pieces(streets, stretch.street, points[0])
    if not own:
        return None
    key = ("stretch", stretch, own, tuple(_pieces(streets, end, points[0]) for end in stretch.ends))
    memo = streets.memo
    if key not in memo:
        if len(memo) >= _MEMO_KEPT:
            memo.clear()
        memo[key] = _stretch_run(stretch, own, key[3], streets)
    held = memo[key]
    if held is None:
        return None
    run, at, lo, hi = held
    got: set[bool] = set()
    for p in points:
        if run.distance(p) > FRONT_REACH_FT:
            return None
        t = run.project(p)
        past = t < lo - STRETCH_MARGIN_FT or t > hi + STRETCH_MARGIN_FT
        if past and stretch.kind != "between":
            # Off one side only where the compass agrees too.
            x = at[0]
            ax = {"north": p.y < x.y - STRETCH_MARGIN_FT, "south": p.y > x.y + STRETCH_MARGIN_FT,
                  "east": p.x < x.x - STRETCH_MARGIN_FT, "west": p.x > x.x + STRETCH_MARGIN_FT}[stretch.kind]
            if not ax:
                return None
        got.add(not past)
    return True if True in got else False


def _stretch_run(
    stretch: Stretch, own: tuple[int, ...], ends: tuple[tuple[int, ...], ...], streets: Lines
) -> tuple[Any, list[Any], float, float] | None:
    """The one unbroken run of the street that holds ``stretch`` (its lines
    ``own``), where the end streets (``ends``) meet it, and how far along it
    the stretch runs; None where the lines do not tell. Worked out once for
    one set of lines: every lot near them reads the same."""
    from shapely.ops import linemerge, unary_union

    joined = unary_union([streets.lines[i] for i in own])
    merged = joined if joined.geom_type == "LineString" else linemerge(joined)
    runs = list(getattr(merged, "geoms", [merged]))
    at = [_crossing(merged, [streets.lines[i] for i in cross]) for cross in ends]
    if any(p is None for p in at):
        return None
    held = [r for r in runs if all(r.distance(p) <= _ONE_CROSSING_FT / 2 for p in at)]
    if len(held) != 1:
        return None
    run = held[0]
    ts = [run.project(p) for p in at]
    if stretch.kind == "between":
        lo, hi = min(ts), max(ts)
    else:
        # Which way along the run the named side lies: the run's points 200
        # ft either side of the crossing, compared on the compass.
        t0 = ts[0]
        ahead, behind = run.interpolate(min(run.length, t0 + 200.0)), run.interpolate(max(0.0, t0 - 200.0))
        axis = {"north": (0, 1), "south": (0, -1), "east": (1, 0), "west": (-1, 0)}[stretch.kind]
        lean = (ahead.x - behind.x) * axis[0] + (ahead.y - behind.y) * axis[1]
        if abs(lean) < 1.0:
            return None
        lo, hi = (t0, math.inf) if lean > 0 else (-math.inf, t0)
    return run, at, lo, hi


#: The compass words a street name can start with.
_COMPASS = frozenset({"N", "S", "E", "W", "NE", "NW", "SE", "SW"})

#: How far from a lot line a centreline carrying a row's printed direction
#: is looked for (three miles): a row whose printed direction no street of
#: that name nearby carries cannot be told apart by it, and holds every
#: direction as before (:func:`_direction_reading`).
DIRECTION_REACH_FT = 15_840.0


@lru_cache(maxsize=4096)
def printed_direction(label: object) -> str:
    """The compass word a row's printed street name starts with ("SE" of
    "SE 10th Ave (SE Walnut St to SE Oak St)"), or "" for none."""
    head = re.sub(r"\([^)]*\)", " ", str(label or "")).upper().replace(".", " ").split()
    return head[0] if len(head) > 1 and head[0] in _COMPASS else ""


def _lead(name: object) -> str:
    words = str(name or "").upper().replace(".", " ").split()
    return words[0] if len(words) > 1 and words[0] in _COMPASS else ""


def _direction_reading(direction: str, street: str, points: Sequence[Any], streets: Lines) -> bool | None:
    """Whether a lot line (its sample ``points``) is on the row's street as
    printed with its compass word ``direction`` (Hillsboro Table
    12.50.130-1 names SE 10th Ave, not NE or NW 10th, FOLLOWUPS 205 item 5).

    False -- off the row -- where every centreline of the name ``street``
    beside the line carries a different compass word, and a centreline of
    that name carrying ``direction`` runs within :data:`DIRECTION_REACH_FT`
    (so the print names a street the map holds). True where one beside the
    line carries it, or carries none. None where none of that name is beside
    the line, or the printed direction is on no street of that name nearby:
    the row then holds as it did (a code naming a street by an older
    quadrant, as Hillsboro's NW Brogden St, N Dennis Ave, NW Hyde St and NW
    Brookwood Ave, which the map holds only as NE, SW/NW, NE and SE)."""
    beside: set[str] = set()
    for p in points:
        beside.update(_lead(streets.names[i]) for i in streets.near(p, FRONT_REACH_FT) if street_key(streets.names[i]) == street)
    if not beside:
        return None
    if direction in beside or "" in beside:
        return True
    held = any(
        _lead(streets.names[i]) == direction and street_key(streets.names[i]) == street
        for i in streets.near(points[0], DIRECTION_REACH_FT)
    )
    return False if held else None


def stretch_readings(
    edge: Sequence[Any], names: Sequence[str] | None, labels: Sequence[str], streets: Lines
) -> dict[str, bool | None]:
    """Each row ``label`` whose street the line may be on, read for whether
    the line lies on the row's stretch (:func:`_stretch_reading`), and, for a
    row printed with a compass word, on the street of that direction
    (:func:`_direction_reading`): off either is off the row."""
    if not names or not labels:
        return {}
    got = _samples(edge)
    if got is None:
        return {}
    points, _ = got
    out: dict[str, bool | None] = {}
    for label in labels:
        stretch = stretch_of(label)
        street = stretch.street if stretch is not None else street_key(label)
        if street not in names:
            continue
        direction = printed_direction(label)
        if direction:
            facing = _direction_reading(direction, street, points, streets)
            if facing is False:
                out[label] = False
                continue
            if stretch is None:
                out[label] = facing
                continue
        if stretch is not None:
            out[label] = _stretch_reading(stretch, points, streets)
    return out


def _inward(edge: Sequence[Any], lot: Any) -> tuple[float, float] | None:
    """The unit normal of a lot line pointing into ``lot``, or None where the
    lot has no shape or the line's two sides do not tell it."""
    if lot is None or lot.is_empty:
        return None
    from shapely.geometry import Point

    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    length = math.hypot(x2 - x1, y2 - y1)
    if length <= 0:
        return None
    nx, ny = -(y2 - y1) / length, (x2 - x1) / length
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    for step in (0.5, 2.0):
        left = lot.contains(Point(mx + nx * step, my + ny * step))
        right = lot.contains(Point(mx - nx * step, my - ny * step))
        if left != right:
            return (nx, ny) if left else (-nx, -ny)
    return None


#: Feet off the tax lot's shape a centreline's nearest point may stand and
#: still be read as on the lot (a lot drawn to the centre line itself).
ON_LOT_TOL_FT = 0.5

#: Set by :func:`measure` while it reads one street line: :func:`_signed`
#: notes each point where the centreline stood on the lot's side of the line
#: but off the lot -- the jog reading of FOLLOWUPS 158, which reads the
#: street as across the line where the reading before it read the road as
#: drawn into the lot. :func:`measure` hands the lines so read back
#: (``jogs``), so a bound can name the lots the jog reading moved (rel11 move
#: read G1).
_JOGGED: ContextVar[list[bool] | None] = ContextVar("dedication_jogged", default=None)


#: The last lot :func:`_on_lot_shape` drew, with its shape: one lot's points
#: are read one after another.
_ON_LOT: tuple[Any, Any] = (None, None)


def _on_lot_shape(lot: Any) -> Any:
    """The tax lot's shape :data:`ON_LOT_TOL_FT` wider, drawn once per lot."""
    global _ON_LOT
    held, shape = _ON_LOT
    if held is not lot:
        import shapely

        shape = lot.buffer(ON_LOT_TOL_FT)
        shapely.prepare(shape)
        _ON_LOT = (lot, shape)
    return shape


def _signed(line: Any, p: Any, inward: tuple[float, float] | None, lot: Any = None) -> float:
    """The distance from lot-line point ``p`` to centreline ``line``, NEGATIVE
    where the centreline lies on the lot's side of the line (the tax lot is
    drawn over the road, FOLLOWUPS 67 (b)). Unsigned without the lot.

    With the lot's shape, the centreline's nearest point must also stand on
    the lot: a short jog in the lot line square to the street (Washington
    County 1S212AD01301's 10 ft step) has the street off to its side, and
    the nearest point a hair past its inward side read the whole road as
    drawn into the lot -- an 80 ft strip round a 10 ft line (FOLLOWUPS 158).
    Off the lot, the street is across the line, read as before."""
    d = float(line.distance(p))
    if d <= 0.0 or (inward is None and lot is None):
        return d
    c = line.interpolate(line.project(p))
    if inward is not None:
        toward = (c.x - p.x) * inward[0] + (c.y - p.y) * inward[1] > 0
        on_lot = toward and (lot is None or bool(_on_lot_shape(lot).covers(c)))
        inside = toward and on_lot
        if toward and not on_lot:
            seen = _JOGGED.get()
            if seen is not None:
                seen.append(True)
    else:
        inside = bool(lot.contains(c))
    return -d if inside else d


def applies(layer_id: str | None) -> bool:
    """Whether ``layer_id``'s lots are measured."""
    return bool(layer_id) and any(layer_id == s or layer_id.startswith(f"{s}/") for s in LAYERS)


def _streets_for(layer_id: str | None, maps: Sequence[ClassMap]) -> ClassMap | None:
    """The map whose RLIS streets the half-width is read off: the county map,
    which keeps Metro's whole file, for a Washington County layer; the map
    :data:`STREETS_FROM` names; else the first map serving the layer. None
    where none is loaded: every line is then unmeasured (the worst case)."""
    by_key = {m.key: m for m in maps}
    if layer_id and layer_id.startswith("or/washington/") and "street_class_washington" in by_key:
        return by_key["street_class_washington"]
    if layer_id in STREETS_FROM and STREETS_FROM[layer_id] in by_key:
        return by_key[STREETS_FROM[layer_id]]
    serving = [m for m in maps if m.covers(layer_id)]
    return serving[0] if serving else None


def half_width_ft(edge: Sequence[float], cmap: ClassMap) -> tuple[float | None, bool]:
    """One street lot line's measured half-width, and whether the street is public.

    The smallest centreline distance over the sample points that have a
    street beside them, or the :func:`_nearest` reading where fewer than
    :data:`MIN_MEASURED` do (None where even that finds nothing). The street
    is public unless a point abuts a private road or drive.
    """
    width, public, _ = read_line(edge, cmap)
    return width, public


def read_line(
    edge: Sequence[float], cmap: ClassMap, through_private: bool = False, lot: Any = None
) -> tuple[float | None, bool, tuple[str, ...] | None]:
    """:func:`half_width_ft` and the names of the streets the line may be on
    (:func:`street_key`), None where some point has no street within reach.

    ``through_private`` measures a line on a private road as on any street
    (the public flag still says private), for a city map that calls the
    street public (:func:`measure`). With the ``lot``'s shape, a centreline
    on the lot's side of the line reads negative (:func:`_signed`)."""
    got = _samples(edge)
    if got is None:
        return None, True, None
    points, own = got
    inward = _inward(edge, lot)
    widths: list[float] = []
    names: set[str] = set()
    public = True
    for p, s in zip(points, fronts_of(edge, points, own, cmap.streets)):
        if s is None:
            continue
        if cmap.types[s] in PRIVATE_TYPES:
            if not through_private:
                return None, False, None
            public = False
        widths.append(_signed(cmap.streets.lines[s], p, inward, lot))
        names.add(street_key(cmap.streets.names[s]))
    if len(widths) >= MIN_MEASURED:
        return min(widths), public, tuple(sorted(names))
    width, near_public, near_names = _nearest(points, cmap, through_private, inward, lot)
    if width is None and public and near_public:
        # A line on a road too wide for either reading above: measured
        # across the right-of-way, the names left unread.
        return _across(edge, points, cmap, inward), True, None
    return width, public and near_public, near_names


#: How near a lot line's midpoint a centreline must run for quadfit s4's
#: midpoint test to call the line a street line (``street_threshold_ft``).
#: A street line with none that near is one s4 read across a wide
#: right-of-way (``_open_way``, 2026-11-18), and only such a line is
#: measured by :func:`_across`.
WIDE_LINE_FT = 50.0

#: OpenStreetMap ``fclass`` values that are a street: a line of one of them
#: nearer than Metro's centreline brings :func:`_across`'s reading in. Its
#: service roads, footways and cycle tracks are no street's centre line.
OSM_STREETS: frozenset[str] = frozenset({
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified",
    "residential", "living_street",
})


def _across(
    edge: Sequence[float],
    points: Sequence[Any],
    cmap: ClassMap,
    inward: tuple[float, float] | None,
) -> float | None:
    """The half-width of a line on a road too wide for
    :data:`~flats.geom.corridor.FRONT_REACH_FT` (Milwaukie 11E36AD07300 on
    Highway 224, its centre line 70 ft out): unmeasured until 2026-11-19,
    so the lot gave up the whole distance and read RED.

    From each sample point a ray runs square off the lot, away from it,
    :data:`~flats.geom.corridor.CORRIDOR_REACH_FT` long -- the ray s4 found
    the street with. The reading at the point is its distance to the
    nearest centreline the ray crosses (or OpenStreetMap street,
    :data:`OSM_STREETS`): the street across the line, or something nearer
    than it, so the strip asked for is never short. The line's reading is
    the smallest over at least :data:`MIN_MEASURED` points.

    None -- unmeasured, the whole distance -- where the lot's shape does
    not tell which side is off the lot, where a centreline runs within
    :data:`WIDE_LINE_FT` of the line's midpoint (not a wide-road line: the
    readings above are the ones that failed, and stay failed), where too
    few rays cross a centreline, and where the nearest one a ray crosses
    is a private road or drive.
    """
    if inward is None:
        return None
    from shapely.geometry import LineString, Point

    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    if cmap.streets.near(Point((x1 + x2) / 2, (y1 + y2) / 2), WIDE_LINE_FT):
        return None
    widths: list[float] = []
    for p in points:
        ray = LineString(
            [(p.x, p.y), (p.x - inward[0] * CORRIDOR_REACH_FT, p.y - inward[1] * CORRIDOR_REACH_FT)]
        )
        crossed = [int(i) for i in cmap.streets.tree.query(ray, predicate="intersects")]
        if not crossed:
            continue
        s = min(crossed, key=lambda i: cmap.streets.lines[i].distance(p))
        if cmap.types[s] in PRIVATE_TYPES:
            return None
        d = float(cmap.streets.lines[s].distance(p))
        if cmap.osm is not None:
            for i in cmap.osm.tree.query(ray, predicate="intersects"):
                if cmap.osm_classes[int(i)] in OSM_STREETS:
                    d = min(d, float(cmap.osm.lines[int(i)].distance(p)))
        widths.append(d)
    return min(widths) if len(widths) >= MIN_MEASURED else None


def _nearest(
    points: Sequence[Any],
    cmap: ClassMap,
    through_private: bool = False,
    inward: tuple[float, float] | None = None,
    lot: Any = None,
) -> tuple[float | None, bool, tuple[str, ...] | None]:
    """The reading for a line no centreline runs beside (a stub, a curve):
    the distance to the nearest centreline of any bearing within reach of
    EVERY sample point. It can only be shorter than the distance to the
    street the lot truly abuts, so the strip it asks for is never short. Every
    street within reach of a point counts as one the line may be on, so a
    named distance is never missed. None where some point has no centreline
    within reach."""
    widths: list[float] = []
    names: set[str] = set()
    public = True
    for p in points:
        near = cmap.streets.near(p, FRONT_REACH_FT)
        if not near:
            return None, public, None
        s = min(near, key=lambda i: cmap.streets.lines[i].distance(p))
        if cmap.types[s] in PRIVATE_TYPES:
            if not through_private:
                return None, False, None
            public = False
        names.update(street_key(cmap.streets.names[i]) for i in near)
        d = _signed(cmap.streets.lines[s], p, inward, lot)
        if cmap.osm is not None:
            # A street Metro's file lacks may run closer: OpenStreetMap's roads
            # can only bring the reading in, never push it out. Unsigned: its
            # service roads and drives run inside lots, and are no street.
            d = min([d, *(float(cmap.osm.lines[i].distance(p)) for i in cmap.osm.near(p, FRONT_REACH_FT))])
        widths.append(d)
    return min(widths), public, tuple(sorted(names))


def on_route(edge: Sequence[Any], streets: ClassMap, route: ClassMap, *, some: bool = False) -> bool | None:
    """Whether one street lot line lies on a route ``route`` draws (a
    :data:`ROUTE_MAPS` map): True where at any sample point a route line runs
    along the street the line abuts there (abreast of the point, within
    :data:`~flats.geom.corridor.COINCIDE_FT` of the centreline's foot: the
    modal maps are drawn on Metro's centrelines); False only where EVERY
    point abuts a street (``streets``' centrelines, the whole city's) and no
    route line runs along any of them; None -- read as on the route, the
    wider -- where some point abuts no street.

    A route only ever widens the street, so being on one at a single point
    is enough, and being off one needs every point read -- or, with
    ``some`` (:data:`SOME_POINT_MAPS`), one point read and none on the map."""
    got = _samples(edge)
    if got is None:
        return None
    points, own = got
    off = True
    seen = False
    for p, s in zip(points, fronts_of(edge, points, own, streets.streets)):
        if s is None:
            if not some:
                off = False
            continue
        seen = True
        street = streets.streets.lines[s]
        foot = street.interpolate(street.project(p))
        for i in route.lines.near(p, CORRIDOR_REACH_FT):
            if _coincides(route.lines.lines[i], p, foot, own):
                return True
    return False if off and seen else None


def _reads(cmap: ClassMap, layer_id: str | None) -> bool:
    places = READS.get(cmap.key, ())
    return bool(layer_id) and any(layer_id == s or layer_id.startswith(f"{s}/") for s in places)


def measure(
    edges: Iterable[Sequence[Any]],
    layer_id: str | None,
    maps: Sequence[ClassMap],
    lot: Any = None,
    stretches: Sequence[str] = (),
    jogs: list[tuple[float, float, float, float]] | None = None,
) -> list[list[Any]]:
    """Every street line of one lot, as ``[x1, y1, x2, y2, half_width_ft,
    public, names, classes, on_stretch]`` -- the half-width None where
    unmeasured and negative where the centre line is on the lot's side
    (``lot``, the tax lot's shape), the names None where unread, ``classes``
    the class name on each map read for the layer (``{map key: class or
    None}``), ``on_stretch`` each row label of ``stretches`` whose street the
    line may be on, read for its stretch (:func:`stretch_readings`; ``{label:
    True, False or None}``). Empty where no map gives the streets.

    ``jogs``, given, gets the :func:`key` of each line whose reading met a
    centreline on the lot's side of it but off the lot (:data:`_JOGGED`,
    FOLLOWUPS 158): a mark, nothing more; the rows are the same either way."""
    cmap = _streets_for(layer_id, maps)
    if cmap is None:
        return []
    ranked = [m for m in maps if _reads(m, layer_id)]
    lines = [e for e in edges if len(e) >= 5 and e[4] == STREET_CLASS]
    reads = []
    for e in lines:
        seen: list[bool] = []
        token = _JOGGED.set(seen)
        try:
            reads.append(read_line(e, cmap, lot=lot))  # type: ignore[arg-type]
        finally:
            _JOGGED.reset(token)
        if seen and jogs is not None:
            jogs.append(_line_key(*(float(v) for v in e[:4])))
    ranks = {
        m.key: _lot_ranks(lines, [names for _, _, names in reads], m) for m in ranked if m.key not in ROUTE_MAPS
    }
    # A city map naming its private streets: Metro's "private" alone gives up
    # nothing only where that map agrees (:func:`_private_reading`).
    named = {m.key: m for m in ranked if m.by_name}
    for key in _name_matched(layer_id):
        for i, (e, (_, public, _)) in enumerate(zip(lines, reads)):
            if public:
                continue
            width, _, names = read_line(e, cmap, through_private=True, lot=lot)  # type: ignore[arg-type]
            got, city_width = _private_reading(e, cmap, named.get(key), _inward(e, lot), lot)
            if got == "private":
                continue
            reads[i] = (width if city_width is None else city_width, True, names)
            ranks.setdefault(key, [None] * len(lines))[i] = None if got == "unread" else got  # type: ignore[assignment]
    out: list[list[Any]] = []
    for i, (e, (width, public, names)) in enumerate(zip(lines, reads)):
        classes: dict[str, str | None] = {}
        for m in ranked:
            if m.key in ROUTE_MAPS:
                on = on_route(e, cmap, m, some=m.key in SOME_POINT_MAPS)  # type: ignore[arg-type]
                classes[m.key] = None if on is None else (ON_ROUTE if on else "")
                continue
            rank = ranks[m.key][i]
            classes[m.key] = None if rank is None else BUCKETS.get(m.key, {}).get(rank)
        out.append(
            [
                *(round(float(v), 3) for v in e[:4]),
                None if width is None else round(width, 3),
                public,
                None if names is None else list(names),
                classes,
                stretch_readings(e, names, stretches, cmap.streets),
            ]
        )
    return out


def _name_matched(layer_id: str | None) -> list[str]:
    """The maps read for ``layer_id`` that name their streets (Tigard's), loaded
    or not: a private street there needs that map's agreement."""
    return [
        key
        for key, places in READS.items()
        if key in CLASS_MAPS
        and CLASS_MAPS[key].name_field is not None
        and bool(layer_id)
        and any(layer_id == s or layer_id.startswith(f"{s}/") for s in places)
    ]


def _private_reading(
    edge: Sequence[Any],
    streets: ClassMap,
    cmap: ClassMap | None,
    inward: tuple[float, float] | None = None,
    lot: Any = None,
) -> tuple[str | int, float | None]:
    """What a city map that names its streets says of a lot line Metro puts
    on a private road or drive, and the half-width to take if it calls the
    street public.

    Read at the sample points on the private road (every point, where none
    has a centreline beside it): a city line runs along the line there where
    it runs beside such a point -- abreast and parallel -- within
    :data:`~flats.geom.corridor.CORRIDOR_REACH_FT` carrying the private
    road's name, or within :data:`~flats.geom.corridor.FRONT_REACH_FT`
    whatever its name. A public street the private drive meets end-on (an
    arterial at a mall entrance) is not beside it. A corner piece beside no
    centreline also takes a public street within reach that the city
    classes, by name (it is on that street's corner).

    ``"private"`` -- the line gives up nothing -- where no city line runs
    along it, or every one that does is private. A public classed line along
    it gives its rank (the busiest one): the city calls the street public,
    its row applies, and the half-width is measured to that city line at the
    private points (Metro's centreline at any public ones), not to the
    private drive's. An unranked line (a Freeway, an "Other") or no map
    loaded: ``"unread"``, the deepest distance (Steph's two-source rule,
    2026-10-09: the permissive answer needs both maps)."""
    if cmap is None:
        return "unread", None
    got = _samples(edge)  # type: ignore[arg-type]
    if got is None:
        return "unread", None
    points, own = got
    private: list[tuple[Any, str, int | None]] = []
    public_widths: list[float] = []
    for p, s in zip(points, fronts_of(edge, points, own, streets.streets)):
        if s is None:
            continue
        if streets.types[s] in PRIVATE_TYPES:
            private.append((p, street_key(streets.streets.names[s]), s))
        else:
            public_widths.append(_signed(streets.streets.lines[s], p, inward, lot))
    along: dict[int, list[tuple[Any, int | None]]] = {}
    if not private:
        # A corner cut-off or curve piece no centreline runs beside: it may be
        # on any street within reach. A public one the city classes -- its
        # line of the same name within reach of every point -- gives its row,
        # measured to that line (the piece is on that street's corner).
        private = [(p, "", None) for p in points]
        public_names: set[str] = set()
        for p in points:
            public_names.update(
                street_key(streets.streets.names[j])
                for j in streets.streets.near(p, FRONT_REACH_FT)
                if streets.types[j] not in PRIVATE_TYPES
            )
        public_names.discard("")
        for i in cmap.lines.near(points[0], FRONT_REACH_FT):
            line = cmap.lines.lines[i]
            if street_key(cmap.lines.names[i]) in public_names and all(
                line.distance(p) <= FRONT_REACH_FT for p in points
            ):
                along[i] = [(p, None) for p in points]
    for p, name, s in private:
        for i in cmap.lines.near(p, CORRIDOR_REACH_FT):
            line = cmap.lines.lines[i]
            named = bool(name) and street_key(cmap.lines.names[i]) == name
            if _abreast(line, p, own, CORRIDOR_REACH_FT if named else FRONT_REACH_FT):
                along.setdefault(i, []).append((p, s))
    ranks = [cmap.ranks[i] for i in along]
    if any(r is None for r in ranks):
        return "unread", None
    public = [i for i in along if cmap.ranks[i] != PRIVATE_RANK]
    if not public:
        return "private", None
    widths = list(public_widths)
    for i in public:
        line = cmap.lines.lines[i]
        for p, s in along[i]:
            d = _signed(line, p, inward, lot)
            if s is not None:
                # The city's line drawn on the private road itself (the same
                # road, a few feet apart): the nearer of the two centrelines.
                drive = streets.streets.lines[s]
                if float(line.distance(drive.interpolate(drive.project(p)))) <= COINCIDE_FT:
                    d = min(d, _signed(drive, p, inward, lot))
            widths.append(d)
    return max(cmap.ranks[i] for i in public), min(widths)  # type: ignore[type-var]


def _lot_ranks(
    lines: Sequence[Sequence[Any]], names: Sequence[tuple[str, ...] | None], cmap: ClassMap
) -> list[int | None]:
    """Each street line's class rank on ``cmap``: :func:`edge_rank`, or, for a
    line it leaves unread, the busiest rank read for that line's street(s)
    on the lot's other lines.

    A corner cut-off or a short curve piece has no TSP line abreast at some
    sample point, so its own reading fails; left unread it takes the zone's
    deepest distance (61 ft on a Sherwood local street). Where every street
    the piece may be on (one, or the two of a corner) is read with a class on
    another line of the same lot, the piece takes the busiest class read for
    any of them there and on the piece's own sample points -- the rank only
    rises with the distance on every map here, so it is never shallower than
    either street it may be on (the deeper of the two, coordinator ruling
    2026-10-14). A piece with no name, or with any street read on no other
    line of this lot, stays unread: the worst case."""
    own = [edge_rank(e, cmap) for e in lines]  # type: ignore[arg-type]
    by_name: dict[str, int] = {}
    for rank, got in zip(own, names):
        if rank is not None and got is not None and len(got) == 1:
            by_name[got[0]] = max(rank, by_name.get(got[0], rank))
    out: list[int | None] = []
    for e, rank, got in zip(lines, own, names):
        if rank is None and got and all(n in by_name for n in got):
            seen = [r for r in _point_ranks(e, cmap) if r is not None]
            rank = max([by_name[n] for n in got] + seen)
        out.append(rank)
    return out


def _point_ranks(edge: Sequence[Any], cmap: ClassMap) -> list[int | None]:
    got = _samples(edge)  # type: ignore[arg-type]
    if got is None:
        return []
    points, own = got
    return [_rank_at(p, own, cmap) for p in points]


def key(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
    """The coordinates a measured line is looked up by."""
    return (round(float(x1), 3), round(float(y1), 3), round(float(x2), 3), round(float(y2), 3))


#: :func:`key` by another name, for :func:`measure`, whose loop names a map
#: ``key``.
_line_key = key


def _number(v: object) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


@dataclass(frozen=True)
class Rule:
    """One zone's distances to centre line: by class (read off the map
    ``class_by`` names), by street name, and for a street the name list
    leaves out."""

    classes: Mapping[str, float]
    class_by: str | None
    named: tuple[tuple[str, float], ...]
    other: float | None
    #: class -> designation -> distance (``row_to_centerline_by_designation``),
    #: halved like ``classes`` where the code states widths.
    by_designation: Mapping[str, Mapping[str, float]] = dataclasses.field(default_factory=dict)
    #: Streets the name list holds with no figure: the code names them and
    #: leaves the distance to someone else (King City 16.80.060 A.2.a, Pacific
    #: Highway "as determined by the Oregon Department of Transportation").
    #: A line on one is read like an unread name -- :meth:`deepest` -- not as
    #: a street the list leaves out, whose distance the code does state.
    unstated: tuple[str, ...] = ()
    #: Each row of ``named`` as the code prints it, bracketed stretch and all:
    #: a row limited to one stretch (:func:`stretch_of`) holds unless the
    #: line is read off it.
    labels: tuple[str, ...] = ()
    #: Half of :data:`EVERY_STREET_WIDTH_FIELD`: the distance every street
    #: line reaches at the least, listed by name or not.
    floor: float | None = None
    #: Half of each :data:`EVERY_STREET_BY_CLASS_FIELD` row, keyed by the
    #: reading it is (:data:`WIDTH_ROWS`): what :meth:`floor_for` narrows
    #: :attr:`floor` to on a line whose class is read.
    floor_rows: Mapping[tuple[str, str], float] = dataclasses.field(default_factory=dict)
    #: :data:`ARTERIAL_CENTRE_FIELD` and :data:`ARTERIAL_ROW_FIELD`, as printed.
    arterial_centre: float | None = None
    arterial_row: float | None = None
    #: Inside :func:`narrowed` only: class -> the distance at the bottom of
    #: the range whose top :attr:`classes` holds (``road_ranges.yaml``), and
    #: the same for :attr:`floor_rows`. Read for a line whose class is read;
    #: :meth:`deepest`, and so an unread line, keeps the tops.
    narrow: Mapping[str, float] = dataclasses.field(default_factory=dict)
    narrow_rows: Mapping[tuple[str, str], float] = dataclasses.field(default_factory=dict)
    #: Half of :data:`COUNTY_FACILITY_FIELD`, and inside :func:`narrowed` the
    #: half of its printed bottom (read for a line the county map reads on).
    county: float | None = None
    county_low: float | None = None
    #: Half of :data:`WIDENED_FIELD` and :data:`WIDENED_CURB_FIELD`: what a line a :data:`WIDENED_BY` map
    #: draws adds to its rows. ``reading`` is the :func:`narrowed` reading
    #: open when the rule was read ("" for none): it adds nothing there.
    widened: float | None = None
    reading: str = ""

    def yard_floor(self, classes: Mapping[str, str | None], from_centre: float) -> float:
        """The least yard one street line takes behind its new lot line for
        the arterial special setback: the centre-line distance less the
        ``from_centre`` the new line stands at, or the distance behind the
        planned right-of-way, whichever is greater (Wilsonville
        4.177(.02)C.3: "55 feet from the centerline or 25 feet from the
        right-of-way designated on the Master Plan, whichever is greater").
        Zero where the code has none, or on a line its class map reads as no
        arterial; a line whose class is unread takes it."""
        if self.arterial_centre is None and self.arterial_row is None:
            return 0.0
        bucket = classes.get(CLASS_BY_MAP.get(self.class_by or "", ""))
        if bucket is not None and "arterial" not in bucket:
            return 0.0
        return max((self.arterial_centre or 0.0) - from_centre, self.arterial_row or 0.0, 0.0)

    def floor_for(
        self,
        classes: Mapping[str, str | None],
        zone: str | None = None,
        across: Sequence[str] | None = None,
    ) -> float:
        """The every-street distance one line reaches at the least.

        :attr:`floor` (the widest) unless the code prints it by class
        (:attr:`floor_rows`). Then a line takes its class row -- the class
        read off the ``row_to_centerline_class_by`` map -- widened to each
        route row it lies on, and keeps the widest where its class is
        unread or has no row, where a route map with a row is unread or not
        measured, and where the lot's
        ``zone`` or a zone ``across`` the street is one the rows do not
        reach (:data:`FULL_WIDTH_ZONES`) or the zones across are unread.
        A line on a route map that widens the street with no row
        (:data:`WIDENED_BY`) adds :attr:`widened` to what it takes, off the
        zones the rows do not reach; a line unread on that map, or with its
        zones across unread, takes the wider of that and the widest.
        A line on a county street (:data:`COUNTY_FACILITY_MAPS`), or unread
        on that map, reaches :attr:`county` at the least."""
        got = self._city_floor(classes, zone, across)
        key = COUNTY_FACILITY_MAPS.get(self.class_by or "")
        if self.county is None or key is None:
            return got
        on = classes.get(key)
        if on == "":
            return got
        if on == ON_ROUTE and self.county_low is not None:
            return max(got, self.county_low)
        return max(got, self.county)

    def _city_floor(
        self,
        classes: Mapping[str, str | None],
        zone: str | None = None,
        across: Sequence[str] | None = None,
    ) -> float:
        if not self.floor_rows:
            return self.floor or 0.0
        widest = self.floor if self.floor is not None else max(self.floor_rows.values())
        by = self.class_by or ""
        full = FULL_WIDTH_ZONES.get(by, frozenset())
        if zone in full or any(z in full for z in across or ()):
            return widest
        on = [classes.get(key) for key in WIDENED_BY.get(by, ())]
        drawn = ON_ROUTE in on
        lows = {} if drawn and self.reading == ROW_TOP else self.narrow_rows
        got = self._row_floor(classes, widest, lows)
        if any(v != "" for v in on):
            if self.widened is None:
                return widest
            if not self.reading:
                got += self.widened
        unread = None in on or (full and not across)
        return max(got, widest) if unread else got

    def _row_floor(
        self,
        classes: Mapping[str, str | None],
        widest: float,
        narrow_rows: Mapping[tuple[str, str], float],
    ) -> float:
        """The class and route rows' own answer (:meth:`floor_for`), before
        any widening, read at ``narrow_rows`` where one is held."""
        by = self.class_by or ""
        base = CLASS_BY_MAP.get(by, "")
        read = (base, classes.get(base) or "")
        got = self.floor_rows.get(read)
        if got is None:
            return widest
        got = narrow_rows.get(read, got)
        for (key, value), ft in self.floor_rows.items():
            if key == base:
                continue
            on = classes.get(key)
            if on == value:
                got = max(got, narrow_rows.get((key, value), ft))
            elif on is None:
                got = max(got, ft)
        return got

    def deepest(self) -> float:
        """The deepest distance the zone states: what an unread line takes.
        Not :attr:`county`, which a line takes by the county map's own
        reading (:meth:`floor_for`), read or not."""
        return max([
            *self.classes.values(),
            *(ft for _, ft in self.named),
            *([self.other] if self.other is not None else []),
            *([self.floor] if self.floor is not None else []),
            *self.floor_rows.values(),
        ])

    def _by_class(self, classes: Mapping[str, str | None]) -> float:
        bucket = classes.get(CLASS_BY_MAP.get(self.class_by or "", ""))
        if bucket is None or bucket not in self.classes:
            return max(self.classes.values())
        return self.narrow.get(bucket, self.classes[bucket])

    def required(
        self,
        names: Sequence[str] | None,
        classes: Mapping[str, str | None],
        on_stretch: Mapping[str, bool | None] | None = None,
        zone: str | None = None,
        across: Sequence[str] | None = None,
    ) -> float:
        """The distance one street line must reach.

        A street the name list holds takes its listed distance (the deepest
        of the rows that hold there). A row limited to one stretch holds
        unless ``on_stretch`` reads the line OFF it (False); a street every
        row of which is read off is a street the list leaves out. Any other
        street takes its class's distance, or the unlisted distance, or none.
        An unread name, where names decide, and an unread class, where
        classes do, take :meth:`deepest` -- and so does a street the list
        names without a figure (:attr:`unstated`). Every line reaches the
        every-street distance at the least (:meth:`floor_for`, read with the
        lot's ``zone`` and the zones ``across`` the street).
        """
        if self.named and names is None:
            return max(self.deepest(), self.floor_for(classes, zone, across))
        return max(self._required(names, classes, on_stretch), self.floor_for(classes, zone, across))

    def _required(
        self,
        names: Sequence[str] | None,
        classes: Mapping[str, str | None],
        on_stretch: Mapping[str, bool | None] | None,
    ) -> float:
        if not self.named:
            return self._by_class(classes) if self.classes else (self.other or 0.0)
        listed = dict(self._listed(on_stretch or {}))
        got = []
        for n in names or ():
            if n in self.unstated and n not in listed:
                got.append(self.deepest())
            elif n in listed:
                got.append(listed[n])
            elif self.classes:
                got.append(self._by_class(classes))
            else:
                got.append(self.other or 0.0)
        if not got:
            got.append(self._by_class(classes) if self.classes else (self.other or 0.0))
        return max(got)

    def standin(
        self,
        classes: Mapping[str, str | None],
        own_zone: str | None,
        across: Sequence[str] | None,
    ) -> float | None:
        """The distance one street line must reach with the land on each side
        read from its ZONE, or None where that cannot be read.

        Oregon City's Table 16.12.016 row turns on "the comprehensive plan
        designation of the adjacent properties", the wider row where the two
        sides differ (16.12.streets.txt#L327-L332). Nothing maps the plan
        designation; Steph ruled 2026-10-14 (FOLLOWUPS 82) that the measured
        zone stands in for it -- the lot's own, and every zone the rays across
        the street found (``across``) -- through Table 17.06.030
        (:data:`DESIGNATIONS`). The answer is the widest row among the sides.
        None -- and so the widest row of the class (:meth:`required`) --
        where the class is unread or has no designation rows, where nothing is
        known of the land across, and where any side's zone maps to no row.
        A code that lists streets by name has no stand-in."""
        if not self.by_designation or self.named or own_zone is None or not across:
            return None
        bucket = classes.get(CLASS_BY_MAP.get(self.class_by or "", ""))
        rows = self.by_designation.get(bucket) if bucket is not None else None
        if not rows:
            return None
        names = DESIGNATIONS.get(self.class_by or "", {})
        sides = [names.get(z) for z in (own_zone, *across)]
        if any(d is None or d not in rows for d in sides):
            return None
        return max(rows[d] for d in sides if d is not None)

    def _listed(self, on_stretch: Mapping[str, bool | None]) -> list[tuple[str, float]]:
        best: dict[str, float] = {}
        for i, (n, ft) in enumerate(self.named):
            label = self.labels[i] if i < len(self.labels) else ""
            if on_stretch.get(label) is False and (stretch_of(label) is not None or printed_direction(label)):
                continue
            best[n] = max(ft, best.get(n, 0.0))
        return list(best.items())

    def stretch_labels(self) -> tuple[str, ...]:
        """The printed labels of the rows limited to one stretch, or to the
        street of one compass direction (:func:`printed_direction`)."""
        return tuple(label for label in self.labels if stretch_of(label) is not None or printed_direction(label))


def rule_of(rules: "ZoneResolution") -> Rule | None:
    """The zone's :class:`Rule`, or None where it states no distance."""
    classes = {c: n for c, f in CLASS_FIELDS.items() if (n := _number(rules.get(f))) is not None}
    reading = _NARROW.get()
    held = ranges_for(rules.jurisdiction) if reading else ()
    narrow = {
        c: low for c, f in CLASS_FIELDS.items()
        if c in classes and (low := _low_of(held, f, rules.get(f))) is not None
    }
    if rules.get(WIDTH_FIELD) is True:
        classes = {c: n / 2.0 for c, n in classes.items()}
        narrow = {c: n / 2.0 for c, n in narrow.items()}
    named: list[tuple[str, float]] = []
    labels: list[str] = []
    unstated: list[str] = []
    table = rules.get(NAMED_FIELD)
    if isinstance(table, (list, tuple)):
        for entry in table:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                continue
            ft = _number(entry[1])
            if ft is not None:
                named.append((street_key(entry[0]), ft))
                labels.append(str(entry[0]))
            elif entry[1] is None:
                unstated.append(street_key(entry[0]))
    if rules.get(WIDTH_FIELD) is True:
        named = [(n, ft / 2.0) for n, ft in named]
    widths = rules.get(NAMED_WIDTH_FIELD)
    if isinstance(widths, (list, tuple)):
        for entry in widths:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                continue
            ft = _number(entry[1])
            if ft is not None:
                named.append((street_key(entry[0]), ft / 2.0))
                labels.append(str(entry[0]))
    other = _number(rules.get(OTHER_FIELD))
    every = _number(rules.get(EVERY_STREET_WIDTH_FIELD))
    floor = every / 2.0 if every is not None else None
    by = rules.get(CLASS_BY_FIELD)
    floor_rows = _width_rows(rules.get(EVERY_STREET_BY_CLASS_FIELD), by if isinstance(by, str) else None)
    narrow_rows: dict[tuple[str, str], float] = {}
    table = rules.get(EVERY_STREET_BY_CLASS_FIELD)
    if held and isinstance(table, (list, tuple)):
        lows = [
            [entry[0], low if (low := _low_of(held, EVERY_STREET_BY_CLASS_FIELD, entry[1], entry[0])) is not None else entry[1]]
            for entry in table
            if isinstance(entry, (list, tuple)) and len(entry) == 2
        ]
        narrow_rows = {
            k: ft for k, ft in _width_rows(lows, by if isinstance(by, str) else None).items()
            if ft < floor_rows.get(k, ft)
        }
    centre = _number(rules.get(ARTERIAL_CENTRE_FIELD))
    behind = _number(rules.get(ARTERIAL_ROW_FIELD))
    county_width = _number(rules.get(COUNTY_FACILITY_FIELD))
    county = county_width / 2.0 if county_width is not None else None
    widened = _number(rules.get(WIDENED_FIELD))
    if widened is not None:
        widened += _number(rules.get(WIDENED_CURB_FIELD)) or 0.0
    county_low = _low_of(held, COUNTY_FACILITY_FIELD, county_width) if county_width is not None else None
    if not classes and not named and other is None and floor is None and not floor_rows and county is None:
        return None
    rows = _designation_rows(rules.get(DESIGNATION_FIELD))
    if rules.get(WIDTH_FIELD) is True:
        rows = {c: {d: n / 2.0 for d, n in got.items()} for c, got in rows.items()}
    return Rule(
        classes=classes,
        class_by=by if isinstance(by, str) else None,
        named=tuple(named),
        other=other,
        by_designation=rows,
        unstated=tuple(unstated),
        labels=tuple(labels),
        floor=floor,
        floor_rows=floor_rows,
        arterial_centre=centre,
        arterial_row=behind,
        narrow=narrow,
        narrow_rows=narrow_rows,
        county=county,
        county_low=None if county_low is None else county_low / 2.0,
        widened=None if widened is None else widened / 2.0,
        reading=reading,
    )


def _width_rows(table: object, class_by: str | None) -> dict[tuple[str, str], float]:
    """:data:`EVERY_STREET_BY_CLASS_FIELD` as ``{(map key, class): half
    width}`` through :data:`WIDTH_ROWS`. A row the city's labels do not
    know, or without a figure, is not read; so the line it would have
    narrowed keeps the widest. Two rows the labels read as one class (Gresham
    prints four local street types; its map says "Local") give the wider."""
    labels = WIDTH_ROWS.get(class_by or "", {})
    out: dict[tuple[str, str], float] = {}
    if not isinstance(table, (list, tuple)):
        return out
    for entry in table:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        ft = _number(entry[1])
        reading = labels.get(" ".join(str(entry[0]).lower().split()))
        if ft is not None and reading is not None:
            out[reading] = max(ft / 2.0, out.get(reading, 0.0))
    return out


def _designation_rows(table: object) -> dict[str, dict[str, float]]:
    """``row_to_centerline_by_designation`` as class -> designation -> feet.
    A row is ``[class / designation, feet]``, the class spelled as the code
    prints it (``minor arterial``) and keyed as :data:`CLASS_FIELDS` keys it;
    a row whose class is not one of those, or that does not split in two, is
    not read."""
    out: dict[str, dict[str, float]] = {}
    if not isinstance(table, (list, tuple)):
        return out
    for entry in table:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        ft = _number(entry[1])
        parts = [p.strip().lower() for p in str(entry[0]).split("/")]
        if ft is None or len(parts) != 2:
            continue
        cls = parts[0].replace(" ", "_")
        if cls in CLASS_FIELDS and parts[1]:
            out.setdefault(cls, {})[parts[1]] = ft
    return out


def depth_ft(required: float, half_width: float | None) -> float:
    """The strip a lot gives up on one street line: the shortfall, never
    below zero, and the whole distance where the half-width is unmeasured."""
    if half_width is None:
        return required
    return max(0.0, required - half_width)


def strip_sqft(edges: Iterable[Any], lot_geom: Any) -> float:
    """The lot area the road strips take, in square feet: each line's
    ``dedication_ft`` laid square off it into the lot, unioned (a corner
    the two strips share counts once) and clipped to ``lot_geom``. Zero
    where no line gives up a strip or there is no lot shape."""
    pieces = []
    if lot_geom is None or lot_geom.is_empty:
        return 0.0
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    for e in edges:
        ft = float(getattr(e, "dedication_ft", 0.0) or 0.0)
        if ft <= 0:
            continue
        line = LineString([(e.x1, e.y1), (e.x2, e.y2)])
        if line.length <= 0:
            continue
        pieces.append(line.buffer(ft, cap_style="flat"))
    if not pieces:
        return 0.0
    return float(unary_union(pieces).intersection(lot_geom).area)


__all__ = [
    "BOTTOM",
    "BUCKETS",
    "CLASS_BY_FIELD",
    "COUNTY_FACILITY_FIELD",
    "COUNTY_FACILITY_MAPS",
    "CLASS_BY_MAP",
    "CLASS_FIELDS",
    "DESIGNATIONS",
    "DESIGNATION_FIELD",
    "FIELDS",
    "LAYERS",
    "LOT_AREA_FIELD",
    "MIN_MEASURED",
    "NAMED_FIELD",
    "OTHER_FIELD",
    "EVERY_STREET_BY_CLASS_FIELD",
    "EVERY_STREET_WIDTH_FIELD",
    "FULL_WIDTH_ZONES",
    "ON_ROUTE",
    "PRIVATE_TYPES",
    "READINGS",
    "READS",
    "ROUTE_MAPS",
    "ROW_TOP",
    "SOME_POINT_MAPS",
    "STREETS_FROM",
    "STRETCH_MARGIN_FT",
    "STRETCH_REACH_FT",
    "WIDENED_BY",
    "WIDENED_CURB_FIELD",
    "WIDENED_FIELD",
    "WIDTH_FIELD",
    "WIDTH_ROWS",
    "Rule",
    "Stretch",
    "applies",
    "depth_ft",
    "half_width_ft",
    "key",
    "measure",
    "on_route",
    "read_line",
    "rule_of",
    "printed_direction",
    "street_key",
    "stretch_of",
    "stretch_readings",
    "strip_sqft",
]
