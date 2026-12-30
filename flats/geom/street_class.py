"""Whether a lot's streets are local streets, read off a city's TSP map.

The registry has carried ``local_street`` since Lake Oswego's street-side
yard was encoded, and nothing answered it: street-side setbacks, driveway
aprons and Villebois's front yard are all written per street class, and the
corpus took the stricter number everywhere and named the fact as the lot's
open question. On 2026-10-04 that question sat on 13,748 Milwaukie answers
and 4,186 in Wilsonville. Both cities publish the map (``street_class_*`` in
``flats/config/pipeline.yaml``); Wilsonville's answers only False, because
the Villebois yards follow the master plan's street classes, not the TSP's
(see :data:`CLASS_MAPS`).

A city's Transportation System Plan classifies its streets, and some cities
publish that map. This module reads one, per lot, and answers the fact.

**Which street a lot line is on.** The same reading as the corridor maps
(:mod:`flats.geom.corridor`): at points along each street lot line, the
street the line abuts is the nearest parallel RLIS centreline within
:data:`~flats.geom.corridor.FRONT_REACH_FT`, and that street's class is the
class of the TSP line abreast of the point that coincides with it (within
:data:`~flats.geom.corridor.COINCIDE_FT`) or carries its name. A point with
no centreline beside it, or with no TSP line on its street, or with TSP
lines that disagree, is unread.

**Local is the permissive answer, so it needs two sources.** A TSP map can
be newer than the plan in force -- Milwaukie's carries the 2023-25 update
the planning commission recommended on 2026-01-28 -- and a street the new
plan moves from collector to local would pass a lot against the local
number the code does not yet give it. So a point is local only where the
TSP map says local AND Metro's own street file types the street a minor
residential street (RLIS TYPE :data:`RLIS_LOCAL`). A point the TSP map
calls a collector or an arterial is not local, whatever RLIS says: that is
the stricter answer and the base every encoding already uses.

**Every street line, answered per lot.** The rules are about the street a
lot line, a driveway or a front yard is on, and the registry holds one
lot-level fact. True only when every point on every street line is local;
False only when every point is a collector or an arterial; otherwise --
a corner of a local and a collector street, a line nobody could place --
the fact is left unasked and the stricter number stays with its question.

**Only where the map is.** A lot of a layer no map serves is left unasked:
Hillsboro uses the fact for two different street lists ("local or
Collector" for density, "arterial and collector" for use), and no reading
of one map answers both.

**Which street a corner lot's driveway uses** (``corner_access_street:
lowest_class``, FOLLOWUPS 41(i)). The same map ranks each street line
(:func:`edge_rank`, carried as :attr:`flats.geom.edges.Edge.street_rank`).
Until 2026-10-05 the screen read ``lowest_class`` as the side street for
want of a measurement (Steph, 2026-10-02). Steph ruled 2026-10-05: where one
street is quiet and the other busy, the building faces the busy street and
the driveway comes off the quiet side street. Where the code's own front --
the shorter line, say -- is the quiet street, the side street is the busy
one and the code sends the driveway to the front instead
(:func:`measured_access`). A rank can only take the side-street lane away,
never give one, so the ranking needs no second source: a TSP map's "Local
Street" ranks below its "Collector" even where the code reads "local" off
another plan (Villebois).

**A map that draws only the classified streets** (Washington County's TSP
layer: neighbourhood routes and up, no local streets) ranks the street it
does not draw as :attr:`ClassSpec.unlisted` -- but only where Metro types
that street a minor residential one (:data:`RLIS_LOCAL`) and OpenStreetMap
calls it residential too (:data:`OSM_LOCAL`). An absence is not a reading,
so it takes two sources; where they differ, or either is silent, the street
stays unranked and the lot yellow.

**A line this module leaves unranked** is then filled from the class the
driveway-spacing check read for the same street on the same map
(:mod:`flats.geom.corner_rank`, FOLLOWUPS 359): the maps held for spacing
alone (Hillsboro, Cornelius, Forest Grove, Canby and others) and the lines a
curve, a street's end or a private road keeps from :func:`edge_rank`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

from flats import kept
from flats.geom.corridor import (
    COINCIDE_FT,
    CORRIDOR_REACH_FT,
    FRONT_REACH_FT,
    PARALLEL_TOL_DEG,
    SAMPLES,
    STREET_CLASS,
    STREETS_KEY,
    Lines,
    _abreast,
    _dataset_path,
    abreast_of,
    drawn_at,
    feet_of,
    fronted_each,
    fronts_of,
)
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, FOOT_RANK, EdgeClass, LotEdges, bearing_deg, bearing_delta

if TYPE_CHECKING:
    from flats.rules.resolver import ZoneResolution

#: The fact this module answers.
LOCAL_STREET = "local_street"

#: RLIS TYPE codes Metro gives a minor residential street: 1500, and the
#: two unclassified Clackamas variants (named and unnamed, no addresses).
RLIS_LOCAL: frozenset[int] = frozenset({1500, 1550, 1560})
#: RLIS TYPE codes of the freeways and their ramps (the lines Metro names "...
#: RAMP"). Nobody puts a driveway on one, yet a city's map may draw it with its
#: lowest class (Beaverton's 2010 TSP draws the Sunset Highway's ramps
#: "Local"), so no line on one carries a rank (:func:`_drawn_rank`, FOLLOWUPS
#: 359). 1471 is left out: Metro types NE Halsey St so, beside a few ramps.
RAMP_TYPES: frozenset[int] = frozenset({1110, 1120, 1121, 1122, 1123, 1221, 1222, 1223, 1321, 1421, 1521})

#: The registry dataset holding OpenStreetMap's roads, with ``fclass``.
OSM_ROADS_KEY = "osm_roads"

#: OpenStreetMap ``fclass`` values that call a street residential. ``service``
#: (driveway, aisle, alley) never counts, and ``unclassified`` is a step
#: busier than residential in OpenStreetMap's own order.
OSM_LOCAL: frozenset[str] = frozenset({"residential", "living_street"})


@dataclass(frozen=True)
class ClassSpec:
    """How one city's TSP map spells its classes.

    ``local`` and ``other`` are the field's values verbatim, for the
    ``local_street`` fact; anything else (a proposed street, a blank, a class
    the code's wording does not settle) reads as unknown. ``rank`` orders
    the classes for the lowest-class access rule, 0 the lowest: an order
    within this one map, never compared with another city's. A value it
    leaves out (a proposed street, an unlabelled code) ranks nothing.

    A map that only ranks leaves ``local`` and ``other`` empty, and answers
    no ``local_street``.

    ``unlisted`` is the rank of a street the map does not draw at all, for
    a map that draws only its classified streets; None (every other map):
    an undrawn street is unread.

    ``access`` False keeps a map to the road-dedication reading only.
    """

    field: str
    local: frozenset[str]
    other: frozenset[str]
    rank: Mapping[str, int] = dataclass_field(default_factory=dict)
    unlisted: int | None = None
    #: False where the code itself classes every street it does not draw
    #: (Portland's TSP: "Streets that allow motor vehicles and are not
    #: classified as ... are classified as Local Service Traffic Streets"):
    #: an undrawn street Metro types local takes :attr:`unlisted` without
    #: OpenStreetMap's agreement (FOLLOWUPS 227). True (every other map):
    #: both must agree (Steph 2026-10-09).
    unlisted_osm: bool = True
    #: False for a map read only for the distance to centre line a lot's
    #: code asks (:mod:`flats.geom.dedication`): its ranks feed no driveway
    #: rule and it answers no ``local_street``.
    access: bool = True
    #: True for a map whose ranks feed the lowest-class driveway rule on a
    #: THROUGH lot's two ends only (:attr:`flats.geom.edges.Edge.through_rank`,
    #: :func:`through_ranks`), and nothing else: no corner-lot access, sight
    #: triangle, frontage cap or ``local_street`` reading moves with it
    #: (Clackamas County's road inventory, FOLLOWUPS 41 / lane through-drive-5).
    through_access: bool = False
    #: The field holding each line's street name, for a map whose lines are
    #: matched to Metro's by NAME (:func:`_beside_named`); None (the PREFIX /
    #: STREETNAME / FTYPE layers) matches by where the line runs.
    name_field: str | None = None
    #: The registry dataset the lines are read from, where it is another
    #: spec's (one city layer read two ways); None reads the spec's own key.
    dataset: str | None = None
    #: Only the lines whose ``{field: values}`` match every entry are kept
    #: (Milwaukie's city-owned streets for 19.708, ``JURISDIC``); empty keeps
    #: every line. A line left out is a street the map does not draw: unread.
    keep: Mapping[str, frozenset[str]] = dataclass_field(default_factory=dict)
    #: The rank of EVERY line the map draws, whatever its value (a route
    #: map, where being drawn is the reading); None ranks by ``rank``.
    every_line: int | None = None
    #: A map a city publishes only as a picture, traced into a file under
    #: ``flats/config/areas`` (``drawn: true`` provenance in its ``source``)
    #: rather than read from the acquire snapshot; "" reads the registry.
    #: Its lines are Metro's own centrelines, each typed as the picture
    #: draws it, and ``serves`` names the places it serves (a traced map has
    #: no registry entry to say so). On a registry map, a non-empty ``serves``
    #: replaces the registry's places for this reading alone.
    traced: str = ""
    serves: tuple[str, ...] = ()
    #: Values (verbatim, a blank as "") with which the map DRAWS a street but
    #: gives it no type: West Linn's CITYCLASS 10 (no legend entry), Oregon
    #: City's "Unclassified - In Area, but not a valid street", Milwaukie's
    #: blank and Proposed values. Where only such lines run abreast of the lot
    #: line, the street is read as one the map leaves out (:attr:`unlisted`,
    #: Metro AND OpenStreetMap both residential): Steph 2026-12-07, "trust if
    #: both agree" (rulings.yaml 2026-12-07-untyped-street-both-agree). A
    #: typed line beside it, or a map with no :attr:`unlisted`, reads as before.
    untyped: frozenset[str] = frozenset()
    #: ``(name field, words)``: a line the map gives no rank whose name holds
    #: one of the words is a railroad or a path, not a street, and is left
    #: out, so that one drawn along a street does not leave the street unread
    #: (Portland's TSP draws its railroads and trails as "N/A" lines).
    not_a_street: tuple[str, frozenset[str]] | None = None


#: The rank of a street a city's TSP map calls private (Tigard's PRIVATE):
#: below every public class, so a public line read beside it outranks it.
PRIVATE_RANK = -1

#: Registry dataset -> how its classes read.
CLASS_MAPS: dict[str, ClassSpec] = {
    # MMC 12.16.040.E.3: "local or neighborhood streets" against "collector
    # or arterial streets". Neighborhood Routes is not taken as local: the
    # code says "neighborhood streets", the TSP class is a route, and the
    # wider apron is the safe side of that doubt.
    "street_class_milwaukie": ClassSpec(
        field="RoadwayClassification",
        local=frozenset({"Local Street"}),
        other=frozenset(
            {
                "Collector",
                "Arterial",
                "Local Access Arterial",
                "Multimodal Travel Priority Arterial",
                "Through Movement Priority Arterial",
            }
        ),
        # MMC 12.16.040.E.3 "the street with the lowest classification":
        # Neighborhood Routes is the TSP's class between the two. (Which
        # side of "local or neighborhood streets" it falls on is another
        # question, and local_street leaves it unanswered.)
        rank={
            "Local Street": 0,
            "Neighborhood Routes": 1,
            "Collector": 2,
            "Arterial": 3,
            "Local Access Arterial": 3,
            "Multimodal Travel Priority Arterial": 3,
            "Through Movement Priority Arterial": 3,
        },
        untyped=frozenset({"", "Proposed Local", "Proposed Neighborhood Routes"}),
    ),
    # Villebois Table V-1 note 6: "on Collector Avenues" the front yard is
    # 20 and the street side 15. The Collector Avenues are the Villebois
    # Village Master Plan's (Figure 7 Street Plan, 2013), not the TSP's, and
    # the master plan draws a Minor Collector on dozens of streets the TSP
    # map calls Local Street. So the TSP map answers only False here -- a TSP
    # collector or arterial is no local street on either map -- and never
    # True: a TSP local in Villebois may still be a Collector Avenue, and
    # reading it as local would pass a lot at 12 ft that the plan holds at 20.
    "street_class_wilsonville": ClassSpec(
        field="Functional_Class",
        local=frozenset(),
        other=frozenset({"Collector", "Minor Arterial", "Major Arterial"}),
        # PWS 201.2.23(f) "a lower classification street" reads the TSP's
        # classes, and a rank only ever takes a side-street lane away.
        rank={"Local Street": 0, "Collector": 1, "Minor Arterial": 2, "Major Arterial": 3},
    ),
    # The maps below only rank, for ``corner_access_street: lowest_class``
    # (FOLLOWUPS 41(i)); no code of theirs asks local_street.
    #
    # OCMC 16.12.035.H: "access shall be provided from and limited to the
    # road with the lowest classification in the transportation system
    # plan". The two "Unclassified" values (out of the city; "In Area, but
    # not a valid street") rank nothing.
    "street_class_oregon_city": ClassSpec(
        field="FunctionalClass",
        local=frozenset(),
        other=frozenset(),
        rank={
            "Local": 0,
            "Collector": 1,
            "Minor Arterial": 2,
            "Major Arterial": 3,
            "Expressway": 4,
            "Freeway": 4,
        },
        untyped=frozenset({"Unclassified - In Area, but not a valid street"}),
    ),
    # CDC 48.025(B)(5): "access shall be provided first from the street
    # with the lowest classification. For example, access shall be provided
    # from a local street before a collector or arterial street." CITYCLASS
    # codes, read off the service's legend: 9 Local, 7 Neighborhood Route,
    # 6 Collector, 5 Minor Arterial, 3 Major Arterial, 1 and 99 Freeway.
    # 11 Alley (the alley rule answers), 20 Misc and 10 (no legend entry)
    # rank nothing.
    "street_class_west_linn": ClassSpec(
        field="CITYCLASS",
        local=frozenset(),
        other=frozenset(),
        rank={"9": 0, "7": 1, "6": 2, "5": 3, "3": 4, "1": 5, "99": 5},
        untyped=frozenset({"10"}),
    ),
    # FMC 19.162.020(5): "access shall be provided first from the street
    # with the lowest classification". Fairview's map calls many private
    # roads Local, which ranks them lowest -- the street a driveway may
    # use anyway (the private-drive ruling, 2026-09-30).
    "street_class_fairview": ClassSpec(
        field="FClassification",
        local=frozenset(),
        other=frozenset(),
        rank={
            "Local": 0,
            "Neighborhood Collector": 1,
            "Major Collector": 2,
            "Minor Arterial": 3,
            "Major Arterial": 4,
            "Interstate": 5,
        },
    ),
    # BDC 60.05.60.2 S13.b.1: "lots shall access the street with the lowest
    # functional classification per the city's adopted Transportation
    # System Plan". FUNC_CLASS codes (the layer's own domain): 9 Local,
    # 7 Neighborhood Route, 5 Collector, 3 Arterial, 2 Principal Arterial,
    # 1 Freeway; 4, 6, 8 are Proposed and 10 is NA, and rank nothing.
    "street_class_beaverton": ClassSpec(
        field="FUNC_CLASS",
        local=frozenset(),
        other=frozenset(),
        rank={"9": 0, "7": 1, "5": 2, "3": 3, "2": 4, "1": 5},
    ),
    # Washington County CDC 501-8.5 B is a gate per class, not a "lowest
    # class" sentence, and it comes to the same street: a collector takes
    # direct access only from "commercial, industrial and institutional
    # uses with 150 feet or more of frontage" (B(3)), an arterial only from
    # a collector or another arterial (B(4)), a neighbourhood route only
    # from a use with 70 ft of frontage (B(2)). The county's map draws its
    # classified roads only -- FClass2 5 Neighborhood Route, 4 Collector,
    # 3 Arterial, 2 Principal Arterial, 1 Freeway; 30, 40, 50 Proposed rank
    # nothing -- so a street it leaves out is a local street, where Metro
    # agrees (``unlisted``).
    "street_class_washington": ClassSpec(
        field="FClass2",
        local=frozenset(),
        other=frozenset(),
        rank={"5": 1, "4": 2, "3": 3, "2": 4, "1": 5},
        unlisted=0,
    ),
    # Sherwood 16.106.030 D: additional setbacks from the centre line by the
    # TSP's class (Principle Arterial (99W), Arterial, Collector,
    # Neighborhood Route, Local): "functional classification of the street
    # network as established in the Transportation System Plan, Figure 17"
    # (16.106.020 A). Figure 17 of the adopted TSP (Ord. 2014-012, June 17,
    # 2014), a vector map, traced onto Metro's centrelines, with the
    # county's TSP class where that is busier (FOLLOWUPS 393, 2026-12-23;
    # the file's ``source`` says how). Until then this read the TSP
    # update's web map (Kittelson project 30785), which shows the classes
    # before the 2014 plan's own changes. "Undrawn" ranks nothing. A street
    # the figure does not draw ranks local only where Metro and
    # OpenStreetMap both call it residential. ``access`` stays off: a
    # corner or through lot's streets rank by flats.geom.corner_rank.
    "street_class_sherwood": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Neighborhood": 1, "Collector": 2, "Arterial": 3, "Principal Arterial": 4},
        unlisted=0,
        access=False,
        traced="or/washington/sherwood/street-class.geojson",
        serves=("or/washington/sherwood",),
    ),
    # Tigard 18.210.030.A.1: setbacks from "the ultimate right-of-way width,
    # as shown in the Transportation System Plan" -- the cross-section of the
    # street's TSP class (Table 18.910.1). The city's own layer, "Street
    # functional class designation within the City of Tigard, Oregon as per
    # the City's Transportation System Plan", draws its local streets too,
    # so a street it leaves out is unread (no ``unlisted``). CITY_TSP values
    # verbatim (the field holds both "LOCAL" and "Local"): Local, Neighborhood,
    # Collector (and its Major / Minor Collector lines on Cascade Ave, Locust
    # St and Oak St), Arterial with the Special Transportation Area stretch of
    # Hall Blvd (an arterial the TSP's Figure 11 draws apart), Principal
    # Arterial (99W, Barbur Blvd), Freeway. "Other" / "OTHER" (streets the
    # city does not class, most outside it) and a blank rank nothing: the
    # deepest distance. Read for the dedication (``access``) and for
    # 18.920.030.I's driveway spacing (flats/geom/driveway_spacing.py).
    #
    # PRIVATE (:data:`PRIVATE_RANK`): a private street is not a "street" for
    # the chapter's widths (18.910.020.E: "the term 'streets' shall mean
    # 'public streets'"; its design is "established by the City Engineer",
    # 18.910.030.T.1), and the TSP shows it no ultimate right-of-way. A line
    # gives up nothing only where both maps say private: Metro types the
    # street a private road or drive AND no public classed city line runs
    # along it (:func:`flats.geom.dedication.measure`). Where Metro calls it
    # public, the line takes the Local row, the wider of the two readings.
    #
    # The layer names its streets in FULL_NAME ("GALLO AVE", no direction),
    # so its lines are matched to Metro's by name (``name_field``;
    # FOLLOWUPS 81: matched by position alone, 91 lots read no class).
    "street_class_tigard": ClassSpec(
        field="CITY_TSP",
        local=frozenset(),
        other=frozenset(),
        rank={
            "LOCAL": 0,
            "Local": 0,
            "PRIVATE": -1,
            "NEIGHBORHOOD": 1,
            "COLLECTOR": 2,
            "MAJOR COLLECTOR": 2,
            "MINOR COLLECTOR": 2,
            "ARTERIAL": 3,
            "STA": 3,
            "PCPL Arterial": 4,
            "FREEWAY": 5,
        },
        access=False,
        name_field="FULL_NAME",
    ),
    # GDC 3.0100, Primary Street: "As used in the Design District standards,
    # the primary street shall be the street with the highest
    # classification", and Rockwood 7.0512(A)(2) S3.a the same in its own
    # words ("the street with the highest functional classification"). On a
    # corner lot the building share is owed there alone (Steph 2026-10-22,
    # rulings.yaml 2026-10-22-gresham-corner-frontage-main-street;
    # `building_frontage_corner`). Only ranks: Gresham's driveway rule names
    # no class, and nothing here reads local_street. Proposed and Future
    # lines, Driveway and a blank rank nothing, so a lot on one is unranked.
    # Multnomah County's Road Functional Classification (EPL_Layers 46), read
    # only for the street-widening yard of the urban MR-4 and LR districts
    # (MCC 39.4910(F), 39.4782(E); flats/geom/dedication.py). The county
    # roads only: a city or state road, and every street the map does not
    # draw, is unread (the widest width, and the lot is held by
    # multco_street_widening_unmeasured). The rural classes (RA, RC, RL) are
    # Table 2.2.5's, which is not read: they rank nothing. ``access``
    # False: no lowest-class, corner or local-street rule reads it. The
    # county's driveway spacing (DCM Table 1.2.5) reads it in
    # flats/geom/driveway_spacing.py (driveway_spacing.yaml, FOLLOWUPS 263).
    "street_class_multco": ClassSpec(
        field="FUNCT_CLASS",
        local=frozenset(),
        other=frozenset(),
        rank={"UL": 0, "NC": 1, "MaC": 2, "MiA": 3, "MaA": 4, "PA": 5},
        access=False,
    ),
    "street_class_gresham": ClassSpec(
        field="Description",
        local=frozenset(),
        other=frozenset(),
        rank={
            "Local": 0,
            "Minor Collector": 1,
            "Standard Collector": 2,
            "Major Collector": 3,
            "Minor Arterial": 4,
            "Standard Arterial": 5,
            "Major Arterial": 6,
            "Principal Arterial (ODOT)": 7,
            "Freeway (ODOT)": 8,
        },
    ),
    # PBOT administrative rule TRN-10.40 D.6 (FOLLOWUPS 227): on a site with
    # more than one frontage, "driveway access is allowed only from the
    # street with the lowest traffic classification per the adopted
    # Transportation System Plan" (or/multnomah/portland/trn-10.40.txt#L78).
    # The TSP layer's coded Traffic field. The order is Table 1's
    # (#L54-L60, lowest first): Local Service; Traffic Access and
    # Neighborhood Collector, which the table prints in one row, ranked
    # equal (a tie: the side street serves, rulings.yaml
    # 2026-10-05-corner-access-quieter-front); District Collector; Major City
    # Traffic. A Regional Trafficway (RT) is the TSP's highest class and is
    # not in Table 1; one that is also a Major City Traffic Street (RTMCT)
    # ranks between the two. N/A, UNK and a blank rank nothing: unread.
    # Only ranks: nothing here reads local_street.
    "street_class_portland": ClassSpec(
        field="Traffic",
        local=frozenset(),
        other=frozenset(),
        rank={"LS": 0, "TA": 1, "NC": 1, "DC": 2, "MCT": 3, "RTMCT": 4, "RT": 5},
        # The rail tunnel under N Dana Ave, the I-205 path beside SE 92nd Ave
        # (FOLLOWUPS 327).
        not_a_street=("StreetName", frozenset({"RR", "UPRR", "RAILROAD", "LRT", "PATH", "TRAIL", "TRL"})),
    ),
    # Happy Valley 16.44.120.B.4.b.iv: "Lots and parcels with more than one
    # frontage shall access the street with the lowest street classification
    # in the Transportation System Plan" (FOLLOWUPS 100(b)). The March 2023
    # TSP's Figure 8-3, published only as a picture, traced onto Metro's
    # centrelines (``traced``; the file's ``source`` says how). The order is
    # the TSP's own, busiest first in Table 8-2 and the figure's legend
    # (tsp.functional-class.txt#L10-L16,L442-L453): Expressway, Major
    # Arterial, Minor Arterial, Collector, Neighborhood, Local. The figure
    # draws its local streets too, so a line it does not draw ("Undrawn":
    # built since, or left out) and a private road ("Private") rank nothing:
    # unread, never local (no ``unlisted``; the TSP prints no catch-all).
    "street_class_happy_valley": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={
            "Local": 0,
            "Neighborhood": 1,
            "Collector": 2,
            "Minor Arterial": 3,
            "Major Arterial": 4,
            "Expressway": 5,
        },
        traced="or/clackamas/happy-valley/street-class.geojson",
        serves=("or/clackamas/happy-valley",),
    ),
    # Tualatin TDC 75.020(1): "Lots that front on more than one street must
    # locate motor vehicle access on the street with the lower functional
    # classification" (or/clackamas/tualatin/75.access-management.txt#L12-L15),
    # and 36.400(1)(b) orients a double frontage lot's access "towards the
    # lowest classification street" (36/36.400.txt#L4-L7); 31.060 fronts a
    # through lot's equal lines on "the street of the lower functional
    # classification" (31.lot-lines.txt#L2-L6; flats/geom/corner.py
    # ``shortest``). The classes are Comprehensive Plan Map 8-1's as the 2045
    # TSP amended it (Ord. 1451-25, PMA 25-0001; TDC 75.030(1) names the
    # map), held as the city's own GIS layer of it (``traced``; the file's
    # ``source`` says how, ``drawn`` false). The order is Table 75-1's,
    # busiest first (#L148-L175): Primary Arterial, Arterial, Collector,
    # Connector, Neighborhood Route, Local; the map's two Connectors
    # (Commercial Industrial, Downtown Core) are the table's one row. The
    # map draws only its classified streets, so a street it leaves out ranks
    # Local only where Metro and OpenStreetMap both call it residential
    # (``unlisted``; rulings.yaml 2026-10-09-quiet-street-both-agree); the
    # freeways it leaves out are neither, and stay unread.
    "street_class_tualatin_tsp": ClassSpec(
        field="TYPE",
        local=frozenset(),
        other=frozenset(),
        rank={
            "Neighborhood Route": 1,
            "Connector Commercial Industrial": 2,
            "Connector Downtown Core": 2,
            "Collector": 3,
            "Arterial": 4,
            "Primary Arterial": 5,
        },
        unlisted=0,
        traced="or/clackamas/tualatin/street-class.geojson",
        serves=("or/clackamas/tualatin",),
    ),
    # Milwaukie MMC 19.708.1.D.3 dedicates a street "in accordance with the
    # Public Works Standards", and D.2 designs it "according to their modal
    # functional classifications in the TSP"; PWS 5.0030 prints the
    # full-width right-of-way per class (flats/geom/dedication.py). The same
    # TSP layer as street_class_milwaukie, kept to the city's own streets:
    # D.1 sends "ODOT facilities" to State standards and "County facilities"
    # to County ones, which are not held, so a county, state, joint or
    # privately maintained street is not drawn here and stays unread (the
    # widest). Proposed Local, Proposed Neighborhood Routes and a blank rank
    # nothing. For the dedication only (``access``).
    "street_row_milwaukie": ClassSpec(
        field="RoadwayClassification",
        local=frozenset(),
        other=frozenset(),
        rank={
            "Local Street": 0,
            "Neighborhood Routes": 1,
            "Collector": 2,
            "Arterial": 3,
            "Local Access Arterial": 3,
            "Multimodal Travel Priority Arterial": 3,
            "Through Movement Priority Arterial": 3,
        },
        access=False,
        dataset="street_class_milwaukie",
        keep={"JURISDIC": frozenset({"MILWAUKIE"})},
    ),
    # Clackamas ZDO 1007.01(B) dedicates a street to the Roadway Standards'
    # functional-class cross sections (FOLLOWUPS 229). The county's road
    # inventory (the driveway-spacing map street_class_clackamas, read a
    # second way): county roads only, the classes of Roadway Standards Table
    # 2-1. A street it does not draw ranks LOCAL only where Metro and
    # OpenStreetMap both call it local (``unlisted``); a state highway or a
    # city street stays unread (the widest). For the dedication, and for a
    # THROUGH lot's two ends (``through_access``): ZDO 845.02(C)(3) sends a
    # lot of record "with more than one street frontage" to "the street with
    # the lowest functional classification from which the lot has legal
    # access" (or/clackamas/_unincorporated/845/845.02.txt#L34), and the
    # screen holds a through lot whose drawn driveway takes the busier, or an
    # unread, end (flats.geom.corner.through_drive_held). A corner lot's
    # lines are ranked from the spacing map (flats.geom.corner_rank).
    "street_row_clackamas": ClassSpec(
        field="Class",
        local=frozenset(),
        other=frozenset(),
        rank={"LOCAL": 0, "CONNECTOR": 1, "COLLECTOR": 2, "MINOR ARTERIAL": 3, "MAJOR ARTERIAL": 4},
        unlisted=0,
        access=False,
        dataset="street_class_clackamas",
        through_access=True,
    ),
    # The same county inventory for a THROUGH lot's two ends in Canby
    # (lane through-drive-8; Sandy's own figure is read since FOLLOWUPS 263
    # D9, street_through_sandy below). Canby's 2026 TSP Figure 18 is traced
    # since FOLLOWUPS 247(c), but read only for driveway spacing
    # (driveway_spacing.SPACING_MAPS) -- through lots still read the county
    # inventory here.
    # Canby CMC 16.10.070(B)(9)(c): "Double frontage lots and corner lots may
    # be limited to access from a single street, usually the lower
    # classification street" (canby/cmc.16.10.070.txt#L219); Sandy SDC
    # 17.100.220(D): "Lots shall not take access from major arterials, minor
    # arterials, or collector streets if access to a local street exists"
    # (sandy/17.100/17.100.220.txt#L18), and 17.98.80(B) (#L61). The county
    # draws county roads only: a city street it leaves out ranks LOCAL only
    # where Metro and OpenStreetMap both call it local (``unlisted``,
    # 2026-10-09-quiet-street-both-agree); else it is unread and the lot held.
    "street_through_clackamas_cities": ClassSpec(
        field="Class",
        local=frozenset(),
        other=frozenset(),
        rank={"LOCAL": 0, "CONNECTOR": 1, "COLLECTOR": 2, "MINOR ARTERIAL": 3, "MAJOR ARTERIAL": 4},
        unlisted=0,
        access=False,
        dataset="street_class_clackamas",
        through_access=True,
        serves=("or/clackamas/canby",),
    ),
    # Sandy's 2023 TSP Figure 13 (the trace driveway_spacing.SPACING_MAPS
    # street_class_sandy reads; FOLLOWUPS 263 D9) for a THROUGH lot's two
    # ends: SDC 17.100.220(D), "Lots shall not take access from major
    # arterials, minor arterials, or collector streets if access to a local
    # street exists" (sandy/17.100/17.100.220.txt#L18). The figure colours
    # the busier classes only: a street it leaves out ranks LOCAL only where
    # Metro and OpenStreetMap both call it local (``unlisted``); "Undrawn"
    # ranks nothing (unread, held).
    "street_through_sandy": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Collector": 1, "Minor Arterial": 2, "Principal Arterial": 3},
        unlisted=0,
        access=False,
        through_access=True,
        traced="or/clackamas/sandy/street-class.geojson",
        serves=("or/clackamas/sandy",),
    ),
    # Washington County's TSP map (street_class_washington) for a THROUGH
    # lot's two ends in Hillsboro and Sherwood (lane through-drive-8): CDC
    # 12.50.715 C.2.c.i, "Lots or parcels must access the street with the
    # lowest functional classification for vehicle traffic"
    # (hillsboro/12.50/12.50.715.txt#L17); SZCDC 16.14.030 A.5.a, "Lots or
    # parcels must access the street with the lowest classification"
    # (sherwood/ord.2022-004.16.14.030.txt#L14). Not Cornelius: the
    # county map is there for busy roads in the driveway-spacing check only
    # (2026-11-10-cornelius-county-street-map). Its lines, Hillsboro's and
    # Sherwood's rank first by the city's own map (flats.geom.corner_rank).
    "street_through_washington": ClassSpec(
        field="FClass2",
        local=frozenset(),
        other=frozenset(),
        rank={"5": 1, "4": 2, "3": 3, "2": 4, "1": 5},
        unlisted=0,
        access=False,
        dataset="street_class_washington",
        through_access=True,
        serves=("or/washington/hillsboro", "or/washington/sherwood"),
    ),
    # Estacada's 2024 TSP Figure 12 as traced for the driveway spacing
    # (flats/geom/driveway_spacing.py street_class_estacada), for a THROUGH
    # lot's two ends: EMC 16.116.010(D)(3) connects the access point "with the
    # road of the lesser classification" (estacada/16.116/16.116.010.txt
    # #L21-L23). Here the minor collector ranks below the major one (the
    # spacing map ties them): the lesser of the two is the street the code
    # names, so a tie would clear a drive the code may refuse. "Undrawn"
    # ranks nothing (unread, held).
    "street_through_estacada": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Minor Collector": 1, "Major Collector": 2, "Arterial": 3},
        access=False,
        through_access=True,
        traced="or/clackamas/estacada/street-class.geojson",
        serves=("or/clackamas/estacada",),
    ),
    # Gladstone GMC 17.50.040(1)(a) and (6) dedicates to the city TSP's
    # width "consistent with a street's functional classification" (Table
    # 16: Arterial, Collector, Local). The TSP's Figure 9 is traced since
    # FOLLOWUPS 263 D9 (the file driveway_spacing.SPACING_MAPS
    # street_class_gladstone reads; until then the county inventory read
    # only quiet streets). Each class its own rank; the two highways
    # (I-205, 99E), "Undrawn" and "Private" rank nothing: unread, the
    # widest, held YELLOW (quadfit.row_width_unread_checked). A street the
    # figure leaves out entirely ranks local only where Metro and
    # OpenStreetMap both call it local (2026-10-09-quiet-street-both-agree,
    # ``unlisted``). For the dedication only (``access``).
    "street_row_gladstone": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Collector": 1, "Arterial": 2},
        unlisted=0,
        access=False,
        traced="or/clackamas/gladstone/street-class.geojson",
        serves=("or/clackamas/gladstone",),
    ),
    # Sandy SDC 17.84.50 F.7.f and 17.84.90 E dedicate to the 2023 TSP's
    # width by class (Table 4: Minor Arterial, Collector, Local). The TSP's
    # Figure 13 as traced (street_class_sandy; FOLLOWUPS 263 D9): Collector
    # and Minor Arterial rank; the Principal Arterial (US 26) has no Table 4
    # row, and "Undrawn" ranks nothing: unread, the widest, held. A street
    # the figure leaves out ranks local only where Metro and OpenStreetMap
    # both call it local (``unlisted``). For the dedication only.
    "street_row_sandy": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Collector": 1, "Minor Arterial": 2},
        unlisted=0,
        access=False,
        traced="or/clackamas/sandy/street-class.geojson",
        serves=("or/clackamas/sandy",),
    ),
    # Molalla MDC Table 17-2.2.040.D keeps the yard behind the width 17-3.6.020
    # sends to the Public Works Design Standards and the TSP (lane
    # molalla-streets, 2026-12-17): PWDS 2.1.3 a and c class a street by the
    # TSP and size it by the TSP "and using Table 2.1" (pwds.2020.2.streets.txt
    # #L30-L38), and TSP Table 14 prints one right-of-way per class. Figure 8
    # as traced (the file street_class_molalla reads for the spacing): Local,
    # Neighborhood Street (TSP's "Minor Collector/Neighborhood Route" row,
    # tsp.2018.txt#L4257), Minor and Major Collector rank. "Arterial" does
    # not: it is OR 211, OR 213 and Molalla Avenue, whose widths Table 2.1
    # prints by stretch (60 or 68) and the state's roadway authority sets on
    # its own roads (17-3.6.020.txt#L465-L466), so the line is unread, takes
    # the widest and is held, as are "Undrawn" and "Private". A street the
    # figure leaves out ranks local only where Metro and OpenStreetMap both
    # call it local (``unlisted``). For the dedication only.
    "street_row_molalla": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local": 0, "Neighborhood Street": 1, "Minor Collector": 2, "Major Collector": 3},
        unlisted=0,
        access=False,
        traced="or/clackamas/molalla/street-class.geojson",
        serves=("or/clackamas/molalla",),
    ),
    # Forest Grove FGDC 17.8.610 A.2 and I dedicate a street to Table 8-7's
    # right-of-way for "the type, design and location of the road as set
    # forth in the Transportation System Plan" (E.1.a; flats/geom/
    # dedication.py). The plan's Figure 8-1 (Ord. 2014-03, as Ord. 2022-05
    # amended it) is a scan, traced onto Metro's centrelines (``traced``; the
    # file's ``source`` says how, ``drawn`` true). The file holds every line
    # the figure colours, every busy road Washington County's map draws
    # beside it, every street Table 3-6 names and every line the figure
    # partly colours; none ranks (the colours of a scan are not read as
    # classes). A street the file leaves out is local by the plan's own
    # words, "Any street not designated as either an arterial, collector, or
    # neighborhood route is considered a local street" (tsp.2014.local-
    # default.txt#L1-L2), but ranks Local only where Metro and OpenStreetMap
    # both call it residential (``unlisted``; 2026-10-09-quiet-street-both-
    # agree). Every other line is unread. For the dedication only; the
    # 17.8.130 driveway spacing reads the same trace ranked
    # (driveway_spacing.SPACING_MAPS ``street_class_forest_grove``).
    "street_row_forest_grove": ClassSpec(
        field="tsp_class",
        local=frozenset(),
        other=frozenset(),
        rank={},
        unlisted=0,
        access=False,
        traced="or/washington/forest-grove/street-class.geojson",
        serves=("or/washington/forest-grove",),
    ),
    # Who owns each Forest Grove street, for the dedication's hold alone
    # (flats/geom/dedication.py OWNED_BOUND; fg-street-width, 2026-12-14).
    # Washington County's road maintenance jurisdiction layers (RdOwner per
    # line), kept as the county serves them in a file (``owner_read`` derived
    # there: a built street the City owns, off the 19th Avenue / Pacific
    # Avenue couplet). A line the City owns ranks 0; a county, state, private
    # or unverified line, a City alley, private road or unimproved strip, the
    # couplet, and a street the file does not draw rank nothing. Matched by
    # position (the file carries no PREFIX / STREETNAME / FTYPE), every sample
    # point of a lot line reading the same.
    "street_owner_forest_grove": ClassSpec(
        field="owner_read",
        local=frozenset(),
        other=frozenset(),
        rank={"Forest Grove street": 0},
        access=False,
        traced="or/washington/forest-grove/road-owner.geojson",
        serves=("or/washington/forest-grove",),
    ),
    # Gresham GDC A5.401 ("Abutting streets shall be dedicated and improved
    # to the Public Works Standards") and A5.409 dedicate a street that does
    # not meet city standards "per Section A5.501 and the Public Works
    # Standards"; Table A5.501 prints the right-of-way width per class
    # (flats/geom/dedication.py). The same city layer as street_class_gresham,
    # every class its own rank so each takes its own row. Principal Arterial
    # (ODOT), Freeway (ODOT), Proposed and Future lines, Driveway and a blank
    # rank nothing: unread, the widest. The layer draws local streets too, but
    # leaves out whole streets around the Regional Center (driveway_spacing.yaml
    # records which); one it leaves out reads Local only where Metro and
    # OpenStreetMap both call it residential (2026-10-09-quiet-street-both-agree,
    # ``unlisted``), as A5.501 says "All other streets are local streets" and
    # PWS 6.02 has the Downtown/Civic Local section "follow all requirements
    # for Local Streets". For the dedication only (``access``).
    #
    # Wilsonville 4.177(.02)C.1 dedicates "in accordance with the
    # Transportation System Plan", whose Figure 3-2 classes every street and
    # whose Chapter 3 drawings print each class's right-of-way
    # (flats/geom/dedication.py WIDTH_ROWS "wilsonville"). The same city
    # layer as street_class_wilsonville, kept to the city's own streets
    # (Jurisdiction "COW"): an ODOT road takes the state's width, a county
    # road (60th Avenue, whose Frog Pond drawing prints 76 and 82 feet while
    # the map ranks it Local) the county's or a plan's, and a private one
    # none the TSP sets, so none of them is drawn here and each stays unread
    # (the widest, and held YELLOW: quadfit.row_width_unread_checked). For
    # the dedication only (``access``).
    "street_row_wilsonville": ClassSpec(
        field="Functional_Class",
        local=frozenset(),
        other=frozenset(),
        rank={"Local Street": 0, "Collector": 1, "Minor Arterial": 2, "Major Arterial": 3},
        access=False,
        dataset="street_class_wilsonville",
        keep={"Jurisdiction": frozenset({"COW"})},
    ),
    "street_row_gresham": ClassSpec(
        field="Description",
        local=frozenset(),
        other=frozenset(),
        rank={
            "Local": 0,
            "Minor Collector": 1,
            "Standard Collector": 2,
            "Major Collector": 3,
            "Minor Arterial": 4,
            "Standard Arterial": 5,
            "Major Arterial": 6,
        },
        unlisted=0,
        access=False,
        dataset="street_class_gresham",
    ),
    # The TSP's modal maps, which draw only the streets on a route: the
    # freight map (PWS 5.0030's "Truck Route" row), the transit map (its
    # "Transit Route" row) and the bicycle map (where "shared lanes or
    # bicycle boulevards are planned" a travel lane widens, 5.0030 item 3).
    # Every line drawn is a route, whatever its class (``every_line``); a
    # street is off one only where no line of it runs along the street
    # (:func:`flats.geom.dedication.on_route`). For the dedication only.
    "street_route_milwaukie_truck": ClassSpec(
        field="Type", local=frozenset(), other=frozenset(), access=False, every_line=0,
    ),
    "street_route_milwaukie_transit": ClassSpec(
        field="Classification", local=frozenset(), other=frozenset(), access=False, every_line=0,
    ),
    "street_route_milwaukie_bike": ClassSpec(
        field="Classification", local=frozenset(), other=frozenset(), access=False, every_line=0,
    ),
    # MMC 19.708.1.D.1: "County facilities must be designed consistent with
    # County standards" (FOLLOWUPS 229 leftover, 2026-12-05). The city's TSP
    # roadway map read a third way: only the lines it marks JURISDIC COUNTY
    # (Harmony, Johnson Creek, Lake in part, Linwood, Oatfield, River and
    # Rusk roads), each a "route" the county's width rides
    # (flats/geom/dedication.py COUNTY_FACILITY_MAPS). JOINT lines (local
    # streets at the Portland line) and STATE lines are not the county's.
    "street_route_milwaukie_county": ClassSpec(
        field="JURISDIC", local=frozenset(), other=frozenset(), access=False, every_line=0,
        dataset="street_class_milwaukie", keep={"JURISDIC": frozenset({"COUNTY"})},
    ),
}


@dataclass(frozen=True)
class ClassMap:
    """One city's TSP map: where it serves, its lines and their classes
    (``"local"``, ``"other"`` or ``""``), and the RLIS streets beside them
    with their TYPE."""

    serves: tuple[str, ...]
    lines: Lines
    kinds: tuple[str, ...]
    streets: Lines
    types: tuple[int | None, ...]
    #: Each line's class rank (:attr:`ClassSpec.rank`); None where unranked.
    ranks: tuple[int | None, ...] = ()
    #: :attr:`ClassSpec.unlisted`.
    unlisted: int | None = None
    #: :attr:`ClassSpec.unlisted_osm`.
    unlisted_osm: bool = True
    #: OpenStreetMap's roads and each one's ``fclass``; None where the
    #: snapshot holds none. A street the map leaves out ranks as
    #: :attr:`unlisted` only where these agree with Metro (:func:`_osm_agrees`).
    osm: Lines | None = None
    osm_classes: tuple[str, ...] = ()
    #: The registry dataset the map was read from ("" for one a test draws).
    key: str = ""
    #: :attr:`ClassSpec.access`.
    access: bool = True
    #: :attr:`ClassSpec.through_access`.
    through_access: bool = False
    #: True where the TSP lines carry a street name (:attr:`ClassSpec.name_field`)
    #: and are matched to Metro's by it (:func:`_beside_named`).
    by_name: bool = False
    #: Per line, whether the map draws it with no type (:attr:`ClassSpec.
    #: untyped`); empty where none is.
    untyped: tuple[bool, ...] = ()

    def covers(self, layer_id: str | None) -> bool:
        return bool(layer_id) and any(layer_id == s or layer_id.startswith(f"{s}/") for s in self.serves)


def class_kind(value: object, spec: ClassSpec) -> str:
    """``"local"``, ``"other"`` or ``""`` for one TSP class value."""
    text = str(value or "").strip()
    if text in spec.local:
        return "local"
    if text in spec.other:
        return "other"
    return ""


def class_rank(value: object, spec: ClassSpec) -> int | None:
    """One TSP class value's rank, or None where the spec ranks it not."""
    if spec.every_line is not None:
        return spec.every_line
    return spec.rank.get(str(value or "").strip())


def class_untyped(value: object, spec: ClassSpec) -> bool:
    """Whether a line's class value is one the map draws with no type
    (:attr:`ClassSpec.untyped`)."""
    return bool(spec.untyped) and str(value if value is not None else "").strip() in spec.untyped


def _kept(props: Mapping[str, Any], spec: ClassSpec) -> bool:
    """Whether a line's ``props`` pass :attr:`ClassSpec.keep`, and it is not
    a railroad or path (:attr:`ClassSpec.not_a_street`)."""
    if spec.not_a_street is not None and class_rank(props.get(spec.field), spec) is None:
        field, words = spec.not_a_street
        if words & set(str(props.get(field) or "").upper().split()):
            return False
    return all(str(props.get(f) or "").strip() in values for f, values in spec.keep.items())


#: How a code or a map spells a street type, and how Metro's file does.
_TYPES: dict[str, str] = {
    "AVENUE": "AVE",
    "BOULEVARD": "BLVD",
    "COURT": "CT",
    "DRIVE": "DR",
    # Milwaukie Table 19.501.2.A's "Milwaukie Expressway", Metro's EXPY.
    "EXPRESSWAY": "EXPY",
    "HIGHWAY": "HWY",
    "LANE": "LN",
    "PARKWAY": "PKWY",
    "PLACE": "PL",
    "ROAD": "RD",
    "STREET": "ST",
    "TERRACE": "TER",
}
_DIRECTIONS = frozenset({"N", "S", "E", "W", "NE", "NW", "SE", "SW"})


@lru_cache(maxsize=65536)
def _street_key(label: str) -> str:
    text = re.sub(r"\([^)]*\)", " ", label).upper().replace(".", " ")
    words = [_TYPES.get(w, w) for w in text.split()]
    while words and words[0] in _DIRECTIONS:
        words = words[1:]
    while words and words[-1] in _DIRECTIONS:
        words = words[:-1]
    return " ".join(words)


def street_key(label: object) -> str:
    """A street's name as a code, a city's map and Metro's file can be
    compared on: upper case, directions dropped, the street type abbreviated,
    anything in brackets (a code's "(55th Ave. to Stanley Ave.)") left out.
    ``""`` for no name."""
    return _street_key(str(label or ""))


def _street_label(props: dict[str, Any]) -> str:
    """``PREFIX STREETNAME FTYPE``; "" where a layer names no street (West
    Linn's), so the line is matched by where it runs, never by an empty
    name."""
    return " ".join(str(props[k]).strip() for k in ("PREFIX", "STREETNAME", "FTYPE") if props.get(k))


#: RLIS's TYPE and FTYPE for an alley (quadfit s1): an alley is not a street,
#: and a lot line beside both must not take the alley's name.
_ALLEY_TYPE = 1600
_ALLEY_FTYPE = "ALY"


def _is_alley(props: dict[str, Any]) -> bool:
    if str(props.get("FTYPE") or "").strip().upper() == _ALLEY_FTYPE:
        return True
    return _type_of(props) == _ALLEY_TYPE


def _type_of(props: dict[str, Any]) -> int | None:
    try:
        return int(props.get("TYPE"))
    except (TypeError, ValueError):
        return None


def build(
    serves: Iterable[str],
    lines: Sequence[Any],
    kinds: Sequence[str],
    names: Sequence[object],
    streets: Sequence[Any] | Lines,
    street_names: Sequence[object],
    types: Sequence[int | None],
    ranks: Sequence[int | None] = (),
    unlisted: int | None = None,
    osm: Sequence[Any] | Lines = (),
    osm_classes: Sequence[str] = (),
    key: str = "",
    access: bool = True,
    by_name: bool = False,
    unlisted_osm: bool = True,
    through_access: bool = False,
    untyped: Sequence[bool] = (),
) -> ClassMap:
    """A class map from its parts (what :func:`load_class_maps` reads, and
    what a test draws). ``ranks`` defaults to none; ``osm`` is
    OpenStreetMap's roads, each with its ``fclass`` in ``osm_classes``. Either
    may come already indexed (:class:`~flats.geom.corridor.Lines`, one entry
    of ``types`` or ``osm_classes`` per line kept), so that the maps reading
    one whole file share it."""
    keep = drawn_at(lines)
    held = Lines.build([lines[i] for i in keep], [names[i] for i in keep])
    if isinstance(streets, Lines):
        roads, road_types = streets, tuple(types)
    else:
        road = drawn_at(streets)
        roads = Lines.build([streets[i] for i in road], [street_names[i] for i in road])
        road_types = tuple(types[i] for i in road)
    osm_roads: Lines | None
    if isinstance(osm, Lines):
        osm_roads, kept_classes = (osm if osm.lines else None), tuple(osm_classes)
    else:
        osm_ix = drawn_at(osm)
        osm_roads = Lines.build([osm[i] for i in osm_ix]) if osm_ix else None
        kept_classes = tuple(osm_classes[i] for i in osm_ix)
    ranked = list(ranks) if ranks else [None] * len(lines)
    return ClassMap(
        serves=tuple(serves),
        lines=held,
        kinds=tuple(kinds[i] for i in keep),
        streets=roads,
        types=road_types,
        ranks=tuple(ranked[i] for i in keep),
        unlisted=unlisted,
        unlisted_osm=unlisted_osm,
        osm=osm_roads,
        osm_classes=kept_classes,
        key=key,
        access=access,
        by_name=by_name,
        through_access=through_access,
        untyped=tuple(bool(untyped[i]) for i in keep) if any(untyped) else (),
    )


def _stamp(path: Path) -> tuple[int, int]:
    """A file's size and time, so that a kept reading of it is never an older
    file's."""
    got = path.stat()
    return got.st_size, got.st_mtime_ns


@dataclass(frozen=True)
class _Roads:
    """Metro's street file, indexed: the lines that have a shape, and each
    one's label (as the file spells it), type, and whether it is an alley."""

    lines: Lines
    labels: tuple[str, ...]
    types: tuple[int | None, ...]
    alleys: tuple[bool, ...] = ()


@lru_cache(maxsize=1)
def _load_roads(path: str, size: int, mtime_ns: int) -> _Roads:
    """Metro's street file, read once for every map of a run."""
    return kept.keep("roads", lambda: _read_roads(path), module=__name__, files={"streets": Path(path)})


def _read_roads(path: str) -> _Roads:
    from shapely.geometry import shape

    from flats.ingest.delta import iter_features

    geoms: list[Any] = []
    labels: list[str] = []
    types: list[int | None] = []
    alleys: list[bool] = []
    for f in iter_features(Path(path)):
        if not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        if g.is_empty:
            continue
        p = f.get("properties") or {}
        geoms.append(g)
        labels.append(_street_label(p))
        types.append(_type_of(p))
        alleys.append(_is_alley(p))
    return _Roads(Lines.build(geoms, labels), tuple(labels), tuple(types), tuple(alleys))


def load_roads(sources: Path) -> _Roads | None:
    """Metro's street file in the snapshot at ``sources``, read once for the
    run; None where the snapshot holds none."""
    manifest_path = sources / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    path = _dataset_path(sources, manifest, STREETS_KEY)
    return _load_roads(str(path), *_stamp(path)) if path.is_file() else None


@lru_cache(maxsize=1)
def _load_osm(path: str, size: int, mtime_ns: int) -> tuple[Lines, tuple[str, ...]]:
    """OpenStreetMap's roads, indexed, and each one's ``fclass``, read once."""
    return kept.keep("osm", lambda: _read_osm(path), module=__name__, files={"osm": Path(path)})


def _read_osm(path: str) -> tuple[Lines, tuple[str, ...]]:
    from shapely.geometry import shape

    from flats.ingest.delta import iter_features

    geoms: list[Any] = []
    classes: list[str] = []
    for f in iter_features(Path(path)):
        if not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        if g.is_empty:
            continue
        geoms.append(g)
        classes.append(str((f.get("properties") or {}).get("fclass") or ""))
    return Lines.build(geoms), tuple(classes)


def _roads_near(geoms: Sequence[Any], roads: _Roads, reach: float) -> list[int]:
    """The streets meeting ``unary_union(geoms).buffer(reach)``, in file order.

    That one shape took minutes to draw for a county's map, and all but a few
    streets are plainly inside or outside it: a street ``reach`` less
    :data:`_BUFFER_SLACK_FT` from the lines meets it, one as far beyond it does
    not. Only the few between are asked, of the buffer of each nearby piece:
    the whole buffer is those buffers' union."""
    import numpy as np
    import shapely
    from shapely.ops import unary_union

    parts = shapely.get_parts(unary_union(list(geoms)))
    tree = roads.lines.tree
    sure = set(tree.query(parts, predicate="dwithin", distance=reach - _BUFFER_SLACK_FT)[1].tolist())
    part, road = tree.query(parts, predicate="dwithin", distance=reach + _BUFFER_SLACK_FT)
    unsure: dict[int, list[int]] = {}
    for p, i in zip(part.tolist(), road.tolist()):
        if i not in sure:
            unsure.setdefault(i, []).append(p)
    drawn: dict[int, Any] = {}
    for i, near in unsure.items():
        for p in near:
            if p not in drawn:
                drawn[p] = parts[p].buffer(reach)
            if drawn[p].intersects(roads.lines.lines[i]):
                sure.add(i)
                break
    return np.sort(np.fromiter(sure, dtype=np.int64, count=len(sure))).tolist()


#: How far a drawn buffer's edge may sit from the true distance: GEOS cuts its
#: arcs into chords (a quarter foot at 210 ft) and simplifies the line it
#: buffers by a hundredth of the distance (2.1 ft).
_BUFFER_SLACK_FT = 6.0


def load_class_maps(
    sources: Path, pipeline: Any | None = None, specs: Mapping[str, ClassSpec] | None = None
) -> tuple[ClassMap, ...]:
    """Every TSP class map the snapshot at ``sources`` holds, per the registry.

    A dataset missing from the snapshot is skipped and its cities' lots stay
    unasked. The snapshot's RLIS streets near each map are loaded with it.
    ``specs`` reads other maps than :data:`CLASS_MAPS` (the driveway-spacing
    maps, :mod:`flats.geom.driveway_spacing`, which feed no other rule).
    """
    from shapely.geometry import shape

    from flats.ingest.delta import iter_features
    from flats.ingest.sources import CONFIG_PATH, load_pipeline

    manifest_path = sources / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    roads_path = _dataset_path(sources, manifest, STREETS_KEY)
    if not roads_path.is_file():
        return ()
    if pipeline is None:
        from flats.rules.loader import AREAS_ROOT

        wanted = CLASS_MAPS if specs is None else specs
        osm_at = _dataset_path(sources, manifest, OSM_ROADS_KEY)
        # The two whole street files are held by several maps and asked of by
        # other readings: every answer holds the one copy.
        shared = {"roads": lambda: _load_roads(str(roads_path), *_stamp(roads_path)).lines}
        if osm_at.is_file():
            shared["osm"] = lambda: _load_osm(str(osm_at), *_stamp(osm_at))[0]
        return kept.keep(
            "class_maps",
            lambda: load_class_maps(sources, load_pipeline(), wanted),
            module=__name__,
            files={
                "manifest": manifest_path, "streets": roads_path, "osm": osm_at,
                **{f"map {k}": AREAS_ROOT / s.traced if s.traced else _dataset_path(sources, manifest, s.dataset or k)
                   for k, s in wanted.items()},
            },
            config=(CONFIG_PATH,),
            args=tuple(wanted.items()),
            shared=shared,
        )
    roads: _Roads | None = None
    out: list[ClassMap] = []
    for key, spec in (CLASS_MAPS if specs is None else specs).items():
        if spec.traced:
            from flats.rules.loader import AREAS_ROOT

            path, serves = AREAS_ROOT / spec.traced, spec.serves
        else:
            source = spec.dataset or key
            ds = pipeline.datasets.get(source)
            path = _dataset_path(sources, manifest, source)
            if ds is None:
                continue
            # A spec naming its own places reads the registry's layer for
            # them alone (the through-lot readings above).
            serves = spec.serves or ds.serves
        if not path.is_file():
            continue
        feats = [
            f for f in iter_features(path) if f.get("geometry") and _kept(f.get("properties") or {}, spec)
        ]
        geoms = [shape(f["geometry"]) for f in feats]
        props = [f.get("properties") or {} for f in feats]
        if not geoms:
            continue
        if roads is None:
            roads = _load_roads(str(roads_path), *_stamp(roads_path))
        osm: Lines | Sequence[Any] = ()
        osm_classes: tuple[str, ...] = ()
        streets: Lines | Sequence[Any] = roads.lines
        labels, types = roads.labels, roads.types
        if spec.unlisted is None:
            near = _roads_near(geoms, roads, CORRIDOR_REACH_FT + FRONT_REACH_FT)
            streets = [roads.lines.lines[i] for i in near]
            labels = tuple(roads.labels[i] for i in near)
            types = tuple(roads.types[i] for i in near)
        else:
            # A map that draws only its classified streets ranks the streets
            # it leaves out, and those are the ones far from a classified
            # road, so it keeps Metro's whole file (FOLLOWUPS 60).
            osm_path = _dataset_path(sources, manifest, OSM_ROADS_KEY)
            if osm_path.is_file():
                osm, osm_classes = _load_osm(str(osm_path), *_stamp(osm_path))
        out.append(
            build(
                serves,
                geoms,
                [class_kind(p.get(spec.field), spec) for p in props],
                [street_key(p.get(spec.name_field)) if spec.name_field else _street_label(p) for p in props],
                streets,
                labels,
                types,
                [class_rank(p.get(spec.field), spec) for p in props],
                spec.unlisted,
                osm,
                osm_classes,
                key,
                spec.access,
                spec.name_field is not None,
                spec.unlisted_osm,
                through_access=spec.through_access,
                untyped=[class_untyped(p.get(spec.field), spec) for p in props],
            )
        )
    return tuple(out)


def _beside(point: Any, own: float, cmap: ClassMap) -> tuple[int | None, list[int]]:
    """The RLIS street a lot line abuts at ``point`` (None where none runs
    beside it) and the TSP lines on that street abreast of the point."""
    return _beside_each([point], own, cmap)[0]


def _beside_each(
    points: Sequence[Any], own: float, cmap: ClassMap, fronts: Sequence[int | None] | None = None
) -> list[tuple[int | None, list[int]]]:
    """:func:`_beside` at every one of ``points``; ``fronts``, the street each
    abuts where the caller has read it."""
    if fronts is None:
        fronts = fronted_each(points, own, cmap.streets)
    if cmap.by_name:
        return [_beside_named(p, own, cmap, s) for p, s in zip(points, fronts)]
    out: list[tuple[int | None, list[int]]] = [(s, []) for s in fronts]
    at = [k for k, s in enumerate(fronts) if s is not None]
    if not at:
        return out
    here = [points[k] for k in at]
    beside = abreast_of(here, own, cmap.lines, CORRIDOR_REACH_FT)
    if not any(beside):
        return out
    on: list[int] = [fronts[k] for k in at]  # type: ignore[misc]
    feet = feet_of(here, on, cmap.streets)
    for n, k in enumerate(at):
        name = cmap.streets.names[on[n]]
        for i, _ in beside[n]:
            if (name and name == cmap.lines.names[i]) or cmap.lines.lines[i].distance(feet[n]) <= COINCIDE_FT:
                out[k][1].append(i)
    return out


def _beside_named(point: Any, own: float, cmap: ClassMap, s: int | None) -> tuple[int | None, list[int]]:
    """:func:`_beside` on a map whose lines carry street names; ``s``, the
    street the lot line abuts at ``point``.

    The street is Metro's centreline the lot line abuts at ``point``. A TSP
    line is on it where the two carry the same name (:func:`street_key`), the
    TSP line passes within :data:`~flats.geom.corridor.FRONT_REACH_FT` of the
    centreline's foot, and it runs beside the point (abreast, parallel): the
    name decides and the position confirms, so a city line drawn a little
    apart from Metro's still reads, while a stretch of the same street that
    starts past the point (a class changing round the corner) does not.
    Position alone decides only where neither carries a name (abreast,
    within :data:`~flats.geom.corridor.COINCIDE_FT`); where the names
    differ, :func:`_named_edge_rank` falls back to position for a street no
    same-named line reads."""
    if s is None:
        return None, []
    street = cmap.streets.lines[s]
    foot = street.interpolate(street.project(point))
    name = street_key(cmap.streets.names[s])
    found: list[int] = []
    for i in cmap.lines.near(foot, FRONT_REACH_FT):
        line = cmap.lines.lines[i]
        tsp = street_key(cmap.lines.names[i])
        if name or tsp:
            if name == tsp and _abreast(line, point, own, CORRIDOR_REACH_FT):
                found.append(i)
        elif _coincides(line, point, foot, own):
            found.append(i)
    return s, found


def _coincides(line: Any, point: Any, foot: Any, own: float) -> bool:
    """A TSP line on Metro's street by position alone: abreast of the lot
    line's ``point`` and within :data:`~flats.geom.corridor.COINCIDE_FT` of
    the centreline's ``foot`` -- the reading every map that carries no names
    takes (:func:`_beside`)."""
    return line.distance(foot) <= COINCIDE_FT and _abreast(line, point, own, CORRIDOR_REACH_FT)


def _coincident_rank(at: Sequence[tuple[Any, int]], own: float, cmap: ClassMap) -> int | None | str:
    """The busiest rank of the TSP lines on Metro's street by position at the
    sample points ``at`` (``(point, street)``), whatever their names: the
    fallback for a street whose name the city spells differently (Metro's
    "SW JAMES ST" is the city's "JAMES CT"; its "SW ATLANTA ST" the city's
    "HAINES ST"), the reading main gave it. ``"unread"`` where an unranked
    line is among them, None where no point reads one."""
    ranks: list[int] = []
    for p, s in at:
        street = cmap.streets.lines[s]
        foot = street.interpolate(street.project(p))
        for i in cmap.lines.near(foot, COINCIDE_FT):
            if not _coincides(cmap.lines.lines[i], p, foot, own):
                continue
            rank = cmap.ranks[i]
            if rank is None:
                return "unread"
            ranks.append(rank)
    return max(ranks) if ranks else None


def _kind_of(s: int | None, lines: Sequence[int], cmap: ClassMap) -> str:
    """The class at a point beside street ``s`` with the TSP ``lines`` on it:
    ``"local"``, ``"other"`` or ``""`` (unread)."""
    found = {cmap.kinds[i] for i in lines}
    if s is None or len(found) != 1:
        return ""
    (kind,) = found
    if kind == "local" and cmap.types[s] not in RLIS_LOCAL:
        return ""
    return kind


def _osm_agrees(points: Sequence[Any], own: float, on: Sequence[int], cmap: ClassMap) -> bool:
    """Whether OpenStreetMap also calls the RLIS street (``on``) residential at
    every one of ``points``: some OpenStreetMap road runs abreast of the lot
    line on that street, and every one that does is residential. A busier
    class there, a street with no OpenStreetMap road, or a snapshot without
    the roads is not agreement. ``service`` roads are ignored and never agree
    on their own. A point beside the joint of two pieces of the street, and so
    beside neither, takes the class both carry (:func:`_osm_joint`)."""
    if cmap.osm is None:
        return False
    feet = feet_of(points, on, cmap.streets)
    for point, beside, foot in zip(points, abreast_of(points, own, cmap.osm, CORRIDOR_REACH_FT), feet):
        found = {cmap.osm_classes[i] for i, _ in beside if cmap.osm.lines[i].distance(foot) <= COINCIDE_FT}
        found.discard("service")
        if not found:
            found = _osm_joint(point, own, foot, cmap)
        if not found or not found <= OSM_LOCAL:
            return False
    return True


#: How near two OpenStreetMap pieces' drawn ends lie to be one joint: a shared
#: node is written once, to the same figures, so this is rounding alone.
JOINT_FT = 0.1


def _osm_joint(point: Any, own: float, foot: Any, cmap: ClassMap) -> set[str]:
    """The classes OpenStreetMap gives the street at a ``point`` beside the
    JOINT of two of its pieces. OpenStreetMap cuts one street into pieces, and
    where they meet at a bend a point on the outside of it is past the drawn
    end of both, so abreast of neither (1S123DD10400: SW Garden Ln, residential
    on both sides of the joint, read as a street with no road; FOLLOWUPS 596).

    Empty -- a silent source, as before -- unless two pieces that run on along
    the lot line meet there. Every piece ending beside the point on that street
    answers, so two that differ, or a busier one, are not agreement; a
    ``service`` road is no piece of the street."""
    osm = cmap.osm
    assert osm is not None
    ends: list[tuple[Any, str]] = []
    for i in osm.near(foot, COINCIDE_FT):
        line, kind = osm.lines[i], cmap.osm_classes[i]
        d = line.project(point)
        if kind == "service" or 0.0 < d < line.length or line.distance(point) > CORRIDOR_REACH_FT:
            continue
        inside = min(5.0, line.length)
        end, back = (0.0, inside) if d <= 0.0 else (line.length, line.length - inside)
        a, b = line.interpolate(end), line.interpolate(back)
        if bearing_delta(own, bearing_deg(a.x, a.y, b.x, b.y)) <= PARALLEL_TOL_DEG:
            ends.append((a, kind))
    met = any(a.distance(b) <= JOINT_FT for k, (a, _) in enumerate(ends) for b, _ in ends[:k])
    return {kind for _, kind in ends} if met else set()


def _rank_at(point: Any, own: float, cmap: ClassMap) -> int | None:
    """The rank of the street a lot line abuts at ``point``; None where no
    TSP line on it is abreast, or the lines there disagree.

    On a map of the classified streets only (:attr:`ClassMap.unlisted`), a
    street with no TSP line abreast ranks as the undrawn class only where
    Metro types it local AND OpenStreetMap calls it residential (Steph
    2026-10-09: "yes, when both agree"); otherwise it stays unread. Where
    the code classes every street it does not draw (:attr:`ClassMap.
    unlisted_osm` False: Portland's TSP), Metro's local type is enough.
    A street the map draws only with no type (:attr:`ClassSpec.untyped`)
    reads as one it leaves out (Steph 2026-12-07).

    On a map matched by name (:attr:`ClassMap.by_name`) lines of two classes
    on one street (a class changing at a corner) give the busier one, the
    wider right-of-way; any unranked line there (a Freeway, an "Other")
    leaves the point unread."""
    return _rank_of(point, own, *_beside(point, own, cmap), cmap)


def _rank_of(point: Any, own: float, s: int | None, lines: list[int], cmap: ClassMap) -> int | None:
    """:func:`_rank_at` of a point whose street and TSP lines are read."""
    rank, quiet = _drawn_rank(s, lines, cmap)
    if quiet and not _osm_agrees([point], own, [s], cmap):  # type: ignore[list-item]
        return None
    return rank


def _drawn_rank(s: int | None, lines: list[int], cmap: ClassMap) -> tuple[int | None, bool]:
    """The rank at a point beside street ``s`` with the TSP ``lines`` on it,
    and whether it stands only if OpenStreetMap agrees (:func:`_osm_agrees`).
    Nothing on a freeway or a ramp (:data:`RAMP_TYPES`)."""
    if s is not None and cmap.types[s] in RAMP_TYPES:
        return None, False
    # A street the map draws only with no type (every line abreast untyped)
    # is read as one it leaves out (Steph 2026-12-07, "trust if both agree");
    # a typed line beside it keeps the lines as drawn.
    if lines and cmap.untyped and cmap.unlisted is not None and all(cmap.untyped[i] for i in lines):
        lines = []
    if cmap.by_name:
        named = [cmap.ranks[i] for i in lines]
        if not named or None in named:
            return None, False
        return max(named), False  # type: ignore[type-var]
    if not lines and s is not None and cmap.unlisted is not None:
        if cmap.types[s] in RLIS_LOCAL:
            return cmap.unlisted, cmap.unlisted_osm
        return None, False
    found = {cmap.ranks[i] for i in lines}
    if len(found) != 1:
        return None, False
    return next(iter(found)), False


@lru_cache(maxsize=4096)
def _samples_of(x1: float, y1: float, x2: float, y2: float) -> tuple[tuple[Any, ...], float] | None:
    import shapely

    if x1 == x2 and y1 == y2:
        return None
    k = SAMPLES + 1
    points = shapely.points([(x1 + (x2 - x1) * i / k, y1 + (y2 - y1) * i / k) for i in range(1, k)])
    return tuple(points), bearing_deg(x1, y1, x2, y2)


def _samples(edge: Sequence[float]) -> tuple[tuple[Any, ...], float] | None:
    """:data:`~flats.geom.corridor.SAMPLES` points along a lot line, its ends
    excluded, and its bearing; None for a line of no length."""
    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    return _samples_of(x1, y1, x2, y2)


class _Read:
    """What :func:`edge_rank` has read off one map. Beside the map, not on it:
    a map copied with one field changed must not carry the other's answers."""

    def __init__(self, cmap: ClassMap) -> None:
        self.cmap = cmap
        self.ranks: dict[tuple[float, float, float, float], int | None] = {}
        self.as_drawn: ClassMap | None = None


#: :class:`_Read` by the map's identity; the map is held with it, so an
#: identity is never another map's. Bounded both ways.
_READ: dict[int, _Read] = {}
_READ_MAPS = 64
_READ_EDGES = 50_000


def _read_of(cmap: ClassMap) -> _Read:
    got = _READ.get(id(cmap))
    if got is None or got.cmap is not cmap:
        if len(_READ) >= _READ_MAPS:
            _READ.clear()
        got = _READ[id(cmap)] = _Read(cmap)
    return got


def forget_maps() -> None:
    """Let go of the street files and of every map a reading was kept for. The
    bridge calls it once its lots are loaded: the run screens for hours after,
    in the memory they would hold."""
    _READ.clear()
    _load_roads.cache_clear()
    _load_osm.cache_clear()
    _samples_of.cache_clear()


def as_drawn(cmap: ClassMap) -> ClassMap:
    """``cmap`` with every street it omits unread (:attr:`ClassMap.unlisted`
    None): the same map each time it is asked, so its readings are kept."""
    if cmap.unlisted is None:
        return cmap
    read = _read_of(cmap)
    if read.as_drawn is None:
        read.as_drawn = replace(cmap, unlisted=None)
    return read.as_drawn


def edge_rank(edge: Sequence[float], cmap: ClassMap) -> int | None:
    """One street lot line's class rank, where every sample point reads the
    same one; None otherwise. A map matched by name reads the line as
    :func:`_named_edge_rank` does. Read once per line and map: the lots round
    one junction all ask for the same legs of the street they meet."""
    x1, y1, x2, y2 = (float(v) for v in edge[:4])
    key = (x1, y1, x2, y2)
    ranks = _read_of(cmap).ranks
    if key in ranks:
        return ranks[key]
    if len(ranks) >= _READ_EDGES:
        ranks.clear()
    got = ranks[key] = _read_edge_rank(key, cmap)
    return got


def _read_edge_rank(edge: tuple[float, float, float, float], cmap: ClassMap) -> int | None:
    got = _samples(edge)
    if got is None:
        return None
    points, own = got
    fronts = fronts_of(edge, points, own, cmap.streets)
    if cmap.by_name:
        return _named_edge_rank(edge, points, own, cmap, fronts)
    ranks: set[int | None] = set()
    quiet: list[int] = []
    for k, (s, lines) in enumerate(_beside_each(points, own, cmap, fronts)):
        rank, if_agreed = _drawn_rank(s, lines, cmap)
        ranks.add(rank)
        if rank is None or len(ranks) > 1:
            return None
        if if_agreed:
            quiet.append(k)
    if quiet and not _osm_agrees([points[k] for k in quiet], own, [fronts[k] for k in quiet], cmap):  # type: ignore[misc]
        return None
    return ranks.pop()


def _named_edge_rank(
    edge: Sequence[float], points: Sequence[Any], own: float, cmap: ClassMap, fronts: Sequence[int | None]
) -> int | None:
    """One street lot line's rank on a map matched by name.

    Each sample point names the street beside it (Metro's centreline) and
    reads the TSP lines carrying that name (:func:`_beside_named`). A point
    with no street beside it, or no TSP line of that name near, is passed
    over: one missed point does not leave the line unread. Every street the
    line is on must be read somewhere -- at one of its points; where none
    read it, off the TSP lines of its name within
    :data:`~flats.geom.corridor.FRONT_REACH_FT` of the lot line; where the
    city has no line of that name there, by position at its points
    (:func:`_coincident_rank`) -- else the line is unread. The line takes the
    busiest rank read for any of its streets: two classes on one line give
    the wider right-of-way. Unread too where no point has a street beside
    it, or any unranked TSP line (a Freeway, an "Other") is among those
    read."""
    from shapely.geometry import LineString

    streets: dict[str, list[int]] = {}
    at: dict[str, list[tuple[Any, int]]] = {}
    for p, front in zip(points, fronts):
        s, lines = _beside_named(p, own, cmap, front)
        if s is None:
            continue
        if cmap.types[s] in RAMP_TYPES:
            return None
        name = street_key(cmap.streets.names[s])
        got = streets.setdefault(name, [])
        at.setdefault(name, []).append((p, s))
        for i in lines:
            rank = cmap.ranks[i]
            if rank is None:
                return None
            got.append(rank)
    if not streets:
        return None
    segment = LineString([(float(edge[0]), float(edge[1])), (float(edge[2]), float(edge[3]))])
    best: int | None = None
    for name, ranks in streets.items():
        if not ranks and name:
            for i in cmap.lines.near(segment, FRONT_REACH_FT):
                if street_key(cmap.lines.names[i]) != name:
                    continue
                rank = cmap.ranks[i]
                if rank is None:
                    return None
                ranks.append(rank)
        if not ranks:
            got = _coincident_rank(at[name], own, cmap)
            if got is None or got == "unread":
                return None
            ranks.append(got)  # type: ignore[arg-type]
        best = max(ranks) if best is None else max(best, *ranks)
    return best


def street_ranks(
    edges: Iterable[Sequence[object]], layer_id: str | None, maps: Sequence[ClassMap]
) -> list[int | None]:
    """:func:`edge_rank` for every s4 edge (``[x1, y1, x2, y2, cls]``), None
    on a line that is not a street or that no map serving the layer reads.
    Two maps serving one layer must agree."""
    serving = [m for m in maps if m.access and m.covers(layer_id)]
    out: list[int | None] = []
    for e in edges:
        if not serving or len(e) < 5 or e[4] != STREET_CLASS:
            out.append(None)
            continue
        got = {edge_rank(e, m) for m in serving}  # type: ignore[arg-type]
        out.append(got.pop() if len(got) == 1 else None)
    return out


def through_ranks(
    edges: Iterable[Sequence[object]], layer_id: str | None, maps: Sequence[ClassMap]
) -> list[int | None]:
    """:func:`street_ranks` off the maps read for a through lot's ends only
    (:attr:`ClassMap.through_access`), for
    :attr:`flats.geom.edges.Edge.through_rank`."""
    serving = [m for m in maps if m.through_access and m.covers(layer_id)]
    out: list[int | None] = []
    for e in edges:
        if not serving or len(e) < 5 or e[4] != STREET_CLASS:
            out.append(None)
            continue
        got = {edge_rank(e, m) for m in serving}  # type: ignore[arg-type]
        out.append(got.pop() if len(got) == 1 else None)
    return out


#: The value :func:`measured_access` puts in ``corner_access_street`` where
#: the code's lowest-class rule, measured, sends the driveway to the front:
#: not one of the field's choices, so nothing reads it as a side street
#: (:data:`flats.score.paper.SIDE_STREET_ACCESS`).
FRONT_ACCESS = "front"


def corner_ranks(edges: LotEdges, front: float) -> tuple[list[int | None], list[int | None]]:
    """The class ranks of a corner lot's lines on the named ``front`` and on
    its side street, as the lowest-class rule compares them.

    A line only a public footpath makes a street line (:attr:`flats.geom.edges.
    Edge.foot`) has no traffic class and takes no car: beside a real street on
    the same side it is left out, and where one side is all footpath the other
    is the quieter whatever its class, read or not (its unread lines take the
    lowest)."""
    here = [
        e.street_rank
        for e in edges.edges
        if e.cls is EdgeClass.front and bearing_delta(e.bearing_deg, front) <= BEARING_CLUSTER_TOL_DEG
    ]
    side = [e.street_rank for e in edges.edges if e.cls is EdgeClass.street_side]
    here, side = ([r for r in got if r != FOOT_RANK] or got for got in (here, side))
    foot = [bool(got) and got[0] == FOOT_RANK for got in (here, side)]
    if foot[1] and not foot[0]:
        here = [0 if r is None else r for r in here]
    if foot[0] and not foot[1]:
        side = [0 if r is None else r for r in side]
    return here, side


def measured_access(
    rules: "ZoneResolution", edges: LotEdges | None, front: float | None
) -> "ZoneResolution":
    """``rules`` for one named-front plan of a corner lot, with
    ``corner_access_street: lowest_class`` read off the street ranks.

    Where every line on the named front ranks below every line on the side
    street, the lowest-class street is the front and the driveway comes off
    it: the value becomes :data:`FRONT_ACCESS`, the code's own
    ``lowest_class`` kept as ``shadowed``. Everywhere else -- no front
    named, a rank missing on either street, the front the busier or the two
    the same -- ``rules`` comes back unchanged and the side street serves,
    as Steph ruled 2026-10-02.
    """
    import dataclasses

    held = rules.values.get("corner_access_street")
    if front is None or edges is None or held is None or held.value != "lowest_class":
        return rules
    here, side = corner_ranks(edges, front)
    if not here or not side or None in here or None in side:
        return rules
    if max(here) >= min(side):  # type: ignore[type-var]
        return rules
    values = dict(rules.values)
    values["corner_access_street"] = dataclasses.replace(held, value=FRONT_ACCESS, shadowed=held.value)
    return dataclasses.replace(rules, values=values)


def unknown_access(
    rules: "ZoneResolution", edges: LotEdges | None, front: float | None
) -> "ZoneResolution | None":
    """The other reading of a ``lowest_class`` corner plan, or ``None``.

    Where the code sends the driveway to the lowest-class street and a street
    line on either the named front or the side street has no rank,
    :func:`measured_access` assumes the side street serves. Nothing says that
    is true: the unmeasured fact takes its worst case (FOLLOWUPS 49(c), Steph
    2026-10-08), so the caller also screens ``rules`` with the driveway off
    the front, which this returns, and keeps the worse of the two.
    """
    import dataclasses

    held = rules.values.get("corner_access_street")
    if front is None or edges is None or held is None or held.value != "lowest_class":
        return None
    here, side = corner_ranks(edges, front)
    if not here or not side or (None not in here and None not in side):
        return None
    values = dict(rules.values)
    values["corner_access_street"] = dataclasses.replace(held, value=FRONT_ACCESS, shadowed=held.value)
    return dataclasses.replace(rules, values=values)


def access_settled(edges: LotEdges, front: float) -> bool:
    """Whether the side street serves a ``lowest_class`` corner plan whatever
    class the unranked lines turn out to have: a line of the named front
    already ranks no lower than a line of the side street. A missing rank can
    only raise the front's highest and lower the side's lowest, which is all
    :func:`measured_access` compares, so :func:`unknown_access`'s reading
    cannot come true (six-step-302b)."""
    here, side = ([r for r in got if r is not None] for got in corner_ranks(edges, front))
    return bool(here) and bool(side) and max(here) >= min(side)


def access_record(
    rules: "ZoneResolution", plan_rules: "ZoneResolution", edges: LotEdges | None, front: float | None
) -> dict[str, object]:
    """Which street one plan of a corner lot takes its driveway from, and why.

    ``rules`` is the zone as resolved, ``plan_rules`` the same after
    :func:`measured_access`. Recorded per plan because the drawing holds no
    driveway line (FOLLOWUPS 49(c)): ``rule`` is the code's own value,
    ``access`` the street the screen charged (``front`` or ``side``),
    ``why`` how it came to that, and the street ranks it read.
    """
    held = rules.values.get("corner_access_street")
    rule = None if held is None else held.value
    got = plan_rules.values.get("corner_access_street")
    served = "front" if got is not None and got.value == FRONT_ACCESS else "side"
    here: list[int | None] = []
    side: list[int | None] = []
    if edges is not None and front is not None:
        here = [
            e.street_rank
            for e in edges.edges
            if e.cls is EdgeClass.front
            and bearing_delta(e.bearing_deg, front) <= BEARING_CLUSTER_TOL_DEG
        ]
    if edges is not None:
        side = [e.street_rank for e in edges.edges if e.cls is EdgeClass.street_side]
    told = corner_ranks(edges, front) if edges is not None and front is not None else (here, side)
    if rule != "lowest_class":
        why = "code_names_street" if rule is not None else "unread"
    elif front is None:
        why = "no_front_named"
    elif not here or not side:
        why = "no_street_line"
    elif None in told[0] or None in told[1]:
        why = "rank_missing"
    elif served == "front":
        why = "front_quieter"
    else:
        why = "side_quieter_or_equal"
    return {
        "front_deg": None if front is None else round(front, 2),
        "rule": rule,
        "access": served,
        "why": why,
        "front_ranks": here,
        "side_ranks": side,
    }


def edge_class(edge: Sequence[float], cmap: ClassMap) -> str:
    """One street lot line ``(x1, y1, x2, y2)``: ``"local"`` when every
    sample point is, ``"other"`` when every one is, else ``""``."""
    got = _samples(edge)
    if got is None:
        return ""
    points, own = got
    fronts = fronts_of(edge, points, own, cmap.streets)
    kinds = {_kind_of(s, lines, cmap) for s, lines in _beside_each(points, own, cmap, fronts)}
    return kinds.pop() if len(kinds) == 1 else ""


def observed_local_street(
    edges: Iterable[Sequence[object]], layer_id: str | None, maps: Sequence[ClassMap]
) -> dict[str, bool]:
    """The ``local_street`` fact for one lot, as ``configure`` takes it.

    ``edges`` is s4's ``edges_json`` decoded (``[x1, y1, x2, y2, cls]``).
    Present only where a map serves the lot's layer and the lot has street
    lines: True when every street line is local, False when every one is a
    collector or an arterial, absent otherwise.
    """
    street = [e for e in edges if len(e) >= 5 and e[4] == STREET_CLASS]
    serving = [m for m in maps if m.access and m.covers(layer_id)]
    if not street or not serving:
        return {}
    kinds = {edge_class(e, m) for e in street for m in serving}  # type: ignore[arg-type]
    if kinds == {"local"}:
        return {LOCAL_STREET: True}
    if kinds == {"other"}:
        return {LOCAL_STREET: False}
    return {}


__all__ = [
    "CLASS_MAPS",
    "FRONT_ACCESS",
    "LOCAL_STREET",
    "PRIVATE_RANK",
    "RLIS_LOCAL",
    "ClassMap",
    "ClassSpec",
    "access_record",
    "build",
    "class_kind",
    "class_rank",
    "corner_ranks",
    "edge_class",
    "edge_rank",
    "forget_maps",
    "load_class_maps",
    "measured_access",
    "observed_local_street",
    "street_key",
    "street_ranks",
    "unknown_access",
]
