"""GREEN, YELLOW, RED or UNKNOWN — and what the binding constraint was.

Everything upstream measures. This is where measurements become an answer, and
the rules for turning one into the other are deliberately asymmetric.

Four outcomes, and the split that matters is **whose queue the lot lands in**:

``GREEN``    clears as-of-right. Nobody's queue.
``YELLOW``   clears, but only with an approval somebody has to apply for. The
             developer's queue, labelled with which approval and how deep.
``RED``      a verified standard the lot cannot meet, with no relief the code
             offers. Nobody's queue. Dead.
``UNKNOWN``  we could not answer. **Ours** — encode it, fetch it, verify it.

The last two used to be one colour called REVIEW, and merging them hid the
useful half. A pod one foot over a setback is not an uncertain lot; it is a
certain lot with an adjustment application attached, and Oregon cities grant
those routinely. Filing it under the same label as an unencoded standard buries
a real and usually-granted path behind "we are still working on it". See
FLATS_PLAN section 14.

The asymmetries this enforces:

*Only a trusted rule set may produce a verdict.* If any standard governing the
lot is draft, stale, or missing, the lot is UNKNOWN — never RED. A wrong number
in a rule file must never delete an acquisition target, and it is the encoding
lifecycle, not the geometry, that decides whether a number can be believed.

*Tolerance and relief are different uncertainties.* A miss inside tolerance is
epistemic — the raster is conservative to about half a foot — so it lands in
UNKNOWN. A miss the code offers a path around is legal, and lands in YELLOW.
The one exception is the fit itself: Steph ruled 2026-09-25 that a fit within
its tolerance either way is GREEN with a ``tight_fit`` flag, because every
acquisition is surveyed and the county's lot lines are coarser than the
tolerance (:attr:`Screening.tight_fit`). Every other tolerated check still
holds the lot out of GREEN.

*A warning rides beside the colour and never moves it.* Where a code states a
rule nothing here measures and Steph has ruled that it must not hold a lot
back, the screening names it in :attr:`Screening.warnings` instead of
``reasons``: Cornelius's sun-shading rule, "Green with a warning" (2026-10-01).

*A standard nobody encoded is not a standard that passes.* Skipping a check the
code plainly imposes would manufacture GREENs. Any skipped check drops the lot
out of GREEN and names itself, which is how the coverage ledger gets its work.

A check computed from a proxy that runs in the lot's favour is listed in
:attr:`Screening.optimistic` so a reviewer can see which numbers were assumed
in the lot's favour. Open space and landscaping were the two until
2026-09-28, read against the lot less the building with the parking left in;
they now come off the lot less the building and its pavement, and where the
pavement cannot be drawn the lot less the building is used only as the upper
bound it is -- enough to fail a lot, never to pass one.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import enum
import math
from dataclasses import dataclass, field as _dc_field
from typing import Any, Callable, Iterator, Mapping, Sequence

from flats.designs.model import Design, Orientation, ParkingConfig, Plat
from flats.fit.frontage import STEP_FT as LOOK_FT
from flats.fit import finer
from flats.fit.rectangle import Fit, Fitter
from flats.fit import drive_grade as dg
from flats.fit.slope import FT_PER_M, ONE_M, STATE_1M
from flats.fit.slope import load_rules as slope_rules
from flats.geom.edges import Tier as GeometryTier
from flats.geom.durham_apron import DURHAM_APRON_MIN_CLEARANCE_FT
from flats.rules import end_door as end_doors
from flats.rules import street_features
from flats.rules.conditions import CONDITIONS, Tier
from flats.rules.fields import REQUIRED_FIELDS, SQFT_PER_ACRE
from flats.rules.net_area import net_span
from flats.rules.neighbour_driveways import NeighbourGap, gap_for
from flats.rules.resolver import ALTERNATIVES, Verdict as RuleVerdict, ZoneResolution
from flats.score import lot_inch
from flats.score.configure import Configuration
from flats.score.court_ban import (
    PARKING_COURT,
    PARKING_COURT_FIELD,
    PARKING_LOT_STREET,
    PARKING_LOT_STREET_FIELD,
    parking_court_check,
    parking_lot_street_check,
)
from flats.score.flags import LOT as _THIS_LOT, Bind, Colour, Flag, colour as _colour, fact_code
from flats.score.flags import make as make_flag
from flats.score.flags import registry as _registry
from flats.score.margins import passing as _passing
from flats.score.paper import (
    Alley,
    Beside,
    alley_drive_ft,
    alley_fed,
    behind_wall_ft,
    court_across,
    court_depth,
    drive_at_street,
    drive_in_front_yard,
    drive_in_side_street_yard,
    door_limit,
    door_turned,
    drawn_door_limit,
    endwise_turned_only,
    endwise_yard_ft,
    entrance_street_named,
    entrance_street_transit,
    entrance_unsettled,
    faces_the_street,
    home_lot_standard,
    lot_line_buffer_doubt_ft,
    lot_line_buffer_ft,
    lot_standard,
    paved,
    paper_fit,
    side_column,
    side_court,
    side_courts,
    turns_on_the_street,
    yards_kept_clear,
    beside_overlap_ft,
    side_yard_court_overlap_ft,
    side_yard_lane_overlap_ft,
    side_yard_mode,
    side_yard_stated_mode,
)
from flats.score.more_pods import clearly_cannot_fit
from flats.score.relief import (
    RELIEF_UNCONFIRMED,
    ReliefOutcome,
    ReliefPolicy,
    worst as _hardest_ask,
)
from flats.score.slack import CheckResult, SlackPolicy, Verdict, binding, dominant
from flats.score.turns import Fix


class Triage(str, enum.Enum):
    """The traffic light."""

    #: Every standard encoded, verified, and cleared with nothing to ask for.
    green = "green"
    #: Clears, but a standard is missed by an amount the code offers relief
    #: for. A real path, priced in applications rather than in doubt.
    yellow = "yellow"
    #: A verified standard the lot cannot meet, and no relief exists for it.
    red = "red"
    #: We could not answer: an unverified rule, an unreadable lot shape, a
    #: standard nobody has encoded, or a miss inside measurement noise. Our
    #: backlog, not the lot's problem — this is the colour that should shrink.
    unknown = "unknown"

    @property
    def buildable(self) -> bool:
        """Whether some legal path exists, with or without an application."""
        return self in (Triage.green, Triage.yellow)


#: Reasons a lot lands in UNKNOWN that are not a failed check.
NO_FRONTAGE = "NO_FRONTAGE"
GEOMETRY_UNREADABLE = "GEOMETRY_UNREADABLE"
#: An odd-shaped lot whose rear and side lines the screen labelled itself, by
#: its place's own definition or the coordinator's geometric rule (Steph
#: 2026-12-05, rulings.yaml 2026-12-05-odd-shapes-screen-decides). A note:
#: never holds a lot (flag GEOM-LINES-BY-RULE, severity 1).
LINES_BY_RULE = "LINES_BY_RULE"
#: An area-based limit (minimum lot size, density, coverage, floor area) the
#: lot passes on the taxlot's area and fails once a typical access strip --
#: which the code leaves out of lot area and no map shows -- is taken off it
#: (Steph 2026-12-05, rulings.yaml 2026-12-05-west-linn-access-strip-close-
#: calls: "Hold only close calls"; :mod:`flats.geom.access_strip`). Held
#: YELLOW (flag AREA-ACCESS-STRIP-UNSEEN).
AREA_ACCESS_STRIP_UNSEEN = "AREA_ACCESS_STRIP_UNSEEN"
STANDARD_NOT_ENCODED = "STANDARD_NOT_ENCODED"
USE_NOT_ENCODED = "USE_NOT_ENCODED"
#: A standard here is written per corner, per alley, per slope — and the
#: fact deciding which number applies was assumed rather than observed.
FACT_ASSUMED = "FACT_ASSUMED"
#: The same, except nobody would even assume it. Sewer is the case: a
#: standard turns on it, no layer answered, and guessing either way is
#: wrong in a different direction.
FACT_UNOBSERVED = "FACT_UNOBSERVED"
#: Durham 3.7.1.7: no apron placement on the lot keeps 100 ft from a street
#: intersection. YELLOW with the call-the-city flag, like every other
#: driveway-spacing miss (Steph 2026-11-09, rulings.yaml 2026-11-09-busy-road-driveway-spacing-yellow).
DRIVEWAY_NEAR_INTERSECTION_100FT = "DRIVEWAY_NEAR_INTERSECTION_100FT"

#: The zone forbids the use outright and lists no conditional-use path.
USE_PROHIBITED = "USE_PROHIBITED"
#: The lot touches mapped open space a standing ruling keeps this project off
#: (:attr:`LotFacts.open_space`): RED outright, whatever would fit beside it.
#: Steph 2026-11-18: "If it's touching open space, it's a red. We aren't
#: fighting on developing open space."
MAPPED_OPEN_SPACE = "MAPPED_OPEN_SPACE"
#: The bind such a lot carries: no number, like the use gate's.
OPEN_SPACE_CHECK = "mapped_open_space"
#: The lot misses nothing but a minimum density: it is big enough that the
#: city wants more homes on it than four. Never RED (Steph, 2026-10-02:
#: "lots that fail for the only reason of min density need to go not red.
#: Some sort of yellow or 'closer look'") -- a bigger plan, or a split
#: (FOLLOWUPS 31), may still use it, and nothing here can draw either.
CLOSER_LOOK_MIN_DENSITY = "CLOSER_LOOK_MIN_DENSITY"
#: The checks a minimum density is measured by.
MIN_DENSITY_CHECKS: frozenset[str] = frozenset({"min_density_du_per_acre", "min_units"})
#: The lot misses a minimum floor area ratio. More pods may meet it; the miss
#: is RED only where measured buildable ground cannot hold the needed footprints
#: (Steph 2026-11-04, 2026-11-04-min-floor-area-more-pods).
CLOSER_LOOK_MIN_FAR = "CLOSER_LOOK_MIN_FAR"
#: Minimum amount-of-building checks stay soft unless the more-pods ruling
#: proves a missed minimum FAR cannot physically fit.
SOFT_FLOOR_CHECKS: frozenset[str] = MIN_DENSITY_CHECKS | {"min_far"}
#: The lot misses a minimum density the code writes into the use permission
#: itself (``min_density_conditions_use``: Estacada EMC 16.26.020 (D)(4)(2),
#: a fourplex "provided that ... the residential density of the development
#: is not less than sixteen (16) dwelling units per acre"). Not the big-lot
#: flag below the yellow line: the use depends on more homes than one pod, so
#: the lot is held YELLOW with DENSITY-USE (FOLLOWUPS 203).
CLOSER_LOOK_USE_DENSITY = "CLOSER_LOOK_USE_DENSITY"
#: Steph may rule that such a miss is RED (the use is not allowed at the
#: density one pod gives). The one-line switch: True makes the miss a wall.
USE_DENSITY_MISS_IS_WALL = False
#: The code requires part of the ground floor near the street in commercial
#: use (``ground_floor_commercial_min_pct``: Gresham GDC 4.1121(A)) and the pod
#: is four homes. Whether any of the building stands within the code's
#: distance of that street is not measured, so YELLOW, never GREEN
#: (FOLLOWUPS 203).
CLOSER_LOOK_GROUND_FLOOR_USE = "CLOSER_LOOK_GROUND_FLOOR_USE"


def use_density(rules: ZoneResolution) -> bool:
    """Whether the zone's use permission itself turns on its minimum density."""
    return rules.get("min_density_conditions_use") is True


def alley_read_as_street(rules: ZoneResolution) -> bool:
    """Whether the code's "street" takes in the alley this lot abuts
    (:data:`CLOSER_LOOK_ALLEY_STREET`)."""
    return rules.get("alley_read_as_street") is True


#: The setbacks a stricter single-house reading may raise, each with the
#: field that holds its doubt figure (Troutdale TDC 8.120.B.1.a.ii, Steph
#: 2026-11-30, rulings.yaml 2026-11-30-troutdale-single-house-setbacks-yellow).
SETBACK_DOUBT_FIELDS: dict[str, str] = {
    "setback_front_ft": "setback_front_doubt_ft",
    "setback_rear_ft": "setback_rear_doubt_ft",
    # Troutdale MDR (TC): the single-house frontage, 20 ft against the
    # quadplex table's 16 (coordinator 2026-11-30, the same clause).
    "min_frontage_ft": "min_frontage_doubt_ft",
}


def setback_doubts(rules: ZoneResolution) -> dict[str, float]:
    """The setbacks (and Troutdale MDR (TC)'s frontage) the stricter reading
    raises, each at its doubt figure:
    only where the doubt is a number above the yard the resolution holds (an
    exempt or absent yard counts as 0). Empty where no doubt reaches the lot
    -- a doubt switched off for the configuration (Troutdale's townhouse plat,
    8.130.B.1.b) is absent from the resolution and reaches nothing."""
    out: dict[str, float] = {}
    for yard, field in SETBACK_DOUBT_FIELDS.items():
        doubt = rules.get(field)
        if not isinstance(doubt, (int, float)) or isinstance(doubt, bool):
            continue
        held = rules.get(yard)
        held_ft = float(held) if isinstance(held, (int, float)) and not isinstance(held, bool) else 0.0
        if float(doubt) > held_ft:
            out[yard] = float(doubt)
    return out


def _has_street_lines(lot: LotFacts) -> bool:
    """Whether the lot's street lines were measured (a driveway can meet a
    street): the lots :data:`NEIGHBOUR_DRIVEWAY_GAP` is raised on. A lot
    whose streets nothing measured carries no note."""
    return not lot.landlocked and (bool(lot.street_lines_ft) or lot.street_line_min_ft is not None)


def neighbour_driveway_gap(rules: ZoneResolution) -> NeighbourGap | None:
    """The gap the code asks between the pod's driveway and a neighbour's,
    where it asks one (:data:`NEIGHBOUR_DRIVEWAY_GAP`; Steph 2026-12-10)."""
    return gap_for(rules.jurisdiction, rules.zone)


def front_yard_averaging(rules: ZoneResolution) -> bool:
    """Whether the code sets the front yard from the neighbours' front yards
    (:data:`FRONT_YARD_AVERAGING`; Wilsonville WC 4.182)."""
    return rules.get("front_yard_averaging") is True


def ground_floor_commercial_owed(rules: ZoneResolution) -> float | None:
    """The ground-floor commercial share the code asks of this lot, percent;
    None where it asks none. The pod's ground floor is all homes."""
    need = rules.get("ground_floor_commercial_min_pct")
    if need is None or isinstance(need, bool) or float(need) <= 0:
        return None
    return float(need)


def _soft_floor(check: str, rules: ZoneResolution, min_far_no_room: bool) -> bool:
    """Whether a miss of ``check`` is a soft floor -- a flag or a closer look,
    never a wall: a minimum density (unless it conditions the use and
    :data:`USE_DENSITY_MISS_IS_WALL`), or a minimum FAR more pods could meet."""
    if check == "min_far":
        return not min_far_no_room
    if check in MIN_DENSITY_CHECKS:
        return not (USE_DENSITY_MISS_IS_WALL and use_density(rules))
    return False

#: The lot standards each `lot_of_record_relief` lets an existing lot of
#: record off, by check name. `lot_dimensions` also lifts the minimum density
#: from a lot that missed one of them (Gresham 4.0431.C).
LOT_OF_RECORD_WAIVES: dict[str, frozenset[str]] = {
    "lot_area": frozenset({"min_lot_area_sqft"}),
    "lot_dimensions": frozenset({"min_lot_area_sqft", "min_frontage_ft", "max_lot_depth_ratio"}),
    "lot_standards": frozenset(
        {
            "min_lot_area_sqft",
            "min_lot_width_ft",
            "min_average_lot_width_ft",
            "min_lot_depth_ft",
            "min_frontage_ft",
            "max_lot_depth_ratio",
        }
    ),
    "lot_shape": frozenset(
        {
            "min_lot_width_ft",
            "min_average_lot_width_ft",
            "min_lot_depth_ft",
            "min_frontage_ft",
            "max_lot_depth_ratio",
        }
    ),
    "lot_area_frontage": frozenset({"min_lot_area_sqft", "min_frontage_ft"}),
    "lot_area_width_depth": frozenset(
        {"min_lot_area_sqft", "min_lot_width_ft", "min_average_lot_width_ft", "min_lot_depth_ft"}
    ),
    "lot_width": frozenset({"min_lot_width_ft", "min_average_lot_width_ft"}),
}
_LOT_MAXIMA: frozenset[str] = frozenset({"max_lot_depth_ratio"})
#: The ground the building and its court stand on falls more than GREEN
#: allows and no more than RED does -- a stepped foundation or retaining
#: walls, a cost to price (Steph 2026-10-04, ``flats/config/slope.yaml``).
#: Or it falls more than RED allows on the coarse elevation model alone,
#: which may not make a lot RED.
CLOSER_LOOK_SLOPE = "CLOSER_LOOK_SLOPE"
#: Part of the lot is a mapped stream, wetland, habitat or flood area where
#: the code lets a house go up only with a permit -- a report, mitigation
#: planting, a raised floor (:mod:`flats.rules.resource_overlays`). Nothing is
#: taken off the lot, and nothing failed: a cost and a wait to price, so a
#: closer look, never GREEN (FOLLOWUPS 42(b)/(c), 2026-10-05).
CLOSER_LOOK_RESOURCE = "CLOSER_LOOK_RESOURCE"
#: Steep ground on the coarse 10 m elevation map alone kept the pod off this
#: lot, and the lot was screened as though it were not there
#: (:attr:`LotFacts.steep_unconfirmed`): a 10 m cell is wider than what it
#: would take off, and the coarse map never makes a lot RED on its own
#: (``coarse_red_is_closer_look``). Steph 2026-10-07: "yellow with flag. 7
#: severity" -- the 1 m lidar, or a survey, settles it.
CLOSER_LOOK_STEEP_COARSE = "CLOSER_LOOK_STEEP_COARSE"
#: The code makes the front doors face the street, the pod does not fit with
#: its door face toward one, and it fits turned sideways, its doors to a side
#: yard (:attr:`LotFacts.entrance_side_fit`). Steph 2026-11-10 (rulings.yaml
#: ``2026-11-10-side-door-fit-yellow``): YELLOW, "needs a street-facing end
#: door (design change)" -- never GREEN, not RED on this ground alone. Since
#: Steph 2026-12-27 (``2026-12-27-street-end-front-door``) the design has that
#: door: held only where the place's text is not met by it
#: (:mod:`flats.rules.end_door`) or no plan with it was found to pass.
CLOSER_LOOK_ENTRANCE_SIDE = "CLOSER_LOOK_ENTRANCE_SIDE"
#: The building stands end-on to the street with its front door on the street
#: end (:attr:`LotFacts.end_door`), where the place's text takes one front door
#: on the building: a note of the design the plan rests on (Steph 2026-12-27).
#: The colour does not move. The windows a place asks of that wall are the
#: window check's (FOLLOWUPS 187).
END_DOOR = "END_DOOR"
#: The place's list of design features is met only with grids in the windows that
#: face a street (``flats/config/street_features.yaml``; Steph 2026-12-30): a note
#: of the building to order. The colour does not move.
WINDOW_GRIDS = "WINDOW_GRIDS"
#: The lot lies in more than one zoning district and its plan stands on
#: another's ground, where the city's code has no rule that puts the whole lot
#: in one (:func:`flats.ingest.quadfit.split_zone_checked`, FOLLOWUPS 76(b)).
#: Steph 2026-10-14: "first check if the city has a rule on this. If no, I
#: would say yellow." The standards were read from the one district the lot
#: screens under.
CLOSER_LOOK_SPLIT_ZONE = "CLOSER_LOOK_SPLIT_ZONE"
#: The lot was answered inside (or outside) a traced district on the share of
#: it the district holds, and its plan stands on the piece across the line
#: (:func:`flats.ingest.quadfit.drawn_edge_checked`, FOLLOWUPS 188): read as
#: :data:`CLOSER_LOOK_SPLIT_ZONE` is, ruling 2026-10-14-split-zones.
CLOSER_LOOK_DISTRICT_EDGE = "CLOSER_LOOK_DISTRICT_EDGE"
#: The drawn lane or parking court stands past the lot line by more than the
#: drawing's tolerance (:func:`flats.ingest.quadfit.plan_on_lot_checked`,
#: FOLLOWUPS 201: Portland 1N1E23CB -21200, a through lot whose side-yard
#: overlap put the lane and court 4 ft past the far street line). The plan
#: the fit passed is not one the lot holds: never GREEN on that drawing.
CLOSER_LOOK_PLAN_OFF_LOT = "CLOSER_LOOK_PLAN_OFF_LOT"
#: The drawn building, lane or parking court stands on ground an overlay
#: carve takes off the lot (``carve_wkb``), or nothing fitting was drawn on a
#: lot a carve touches (:func:`flats.ingest.quadfit.plan_on_carve_checked`).
#: The fit keeps the building inside the envelope less the carve, but the
#: lane and court it draws into a side setback (``side_yard_lane_overlap_ft``,
#: ``side_yard_court_overlap_ft``) were measured against no carve. Never
#: GREEN on that drawing.
CLOSER_LOOK_PLAN_ON_CARVE = "CLOSER_LOOK_PLAN_ON_CARVE"
#: A plan that would be GREEN whose kept drawing is missing, did not fit, or
#: shows no building or no parking court
#: (:func:`flats.ingest.quadfit.plan_drawn_checked`). The court's front yard
#: and building lines, the alley stretch, the turned door, the sight areas,
#: the lot line and the drive are read only on a fitting drawing and pass
#: where there is none: unread is the conservative answer. Never GREEN
#: without a drawing.
CLOSER_LOOK_PLAN_UNDRAWN = "CLOSER_LOOK_PLAN_UNDRAWN"
#: The drawn building stands inside its street yard measured from the
#: rounded property line a street corner's curb return dedicates, or the
#: drawn lane or court on that dedicated corner, or nothing fitting was
#: drawn on such a corner lot (Milwaukie 19.708.1.D.3, PWS 5.0051;
#: :func:`flats.ingest.quadfit.corner_radius_checked`). Never GREEN on that
#: drawing.
CLOSER_LOOK_CORNER_RADIUS = "CLOSER_LOOK_CORNER_RADIUS"
#: The drawn building (or, with no fitting drawing, the lot) stands inside
#: the drainage districts' 100 ft levee review area along the Columbia
#: River and Columbia Slough levees (:func:`flats.ingest.quadfit.levee_review_checked`),
#: where the district must review development and its rules were not read.
#: A closer look, never RED (Steph 2026-11-28, rulings.yaml
#: 2026-11-28-levee-review-zone-yellow).
CLOSER_LOOK_LEVEE_REVIEW = "CLOSER_LOOK_LEVEE_REVIEW"
#: The lot lies in a city but keeps the county's zoning after annexation (a
#: ``zone: map`` pocket: Beaverton's WAcnty, Oregon City's County,
#: Hillsboro's CO), and was measured under the county's district
#: (:func:`flats.ingest.quadfit.pocket_city_code_checked`). Which of the
#: city's own development rules replace the county's on such land is not
#: read (Beaverton BDC 10.40.1 says Chapters 30-80 supersede), so the lot
#: is never GREEN on the county's numbers alone (pockets-measure,
#: 2026-11-30).
CLOSER_LOOK_POCKET_CITY_CODE = "CLOSER_LOOK_POCKET_CITY_CODE"
#: The drawn building, lane or court stands inside a buffer a code owes the
#: neighbour's USE along a non-street lot line, or one it may owe where the
#: neighbour was not read (:func:`flats.geom.lot_line_buffer.checked`;
#: Gresham 9.0111(A), FOLLOWUPS 222). Never GREEN on that drawing.
CLOSER_LOOK_LOT_LINE_BUFFER = "CLOSER_LOOK_LOT_LINE_BUFFER"
#: The drawn building stands nearer an alley's centreline than the code
#: allows beside an alley under 20 ft wide, or the alley's width was not
#: measured (:func:`flats.geom.plan_clearances.alley_centreline_checked`;
#: Hillsboro 12.50.130 J.1). Never GREEN on that drawing.
CLOSER_LOOK_ALLEY_CENTRELINE = "CLOSER_LOOK_ALLEY_CENTRELINE"
#: No clear strip of the code's walkway width stands before a wall that may
#: carry the doors, on the lot and off the drawn lane and court
#: (:func:`flats.geom.plan_clearances.entrance_walkway_checked`; Beaverton
#: 60.05.20.7.A). Never GREEN on that drawing.
CLOSER_LOOK_ENTRANCE_WALKWAY = "CLOSER_LOOK_ENTRANCE_WALKWAY"
#: A street centreline that is no alley or private drive runs through the
#: lot within reach of the drawn building, lane or court
#: (:func:`flats.ingest.quadfit.street_through_checked`, rel11 move read G2:
#: Clackamas 21E11AB01100, WALTER through the lot 25.8 ft from the court).
#: The plan may stand on road land the lot does not own: never GREEN on it.
CLOSER_LOOK_STREET_THROUGH_LOT = "CLOSER_LOOK_STREET_THROUGH_LOT"
#: The lot's code takes a right-of-way dedication on its street lines at
#: building permit, to widths no stored text prints
#: (:data:`flats.geom.dedication.WIDTHS_UNREAD`; Wilsonville 4.177(.02)C.1
#: and the TSP's drawn street sections). The strip is unknown: never GREEN.
CLOSER_LOOK_ROW_WIDTH_UNREAD = "CLOSER_LOOK_ROW_WIDTH_UNREAD"
#: The plan misses at the widest right-of-way the code prints for a street
#: class as a range and fits at the narrowest (``flats/config/
#: road_ranges.yaml``; :func:`flats.ingest.quadfit.road_range_checked`;
#: coordinator call 2026-12-04, rulings.yaml 2026-12-04-road-width-range).
#: Which width the street takes is the engineer's call: never GREEN, never
#: RED on the range alone.
CLOSER_LOOK_ROW_WIDTH_RANGE = "CLOSER_LOOK_ROW_WIDTH_RANGE"
#: The plan parks its stalls parallel along the back of the court, like
#: street parking (:func:`flats.ingest.quadfit.parallel_court_checked`;
#: Steph 2026-12-13, rulings.yaml 2026-12-13-parallel-stalls-along-back-wall),
#: in a place whose code states no parallel stall size or aisle the screen
#: has read: never GREEN on it.
CLOSER_LOOK_PARALLEL_UNREAD = "CLOSER_LOOK_PARALLEL_UNREAD"
#: A record below the yellow line: the plan kept parks its stalls parallel
#: along the back of the court, sized to the code's parallel stall and aisle.
PARALLEL_COURT_READ = "PARALLEL_COURT_READ"
#: A record below the yellow line: the plan kept parks its stalls in two
#: facing rows on one aisle behind the building, the screen's last try
#: (:func:`flats.ingest.quadfit.two_rows_checked`, FOLLOWUPS 282).
TWO_ROW_COURT = "TWO_ROW_COURT"
#: Records below the yellow line: the plan kept stands end-on and parks its
#: cars in line along the drive beside it, or side by side across the drive's
#: back end (:mod:`flats.ingest.drive_parking`, FOLLOWUPS 660).
CARS_ALONG_DRIVE = "CARS_ALONG_DRIVE"
CARS_AT_DRIVE_END = "CARS_AT_DRIVE_END"
#: And, where the lot is too narrow for the doors on that side to have steps of
#: their own, those doors open onto one raised walk along the wall.
RAISED_WALK_DRIVE = "RAISED_WALK_DRIVE"
#: Records beside the colour, below the yellow line, for a bound to name the
#: lane a move came from (rel11 move read G1,
#: :func:`flats.ingest.quadfit.marks_checked`): the lot's yard strips were
#: widened by how far its own line bows inside the traced edge (FOLLOWUPS
#: 205, gap-fixes Fix 5), and -- on a GREEN -- the plan drawn on that
#: envelope stands on the lot and its building inside the envelope.
EDGE_SAG_READ = "EDGE_SAG_READ"
#: ... and a street line's half-width was read across the street where the
#: centreline stood on the lot's side of a jog but off the lot (FOLLOWUPS
#: 158, false-reds-194 Fix C).
DEDICATION_JOG_READ = "DEDICATION_JOG_READ"
#: No street meets the lot along as much line as the narrowest driveway the
#: code allows here (:func:`flats.ingest.quadfit.drive_touch_checked`,
#: FOLLOWUPS 201: Portland 1N2E25DA -10200 touches NE San Rafael St along
#: 8 ft, and 33.266.120.D.2 asks 9 ft of a driveway on private property).
#: The drive to the court would cross another lot: never GREEN on it.
CLOSER_LOOK_DRIVE_TOUCH = "CLOSER_LOOK_DRIVE_TOUCH"
#: A court reached straight off the side street or a side alley -- no lane,
#: its aisle runs out of the court's end across the side yard -- whose drawn
#: aisle, run across the lot, meets that street's (or alley's) lot line along
#: less than the narrowest drive the code allows here
#: (:func:`flats.ingest.quadfit.court_end_checked`, FOLLOWUPS 4(e)(iii)):
#: the court as drawn has no way in. Never GREEN on it.
CLOSER_LOOK_COURT_END = "CLOSER_LOOK_COURT_END"
#: A court reached straight off the side street by a drive narrower than its
#: aisle, and no place the drive can meet it was found from which a car gets
#: in and out of every stall (:func:`flats.ingest.quadfit.court_mouth_checked`,
#: FOLLOWUPS 385). Never GREEN on it.
CLOSER_LOOK_COURT_MOUTH = "CLOSER_LOOK_COURT_MOUTH"
#: The drawn parking and drive take more of a deep rear setback than the code
#: lets vehicles (Portland 33.120.220.B.2.a), cut to four stalls and at every
#: other spot too (:mod:`flats.ingest.rear_half`, FOLLOWUPS 562). Never GREEN.
CLOSER_LOOK_REAR_YARD_SHARE = "CLOSER_LOOK_REAR_YARD_SHARE"
#: The stalls stand off the alley they back into, and the ground between cannot
#: be paved the whole width of the row, or paved leaves less open ground than
#: the zone asks (:mod:`flats.ingest.alley_apron`, FOLLOWUPS 579). Never GREEN.
CLOSER_LOOK_ALLEY_APRON = "CLOSER_LOOK_ALLEY_APRON"
#: The parking, with the lane its drive leaves over, takes more of a street
#: frontage than the code lets it (:mod:`flats.ingest.unused_lane`, FOLLOWUPS
#: 562). Never GREEN.
CLOSER_LOOK_FRONTAGE_LANE = "CLOSER_LOOK_FRONTAGE_LANE"
#: A wall with homes' windows stands under 5 ft from a commercial neighbour's
#: line at every plan found (Portland 33.130.215.B.2.c,
#: :mod:`flats.ingest.home_windows`, FOLLOWUPS 562). Never GREEN.
CLOSER_LOOK_WINDOWS_LINE = "CLOSER_LOOK_WINDOWS_LINE"
#: The walk Portland asks from the front doors to the street has no clear
#: ground at any plan found (33.130.240, 33.120.255,
#: :mod:`flats.ingest.front_walk`, FOLLOWUPS 562). Never GREEN.
CLOSER_LOOK_FRONT_WALK = "CLOSER_LOOK_FRONT_WALK"
#: That walk has room only in the drive, which must then be paved in blocks. A
#: note: the colour does not move.
FRONT_WALK_IN_DRIVE = "FRONT_WALK_IN_DRIVE"
#: No drive as wide as the plan's runs from the drawn parking to a street
#: line (a street, an alley or a private road a car may come in from) over
#: the lot, clear of the building: neither the lane run on straight nor any
#: route the lot leaves (:func:`flats.fit.front_drive.reaches_street`,
#: :func:`flats.ingest.quadfit.drive_street_checked`; drive-to-side-line,
#: 2026-12-06). The parking as drawn has no way in. Never GREEN on it. No
#: longer raised since Steph 2026-12-07: the miss is the failing check
#: :data:`DRIVE_NO_STREET_CHECK` (RED); kept so a stored reason still reads.
CLOSER_LOOK_DRIVE_NO_STREET = "CLOSER_LOOK_DRIVE_NO_STREET"
#: A drive could be routed from the street to the drawn parking, and the
#: drawing shows none: its lane runs to a lot line that is no street (or past
#: the lot's corner), its court opens on none, and no drive is drawn
#: (:func:`flats.ingest.quadfit.drive_street_checked`, FOLLOWUPS 355). Nothing
#: charged for the route or measured it as built. Never GREEN on it.
CLOSER_LOOK_DRIVE_UNDRAWN = "CLOSER_LOOK_DRIVE_UNDRAWN"
#: The drawn drive bends on its way to the parking and a car driven over it
#: does not get through, or could not be asked (:mod:`flats.ingest.
#: drive_bends`, FOLLOWUPS 378). Never GREEN on it.
CLOSER_LOOK_DRIVE_BEND = "CLOSER_LOOK_DRIVE_BEND"
#: It bends and the car gets through: a note, the colour unmoved. Never among
#: a lot's reasons: the flag alone carries it.
DRIVE_BENDS = "DRIVE_BENDS"
#: The drawn drive meets its street at a slant where the place's code prints
#: the angle, and no square one was found (:mod:`flats.ingest.drive_angles`,
#: FOLLOWUPS 505). Never GREEN on it.
CLOSER_LOOK_DRIVE_ANGLE = "CLOSER_LOOK_DRIVE_ANGLE"
#: A piece of the plan as drawn stands on ground too steep to build or park on,
#: or an overlay's, and no other spot was found (:mod:`flats.ingest.
#: ground_barred`, FOLLOWUPS 518). Never GREEN on it, never RED for it.
CLOSER_LOOK_PLAN_ON_STEEP = "CLOSER_LOOK_PLAN_ON_STEEP"
#: The ground from the street to the parking climbs or falls past a grade the
#: city prints, or its climb is in doubt, and no gentler spot was found
#: (:mod:`flats.ingest.climb`, FOLLOWUPS 518). Never GREEN on it, never RED.
CLOSER_LOOK_STREET_CLIMB = "CLOSER_LOOK_STREET_CLIMB"
#: It is over 30 percent on the lot itself on the kindest way in of every plan tried: RED
#: (Steph 2026-12-24, rulings.yaml ``2026-12-24-street-to-parking-climb``).
STREET_CLIMB_CHECK = "street_climb_pct"
#: It is 15 to 30 percent, or the way in crosses a bank: the colour
#: unmoved, never among the reasons.
STREET_CLIMB_NOTED = "STREET_CLIMB_NOTED"
#: The plan's ground clears its limit by less than the ground map's own error
#: (:mod:`flats.ingest.ground_close`, FOLLOWUPS 518): confirm by survey. The
#: colour unmoved, never among the reasons.
GROUND_CLOSE_NOTED = "GROUND_CLOSE_NOTED"
#: The parking stands on ground steeper than the place lets a finished parking
#: area be (:mod:`flats.ingest.court_grade`, FOLLOWUPS 667). Under 4 ft of cut
#: or fill meets the limit: a note, the colour unmoved, never among the reasons.
PARKING_GRADE_NOTED = "PARKING_GRADE_NOTED"
#: 4 ft or more, or the ground not read: never GREEN on it, never RED.
CLOSER_LOOK_PARKING_GRADE = "CLOSER_LOOK_PARKING_GRADE"
#: A note, not a hold: a GREEN's drive or parking court stands under a
#: high-voltage line that is not Bonneville Power's (Steph 2026-12-24;
#: :mod:`flats.ingest.clear_of_utility`).
POWER_OVER_PAVING_NOTED = "POWER_OVER_PAVING_NOTED"
#: A note, not a hold: a GREEN's drive or parking court crosses an easement its
#: city draws from a recorded paper, of a kind paving may cross (FOLLOWUPS 646;
#: :mod:`flats.ingest.clear_of_utility`).
RECORDED_EASEMENT_NOTED = "RECORDED_EASEMENT_NOTED"
#: A note, not a hold: no water, storm or sewer pipe map measured a GREEN's
#: building -- none is held for its place, or the lot is past its edge
#: (FOLLOWUPS 533; :func:`flats.ingest.clear_of_utility.unmapped`).
PIPE_MAP_NOT_HELD = "PIPE_MAP_NOT_HELD"
#: A note, not a hold: the drive stands in a side yard its code says nothing
#: about, at a distance off the line a ruling allows (Steph 2026-12-27,
#: FOLLOWUPS 351; :mod:`flats.ingest.silent_drive`).
DRIVE_IN_SIDE_YARD = "DRIVE_IN_SIDE_YARD"
#: The fit holds the parking court only as an L -- the court behind the
#: building narrower than the building and its lane, against the lane's
#: outer edge (:attr:`flats.fit.rectangle.Fit.court_across_ft`, FOLLOWUPS
#: 4(a)) -- and the plan kept shows no such court drawn
#: (:func:`flats.ingest.quadfit.l_court_checked`): nothing showed where the
#: L stands, so nothing measured it. Never GREEN on it.
CLOSER_LOOK_L_COURT_UNDRAWN = "CLOSER_LOOK_L_COURT_UNDRAWN"
#: The drive lane clears the smaller of a code's two floors on its gap to a
#: lot line but not the larger, and the site fact that picks one is not held
#: (:func:`flats.ingest.quadfit.driveway_lot_line_checked`: Beaverton S12, 3
#: or 6 ft by the EDM's sidewalk type). Never GREEN on the smaller figure.
CLOSER_LOOK_DRIVEWAY_SIDEWALK = "CLOSER_LOOK_DRIVEWAY_SIDEWALK"
#: The drive lane misses even the smaller floor where the code offers a way
#: out the screen cannot weigh (Gladstone PWDS 5.0070(D)(5), "unless a shared
#: driveway is installed"): a closer look, never a fail.
CLOSER_LOOK_DRIVEWAY_LOT_LINE = "CLOSER_LOOK_DRIVEWAY_LOT_LINE"
#: The drive lane misses even the smaller floor, with the plan slid as far
#: from the line as the building and court allow: the standard fails.
DRIVEWAY_LOT_LINE = "DRIVEWAY_LOT_LINE"
#: No drive as wide as the plan's lane runs from the drawn parking to a street,
#: alley or private road line over the lot, clear of the building, with the
#: building placed as the fit placed it (:func:`flats.fit.front_drive.
#: reaches_street`, :func:`flats.ingest.quadfit.drive_street_checked`): the
#: parking has no way in, and the lot fails. Steph 2026-12-07 (rulings.yaml
#: ``2026-12-07-no-drive-as-placed-red``) made the 2026-12-06 hold
#: (:data:`CLOSER_LOOK_DRIVE_NO_STREET`) this failing check.
DRIVE_NO_STREET_CHECK = "DRIVE_NO_STREET"
#: Where the planted strip is designed into the plan (Steph 2026-12-05,
#: ``parking_lot_line_buffer_binds``; Washington County CDC 407-6.4 "along any
#: parking lot boundary, including access roads"), the kept plan's drawn
#: court, its lane and the drive to the street stand less than the strip's
#: width off a lot line that is not a street, by more than the fit's
#: tolerance, and no drive routed over the lot keeps it
#: (:func:`flats.ingest.quadfit.strip_drive_checked`, drive-strip-firsttry
#: 2026-12-12): the strip stops the plan fitting, and the rule fails.
DRIVE_STRIP_CHECK = "DRIVE_STRIP"
#: The same, short of the strip by no more than the fit's tolerance, or not
#: measured (no lot lines or no court drawn to measure): a closer look, never
#: GREEN on it.
CLOSER_LOOK_DRIVE_STRIP = "CLOSER_LOOK_DRIVE_STRIP"
#: The same, short by no more than the fit's tolerance with nothing else
#: leaning on that half foot: a note on a plan that keeps its colour
#: (PARKING-STRIP-TIGHT; Steph, rulings.yaml ``2026-09-25-tight-fit-green``:
#: within half a foot either way is GREEN with a flag; lost-green-fix
#: 2026-12-17). Never among a lot's reasons: the flag alone carries it.
DRIVE_STRIP_TIGHT = "DRIVE_STRIP_TIGHT"
#: Canby: a corner lot whose two street sides are of equal length (within
#: :data:`flats.geom.corner.EQUAL_LINE_FT`), where "the City Planner may
#: designate the lot front" (16.04.320, ``or/clackamas/canby/16.04/16.04.320.txt#L5``)
#: and the screen took the front that fits, as an owner's choice. The
#: planner's pick is a judgement, so the lot keeps its colour with a note
#: (CORNER-FRONT-PLANNER; coordinator call, rulings.yaml
#: ``2026-12-18-canby-equal-corner-planner-flag``, on Steph's
#: ``2026-10-15-clear-objective-green-flag``). Never among a lot's reasons.
CORNER_TIE_PLANNER = "CORNER_TIE_PLANNER"
#: Gateway (PCC 33.526.340.C.1), East Corridor (33.521.290.C.1) or Hollywood
#: (33.536.300.C): a drawn vehicle area stands between the building and the
#: lot's only street, in front or past the building's side (Steph 2026-12-05,
#: rulings.yaml ``2026-12-05-gateway-side-drive-is-between``; East Corridor and
#: Hollywood the same, Steph 2026-12-06), on a lot with no alley and no
#: private road, so no placement clears it: the standard fails
#: (:func:`flats.geom.pdx_plan_parking.barred`,
#: :func:`flats.geom.pdx_plan_rules.barred`).
PDX_PLAN_VEHICLE_AREA = "PDX_PLAN_VEHICLE_AREA"
#: The pod is taken here only through a review whose decider may add
#: conditions, or whose criteria weigh judgement words beside the measurable
#: standards (:func:`review_with_conditions`). Steph 2026-10-14: "If it's
#: otherwise clear and measurable, but there is a 'may add conditions',
#: yellow." Never RED, never GREEN.
CLOSER_LOOK_REVIEW_CONDITIONS = "CLOSER_LOOK_REVIEW_CONDITIONS"
#: The pod's path here is a conditional use, a review decided on judgement
#: words, or a review that may add conditions -- and ORS 197A.400 reaches the
#: lot: a city may apply only clear and objective standards to housing inside
#: an urban growth boundary (East Park v. Salem, LUBA 2022). Steph 2026-10-15
#: (FOLLOWUPS 85): GREEN WITH A FLAG, below the yellow line -- the lot is
#: judged on its measured standards alone; the city may refuse at first and an
#: appeal may be needed (:func:`clear_objective_reaches`, CLEAR-OBJECTIVE).
CLEAR_OBJECTIVE = "CLEAR_OBJECTIVE"
#: The ground falls across the drawn drive more steeply than the code lets
#: the drive fall along it. The codes cap the grade ALONG the drive (Beaverton
#: EDM 210.21.G.1 "longitudinal grades"; West Linn "along the centerline"),
#: so this is no miss: a retaining wall or a cut beside the drive is a cost,
#: as piles are (Steph 2026-12-04-pile-ground-green-with-flag) and basements
#: (Steph 2026-11-18, "a DD item that reveals extra cost, not a deal
#: breaker"). A note below the yellow line, DRIVE-CROSS-SLOPE (coordinator
#: call 2026-12-10-drive-cross-slope-green-with-flag).
DRIVE_CROSS_SLOPE = "DRIVE_CROSS_SLOPE"
#: The approvals ORS 197A.400 reduces to the clear and objective standards
#: where it reaches: a conditional use, and a review of a permitted use
#: decided on judgement words (Canby's Type III site and design review). Not
#: the variance or adjustment of a missed standard -- a measured miss stays
#: RED -- nor a planned development, a county review use or a state-law path,
#: each of which is its own procedure with its own standards.
CLEAR_OBJECTIVE_RELIEF: frozenset[str] = frozenset({"conditional_use", "judgement_review"})
#: The lot lies in Bethany's Area of Special Concern 1, whose development
#: must follow the 1994 Central Bethany Planned Development's conditions of
#: approval, which are not held. Steph 2026-10-30: GREEN WITH A FLAG, below
#: the yellow line (BETHANY-ASC1-PD-CONDITIONS, FOLLOWUPS 130).
BETHANY_ASC1_PD = "BETHANY_ASC1_PD"
#: The lot is Raleigh Hills - Garden Home's Area of Special Concern U, whose
#: 1974 Case #74-96C conditions continue and are not held. Steph 2026-10-31:
#: "Yellow with flag" -- the plan-rule hold keeps it YELLOW and this record
#: says why (RALEIGH-HILLS-ASC-U-CASE-74-96C, FOLLOWUPS 136).
RALEIGH_HILLS_ASC_U = "RALEIGH_HILLS_ASC_U"
#: The lot has frontage on a South Hillsboro Active Use Street as Figure
#: 12.65.930-A draws it, and the figure only illustrates the streets' type
#: and location (12.65.030.B.2). Steph 2026-11-04: trace the sketch, GREEN
#: WITH A FLAG, below the yellow line (HILLSBORO-ACTIVE-USE-MAP-ILLUSTRATIVE,
#: FOLLOWUPS 147).
ACTIVE_USE_ILLUSTRATIVE = "ACTIVE_USE_ILLUSTRATIVE"
#: South Hillsboro's Center Core Areas are traced off the same illustrative
#: figure (Steph 2026-11-04, rulings.yaml
#: 2026-11-04-south-hillsboro-centre-cores-traced): every lot whose
#: standards turn on the traced core carries the flag, inside, outside or
#: cut, and keeps its colour (FOLLOWUPS 147).
CENTER_CORE_ILLUSTRATIVE = "CENTER_CORE_ILLUSTRATIVE"
#: The lot lies in Happy Valley's Pleasant Valley Neighborhood Center or
#: Carver Riverfront Center overlay (HVMC 16.36, 16.37), or its line cuts
#: the lot: development there needs a master plan (16.65) or, in Carver under
#: five acres, a showing of 16.37.040's alignments, none of it measured here.
#: Steph 2026-11-30: "Green with a warning" -- GREEN WITH A FLAG, below the
#: yellow line (HAPPY-VALLEY-CENTER-PLAN, FOLLOWUPS 232); a lot any other
#: hold keeps off GREEN keeps its colour.
HAPPY_VALLEY_CENTER_PLAN = "HAPPY_VALLEY_CENTER_PLAN"
#: Site facts a traced area answers whose only rule here is a record below
#: the yellow line: the fact holding raises the flag and moves no colour.
AREA_FLAGS: dict[str, tuple[str, str]] = {
    "bethany_asc_1": ("BETHANY-ASC1-PD-CONDITIONS", BETHANY_ASC1_PD),
    "happy_valley_center_overlay": ("HAPPY-VALLEY-CENTER-PLAN", HAPPY_VALLEY_CENTER_PLAN),
    "raleigh_hills_asc_u": ("RALEIGH-HILLS-ASC-U-CASE-74-96C", RALEIGH_HILLS_ASC_U),
    "hillsboro_active_use_street": ("HILLSBORO-ACTIVE-USE-MAP-ILLUSTRATIVE", ACTIVE_USE_ILLUSTRATIVE),
}
#: The lot may lie inside a Gresham large lot subdivision (GDC 4.0137, an
#: option in LDR-5 and LDR-7 only), whose lots take 7.5 ft interior side,
#: 15 ft street side wall and 25 ft rear (no alley) yards (#L16-L22) and are
#: at least 8,000 sq ft (#L10). No map shows which subdivisions took the
#: option. Steph 2026-12-09: "Green + a flag", as Bethany ASC 1 -- the lot is
#: screened on the zone's ordinary yards and carries the record below the
#: yellow line (GRESHAM-LARGE-LOT-SUBDIVISION; rulings.yaml
#: 2026-12-09-gresham-large-lot-subdivision-green-flag).
GRESHAM_LARGE_LOT = "GRESHAM_LARGE_LOT"
#: Gladstone C-2, C-3 and MR send a quadplex through design review
#: (17.80.021(1) exempts middle housing only, which 17.06.149 limits to R-5
#: and R-7.2), and design review brings in 17.44 (17.44.010). 17.44.022's
#: standards, flat-roof ban included (17.44.siting-design.txt#L287-L289),
#: reach "New multifamily buildings" (#L245); "multifamily" is undefined and
#: is read as multi-household, five or more (17.06.definitions.txt#L299-L304;
#: the quadplex is its own type, #L333-L336). A judgement on an undefined
#: term, so GREEN + a flag (Steph 2026-10-15; rulings.yaml
#: 2026-12-18-gladstone-multifamily-five-plus, a coordinator call).
GLADSTONE_MULTIFAMILY_ROOF = "GLADSTONE_MULTIFAMILY_ROOF"
#: Zones whose lots may sit inside a recorded subdivision of a kind no map
#: shows, flagged below the yellow line on every lot of at least the
#: subdivision's smallest size: (jurisdiction, zone) -> (flag code, reason,
#: smallest lot sq ft, citation). Moves no colour.
ZONE_FLAGS: dict[tuple[str, str], tuple[str, str, float, str]] = {
    **{
        ("or/multnomah/gresham", zone): (
            "GRESHAM-LARGE-LOT-SUBDIVISION",
            GRESHAM_LARGE_LOT,
            8000.0,
            "or/multnomah/gresham/4/4.0137.txt#L1,L10,L12-L24",
        )
        for zone in ("LDR-5", "LDR-7")
    },
    # Every lot: the doubt is the word, not the lot's size.
    **{
        ("or/clackamas/gladstone", zone): (
            "GLADSTONE-MULTIFAMILY-FLAT-ROOF",
            GLADSTONE_MULTIFAMILY_ROOF,
            0.0,
            "or/clackamas/gladstone/17.44.siting-design.txt#L241-L245,L287-L289",
        )
        for zone in ("C2", "C3", "MR")
    },
}
#: Site facts a traced illustrative boundary answers, flagged on every lot
#: whose zone's standards turn on them -- answered either way or cut -- as a
#: record below the yellow line: the boundary itself is the doubt, not the
#: side of it a lot falls on.
LEVER_FLAGS: dict[str, tuple[str, str]] = {
    "hillsboro_center_core": ("HILLSBORO-CENTER-CORE-ILLUSTRATIVE", CENTER_CORE_ILLUSTRATIVE),
}
#: Site facts a traced area answers that send every application through a
#: review deciding on more than measured standards, each with its citation:
#: GREEN with CLEAR-OBJECTIVE where ORS 197A.400 reaches the lot, else a
#: closer look with REVIEW-CONDITIONS (Steph 2026-10-14, 2026-10-15).
AREA_REVIEWS: dict[str, str] = {
    "beaverton_significant_grove": (
        "BDC 60.60.15.2.C: in a Significant Grove a project preserves 25 "
        "percent of the surveyed trees' DBH (15 percent in a Multiple Use "
        "zone) or goes to a Tree Plan Three public hearing; removing grove "
        "trees is a Tree Plan application judged on criteria (BDC 40.90.15)"
    ),
    "bethany_asc_1a": (
        "Bethany Community Plan, Area of Special Concern 1A design element 2: "
        "every development application through the Type III procedure"
    ),
    "bethany_asc_3": (
        "Bethany Community Plan, Springville area design element 1, Area of "
        "Special Concern 3 (Dogwood Park and Wildwood): development of "
        "additional housing reviews the established character and mitigates "
        "its impact through the development review process"
    ),
    "washington_plan_review": (
        "Bull Mountain Community Plan, Area of Special Concern 8: development "
        "planned and reviewed under the master planning - planned development "
        "provisions; Raleigh Hills - Garden Home Community Plan, Area of "
        "Special Concern L, the R-25+ site: Type III review; Metzger - "
        "Progress ASCs 2, 3 and 9 (Type III) and 18 (an overall master plan "
        "first); East Hillsboro ASC 3 (a site plan with the abutting lots); "
        "Sherwood ASC 2 (design in light of the Tonquin - Elsner arterial); "
        "the master planning - planned development ASCs of Sunset West (2, 3, "
        "7) and Cedar Hills - Cedar Mill (2, 7, 8); or each plan's general "
        "design element on a lot fronting an arterial or collector: shared "
        "or consolidated access required with the development permit"
    ),
    "wilsonville_iamp_overlay": (
        "WDC 4.133 Wilsonville Road IAMP Overlay Zone: access to a public "
        "street is a Class II decision after joint City and ODOT review "
        "against the IAMP Access Management Plan (4.133.04(.04)), and a "
        "Traffic Impact Analysis is judged on the least negative impact and "
        "the most efficient use of land practicable, after which the City may "
        "deny, approve, or approve with conditions (4.133.05(.01) C, E, F)"
    ),
}


def area_review(config: Configuration | None, lot: LotFacts | None = None) -> str | None:
    """The first traced-area review (:data:`AREA_REVIEWS`) this lot holds,
    or that the area's line cuts through (:attr:`LotFacts.drawn_cut`).

    A cut lot is asked the review as if inside (FOLLOWUPS 188): the review
    only adds to what the lot is asked, so the inside reading is the worse of
    the two, and taking it is answering both sides at once. Outside the reach
    of ORS 197A.400 that is a closer look; inside it the lot keeps its colour
    with CLEAR-OBJECTIVE, as a lot wholly inside does.
    """
    if config is None:
        return None
    cut = lot.drawn_cut if lot is not None else ()
    return next(
        (n for n in sorted(AREA_REVIEWS) if n in config.conditions or n in cut), None
    )


#: The code requires one driveway approach for every N dwelling units and the
#: pod's plan draws one drive (Oregon City 16.12.035.F, a requirement: Steph
#: 2026-09-30). Nothing here holds a second approach's geometry -- its width,
#: spacing, offset from the lot line and count per frontage are FOLLOWUPS 25
#: -- so the lot is a closer look, never GREEN, and never a miss.
CLOSER_LOOK_SECOND_APPROACH = "CLOSER_LOOK_SECOND_APPROACH"
#: A pitched roof is the rule and a flat one is allowed only with a cornice of
#: a printed height (Tigard 18.280.040.J: 12 inches), and the pod's roof is
#: flat with no cornice in its catalog. Steph 2026-11-10 (rulings.yaml
#: ``2026-11-10-tigard-cornice-yellow``): YELLOW with flag ROOF-CORNICE, a
#: design detail to confirm -- never GREEN, not RED on this alone.
CLOSER_LOOK_ROOF_CORNICE = "CLOSER_LOOK_ROOF_CORNICE"
#: A MINIMUM building height the pod meets on its overall figure but not on
#: its structure alone. Steph 2026-11-12 (rulings.yaml
#: ``2026-11-12-height-measured-per-city``): "Different cities measure height
#: differently. Our 8' walls will be secured to the slab and flooring will
#: start on the slab" -- 18 ft 4 in of structure, then a slab rise, roofing
#: and any parapet nobody has stated, measured from whichever grade to
#: whichever top the city's own definition names. A 20 ft floor (Tualatin
#: MUC, Tigard MU-CBD, Washington County TO:BUS, Clackamas SCMU) is not shown
#: met by a building about 19 ft tall without a parapet: YELLOW with flag
#: HEIGHT-AS-MEASURED, a design fact to confirm -- never GREEN, never RED on
#: this alone (the same route as ROOF-CORNICE).
#: Since the same day's 2026-11-12-pod-height-19ft-1in-no-parapet, a design
#: that states its measured height (pod80x25@3: 19 ft 1 in) is tested on it
#: directly and those 20 ft floors are misses; this hold reaches only a
#: design that states no measured height.
CLOSER_LOOK_HEIGHT_AS_MEASURED = "CLOSER_LOOK_HEIGHT_AS_MEASURED"
#: A pitched roof is the rule for a low building and a flat one is allowed only
#: as a roof garden or other outdoor space (or under mechanical equipment):
#: Clackamas ZDO 1005.03(F)(4), one or two stories. The pod's roof is flat and
#: its catalog shows no roof garden. Steph 2026-11-11 (rulings.yaml
#: ``2026-11-11-clackamas-pitched-roof-yellow``): YELLOW with flag ROOF-GARDEN,
#: a design change to confirm -- never GREEN, not RED on this alone.
CLOSER_LOOK_ROOF_GARDEN = "CLOSER_LOOK_ROOF_GARDEN"
#: The code's word "street" includes an alley (Milwaukie MMC 19.201, Street:
#: "includes the terms 'road,' 'highway,' 'lane,' 'place,' 'avenue,'
#: 'alley'"), and Steph ruled it read literally (2026-11-28, rulings.yaml
#: 2026-11-28-milwaukie-street-includes-alley): a lot on an alley may be a
#: through lot or have a street side yard, and a court between the building
#: and the alley may be parking "directly between the facade ... and an
#: abutting street right-of-way" (19.505.3.D.4.a). The screen reads the alley
#: as an alley, so a lot that abuts one is held YELLOW with ALLEY-AS-STREET
#: (``alley_read_as_street``), never GREEN and never RED on this alone.
CLOSER_LOOK_ALLEY_STREET = "CLOSER_LOOK_ALLEY_STREET"
#: The plan fits at the quadplex table's setbacks but misses at the stricter
#: single-house figures the code may also owe (Troutdale TDC 8.120.B.1.a.ii:
#: a quadplex meets "All other clear and objective development standards that
#: apply to detached single-family dwellings in the same zone (including ...
#: minimum and maximum setbacks ...)"). Steph 2026-11-30, rulings.yaml
#: 2026-11-30-troutdale-single-house-setbacks-yellow, the 2026-11-05 Troutdale
#: parking precedent: YELLOW with SINGLE-HOUSE-SETBACKS, never GREEN and never
#: RED on this alone. Set by the bridge's second screen
#: (:func:`flats.ingest.quadfit.single_house_checked`).
CLOSER_LOOK_SINGLE_HOUSE_SETBACKS = "CLOSER_LOOK_SINGLE_HOUSE_SETBACKS"
#: The code sets the front yard from the existing front yards of the
#: neighbouring lots on the block front (Wilsonville WC 4.182), which nothing
#: here measures. Steph 2026-11-30, rulings.yaml
#: 2026-11-30-wilsonville-front-yard-averaging-flag: GREEN with a warning --
#: FRONT-YARD-AVERAGING, below the yellow line; the colour is not moved.
FRONT_YARD_AVERAGING = "FRONT_YARD_AVERAGING"
#: The city's open space set-aside reaches the split plat (Wilsonville WC
#: 4.113(.01)C, 25 percent of a Tentative Plat's Gross Development Area) and a
#: state middle housing override holds it off (``open_space_set_aside_overridden``;
#: coordinator call 2026-12-11-wilsonville-split-plat-open-space-override,
#: pending Steph): OPEN-SPACE-SET-ASIDE, below the yellow line; the colour is
#: not moved.
OPEN_SPACE_SET_ASIDE = "OPEN_SPACE_SET_ASIDE"
#: The code requires a planned development permit before any building permit
#: (``planned_development_required``; Wilsonville WC 4.140(.05)A, parcels over
#: two acres), whose review and open space nothing here measures. Held out of
#: GREEN, never RED (FOLLOWUPS 260).
CLOSER_LOOK_PLANNED_DEVELOPMENT = "CLOSER_LOOK_PLANNED_DEVELOPMENT"
#: The code asks a gap between the pod's new driveway and a driveway on a
#: neighbouring property (Portland TRN-10.40's 5 ft of straight curb, and the
#: other places in flats/config/neighbour_driveways.yaml). The neighbours'
#: driveways are not mapped. Steph 2026-12-10, rulings.yaml
#: 2026-12-10-neighbour-driveway-gap-flag: GREEN with a flag --
#: NEIGHBOUR-DRIVEWAY-GAP, below the yellow line; the colour is not moved.
NEIGHBOUR_DRIVEWAY_GAP = "NEIGHBOUR_DRIVEWAY_GAP"
SIDE_YARD_PARKING_SILENT = (
    "The code neither allows nor forbids parking in the side yard; "
    "see rulings.yaml 2026-11-05-side-yard-parking-silent-codes."
)
#: Driveway approaches the drawn plan holds: one shared drive to the court.
PLAN_APPROACHES = 1
#: The street face must show a count of roof design elements from the code's
#: menu (Tualatin TDC 73A.030(1)(b): three of 73A.040's six), and half the
#: menu needs a pitched roof. A flat roof reaches the count only with add-ons
#: (eaves, overhangs, roof planes at different heights) the pod's catalog does
#: not show. A flat roof allowed with a design add-on is YELLOW with a flag
#: (rulings.yaml ``2026-11-10-tigard-cornice-yellow``, and the Clackamas
#: roof-garden ruling of 2026-11-11): flag ROOF-ELEMENTS, never GREEN, not RED
#: on this alone.
CLOSER_LOOK_ROOF_ELEMENTS = "CLOSER_LOOK_ROOF_ELEMENTS"

#: The code binds the building to the architectural styles of a design book
#: the corpus does not hold (Wilsonville's Villebois Architectural Pattern
#: Book, WC 4.125(.23)(C)), so whether a style allows the pod's flat roof is
#: unread. Unread is the conservative answer: YELLOW with
#: ROOF-STYLE-BOOK-UNREAD until the book is read, never GREEN.
CLOSER_LOOK_ROOF_BOOK = "CLOSER_LOOK_ROOF_BOOK"
#: The plan's fit, missed on the ground left once the steep ground is taken
#: off and met without that (:attr:`LotFacts.steep_blocks`): the slope
#: eliminates the lot, not the pod's placement (Steph 2026-10-04). The fit
#: check under this name.
STEEP_GROUND = "steep_ground"
#: The fall across the drawn building and court, percent (FOLLOWUPS 38).
SITE_GRADE_CHECK = "site_grade_pct"
#: Where Steph's slope ruling is the standard, not a code.
SLOPE_RULING = "Steph 2026-10-04 slope ruling (flats/config/slope.yaml)"
#: The fit was searched at the building's width alone, and what this zone's
#: parking asks across the lot -- the lane beside the building, or the row of
#: stalls behind it -- is wider. Whatever depth that search found is not
#: evidence the pod fits with its cars, and no verdict may rest on it. Our
#: backlog: the caller has to search again at the width `fit_for` asks.
COURT_WIDTH_UNMEASURED = "COURT_WIDTH_UNMEASURED"
#: A line the geometry called a street is one only because a private drive
#: runs near it -- through the lot itself, or across a school, a park or a
#: mobile-home park beyond the fence. No code counts a drive the lot does not
#: abut, and the reading moves the answer both ways: the setback on that line
#: is too big, and the corner, the lane and the side-street driveway it
#: grants are not there. A person has to look at the lot (FOLLOWUPS 4).
STREET_UNCONFIRMED = "STREET_UNCONFIRMED"
#: The lot's only street line is a mapped private road that runs over a
#: neighbour's land or across the lot itself, and the right to use it is
#: taken as existing (Steph 2026-12-05, rulings.yaml
#: ``2026-12-05-private-road-right-assumed``: "Assume the right exists", as
#: lots are taken as legal). A note for the title report, below the yellow
#: line: it holds nothing. The road's surface is not known and is not
#: assumed paved.
ROAD_RIGHT_ASSUMED = "ROAD_RIGHT_ASSUMED"
#: Every street the lot fronts is one where the code spaces a new driveway
#: from other driveways (a collector or arterial; no map holds driveways), or
#: is measured short of the code's distance from a street intersection at
#: every placement (FOLLOWUPS 169, flats/config/driveway_spacing.yaml).
#: YELLOW with a flag, never GREEN and never RED on this ground alone,
#: whether or not a driveway is there today (Steph 2026-11-09, rulings.yaml
#: 2026-11-09-busy-road-driveway-spacing-yellow).
DRIVEWAY_SPACING_BLOCKED = "DRIVEWAY_SPACING_BLOCKED"
#: The code spaces driveways by street class here, and the reading could not
#: show a place on the frontage that clears it: a street class no map reads,
#: intersections not found, or a placement between the two bounds.
DRIVEWAY_SPACING_UNREAD = "DRIVEWAY_SPACING_UNREAD"
#: The drawn plan's drive opens on a state highway, whose driveway spacing is
#: measured from the neighbours' driveways, which no map holds: YELLOW, never
#: RED (:mod:`flats.ingest.state_highway`, FOLLOWUPS 343).
STATE_HIGHWAY_DRIVEWAY = "STATE_HIGHWAY_DRIVEWAY"
#: The drawn plan's drive opens on a street the code does not send it to: not
#: the lot's alley, or not the street of the lowest class. YELLOW, never RED:
#: another plan may open on the right one (:mod:`flats.ingest.busier_street`,
#: FOLLOWUPS 366).
DRIVE_BUSIER_STREET = "DRIVE_BUSIER_STREET"
#: The drawn plan's drive leaves the lot over a line it fronts a street on, but
#: onto another's lot, a strip or an unnamed private lane lying before it, and
#: the lot has another street. YELLOW, never RED
#: (:mod:`flats.ingest.others_ground`, FOLLOWUPS 546).
DRIVE_ON_OTHERS_GROUND = "DRIVE_ON_OTHERS_GROUND"
#: A housing authority owns the lot, built or bare, by the county's owner
#: of record (flats/config/roll_red.yaml, :func:`flats.geom.roll.owner_hold`).
#: YELLOW with a flag: not RED as other public land is, and never GREEN on
#: its own (Steph 2026-11-18, rulings.yaml
#: 2026-11-18-housing-authority-land-yellow).
HOUSING_AUTHORITY_LAND = "HOUSING_AUTHORITY_LAND"
#: Gresham: the lot's only street may be a Minor Access Street, a dead end
#: no more than 250 ft long that "No more than ten residential units can
#: have frontage and/or access to" (A5.501(F)1,
#: or/multnomah/gresham/a5.000.public-facilities.txt#L793-L794), and nothing
#: counts the homes already on it (:func:`flats.geom.minor_access.dead_end_only`).
#: YELLOW until a person counts them (Steph 2026-12-12, rulings.yaml
#: 2026-12-12-gresham-dead-end-ten-homes-yellow); a lot with another street
#: is not held.
MINOR_ACCESS_HOMES_UNCOUNTED = "MINOR_ACCESS_HOMES_UNCOUNTED"
#: A line the geometry called a street line faces a freeway, a freeway or
#: highway ramp, or a street on the far side of a railroad
#: (:func:`flats.ingest.quadfit.limited_reading`). No driveway, no frontage
#: and no fire engine comes off such a way, and where the code does not say
#: whether the line is a street lot line the lot is screened both ways, the
#: worse answer kept, and held YELLOW for a person to look at that side --
#: never GREEN on its own (coordinator's stricter default, 2026-11-19,
#: pending Steph).
STREET_LINE_LIMITED_WAY = "STREET_LINE_LIMITED_WAY"
#: A corner lot whose parking works off one street but not off the other,
#: where a street line carries no class: nothing says the street that works
#: is the quieter one the code sends the driveway to. A closer look, not a
#: miss (Steph 2026-10-09: "yellow, then measure"); ranking the street
#: settles it.
STREET_RANK_UNKNOWN = "STREET_RANK_UNKNOWN"
#: A through lot whose code sends the driveway to the lowest-class street
#: (Tualatin 36.400(1)(b), 75.020(1); Happy Valley 16.44.120.B.4.b.iv and
#: Milwaukie 12.16.040(B)(2) on the reading whose front the owner names)
#: where the street at the lot's REAR is
#: the quieter one, or an end has no class: the court would be entered off
#: the back street, a plan the screen does not draw (its lane comes off the
#: front). A closer look, never GREEN; never RED on this alone (FOLLOWUPS 41).
THROUGH_ACCESS_BACK_STREET = "THROUGH_ACCESS_BACK_STREET"
#: The plan was screened without the planted strip the code keeps between
#: parking and the lot lines (``parking_lot_line_buffer_ft``), because with
#: it the plan misses and without it the plan does not. Whether a townhome
#: project owes the strip is open -- OAR 660-046-0220(2)(e)(E) may hold
#: middle housing to the single-family parking standards, which ask none --
#: so the lot is a question, not a pass and not a miss (Steph 2026-10-04:
#: "Let's have strips be a flag for yellow at this time"). The bridge sets
#: :attr:`LotFacts.strip_waived` (:func:`flats.ingest.quadfit.strip_waived`).
PARKING_STRIP_UNCONFIRMED = "PARKING_STRIP_UNCONFIRMED"
#: The field :data:`PARKING_STRIP_UNCONFIRMED` waives.
STRIP_FIELD = "parking_lot_line_buffer_ft"
#: The plan parks each stall beside its own unit and assigned to it, so the
#: zone's planted strip and planting islands are not owed (Hillsboro
#: 12.50.360.A.2, ``12.50/12.50.360.txt#L9``; Steph 2026-12-06: "Yes, try
#: assigned stalls"). A note below the yellow line: "adjacent" is a
#: coordinator call on the drawn plan (:mod:`flats.geom.assigned_stalls`).
#: The bridge sets :attr:`LotFacts.stalls_assigned`.
PARKING_STALLS_ASSIGNED = "PARKING_STALLS_ASSIGNED"
PARKING_STALLS_ASSIGNED_RULING = "2026-12-06-hillsboro-assigned-stalls"
#: Where Steph ruled the strip designed in (2026-12-05), the plan's sums
#: missed with the strip but its drawn court and lane stand at least the
#: strip's width off every lot line that is not a street: the strip is kept
#: as drawn. A note below the yellow line, the colour unchanged. The bridge
#: sets :attr:`LotFacts.strip_drawn`.
PARKING_STRIP_DRAWN = "PARKING_STRIP_DRAWN"
#: A lot fits the encoded setback but not the stricter single-house reading.
PARKING_SETBACK_DOUBT = "PARKING_SETBACK_DOUBT"
PARKING_SETBACK_DOUBT_RULING = "2026-11-05-troutdale-parking-abutting-setback"
#: The building clears the corner clear-vision area only if the street's curb
#: stands back from the lot line (FOLLOWUPS 161): the code measures the area
#: from a curb or pavement edge the maps do not hold, and the fit is blocked
#: with the curb at the lot line but clear at a generous offset. YELLOW with
#: a flag, "check where the curb is" (rulings.yaml
#: 2026-11-09-curb-position-middle-way).
SIGHT_CORNER_CURB = "SIGHT_CORNER_CURB"
#: The building stands where this city's corner clear-vision area might
#: reach, and the area is not settled here: the size, its basis, or whether
#: it bars a building is unread or unclear, so it was taken at its largest
#: plausible (rulings.yaml 2026-11-09-sight-triangle-corner-check). YELLOW
#: until the city's rule is read; never RED on it.
SIGHT_CORNER_UNSETTLED = "SIGHT_CORNER_UNSETTLED"
#: The drawn building stands inside the clear-vision area this city keeps
#: at the mouth of the drive (FOLLOWUPS 161), at least with the curb at the
#: lot line. The drive's place is not searched, so never RED: YELLOW with a
#: flag.
SIGHT_DRIVEWAY = "SIGHT_DRIVEWAY"
#: A drive is drawn, and the line it comes in from is on no street, alley or
#: private road the maps hold, so the clear-vision area at its mouth was not
#: measured (FOLLOWUPS 373). YELLOW with a flag.
SIGHT_DRIVEWAY_UNREAD = "SIGHT_DRIVEWAY_UNREAD"
#: Portland's driveway clear zone (PBOT TRN-10.40) reaches the drawn
#: building: a note only, the colour unchanged (rulings.yaml
#: 2026-11-09-portland-driveway-clear-zone-note).
SIGHT_DRIVEWAY_NOTE = "SIGHT_DRIVEWAY_NOTE"
#: The drive's clear-vision area misses the building only with the curb where
#: the road's recorded pavement width leaves it, no curb being mapped: a note
#: only, the colour unchanged (:attr:`LotFacts.sight_curb_recorded`;
#: rulings.yaml 2026-12-23-recorded-pavement-sight-coordinator-call).
SIGHT_CURB_RECORDED = "SIGHT_CURB_RECORDED"
#: The building stands clear of every street corner's clear-vision area but
#: where a street meets an alley, and this city's area reaches alley corners
#: (Hillsboro 12.50.260 B.1.a.ii, Oregon City 10.32.040: "street" includes
#: alley; Gresham, Sandy, Canby state an alley figure). Where the alley's
#: paving runs is not mapped, so YELLOW with a flag, never RED.
SIGHT_CORNER_ALLEY = "SIGHT_CORNER_ALLEY"
#: The drawn parking court (where the city's area keeps parked vehicles
#: out) or the drawn drive (where it keeps driveways out: Gresham
#: 9.0200.A.5) reaches the corner clear-vision area at its largest. The
#: court's and drive's place is not searched for this, so YELLOW with a
#: flag, never RED (:attr:`LotFacts.sight_corner_parking`).
SIGHT_CORNER_PARKING = "SIGHT_CORNER_PARKING"
#: The building (or, where the area keeps parked cars or driveways out, the
#: drawn court or drive) stands where the corner clear-vision area might
#: reach, and the code leaves that area's size to the city engineer case by
#: case (Oregon City 10.32.020, Hillsboro DCS 230.5.1 / HCC 12.50.260): so
#: no map or table can settle it. GREEN with a flag below the yellow line
#: (Steph 2026-11-14, rulings.yaml 2026-11-14-oregon-city-engineer-sight-
#: area-green and 2026-11-14-hillsboro-engineer-sight-area-green: "Green"),
#: as for other judgement-only rules. Set only by an ``engineer_set`` rule;
#: every other sight rule (a drive's, another city's) still holds.
SIGHT_CORNER_ENGINEER = "SIGHT_CORNER_ENGINEER"
#: The drawn building stands where the drive's clear-vision area might
#: reach, and the code leaves that area's size to the city engineer case by
#: case (Hillsboro DCS 230.5.1(A), "the design of new streets and
#: driveways"). GREEN with a flag below the yellow line, as for the corner
#: (Steph 2026-12-13, rulings.yaml
#: 2026-12-13-hillsboro-driveway-engineer-sight-green: "match the corner
#: ruling; green with a flag"). Set only by an ``engineer_set`` driveway
#: rule (:attr:`LotFacts.sight_driveway_engineer`); every other drive's
#: area still holds (:data:`SIGHT_DRIVEWAY`).
SIGHT_DRIVEWAY_ENGINEER = "SIGHT_DRIVEWAY_ENGINEER"
SIGHT_RULINGS = {
    SIGHT_CORNER_ALLEY: "2026-11-09-sight-triangle-corner-check",
    SIGHT_CORNER_PARKING: "2026-11-09-sight-triangle-corner-check",
    SIGHT_CORNER_CURB: "2026-11-09-curb-position-middle-way",
    SIGHT_CORNER_UNSETTLED: "2026-11-09-sight-triangle-corner-check",
    SIGHT_CORNER_ENGINEER: "2026-11-14-oregon-city-engineer-sight-area-green",
    SIGHT_DRIVEWAY: "2026-11-09-curb-position-middle-way",
    SIGHT_DRIVEWAY_UNREAD: "2026-11-09-curb-position-middle-way",
    SIGHT_DRIVEWAY_ENGINEER: "2026-12-13-hillsboro-driveway-engineer-sight-green",
    SIGHT_DRIVEWAY_NOTE: "2026-11-09-portland-driveway-clear-zone-note",
    SIGHT_CURB_RECORDED: "2026-12-23-recorded-pavement-sight-coordinator-call",
}
#: The drawn court stands closer to the line opposite the front than the rear
#: yard the code keeps parking out of (:attr:`LotFacts.rear_court_short`).
REAR_COURT_SHORT = "REAR_COURT_SHORT"
#: The drawn court stands between the building and a front lot line -- in the
#: front yard -- and no placement tried keeps it out (:attr:`LotFacts.
#: court_front_yard`; Steph 2026-11-08, no front-yard parking).
COURT_FRONT_YARD = "COURT_FRONT_YARD"
#: The ruling :data:`COURT_FRONT_YARD` reads.
COURT_FRONT_YARD_RULING = "2026-11-08-no-front-yard-parking-silent-codes"
#: Some point of the drawn building's door faces stands further than the
#: code's distance (``vehicle_access_to_entrance_max_ft``; Canby CMC
#: 16.10.070(B)(4), 50 ft) from the drawn lane and court, or nothing was drawn
#: to measure (:attr:`LotFacts.doors_far_from_vehicle`). Held out of GREEN,
#: never RED: where the doors go is the design's (clack-gaps-1204).
VEHICLE_FAR_FROM_DOORS = "VEHICLE_FAR_FROM_DOORS"
#: The code spaces a driveway on a public alley from an intersection
#: (``alley_driveway_intersection_min_ft``; Canby CMC 16.10.070(B)(9)(g),
#: 50 ft), stated on a lot that abuts an alley, and no map holds where an
#: alley meets a street. Held out of GREEN, never RED (clack-gaps-1204).
CLOSER_LOOK_ALLEY_DRIVEWAY = "CLOSER_LOOK_ALLEY_DRIVEWAY"
#: The code caps new townhouses by the density an approved planned
#: development set for the lot (``townhouse_density_plan_unread``; Wilsonville
#: WC 4.140(.10)E), stated on the townhouse plan only, and no map holds the
#: planned developments or their densities. Held out of GREEN, never RED
#: (clack-gaps-1204).
CLOSER_LOOK_PLAN_DENSITY = "CLOSER_LOOK_PLAN_DENSITY"
#: The field whose ``True`` lets the court stand between the building and a
#: public street on the code's own conditions, so :data:`COURT_FRONT_YARD`
#: holds only where they are not shown met (Clackamas ZDO 845.02(D); Steph
#: 2026-11-09, rulings.yaml ``2026-11-09-clackamas-front-parking-follow-zdo``;
#: :func:`flats.ingest.quadfit.front_parking_allowed`).
PARKING_FRONT_SHARE = "parking_front_share_allowed"
#: The drawn court leans on a rear alley that runs only part of the rear line
#: as its aisle, and stands off the covered stretch (:attr:`LotFacts.
#: alley_court_off_stretch`; Steph 2026-09-28, FOLLOWUPS 3(c)).
ALLEY_COURT_OFF_STRETCH = "ALLEY_COURT_OFF_STRETCH"
#: The ruling :data:`ALLEY_COURT_OFF_STRETCH` reads.
ALLEY_COURT_OFF_STRETCH_RULING = "2026-09-28-partial-alley"
#: The drawn court opens a stall off the drive within the code's stall-free
#: throat (:attr:`LotFacts.court_in_drive_throat`; Wilsonville PWS
#: 201.2.23(m), Steph 2026-12-08).
COURT_IN_DRIVE_THROAT = "COURT_IN_DRIVE_THROAT"
#: The ruling :data:`COURT_IN_DRIVE_THROAT` reads.
COURT_IN_DRIVE_THROAT_RULING = "2026-12-08-wilsonville-drive-throat-no-stalls"
#: The court's ground was not cut from the yards: the envelope is s5o's and
#: FLATS could not name them (:attr:`LotFacts.court_ground_unread`;
#: FOLLOWUPS 33(c)).
COURT_GROUND_UNREAD = "COURT_GROUND_UNREAD"
#: Red on the fire hose alone measured from 10 ft out from the curb, and
#: clear measured from the curb itself (FIRE-HOSE-START; FOLLOWUPS 29).
FIRE_HOSE_START = "FIRE_HOSE_START"
#: Every street line of the lot is the same street, bending 45 degrees or
#: more, and the lot's code states no corner test of its own: screened as ONE
#: street's front, not a corner (CORNER-READ-AS-BEND; FOLLOWUPS 63, Steph
#: 2026-10-09: "whichever is more conservative, with a flag"). The flag
#: marks the reading; it never holds a green.
CORNER_READ_AS_BEND = "CORNER_READ_AS_BEND"
#: A bend whose curve clause measured within a degree of its ceiling: the
#: digitising error is that size, so it is read as a bend and the flag names
#: the measured angle and the ceiling (CURVE-ON-THE-LINE; FOLLOWUPS 63).
CURVE_ON_THE_LINE = "CURVE_ON_THE_LINE"
#: A through lot whose code leaves the front to the planning manager
#: (Gresham 3.0100, double frontage lots), screened with each street line a
#: front -- the reading the city's own Rear Lot Line definition gives and
#: most cities write (THROUGH-FRONT-GUESSED; Steph's page check of
#: 2026-10-20, id 297: "This would be a green flag"). The flag marks the
#: guess; it never holds a green.
THROUGH_FRONT_GUESSED = "THROUGH_FRONT_GUESSED"

#: The code caps the building's height by the shade it casts on the lot to
#: the north, and nothing here knows which line faces north or where the
#: roof's peak lands (``solar_shade_limit``; Cornelius 18.160). A WARNING,
#: not a reason: Steph, 2026-10-01, "Green with a warning" -- the lot keeps
#: whatever colour the rest of the screen gives it, and the lot page asks a
#: person to check the shadow before an offer.
SOLAR_SHADE = "solar_shade"

#: Checks computed from a proxy that runs in the lot's favour. Empty since
#: 2026-09-28 (FOLLOWUPS 7(a)): the two it held, open space and landscaping
#: as a share of the lot, were read against the lot less the building alone,
#: and now come off the lot less the building and its pavement
#: (:func:`flats.score.paper.paved`) -- the amount the code asks about. Kept,
#: and kept empty, so the next check that has to lean on a favourable proxy
#: has somewhere to say so; a proxy nobody labels is a false GREEN nobody sees.
OPTIMISTIC_CHECKS: frozenset[str] = frozenset()

#: The quantity a leftover check is stated net of when the design's pavement
#: could not be drawn (:func:`flats.score.paper.paved` returned None). Joins
#: the ``measured_on`` denominators in ``_checks``'s ``unmeasured``, and so
#: reports as ``FACT_UNOBSERVED``: the code names ground nobody measured.
UNPAVED = "parking_pavement"

#: Where the parking stands, for a plan over a cap on it that not every
#: layout was tried against (:attr:`LotFacts.cap_layout_untried`). Joins
#: ``_checks``'s ``unmeasured`` and so reports as ``FACT_UNOBSERVED``.
PARKING_LAYOUT = "parking_layout"
#: The caps on where a plan's parking may stand, not on how much there is.
PARKING_PLACE_CAPS: frozenset[str] = frozenset({
    "parking_frontage_share", "parking_frontage_width", "front_yard_vehicle_share", "side_street_yard_vehicle_share",
})

#: The front doors' orientation, where the fit stands the building turned
#: (its doors more than 45 degrees off every front lot line) and the code's
#: main-entrance standard is unread or unsettled (``entrance_faces_street``
#: absent or ``unclear``, FOLLOWUPS 153). Joins ``_checks``'s ``unmeasured``
#: and so reports as ``FACT_UNOBSERVED``: a turned fit is held out of GREEN,
#: never failed, until someone reads the rule.
ENTRANCE_TURNED = "entrance_faces_street"

#: The street the front doors must face, where the code names one of a
#: lot's several streets (``entrance_faces_street: required_named``: the
#: official address, the busiest street, a mapped access street) and the
#: lot is a corner or through lot, or its streets were never measured
#: (FOLLOWUPS 153 round 2). Joins ``_checks``'s ``unmeasured``: the fit
#: faces a street, but nothing read says it is the one the code names.
ENTRANCE_STREET = "entrance_named_street"

#: The front doors as drawn, where the code makes them face a street
#: (``entrance_faces_street`` ``required`` or ``required_named``,
#: :func:`flats.score.paper.door_limit`): the fit stands the door face
#: along a street the lot abuts, but the building drawn does not hold it
#: toward one -- its doors line up with a street far across the lot while
#: its end sits on the near one (rel4 move-read finding 2, Hillsboro
#: 1N227DD17200; :func:`flats.ingest.quadfit.drawn_door_turned`). Joins
#: ``_checks``'s ``unmeasured``, so it reports as ``FACT_UNOBSERVED``: no
#: drawing shows the doors facing the street, and none is read as a pass.
ENTRANCE_DRAWN = "entrance_drawn_facing"

#: The street's direction, where the code makes the fit right or wrong by the
#: way the building stands to the street (long side parallel, doors facing
#: it, or an entrance standard nobody has settled;
#: :func:`flats.score.paper.turns_on_the_street`), the lot has a street line,
#: and nothing measured which way it runs (no ``street_bearings``). The fit
#: was searched at every angle, so its orientation cannot be checked. Joins
#: ``_checks``'s ``unmeasured``, so it reports as ``FACT_UNOBSERVED``: held
#: out of GREEN, never failed on this ground alone (FOLLOWUPS 164). Not
#: raised on a lot with no street line at all (``landlocked``), which keeps
#: its NO_FRONTAGE answer.
STREET_DIRECTION = "street_direction"

#: The shape a code asks the open space to take (a square that fits inside
#: it, a patio off each home) where the fit's window does not prove it and
#: the ground outside that window was never measured (:func:`_outdoor_shape`).
UNSHAPED = "outdoor_area_shape"

#: The townhouse form's home lots, checked one at a time (:func:`_home_lots`).
#: The middle lots are exactly one home wide, so these are design facts held
#: against the zone's townhouse-lot standards rather than measurements of the
#: parcel: a 14 ft home cannot stand on a lot the code wants 15 ft wide,
#: however big the parcel it is cut from.
HOME_LOT_AREA = "home_lot_area_sqft"
HOME_LOT_WIDTH = "home_lot_width_ft"
HOME_LOT_AVERAGE_WIDTH = "home_lot_average_width_ft"
HOME_LOT_FRONTAGE = "home_lot_frontage_ft"
HOME_LOT_DEPTH_RATIO = "home_lot_depth_ratio"

#: Which rule field each check reads. A check with no value goes unrun, but only
#: an unrun check backed by a *required* field means the encoding is incomplete
#: — many zones genuinely impose no FAR, and treating that silence as a gap
#: would bury the real gaps under thousands of false ones. Whether a standard is
#: absent by fact or by omission is the clause ledger's question, not this one's.
CHECK_FIELD: dict[str, str] = {
    "min_lot_area_sqft": "min_lot_sqft",
    "min_frontage_ft": "min_frontage_ft",
    "driveway_frontage_share": "driveway_max_frontage_pct",
    "parking_frontage_share": "parking_area_max_frontage_pct",
    "parking_frontage_width": "parking_area_max_width_ft",
    "building_frontage_share": "building_frontage_min_pct",
    "building_frontage_other_share": "building_frontage_other_pct",
    "front_setback_max_ft": "setback_front_max_ft",
    "side_setback_max_ft": "setback_side_max_ft",
    "street_side_setback_max_ft": "setback_street_side_max_ft",
    "wall_opening_gap_ft": "wall_opening_min_ft",
    "front_porch_gap_ft": "front_porch_within_ft",
    "front_porch_sqft": "front_porch_min_sqft",
    "front_porch_depth_ft": "front_porch_min_depth_ft",
    "townhouse_offset": "townhouse_offset_every_units",
    "front_yard_vehicle_share": "parking_front_yard_max_pct",
    "side_street_yard_vehicle_share": "parking_side_street_yard_max_pct",
    "drive_street_setback": "driveway_street_setback_barred",
    "min_lot_width_ft": "min_lot_width_ft",
    "min_average_lot_width_ft": "min_average_lot_width_ft",
    "min_lot_depth_ft": "min_lot_depth_ft",
    "max_lot_depth_ratio": "max_lot_depth_ratio",
    # The townhouse form's home lots, one at a time (:func:`_home_lots`).
    HOME_LOT_AREA: "min_lot_sqft",
    HOME_LOT_WIDTH: "min_lot_width_ft",
    HOME_LOT_AVERAGE_WIDTH: "min_average_lot_width_ft",
    HOME_LOT_FRONTAGE: "min_frontage_ft",
    HOME_LOT_DEPTH_RATIO: "max_lot_depth_ratio",
    "coverage_pct": "max_coverage_pct",
    "impervious_pct": "max_impervious_pct",
    "far": "max_far",
    "min_far": "min_far",
    "height_ft": "max_height_ft",
    "stories": "max_height_stories",
    "min_height_ft": "min_building_height_ft",
    "min_stories": "min_building_height_stories",
    "min_ground_story_ft": "min_ground_story_ft",
    "roof_pitch": "min_roof_pitch_in_12",
    "mass_footprint": "max_mass_footprint_sqft",
    "max_units": "max_units",
    "min_units": "min_units_at_trigger",
    "density_du_per_acre": "max_density_du_per_acre",
    "min_density_du_per_acre": "min_density_du_per_acre",
    "parking_stalls": "parking_min_per_unit",
    "parking_cap": "parking_max_per_unit",
    PARKING_COURT: PARKING_COURT_FIELD,
    PARKING_LOT_STREET: PARKING_LOT_STREET_FIELD,
    "covered_parking": "parking_covered_required",
    "open_space_pct": "open_space_min_pct",
    "open_space_sqft": "open_space_min_sqft",
    "open_space_shape": "open_space_min_dimension_ft",
    "private_open_space_shape": "private_open_space_min_dimension_ft",
    "landscaped_pct": "min_landscaped_pct",
    "fire_access_ft": "fire_access_max_ft",
}
PORTLAND_FRONTAGE_NEIGHBOURS = "pdx_site_frontage_neighbour_exception"


def _active_levers(rules: ZoneResolution) -> frozenset[str]:
    levers = rules.levers
    if (
        rules.jurisdiction == "or/multnomah/portland"
        and "min_frontage_ft" not in rules.values
        and "min_frontage_ft" not in rules.ambiguous
    ):
        return levers - {PORTLAND_FRONTAGE_NEIGHBOURS}
    return levers

#: The route from the street to the farthest wall that a plan was tried for
#: and not found (:func:`flats.fit.fire.route_ft` returned None). Joins
#: ``_checks``'s ``unmeasured``, so it reports as ``FACT_UNOBSERVED``.
FIRE_ROUTE = "fire_route"
#: The hose misses on the code's reading only because the truck may not
#: drive an existing dead end past the length its place states with no
#: turnaround seen, and reaches if it may (:attr:`LotFacts.fire_route_freed_ft`;
#: rulings.yaml 2026-11-10-fire-long-dead-end-yellow). Joins ``_checks``'s
#: ``unmeasured``: the fire marshal's answer, held YELLOW, never GREEN.
FIRE_DEAD_END = "fire_dead_end"
#: The hose misses on the code's reading and on the dead-end reading, and
#: reaches only if the truck may also drive a street whose right-of-way is
#: too narrow to hold the 20 ft road and its curbs, its pavement unmeasured
#: (:attr:`LotFacts.fire_route_row_ft`; rulings.yaml
#: 2026-11-10-narrow-street-fire-yellow). Joins ``_checks``'s
#: ``unmeasured``: held YELLOW, never GREEN.
FIRE_NARROW_STREET = "fire_narrow_street"
#: The hose misses on the readings above bar the narrow street's, and reaches
#: only from a street the city's own record calls gravel or impassable, that
#: record standing alone and perhaps out of date
#: (:attr:`LotFacts.fire_route_gravel_ft`; rulings.yaml
#: 2026-12-25-gravel-street-by-the-citys-record-coordinator-call). Joins
#: ``_checks``'s ``unmeasured``: held YELLOW, never GREEN.
FIRE_GRAVEL_STREET = "fire_gravel_street"
#: The hose misses on every reading of today's street and reaches from the
#: truck on the street as the strip this lot gives up will widen it
#: (:attr:`LotFacts.fire_route_widened_ft`; rulings.yaml
#: 2026-12-23-fire-truck-on-the-widened-street, a coordinator call). Joins
#: ``_checks``'s ``unmeasured``: held YELLOW, never GREEN.
FIRE_WIDENED_STREET = "fire_widened_street"
#: The hose reaches only with the engine stood on a wide road that has a
#: second road line close beyond it -- the other carriageway of a divided
#: highway, or a road with a frontage road beside it -- which the centre
#: lines cannot tell from a freeway (:attr:`LotFacts.fire_road_unclear`;
#: rulings.yaml 2026-11-19-fire-engine-on-a-wide-main-road leaves it out).
#: Joins ``_checks``'s ``unmeasured``: held YELLOW, never GREEN.
FIRE_ROAD_UNCLEAR = "fire_road_unclear"
#: The fire check stands on an engine stood on a wide main road, its centre
#: line more than 50 ft from the lot's street line: an arterial or a state
#: highway (:attr:`LotFacts.fire_route_wide_ft`,
#: :attr:`LotFacts.fire_on_state_road`; Steph 2026-11-19: "wide main road,
#: I'm good with green", and of the state highway "I'd say it's green").
#: FIRE-WIDE-ROAD marks the reading, below the yellow line.
FIRE_WIDE_ROAD = "FIRE_WIDE_ROAD"
#: Feet past the code's 150 ft (OFC 503.1.1, ``fire_access_max_ft``, stored
#: as printed) a measured hose route may run and still pass: the hose start
#: is already cautious -- 10 ft out from the near curb, never past the
#: street's middle (rulings.yaml 2026-10-05-fire-hose-from-curb). Steph
#: 2026-11-21 (rulings.yaml 2026-11-21-fire-hose-five-ft): "if it fits
#: within 5 ft, it's green"; "Up to 155 ft is green".
FIRE_HOSE_ALLOWANCE_FT = 5.0
#: A measured hose route past the code's 150 ft, inside the allowance or
#: past it: FIRE-HOSE-VALIDATE, a note below the yellow line on every colour
#: (Steph 2026-11-21: "everything over 150 gets a flag to validate hose
#: length").
FIRE_HOSE_VALIDATE = "FIRE_HOSE_VALIDATE"


def fire_reach_ft(rules: ZoneResolution) -> float | None:
    """The hose route the fire check passes to: the code's figure
    (``fire_access_max_ft``) plus :data:`FIRE_HOSE_ALLOWANCE_FT`, or None
    where the zone states no fire limit."""
    code = rules.get("fire_access_max_ft")
    return None if code is None else float(code) + FIRE_HOSE_ALLOWANCE_FT

#: The grade under a plan the bridge measured for and could not read --
#: no elevation model covers the pad. Joins ``_checks``'s ``unmeasured``,
#: so it reports as ``FACT_UNOBSERVED``.
SITE_GRADE = "site_grade"

#: A lane-fed court whose shape the turning ledger does not hold
#: (:data:`flats.score.turns.UNSEARCHED`): nobody drove the car through it.
#: Joins ``_checks``'s ``unmeasured``, so it reports as ``FACT_UNOBSERVED``.
COURT_UNDRIVEN = "court_undriven"

#: A driveway the share-of-frontage cap refuses on the lot's shortest street
#: and allows on a longer one, where nothing here says which street it takes
#: (FOLLOWUPS 88). Joins ``_checks``'s ``unmeasured``, so it reports as
#: ``FACT_UNOBSERVED``: a question, never a red on a corner piece the drive
#: need not cross, and never a pass.
DRIVE_STREET = "drive_street"

#: The drawn plan stands in the Springwater Corridor's 20 ft strip along a
#: lot line abutting the corridor (PCC 33.537.130,
#: :func:`flats.geom.springwater.breached`; :attr:`LotFacts.corridor_strip_failed`).
#: Joins ``_checks``'s ``unmeasured``, so it reports as ``FACT_UNOBSERVED``:
#: another placement may stand clear, so a question, never a red.
SPRINGWATER_STRIP = "springwater_strip"

#: A drive that may cross a street setback the code bars vehicle access
#: through (Portland 33.130.215.B.1.b, FOLLOWUPS 222): the setback facing an
#: RF-RM2/RMP zone across the street, unless that street is the site's only
#: frontage. Which street line the drive crosses is not drawn, so a lot with
#: more than one street, not every one read clear across, is held
#: (:func:`drive_setback_held`). Joins ``_checks``'s ``unmeasured``, so it
#: reports as ``FACT_UNOBSERVED``: a question, never a pass, never a red.
DRIVE_SETBACK_STREET = "drive_setback_street"
#: The check a held lot carries in ``unchecked``, and the zone field it reads.
DRIVE_SETBACK_CHECK = "drive_street_setback"
DRIVE_SETBACK_FIELD = "driveway_street_setback_barred"


def drive_setback_held(rules: "ZoneResolution", lot: "LotFacts", drive_ft: float | None) -> bool:
    """Whether the pod's drive may cross a street setback the code bars
    vehicle access through, and the screen cannot say it does not
    (:data:`DRIVE_SETBACK_STREET`). PCC 33.130.215.B.1.b: "Vehicle access is
    not allowed through the setback unless the local service street facing
    the residential zone is the only frontage for the site"
    (or/multnomah/portland/33.130/33.130.215.txt#L23,L28).

    Clear where the zone states no bar; where the drive meets no street
    (alley-fed, or none drawn); where the lot has exactly one street and is
    no corner, so that street is the only frontage and the exception holds;
    where every street line was read clear across the street, so no line
    carries the setback; and where the plan's drawn lane comes within the
    setback of no barred street line (:attr:`LotFacts.drive_setback_lane_clear`,
    holds-pdx 2026-12-05: the drive the plan draws is the one it uses).
    Anything else -- two or more streets, or streets nobody measured, and no
    lane measured -- is held. The street's class and the transit-street
    exception are not read: every street is local, the tight side."""
    if rules.get(DRIVE_SETBACK_FIELD) is not True:
        return False
    if not drive_ft:
        return False
    if lot.streets_across_clear or lot.drive_setback_lane_clear:
        return False
    return not (len(lot.street_lines_ft) == 1 and not lot.corner)

#: A minimum street frontage the lot clears on a lenient reading and not on
#: the strictest (FOLLOWUPS 175, :func:`frontage_readings`): its streets added
#: together, or its longest street, clear the number and its shortest street
#: alone does not, and the code does not settle which it means -- or, where
#: the code measures a corner lot's frontage from the end of the corner curve
#: (Gresham), that measurement was not taken. Joins ``_checks``'s
#: ``unmeasured``, so it reports as ``FACT_UNOBSERVED``: a question, never a
#: pass, and never a red while some reading clears it.
FRONTAGE_LINE = "min_frontage_line"

#: The rule field that takes the lines abutting a street end out of the
#: frontage (Hillsboro 12.50.110 D.4, :func:`_frontage_off_street_ends`). A
#: lot that clears only where an unknown end line counts is held the same
#: way, under :data:`FRONTAGE_LINE`.
FRONTAGE_STREET_END = "min_frontage_street_end"

#: Which home lots of a townhouse plat on a corner parcel are corner lots,
#: where the zone states one townhouse-lot number for a corner lot and
#: another for an interior lot (Gresham Table 4.0130 E.1/E.2 and G.1/G.2,
#: 4.0430 note 11, 4.1130, 4.1230, 4.1415, 4.1508) and the lot's streets are
#: not plainly two straight streets meeting at one corner
#: (:attr:`LotFacts.two_straight_streets`): on a curve, or on a lot whose
#: street lines nothing measured, a middle home lot may be a corner lot too.
#: Raised only where a home lot clears one of the two numbers and not the
#: other. Joins ``_checks``'s ``unmeasured``, so it reports as
#: ``FACT_UNOBSERVED``: a question, never a pass, and never a red while one
#: reading clears it (FOLLOWUPS 191).
CORNER_HOME_LOT = "corner_home_lot"

#: A lot width a zone states, on a lot nobody measured on the line the code
#: measures it on (the width at the front or building line, or the average).
#: It holds the lot: a lot is never refused on a number nobody took, and never
#: passed on one either. Until 2026-11-29 this held only in Wilsonville
#: (coordinator, FOLLOWUPS 232: "hold YELLOW any Wilsonville lot whose average
#: width passes but whose width at the front setback line does not (or cannot
#: be measured). Never a false GREEN."); everywhere else an unmeasured width
#: was skipped and the lot could read GREEN on it (FOLLOWUPS 234). Every city
#: now: a lot s4 could not measure (tier C or D, a corner lot whose city names
#: no one front, a city whose definition names no line) is held. Joins
#: ``_checks``'s ``unmeasured``, so it reports as ``FACT_UNOBSERVED``: a
#: question, never a pass, never a red.
LOT_WIDTH_LINE = "lot_width_line"

#: The same for a lot DEPTH a zone states (``min_lot_depth_ft``), or a
#: depth-to-width ceiling (``max_lot_depth_ratio``), on a lot s4 did not
#: measure: held, never passed or failed (FOLLOWUPS 234, coordinator
#: 2026-11-29: "apply the same rule now"). Until then it was unchecked and
#: held nothing.
LOT_DEPTH_LINE = "lot_depth_line"


#: How far the most of a bounded width or depth must miss its minimum before
#: it fails the lot (:func:`_bounded`). Half a foot: the screen's own
#: measurement-artifact allowance for a fit (``slack.yaml`` ``fit_ft``), and a
#: third of s4's 1.5 ft simplify tolerance.
BOUND_NOISE_FT = 0.5


def _bounded(
    point: float | None, bounds: tuple[float, float] | None, threshold: float | None
) -> float | None:
    """The width or depth a minimum is judged on, where only BOUNDS on it were
    measured (holds-lotdims, 2026-12-05).

    A code that names no one line for its width (Cornelius 18.195.120 "ordinarily
    measured parallel to the front lot line", no place along the depth), an
    "average lot width" it never defines (Washington County NMU, CCMU), or a
    corner lot whose city names no one front: the true figure is one of a set
    the geometry stage measured whole, and ``bounds`` is the least and the most
    of that set (:attr:`LotFacts.lot_width_bounds`). The lot passes on the least
    only where even the least clears; fails on the most only where even the
    most misses; anything between depends on the reading and is ``None`` --
    unmeasured, which holds the lot. A measured ``point`` always wins.

    The most fails the lot only where it misses by more than
    :data:`BOUND_NOISE_FT`: a Washington County CCMU lot with an 85.0 ft front
    and rear read 84.98 ft across, and a RED resting on two hundredths of a foot
    of a simplified polygon is noise, not a verdict. Inside that margin it is
    held. The least has no margin: a pass is never bought with noise.
    """
    if point is not None:
        return point
    if bounds is None or threshold is None:
        return None
    least, most = bounds
    if least >= threshold:
        return least
    if most < threshold - BOUND_NOISE_FT:
        return most
    return None


#: How little a width read by the code's rectangle may miss the minimum by and
#: still not lower the answer: an inch (Steph 2026-12-14, rulings.yaml
#: 2026-12-14-steps-inch-not-a-failure, "missing by about an inch is not a
#: failure").
CAP_NOISE_FT = 1.0 / 12.0


def _capped(seen: float | None, cap: float | None, threshold: float | None) -> float | None:
    """``seen``, or the lesser ``cap`` where the code's own measure misses the
    minimum by more than an inch (:attr:`LotFacts.lot_width_cap_ft`). An
    unmeasured width stays unmeasured, and a cap that clears changes nothing."""
    if seen is None or cap is None or threshold is None:
        return seen
    return min(seen, cap) if cap < threshold - CAP_NOISE_FT else seen


def _lifted_by_relief(
    name: str,
    relieved: frozenset[str],
    *,
    conditioned: bool,
    base_only: bool,
    from_variant: bool,
) -> bool:
    """Whether an existing lot of record is let off lot standard ``name``
    whatever the lot measures (holds-lotdims, 2026-12-05).

    Where the zone's ``lot_of_record_relief`` lifts the standard with no
    condition the data lacks (``lot_of_record_condition`` unset), a lot that
    measures wide enough passes and one that measures too narrow is let off
    (``lot_check``): the measurement cannot move the answer, so an unmeasured
    width or depth there is no reason to hold the lot (Steph 2026-10-21,
    rulings.yaml 2026-10-21-existing-taxlots-are-lots-of-record). A relief
    with a condition, a variant figure a base-only relief does not reach, or
    the unit-lots plat (``relieved`` empty) still holds it.
    """
    return name in relieved and not conditioned and not (base_only and from_variant)

#: The drawn building against a stated maximum front setback
#: (``setback_front_max_ft``, FOLLOWUPS 147), in a zone that asks no building
#: share of the frontage (where one is asked, :func:`_building_frontage`
#: measures the building within the maximum already). The check's name, and
#: the two quantities that hold a lot out of GREEN without failing it.
#: ``FRONT_MAX_DRAWN``: the bridge looked and had no fitting building, or no
#: street line, to measure from. ``FRONT_MAX_STREET``: the building stands
#: within the maximum on one reading and beyond it on another -- which of the
#: lot's streets the code holds it to (``setback_front_max_streets``), how
#: much of the facade must stand within it, or a sidewalk easement the
#: distance may be taken from. Both join ``_checks``'s ``unmeasured``, so
#: they report as ``FACT_UNOBSERVED``: a question, never a pass.
FRONT_MAX = "front_setback_max_ft"
#: ``setback_front_max_streets`` for a maximum held only on a transit street
#: or in a Pedestrian District, read off the city's maps per street
#: (:attr:`LotFacts.front_max_reach`; Portland Table 120-4, 33.120.220.C.1).
TRANSIT_OR_DISTRICT = "transit_or_district"
#: :data:`TRANSIT_OR_DISTRICT` where the code leaves no relief once its owed
#: streets are settled: Portland RM1-RM4 and RX (33.120.220.C.1). A building
#: beyond the maximum on a street the code owes with no choice left
#: (:attr:`LotFacts.front_max_settled`: one transit street outside a
#: Pedestrian District, two meeting at a corner, or every street of a corner
#: or one-street lot inside one, or the settled highest-classed streets of a
#: through lot or three-street site there) fails. The open porch C.1.a(3)
#: counts with the facade is no way out: the pod has none (Steph
#: 2026-11-08, ``2026-11-08-no-porch-end-door``; the coordinator call
#: ``2026-12-19-pdx-front-max-settled-miss-red-coordinator-call``).
#: Every other lot reads as :data:`TRANSIT_OR_DISTRICT`: held, never failed.
TRANSIT_OR_DISTRICT_SETTLED = "transit_or_district_settled"
#: Both readings of a maximum held only on a transit street or in a
#: Pedestrian District, read off the same map.
TRANSIT_READINGS = frozenset({TRANSIT_OR_DISTRICT, TRANSIT_OR_DISTRICT_SETTLED})
#: ``setback_front_max_streets`` for a maximum held on the lot's transit
#: streets, or on one street of the applicant's choosing where it fronts none
#: (Portland CE outside a Pedestrian District, 33.130.215.C.2.d), read off the
#: same map (:attr:`LotFacts.front_max_reach`). Passes where every street the
#: map does not read clear is within it -- or, where it reads every street
#: clear, any one -- and fails only where every street misses: a MAYBE street
#: may be no transit street, which leaves the applicant one street to pick,
#: and inside a district (33.130.215.C.2.c) the map marks every street, so
#: neither reading is ever wrongly passed or failed.
#: Where the map settles the owed streets with no choice left
#: (:attr:`LotFacts.front_max_settled`: one or two certain transit streets
#: outside a district, every street of a one-street or corner lot inside
#: one), a miss on any of them fails: the open porch C.2.e counts is one the
#: pod lacks (coordinator call
#: ``2026-12-19-pdx-front-max-settled-miss-red-coordinator-call``).
TRANSIT_ELSE_ONE = "transit_else_one"
#: ``setback_front_max_streets`` for a maximum held on the front lot line
#: alone, where the front is the line the code NAMES on a corner lot
#: (``front_lot_line_corner``: the narrowest frontage, the entrance's street,
#: the depth's): the plan's named front (:attr:`flats.ingest.quadfit.Screened.front_deg`)
#: is the one front among the lot's streets, and the second street is a
#: street side the maximum does not reach (front-max-l8, FOLLOWUPS 247).
#: ``front`` reads the street lines as s4 cut them, every street of a corner
#: a front, so on a corner it is unheld; this is the same reading on the
#: plan's front. A corner whose front no plan named (a code that makes both
#: streets fronts, an alley that bars the name), a through lot and a lot on
#: three streets keep ``front``'s answer.
NAMED_FRONT = "named_front"
#: ``setback_front_max_streets`` readings whose owed streets a lot line
#: nothing calls a street line can change (:attr:`LotFacts.front_max_reach_hidden`):
#: a street there may be one the maximum is held on -- every street of a
#: corner (Portland 33.130.215.C.2.c, ``corner_every``), the transit street
#: (C.2.d, :data:`TRANSIT_ELSE_ONE`), or a transit street or Pedestrian
#: District street (33.150.215.C.1, ``conditional``) -- and nothing measured
#: the building from it. A pass on the measured streets alone is held out of
#: GREEN (FOLLOWUPS 58, 2026-11-29), as :data:`TRANSIT_OR_DISTRICT` holds it;
#: a fail on every measured street stands.
FRONT_MAX_HIDDEN_HELD = frozenset({"corner_every", TRANSIT_ELSE_ONE, "conditional"})
#: :func:`front_max_owed`'s answer where the code holds the maximum on the
#: streets of the highest transit street classification and the map settles
#: them (:attr:`LotFacts.front_max_highest`): those streets must clear, and a
#: fail needs every street to miss, as :data:`TRANSIT_ELSE_ONE`'s does -- the
#: drawn building may face the other street, and another placement may not.
HIGHEST = "highest"
FRONT_MAX_DRAWN = "front_max_drawn"
FRONT_MAX_STREET = "front_max_street"

#: The drawn building against a stated maximum side setback
#: (``setback_side_max_ft``), read as holding every side wall (Hillsboro
#: SCR-MD and SCR-HD, "Side Yard (all structures) 5 feet"; Steph 2026-11-09,
#: rulings.yaml ``2026-11-09-hillsboro-scr-side-max-both``, FOLLOWUPS 170).
#: The check's name, and the one quantity that holds a lot out of GREEN
#: without failing it: ``SIDE_MAX_BOTH``, the building stands beyond the
#: maximum from at least one side lot line, or nothing was drawn to measure
#: -- it fits only on the one-wall reading, which the city has not ruled out.
#: Joins ``_checks``'s ``unmeasured``, so it reports as ``FACT_UNOBSERVED``.
SIDE_MAX = "side_setback_max_ft"
SIDE_MAX_BOTH = "side_max_both"
#: The drawn building against a stated maximum corner side yard
#: (``setback_street_side_max_ft``; Oregon City MUC-2, 17.29.060.G.3,
#: or/clackamas/oregon-city/17.zoning.txt#L7162). The check's name, and the
#: one quantity that holds a lot out of GREEN without failing it:
#: ``STREET_SIDE_MAX_HELD``, the building's nearest point stands beyond the
#: maximum from a street the code may call the corner side, a corner lot had
#: one street measured, or nothing was drawn to measure. Joins ``_checks``'s
#: ``unmeasured``, so it reports as ``FACT_UNOBSERVED``.
STREET_SIDE_MAX = "street_side_setback_max_ft"
STREET_SIDE_MAX_HELD = "street_side_max"
#: The ground along the drawn drive, street line to court, against the
#: driveway grades a code states (``driveway_max_grade_pct``,
#: ``driveway_avg_grade_pct``, ``driveway_end_grade_pct``; Beaverton EDM
#: 210.21.G.1 and Standard Drawing 211, West Linn CDC 46.150(A)(15) and
#: 48.030(B)(3), (E)(5), Oregon City OCMC 16.12.035(K)(3), Sandy SDC
#: 17.98.100(D), Happy Valley LDC 16.41.030(B)(6); :mod:`flats.fit.
#: drive_grade`). Held out of GREEN, never failed: the ground's fall is not
#: the drive's finished grade, which may be cut or filled. Joins
#: ``unmeasured``.
DRIVE_GRADE_HELD = "drive_grade"
#: Feet past the maximum a drawn building may stand and still be read as
#: within it: the raster the drawing stands the building on is cut in
#: half-foot cells (:data:`flats.fit.raster.GRID_FT`) and keeps a building
#: off any cell the envelope's edge crosses, so the drawn building can stand
#: up to a cell further back than the envelope allows, and the window a
#: cell further again. Two cells; the same allowance keeps a building within
#: it from being failed.
FRONT_MAX_DRAWN_TOL_FT = 1.0

#: Every non-street wall carries glass where the zone says so (Gresham
#: 7.0420(I)(2), ``facade_glass_other_pct``, read as EACH facade: Steph
#: 2026-11-12, rulings.yaml ``2026-11-12-gresham-glass-each-facade``), and the
#: building code allows no opening in a wall under ``wall_opening_min_ft``
#: (ORSC Table R302.1, 3 ft) from a side or rear lot line. The check's name:
#: the drawn building's nearest wall-to-line distance, measured at right
#: angles (:func:`flats.ingest.quadfit.wall_opening_gap`), against that
#: floor. The pod's two door walls carry doors in every zone, so they are
#: held to the same floor everywhere (FOLLOWUPS 226).
#: Short of it FAILS -- a wall that must have openings and may have none
#: -- and no zoning relief reaches a building-code line
#: (:data:`flats.score.relief.NO_ZONING_RELIEF`). ``WALL_OPENINGS_DRAWN``:
#: looked, and nothing fitting was drawn to measure -- held out of GREEN.
#: FOLLOWUPS 186.
WALL_OPENINGS = "wall_opening_gap_ft"
WALL_OPENINGS_DRAWN = "wall_openings_drawn"
#: A home within a stated distance of the public sidewalk or the front
#: property line must have a front porch (Oregon City OCMC 17.22.050.A, the
#: South End Concept Plan area: 80 sq ft, no dimension under 6 ft, covered),
#: and the pod has none (rulings.yaml 2026-11-08-no-porch-end-door). The
#: check's name: the drawn building's nearest distance to a street line, less
#: the road strip the lot gives up and any sidewalk easement it carries
#: (:func:`flats.ingest.porch.porch_gap`), against that distance. Within it
#: FAILS -- Steph 2026-11-28, "Red" (rulings.yaml
#: 2026-11-28-oregon-city-south-end-porch-red). ``FRONT_PORCH_DRAWN``: looked,
#: and nothing fitting was drawn to measure -- held out of GREEN.
FRONT_PORCH = "front_porch_gap_ft"
FRONT_PORCH_DRAWN = "front_porch_drawn"
#: "Within twenty feet" takes in twenty feet itself: the building must stand
#: past the printed figure, by this much, to owe no porch.
FRONT_PORCH_PAST_FT = 0.01
#: Every home must have a front porch of a printed least area (Oregon City
#: OCMC 17.21.050.A, the Park Place Concept Plan area: "Each residence shall
#: contain a front porch ... at least eighty square feet"), at any distance
#: from the street. The check's name: the pod's porch area, none
#: (:data:`POD_PORCH_SQFT`), against that floor -- it FAILS wherever the
#: field reaches. Extended by the coordinator from Steph's South End "Red"
#: by the same reasoning (rulings.yaml 2026-11-28-oregon-city-south-end-porch-red).
FRONT_PORCH_AREA = "front_porch_sqft"
#: The pod's porch, square feet: it has none (rulings.yaml
#: 2026-11-08-no-porch-end-door); the design catalog holds no porch field.
POD_PORCH_SQFT = 0.0
#: Every primary entrance must have a covered porch of a printed least depth
#: (Sandy SDC 17.82.20, the second C: "Primary dwelling entrances ... shall
#: include a covered porch at least five feet in depth", on all residential
#: development adjacent to a transit street, 17.82.10). The check's name: the
#: pod's porch depth, none (:data:`POD_PORCH_DEPTH_FT`), against that floor --
#: it FAILS wherever the field reaches. Steph 2026-12-05, "Yes, red", as
#: Oregon City and Tigard (rulings.yaml 2026-12-05-sandy-townhouse-porch-red).
FRONT_PORCH_DEPTH = "front_porch_depth_ft"
#: The pod's porch depth, feet: it has none (rulings.yaml
#: 2026-11-08-no-porch-end-door).
POD_PORCH_DEPTH_FT = 0.0
#: ``front_porch_streets`` where the porch is owed only on a lot adjacent to a
#: transit street, read off the map the maximum front setback reads
#: (``setback_front_max_streets: transit_or_district``; Sandy 17.82.10,
#: :attr:`LotFacts.front_max_classes`).
FRONT_PORCH_TRANSIT = "transit"
#: The porch is owed only beside a transit street, and the map cannot say
#: whether the lot has one: a street it reads MAYBE (a bus route, or a line
#: the traced figure only partly covers), a lot off the map, a lot line
#: nothing calls a street line with a transit segment abreast of it, or
#: nothing measured. Held out of GREEN, never failed.
FRONT_PORCH_STREET = "front_porch_street"

#: Townhouses must step their front every so many homes (Gresham GDC
#: 4.1252(B)(1)(S9), 4.1152(B)(1)(S10), 7.0512(B)(7)(S10): "offset every two
#: dwelling units from the next dwelling unit by a minimum 2 feet ... for the
#: full height of the building"). The check's name: the homes the pod stands
#: in one unbroken front, all four (:data:`POD_STRAIGHT_RUN_UNITS`), against
#: that ceiling -- it FAILS wherever the field reaches (Steph 2026-11-30,
#: rulings.yaml 2026-11-30-gresham-townhouse-offset-red).
TOWNHOUSE_OFFSET = "townhouse_offset"
#: The homes in the pod's one straight front: four, side by side under one
#: flat front wall that cannot jog.
POD_STRAIGHT_RUN_UNITS = 4.0

#: A lot that missed a lot standard and is let off it under a relief that also
#: asks something the data does not hold (``lot_of_record_condition``): when
#: the lot was made, or who owned next door. Held out of GREEN, never failed.
LOT_OF_RECORD_CONDITION = "lot_of_record_condition"

#: The building's share of the street frontage (FOLLOWUPS 109): the check
#: names and the two quantities that hold it out of GREEN without failing it.
#: ``BUILDING_FRONTAGE``: the share was not measured on a drawn plan, or the
#: drawn plan falls short where another placement of the same pod could
#: clear it. ``FRONTAGE_STREET``: the pod clears the lowest share any reading
#: of the street asks and not the highest -- which street type it is (not
#: held), or which of several streets the code makes the primary frontage.
BUILDING_SHARE = "building_frontage_share"
BUILDING_OTHER_SHARE = "building_frontage_other_share"
BUILDING_FRONTAGE = "building_frontage"
FRONTAGE_STREET = "frontage_street_type"
#: The one pod screened cannot fill the share of a street too long for it,
#: and enough pods to fill it could stand side by side along that street
#: (Steph 2026-10-21, rulings.yaml 2026-10-21-wide-lot-frontage-more-pods):
#: a plan with more than one building, which nothing here draws. A rough
#: count (:func:`_pods_to_fill`), never a pass. Joins ``_checks``'s
#: ``unmeasured``, so it reports as ``FACT_UNOBSERVED`` and the lot is held
#: out of GREEN with the flag, not failed.
MORE_BUILDINGS = "building_frontage_more_buildings"
#: The gap left between two pods standing side by side where the zone states
#: no separation between buildings on one lot (`min_building_separation_ft`):
#: the widest any code in the corpus asks (Fairview 19.30, ten feet;
#: Washington County's districts ask six).
DEFAULT_BUILDING_SEPARATION_FT = 10.0


@dataclass(frozen=True, slots=True)
class LotFacts:
    """What the geometry stage measured about one parcel."""

    lot_sqft: float
    frontage_ft: float = 0.0
    lot_width_ft: float | None = None
    #: The same axis, measured the other way the codes ask for. West Linn
    #: CDC 02.030 states both: lot width is "the horizontal distance between
    #: side lot lines, measured at right angles to the lot depth", and
    #: "average lot width is measured at the midpoints of opposite lot lines".
    #: On a rectangle they are one number; on anything that tapers toward the
    #: street they are two, which is the whole reason the city prints two rows.
    #: Left ``None`` where nothing took the measurement, and a ``None`` leaves
    #: the standard unchecked rather than failing a lot on a number nobody
    #: measured -- the same bargain ``lot_width_ft`` already strikes.
    avg_lot_width_ft: float | None = None
    #: Front lot line to rear lot line, measured the way the city that asks
    #: for it defines that. Thirty-eight zones in eight jurisdictions state a
    #: minimum lot depth and until this was measured not one of them was ever
    #: tested -- the standard was encoded, cited and silently skipped.
    #:
    #: It is not derivable from the two numbers already here. `area /
    #: frontage_ft` looks like a depth and is not one, because ``frontage_ft``
    #: is the SUM of every street-facing edge: a corner lot carries two and one
    #: parcel in Milwaukie carried seven, so the quotient is a fraction of the
    #: real depth on exactly the lots most likely to be corners. That proxy
    #: forecast 38 Milwaukie lots failing on width or depth. Measured, it was
    #: six. ``None`` where nothing took the measurement, on the same bargain as
    #: the two rows above.
    lot_depth_ft: float | None = None
    #: A depth the rules are READ at where ``lot_depth_ft`` went unmeasured
    #: (:func:`flats.ingest.quadfit.depth_checked`): it selects the bands and
    #: shares stated per depth and nothing else -- no check measures the lot
    #: against it, since it is a reading, not a measurement (FOLLOWUPS 68).
    depth_reading_ft: float | None = None
    #: The least and the most the lot's width could be under every reading the
    #: code leaves open, where no one reading is the code's (``_bounded``):
    #: chords between the side lot lines along the whole depth, or every
    #: street of a corner lot whose city names no front. Read only where the
    #: point value above is ``None``; ``None`` here too leaves the lot held.
    lot_width_bounds: tuple[float, float] | None = None
    #: The width by the code's own rectangle test on a lot whose
    #: ``lot_width_ft`` was read at the side midpoints instead (Portland's
    #: single-dwelling zones, PCC 33.930.100.A; :func:`_capped`). It can fail
    #: the minimum width, never pass it. ``None``: not taken.
    lot_width_cap_ft: float | None = None
    #: The same for an "average lot width" the code never defines.
    avg_lot_width_bounds: tuple[float, float] | None = None
    #: The same for the depth, over every street of such a corner lot.
    lot_depth_bounds: tuple[float, float] | None = None
    geometry: GeometryTier = GeometryTier.clean
    #: Why the outline is :attr:`GeometryTier.irregular`, in words: quadfit
    #: s4's ``tier_why`` (a concave outline, a flag lot's pole, or more
    #: boundary segments than read as lot lines). It rides on the
    #: GEOM-UNREADABLE flag as its source so a reviewer sees which; empty
    #: where s4 recorded none.
    geometry_why: str = ""
    #: Which reading labelled this odd-shaped lot's rear and side lines,
    #: and why it was odd (quadfit s4 ``lines_by``; Steph 2026-12-05,
    #: rulings.yaml 2026-12-05-odd-shapes-screen-decides): the screen
    #: decides, so the lot is not held for its outline. Rides on the
    #: GEOM-LINES-BY-RULE note. Empty where s4's own classes stand.
    geometry_lines_by: str = ""
    #: The lot area an access strip nobody has mapped could take off this
    #: lot, in square feet, where the lot's code leaves such strips out of
    #: lot area (West Linn CDC 02.030; :mod:`flats.geom.access_strip`).
    #: Zero everywhere else. A lot whose area-based limit passes only by
    #: less than this is held (:data:`AREA_ACCESS_STRIP_UNSEEN`).
    access_strip_sqft: float = 0.0
    #: The rear setback the envelope was CUT with, in feet, when the envelope
    #: came from somewhere other than these rules -- quadfit's s5 carves the
    #: unconditioned number from its own zone table, and the screen resolves
    #: the corpus, whose variants can say something else about the same lot
    #: (no setback from a non-residential neighbour, none from an alley, 20
    #: ft against a house). The court charge (:func:`_court_beyond_rear`)
    #: needs the strip that is really there, not the one the rules would
    #: have cut: charging the court against a 0 ft rear setback when the
    #: envelope had already lost 10 ft to it took 10 ft off every Portland
    #: commercial lot the moment its neighbour was read (2026-09-22, 14,782
    #: rows). ``None`` means the envelope was cut with these rules' own
    #: number, which is what every caller but the bridge does.
    envelope_rear_ft: float | None = None
    #: An alley along the rear lot line and one along a side (s4's alley
    #: edges, named by bearing -- :func:`flats.geom.alley.observed_alley`),
    #: and the measured width, the narrowest where there are two. Read by
    #: the court only where the code sends the driveway to the alley and,
    #: for the depth, where it lets the alley be the aisle
    #: (:func:`flats.score.paper.court_depth`,
    #: :func:`flats.score.paper.side_column`). False and None where nothing
    #: measured the lot, which leaves the court as the street-fed one.
    #: ``alley_at_side`` is stricter than the registry fact of that name:
    #: the bridge sets it only where the alley runs the side line end to
    #: end (:func:`flats.geom.alley.side_alley_along`, FOLLOWUPS 3(c)),
    #: because the court stands somewhere along that line and the fit does
    #: not say where. ``alley_at_rear`` is s4's reading (three rays of five)
    #: and reaches the court; ``alley_rear_whole`` -- the alley runs the whole
    #: rear line (:func:`flats.geom.alley.rear_alley_along`, FOLLOWUPS 3(d))
    #: -- is what lets the row of stalls back out into it. False where
    #: nothing measured the stretch: the court keeps its own aisle.
    #: ``alley_rear_run_ft`` is the longest stretch of a PART-covered rear
    #: line with the envelope behind it (Steph's ruling 2026-09-28): a row
    #: no wider backs out into it too
    #: (:meth:`flats.score.paper.Alley.rear_aisle_for`). The bridge sets it
    #: per envelope; None where nothing measured it.
    alley_at_rear: bool = False
    alley_at_side: bool = False
    alley_rear_whole: bool = False
    alley_rear_run_ft: float | None = None
    #: This plan stands endwise to the rear alley, its stalls in a column
    #: along it (:attr:`flats.score.paper.Alley.endwise`): the bridge's, on
    #: the one try it makes of that plan, never a fact of the lot.
    alley_endwise: bool = False
    alley_width_ft: float | None = None
    #: Two streets on the lot that really are two (bearings 45 degrees or
    #: more apart, :func:`flats.geom.corner.is_corner`). Read by the court
    #: where the code lets a corner lot's driveway use the side street
    #: (:func:`flats.score.paper.side_street_fed`). False where nothing
    #: measured the lot, which keeps the lane beside the building.
    corner: bool = False
    #: Whether the lot is a corner lot in fact, where its shape
    #: (:attr:`corner`) runs two ways: the ``corner_lot`` site fact, None where
    #: nobody has settled it. Read by a limit the code writes for corner lots
    #: (Portland 33.266.120.C.1.b's 20 percent). True where nobody asked.
    corner_ruled: bool | None = True
    #: The lot's street lines are exactly two straight streets meeting at one
    #: corner (:func:`flats.fit.frontage.two_straight_streets`): a townhouse
    #: plat's middle home lots, and the end lot away from the corner, front
    #: one straight street only and are interior lots (FOLLOWUPS 191,
    #: :func:`_home_lots`). False where nothing measured the lot, or the
    #: streets are anything else, which leaves which home lot is the corner
    #: unsettled (:data:`CORNER_HOME_LOT`).
    two_straight_streets: bool = False
    #: Street along two opposite lines (:func:`flats.geom.corner.through_lot`).
    #: Read only where the code names the street the front doors face
    #: (:data:`ENTRANCE_STREET`). False where nothing measured the lot; the
    #: bridge sets it True where the fact went unobserved.
    through_lot: bool = False
    #: Where the code makes the doors face the lot's transit street
    #: (``entrance_faces_street: required_transit``): True where the lot has
    #: one street or the city's map settles which one that is, and the doors
    #: are held to it; False where it does not; None where nothing read it
    #: (:func:`flats.ingest.door_transit.held_to_transit`).
    entrance_street_read: bool | None = None
    #: The bearings of the lot's front lot lines, degrees mod 180, the ones
    #: the fit's angles are read against (:func:`flats.score.paper.door_turned`,
    #: FOLLOWUPS 153). Empty where nothing measured the lot, which leaves a
    #: fit with an angle read from its orientation alone.
    street_bearings: tuple[float, ...] = ()
    #: One of the lot's street lines rests only on a private drive the lot
    #: does not abut (:data:`STREET_UNCONFIRMED`,
    #: :func:`flats.ingest.quadfit.street_unconfirmed`). False where nothing
    #: read the road types, which is every caller but the bridge.
    street_unconfirmed: bool = False
    #: The lot's only street line is a private road over a neighbour's land
    #: or across the lot, read as the street with the right to use it
    #: assumed (:data:`ROAD_RIGHT_ASSUMED`,
    #: :func:`flats.ingest.quadfit.lot_from_row`). False everywhere else.
    road_right_assumed: bool = False
    #: The plan was screened without the code's planted strip between
    #: parking and the lot lines (:data:`PARKING_STRIP_UNCONFIRMED`). False
    #: everywhere but the bridge's second reading of a lot the strip held.
    strip_waived: bool = False
    #: The plan parks each stall beside its own unit and assigns it, so the
    #: zone's planted strip and planting islands are not owed (Hillsboro
    #: 12.50.360.A.2; :data:`PARKING_STALLS_ASSIGNED`). False everywhere but
    #: the bridge's assigned-stall reading
    #: (:func:`flats.ingest.quadfit.stalls_assigned`).
    stalls_assigned: bool = False
    #: The plan was screened without the strip where Steph ruled it designed
    #: in, and its drawn court and lane keep the strip's width off every lot
    #: line that is not a street (:data:`PARKING_STRIP_DRAWN`;
    #: :func:`flats.ingest.quadfit.strip_drawn_clear`). False everywhere but
    #: the bridge's drawn-strip reading.
    strip_drawn: bool = False
    #: The mapped permit areas the lot touches, by quadfit overlay key
    #: (:data:`CLOSER_LOOK_RESOURCE`, :func:`flats.rules.resource_overlays.permits_on`).
    #: Empty where nothing read the overlays, which is every caller but the
    #: bridge.
    resource_permits: tuple[str, ...] = ()
    #: The mapped open space the lot touches, by traced area key
    #: (:data:`flats.rules.resource_overlays.TRACED`, an area with a
    #: ``red_ruling``): RED outright (:data:`MAPPED_OPEN_SPACE`). A lot the
    #: tracing only just reaches, or only just misses -- by less than its
    #: drawn line is wide -- is in ``resource_permits`` instead.
    #: Empty for every caller but the bridge.
    open_space: tuple[str, ...] = ()
    #: The side of the largest square of open ground this plan leaves on the
    #: real lot -- off the building and its pavement, outside the front
    #: setback, off every overlay carve -- in one contiguous piece holding the
    #: zone's outdoor area amount (:func:`flats.fit.outdoor.largest_square`).
    #: Measured by the bridge per plan, only where the screen's own window
    #: could not prove the square; None where nobody measured it (no lot
    #: polygon, no front setback, no drawing), which leaves the shape a fact
    #: nobody observed rather than a miss.
    outdoor_square_ft: float | None = None
    #: The same square measured on the plan the lot shows, after every pass
    #: that may stand it elsewhere (:func:`flats.ingest.quadfit.kept_checked`,
    #: FOLLOWUPS 319). Where it is held it alone answers the check: the
    #: window's proof and ``outdoor_square_ft`` are the first placement's.
    #: None leaves those to answer.
    outdoor_square_drawn_ft: float | None = None
    #: The share, in percent, of the land between the front lot line and the
    #: front building line that the plan the lot shows paves
    #: (:func:`flats.fit.kept_plan.yard_paved_pct`, FOLLOWUPS 319), where the
    #: zone caps it (``parking_front_yard_max_pct``). It is read beside the
    #: driveway's width against the lot's and the larger is held to the cap: a
    #: plan turned along the street paves more of that land than its driveway's
    #: width says. None reads the width alone.
    front_yard_paved_pct: float | None = None
    #: The same with every part of the lot between the two lines counted, past
    #: the ends of the front lot line too, and the drive on to the street: a
    #: share within the cap whose most is over it is unanswered
    #: (``tolerated``), never a pass.
    front_yard_paved_most_pct: float | None = None
    #: Both, for a corner's street-side yard (``parking_side_street_yard_max_pct``).
    side_yard_paved_pct: float | None = None
    side_yard_paved_most_pct: float | None = None
    #: The parking's share of the worst street frontage this plan has, in
    #: percent (:func:`flats.fit.frontage.parking_share_pct`): the stalls and
    #: aisle as wide as they face each street, front, side or rear (Steph
    #: 2026-10-14, FOLLOWUPS 80(a)). Measured by the bridge on the plan it
    #: draws, only where the zone caps the parking on every street frontage
    #: (``parking_area_frontage_any_street``); None where nobody measured it,
    #: which leaves the check unrun.
    parking_frontage_share_pct: float | None = None
    #: The longest run of any one street frontage that same plan's parking
    #: faces, in feet (:func:`flats.fit.frontage.parking_share`), for a cap
    #: in feet stated beside the share (``parking_area_max_width_ft``; Oregon
    #: City 17.16.060.D.1). Measured with the share and from the same
    #: drawing; None leaves that check unrun.
    parking_frontage_run_ft: float | None = None
    #: The share and the run at the most the measuring looks allow
    #: (:func:`flats.fit.frontage.parking_share_bounded`): the looks are a
    #: foot apart, so a share counted at a cap may be over it. A count
    #: within the cap whose most is over it is unanswered (``tolerated``),
    #: never a pass. None (nobody measured the bound) reads the count alone.
    parking_frontage_share_most_pct: float | None = None
    parking_frontage_run_most_ft: float | None = None
    #: The shortest of the lot's streets, in feet: one street's run of
    #: street lot line, corner to corner (:func:`flats.fit.frontage.street_chains`).
    #: ``frontage_ft`` is the SUM of every street line, and a cap on a share
    #: of "any street lot line" (Beaverton 60.05.15.6.C) or of "the street
    #: frontage" read on any street (Steph 2026-10-14) is a share of ONE
    #: street's line: summed, a corner lot's two lines double the allowance.
    #: Where the screen cannot say which street the driveway or the court
    #: beside the building faces, the worst (shortest) is the one held to the
    #: cap (FOLLOWUPS 84). None where nothing measured the lot's streets.
    street_line_min_ft: float | None = None
    #: The longest of the lot's streets, in feet, measured as
    #: ``street_line_min_ft`` is. Where the driveway fails a share cap on the
    #: shortest and clears it on the longest, the street it takes decides,
    #: and the screen does not draw that: the cap is a question
    #: (:data:`DRIVE_STREET`). None where nothing measured the streets.
    street_line_max_ft: float | None = None
    #: The street the drawn driveway crosses, as an index into
    #: :attr:`street_lines_ft` (:func:`flats.fit.frontage.drive_street_crossed`,
    #: FOLLOWUPS 100(a)): where the cap refuses the drive on the shortest
    #: street and allows it on a longer one, the cap is read on this street
    #: instead of asked (:data:`DRIVE_STREET`). None where nothing drew the
    #: drive to one street line, which keeps the question.
    drive_street_index: int | None = None
    #: Every one of the lot's streets, in feet, measured as
    #: ``street_line_min_ft`` is, in :func:`flats.fit.frontage.street_chains`
    #: order: what a building share of each street's frontage is read
    #: against (FOLLOWUPS 109). Empty where nothing measured the streets.
    street_lines_ft: tuple[float, ...] = ()
    #: What a row of buildings loses at the two ends of each of those streets,
    #: in feet, where the zone draws its yards by the way a lot line faces
    #: (:func:`flats.fit.street_ends.end_yards`, FOLLOWUPS 399); None on a
    #: street not read so. Empty in every other zone, whose end yards are the
    #: side yard's own number.
    street_end_yards_ft: tuple[tuple[float, float] | None, ...] = ()
    #: Every one of the lot's street lines read clear across the street
    #: (:attr:`flats.geom.edges.Edge.across_clear` on every edge of every
    #: street, :func:`flats.ingest.quadfit.streets_across_clear`): no line
    #: faces an RF-RM2/RMP zone, so Portland's bar on a drive through that
    #: setback (:data:`DRIVE_SETBACK_STREET`) reaches none. False where
    #: nothing read it, which keeps the bar.
    streets_across_clear: bool = False
    #: The drawn drive lane, measured on the plan's drawing against every
    #: street line the code bars vehicle access through
    #: (:func:`flats.geom.access_setback.barred_lines`), comes within the
    #: barred setback of none (:func:`flats.ingest.quadfit.drive_setback_checked`):
    #: the drive the plan uses does not cross it, so the bar
    #: (:data:`DRIVE_SETBACK_STREET`) does not reach this plan. False where no
    #: lane was drawn or measured, which keeps the hold.
    drive_setback_lane_clear: bool = False
    #: The same streets in the same order, each measured only to where the
    #: rounded corner it shares with another street begins
    #: (:func:`flats.fit.frontage.street_lines_to_curve_ft`): a corner-lot
    #: frontage minimum the code measures "from the corner radius end point
    #: to the property corner" (Gresham, ``min_frontage_line: radius_end``).
    #: Empty where nothing measured the streets.
    street_lines_curve_end_ft: tuple[float, ...] = ()
    #: The same streets in the same order, each as ``(strict_ft, lenient_ft)``
    #: without the lines that abut the end of a street
    #: (:func:`flats.geom.stub_end.street_lines_off_end_ft`): Hillsboro
    #: 12.50.110 D.4, ``min_frontage_street_end: excluded``. None where the
    #: street ends were not read against the lines.
    street_lines_off_end_ft: tuple[tuple[float, float], ...] | None = None
    #: Each of those streets' class rank off the city's TSP map, on the same
    #: chains in the same order (:func:`flats.ingest.quadfit.street_line_ranks`;
    #: 0 the lowest, an order within one city's map). None on a street whose
    #: class was not read, or read two ways. Which street is the primary of a
    #: corner lot where the code names the highest-classed one
    #: (``building_frontage_corner``, GDC 3.0100). Empty where no map serves
    #: the lot, which leaves every street unranked.
    street_line_ranks: tuple[int | None, ...] = ()
    #: Each of those streets' transit, on the same chains in the same order
    #: (:func:`flats.ingest.quadfit.street_line_transit`): ``F`` a route TriMet
    #: flags Frequent Service runs along it, ``T`` other routes only, ``N``
    #: none, None unread. Which street is the primary frontage where the code
    #: orders it by transit, then class (``building_frontage_corner:
    #: transit_then_class``, Beaverton 60.05.15.6.A.1). ``M`` a major transit
    #: street off Clackamas Comprehensive Plan Maps 5-8a/5-8c
    #: (:mod:`flats.geom.major_transit`, ``major_transit_then_class``, ZDO
    #: 1005.02(E)(3)). Empty where nothing read it, which leaves every street
    #: unread.
    street_line_transit: tuple[str | None, ...] = ()
    #: Each of those streets' Beaverton Downtown street type off Figure
    #: 70.15.15.1, on the same chains in the same order, as ``(street type,
    #: S1 row)`` (:func:`flats.geom.street_typology.observed_typology`): the
    #: row names the share ``building_frontage_min_pct_by_street_type`` asks
    #: of that street, the type which street is the primary frontage. None on
    #: a street the figure leaves undrawn or the trace did not read surely.
    #: Empty outside Beaverton's Downtown zones.
    street_line_typology: tuple[tuple[str, str] | None, ...] = ()
    #: A proved Durham apron clearance: pass clearance after ROW and curb-return
    #: allowances, or a centerline clearance proving failure. None if unmeasured
    #: or between those bounds (:data:`DRIVEWAY_NEAR_INTERSECTION_100FT`).
    durham_apron_clearance_ft: float | None = None
    #: Driveway spacing (FOLLOWUPS 169): ``"clear"``, ``"blocked"`` or
    #: ``"unread"`` (:mod:`flats.geom.driveway_spacing`); None where nothing
    #: read it, which on a layer with spacing rules is unread.
    driveway_spacing: str | None = None
    #: The reading's short account per frontage.
    driveway_spacing_why: str = ""
    #: The court of a corner plan off the side street was stood in another
    #: spot on a drive proven to the street (:mod:`flats.ingest.side_drive`):
    #: that drive is proven again on the plan finally kept. Colours nothing.
    side_court_moved: bool = False
    #: The plan is over a cap on where its parking stands -- its share or run
    #: of a street frontage, or of a street yard's paving -- and not every
    #: layout that could keep it was tried (:func:`flats.ingest.quadfit.
    #: cap_layout_placed`): over the cap is a question, not a miss.
    cap_layout_untried: bool = False
    #: The roll's account of a lot a housing authority owns, built or bare
    #: (:data:`HOUSING_AUTHORITY_LAND`); empty on every other lot.
    owner_hold: str = ""
    #: Gresham: the lot's only street may be a Minor Access Street, whose
    #: homes nothing counts (:data:`MINOR_ACCESS_HOMES_UNCOUNTED`); False on
    #: every other lot.
    minor_access_only: bool = False
    #: Which of the lot's street lines faces a freeway, a ramp or a railroad,
    #: in words (:data:`STREET_LINE_LIMITED_WAY`); empty on every other lot.
    limited_way: str = ""
    #: The building's share of each street's frontage on the drawn plan,
    #: percent, in the same order (:func:`flats.fit.frontage.building_runs`):
    #: the building seen from the street within the maximum front setback.
    #: Measured by the bridge only where the zone asks a share
    #: (``building_frontage_min_pct``); None where nobody measured it, which
    #: holds the lot out of GREEN.
    building_frontage_pct: tuple[float, ...] | None = None
    #: The same shares at the least the measuring looks allow
    #: (:func:`flats.fit.frontage.building_runs_bounded`, FOLLOWUPS 195): a
    #: share counted at a minimum may be under it. A count that meets the
    #: minimum whose least does not is unanswered (``tolerated``), never a
    #: pass. None (nobody measured the bound) reads the count alone.
    building_frontage_least_pct: tuple[float, ...] | None = None
    #: Distances to transit, feet, as ``(measure, ft)`` pairs
    #: (:data:`flats.rules.model.TRANSIT_MEASURES`), measured once per
    #: transit release by :mod:`flats.ingest.transit` and read by the rules
    #: that band on them. Empty where nothing measured the lot, which leaves
    #: every such band unplaceable rather than "far from transit".
    transit_ft: tuple[tuple[str, float], ...] = ()
    #: How far a fire hose walks from the street to the farthest point of
    #: this plan's first-storey walls (:func:`flats.fit.fire.route_ft`,
    #: FOLLOWUPS 28), feet. Measured by the bridge on the plan it draws.
    #: ``fire_route_tried`` with no number means the plan was there and no
    #: route reached it -- unobserved, held out of GREEN; neither set means
    #: nobody measured (every caller but the bridge), and the check goes
    #: unrun.
    fire_route_ft: float | None = None
    fire_route_tried: bool = False
    #: The drawn building's distance from each of the lot's streets
    #: (FOLLOWUPS 147), in :func:`flats.fit.frontage.street_chains` order, as
    #: ``(front, near_ft, far_ft, slack_ft)``: whether the street is the
    #: plan's front lot line (False: a street side); the building's nearest
    #: point; the far end of the wall that faces that street; both measured
    #: from the street line less the right-of-way strip the envelope gave up
    #: there (:attr:`flats.geom.edges.Edge.dedication_ft`); and how much
    #: nearer a lenient reading could measure it (a sidewalk easement the
    #: code may measure from, ``QuadfitLot.sidewalk_easement_ft``). Measured
    #: by the bridge where the zone states a maximum front setback;
    #: ``front_max_tried`` with nothing here means the bridge looked and had
    #: no fitting building or no street line -- unobserved, held out of
    #: GREEN; neither set means nobody measured (every caller but the
    #: bridge), and the check goes unrun.
    front_max_streets: tuple[tuple[bool, float, float, float], ...] | None = None
    front_max_tried: bool = False
    #: Which of ``front_max_streets`` a maximum the code holds only on a
    #: transit street or in a Pedestrian District may reach
    #: (``setback_front_max_streets: transit_or_district``, Portland Table
    #: 120-4; :func:`flats.geom.pdx_transit.front_max_reach`), one per street
    #: in the same order; None where the city's maps do not read the lot, and
    #: every street is held. ``front_max_reach_hidden``: a lot line nothing
    #: calls a street line has a transit or unclassified segment abreast of
    #: it, a street the maximum may reach and nothing measured -- held out
    #: of GREEN.
    front_max_reach: tuple[bool, ...] | None = None
    front_max_reach_hidden: bool = False
    #: The streets ``front_max_reach`` marks are the ones the code owes with
    #: no choice of street left to the applicant
    #: (``setback_front_max_streets: transit_or_district_settled``, PCC
    #: 33.120.220.C.1.b-c, and ``transit_else_one``, 33.130.215.C.2.c-d;
    #: :func:`flats.ingest.quadfit.front_max_settled`): a miss there fails
    #: rather than holds.
    front_max_settled: bool = False
    #: The drawn building's nearest distance from each side lot line, one per
    #: unbroken run of side-class lot line, in the order the lot ring meets
    #: them (:func:`flats.ingest.quadfit.side_max_gaps`). Measured by the
    #: bridge on the plan's final drawing where the zone states a maximum
    #: side setback; ``side_max_tried`` with nothing here means it looked and
    #: had no fitting building -- held out of GREEN; neither set means nobody
    #: measured, and the check goes unrun, as for the front maximum.
    side_max_gaps: tuple[float, ...] | None = None
    side_max_tried: bool = False
    #: The drawn building's nearest distance, at right angles from any of its
    #: outside walls that carry openings, to a side or rear lot line
    #: (:func:`flats.ingest.quadfit.wall_opening_gap`, FOLLOWUPS 186, 226):
    #: street and alley lines are measured to their centre line by the
    #: building code and never count. Measured by the bridge, on the plan's
    #: final drawing: every wall where the zone asks for glass on every
    #: non-street facade, the two door walls everywhere else (FOLLOWUPS 226);
    #: ``wall_opening_tried`` with nothing here
    #: means it looked and had no fitting building -- held out of GREEN;
    #: neither set means nobody measured, and the check goes unrun.
    wall_opening_gap_ft: float | None = None
    wall_opening_tried: bool = False
    #: The drawn building's nearest distance to a street line (front or
    #: street side, never an alley), less the road strip the lot gives up
    #: there and any sidewalk easement it carries
    #: (:func:`flats.ingest.porch.porch_gap`). Measured by the bridge, on the
    #: plan's final drawing, where the zone asks a front porch of a home that
    #: near (``front_porch_within_ft``); ``front_porch_tried`` with nothing
    #: here means it looked and had no fitting building -- held out of GREEN;
    #: neither set means nobody measured, and the check goes unrun.
    front_porch_gap_ft: float | None = None
    front_porch_tried: bool = False
    #: How the city's transit map reads each of ``front_max_streets``, in the
    #: same order: ``transit``, ``clear`` or ``maybe``
    #: (:func:`flats.geom.pdx_transit.front_max_classes`), where the zone
    #: holds its maximum front setback only on a transit street
    #: (``transit_or_district``); None where nothing measured it or the map
    #: does not reach the lot. Read by a porch owed only beside a transit
    #: street (``front_porch_streets: transit``, Sandy 17.82.10;
    #: :func:`_front_porch_depth`).
    front_max_classes: tuple[str, ...] | None = None
    #: The lot's named streets are two, and one unbroken run of lot line turns
    #: from one onto the other (:func:`flats.ingest.quadfit.front_max_corner`).
    #: A corner whatever the angle between them, where ``corner`` -- the
    #: 45-degree test on the lot's two longest directions -- cannot see it. A
    #: line measured beside them with no name read does not make it three: its
    #: miss is a question already (:func:`flats.ingest.quadfit.front_max_streets`).
    front_max_corner: bool = False
    #: Which of ``front_max_streets`` a commercial maximum held on the streets
    #: of the highest transit street classification is owed on, where the
    #: city's map settles it on a through lot or a site on three or more
    #: streets (:func:`flats.ingest.quadfit.front_max_highest`, PCC
    #: 33.130.215.C.2.c); None elsewhere, which leaves ``corner_every``'s
    #: non-corner lot ``unheld``.
    front_max_highest: tuple[bool, ...] | None = None
    #: The same route with the hose measured from the near curb itself
    #: rather than 10 ft out from it (:data:`flats.fit.fire.READINGS`,
    #: FOLLOWUPS 29). Measured only where the route misses and a curb or
    #: width is published for the street; read only to flag a lot red on
    #: the stricter reading alone (FIRE-HOSE-START), never as a pass.
    fire_route_curb_ft: float | None = None
    #: The same route with every existing dead end the register releases
    #: driven to its end (:attr:`flats.fit.fire_roads.Piece.free`,
    #: FOLLOWUPS 168). Set only where the route misses and this reaches: the
    #: lot is held YELLOW with FIRE-DEAD-END (Steph 2026-11-10: "Yellow."),
    #: never cleared on it.
    fire_route_freed_ft: float | None = None
    #: The same route with the streets too narrow for the road and its
    #: curbs, or recorded as paved under the road's width, driven as well
    #: (:attr:`flats.fit.fire_roads.Piece.row`). Set only where the route
    #: misses on both readings above. Where this reaches, the lot is held
    #: YELLOW with FIRE-NARROW-STREET (Steph 2026-11-10: "Very narrow,
    #: yes."), never cleared on it.
    fire_route_row_ft: float | None = None
    #: The same route with the streets the city's record alone calls gravel or
    #: impassable driven, as if paved since
    #: (:attr:`flats.fit.fire_roads.Piece.gravel`, FOLLOWUPS 540). Set only
    #: where the code's reading and the dead-end one miss and this reaches: the
    #: lot is held YELLOW with FIRE-GRAVEL-STREET, never cleared on it.
    fire_route_gravel_ft: float | None = None
    #: The same route with the engine stood on the wide main road a public
    #: street line faces across a right-of-way wider than
    #: :data:`flats.fit.fire.MAX_GAP_FT` (quadfit s4's wide-road street
    #: line, 2026-11-18: its centre line within 150 ft, nothing private, no
    #: freeway, ramp or railroad between), the hose started where the
    #: code's reading starts it -- 10 ft out from the near curb, the road's
    #: middle where no curb or width is measured. Set only where the route
    #: misses on every reading above and this reaches: the fire check is
    #: made on it (:func:`flats.ingest.quadfit._wide_road_read`; Steph
    #: 2026-11-19: "wide main road, I'm good with green") and
    #: FIRE-WIDE-ROAD marks it.
    fire_route_wide_ft: float | None = None
    #: The same route with the truck on the street as the strip this lot
    #: gives up will widen it (:mod:`flats.ingest.widened_street`, FOLLOWUPS
    #: 380). Set only where the route misses on every reading of today's
    #: street and this reaches: the lot is held YELLOW with
    #: FIRE-WIDENED-STREET, never cleared on it.
    fire_route_widened_ft: float | None = None
    #: How far the centre line of the wide road the engine stands on runs
    #: from the lot's street line, in feet (FIRE-WIDE-ROAD's note).
    fire_wide_gap_ft: float | None = None
    #: The fire check stands on an engine stood on a state highway (RLIS
    #: TYPE 1200) the lot meets across a wide right-of-way: on the points of
    #: a wide-road street line that fall inside 50 ft of it, or past them.
    #: It counts as any wide main road does (Steph 2026-11-19: "The fire
    #: chief makes the call, but I'd say it's green"); FIRE-WIDE-ROAD names
    #: it. Never holds a lot.
    fire_on_state_road: bool = False
    #: A reading of the route reaches only with the engine stood on a wide
    #: road that has a second road line close beyond it (a divided highway's
    #: other carriageway, a frontage road): not told from a freeway, so the
    #: lot is held YELLOW with FIRE-ROAD-UNCLEAR, never cleared on it.
    fire_road_unclear: bool = False
    #: The route that reading reaches on, where the code's own reading
    #: misses (FIRE-HOSE-VALIDATE names it past 150 ft, FOLLOWUPS 215 F6);
    #: None where the code's reading reaches or nothing was measured.
    fire_route_unclear_ft: float | None = None
    #: The lot's street lines are one street that bends, read as one front
    #: where its code states no corner test (:data:`CORNER_READ_AS_BEND`,
    #: :func:`flats.ingest.quadfit.read_as_bend`). Set by the bridge.
    corner_read_as_bend: bool = False
    #: ``(measured angle, ceiling)`` when the lot's curve clause measured
    #: within a degree of its ceiling and the lot was read as a bend
    #: (:func:`flats.ingest.quadfit.curve_on_the_line`). Set by the bridge.
    curve_on_the_line: tuple[float, float] | None = None
    #: A through lot whose code leaves the front to the planning manager,
    #: screened with each street line a front (:data:`THROUGH_FRONT_GUESSED`,
    #: :func:`flats.geom.corner.through_guessed`). Set by the bridge.
    through_front_guessed: bool = False
    #: Inside an urban growth boundary: True, False, or None where nothing
    #: said. Set by the bridge -- an incorporated city's lot is inside its
    #: own city's boundary (Goal 14 draws every UGB round its city), and an
    #: unincorporated lot is read against Metro's (quadfit s2; s3 drops one
    #: outside it). Only True lets ORS 197A.400 reach the lot
    #: (:func:`clear_objective_reaches`); None is the conservative silence.
    inside_ugb: bool | None = None
    #: How the lot was made, read off the county's legal description
    #: (:mod:`flats.ingest.plats`): ``"platted"`` (a recorded subdivision or
    #: partition plat older than middle housing land divisions), ``"mhld"``,
    #: ``"unplatted"`` (acres, or part of a lot) or ``"unread"``; None where
    #: nothing was read. Only ``"platted"`` passes Washington County's
    #: standard-plat gate (``type_i_standard_plat_required``, FOLLOWUPS 83).
    #: Set by the bridge, for Washington County lots only.
    plat_origin: str | None = None
    #: The ground on this lot steeper than Steph's slope ruling allows
    #: building or parking on (``flats/config/slope.yaml``,
    #: :meth:`flats.fit.slope.Terrain.steep`), square feet, and the
    #: elevation model that read it. The bridge takes that ground off the
    #: envelope and the court's ground before the fit is searched. None
    #: where nothing measured the lot.
    steep_sqft: float | None = None
    steep_source: str | None = None
    #: The fit missed on the ground left once the steep ground is taken off,
    #: and the lot without that cut does not miss it: the slope is what
    #: eliminates the lot (:data:`STEEP_GROUND`). Set by the bridge.
    steep_blocks: bool = False
    #: The steep ground, read on the coarse 10 m model alone, would have
    #: eliminated the lot, and the bridge screened it with that ground left
    #: on (:data:`CLOSER_LOOK_STEEP_COARSE`, FOLLOWUPS 49(h)).
    steep_unconfirmed: bool = False
    #: The fall across the plan's drawn building and court, percent: the
    #: plane fitted to the ground under them (:meth:`flats.fit.slope.
    #: Terrain.grade`), and the model that read it. ``site_grade_tried``
    #: with no number: the bridge looked and no model covered the pad --
    #: unobserved. Neither set: nobody measured, and nothing is checked.
    site_grade_pct: float | None = None
    site_grade_source: str | None = None
    site_grade_tried: bool = False
    #: The fall across the ground under the plan's drawn drive (its
    #: ``lane``), percent, read the same way as ``site_grade_pct``, against a
    #: stated maximum driveway grade (``driveway_max_grade_pct``, Beaverton
    #: EDM 210.21.G). ``drive_grade_tried`` with no number: a lane was drawn
    #: and no model covered it. Neither set: no lane, or nobody measured.
    drive_grade_pct: float | None = None
    drive_grade_tried: bool = False
    #: The ground along the whole drawn drive, from the lot's street line to
    #: the court (:func:`flats.fit.drive_grade.drive_line`), as ``(station,
    #: elevation)`` pairs in feet off the 1 m model
    #: (:meth:`flats.fit.slope.Terrain.profile`; lane drive-grade,
    #: 2026-12-10). Read first where held: the steepest run along it, its
    #: average and its last stretch against the caps the code states. None:
    #: the 1 m model did not cover the drive, and ``drive_grade_pct`` (the
    #: plane under the drive, 10 m model) answers alone.
    drive_profile: tuple[tuple[float, float], ...] | None = None
    #: How steeply the ground falls ACROSS the drawn drive, percent: the
    #: plane under the drive's whole length less its fall along it (the
    #: profile's average). No code caps it; over the drive's stated grade it
    #: is a note, DRIVE-CROSS-SLOPE (a retaining wall or a cut to price),
    #: never a hold (coordinator call 2026-12-10-drive-cross-slope-green-
    #: with-flag). None: no profile, or no plane read.
    drive_cross_pct: float | None = None
    #: The yard every street line was held to for a utility easement the
    #: code forbids building on and nobody maps, feet (Steph 2026-10-01,
    #: ``flats/config/easements.yaml``): the bridge floors the street yards
    #: of the envelope at it (:func:`flats.fit.easement.floored`). Read here
    #: only to flag the plan UTILITY-EASEMENT-ASSUMED. None everywhere the
    #: ruling was not applied.
    easement_street_ft: float | None = None
    #: Square feet of each measured deduction a city's net area may take off
    #: this lot -- floodplain, the mapped resource overlays -- keyed as
    #: :data:`flats.rules.net_area.MEASURED` names them, from quadfit's s5o
    #: (:func:`flats.rules.net_area.measured_deductions`). None where nothing
    #: measured the lot, and a key missing where that one deduction was not:
    #: either way a rate on a net acre keeps to the gross-area bound.
    net_deductions: Mapping[str, float] | None = None
    #: Area in the setbacks-resolved envelope; None where nobody measured it.
    #: Used only for the minimum-FAR more-pods test, as an area-only upper
    #: bound that ignores parking, separation and shape.
    buildable_area_sqft: float | None = None
    #: Runs of lot line quadfit measured on a private road or drive
    #: (:attr:`flats.geom.edges.Edge.road_private`). Used for driveway access
    #: frontage only where no street line was measured.
    private_drive_lines_ft: tuple[float, ...] = ()
    #: The bridge's fit on the stricter parking line buffer failed; preserved
    #: through later screen passes that refresh other lot measurements.
    parking_setback_doubt_failed: bool = False
    #: The bridge checked the drawn court against each applicable lot line.
    #: When true, that per-line result replaces the fit-only approximation.
    parking_setback_doubt_checked: bool = False
    #: The drawn court misses the rear yard measured from the line opposite the
    #: front, which the setback classes may call a side when it runs slanted
    #: (:func:`flats.ingest.quadfit.rear_court_checked`). False where nothing
    #: measured it, which is every caller but the bridge. Holds the lot out of
    #: GREEN and moves no setback.
    rear_court_short: bool = False
    #: The drawn plan stands in the Springwater Corridor's strip
    #: (:data:`SPRINGWATER_STRIP`), or nothing drew it clear, on a lot whose
    #: abutting line the bridge measured (:func:`flats.geom.springwater.strip`).
    #: False where nothing measured it: the lot's own fact then holds it.
    corridor_strip_failed: bool = False
    #: The drawn court stands between the building and a line whose yard it
    #: may not use -- a front lot line, a private road, every street where the
    #: code bans parking between the building and the street
    #: (:func:`flats.ingest.quadfit.court_yard_lines`) -- and no placement
    #: the drawing tried keeps it out (:func:`flats.ingest.quadfit.
    #: court_yard_checked`; Steph 2026-11-08). False where nothing measured
    #: it. Holds the lot out of GREEN; the fit is not undone.
    court_front_yard: bool = False
    #: Some point of the drawn building's door faces stands further than
    #: ``vehicle_access_to_entrance_max_ft`` from the drawn lane and court in
    #: a straight line, or nothing was drawn to measure (:func:`flats.ingest.
    #: quadfit.doors_far_from_vehicle`; Canby CMC 16.10.070(B)(4),
    #: clack-gaps-1204). False where the rule is not held or nothing ran.
    #: Holds the lot out of GREEN; never RED.
    doors_far_from_vehicle: bool = False
    #: The court leans on a rear alley that runs only PART of the rear line
    #: as its aisle, and the drawing kept stands it off the covered stretch
    #: (:func:`flats.ingest.quadfit.alley_court_checked`; Steph 2026-09-28,
    #: FOLLOWUPS 3(c)). False where nothing measured it. Holds the lot out of
    #: GREEN; the fit is not undone.
    alley_court_off_stretch: bool = False
    #: The drawn court opens a stall off the drive within
    #: ``parking_drive_clear_ft`` of the street the drive leaves by -- it runs
    #: alongside the drawn lane there, or meets the street with no lane --
    #: or no fitting drawing showed where the stalls stand
    #: (:func:`flats.ingest.quadfit.drive_throat_checked`; Wilsonville PWS
    #: 201.2.23(m), Steph 2026-12-08). False where the field is not held or
    #: nothing measured it. Holds the lot out of GREEN; the fit is not undone.
    court_in_drive_throat: bool = False
    #: The court's ground is the lot less the carve, not the lot less every
    #: yard but the rear: the envelope is quadfit's and FLATS could not name
    #: the yards (:attr:`flats.ingest.quadfit.Envelope.yards_read`; FOLLOWUPS
    #: 33(c)), so the court the fit passed may stand in a front or side yard.
    #: Holds the lot out of GREEN. False where nothing measured it.
    court_ground_unread: bool = False
    #: Site facts a traced area answers (``drawn_areas``) whose line cuts
    #: through this lot, so the fact is unanswered -- kept only for the areas
    #: no standard's lever reaches (:data:`AREA_REVIEWS`, :data:`AREA_FLAGS`),
    #: whose rule the screen applies itself. Every other drawn fact left
    #: unanswered holds the lot through its lever (FOLLOWUPS 188). Empty
    #: where nothing was traced, or nothing cut.
    drawn_cut: tuple[str, ...] = ()
    #: Why the corner clear-vision area holds this lot out of GREEN
    #: (:data:`SIGHT_CORNER_CURB` or :data:`SIGHT_CORNER_UNSETTLED`; or flags
    #: it on a GREEN, :data:`SIGHT_CORNER_ENGINEER`), set by
    #: the bridge when the fit stands only on the smaller of the two areas
    #: (:mod:`flats.geom.sight_triangle`). None: clear, or not checked.
    sight_corner_doubt: str | None = None
    #: The drive's clear-vision area reaches the drawn building
    #: (:data:`SIGHT_DRIVEWAY`), or, where the city's zone is a note only,
    #: :attr:`sight_driveway_note` (:data:`SIGHT_DRIVEWAY_NOTE`).
    sight_driveway_doubt: bool = False
    #: A drive is drawn and its mouth is on no street line known, so its
    #: clear-vision area was not measured (:data:`SIGHT_DRIVEWAY_UNREAD`).
    sight_driveway_unread: bool = False
    sight_driveway_note: bool = False
    #: The drive's clear-vision area misses the building on the road's recorded
    #: pavement width, and would reach it with the curb at the lot line
    #: (:data:`SIGHT_CURB_RECORDED`): noted, never held.
    sight_curb_recorded: bool = False
    #: The drive's clear-vision area, one the city engineer sizes case by
    #: case (an ``engineer_set`` driveway rule), reaches the drawn building:
    #: flagged on a GREEN, never held (:data:`SIGHT_DRIVEWAY_ENGINEER`).
    sight_driveway_engineer: bool = False
    #: The drawn court (a rule with ``vehicles``) or lane (``driveways``)
    #: reaches the corner clear-vision area at its largest
    #: (:data:`SIGHT_CORNER_PARKING`).
    sight_corner_parking: bool = False
    #: The code the sight area was read from, for the flag.
    sight_cite: str | None = None
    #: The drawing finally kept stands the building with its door face more
    #: than :data:`flats.score.paper.ENTRANCE_TURN_DEG` off every street,
    #: though the fit itself faced one: a later step (the court's turn, the
    #: hose's, the flatter spot's, the maximum front setback's) drew it at
    #: another angle (:func:`flats.ingest.quadfit.entrance_drawn_checked`;
    #: rel4, FOLLOWUPS 153 with 142). Read only where the entrance standard
    #: is unsettled, as the fit's own turn is. False where nothing measured it.
    entrance_drawn_turned: bool = False
    #: The code makes the doors face a street and the pod missed its fit
    #: facing one, so the lot was searched again with the doors free to face
    #: a side yard (:func:`flats.ingest.quadfit.side_door_checked`, Steph
    #: 2026-11-10): the street-facing fit's (observed, threshold) feet, which
    #: the flag ENTRANCE-SIDE-DOOR reports. Holds the lot out of GREEN
    #: (:data:`CLOSER_LOOK_ENTRANCE_SIDE`). None on every other screen.
    entrance_side_fit: tuple[float, float] | None = None
    #: That second search stands a front door on the building's street end
    #: (:mod:`flats.ingest.end_door`; Steph 2026-12-27): the building is end-on,
    #: the end home's front door on its 25 ft wall. Passes the street-door rule
    #: where the place's text takes one front door on the building
    #: (:func:`flats.rules.end_door.read`), held YELLOW elsewhere.
    end_door: bool = False
    #: The lot area the road strips take where the code states a distance to
    #: the street's centre line (:func:`flats.geom.dedication.strip_sqft`,
    #: FOLLOWUPS 77). The minimum lot area and the coverage cap are measured
    #: on the lot less it (:attr:`kept_sqft`); zero -- the default -- where no
    #: strip is owed or nothing measured one.
    dedicated_sqft: float = 0.0

    @property
    def kept_sqft(self) -> float:
        """The lot area left once the road strip is handed over, never below
        one square foot (a lot the strips swallow fails every area check
        rather than dividing by zero)."""
        return max(self.lot_sqft - self.dedicated_sqft, 1.0) if self.dedicated_sqft > 0 else self.lot_sqft

    @property
    def cap_frontage_ft(self) -> float | None:
        """The street frontage a share-of-frontage cap is read against.

        The shortest street line where the streets were measured; the summed
        ``frontage_ft`` where the lot has one street; None on an unmeasured
        corner lot, whose sum would read the cap across two streets -- the
        lenient reading, so the cap there is unchecked rather than passed.
        """
        if self.street_line_min_ft is not None:
            if self.frontage_ft > 0.0:
                return min(self.street_line_min_ft, self.frontage_ft)
            return self.street_line_min_ft
        if self.corner:
            return None
        return self.frontage_ft

    @property
    def landlocked(self) -> bool:
        return self.geometry is GeometryTier.landlocked

    @property
    def alley(self) -> Alley | None:
        if not (self.alley_at_rear or self.alley_at_side):
            return None
        return Alley(
            self.alley_width_ft,
            at_rear=self.alley_at_rear,
            at_side=self.alley_at_side,
            rear_whole=self.alley_at_rear and self.alley_rear_whole,
            rear_run_ft=self.alley_rear_run_ft if self.alley_at_rear else None,
            endwise=self.alley_at_rear and self.alley_endwise,
        )


@dataclass(frozen=True, slots=True)
class Screening:
    """One (lot × design) answer, with everything behind it."""

    triage: Triage
    checks: tuple[CheckResult, ...] = ()
    #: Blocking checks, tightest shortfall first. The head is the constraint
    #: worth arguing about, and the histogram of heads is how a rule quietly
    #: costing thousands of lots becomes visible.
    binding: tuple[CheckResult, ...] = ()
    #: Non-check reasons: unverified rules, unreadable geometry, gaps.
    reasons: tuple[str, ...] = ()
    #: Standards the code may impose that nothing encoded supplies.
    unchecked: tuple[str, ...] = ()
    #: Checks whose observed value is a favourable approximation.
    optimistic: tuple[str, ...] = ()
    #: Feet of margin on the fit check, kept out front because it is the
    #: number a developer argues with — so it is the check's slack, which
    #: counts the parking court and the orientation the pod actually stood in,
    #: not the raw geometry's, which counts neither.
    fit_slack_ft: float | None = None
    #: Stalls the colour was charged for: the design's floor (one per home),
    #: raised to the zone's legal minimum, cut to its cap. 0 for a design
    #: with no court.
    stalls_charged: int = 0
    #: How many stalls the lot seats, floor to the design's preferred count
    #: (or the zone's cap), in one row behind the building at the depth the
    #: parking needs, or beside it where the code allows a court there
    #: (:func:`seats`). The number beside the colour, never inside it -- Steph
    #: 2026-09-18, *"same as the county map. 4 is enough to sell"*: a lot
    #: seating four is green on parking, and this says whether it seats
    #: six or eight. 0 where not even the floor holds; ``None`` where the fit
    #: was built without looking (:attr:`flats.fit.rectangle.Fit.stalls`).
    stalls_seated: int | None = None
    #: Which of the design's bands ``stalls_seated`` lands in -- ``minimum``,
    #: ``target`` or ``preferred``, the county map's own names -- and
    #: ``None`` where there is no count to band or the count is under the
    #: design's floor (a cap cut it, and ``parking_cap`` says so).
    parking_band: str | None = None
    #: The fit is inside the measurement's own step either way: it clears by
    #: no more than the ``fit_ft`` tolerance, or misses by no more than it.
    #: Steph, 2026-09-25: *"plus or minus 6 in it goes into the green
    #: category. Every acquisition is going to have a survey anyways.
    #: However, some sort of flag to be brought to the human's attention
    #: when they're reviewing green lots for acquisition."* A miss inside the
    #: tolerance therefore no longer holds a lot out of GREEN on its own; it
    #: carries this flag instead, and so does a pass as thin. The county's
    #: lot lines are good to about a foot, so the lot's survey decides it,
    #: and a colour that flipped on the next map's redraw would be noise.
    tight_fit: bool = False
    #: Rules the code states that nothing here checks and that, by Steph's
    #: ruling, must not hold the lot out of GREEN: named beside the colour
    #: and never inside it (:func:`warnings_for`). Not ``reasons``, which
    #: say why a lot is NOT green.
    warnings: tuple[str, ...] = ()
    #: Every unknown behind this answer, one per question
    #: (:mod:`flats.score.flags`): what the flag plan's colour reads. Raised
    #: on every path, whatever the colour, so a red lot still shows what a
    #: pod change could bring back into question.
    flags: tuple[Flag, ...] = ()
    #: Every confirmed standard this lot misses with this design -- all of
    #: them, not the first -- each with the path round it the code offers,
    #: logged and not taken (Steph 2026-10-02: no variances).
    binds: tuple[Bind, ...] = ()

    #: The blocker that most explains the outcome — largest proportional
    #: shortfall, not the tightest. This is what the rule-cost ledger counts;
    #: `binding` is the human work queue.
    dominant: str | None = None

    #: What clearing this lot would take: the deepest approval any failing
    #: check needs. Populated whatever the colour, so a lot held in UNKNOWN by
    #: an unrelated gap still shows the application it would need.
    ask: Tier = Tier.as_of_right
    #: One entry per failing check: which procedure covers it, and whether
    #: anybody has read the chapter granting that procedure.
    relief: tuple[ReliefOutcome, ...] = ()

    @property
    def head(self) -> str | None:
        """The tightest blocker: what is nearly solved on this lot."""
        return self.binding[0].check if self.binding else None

    @property
    def needs_ask(self) -> bool:
        return self.ask.needs_ask

    @property
    def colour(self) -> Colour:
        """The flag plan's colour: red on a bind, yellow on a flag at the
        rule set's line, else green (:func:`flats.score.flags.colour`).
        Derived, never stored as an input; ``triage`` is the colour from
        before flags, kept for the reconciliation."""
        return _colour(self.binds, self.flags)

    @property
    def margins(self) -> tuple[CheckResult, ...]:
        """Every check this lot passes with this design, each with the room
        it had to spare (``slack``), for the pod design report (FOLLOWUPS
        37(ii)). Derived from ``checks``, never an input to the colour."""
        return _passing(self.checks)


def _coverage_allowed_sqft(rules: ZoneResolution, lot_sqft: float) -> tuple[float | None, str]:
    """Maximum building footprint, from a flat percentage or a tiered table."""
    curve = rules.get("coverage_curve")
    if curve:
        allowed = None
        for floor, base, pct_over in curve:
            if lot_sqft >= floor:
                allowed = base + (lot_sqft - floor) * pct_over / 100.0
        if allowed is not None:
            return allowed, "coverage_curve"
    pct = rules.get("max_coverage_pct")
    if pct is not None:
        return lot_sqft * pct / 100.0, "max_coverage_pct"
    return None, ""


def warnings_for(rules: ZoneResolution) -> tuple[str, ...]:
    """What the lot page should ask a person to check, colour aside.

    One today: :data:`SOLAR_SHADE` where the zone's height is capped by the
    shade the building casts north (``solar_shade_limit``). Read whether or
    not the rules are signed, so a draft zone's lot shows it too.
    """
    return (SOLAR_SHADE,) if rules.get("solar_shade_limit") is True else ()


def covered_parking_check(
    rules: ZoneResolution, design: Design, policy: SlackPolicy, where: str | None = None
) -> CheckResult | None:
    """One covered stall a unit, against the cover the design builds.

    Cornelius asks "One covered parking space ... for each dwelling unit" in
    every residential zone, and the pod parks in an open court with nothing
    over it (Steph, 2026-10-01), so where a layer says the requirement holds
    for this building the lot misses it by every unit. Only a design parked
    under its own floor (``tuck_under``) provides cover. A layer states False
    where state law forbids the requirement -- OAR 660-046-0220(2)(e)(D), a
    quadplex in a Large City -- and False or silence runs nothing.
    """
    if rules.get("parking_covered_required") is not True:
        return None
    covered = (
        math.ceil(round(design.stalls_required, 6))
        if design.parking.config is ParkingConfig.tuck_under
        else 0
    )
    return policy.evaluate(
        "covered_parking",
        float(covered),
        float(design.units),
        is_maximum=False,
        jurisdiction=where,
    )


_PRIVATE_DRIVE_CAP_JURISDICTIONS = frozenset({
    "or/clackamas/happy-valley",
    "or/washington/beaverton",
    "or/washington/sherwood",
})


def _drive_street_cap_line(rules: ZoneResolution, lot: LotFacts) -> float | None:
    """The street line the drawn driveway crosses, bounded by the lot's
    frontage as :func:`_driveway_cap_frontages` bounds it, where the code
    lets the drive take that street (FOLLOWUPS 100(a)); None otherwise.

    A code that names no street (or ``any``) lets the drive take whichever
    it crosses. One that sends it to the lowest-class street
    (``lowest_class``, or the ``front`` :func:`flats.geom.street_class.measured_access`
    makes of it) lets it take the crossed street only where every street is
    ranked and the crossed one is the lowest: the drawing picks a street,
    the code picks the street, and an unranked lot keeps its question. A
    side-street rule (``side``) keeps it too: the drawing does not say which
    street the building faces.
    """
    index = lot.drive_street_index
    lines = lot.street_lines_ft
    if index is None or not 0 <= index < len(lines) or lines[index] <= 0.0:
        return None
    access = rules.get("corner_access_street")
    if access in ("lowest_class", "front"):
        ranks = lot.street_line_ranks
        if len(ranks) != len(lines) or any(r is None for r in ranks):
            return None
        if ranks[index] != min(r for r in ranks if r is not None):
            return None
    elif access not in (None, "any"):
        return None
    limit = lot.frontage_ft if lot.frontage_ft > 0.0 else None
    return min(lines[index], limit) if limit is not None else lines[index]


def _driveway_cap_frontages(rules: ZoneResolution, lot: LotFacts) -> tuple[float, ...]:
    """Lines the driveway frontage cap can apply to, bounded by lot frontage."""
    limit = lot.frontage_ft if lot.frontage_ft > 0.0 else None

    def bounded(length: float) -> float:
        return min(length, limit) if limit is not None else length

    lines = tuple(
        (index, bounded(length))
        for index, length in enumerate(lot.street_lines_ft)
        if length > 0.0
    )
    # The lines a private drive makes a street of, each already held to its
    # own reading's frontage (flats.ingest.quadfit.drive_lines_ft). On a
    # reading without the doubtful drive lines they are the most the drive's
    # frontage can be, and stand beside the measured lines as alternatives:
    # a larger alternative can only turn a miss into a question, never a pass
    # (held bound hv_cap2, 22E01DD03100, 2026-11-05).
    private_lines = (
        tuple(length for length in lot.private_drive_lines_ft if length > 0.0)
        if rules.jurisdiction in _PRIVATE_DRIVE_CAP_JURISDICTIONS
        else ()
    )
    if lines:
        ranks = lot.street_line_ranks
        if (
            rules.get("corner_access_street") == "lowest_class"
            and len(ranks) == len(lot.street_lines_ft)
            and all(ranks[index] is not None for index, _ in lines)
        ):
            lowest = min(ranks[index] for index, _ in lines if ranks[index] is not None)
            lines = tuple(
                (index, length)
                for index, length in lines
                if ranks[index] == lowest
            )
        return tuple(length for _, length in lines) + private_lines

    # Alone, a drive line is the line the cap is checked on and can pass it,
    # so it stays held to the lot's frontage as before.
    if private_lines:
        return tuple(bounded(length) for length in private_lines)

    frontage = lot.cap_frontage_ft
    if frontage is None:
        return ()
    longest = lot.street_line_max_ft
    return (bounded(frontage),) if longest is None else (bounded(frontage), bounded(longest))


def _side_share_met(
    rules: ZoneResolution, lot: LotFacts, drive_ft: float, side_share: float, front_share: float | None
) -> float | None:
    """The paving across a corner lot's side street, in feet of its longest
    street, where a drive too wide for the shortest street's share and within
    the longest's is shown to meet the caps (Portland 33.266.120.C.1.b, FOLLOWUPS
    654); None where nothing shows it, which leaves the check unanswered.

    Shown by the code's names: with two streets and the shorter named the front
    ("On a corner lot, the front lot line is the shortest of the lot lines that
    abut a street", ``portland/33.910/33.910.030.txt#L537``), the longer is the side
    street, so a drive within the side share of the longer and the front share of
    the shorter is within its cap whichever it crosses. Where the plan's own paving
    was measured (:attr:`LotFacts.side_yard_paved_most_pct`), the larger counts, and
    paving over the share is never shown to meet it."""
    least, most = lot.street_line_min_ft, lot.street_line_max_ft
    paved = lot.side_yard_paved_most_pct or 0.0
    if (
        least is None
        or most is None
        or paved > side_share
        or rules.get("front_lot_line_corner") != "shortest"
        or len(lot.street_lines_ft) != 2
        or front_share is None
        or drive_ft > front_share / 100.0 * least
    ):
        return None
    return max(drive_ft, paved / 100.0 * most)


def frontage_readings(rules: ZoneResolution, lot: LotFacts) -> tuple[float | None, float | None]:
    """The lot's street frontage on the strictest and on the most lenient
    reading of the code's minimum, in feet (FOLLOWUPS 175). None where that
    reading went unmeasured.

    A lot with one street has one frontage, and both are ``frontage_ft``.
    With more than one street (a corner, a through lot) the minimum was read
    against every street line added together, and most codes state it as
    one street's (Gresham's corner row, "from the corner radius end point to
    the property corner"). So, by what the code says:

    * ``min_frontage_one_street`` -- owed on ANY one street ("at least 90
      feet of frontage on a street", PCC 33.120.206.C.1): the longest street,
      on both readings.
    * ``min_frontage_line: front`` -- owed on the front line ("Minimum Front
      Lot Line Length", MCC 39.4245; Hillsboro 12.01.500 "the length of the
      front lot line"): the shortest street on the strict reading and the
      longest on the lenient one, unless the code fixes a corner lot's front
      as its shortest street line (``front_lot_line_corner: shortest``),
      where the shortest is the answer.
    * ``min_frontage_line: radius_end`` -- one street, measured on a corner
      lot only to where the rounded corner begins
      (:attr:`LotFacts.street_lines_curve_end_ft`): the shortest such
      street strict, the longest lenient; the strict one unmeasured where
      the curve ends were not taken.
    * unstated -- one street or all of them; the code does not say: the
      shortest street strict, the summed frontage lenient.

    Where the code gives no frontage on the end of a street
    (``min_frontage_street_end: excluded``, Hillsboro 12.50.110 D.4) and the
    ends were read against the lines, each reading is taken over the
    streets less their end lines (:func:`_frontage_off_street_ends`).
    """
    if rules.get(FRONTAGE_STREET_END) == "excluded" and lot.street_lines_off_end_ft is not None:
        off = _frontage_off_street_ends(rules, lot)
        if off is not None:
            return off
    streets = [float(x) for x in lot.street_lines_ft if x and x > 0]
    if rules.get("min_frontage_one_street") is True:
        most = max(streets) if streets else None
        return most, most
    line = rules.get("min_frontage_line")
    if line == "radius_end" and lot.corner:
        ends = [float(x) for x in lot.street_lines_curve_end_ft if x and x > 0]
        if ends and len(lot.street_lines_curve_end_ft) == len(lot.street_lines_ft):
            return min(ends), max(ends)
        return None, (max(streets) if streets else None)
    if len(streets) < 2:
        if lot.corner and not streets:
            # Two streets and neither measured: the sum is the lenient side.
            return None, (lot.frontage_ft if lot.frontage_ft > 0 else None)
        return lot.frontage_ft, lot.frontage_ft
    least, most = min(streets), max(streets)
    if line in ("front", "radius_end"):
        # `worse` (FOLLOWUPS 232): either street may be the front, and the
        # worse reading is the shorter one.
        if lot.corner and rules.get("front_lot_line_corner") in ("shortest", "worse"):
            return least, least
        return least, most
    return least, max(most, lot.frontage_ft)


def _frontage_off_street_ends(
    rules: ZoneResolution, lot: LotFacts
) -> tuple[float | None, float | None] | None:
    """:func:`frontage_readings` over the lot's streets less the lines that
    abut the end of a street (Hillsboro 12.50.110 D.4, "shall not be
    considered as having lot frontage";
    :attr:`LotFacts.street_lines_off_end_ft`): the strict reading without
    the sure and the unknown end lines, the lenient one without the sure
    ones only. A lot left with no street line has no frontage (0 ft) on
    that reading. None where no line abuts an end (read as before); both
    None where the readings do not line up with the streets (unchecked)."""
    off = lot.street_lines_off_end_ft or ()
    lines = lot.street_lines_ft
    if len(off) != len(lines):
        return None, None
    if all(abs(s - x) < 1e-6 and abs(n - x) < 1e-6 for (s, n), x in zip(off, lines)):
        return None

    def reading(lengths: list[float], pick: int) -> float | None:
        kept = [x for x in lengths if x > 0]
        if not kept:
            return 0.0
        sub = dataclasses.replace(
            lot,
            street_lines_ft=tuple(kept),
            street_lines_curve_end_ft=(),
            frontage_ft=sum(kept),
            corner=lot.corner and len(kept) > 1,
            street_lines_off_end_ft=None,
        )
        return frontage_readings(rules, sub)[pick]

    return reading([s for s, _ in off], 0), reading([n for _, n in off], 1)


def _checks(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    fit: Fit,
    policy: SlackPolicy,
) -> tuple[list[CheckResult], list[str], set[str]]:
    """Every numeric standard this lot can be measured against."""
    out: list[CheckResult] = []
    unchecked: list[str] = []
    #: Quantities a standard here is stated per, which nothing surveyed and
    #: the lot's own area could not settle.
    unmeasured: set[str] = set()
    where = rules.jurisdiction

    def check(
        name: str,
        observed: float,
        threshold: float | None,
        *,
        is_maximum: bool,
        tolerance: float | None = None,
    ) -> None:
        """``tolerance`` is a check's own allowance beyond the policy's: a
        miss within it is ``tolerated`` (held out of GREEN with
        MEASURE-TOLERANCE), never a pass and never a fail."""
        if threshold is None:
            unchecked.append(name)
            return
        got = policy.evaluate(name, observed, threshold, is_maximum=is_maximum, jurisdiction=where)
        if tolerance is not None and got.verdict is Verdict.fails and -got.slack <= tolerance:
            got = dataclasses.replace(got, tolerance=float(tolerance), verdict=Verdict.tolerated)
        out.append(got)

    def counted(
        name: str, observed: float, most: float | None, cap: float, *, is_maximum: bool = True, look: float = 0.0
    ) -> None:
        """A limit on a quantity counted on a grid of looks, ``most`` the
        farthest the grid allows toward failing it: the highest for a
        ceiling (:func:`flats.fit.frontage.street_runs_bounded`), the lowest
        for a floor (:func:`flats.fit.frontage.building_runs_bounded`). A
        count that meets the limit whose bound does not is ``tolerated``: the
        lot is held, a measurement question, never a pass (rel9 move read
        F1, Beaverton 60.05.60.2 S11 lots counted at exactly 50.0 percent;
        FOLLOWUPS 195, Gresham building shares counted at exactly 50.0).

        ``look`` is what one look of the grid is worth: a count past the limit
        by no more than that is ``tolerated`` too, the grid not saying whether
        it misses (FOLLOWUPS 345, Beaverton 1S205BC05402: 46.0 ft of a 92 ft
        street, half of it, counted 50.54 percent). Never a pass.

        A cap on where the parking stands is missed by a lot only where every
        layout misses it: with one untried (``lot.cap_layout_untried``) a
        fail is a question."""
        got = policy.evaluate(name, observed, cap, is_maximum=is_maximum, jurisdiction=where)
        beyond = most is not None and (most > cap if is_maximum else most < cap)
        if got.verdict is Verdict.passes and beyond:
            got = dataclasses.replace(
                got, tolerance=abs(float(observed) - float(most)), verdict=Verdict.tolerated
            )
        elif got.verdict is Verdict.fails and look and -got.slack <= look:
            got = dataclasses.replace(got, tolerance=float(look), verdict=Verdict.tolerated)
        if got.verdict is Verdict.fails and lot.cap_layout_untried and name in PARKING_PLACE_CAPS:
            unchecked.append(name)
            unmeasured.add(PARKING_LAYOUT)
            return
        out.append(got)

    if where == "or/washington/durham" and lot.durham_apron_clearance_ft is not None:
        clearance = lot.durham_apron_clearance_ft
        threshold = DURHAM_APRON_MIN_CLEARANCE_FT
        slack = clearance - threshold
        out.append(
            CheckResult(
                DRIVEWAY_NEAR_INTERSECTION_100FT,
                clearance,
                threshold,
                False,
                slack,
                0.0,
                Verdict.passes if slack >= 0 else Verdict.fails,
            )
        )

    def rate(
        name: str, amount: float, per_sqft: float, field: str, *, is_maximum: bool
    ) -> None:
        """A rate check, aware of which area the code divides by.

        Nearly every Oregon city states density per *net acre* -- the lot less
        rights-of-way, floodplain, slopes over 25 percent, wetlands and Goal 5
        resources -- and nothing here surveys any of that. Portland is the
        exception that makes the distinction worth carrying: Table 120-4 says
        "of site area", which is the lot, so that one is simply run.

        Not only densities. A floor area ratio is the same shape of number and
        takes the same subtraction: West Linn's zone chapters all print "Type I
        and II lands shall not be counted toward lot area when determining
        allowable floor area ratio", so the FAR that governs there is the pod's
        floor area over something smaller than the lot. Any standard whose
        value carries a `measured_on` comes through here.

        Where the denominator is a net area the lot's own area is still a
        bound on it, and a bound settles half the question. Net area is never
        more than gross, so the rate computed on the whole lot is the *lowest*
        the development could be scored at:

        * a floor cleared on the whole lot is cleared on any net area, so a
          pass is certain and the check stands;
        * a ceiling exceeded on the whole lot is exceeded on any net area, so
          a failure is certain and the check stands;
        * the other outcome in each pair depends on a survey nobody ran, and
          the honest answer is that the comparison did not happen.

        That asymmetry is worth the code. Minimum density binds only on large
        lots and maximum density only on small ones, so the certain half is
        the common case both times: most lots get a real answer here, and only
        the genuinely marginal ones fall through to the fact.

        Where the rule file states the city's subtraction list
        (:mod:`flats.rules.net_area`, Steph's option A of 2026-10-02) and the
        lot was measured for every deduction on it, net area is a range
        rather than a bound: the rate is run at both ends, and a verdict both
        ends agree on stands -- reported at the end that leaves the least
        room. Only where the ends disagree does the lot fall through to the
        fact. ``amount`` is the units or the floor area; ``per_sqft`` the
        square feet of the code's unit of land (an acre, or one square foot
        for a ratio).
        """
        held = rules.values.get(field)
        threshold = rules.get(field)

        def on(area_sqft: float) -> CheckResult:
            return policy.evaluate(
                name,
                amount / (area_sqft / per_sqft),
                threshold,
                is_maximum=is_maximum,
                jurisdiction=where,
            )

        if held is None or held.measured_on is None or threshold is None:
            check(name, amount / (lot.lot_sqft / per_sqft), threshold, is_maximum=is_maximum)
            return
        net = getattr(held, "net_area", None)
        span = (
            None
            if net is None
            else net_span(
                net,
                lot.lot_sqft,
                lot.net_deductions,
                driveway,
                floor=not is_maximum,
                strip_sqft=lot.dedicated_sqft,
            )
        )
        if span is not None:
            least, most = (on(area) for area in span)
            if least.verdict is most.verdict:
                out.append(min(least, most, key=lambda c: c.slack))
                return
        else:
            result = on(lot.lot_sqft)
            settled = result.verdict is (Verdict.fails if is_maximum else Verdict.passes)
            if settled:
                out.append(result)
                return
        unchecked.append(name)
        unmeasured.add(held.measured_on)

    # Fitment. The observation is the deepest run the envelope holds at the
    # width the winning orientation asked for; the threshold is what that
    # orientation had to find, plus whatever the design's own parking needs
    # behind it that the rear setback does not already give it.
    #
    # `fit.required_ft`, not `fit.depth_ft`: where the pod fits only end-on the
    # search was run against its width, and comparing the found depth to the
    # unrotated `depth_ft` passed lots that hold no run long enough for the
    # building. See :attr:`flats.fit.rectangle.Fit.required_ft`.
    #
    # The court sits between the building's rear wall and the rear lot line,
    # and the envelope has already had a rear strip taken off it -- so that
    # strip is land the court may use, and only the excess is charged
    # (`_court_beyond_rear`), against the strip the envelope really lost
    # where the lot says what that was.
    #
    # A court BESIDE the building (`fit.beside`, FOLLOWUPS 4(a)) asks past
    # the rear wall only what its row runs beyond it (`_beside_beyond`).
    beside = _beside_for(design, rules, lot, fit) if fit.beside else None
    fit_needs = fit.required_ft + (
        _beside_beyond(
            beside, fit.required_ft, rules, lot.envelope_rear_ft, lot_width_ft=lot.lot_width_ft
        )
        if beside is not None
        else _court_beyond_rear(
            design,
            rules,
            lot.envelope_rear_ft,
            lot.alley,
            column=fit.column,
            corner=lot.corner,
            fix=_fix(fit),
            lot_width_ft=lot.lot_width_ft,
        )
    )
    # Where no window was found at any depth the depth observed is zero and
    # the miss would read as the whole of what was needed (-43 ft on a pod).
    # The lot missed by how much narrower it is than the building asked, and
    # where that narrower width was measured too, by how much depth still
    # failed there. The near-miss line sees the worse of the two (never more
    # than the old floor).
    shortfall = None
    if fit.width_short_ft is not None:
        shortfall = fit.width_short_ft
        if fit.depth_at_short_width_ft is not None:
            shortfall = max(shortfall, fit_needs - fit.depth_at_short_width_ft)
    fitted = policy.evaluate(
        "fit_ft",
        fit_needs - min(shortfall, fit_needs) if shortfall is not None else fit.best_depth_ft,
        fit_needs,
        is_maximum=False,
        jurisdiction=where,
    )
    if lot.steep_blocks and fitted.verdict is Verdict.fails:
        # The same miss, named for what caused it: the pod fits this lot
        # only on ground too steep to build or park on.
        out.append(dataclasses.replace(fitted, check=STEEP_GROUND))
    else:
        out.append(fitted)
    # And across. The court's width and the lane beside the building are
    # not a second check: they are what the envelope had to be searched FOR,
    # and `fit_for` asks the search at that width. A fit searched narrower --
    # a bare footprint, or a court sized by some other zone's stall width --
    # measured a rectangle this zone does not accept, so the depth it found is
    # no evidence either way. That is a hole in the measurement, not a miss
    # on the lot, and it is reported as one rather than scored.
    if _searched_narrower_than(
        fit, design, rules, lot.alley, corner=lot.corner, frontage_ft=lot.cap_frontage_ft
    ):
        unchecked.append("fit_across_ft")

    # Lot area and lot width are the two standards the plat path changes, and
    # they are read through the same helper the paper fit uses. A rule file
    # that carries a townhouse lot standard on a `unit_lots` variant states it
    # per child lot, so four of them side by side is what the parent has to
    # hold; comparing the parent against one of them is the false GREEN that
    # asks a 1,500 sq ft floor of a four-unit project. Nothing in the shipped
    # catalog takes the split path; the bridge screens each pod's townhouse
    # twin beside it (Steph 2026-10-15, :func:`flats.ingest.quadfit.
    # townhouse_checked`), and this is where that twin's unit lots are read.
    per_unit = design.plat is Plat.unit_lots
    # An existing lot of record that misses a lot standard may be developed
    # anyway where the code says so (`lot_of_record_relief`), and every
    # existing taxlot is taken as one (Steph 2026-10-21). Only on the one-lot
    # path: the unit-lots plat makes new lots, and they meet the rows.
    relieved = (
        frozenset()
        if per_unit
        else LOT_OF_RECORD_WAIVES.get(rules.get("lot_of_record_relief"), frozenset())
    )
    #: The lot standards this lot missed and was let off.
    let_off: list[str] = []

    # A printed floor on the area (Hillsboro 12.30.300 A, MCC 39.3140 B): under
    # it the row stands. It says nothing about the width, depth or frontage.
    relief_floor = rules.get("lot_of_record_floor_sqft")
    if relief_floor is not None and lot.lot_sqft < relief_floor:
        relieved = relieved - {"min_lot_area_sqft"}
    relief_condition = rules.get("lot_of_record_condition") not in (None, "none")
    # Where the relief reaches only the zone's lot-size table (PCC 33.120.205
    # C.3 in RX: Table 120-3's 10 ft front lot line), a number a variant
    # selected from another section (33.120.206's 90 ft on Map 120-2) binds.
    base_only = rules.get("lot_of_record_relief_base_only") is True

    def lot_check(name: str, observed: float, threshold: float | None) -> None:
        held = rules.values.get(CHECK_FIELD.get(name, name))
        from_variant = bool(getattr(held, "when", ()))
        if name in relieved and threshold is not None and not (base_only and from_variant):
            result = policy.evaluate(name, observed, threshold, is_maximum=name in _LOT_MAXIMA, jurisdiction=where)
            if result.verdict is Verdict.fails:
                let_off.append(name)
                if relief_condition:
                    unmeasured.add(LOT_OF_RECORD_CONDITION)
                return
            out.append(result)
            return
        check(
            name, observed, threshold, is_maximum=name in _LOT_MAXIMA, tolerance=lot_inch.allowance(name, lot)
        )

    def lifted(name: str) -> bool:
        """Whether the lot-of-record relief lets this lot off ``name`` whatever
        the lot measures (:func:`_lifted_by_relief`)."""
        held = rules.values.get(CHECK_FIELD.get(name, name))
        return _lifted_by_relief(
            name,
            relieved,
            conditioned=relief_condition,
            base_only=base_only,
            from_variant=bool(getattr(held, "when", ())),
        )

    min_lot, lot_answered = lot_standard(
        rules, "min_lot_sqft", per_unit=per_unit, lots=design.units
    )
    # The road strip a lot hands over comes off the area its minimum is
    # measured on, unless the code measures the parent lot before the
    # dedication (`min_lot_sqft_before_dedication`); the unit lots a plat
    # makes are measured as drawn, after it (FOLLOWUPS 77).
    before = rules.get("min_lot_sqft_before_dedication") is True and not per_unit
    # No lot-of-record relief for a shortfall the road strip causes: a lot the
    # dedication leaves below the minimum misses it, relief or not (Steph
    # 2026-11-08, ruling 2026-11-08-oregon-city-dedication-below-minimum, on
    # OCMC 17.58.020). Read wherever a relief and a strip meet; Oregon City is
    # the only layer where both apply on the after-dedication area today.
    stripped_short = (
        not before
        and lot.dedicated_sqft > 0
        and min_lot is not None
        and lot.kept_sqft < min_lot
    )
    if lot_answered and stripped_short:
        check(
            "min_lot_area_sqft",
            lot.kept_sqft,
            min_lot,
            is_maximum=False,
            tolerance=lot_inch.allowance("min_lot_area_sqft", lot),
        )
    elif lot_answered:
        lot_check("min_lot_area_sqft", lot.lot_sqft if before else lot.kept_sqft, min_lot)
    else:
        unchecked.append("min_lot_area_sqft")
    if lot.landlocked:
        # No street was found, so the frontage measurement is zero by default
        # rather than by observation. Failing the lot on a number nobody
        # measured is precisely the false RED this project exists to avoid.
        unchecked.append("min_frontage_ft")
    else:
        # Through the same helper as the area and the width: on four unit
        # lots a townhouse frontage (Happy Valley's 20 ft, Table 16.22.030-2)
        # is four frontages along the parent's street line, and comparing the
        # parent against one of them is the same false GREEN.
        min_front, front_answered = lot_standard(
            rules, "min_frontage_ft", per_unit=per_unit, lots=design.units
        )
        min_front = _row_of_home_lots(rules, design, "min_frontage_ft", min_front, lot=lot)
        # Owed on ONE street where the code says so (PCC 33.120.206.C.1, "at
        # least 90 feet of frontage on a street"): the longest of the lot's
        # streets, not their sum, and unchecked where they went unmeasured.
        # On a lot with more than one street the code's words pick the
        # reading (:func:`frontage_readings`, FOLLOWUPS 175): GREEN only on
        # the strictest, a question where only a lenient one clears it, and a
        # fail only where every reading fails.
        strict, lenient = frontage_readings(rules, lot)
        if not front_answered or min_front is None or (strict is None and lenient is None):
            unchecked.append("min_frontage_ft")
        elif "min_frontage_ft" in relieved and strict is not None:
            lot_check("min_frontage_ft", strict, min_front)
        else:
            got = None
            if strict is not None:
                got = policy.evaluate(
                    "min_frontage_ft", strict, min_front, is_maximum=False, jurisdiction=where
                )
            if got is not None and got.verdict is Verdict.passes:
                out.append(got)
            elif lenient is not None and lenient >= min_front:
                unchecked.append("min_frontage_ft")
                unmeasured.add(FRONTAGE_LINE)
            elif lenient is not None:
                lot_check("min_frontage_ft", lenient, min_front)
            else:
                unchecked.append("min_frontage_ft")
    # The driveway's share of the street frontage (Sherwood 16.14.030 A.2,
    # "Total width of all driveways shall not exceed 50 percent of the street
    # frontage"). The pod has one drive, so its width at the street against
    # the share of the frontage the code allows -- of the street line the
    # driveway crosses. Where the code picks the lowest-class street and its
    # ranks are measured, only that line applies; otherwise the possible
    # frontages stay alternatives rather than a summed frontage (FOLLOWUPS 84).
    share = rules.get("driveway_max_frontage_pct")
    if share is not None:
        drive = drive_at_street(
            design, rules, lot.alley, corner=lot.corner, beside=beside
        )
        frontages = _driveway_cap_frontages(rules, lot)
        if lot.landlocked or (drive and not frontages):
            unchecked.append("driveway_frontage_share")
        elif drive:
            line = min(frontages)
            longest = max(frontages)
            if longest > line and drive > share / 100.0 * line:
                crossed = _drive_street_cap_line(rules, lot)
                if drive > share / 100.0 * longest:
                    line = longest
                elif crossed is not None and drive <= share / 100.0 * crossed:
                    # The drawn drive crosses a street whose cap it meets
                    # (FOLLOWUPS 100(a)): read on that street. A crossed
                    # street it misses keeps the question -- another
                    # placement may take the longer street.
                    line = crossed
                else:
                    unchecked.append("driveway_frontage_share")
                    unmeasured.add(DRIVE_STREET)
                    line = None
            if line is not None:
                check(
                    "driveway_frontage_share",
                    drive,
                    share / 100.0 * line,
                    is_maximum=True,
                )
    # The parking's share of EVERY street frontage (Steph 2026-10-14 on the
    # model code's half-the-frontage cap: "front, back, side streets if they
    # exist"). The court beside the building is held to it on the way in
    # (:func:`flats.score.paper.side_court`); this is the court behind the
    # building, which faces a side street or a through lot's far street.
    # Measured on the drawn plan by the bridge; unmeasured leaves it unrun.
    # Where the code caps parking "in the front yard" and names one front
    # (`parking_area_frontage_front_yard`, Oregon City 17.16.060.D) the bridge
    # measures the front lot lines only: a corner lot's side street is not
    # the front yard.
    parking_cap = rules.get("parking_area_max_frontage_pct")
    if (
        parking_cap is not None
        and (
            rules.get("parking_area_frontage_any_street") is True
            or rules.get("parking_area_frontage_front_yard") is True
        )
        and beside is None
        and design.parking.parks
    ):
        if lot.parking_frontage_share_pct is None:
            unchecked.append("parking_frontage_share")
        else:
            counted(
                "parking_frontage_share",
                lot.parking_frontage_share_pct,
                lot.parking_frontage_share_most_pct,
                float(parking_cap),
                # One look's worth of the street, in percent: the street is as
                # long as the run is of the share.
                look=(
                    LOOK_FT * lot.parking_frontage_share_pct / lot.parking_frontage_run_ft
                    if lot.parking_frontage_run_ft
                    else 0.0
                ),
            )
        # The same sentence's ceiling in feet, where the code prints one
        # beside the share and binds "whichever is less" (Oregon City
        # 17.16.060.D.1, forty feet): the longest run of any one street the
        # parking faces, off the same drawing as the share.
        width_cap = rules.get("parking_area_max_width_ft")
        if width_cap is not None:
            if lot.parking_frontage_run_ft is None:
                unchecked.append("parking_frontage_width")
            else:
                counted(
                    "parking_frontage_width",
                    lot.parking_frontage_run_ft,
                    lot.parking_frontage_run_most_ft,
                    float(width_cap),
                    look=LOOK_FT,
                )
    # The building's share of the street frontage (FOLLOWUPS 109).
    _building_frontage(rules, lot, design, beside, check, unchecked, unmeasured, counted=counted)
    # The front yard's share in vehicle area (Portland 33.266.120.C.1.b, 40
    # percent; Milwaukie 19.607.1.D, 50). An AREA share of the ground between
    # the front lot line and the building, which the pod's drive crosses
    # front to back; its share of that area is its width against the lot's
    # width at the front. Unmeasured width leaves it unchecked.
    front_share = rules.get("parking_front_yard_max_pct")
    if front_share is not None:
        across_front = drive_in_front_yard(
            design, rules, lot.alley, corner=lot.corner, beside=beside
        )
        if across_front and lot.lot_width_ft is None:
            unchecked.append("front_yard_vehicle_share")
        elif across_front or lot.front_yard_paved_most_pct:
            # The drawn plan's own paving, as feet of the lot's width, where
            # it was measured (FOLLOWUPS 319): the larger of the two.
            wide = lot.lot_width_ft or 100.0
            counted(
                "front_yard_vehicle_share",
                *(max(across_front, (pct or 0.0) / 100.0 * wide)
                  for pct in (lot.front_yard_paved_pct, lot.front_yard_paved_most_pct)),
                front_share / 100.0 * wide,
            )
    # A drive through a street setback the code bars it from (Portland
    # 33.130.215.B.1.b, FOLLOWUPS 222): held, never passed or failed.
    if drive_setback_held(
        rules, lot, drive_at_street(design, rules, lot.alley, corner=lot.corner, beside=beside)
    ):
        unchecked.append(DRIVE_SETBACK_CHECK)
        unmeasured.add(DRIVE_SETBACK_STREET)
    # The same share in a corner lot's street-side yard (Portland
    # 33.266.120.C.1.b, 20 percent "between the side street lot line and the
    # side street building line"). The strip's depth cancels as the front's
    # does: the drive crossing it against the side street's length. Which of
    # the lot's streets is the side street the screen does not say, so the
    # drive passes where it clears the SHORTEST street (``street_line_min_ft``)
    # and fails where it misses even the LONGEST (``street_line_max_ft``);
    # between the two it passes only where the code's own name for the front shows
    # it does (:func:`_side_share_met`), and is unchecked otherwise, as it is
    # where the streets are unmeasured: never a pass read off the longer street
    # alone, never a fail off the shorter. The bridge then asks the plan kept,
    # and holds it out of GREEN (quadfit.side_share_checked).
    # The sentence is for corner lots ("On corner lots, no more
    # than 20 percent", portland/33.266/33.266.120.txt#L22), and two streets a
    # lot reaches at far ends do not make it one (FOLLOWUPS 641, 1S1E29CC
    # -06600). There the second street's yard is a front yard under the
    # sentence before; and where nobody has settled whether the streets meet, a
    # drive over the 20 is a question. Neither is a miss.
    side_share = rules.get("parking_side_street_yard_max_pct")
    if side_share is not None and lot.corner:
        across_side = drive_in_side_street_yard(
            design, rules, lot.alley, corner=lot.corner, beside=beside
        )
        least, most = lot.street_line_min_ft, lot.street_line_max_ft
        if lot.corner_ruled is False and front_share is not None:
            side_share = front_share
        if not across_side and not lot.side_yard_paved_most_pct:
            pass
        elif lot.corner_ruled is not True and (
            least is None
            or max(across_side, (lot.side_yard_paved_most_pct or 0.0) / 100.0 * least)
            > side_share / 100.0 * least
        ):
            # Held, not only named: ``unchecked`` alone does not keep a lot
            # out of GREEN.
            unchecked.append("side_street_yard_vehicle_share")
            unmeasured.add("corner_lot" if lot.corner_ruled is None else DRIVE_STREET)
        elif least is not None and across_side <= side_share / 100.0 * least:
            # The larger of the drive's width and the kept plan's own paving
            # there, as the front yard's (FOLLOWUPS 319).
            counted(
                "side_street_yard_vehicle_share",
                *(max(across_side, (pct or 0.0) / 100.0 * least)
                  for pct in (lot.side_yard_paved_pct, lot.side_yard_paved_most_pct)),
                side_share / 100.0 * least,
            )
        elif most is not None and across_side > side_share / 100.0 * most:
            check(
                "side_street_yard_vehicle_share",
                across_side,
                side_share / 100.0 * most,
                is_maximum=True,
            )
        elif most is not None and (
            clear := _side_share_met(rules, lot, across_side, side_share, front_share)
        ) is not None:
            check("side_street_yard_vehicle_share", clear, side_share / 100.0 * most, is_maximum=True)
        else:
            unchecked.append("side_street_yard_vehicle_share")
    min_width, width_answered = lot_standard(
        rules, "min_lot_width_ft", per_unit=per_unit, lots=design.units
    )
    min_width = _row_of_home_lots(rules, design, "min_lot_width_ft", min_width, lot=lot)
    seen_width = _capped(
        _bounded(lot.lot_width_ft, lot.lot_width_bounds, min_width), lot.lot_width_cap_ft, min_width
    )
    if seen_width is not None and width_answered:
        lot_check("min_lot_width_ft", seen_width, min_width)
    else:
        unchecked.append("min_lot_width_ft")
        if width_answered and min_width is not None and not lifted("min_lot_width_ft"):
            unmeasured.add(LOT_WIDTH_LINE)
    # And the same axis measured at the midpoints, where a code states that
    # standard too. It is not a stricter reading of the row above: a lot can
    # clear the front-line figure and fail this one, or the reverse, and a
    # screen holding one number for both would be wrong in whichever direction
    # the lot happens to taper. Unmeasured stays unchecked and holds the lot
    # (``LOT_WIDTH_LINE``), so this can refuse a lot that was measured narrow
    # across the middle and can never refuse, or pass, one nobody measured.
    min_avg, avg_answered = lot_standard(
        rules, "min_average_lot_width_ft", per_unit=per_unit, lots=design.units
    )
    min_avg = _row_of_home_lots(rules, design, "min_average_lot_width_ft", min_avg, lot=lot)
    seen_avg = _bounded(lot.avg_lot_width_ft, lot.avg_lot_width_bounds, min_avg)
    if seen_avg is not None and avg_answered:
        lot_check("min_average_lot_width_ft", seen_avg, min_avg)
    else:
        unchecked.append("min_average_lot_width_ft")
        if avg_answered and min_avg is not None and not lifted("min_average_lot_width_ft"):
            unmeasured.add(LOT_WIDTH_LINE)
    # The other axis. Thirty-eight zones state a minimum lot depth and nothing
    # had ever compared a lot against one, so every last one of them arrived
    # here as an unchecked standard -- encoded, cited, and never asked.
    min_depth, depth_answered = lot_standard(
        rules, "min_lot_depth_ft", per_unit=per_unit, lots=design.units
    )
    seen_depth = _bounded(lot.lot_depth_ft, lot.lot_depth_bounds, min_depth)
    if seen_depth is not None and depth_answered:
        lot_check("min_lot_depth_ft", seen_depth, min_depth)
    else:
        unchecked.append("min_lot_depth_ft")
        if depth_answered and min_depth is not None and not lifted("min_lot_depth_ft"):
            unmeasured.add(LOT_DEPTH_LINE)
    # And a ceiling on the same number, stated as a multiple of the width
    # rather than in feet: Fairview 19.30 refuses a lot more than three times
    # deeper than it is wide. It needs BOTH measurements, so a lot holding one
    # of them leaves this unchecked rather than assuming the other.
    max_ratio, ratio_answered = lot_standard(
        rules, "max_lot_depth_ratio", per_unit=per_unit, lots=design.units
    )
    if (
        ratio_answered
        and lot.lot_depth_ft is not None
        and lot.lot_width_ft is not None
        and lot.lot_width_ft > 0
    ):
        lot_check("max_lot_depth_ratio", lot.lot_depth_ft / lot.lot_width_ft, max_ratio)
    else:
        unchecked.append("max_lot_depth_ratio")
    if per_unit:
        _home_lots(rules, lot, design, check, unchecked, unmeasured)

    # The pavement this plan lays: what the leftover checks below take off
    # the lot. Its driveway alone -- no stalls -- is what a code that
    # subtracts "common driveways" takes off the net area
    # (:data:`flats.rules.net_area.DRIVE_AISLE`).
    pavement = paved(
        design,
        rules,
        lot.alley,
        corner=lot.corner,
        column=fit.column,
        beside=beside,
        deep_ft=fit.required_ft,
        fix=_fix(fit),
    )
    driveway = paved(
        design,
        rules,
        lot.alley,
        corner=lot.corner,
        column=fit.column,
        beside=beside,
        deep_ft=fit.required_ft,
        stalls=False,
        fix=_fix(fit),
    )

    # Coverage is a share of the lot as it stands once the road strip is
    # handed over (`LotFacts.kept_sqft`, FOLLOWUPS 77).
    covered_on = lot.kept_sqft
    allowed_sqft, _source = _coverage_allowed_sqft(rules, covered_on)
    if allowed_sqft is None:
        unchecked.append("coverage_pct")
    else:
        out.append(
            policy.evaluate(
                "coverage_pct",
                design.ground_sqft / covered_on * 100.0,
                allowed_sqft / covered_on * 100.0,
                is_maximum=True,
                jurisdiction=where,
            )
        )

    rate(
        "far",
        design.ground_sqft * design.stories,
        1.0,
        "max_far",
        is_maximum=True,
    )
    # And the floor (Canby DCO 16.41.050 Table 3, "Minimum floor area
    # ratio"): the pod's floor area over the lot -- the whole lot, so the
    # lowest ratio the development could be scored at; a net denominator the
    # code names comes through `measured_on` like any other rate.
    rate(
        "min_far",
        design.ground_sqft * design.stories,
        1.0,
        "min_far",
        is_maximum=False,
    )
    check("height_ft", design.height_ft, rules.get("max_height_ft"), is_maximum=True)
    # The same ceiling counted the other way, where the code counts that way.
    # Both run when a zone states both: they are two standards, and a building
    # has to clear each of them.
    check(
        "stories",
        float(design.stories),
        rules.get("max_height_stories"),
        is_maximum=True,
    )
    # And the floor. A mixed-use district that writes one is keeping a
    # single-storey box off a main street, so it is a standard about this
    # building and not about its neighbours. Both catalogued pods clear every
    # instance in the corpus; a one-storey design would not.
    # 2026-11-12 (rulings.yaml 2026-11-12-pod-height-19ft-1in-no-parapet):
    # the floor is tested against the height the building measures (19 ft
    # 1 in for pod80x25@3: 8 in slab, 18 ft 4 in structure, 1 in roofing, no
    # parapet) where the design states it, so a 20 ft minimum is missed as a
    # 25 ft one is. The ceiling above stays on the overall ``height_ft``
    # (DESIGN_HEIGHT_FT), the cautious side.
    check(
        "min_height_ft",
        design.min_height_measure_ft,
        rules.get("min_building_height_ft"),
        is_maximum=False,
    )
    check(
        "min_stories",
        float(design.stories),
        rules.get("min_building_height_stories"),
        is_maximum=False,
    )
    # The ground storey on its own (Tigard TMU, "First story 12 feet
    # (min.)"). Measured against what the design states its ground floor to
    # be; a design that states nothing has not answered, which is unchecked
    # rather than a pass.
    ground_floor = rules.get("min_ground_story_ft")
    if ground_floor is not None and design.ground_story_ft is None:
        unchecked.append("min_ground_story_ft")
    else:
        check(
            "min_ground_story_ft",
            float(design.ground_story_ft or 0.0),
            ground_floor,
            is_maximum=False,
        )
    # The roof (FOLLOWUPS 109 chunk 3). A design district that sets a floor
    # under the primary roof's pitch, or refuses flat roofs, is asking about
    # this building; the pod's roof is flat (Steph, 2026-10-21), so it misses
    # every one. A design that states no roof has not answered.
    pitch_floor = rules.get("min_roof_pitch_in_12")
    if pitch_floor is not None and design.roof_pitch_in_12 is None:
        unchecked.append("roof_pitch")
    else:
        check(
            "roof_pitch",
            float(design.roof_pitch_in_12 or 0.0),
            pitch_floor,
            is_maximum=False,
        )
    # One mass under one roofline (Oregon City 17.21.040 / 17.22.040: a
    # footprint over 1,200 sq ft must break into secondary masses of 600 or
    # less under separate roof-lines). The rule binds a "residence", and
    # Steph read 17.04.1021's "part of a structure" 2026-10-22: each dwelling
    # unit is one (rulings.yaml 2026-10-22-oregon-city-residence-per-unit),
    # so the mass is the pod's ground floor a unit.
    check(
        "mass_footprint",
        design.ground_sqft / max(design.units, 1),
        rules.get("max_mass_footprint_sqft"),
        is_maximum=True,
    )
    check("max_units", float(design.units), rules.get("max_units"), is_maximum=True)
    # A ceiling on units per acre, measured on the lot in front of us. An acre
    # is 43,560 sq ft, and the arithmetic is done here rather than in the rule
    # file because the code states the ceiling in acres and the parcel layer
    # holds square feet.
    rate(
        "density_du_per_acre",
        float(design.units),
        43_560.0,
        "max_density_du_per_acre",
        is_maximum=True,
    )

    # A density floor, compared as a density rather than converted to a unit
    # count. Codes state the conversion differently -- Fairview rounds the
    # required units down, others round to nearest -- and a rounding rule
    # applied to the wrong jurisdiction turns a marginal lot the wrong colour
    # in whichever direction it was borrowed from. Compared this way the margin
    # is slack, and slack is what the triage bands already know how to read.
    # 4.0431.C: a lot of record developed under the relief -- one that missed
    # a lot standard it was let off -- is exempt from the minimum density. A
    # lot that met them all was not developed under it and still owes it.
    if not (let_off and rules.get("lot_of_record_relief") == "lot_dimensions"):
        rate(
            "min_density_du_per_acre",
            float(design.units),
            43_560.0,
            "min_density_du_per_acre",
            is_maximum=False,
        )

    # Minimum density only bites above the lot size that triggers it.
    trigger = rules.get("min_density_trigger_lot_sqft")
    required_units = rules.get("min_units_at_trigger")
    if trigger is not None and required_units is not None and lot.lot_sqft >= trigger:
        out.append(
            policy.evaluate(
                "min_units",
                float(design.units),
                float(required_units),
                is_maximum=False,
                jurisdiction=where,
            )
        )

    # The stalls the design provides against what the law asks. For a rear
    # court that is the charged count -- the design's floor raised to this
    # minimum -- so the only way it fails is a cap below the minimum, a code
    # at war with itself; the lot's own room for the row is the fit check
    # above, searched at exactly this width. A design that parks nowhere the
    # lot has to give room for (under the building, on the street) provides
    # its floor. Kept as a check so a zone that states a minimum reads as
    # measured against it, and one that states none reads as the hole it is.
    per_unit = rules.get("parking_min_per_unit")
    if per_unit is None:
        unchecked.append("parking_stalls")
    else:
        provided = court_across(design, rules).stalls or math.ceil(design.stalls_required)
        out.append(
            policy.evaluate(
                "parking_stalls",
                float(provided),
                float(per_unit) * design.units,
                is_maximum=False,
                jurisdiction=where,
            )
        )

    # The car in the court (FOLLOWUPS 36(2), Steph 2026-10-02: "THREE POINT
    # is acceptable for now"). A lane-fed row is given the room that lets a
    # car use every stall -- a deeper aisle, wider stalls, the dead end
    # (`court_across`, `flats.score.turns`, the one taken in `fit_for`);
    # where none of them does, the court parks nobody it can be held to and
    # the lot fails on it. A shape the ledger
    # does not hold was never driven: unchecked, and never a pass. A court
    # beside the building is asked the same, on its own shape (FOLLOWUPS 573).
    # A column along a side alley is not driven: its cars back straight into it.
    if not fit.column:
        court = beside if beside is not None else court_across(design, rules, lot.alley, corner=lot.corner)
        if court.turns is None:
            unchecked.append("court_turns")
            unmeasured.add(COURT_UNDRIVEN)
        elif not court.turns:
            out.append(
                policy.evaluate(
                    "court_turns",
                    0.0,
                    float(court.stalls),
                    is_maximum=False,
                    jurisdiction=where,
                )
            )

    # And the other way round: a ceiling below the least this product is
    # built with. Portland's EX permits half a stall per home -- two on a
    # fourplex -- and a court of two is not this design whatever the lot
    # holds; the county map refuses the same plan as ``too_few_stalls``.
    # Read against the design's floor, not the zone's minimum: Portland
    # states no minimum, so the check above never runs there, and until
    # 2026-09-18 a lot under that cap screened GREEN on a court the code
    # will not permit. A design that parks nothing on the lot has no floor
    # a cap can undercut.
    cap = rules.get("parking_max_per_unit")
    if cap is not None and design.parking.parks:
        out.append(
            policy.evaluate(
                "parking_cap",
                float(math.floor(round(cap * design.units, 6))),
                float(math.ceil(round(design.stalls_required, 6))),
                is_maximum=False,
                jurisdiction=where,
            )
        )

    # Cover over the stalls (`covered_parking_check`).
    covered = covered_parking_check(rules, design, policy, where)
    if covered is not None:
        out.append(covered)

    # A court the code admits only through a PUD (`flats.score.court_ban`).
    court_ban = parking_court_check(rules, design, policy, where)
    if court_ban is not None:
        out.append(court_ban)
    # A court that is a parking lot owing a street connection
    # (Washington County CDC 408-2.1 C; Steph 2026-12-05).
    lot_street = parking_lot_street_check(rules, design, policy, where)
    if lot_street is not None:
        out.append(lot_street)

    # What the lot has left over for the open space and landscaping a code
    # asks of it: the lot less the building AND less the pavement its parking
    # takes -- the court, the way in to it, the back-out room an alley leaves
    # short (:func:`flats.score.paper.paved`). Every code that asks for either
    # says pavement does not count towards it: Portland 33.110.240's outdoor
    # area may not be vehicle area, Happy Valley 16.42.030(A)(8) names
    # driveways and parking outright. Until 2026-09-28 (FOLLOWUPS 7(a)) this
    # was the lot less the building alone, and labelled optimistic for it: on
    # the pod's court and lane that credited some 2,500 sq ft of asphalt as
    # garden on every lot, so the check could only ever fail a lot with no
    # room by the building alone. The county map has always subtracted the
    # pavement (s6s ``offer``) and found none of its 46,212 drawn plans short
    # on amount, so this is expected to move few colours or none -- but a
    # screen answering a looser question than the code's is the false-GREEN
    # shape, whatever it happens to cost today.
    #
    # Where the pavement is unknown -- a design parked in a way nothing draws,
    # or a way in whose yard the code does not state -- the lot less the
    # building is still an UPPER bound on the leftover, and a bound settles
    # half the question, as it does for a density on a net acre (`rate`): a
    # standard missed with nothing paved is missed with anything paved, so a
    # failure stands; a pass is not evidence, so the check goes unrun and the
    # lot is held out of GREEN on the fact nobody measured. Never a pass on a
    # leftover larger than the one a plan could leave.
    #
    # The SHAPE -- Portland's 12 by 12 square outside the front setback,
    # Milwaukie's 96 sq ft patio off each ground-floor home -- is a different
    # question from the amount answered here, and `_outdoor_shape` asks it.
    bound_sqft = lot.lot_sqft - design.ground_sqft

    def leftover(name: str, field: str, *, share: bool, plus: float = 0.0) -> None:
        threshold = rules.get(field)
        if threshold is None:
            return
        threshold = float(threshold) + plus
        room = bound_sqft if pavement is None else bound_sqft - pavement
        result = policy.evaluate(
            name,
            room / lot.lot_sqft * 100.0 if share else room,
            float(threshold),
            is_maximum=False,
            jurisdiction=where,
        )
        if pavement is None and result.verdict is not Verdict.fails:
            unchecked.append(name)
            unmeasured.add(UNPAVED)
            return
        out.append(result)

    # Landscaping is distinct from open space -- nobody has to be able to sit
    # in it, and it is written against the whole site -- but it is the same
    # ground, and the same pavement comes off it. Portland asks 30 percent in
    # RM1; Happy Valley, Oregon City, Fairview and Wilsonville state it too.
    leftover("landscaped_pct", "min_landscaped_pct", share=True)
    leftover("open_space_pct", "open_space_min_pct", share=True)
    # And open space stated as an area rather than a share: Portland asks 250
    # sq ft whatever the lot (200 in R2.5, 48 a home in RM1), Milwaukie 96 per
    # ground-floor home, Multnomah LR-7 300 a home. A city stating both means
    # both. Encoded, cited, and read by nothing until 2026-09-28 -- the reach
    # ledger carried it in `SILENTLY_UNREAD` from the day that set was
    # written. A per-dwelling figure arrives multiplied out by the loader, so
    # the threshold is what the four homes owe together.
    leftover("open_space_sqft", "open_space_min_sqft", share=False, plus=_stacked_share(rules, lot))

    # The same ground from the other side: a cap on buildings AND paving
    # together (King City Table 16.114-4, "Maximum coverage of buildings and
    # impervious surfaces"). The building alone is a LOWER bound on what is
    # covered, so the bargain above runs mirrored: a cap the building alone
    # breaks is broken whatever is paved, and stands; a pass with the
    # pavement unknown is no evidence and goes unrun.
    cap = rules.get("max_impervious_pct")
    if cap is not None:
        covered = design.ground_sqft + (pavement or 0.0)
        result = policy.evaluate(
            "impervious_pct",
            covered / lot.lot_sqft * 100.0,
            float(cap),
            is_maximum=True,
            jurisdiction=where,
        )
        if pavement is None and result.verdict is not Verdict.fails:
            unchecked.append("impervious_pct")
            unmeasured.add(UNPAVED)
        else:
            out.append(result)
    _outdoor_shape(rules, lot, design, fit, fitted, policy, out, unchecked, unmeasured)

    # The fire truck's reach (OFC 503.1.1, FOLLOWUPS 28): the hose's route
    # from the street to the far side of the building, against the 150 ft
    # the state layer states for every zone, plus the 5 ft Steph allows for
    # the cautious hose start (FIRE_HOSE_ALLOWANCE_FT, 2026-11-21). A route
    # the bridge looked for and could not find is a fact nobody observed,
    # never a pass.
    reach = fire_reach_ft(rules)
    if reach is not None:
        freed = lot.fire_route_freed_ft
        wide = lot.fire_route_row_ft
        rough = lot.fire_route_gravel_ft
        missed = lot.fire_route_ft is None or lot.fire_route_ft > reach
        if lot.fire_route_tried and missed and freed is not None and freed <= reach:
            # Reached only up a long dead end with no turnaround seen
            # (FOLLOWUPS 168): the fire marshal's question, not a miss.
            unchecked.append("fire_access_ft")
            unmeasured.add(FIRE_DEAD_END)
        elif lot.fire_route_tried and missed and rough is not None and rough <= reach:
            # Reached only from a street the city's record calls gravel, an
            # old record nothing else settles (FOLLOWUPS 540): gravel is no
            # truck road (Steph 2026-10-01), so whether it is paved is the
            # question, held YELLOW.
            unchecked.append("fire_access_ft")
            unmeasured.add(FIRE_GRAVEL_STREET)
        elif lot.fire_route_tried and missed and wide is not None and wide <= reach:
            # Reached only by a street too narrow for the road and its
            # curbs, its pavement unmeasured (FOLLOWUPS 178(b)), or recorded
            # as paved under the road's width (FOLLOWUPS 515): a common
            # fire-review refusal, held YELLOW.
            unchecked.append("fire_access_ft")
            unmeasured.add(FIRE_NARROW_STREET)
        elif fire_on_wide_road(lot, reach):
            # Reached with the engine stood on a wide main road, its centre
            # line 50 to 150 ft from the lot line: an engine standing there
            # counts (Steph 2026-11-19: "wide main road, I'm good with
            # green"; OFC 503.1.1 names no kind of road and no width). The
            # check is made on that route; FIRE-WIDE-ROAD marks it.
            check("fire_access_ft", lot.fire_route_wide_ft, reach, is_maximum=True)
        elif lot.fire_route_tried and lot.fire_road_unclear:
            # Reaches only with the engine stood on a road that cannot be
            # told from a freeway (a second carriageway or a frontage road
            # close beyond it): the ruling above leaves it out. YELLOW,
            # never GREEN.
            unchecked.append("fire_access_ft")
            unmeasured.add(FIRE_ROAD_UNCLEAR)
        elif (
            lot.fire_route_tried
            and missed
            and lot.fire_route_widened_ft is not None
            and lot.fire_route_widened_ft <= reach
        ):
            # Reached only once the street is widened by the strip this lot
            # gives up (FOLLOWUPS 380). It is not widened yet: YELLOW.
            unchecked.append("fire_access_ft")
            unmeasured.add(FIRE_WIDENED_STREET)
            if wide is not None and lot.fire_route_ft != wide:
                # ... and is too narrow for the truck besides (FOLLOWUPS 535).
                unmeasured.add(FIRE_NARROW_STREET)
        elif lot.fire_route_ft is not None:
            check("fire_access_ft", lot.fire_route_ft, reach, is_maximum=True)
        else:
            unchecked.append("fire_access_ft")
            if lot.fire_route_tried:
                unmeasured.add(FIRE_ROUTE)

    # The building's distance from the street against a stated maximum
    # front setback (FOLLOWUPS 147).
    _front_max(
        rules, lot, check, unchecked, unmeasured, raster_ft=policy.tolerance_for("fit_ft", where)
    )
    # Each side wall against a stated maximum side setback (FOLLOWUPS 170).
    _side_max(rules, lot, check, unchecked, unmeasured)
    # The building's nearest point against a stated maximum corner side yard.
    _street_side_max(rules, lot, check, unchecked, unmeasured)
    _drive_grade(rules, lot, unmeasured)
    # Glass on every non-street wall, and no wall that close to a side or
    # rear lot line (FOLLOWUPS 186).
    _wall_openings(rules, lot, check, unchecked, unmeasured)
    # No home within the South End's porch distance of the street: the pod
    # has no porch (rulings.yaml 2026-11-28-oregon-city-south-end-porch-red).
    _front_porch(
        rules, lot, check, unchecked, unmeasured, raster_ft=policy.tolerance_for("fit_ft", where)
    )
    # A porch on every home, at any distance (Park Place, 17.21.050.A).
    _front_porch_area(rules, check)
    # A covered porch of a least depth at every entrance (Sandy 17.82.20 C,
    # beside a transit street; Steph 2026-12-05).
    _front_porch_depth(rules, lot, check, unchecked, unmeasured)
    # A step in the front every so many townhouses (Gresham, 2026-11-30).
    _townhouse_offset(rules, check)

    # The fall across the ground the plan stands on (Steph 2026-10-04). Over
    # the red line on the fine model is a miss; on the coarse model alone it
    # is a closer look (:func:`_slope_closer`), never a check that can fail.
    if lot.site_grade_pct is not None:
        ruling = slope_rules()
        if ruling.band(lot.site_grade_pct, lot.site_grade_source or "") == "red":
            check(SITE_GRADE_CHECK, lot.site_grade_pct, ruling.grade_red_over_pct, is_maximum=True)
    elif lot.site_grade_tried:
        unmeasured.add(SITE_GRADE)
    if lot.corridor_strip_failed:
        unmeasured.add(SPRINGWATER_STRIP)

    # A plan the fit misses by no more than its half foot is drawn and may be
    # GREEN (Steph 2026-09-25), so its doors are asked what any other plan's
    # are: its fit read as no fit at all, they went unasked (FOLLOWUPS 530).
    stood = fit if fit.fits or fitted.verdict is Verdict.fails else dataclasses.replace(fit, fits=True)
    # The front doors (FOLLOWUPS 153): a fit that stands the building turned,
    # its doors off the street, where nobody has read whether the code lets
    # the main entrance face a side yard. Unread is never a pass.
    if entrance_unsettled(rules, design) and (
        door_turned(design, stood, lot.street_bearings) or lot.entrance_drawn_turned
    ):
        unmeasured.add(ENTRANCE_TURNED)
    # The doors the code makes face a street, drawn away from every street
    # the lot abuts (rel4 move-read finding 2).
    if (
        stood.fits
        and lot.entrance_drawn_turned
        and (drawn_door_limit(rules, design) is not None or lot.end_door)
    ):
        unmeasured.add(ENTRANCE_DRAWN)
    # The street they face (FOLLOWUPS 153 round 2): where the code names
    # one of several streets, a lot with more than one -- or one whose
    # streets nobody measured -- cannot be shown to face the named one.
    if (
        stood.fits
        and entrance_street_named(rules, design)
        and (lot.corner or lot.through_lot or not lot.street_bearings)
    ):
        unmeasured.add(ENTRANCE_STREET)
    # The same where the code names the transit street of the highest class
    # (FOLLOWUPS 386): held where the city's map does not settle which one
    # that is, or nothing read it on a lot that may have several streets.
    if (
        stood.fits
        and entrance_street_transit(rules, design)
        and lot.entrance_street_read is not True
        and (
            lot.entrance_street_read is False
            or lot.corner
            or lot.through_lot
            or not lot.street_bearings
        )
    ):
        unmeasured.add(ENTRANCE_STREET)
    # Which way the street runs (FOLLOWUPS 164): where the code turns on how
    # the building stands to the street, a fit placed at some angle on a lot
    # that has a street line whose direction nobody measured cannot be shown
    # to stand that way. Unread is never a pass. A lot with no street line at
    # all is not this case: it keeps its own answer (NO_FRONTAGE, RED on
    # access or fit; coordinator 2026-11-10, no ruling opens landlocked lots).
    if (
        stood.fits
        and not lot.street_bearings
        and not lot.landlocked
        and fit.angle_deg is not None
        and turns_on_the_street(rules, design)
    ):
        unmeasured.add(STREET_DIRECTION)

    return out, unchecked, unmeasured


def _stacked_share(rules: ZoneResolution, lot: LotFacts) -> float:
    """Square feet the open-space SHARE adds to the open-space AREA, or 0.

    Beaverton Table 60.05.60.2 S8 (FOLLOWUPS 222): 15 percent of the gross
    site in the Cooper Mountain Community Plan area, "met in addition to the
    standards of Section 60.05.60.2.S4 through S6" -- S4 being the
    square-foot bands. Where ``open_space_pct_in_addition`` is stated the
    area check asks for the two together; checked apart, a lot holding
    either but not both would pass. Silent: the share is its own floor.
    """
    if rules.get("open_space_pct_in_addition") is not True:
        return 0.0
    pct = rules.get("open_space_min_pct")
    if pct is None:
        return 0.0
    return float(pct) / 100.0 * lot.lot_sqft


def _min_far_cannot_fit(checks: Sequence[CheckResult], lot: LotFacts, design: Design) -> bool:
    """Whether the missed FAR needs more pod footprints than measured ground."""
    miss = next(
        (c for c in checks if c.check == "min_far" and c.verdict is Verdict.fails),
        None,
    )
    pod_floor = design.ground_sqft * design.stories
    if miss is None or miss.observed <= 0 or miss.threshold <= 0:
        return False
    required = miss.threshold * pod_floor / miss.observed
    footprint = float(design.footprint.width_ft) * float(design.footprint.depth_ft)
    return clearly_cannot_fit(
        required, pod_floor, footprint, lot.buildable_area_sqft
    )


def cornice_owed(rules: ZoneResolution, design: Design) -> float | None:
    """The cornice height, inches, a flat roof needs here and the pod does not
    show (``flat_roof_cornice_min_in``); None where the code asks none or the
    pod's roof is pitched. A design that states no roof owes it too: nothing
    shows the roof is not flat."""
    need = rules.get("flat_roof_cornice_min_in")
    if need is None or isinstance(need, bool):
        return None
    pitch = design.roof_pitch_in_12
    if pitch is not None and pitch > 0:
        return None
    return float(need)


def parapet_owed(rules: ZoneResolution, design: Design) -> bool:
    """Whether a flat roof here needs a parapet of no printed height
    (``flat_roof_parapet_required``: Washington County 431-5.3 B(11)(e),
    Wilsonville 4.125(.14) Table V-3) that the pod does not show; False where
    the code asks none, the pod's roof is pitched, or a parapet with a figure
    (``flat_roof_cornice_min_in``) already holds the lot. A design that states
    no roof owes it too: nothing shows the roof is not flat."""
    if rules.get("flat_roof_parapet_required") is not True:
        return False
    if cornice_owed(rules, design) is not None:
        return False
    pitch = design.roof_pitch_in_12
    return not (pitch is not None and pitch > 0)


def height_floor_unshown(rules: ZoneResolution, design: Design) -> float | None:
    """The minimum building height, feet, the design clears on its overall
    ``height_ft`` but not on its ``structure_height_ft`` -- the floor a city's
    own way of measuring could still find the building under. None where the
    code states no floor, where the design misses it outright (the
    ``min_height_ft`` check says so), or where the structure alone clears it.
    A design that states no structure has shown no floor met but by its
    overall figure, so every floor that figure clears is unshown.

    2026-11-12 (rulings.yaml 2026-11-12-pod-height-19ft-1in-no-parapet): a
    design that states its ``measured_height_ft`` is tested on it by the
    ``min_height_ft`` check itself, met or missed, and is never held here.
    The hold remains for a design that states no measured height."""
    if design.measured_height_ft is not None:
        return None
    need = rules.get("min_building_height_ft")
    if need is None or isinstance(need, bool):
        return None
    need = float(need)
    if design.height_ft < need:
        return None
    shown = design.structure_height_ft
    if shown is not None and shown >= need:
        return None
    return need


def roof_garden_owed(rules: ZoneResolution, design: Design) -> int | None:
    """The storey limit (``flat_roof_outdoor_use_max_stories``) under which a
    flat roof here must be a roof garden or outdoor space, where the pod is
    that low and its roof is flat; None where the code asks none, the pod is
    taller, or its roof is pitched. A design that states no roof owes it too:
    nothing shows the roof is not flat."""
    most = rules.get("flat_roof_outdoor_use_max_stories")
    if most is None or isinstance(most, bool):
        return None
    if design.stories > int(most):
        return None
    pitch = design.roof_pitch_in_12
    if pitch is not None and pitch > 0:
        return None
    return int(most)


def roof_book_unread(rules: ZoneResolution, design: Design) -> bool:
    """True where a style book this corpus has not read sets the roof form
    (``roof_style_book_unread``) and the pod's roof is not stated pitched."""
    if rules.get("roof_style_book_unread") is not True:
        return False
    pitch = design.roof_pitch_in_12
    return not (pitch is not None and pitch > 0)


def roof_elements_owed(rules: ZoneResolution, design: Design) -> int | None:
    """The count of roof design elements (``roof_design_elements_min``) a flat
    roof here must reach with add-ons the pod does not show; None where the
    code asks none or the pod's roof is pitched. A design that states no roof
    owes it too: nothing shows the roof is not flat."""
    need = rules.get("roof_design_elements_min")
    if need is None or isinstance(need, bool):
        return None
    pitch = design.roof_pitch_in_12
    if pitch is not None and pitch > 0:
        return None
    return int(need)


def approaches_missing(rules: ZoneResolution, design: Design) -> int:
    """How many driveway approaches the code asks beyond the one the plan
    draws: ``ceil(units / driveway_units_per_approach) - PLAN_APPROACHES``,
    0 where the code states no such requirement."""
    per = rules.get("driveway_units_per_approach")
    if not per:
        return 0
    return max(0, math.ceil(design.units / per - 1e-9) - PLAN_APPROACHES)


def approaches_overridden(rules: ZoneResolution, design: Design) -> int:
    """How many approaches a city's own per-unit rule would ask of the plan
    when state law has overridden it, 0 where it asks no more than the plan
    draws or was not overridden. ``approaches_missing`` is the rule standing;
    this is the rule shadowed, kept so a page can say both."""
    held = rules.values.get("driveway_units_per_approach")
    if held is None or not held.preempted or not held.shadowed:
        return 0
    asked = math.ceil(design.units / held.shadowed - 1e-9)
    return asked if asked > PLAN_APPROACHES else 0


def _slope_closer(lot: LotFacts) -> bool:
    """Whether the plan's ground falls enough to want a closer look and not
    so much that a check failed on it (Steph 2026-10-04)."""
    if lot.site_grade_pct is None:
        return False
    return slope_rules().band(lot.site_grade_pct, lot.site_grade_source or "") == "closer"


def _outdoor_shape(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    fit: Fit,
    fitted: CheckResult,
    policy: SlackPolicy,
    out: list[CheckResult],
    unchecked: list[str],
    unmeasured: set[str],
) -> None:
    """Whether the open space the amount check counted comes in the SHAPE asked.

    FOLLOWUPS 7(b). Two codes state a shape beside the amount, and an amount
    is no evidence of either: a lot with thousands of square feet left over
    can hold no 12 ft square once a turned pod, its lane and its court stand
    on it.

    * **One square, anywhere legal** (``open_space_min_dimension_ft``):
      Portland 33.110.240 -- 250 sq ft (200 in R2.5) in one piece that a 12
      by 12 square (10 by 10) fits inside, off vehicle area, outside the
      front building setback, allowed into the side and rear setbacks.
    * **A patio off each home** (``private_open_space_min_dimension_ft``):
      Milwaukie 19.505.3.D.1 -- 96 sq ft per ground-floor home, 5 ft its
      least dimension, directly accessible from the unit.

    What the screen knows of the ground is the fit: a window ``across_ft``
    wide and ``best_depth_ft`` deep, the building at its front, the court
    behind, and how far the court could still slide back (the fit check's
    slack, which already counts the rear strip the court may use). Nothing
    here knows the lot outside that window. So a shape found inside the
    window is PROVEN and the check passes; a shape not found there may still
    exist beside it, and the honest answer is that nobody measured it -- the
    lot is held out of GREEN on the fact (``UNSHAPED``), never failed on it.
    The bridge then measures the square on the lot's own ground
    (``LotFacts.outdoor_square_ft``, ``flats.fit.outdoor``) and it decides
    both ways. On run 0928 inputs, of 6,085 Portland single-dwelling plans
    green before this check, 5,516 stay green, 569
    are a real miss (mostly a pod turned end-on on a 50 ft lot, a strip of
    6-10 ft beside it) and none stay unmeasured; no Milwaukie lot moves,
    where nothing is green today.
    """
    where = rules.jurisdiction
    parks = design.parking.parks
    across = court_across(design, rules, lot.alley, corner=lot.corner, fix=_fix(fit))
    # Ground behind the court the court need not use: the fit's own spare
    # depth, across the whole searched width. Never negative.
    behind = max(0.0, fitted.observed - fitted.threshold)

    def proven(name: str, observed: float | None, threshold: float) -> None:
        if observed is not None and observed >= threshold:
            out.append(
                policy.evaluate(name, observed, threshold, is_maximum=False, jurisdiction=where)
            )
            return
        unchecked.append(name)
        unmeasured.add(UNSHAPED)

    area = rules.get("open_space_min_sqft")
    side = rules.get("open_space_min_dimension_ft")
    if side is not None:
        side = float(side)
        need = float(area) if area is not None else side * side
        best: float | None = None
        if fit.court_across_ft is not None:
            # An L (FOLLOWUPS 4(a)): nothing beside or behind the court is
            # proven ground; the square measured on the lot answers.
            pass
        elif fit.across_ft is not None and fit.orientation is not None:
            regions = [(fit.across_ft, behind)]
            if not fit.column:
                # Beside the court, behind the building: the window's width
                # less the paved row (or the lane reaching it, if wider), as
                # deep as the window runs past the building's rear wall.
                paved_w = max(across.width_ft, across.lane_ft) if parks else 0.0
                if fit.beside:
                    paved_w = max(paved_w, _beside_for(design, rules, lot, fit).band_ft)
                regions.append(
                    (fit.across_ft - paved_w, max(0.0, fit.best_depth_ft - fit.required_ft))
                )
            for w, d in regions:
                if w > 0 and w * d >= need:
                    shape = min(w, d)
                    best = shape if best is None else max(best, shape)
        if lot.outdoor_square_drawn_ft is not None:
            # Measured on the plan the lot shows (FOLLOWUPS 319): the answer.
            out.append(
                policy.evaluate(
                    "open_space_shape",
                    lot.outdoor_square_drawn_ft,
                    side,
                    is_maximum=False,
                    jurisdiction=where,
                )
            )
        elif (best is None or best < side) and lot.outdoor_square_ft is not None:
            # Not in the window: the square measured on the lot's own ground
            # answers it, both ways. A miss there is a real miss -- the lot
            # less its front yard, the building, its pavement and its overlays
            # holds no such square in a piece big enough.
            out.append(
                policy.evaluate(
                    "open_space_shape",
                    max(lot.outdoor_square_ft, best or 0.0),
                    side,
                    is_maximum=False,
                    jurisdiction=where,
                )
            )
        else:
            proven("open_space_shape", best, side)

    patio = rules.get("private_open_space_min_dimension_ft")
    if patio is not None:
        patio = float(patio)
        each = float(area) / design.units if area is not None else patio * patio
        unit_w = design.footprint.width_ft / design.units
        deep: float | None = None
        if fit.court_across_ft is not None:
            # An L (FOLLOWUPS 4(a)): the homes away from the lane have no
            # proven ground behind them.
            deep = None
        elif fit.across_ft is not None and fit.orientation is Orientation.width_facing:
            # Behind each home's rear wall: the standoff before the first
            # stall is not pavement, and the court can slide back by the
            # fit's spare depth. The front yard is not counted -- whether a
            # patio may stand in Milwaukie's 20 ft front setback is a ruling
            # nobody has made.
            gap = design.parking.building_gap_ft if parks else 0.0
            if parks and (stated := rules.get("parking_building_buffer_ft")) is not None:
                gap = max(gap, float(stated))
            deep = gap + behind
        elif fit.across_ft is not None and fit.orientation is Orientation.depth_facing:
            # Turned end-on, each home opens on a flank; the only flank strip
            # the window holds is what the court's row left beside the
            # building on the side away from the lane.
            deep = max(0.0, fit.across_ft - fit.depth_ft - across.lane_ft)
        got = min(unit_w, deep) if deep is not None and unit_w * deep >= each else None
        proven("private_open_space_shape", got, patio)


def _use_path(
    rules: ZoneResolution,
    config: Configuration | None,
    policy: ReliefOutcome,
    cleared: frozenset[str] = frozenset(),
) -> tuple[ReliefOutcome, bool, tuple[str, str] | None]:
    """The cheapest way past a use prohibition, whether one turns on a fact
    nobody measured, and -- where a statute clears the approval a path asks
    for -- ``(approval, cite)`` of the path that then needs no application.

    Two sources. The relief policy (``policy``, :meth:`ReliefPolicy.for_use`)
    and the zone's own encoding: an exception to ``quadplex_allowed`` that
    names a relief -- LR-7's conditional use, the state's middle housing law
    over a code that has not caught up (Steph 2026-09-30) -- is the code
    enumerating the path. It opens only where every other condition it
    names holds; one resting on a site fact in ``config.unknown`` makes the
    lot a question rather than a RED. A variant that needs an election or a
    design this run did not make opens nothing.

    ``cleared`` names the approvals a statute reduces to the clear and
    objective standards on this lot (:data:`CLEAR_OBJECTIVE_RELIEF` where
    :func:`clear_objective_reaches`): a path asking for nothing else, with
    every other condition it names held, is no application at all.
    """
    held = set(rules.conditions)
    unknown = set(config.unknown) if config is not None else set()
    best = policy
    pending = False
    r = rules.values.get("quadplex_allowed")
    for when, value, cite in r.relief if r is not None else ():
        if value is not True:
            continue
        asks = [c for c in when if CONDITIONS[c].kind == "relief"]
        rest = set(when) - set(asks) - held
        if rest:
            pending = pending or rest <= unknown
            continue
        if asks and set(asks) <= cleared:
            return best, False, ("+".join(sorted(asks)), cite)
        tier = max((CONDITIONS[c].tier for c in asks), key=lambda t: t.rank)
        if best.available and best.tier.rank <= tier.rank:
            continue
        # Read: the path is quoted from the code or statute that grants it.
        best = ReliefOutcome(best.check, tier, "+".join(sorted(asks)), cite, confirmed=True)
    return best, pending and not best.available, None


def clear_objective_reaches(rules: ZoneResolution, lot: LotFacts) -> bool:
    """Whether ORS 197A.400 holds the city to clear and objective standards
    for the pod on this lot (Steph 2026-10-15, FOLLOWUPS 85).

    The statute reaches housing inside an urban growth boundary
    (197A.400(1)(c)(A)) unless an exception in (2) covers the area: the rules
    say so (``clear_objective_housing``, true on the state layer, false on a
    layer an exception covers), and the lot must be known to lie inside a UGB
    (:attr:`LotFacts.inside_ugb`). Where it reaches, a conditional use or a
    judgement review (:data:`CLEAR_OBJECTIVE_RELIEF`) and a review that may
    add conditions (:func:`review_with_conditions`) are judged on the
    measured standards alone: GREEN with CLEAR-OBJECTIVE. A measured standard
    the pod misses is still RED, a use the code does not list is still RED,
    and a zone with no clear standards to judge by is still unknown.
    """
    return lot.inside_ugb is True and rules.get("clear_objective_housing") is True


def _unconfirmed(outcomes: Sequence[ReliefOutcome]) -> tuple[str, ...]:
    """Whether this answer leans on a relief path nobody has read.

    A yellow resting on an assumed adjustment chapter is still the right
    colour — assuming relief exists is the recall-biased default — but it is a
    claim, and a claim has to say so.
    """
    leaning = any(o.available and not o.confirmed for o in outcomes)
    return (RELIEF_UNCONFIRMED,) if leaning else ()


def _unencoded(field: str, rules: ZoneResolution) -> bool:
    """Whether a standard the screen could not measure against is a hole.

    Only a required field nothing supplies is one. Two other silences look
    the same from the check's side and are answers, not holes, and the
    resolver already tells them apart when it counts ``missing_required``:
    the code was read and states no such standard (``exempt: true`` --
    Portland has no parking minimum), or states it in the other unit (a
    storey cap where the chapter prints no height in feet). Reporting either
    as "we never encoded it" sends somebody to look for a number that does
    not exist, and -- found by the first county run, 2026-09-17 -- left every
    Portland lot uncertifiable however many signatures it collected.
    """
    if field not in REQUIRED_FIELDS or field in rules.exempted:
        return False
    alternative = ALTERNATIVES.get(field)
    return alternative is None or alternative not in rules.values


def _court_beyond_rear(
    design: Design,
    rules: ZoneResolution,
    carved_rear_ft: float | None = None,
    alley: Alley | None = None,
    *,
    column: bool = False,
    stalls: int | None = None,
    corner: bool = False,
    fix: Fix | None = None,
    doubt_buffer_ft: float | None = None,
    lot_width_ft: float | None = None,
) -> float:
    """Depth the parking court needs past the envelope's rear edge, in feet.

    The court sits between the building's rear wall and the rear lot line,
    and the envelope has already had a rear setback taken off it -- so that
    strip is land the court may use, and only the excess is charged. This is
    the same overlap ``paper_fit`` states (:func:`flats.score.paper.behind_wall_ft`);
    where the code keeps parking out of required yards
    (``parking_required_yard_prohibited``, Cornelius 18.145.010 (B), Steph's
    ruling of 2026-10-01) the two stack instead, and the court is charged in
    full in front of the yard. A zone stating no rear setback charges the
    whole court, which is both conservative and correct: no yard, no shared
    ground.

    ``carved_rear_ft`` is the strip the envelope actually lost, when that is
    not the number these rules resolve (:attr:`LotFacts.envelope_rear_ft`).
    The building must stand the RESOLVED rear setback off the line and the
    court needs its own depth behind the wall, so the ground behind the wall
    is ``max(court, rear)`` either way (``court + rear`` where the yard is
    kept clear); what the envelope still owes of it is that less the strip
    already cut. With the two numbers equal this is the
    old ``max(0, court - rear)``. With the rules relaxing the rear below the
    cut (Portland's 0 ft against a commercial neighbour, envelope cut at 10)
    the strip is wider than the rules ask and the court parks in it; with the
    rules tightening above the cut (Oregon City's 20 ft against a house,
    envelope cut at 0) the wall has to move that much deeper into the
    envelope, and the charge says so. Never negative: a strip deeper than the
    court hands the building back no depth.

    ``alley`` is the lot's alley, where it has one: the court it feeds from
    the rear may be a stall and a back-out shortfall rather than a stall and
    an aisle (:func:`flats.score.paper.court_depth`). ``column`` charges the
    other plan a side alley allows, ``stalls`` of them standing along it
    (:func:`flats.score.paper.side_column`); the caller asks for it only
    where that plan exists. For the row, ``stalls`` is the count a
    part-covered rear alley has to be long enough for before it serves as
    the aisle (:meth:`flats.score.paper.Alley.rear_aisle_for`); the charged
    floor when omitted. ``fix`` is the room to turn the fit took for the
    row (:attr:`flats.fit.rectangle.Fit.court_fix`); a deeper aisle is
    depth (:func:`flats.score.paper.court_depth`, ``corner`` as there).
    """
    crossing = 0.0  # the drive from the rear alley, where one feeds the court
    if column:
        got = side_column(design, rules, alley, stalls)
        assert got is not None, "a column court was charged where no side alley offers one"
        court = got[0]
        yard = endwise_yard_ft(rules, alley)
        if yard is not None:
            # A column along a rear alley runs toward a side line, not the
            # rear one: the yard it may share is that line's, and the strip
            # the envelope lost there is the same number.
            return max(0.0, court + (doubt_buffer_ft or 0.0) - yard)
    else:
        court, court_from_code = court_depth(
            design, rules, alley, stalls, corner=corner, fix=fix
        )
        crossing = alley_drive_ft(design, rules, alley, court_from_code)
    rear_held = rules.get("setback_rear_ft")
    rear_ft = float(rear_held) if isinstance(rear_held, (int, float)) else 0.0
    carved = rear_ft if carved_rear_ft is None else float(carved_rear_ft)
    court_width_ft = (
        got[0]
        if column
        else court_across(design, rules, alley, corner=corner, fix=fix).width_ft
    )
    return max(
        0.0,
        behind_wall_ft(
            court,
            rear_ft,
            rules,
            court_width_ft=court_width_ft,
            lot_width_ft=lot_width_ft,
            crossing_ft=crossing,
            lot_line_buffer_override_ft=doubt_buffer_ft,
        )
        - carved,
    )


def _court_over(
    design: Design,
    rules: ZoneResolution,
    carved_rear_ft: float | None = None,
    alley: Alley | None = None,
    *,
    column: bool = False,
    stalls: int | None = None,
    corner: bool = False,
    fix: Fix | None = None,
    lot_width_ft: float | None = None,
) -> float:
    """How far the court runs past the window the fit asks for, in feet
    (FOLLOWUPS 33): the court's depth less what :func:`_court_beyond_rear`
    charges the envelope for -- the stretch credited to the rear yard.

    The fit used to take that credit on trust: any window deep enough for
    the building and the charge passed, wherever it stood, and on about
    6,000 green answers (run 59) the court the credit stood for ran off the
    lot through a side line or a street. Handed to the Fitter as
    ``over_ft``, the stretch has to land on ground a court may use
    (:attr:`flats.fit.rectangle.Fitter.ground`) past the window's far end.
    """
    if column:
        got = side_column(design, rules, alley, stalls)
        assert got is not None, "a column court was charged where no side alley offers one"
        court = got[0]
    else:
        court, _court_from_code = court_depth(
            design, rules, alley, stalls, corner=corner, fix=fix
        )
    beyond = _court_beyond_rear(
        design,
        rules,
        carved_rear_ft,
        alley,
        column=column,
        stalls=stalls,
        corner=corner,
        fix=fix,
        lot_width_ft=lot_width_ft,
    )
    return max(0.0, court - beyond)


#: The checks a court's shape moves: how far it reaches, and the ground its
#: pavement takes from the yard. A fix that fits but fails only these may
#: pass on another fix (:func:`flats.ingest.quadfit`); any other failure
#: stands whatever the court.
COURT_SHAPED = frozenset(
    {
        "fit_ft",
        "fit_across_ft",
        "open_space_shape",
        "private_open_space_shape",
        "landscaped_pct",
        "open_space_pct",
        "open_space_sqft",
        "impervious_pct",
    }
)


#: THE L COURT (FOLLOWUPS 4(a); Steph 2026-11-30, "build the L-shaped
#: parking court"). Off, :func:`fit_for` answers exactly as before the L was
#: built; the switch exists so a test can prove that (no lot that passes
#: today changes), never to turn the L off in a run.
L_COURT = True
#: The L is searched only inside :func:`l_court_pass`: the bridge screens
#: every lot with the rectangle first, whole -- both forms, the side-door
#: and narrow-lane searches, the foundation -- and only a lot whose kept
#: plan still misses on its court is screened again with the L
#: (:func:`flats.ingest.quadfit.screen_lot`). Outside a pass the fit is the
#: rectangle's, so no caller meets an L it did not ask for.
_L_PASS: contextvars.ContextVar[bool] = contextvars.ContextVar("flats_l_court_pass", default=False)
#: One L court the search found: the design, the room to turn its court was
#: searched with (:attr:`Fit.court_fix`, which sets the court's width) and
#: the orientation the L stood in (:meth:`Fitter.fit_l`). The candidate the
#: next-L retry withholds (:func:`flats.ingest.quadfit.l_court_next`). Not
#: the angle: the grids are a degree apart, so the next-deepest L at the
#: same fix is almost always the same L a degree turned, and the screen's
#: own retries already draw the L taken at the other angles and placements
#: where the hose misses it (:func:`flats.ingest.quadfit.fire_checked`).
LKey = tuple[str, "tuple[float, float, float] | None", Orientation]
#: The L courts this pass may not take: the ones an earlier pass took, whose
#: drawn plan then failed a check another L could pass.
_L_WITHHELD: contextvars.ContextVar[frozenset[LKey]] = contextvars.ContextVar(
    "flats_l_court_withheld", default=frozenset()
)
#: Where this pass records every L court :func:`_l_court` hands back.
_L_TAKEN: contextvars.ContextVar[set[LKey] | None] = contextvars.ContextVar(
    "flats_l_court_taken", default=None
)


def l_key(design: Design, fit: Fit) -> LKey:
    """The L candidate ``fit`` stands on (:data:`LKey`)."""
    assert fit.orientation is not None
    return (design.id, fit.court_fix, fit.orientation)


@contextlib.contextmanager
def l_court_pass(
    *, withheld: frozenset[LKey] = frozenset(), taken: set[LKey] | None = None
):
    """Search the L court (:func:`fit_for`) inside this block.

    ``withheld``: L candidates (:data:`LKey`) the search skips, so it takes
    the next one in its own order -- the least-paving fix first, then of
    its orientations the one with the deepest court run
    (:meth:`Fitter.fit_l`). ``taken``: a set every L the
    search hands back is added to."""
    tokens = (_L_PASS.set(True), _L_WITHHELD.set(withheld), _L_TAKEN.set(taken))
    try:
        yield
    finally:
        _L_TAKEN.reset(tokens[2])
        _L_WITHHELD.reset(tokens[1])
        _L_PASS.reset(tokens[0])


def l_court_live() -> bool:
    """Whether :func:`fit_for` tries the L court here."""
    return L_COURT and _L_PASS.get()


#: THE COURT BESIDE, A HAIR SHORT OR A LITTLE TURNED (FOLLOWUPS 659). Outside
#: a pass :func:`fit_for` takes the court beside the building only where it
#: clears on the half-foot grid at the street's own bearings, and a lot it
#: does not clear is read on the row behind the building: a lot whose court
#: beside misses by an inch is reported as the row's miss of 58 ft, so nothing
#: measures it finer and no tolerance reaches it; and a lot whose side lines
#: lean two degrees off its street has no room at the street's bearing. Inside
#: :func:`beside_near_pass` the court beside is searched at the angles near
#: the street's too, and its nearest miss is the lot's answer. The bridge runs
#: the pass last, whole, and keeps it only where it is better
#: (:func:`flats.ingest.quadfit.beside_near_checked`).
_BESIDE_NEAR: contextvars.ContextVar[bool] = contextvars.ContextVar("flats_beside_near", default=False)
#: Where the screen before the pass records each design the pass could answer.
_BESIDE_SEEN: contextvars.ContextVar[set[str] | None] = contextvars.ContextVar(
    "flats_beside_near_seen", default=None
)
#: How far off the street's bearing the pass turns the building and its court.
BESIDE_TURN_DEG = 12.0


@contextlib.contextmanager
def beside_near_pass() -> Iterator[None]:
    """Take the court beside the building at its nearest miss, at the angles
    near the street's (:func:`fit_for`), inside this block."""
    token = _BESIDE_NEAR.set(True)
    try:
        yield
    finally:
        _BESIDE_NEAR.reset(token)


@contextlib.contextmanager
def beside_near_seen(seen: set[str]) -> Iterator[None]:
    """Collect in ``seen`` the design ids :func:`beside_near_pass` would find
    a court beside for, inside this block; no answer changes."""
    token = _BESIDE_SEEN.set(seen)
    try:
        yield
    finally:
        _BESIDE_SEEN.reset(token)


def off_bearing_deg(a: float, b: float) -> float:
    """How far apart two bearings are, a half turn being the same one."""
    return abs((a - b + 90.0) % 180.0 - 90.0)


def _beside_angles(street_deg: tuple[float, ...], fit: Fit) -> tuple[float, ...]:
    """The angles ``fit``'s court beside was found at: the street's, and its
    own where the pass turned it (:func:`beside_near_pass`)."""
    if not fit.beside or fit.angle_deg is None or any(off_bearing_deg(fit.angle_deg, b) < 1e-6 for b in street_deg):
        return street_deg
    return (*street_deg, fit.angle_deg)


#: How far short of its court the rectangle must fall before the L is tried,
#: in feet: the ``fit_ft`` tolerance in ``flats/config/slack.yaml`` (a miss
#: inside it is already GREEN with ``tight_fit``, Steph 2026-09-25), so a lot
#: that passes on the tolerance keeps the rectangle it passed on. A test
#: holds this at or above the policy's figure.
L_TRY_BELOW_FT = 0.5


def _l_court(
    fitter: Fitter,
    design: Design,
    rules: ZoneResolution,
    *,
    axis_required: bool,
    placement: bool,
    carved_rear_ft: float | None,
    alley: Alley | None,
    corner: bool,
    lot_width_ft: float | None,
    menu: Sequence[Fix] | None,
) -> Fit | None:
    """The plan with its court in an L (:meth:`Fitter.fit_l`), or None.

    Tried by :func:`fit_for` only where every other arrangement misses
    outright. The court is the one the row behind charges -- the same
    stalls, aisle, standoff and room to turn, fix by fix in the menu's
    order (least paving first) -- standing against the lane's outer edge so
    the lane runs onto its aisle, the plan :class:`flats.fit.turning.Court`
    proves. A court fed across a side yard (a side street, a side alley)
    has no lane edge to stand against, and stays the rectangle.

    A row of stalls backing straight out into a REAR alley has no lane at
    all, so it needs none to stand against (FOLLOWUPS 281, rear-l-court
    2026-12-16: 1N1E08CD17500, 1N1E16BB05300): it stands behind either end
    of the building's strip. That only while the alley is the court's aisle
    (:func:`flats.score.paper.court_depth` charged the back-out); where the
    court stands against the alley is the bridge's to read, as for the
    rectangle (:func:`flats.fit.draw.stretch_window`). A plan stood endwise
    to the alley has its own column, and no L. An alley the code does not
    send the driveway to changes nothing: the lane comes in from the
    street, and so does the L's.
    """
    if not (l_court_live() and design.parking.parks):
        return None
    if alley is not None and alley.endwise:
        return None
    fed = alley_fed(rules, alley)
    across = court_across(design, rules, alley, corner=corner)
    withheld = _L_WITHHELD.get()
    for option in menu if menu is not None else (across.fixes or (across.fix,)):
        court = court_across(design, rules, alley, corner=corner, fix=option)
        if not court.stalls:
            continue
        if fed:
            _, used = court_depth(design, rules, alley, corner=corner, fix=court.fix)
            if court.lane_ft > 0 or "parking_alley_backout_ft" not in used:
                continue
        elif court.lane_ft <= 0:
            continue
        skip = frozenset(o for d, f, o in withheld if d == design.id and f == court.fix)
        lane_ov = side_yard_lane_overlap_ft(rules, court.lane_ft, corner=corner)
        court_ov = side_yard_court_overlap_ft(
            rules, court.width_ft, lane_ft=court.lane_ft, corner=corner
        )
        got = fitter.fit_l(
            design.footprint.width_ft,
            design.footprint.depth_ft,
            lane_ft=court.lane_ft - lane_ov + design.flank_reserve_ft,
            court_width_ft=court.width_ft - court_ov,
            beyond_ft=_court_beyond_rear(
                design, rules, carved_rear_ft, alley, corner=corner, fix=court.fix,
                lot_width_ft=lot_width_ft,
            ),
            over_ft=_court_over(
                design, rules, carved_rear_ft, alley, corner=corner, fix=court.fix,
                lot_width_ft=lot_width_ft,
            ),
            allow_flip=not axis_required,
            placement=placement,
            lane_low_only=lane_ov > 0 or court_ov > 0,
            skip=skip,
        )
        if got is not None:
            got = dataclasses.replace(got, court_fix=court.fix, stalls=court.stalls)
            taken = _L_TAKEN.get()
            if taken is not None:
                taken.add(l_key(design, got))
            return got
    return None


def _fix(fit: Fit) -> Fix | None:
    """The room to turn ``fit`` was searched with, None where it records none."""
    return None if fit.court_fix is None else Fix(*fit.court_fix)


def _beside_for(design: Design, rules: ZoneResolution, lot: LotFacts, fit: Fit) -> Beside:
    """The court beside the building that :func:`fit_for` searched for this lot."""
    got = side_court(
        design, rules, lot.alley, corner=lot.corner, frontage_ft=lot.cap_frontage_ft, fix=_fix(fit)
    )
    assert got is not None, "a court beside the building was charged where none is offered"
    return got


def _beside_beyond(
    beside: Beside,
    deep_ft: float,
    rules: ZoneResolution,
    carved_rear_ft: float | None = None,
    *,
    doubt_buffer_ft: float | None = None,
    lot_width_ft: float | None = None,
) -> float:
    """Depth a court BESIDE a building ``deep_ft`` deep needs past the
    envelope's rear edge (:func:`flats.score.paper.side_court`).

    The court behind the building needs its whole depth behind the wall
    (:func:`_court_beyond_rear`); this one stands beside the building and
    needs behind the wall only what its row runs past it
    (:meth:`flats.score.paper.Beside.overhang_ft`) -- nothing where the row
    is no longer than the building is deep. The building itself still has to
    stand the RESOLVED rear setback off the line, and that part runs past
    the wall into the same yard, so the two share it on the court-behind
    bargain: the ground behind the wall is the deeper of the overhang and
    the rear setback -- the two stacked where the code keeps parking out of
    required yards (:func:`flats.score.paper.behind_wall_ft`) -- less the
    strip the envelope already lost. ``inf`` where the row may not run past
    the wall and would.
    """
    overhang = beside.overhang_ft(deep_ft)
    if math.isinf(overhang):
        return math.inf
    rear_held = rules.get("setback_rear_ft")
    rear_ft = float(rear_held) if isinstance(rear_held, (int, float)) else 0.0
    carved = rear_ft if carved_rear_ft is None else float(carved_rear_ft)
    return max(
        0.0,
        behind_wall_ft(
            overhang,
            rear_ft,
            rules,
            court_width_ft=beside.band_ft,
            lot_width_ft=lot_width_ft,
            lot_line_buffer_override_ft=doubt_buffer_ft,
        )
        - carved,
    )


def _parking_setback_doubt_fails(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    fit: Fit,
    checks: Sequence[CheckResult],
    unchecked: Sequence[str],
    policy: SlackPolicy,
) -> bool:
    """Whether a passing encoded fit fails under its stricter keep-off figure.

    Not gated on ``rules.trusted``: Troutdale's rules are unsigned, and the
    gate threw away the drawn-court doubt the bridge had found (FOLLOWUPS 150
    round-4 mini check: 45 of 132 false GREENs stood). The doubt only ever
    holds a lot out of GREEN, so it runs on unsigned rules too."""
    if rules.get("parking_required_yard_prohibited") is not True:
        return False

    doubt = lot_line_buffer_doubt_ft(rules)
    rear = rules.get("setback_rear_ft")
    rear_ft = float(rear) if isinstance(rear, (int, float)) else 0.0
    used = max(rear_ft if yards_kept_clear(rules) else 0.0, lot_line_buffer_ft(rules))
    if doubt <= used:
        return False

    fit_check = next((check for check in checks if check.check == "fit_ft"), None)
    if (
        fit_check is None
        or fit_check.verdict is Verdict.fails
        or "fit_across_ft" in unchecked
    ):
        return False
    if lot.parking_setback_doubt_checked:
        return lot.parking_setback_doubt_failed
    if lot.parking_setback_doubt_failed:
        return True

    if fit.beside:
        doubt_beyond = _beside_beyond(
            _beside_for(design, rules, lot, fit),
            fit.required_ft,
            rules,
            lot.envelope_rear_ft,
            doubt_buffer_ft=doubt,
            lot_width_ft=lot.lot_width_ft,
        )
    else:
        doubt_beyond = _court_beyond_rear(
            design,
            rules,
            lot.envelope_rear_ft,
            lot.alley,
            column=fit.column,
            corner=lot.corner,
            fix=_fix(fit),
            doubt_buffer_ft=doubt,
            lot_width_ft=lot.lot_width_ft,
        )
    doubt_check = policy.evaluate(
        "fit_ft",
        fit_check.observed,
        fit.required_ft + doubt_beyond,
        is_maximum=False,
        jurisdiction=rules.jurisdiction,
    )
    return doubt_check.verdict is not Verdict.passes


def _beside_over(
    beside: Beside,
    deep_ft: float,
    rules: ZoneResolution,
    carved_rear_ft: float | None = None,
    *,
    lot_width_ft: float | None = None,
) -> float:
    """How far a court BESIDE a building ``deep_ft`` deep runs past the
    window the fit asks for (FOLLOWUPS 33(a)): what its row runs past the
    rear wall less what :func:`_beside_beyond` charges the envelope for --
    the stretch credited to the rear yard, which has to land on the court's
    ground as the court behind's does (:func:`_court_over`). 0 where the row
    may not run past the wall at all."""
    overhang = beside.overhang_ft(deep_ft)
    if math.isinf(overhang):
        return 0.0
    return max(
        0.0,
        overhang
        - _beside_beyond(
            beside, deep_ft, rules, carved_rear_ft, lot_width_ft=lot_width_ft
        ),
    )


def seats(
    fitter: Fitter,
    design: Design,
    rules: ZoneResolution,
    *,
    axis_required: bool = False,
    carved_rear_ft: float | None = None,
    alley: Alley | None = None,
    corner: bool = False,
    frontage_ft: float | None = None,
    street_deg: tuple[float, ...] = (),
    fix: Fix | None = None,
    lot_width_ft: float | None = None,
) -> int | None:
    """How many stalls the lot seats -- the number beside the colour.

    Counts up from the charged floor to the most the zone lets the design
    draw (:attr:`flats.score.paper.Across.most`), asking the envelope at
    each count for a row that wide beside the building, at the depth the
    building and its court need past the rear yard, in every orientation
    the zone allows, and keeps the best. Same shape as the county map's
    ``stalls_provided`` since 2026-07-28: a lot is green at the floor and
    the count says how much more it holds. Steph, 2026-09-18: *"same as the
    county map. 4 is enough to sell."*

    Cheap on purpose. A count whose row is no wider than the building and
    its lane costs nothing -- the floor's search already found that window
    -- and each wider one is a single yes/no over the grids
    (:meth:`flats.fit.rectangle.Fitter.holds`), stopping at the first no.
    The pod's 56 ft side and 12 ft lane are 68 ft across, which seats seven
    at 9 ft for free; only the eighth is a question.

    Beside a side alley the stalls may stand in a column along it instead
    (:func:`flats.score.paper.side_column`): no wider than the building, one
    stall's width deeper per car. Each count is asked of both plans and the
    lot seats the most either holds.

    Where the code leaves the side of the building open to a court
    (:func:`flats.score.paper.side_court`) the row may stand BESIDE the
    building instead, along the lot: the building's side plus the court's
    band across, and one stall's width further along per car, charged past
    the rear wall only where the row outruns the building, searched only
    along the street (``street_deg``, :meth:`Fitter.fit_beside`). The same
    count, asked of that plan too.

    One row, behind or beside -- or, for a plan the screen's last try
    drew as TWO FACING ROWS (:mod:`flats.score.two_rows`, FOLLOWUPS 282),
    two, each count split the narrowest way
    (:meth:`flats.score.paper.Across.width_for`). The county map also draws
    two rows where the room behind is deep enough on its own lots and
    counts more on those than this does (FOLLOWUPS 4(a)); the colour is
    charged at the floor and does not move on it.

    The row is counted with the room to turn the fit took (``fix``).

    Returns 0 where not even the floor holds at that depth, and ``None``
    for a design with no court to count.
    """
    across = court_across(design, rules, alley, corner=corner, fix=fix)
    if not across.stalls:
        return None
    fix = across.fix
    # The depth behind the building per count: a row longer than the stretch
    # a part-covered rear alley runs keeps its own aisle (Steph 2026-09-28).
    behind = {
        n: _court_beyond_rear(
            design,
            rules,
            carved_rear_ft,
            alley,
            stalls=n,
            corner=corner,
            fix=fix,
            lot_width_ft=lot_width_ft,
        )
        for n in range(across.stalls, across.most + 1)
    }
    over = {
        n: _court_over(
            design,
            rules,
            carved_rear_ft,
            alley,
            stalls=n,
            corner=corner,
            fix=fix,
            lot_width_ft=lot_width_ft,
        )
        for n in range(across.stalls, across.most + 1)
    }
    column = side_column(design, rules, alley) is not None
    best = 0
    for orientation, side, deep in design.oriented(axis_required=axis_required):
        seated = 0
        held: tuple[float, float, float] | None = None
        for n in range(across.stalls, across.most + 1):
            # One row side by side, or two facing rows (FOLLOWUPS 282).
            court_width = across.width_for(n)
            lane_overlap = side_yard_lane_overlap_ft(rules, across.lane_ft, corner=corner)
            court_overlap = side_yard_court_overlap_ft(
                rules, court_width, lane_ft=across.lane_ft, corner=corner
            )
            ask = (
                max(
                    side + across.lane_ft - lane_overlap + design.flank_reserve_ft,
                    court_width - court_overlap,
                ),
                deep + behind[n],
                over[n],
            )
            if ask != held and not fitter.holds(
                ask[0], ask[1], over_ft=ask[2], orientation=orientation
            ):
                break
            held = ask
            seated = n
        if column:
            for n in range(max(seated + 1, across.stalls), across.most + 1):
                along = deep + _court_beyond_rear(
                    design,
                    rules,
                    carved_rear_ft,
                    alley,
                    column=True,
                    stalls=n,
                    lot_width_ft=lot_width_ft,
                )
                run = _court_over(
                    design,
                    rules,
                    carved_rear_ft,
                    alley,
                    column=True,
                    stalls=n,
                    lot_width_ft=lot_width_ft,
                )
                lane_overlap = side_yard_lane_overlap_ft(
                    rules, across.lane_ft, corner=corner
                )
                if not fitter.holds(
                    side + across.lane_ft - lane_overlap + design.flank_reserve_ft,
                    along,
                    over_ft=run,
                    orientation=orientation,
                ):
                    break
                seated = n
        for n in range(max(seated + 1, across.stalls), across.most + 1):
            if not street_deg:
                break
            row = side_court(design, rules, alley, corner=corner, frontage_ft=frontage_ft, stalls=n)
            if row is None:
                break
            extra = _beside_beyond(
                row, deep, rules, carved_rear_ft, lot_width_ft=lot_width_ft
            )
            overlap = beside_overlap_ft(design, rules, row.band_ft, corner=corner)
            if math.isinf(extra) or not fitter.holds(
                side + row.band_ft - overlap + design.flank_reserve_ft,
                deep + extra,
                angles=street_deg,
                over_ft=_beside_over(
                    row, deep, rules, carved_rear_ft, lot_width_ft=lot_width_ft
                ),
                orientation=orientation,
            ):
                break
            seated = n
        best = max(best, seated)
    return best


def _searched_narrower_than(
    fit: Fit,
    design: Design,
    rules: ZoneResolution,
    alley: Alley | None = None,
    *,
    corner: bool = False,
    frontage_ft: float | None = None,
) -> bool:
    """Whether the fit's search was narrower than this zone's parking asks.

    The width asked is the paper lot's (:func:`flats.score.paper.court_across`):
    the building in the orientation that won, plus its lane, or the court,
    whichever is wider. A fit that never recorded a search width
    (``across_ft`` is None) was built around the bare footprint, and reads as
    searched at the building's own side.
    """
    across = court_across(design, rules, alley, corner=corner, fix=_fix(fit))
    facing = fit.orientation or Orientation.width_facing
    side = (
        design.footprint.width_ft
        if facing is Orientation.width_facing
        else design.footprint.depth_ft
    )
    # A column along a side alley stands inside the building's side
    # (:func:`flats.score.paper.side_column`), so that plan asks no more.
    # A court beside the building asks its band beside it, and no lane.
    if fit.beside:
        got = side_court(design, rules, alley, corner=corner, frontage_ft=frontage_ft, fix=_fix(fit))
        if got is None:
            return True
        asked = side + got.band_ft - beside_overlap_ft(
            design, rules, got.band_ft, corner=corner
        ) + design.flank_reserve_ft
    elif fit.column:
        asked = side + across.lane_ft - side_yard_lane_overlap_ft(
            rules, across.lane_ft, corner=corner
        ) + design.flank_reserve_ft
    else:
        lane_overlap = side_yard_lane_overlap_ft(rules, across.lane_ft, corner=corner)
        court_overlap = side_yard_court_overlap_ft(
            rules, across.width_ft, lane_ft=across.lane_ft, corner=corner
        )
        strip = side + across.lane_ft - lane_overlap + design.flank_reserve_ft
        court = across.width_ft - court_overlap
        if fit.court_across_ft is not None:
            # An L (FOLLOWUPS 4(a)): the strip and the court were each
            # searched at their own width, and each must be what this zone asks.
            return (
                fit.across_ft is None
                or fit.across_ft + 1e-9 < strip
                or fit.court_across_ft + 1e-9 < court
            )
        asked = max(strip, court)
    searched = side if fit.across_ft is None else fit.across_ft
    return searched + 1e-9 < asked


def _side_yard(rules: ZoneResolution) -> float:
    """The side yard an end home lot carries on its outer line: the zone's
    side setback, or half a combined figure where only that is stated. None
    stated is no yard here -- the envelope search charges the setbacks it
    finds, and this adds nothing it did not."""
    side = rules.get("setback_side_ft")
    total = rules.get("setback_side_total_ft")
    got = [float(x) for x in (side, None if total is None else total / 2) if isinstance(x, (int, float))]
    return max(got, default=0.0)


def _corner_split(
    rules: ZoneResolution, lot: LotFacts | None
) -> tuple[ZoneResolution | None, str]:
    """How a townhouse plat on this parcel splits into corner and interior
    home lots (FOLLOWUPS 191).

    Returns the zone as an interior home lot reads it
    (:attr:`ZoneResolution.interior`) and the layout: ``"corner"`` where every
    home lot answers to the corner number -- a through lot, whose home lots
    each run from one street to the other, and a code (Gresham's, "a lot that
    has frontage on two or more streets", 3/3.0103.txt#L568-L569) that makes
    each a corner; ``"interior"`` where the parcel is plainly two straight
    streets meeting at one corner (:attr:`LotFacts.two_straight_streets`), so
    only the end lot at that corner is one; ``"unsettled"`` otherwise
    (:data:`CORNER_HOME_LOT`). ``(None, "corner")`` where the parcel is not a
    corner or the zone states nothing apart for one: the resolution's own
    numbers are every home lot's.

    A code that prints a townhouse row for corner lots and another for
    interior lots means the lot each home stands on: Gresham's Table 4.0130
    E heads them "Width at building line: Interior lot" and "Corner lot"
    (4/4.0130.txt#L40,L47), and an interior lot is "a lot other than a
    corner lot, with frontage only on one street" (3/3.0103.txt#L579-L580).
    """
    interior = rules.interior if "corner_lot" in rules.conditions else None
    if interior is None or lot is None or lot.through_lot:
        return None, "corner"
    return interior, "interior" if lot.two_straight_streets else "unsettled"


def _row_of_home_lots(
    rules: ZoneResolution,
    design: Design,
    name: str,
    parent: float | None,
    *,
    lot: LotFacts | None = None,
) -> float | None:
    """What a width standard asks of the parcel when the townhouse form cuts it
    into home lots side by side along the street: the middle lots one home wide
    each, and the two end lots each a home and the side yard on its outer line
    -- or the standard, where that is wider. Never less than ``parent``, the
    four-lots-abreast reading :func:`lot_standard` gives. Where the standard is
    not one the zone states for townhouse lots, ``parent`` unchanged.

    On a corner parcel (:func:`_corner_split`) only the end lot at the corner
    takes the corner number, the other end lot the interior one; where which
    end is the corner is unsettled, each end takes the stricter of the two."""
    if parent is None or design.plat is not Plat.unit_lots:
        return parent
    each = home_lot_standard(rules, name, lots=design.units)
    interior, layout = _corner_split(rules, lot)
    inner = home_lot_standard(interior, name, lots=design.units) if interior is not None else each
    if each is None and inner is None:
        return parent
    home = design.unit_width_ft
    side = home + _side_yard(rules)

    def end(*figures: float | None) -> float:
        return max([side, *(f for f in figures if f is not None)])

    if layout == "interior":
        ends = end(each) + end(inner)
    elif layout == "unsettled":
        ends = 2 * end(each, inner)
    else:
        if each is None:
            return parent
        ends = 2 * end(each)
    return max(parent, (design.units - 2) * home + ends)


def _home_lots(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str] | None = None,
) -> None:
    """The townhouse form's middle home lots against the zone's townhouse-lot
    standards, one lot at a time (Steph 2026-10-15: "'Townhomes' will have
    separate lots").

    A middle home lot is exactly one home wide (14 ft under the 56 ft pod, 20
    ft under the 80 ft one), its lot lines on the party walls, and runs from
    the street to the rear lot line: its width and its frontage are the
    home's width, its area that width times the parcel's depth. The parcel
    being larger does not widen it. The end lots, which carry the side yards,
    are what :func:`_row_of_home_lots` asks of the parcel's own width.

    On a corner parcel a middle home lot is an interior lot and takes the
    zone's interior townhouse number, not the corner lot's (FOLLOWUPS 191,
    :func:`_corner_split`): Gresham's MDR-24 asks a corner townhouse lot for
    25 ft of frontage and an interior one for 16 (4/4.0130.txt#L78-L79,L81-L82,L142).
    Where the parcel's streets leave unsettled which home lots are corners, a
    home lot that clears one number and not the other is a question
    (:data:`CORNER_HOME_LOT`), never a pass; one that clears both passes and
    one that clears neither fails.

    Only standards the zone states for townhouse lots
    (:func:`flats.score.paper.home_lot_standard`); a middle housing land
    division's children inherit none (ORS 92.031(2)(b)), and nothing is
    checked for them here."""
    lots = design.units
    home = design.unit_width_ft
    interior, layout = _corner_split(rules, lot)

    def ask(name: str, field: str, observed: float, *, is_maximum: bool) -> None:
        each = home_lot_standard(rules, field, lots=lots)
        if interior is None:
            if each is not None:
                check(name, observed, each, is_maximum=is_maximum)
            return
        inner = home_lot_standard(interior, field, lots=lots)
        if layout == "interior" or inner == each:
            if inner is not None:
                check(name, observed, inner, is_maximum=is_maximum)
            return
        readings = [f for f in (each, inner) if f is not None]
        clears = [
            f is None or (observed <= f if is_maximum else observed >= f) for f in (each, inner)
        ]
        if all(clears):
            check(name, observed, (min if is_maximum else max)(readings), is_maximum=is_maximum)
        elif not any(clears):
            check(name, observed, (max if is_maximum else min)(readings), is_maximum=is_maximum)
        else:
            unchecked.append(name)
            if unmeasured is not None:
                unmeasured.add(CORNER_HOME_LOT)

    for name, field in (
        (HOME_LOT_WIDTH, "min_lot_width_ft"),
        (HOME_LOT_AVERAGE_WIDTH, "min_average_lot_width_ft"),
        (HOME_LOT_FRONTAGE, "min_frontage_ft"),
    ):
        ask(name, field, home, is_maximum=False)
    stated = (rules,) if interior is None else (rules, interior)
    if any(home_lot_standard(r, "min_lot_sqft", lots=lots) is not None for r in stated):
        deep = lot.lot_depth_ft
        if deep is None and lot.lot_width_ft:
            deep = lot.lot_sqft / lot.lot_width_ft
        if deep is None:
            unchecked.append(HOME_LOT_AREA)
        else:
            ask(HOME_LOT_AREA, "min_lot_sqft", home * deep, is_maximum=False)
    if any(home_lot_standard(r, "max_lot_depth_ratio", lots=lots) is not None for r in stated):
        if lot.lot_depth_ft is None:
            unchecked.append(HOME_LOT_DEPTH_RATIO)
        else:
            ask(
                HOME_LOT_DEPTH_RATIO,
                "max_lot_depth_ratio",
                lot.lot_depth_ft / home,
                is_maximum=True,
            )


def fit_for(
    fitter: Fitter,
    design: Design,
    rules: ZoneResolution,
    *,
    placement: bool = True,
    carved_rear_ft: float | None = None,
    alley: Alley | None = None,
    corner: bool = False,
    frontage_ft: float | None = None,
    street_deg: tuple[float, ...] = (),
    square_deg: tuple[float, ...] = (),
    lot_width_ft: float | None = None,
    menu: Sequence[Fix] | None = None,
    face_street: bool = False,
    _include_stated_fit: bool = True,
) -> Fit:
    """The fit :func:`screen` expects for this design in this zone.

    The envelope is searched at what the zone's parking asks across the lot
    -- the design's lane and court, raised by the city's driveway minimum and
    stall width and cut by its parking cap, exactly as the paper lot charges
    them -- and the flip is forbidden where the code makes the building face
    the street. A fit built any other way is reported by the screen as
    ``COURT_WIDTH_UNMEASURED`` wherever it was searched too narrow.

    ``carved_rear_ft`` is the rear strip the envelope was cut with when that
    was not these rules' number (:attr:`LotFacts.envelope_rear_ft`); the
    seat count charges the court against it the way the fit check does.

    ``alley`` is the lot's alley (:attr:`LotFacts.alley`): where the code
    sends the driveway to it there is no lane beside the building to search
    for, and where the alley is the aisle the court is shallower. Beside a
    side alley that lets the stalls stand in a column along it
    (:func:`flats.score.paper.side_column`) the lot is searched a second
    time for that plan, at the building's own side, and the fit with more
    room to spare past its court is the one the screen reads
    (:attr:`flats.fit.rectangle.Fit.column` says which).

    ``corner`` is :attr:`LotFacts.corner`: where the code lets a corner
    lot's driveway use the side street there is no lane to search for
    either (:func:`flats.score.paper.side_street_fed`).

    THE COURT'S SHAPE (FOLLOWUPS 4(a)). Where the row behind the building
    does not fit, and the code leaves the side of the building open to a
    court (:func:`flats.score.paper.side_court`, which also reads
    ``frontage_ft`` against a cap on parking along the street), the lot is
    searched once more for the court BESIDE the building -- the stalls
    along the lot, the aisle along the building's wall and in from the
    street, so searched only at the street's directions (``street_deg``;
    none known, no court beside) -- and that fit is read where it clears
    with its court
    (:attr:`flats.fit.rectangle.Fit.beside`). A lot the row already fits
    keeps the row: the drawing every code here describes, and the one this
    screen has always charged; so does a lot neither arrangement fits, whose
    near miss was always measured on the row. It is searched once for each
    room to turn that serves it, the first that clears taken (FOLLOWUPS 573).
    ``square_deg`` is the bearings square to the side lines, which the cars
    along or at the end of the drive (FOLLOWUPS 660) are searched at too.

    ROOM TO TURN (FOLLOWUPS 36(2)). A row a car cannot use as drawn is
    given room (:mod:`flats.score.turns`) -- a deeper aisle, wider stalls,
    the dead end -- and each that works is searched, least paving first;
    the first the lot holds is taken (:attr:`Fit.court_fix`), else the
    nearest miss. Steph 2026-10-03: the dead end is the last resort.
    ``menu`` searches only those fixes, in that order: the caller's next
    try where the one taken fits but fails a rule another may pass
    (:data:`COURT_SHAPED`).
    """
    across = court_across(design, rules, alley, corner=corner)
    # ``face_street``: the caller wants the fit a building facing the street
    # takes, on a Fitter it confined to the street's directions (FOLLOWUPS
    # 153, an entrance standard nobody has settled).
    axis_required = face_street or faces_the_street(rules, design)
    if door_limit(rules, design) is not None and fitter.doors is None:
        # The code makes the doors face a street and the caller did not say
        # which streets the lot abuts (:meth:`Fitter.facing`, which the
        # bridge does): the building is searched facing the front only, as
        # before rel4's move-read -- never a turned fit taken unread.
        axis_required = True
    fit: Fit | None = None
    best_room = -math.inf
    column = side_column(design, rules, alley) is not None
    # A plan stood endwise to the rear alley (:attr:`flats.score.paper.Alley.
    # endwise`) is searched for its column alone: the row behind the building
    # is the bridge's other tries.
    endwise = column and alley is not None and alley.endwise
    axis_required = axis_required or endwise_turned_only(design, rules, alley)
    options = menu if menu is not None else (across.fixes or (across.fix,))
    for option in () if endwise else options:
        court = court_across(design, rules, alley, corner=corner, fix=option)
        got = fitter.fit_design(
            design,
            axis_required=axis_required,
            placement=placement,
            lane_ft=court.lane_ft
            - side_yard_lane_overlap_ft(rules, court.lane_ft, corner=corner),
            court_width_ft=court.width_ft
            - side_yard_court_overlap_ft(
                rules, court.width_ft, lane_ft=court.lane_ft, corner=corner
            ),
            over_ft=_court_over(
                design,
                rules,
                carved_rear_ft,
                alley,
                corner=corner,
                fix=court.fix,
                lot_width_ft=lot_width_ft,
            ),
        )
        room = got.slack_ft - _court_beyond_rear(
            design,
            rules,
            carved_rear_ft,
            alley,
            corner=corner,
            fix=court.fix,
            lot_width_ft=lot_width_ft,
        )
        if fit is None or (
            # Two tries that found no window at all: the one nearer in width.
            got.width_short_ft < fit.width_short_ft
            if got.width_short_ft is not None and fit.width_short_ft is not None
            else room > best_room
        ):
            fit, best_room = dataclasses.replace(got, court_fix=court.fix), room
        if room >= 0:
            break
    if column:
        beside = fitter.fit_design(
            design,
            axis_required=axis_required,
            placement=placement,
            lane_ft=across.lane_ft
            - side_yard_lane_overlap_ft(rules, across.lane_ft, corner=corner),
            court_width_ft=0.0,
            over_ft=_court_over(
                design, rules, carved_rear_ft, alley, column=True, lot_width_ft=lot_width_ft
            ),
        )
        row_room = best_room
        column_room = beside.slack_ft - _court_beyond_rear(
            design, rules, carved_rear_ft, alley, column=True, lot_width_ft=lot_width_ft
        )
        if fit is None or column_room > row_room:
            fit = dataclasses.replace(beside, column=True)
    assert fit is not None
    room = fit.slack_ft - _court_beyond_rear(
        design,
        rules,
        carved_rear_ft,
        alley,
        column=fit.column,
        corner=corner,
        fix=_fix(fit),
        lot_width_ft=lot_width_ft,
    )
    courts = (
        side_courts(design, rules, alley, corner=corner, frontage_ft=frontage_ft)
        if room < 0
        else ()
    )
    if menu is not None:
        courts = tuple(c for c in courts if c.fix in menu) or courts

    def beside_at(angles: tuple[float, ...]) -> Iterator[tuple[Fit, float]]:
        """Each court beside searched at ``angles``, and its miss (0 or less
        where it clears), as the fit check scores it (:func:`_checks`)."""
        for court in courts:
            if court.turns is False:
                return  # no room lets a car use it: the other plans are looked at instead
            got = beside_court(court, angles)
            if got is None:
                continue
            beyond = _beside_beyond(court, got.required_ft, rules, carved_rear_ft, lot_width_ft=lot_width_ft)
            miss = beyond - got.slack_ft
            if got.width_short_ft is not None:
                at_short = got.depth_at_short_width_ft
                miss = max(got.width_short_ft, 0.0 if at_short is None else got.required_ft + beyond - at_short)
            yield dataclasses.replace(got, court_fix=court.fix if any(court.fix) else None), miss

    def beside_court(court: Beside, angles: tuple[float, ...]) -> Fit | None:
        overlap = beside_overlap_ft(design, rules, court.band_ft, corner=corner)
        return fitter.fit_beside(
            design.footprint.width_ft,
            design.footprint.depth_ft,
            band_ft=court.band_ft - overlap + design.flank_reserve_ft,
            beyond=lambda deep: _beside_beyond(court, deep, rules, carved_rear_ft, lot_width_ft=lot_width_ft),
            angles=angles,
            allow_flip=not axis_required,
            placement=placement,
            over=lambda deep: _beside_over(court, deep, rules, carved_rear_ft, lot_width_ft=lot_width_ft),
        )

    def near_street(*more: float) -> tuple[float, ...]:
        """The street's bearings, then the searched angles near them."""
        return tuple(dict.fromkeys((*street_deg, *(
            a for a in (*more, *fitter.angles) if any(off_bearing_deg(a, b) <= BESIDE_TURN_DEG for b in street_deg)
        ))))

    if design.parking.drive_court is not None or design.parking.corner_front:
        # The cars along or at the end of the drive (FOLLOWUPS 660), or a corner's
        # car park off its front street (FOLLOWUPS 664), are the one plan asked: its own nearest miss is the answer, never the row
        # behind's, and no other arrangement is looked at.
        nearest = min(
            beside_at(near_street(*square_deg)) if street_deg else (),
            key=lambda x: max(x[1], 0.0), default=None,
        )
        fit = fit if nearest is None else nearest[0]
        return dataclasses.replace(fit, stalls=courts[0].stalls if courts and fit.beside else 0)

    # Taken only where it CLEARS: a lot neither arrangement fits keeps the
    # court behind, the one its near-miss and relief were read on.
    fit = next((got for got, miss in beside_at(street_deg) if miss <= 0), fit)
    seen = _BESIDE_SEEN.get()
    if courts and street_deg and not fit.beside and (
        _BESIDE_NEAR.get() or (seen is not None and design.id not in seen)
    ):
        # The nearest court beside at or near the street's bearing
        # (FOLLOWUPS 659): the answer inside the pass, a note outside it.
        near = near_street()
        best_near: tuple[Fit, float] | None = None
        for got, miss in beside_at(near):
            if best_near is None or miss < best_near[1]:
                best_near = (got, miss)
            if miss <= 0:
                break
        if best_near is not None and best_near[1] <= finer.WITHIN_FT:
            if _BESIDE_NEAR.get():
                fit = best_near[0]
            elif seen is not None:
                seen.add(design.id)
    # THE L (FOLLOWUPS 4(a), Steph 2026-11-30): only where every arrangement
    # above misses outright, so a lot any of them passes keeps that plan.
    l_fit = (
        _l_court(
            fitter,
            design,
            rules,
            axis_required=axis_required,
            placement=placement,
            carved_rear_ft=carved_rear_ft,
            alley=alley,
            corner=corner,
            lot_width_ft=lot_width_ft,
            menu=menu,
        )
        if l_court_live() and not fit.beside and room < -L_TRY_BELOW_FT
        else None
    )
    # And how many more the lot seats, floor to preferred: the number the
    # screen reports beside the colour (:func:`seats`). An L reports the
    # floor it was searched at: its row is proven at that count and no
    # further (report only; the colour is charged at the floor, Steph
    # 2026-09-18).
    result = l_fit if l_fit is not None else dataclasses.replace(
        fit,
        stalls=seats(
            fitter,
            design,
            rules,
            axis_required=axis_required,
            carved_rear_ft=carved_rear_ft,
            alley=alley,
            corner=corner,
            frontage_ft=frontage_ft,
            street_deg=_beside_angles(street_deg, fit),
            fix=_fix(fit),
            lot_width_ft=lot_width_ft,
        ),
    )
    allowed_mode = side_yard_mode(rules)
    stated_mode = side_yard_stated_mode(rules)
    if (
        _include_stated_fit
        and not corner
        and allowed_mode != stated_mode
        and allowed_mode != "none"
    ):
        stated_rules = _with_side_yard_mode(rules, stated_mode)
        allowed_paper = paper_fit(design, rules)
        stated_paper = paper_fit(design, stated_rules)
        # The paper lot reports one orientation, and the one it reports can
        # be the one the side-yard reading does not touch (an end-on pod
        # whose court is wider than the building and its lane) while the lot
        # itself fits broadside. So the two readings are also compared where
        # they act -- the lane and the court let into the side yard -- and
        # either difference sends the lot to the stated fit (FOLLOWUPS 7,
        # 2026-11-08: once the paper fit costed waived yards as 0 ft,
        # Fairview VMU's paper answer turned end-on and hid the difference).
        paper_across = court_across(design, rules)
        overlap_differs = side_yard_lane_overlap_ft(
            rules, paper_across.lane_ft
        ) != side_yard_lane_overlap_ft(stated_rules, paper_across.lane_ft) or (
            side_yard_court_overlap_ft(
                rules, paper_across.width_ft, lane_ft=paper_across.lane_ft
            )
            != side_yard_court_overlap_ft(
                stated_rules, paper_across.width_ft, lane_ft=paper_across.lane_ft
            )
        )
        if (
            overlap_differs
            or allowed_paper.min_width_ft != stated_paper.min_width_ft
            # The depth too: since FOLLOWUPS 7 the paper area can be set by
            # what must be left over, which would hide an envelope that
            # differs between the two readings.
            or allowed_paper.min_depth_ft != stated_paper.min_depth_ft
            or allowed_paper.min_area_sqft != stated_paper.min_area_sqft
        ):
            result = dataclasses.replace(
                result,
                side_yard_stated_fit=fit_for(
                    fitter,
                    design,
                    stated_rules,
                    placement=placement,
                    carved_rear_ft=carved_rear_ft,
                    alley=alley,
                    corner=corner,
                    frontage_ft=frontage_ft,
                    street_deg=street_deg,
                    menu=menu,
                    face_street=face_street,
                    _include_stated_fit=False,
                ),
            )
    return result


class _SideYardModeOverlay:
    def __init__(
        self, rules: ZoneResolution, values: dict[str, Any], mode: str
    ) -> None:
        self._rules = rules
        self.values = values
        self._mode = mode

    def get(self, name: str, default: Any = None) -> Any:
        if name == "parking_side_yard_allowed":
            return self._mode
        value = self._rules.get(name)
        if value is None and name not in self.values:
            return default
        return value

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def _with_side_yard_mode(rules: ZoneResolution, mode: str) -> ZoneResolution:
    """Copy the resolved permission for the stated-only fit comparison."""
    allowed = rules.values.get("parking_side_yard_allowed")
    if allowed is None:
        return rules
    values = dict(rules.values)
    values["parking_side_yard_allowed"] = dataclasses.replace(allowed, value=mode)
    if dataclasses.is_dataclass(rules):
        return dataclasses.replace(rules, values=values)
    return _SideYardModeOverlay(rules, values, mode)  # type: ignore[return-value]


def _unwaived(
    checks: list[CheckResult],
    unchecked: list[str],
    rules: ZoneResolution,
    config: Configuration | None,
) -> list[CheckResult]:
    """``checks`` less every miss the code may not hold this lot to.

    A standard whose own text exempts lots on a fact nothing here answers --
    Portland's 90 ft site frontage does not apply where every lot sharing a
    side lot line is already built to its zone (PCC 33.120.206.C.2.b) -- is
    not certainly owed, so missing it is no wall. The miss moves to
    ``unchecked`` and the unanswered fact holds the lot (FACT_UNOBSERVED):
    a closer look, never a RED and never a GREEN (FOLLOWUPS 68).
    """
    if config is None:
        return checks
    unknown = set(config.unknown)
    if "corner_lot" in config.assumed and "parking_rear_yard_max_pct" in rules.values:
        unknown.add("corner_lot")
    if not unknown:
        return checks
    kept: list[CheckResult] = []
    for c in checks:
        r = rules.values.get(CHECK_FIELD.get(c.check, c.check))
        if c.verdict is Verdict.fails and r is not None and r.waived_by & unknown:
            unchecked.append(c.check)
            continue
        kept.append(c)
    return kept


def _access_strip_close(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    fit: Fit,
    policy: SlackPolicy,
    checks: Sequence[CheckResult],
) -> tuple[str, ...]:
    """The limits this lot passes on the taxlot's area and fails once an
    unseen access strip (:attr:`LotFacts.access_strip_sqft`) is taken off its
    lot area: West Linn's close calls (Steph 2026-12-05, rulings.yaml
    2026-12-05-west-linn-access-strip-close-calls). Every standard is
    measured again on the smaller area; only one that moves from not failing
    to failing counts, so a lot with room to spare is not held. Empty where
    the lot's code takes no strip out (``access_strip_sqft`` zero)."""
    if lot.access_strip_sqft <= 0 or lot.lot_sqft <= 0:
        return ()
    less = dataclasses.replace(
        lot,
        lot_sqft=max(lot.lot_sqft - lot.access_strip_sqft, 1.0),
        access_strip_sqft=0.0,
    )
    after, _, _ = _checks(rules, less, design, fit, policy)
    before = {c.check: c.verdict for c in checks}
    return tuple(
        sorted(
            {
                c.check
                for c in after
                if c.verdict is Verdict.fails
                and c.check in before
                and before[c.check] is not Verdict.fails
            }
        )
    )


def screen(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    fit: Fit,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy | None = None,
    config: Configuration | None = None,
) -> Screening:
    """Turn measurements into GREEN / YELLOW / RED / UNKNOWN for one lot and design.

    ``config`` is what the resolution was asked under — see
    :func:`flats.score.configure.configure`. Passing it is what lets the
    verdict tell a number the code states from a number that depended on a
    site fact we guessed at. Omitting it does not change any check; it only
    means the guesses go unreported, which is why every batch caller should
    pass one.
    """
    reasons: list[str] = []
    paths = relief if relief is not None else ReliefPolicy()

    if lot.lot_sqft <= 0:
        warned = warnings_for(rules)
        return Screening(
            triage=Triage.unknown,
            reasons=(GEOMETRY_UNREADABLE,),
            warnings=warned,
            flags=_flagged(
                rules,
                design,
                [("GEOM-UNREADABLE", GEOMETRY_UNREADABLE, {"source": "no lot area"})]
                + [("SOLAR-SHADE", w, {}) for w in warned if w == SOLAR_SHADE],
            ),
        )

    where = rules.jurisdiction
    across = court_across(design, rules, lot.alley, corner=lot.corner)
    checks, unchecked, unmeasured = _checks(rules, lot, design, fit, policy)
    strip_close = _access_strip_close(rules, lot, design, fit, policy, checks)
    min_far_no_room = _min_far_cannot_fit(checks, lot, design)
    parking_setback_doubt = _parking_setback_doubt_fails(
        rules, lot, design, fit, checks, unchecked, policy
    )
    stated_fit_fails = False
    if fit.side_yard_stated_fit is not None:
        stated_rules = _with_side_yard_mode(rules, side_yard_stated_mode(rules))
        stated_checks, _, _ = _checks(
            stated_rules, lot, design, fit.side_yard_stated_fit, policy
        )
        # A fit that fails on steep ground carries the name STEEP_GROUND instead.
        current_fit_check = next(c for c in checks if c.check in ("fit_ft", STEEP_GROUND))
        stated_fit_check = next(c for c in stated_checks if c.check in ("fit_ft", STEEP_GROUND))
        stated_fit_fails = (
            current_fit_check.verdict is not Verdict.fails
            and stated_fit_check.verdict is Verdict.fails
        )
    checks = _unwaived(checks, unchecked, rules, config)
    blockers = tuple(binding(checks))
    optimistic = tuple(sorted({c.check for c in checks} & OPTIMISTIC_CHECKS))
    worst_check = dominant(checks)

    # Every definite failure gets a second question: what would it take to
    # clear this anyway? A miss with a path is an application, not a wall.
    apron_failed = any(
        c.check == DRIVEWAY_NEAR_INTERSECTION_100FT and c.verdict is Verdict.fails
        for c in checks
    )
    if apron_failed:
        reasons.append(DRIVEWAY_NEAR_INTERSECTION_100FT)
    failing = [
        c
        for c in checks
        if c.verdict is Verdict.fails and c.check != DRIVEWAY_NEAR_INTERSECTION_100FT
    ]
    outcomes = [
        paths.for_check(
            c.check, shortfall=c.shortfall, threshold=c.threshold, jurisdiction=where
        )
        for c in failing
    ]

    # The use gate is categorical, not a margin: a zone that forbids fourplexes
    # forbids them by any amount of slack. Its only exit is a conditional use,
    # and unlike an adjustment that exit has to be enumerated to exist -- in
    # the relief policy, or in the zone's own encoding (:func:`_use_path`).
    allowed = rules.get("quadplex_allowed")
    use_blocked = allowed is False and rules.trusted
    use_path: ReliefOutcome | None = None
    use_pending = False
    reach = clear_objective_reaches(rules, lot)
    #: ``(approval, cite)`` where ORS 197A.400 opened the use (Steph 2026-10-15).
    cleared_use: tuple[str, str] | None = None
    if use_blocked:
        use_path, use_pending, cleared_use = _use_path(
            rules, config, paths.for_use(where), CLEAR_OBJECTIVE_RELIEF if reach else frozenset()
        )
        if cleared_use is not None:
            # The only approval the path asks for is one the statute holds to
            # the clear standards: no application, the checks decide.
            use_blocked, use_path, use_pending = False, None, False
        else:
            outcomes.append(use_path)
    review = review_with_conditions(rules, lot, design)

    hardest = _hardest_ask(outcomes)
    common: dict[str, Any] = {
        "checks": tuple(checks),
        "binding": blockers,
        "dominant": worst_check.check if worst_check else None,
        "unchecked": tuple(unchecked),
        "optimistic": optimistic,
        # The fit check's own slack, not the raw geometry's: the number a
        # developer argues with is the one that includes the ground the cars
        # need and the orientation the pod actually stood in. `fit.slack_ft`
        # knows about neither.
        "fit_slack_ft": next((c.slack for c in checks if c.check == "fit_ft"), fit.slack_ft),
        "stalls_charged": across.stalls,
        "stalls_seated": fit.stalls,
        # A band only from the design's floor up: below it the count is
        # the charge a cap cut short (parking_cap says so) or a row the
        # lot does not hold (fit_ft does), and the colour already speaks.
        "parking_band": (
            design.parking_band(fit.stalls)
            if fit.stalls is not None
            and fit.stalls >= across.stalls > 0
            and fit.stalls >= design.stalls_required
            else None
        ),
        "ask": hardest.tier if hardest else Tier.as_of_right,
        "relief": tuple(outcomes),
        "tight_fit": any(
            c.check == "fit_ft" and c.tolerance > 0 and abs(c.slack) <= c.tolerance
            for c in checks
        ),
        "warnings": warnings_for(rules),
    }
    common["flags"], common["binds"] = _account(
        rules,
        lot,
        design,
        config,
        checks,
        unchecked,
        unmeasured,
        outcomes,
        use_path if use_blocked else None,
        review=review,
        reach=reach,
        cleared_use=cleared_use,
        tight=common["tight_fit"],
        fit_slack_ft=common["fit_slack_ft"],
        optimistic=optimistic,
        warnings=common["warnings"],
        min_far_no_room=min_far_no_room,
        parking_setback_doubt=parking_setback_doubt,
        side_yard_silent=stated_fit_fails,
        access_strip_close=strip_close,
    )

    if lot.open_space:
        # Steph 2026-11-18 (rulings.yaml 2026-11-18-clackamas-open-space-red):
        # a lot touching mapped open space is RED outright, whatever the
        # zone allows and whatever would fit clear of it. The bind is
        # :func:`_account`'s, raised whether or not the zone is trusted.
        return Screening(triage=Triage.red, reasons=(MAPPED_OPEN_SPACE,), **common)

    if use_blocked and use_path is not None and not use_path.available:
        if use_pending:
            # The zone's own path turns on a site fact nobody measured: RED
            # if it is false, a hearing if it is true. Not an answer.
            return Screening(
                triage=Triage.unknown, reasons=(USE_PROHIBITED, FACT_UNOBSERVED), **common
            )
        return Screening(triage=Triage.red, reasons=(USE_PROHIBITED,), **common)
    if use_blocked:
        # A path exists, so the building is an application -- and the lot
        # still has to hold it. The dimensional checks run as for any lot;
        # the use outcome already in ``outcomes`` keeps the answer off GREEN.
        reasons.append(USE_PROHIBITED)

    if not rules.trusted:
        # An unverified standard may not delete a lot, and a failure measured
        # against one is not a definite failure. Whatever the checks say, this
        # is a question for a human.
        reason = rules.reason
        return Screening(
            triage=Triage.unknown, reasons=tuple(r for r in (reason,) if r), **common
        )

    if allowed is None:
        reasons.append(USE_NOT_ENCODED)
    if config is not None:
        # An assumption only matters where a standard here turns on it.
        # Wilsonville states no corner-lot exception in most zones, so
        # assuming a lot is not a corner changes nothing there and must not
        # cost it a GREEN; where the exception exists, the same assumption is
        # load-bearing and the lot cannot be certified on it.
        leaning = config.leans_on(_active_levers(rules))
        if any(name in config.unknown for name in leaning) or held_open(rules, config, lot):
            reasons.append(FACT_UNOBSERVED)
        if any(name in config.assumed for name in leaning):
            reasons.append(FACT_ASSUMED)
    if any(lot_inch.short(c) for c in checks):
        reasons.append(lot_inch.REASON)
    if lot.landlocked:
        reasons.append(NO_FRONTAGE)
    if lot.geometry is GeometryTier.irregular and not lot.geometry_lines_by:
        reasons.append(GEOMETRY_UNREADABLE)
    if strip_close:
        reasons.append(AREA_ACCESS_STRIP_UNSEEN)
    if lot.street_unconfirmed:
        reasons.append(STREET_UNCONFIRMED)
    if (spacing := _driveway_spacing_reason(rules, lot)) is not None:
        reasons.append(spacing)
    if lot.owner_hold:
        reasons.append(HOUSING_AUTHORITY_LAND)
    if lot.minor_access_only:
        reasons.append(MINOR_ACCESS_HOMES_UNCOUNTED)
    if lot.limited_way:
        reasons.append(STREET_LINE_LIMITED_WAY)
    if lot.strip_waived:
        reasons.append(PARKING_STRIP_UNCONFIRMED)
    if lot.rear_court_short:
        reasons.append(REAR_COURT_SHORT)
    if lot.court_front_yard:
        reasons.append(COURT_FRONT_YARD)
    if lot.doors_far_from_vehicle:
        reasons.append(VEHICLE_FAR_FROM_DOORS)
    if lot.alley_court_off_stretch:
        reasons.append(ALLEY_COURT_OFF_STRETCH)
    if lot.court_in_drive_throat:
        reasons.append(COURT_IN_DRIVE_THROAT)
    if lot.court_ground_unread:
        reasons.append(COURT_GROUND_UNREAD)
    if "fit_across_ft" in unchecked:
        reasons.append(COURT_WIDTH_UNMEASURED)
    if any(_unencoded(CHECK_FIELD.get(name, name), rules) for name in unchecked):
        reasons.append(STANDARD_NOT_ENCODED)
    if unmeasured and FACT_UNOBSERVED not in reasons:
        # A standard stated per a quantity nobody surveyed, on a lot whose own
        # area could not settle it either way. Reported whether or not the
        # caller passed a configuration: this one is not an assumption the
        # caller made, it is the code naming a denominator this project does
        # not hold.
        reasons.append(FACT_UNOBSERVED)

    # A minimum density missed is never a wall, whatever path the code
    # offers around it (Steph, 2026-10-02): the lot is big enough that the
    # city wants more homes on it than four, which is a closer look -- a
    # bigger plan, or a split (FOLLOWUPS 31) -- and not a lot to throw away.
    walls = [o for o in outcomes if not _soft_floor(o.check, rules, min_far_no_room)]
    density_missed = any(
        o.check in MIN_DENSITY_CHECKS and _soft_floor(o.check, rules, min_far_no_room)
        for o in outcomes
    )
    # A density the use itself depends on is a closer look of its own
    # (FOLLOWUPS 203), not the big-lot flag.
    density_closer = CLOSER_LOOK_USE_DENSITY if use_density(rules) else CLOSER_LOOK_MIN_DENSITY
    closer = (density_closer,) if density_missed else ()
    if any(o.check == "min_far" for o in outcomes) and not min_far_no_room:
        closer = (*closer, CLOSER_LOOK_MIN_FAR)
    # A pad on a grade between Steph's two lines: buildable, at a price.
    if _slope_closer(lot):
        closer = (*closer, CLOSER_LOOK_SLOPE)
    if lot.resource_permits:
        closer = (*closer, CLOSER_LOOK_RESOURCE)
    if lot.steep_unconfirmed:
        closer = (*closer, CLOSER_LOOK_STEEP_COARSE)
    if lot.entrance_side_fit is not None and not _end_door(rules, lot, design).passes:
        closer = (*closer, CLOSER_LOOK_ENTRANCE_SIDE)
    if roof_elements_owed(rules, design) is not None:
        closer = (*closer, CLOSER_LOOK_ROOF_ELEMENTS)
    if ground_floor_commercial_owed(rules) is not None:
        closer = (*closer, CLOSER_LOOK_GROUND_FLOOR_USE)
    if roof_book_unread(rules, design):
        closer = (*closer, CLOSER_LOOK_ROOF_BOOK)
    if review is not None and not reach:
        # Where ORS 197A.400 reaches, a condition the review adds must itself
        # be clear and objective (Steph 2026-10-15): flagged, not yellow.
        closer = (*closer, CLOSER_LOOK_REVIEW_CONDITIONS)
    elif area_review(config, lot) is not None and not reach:
        closer = (*closer, CLOSER_LOOK_REVIEW_CONDITIONS)
    if approaches_missing(rules, design):
        closer = (*closer, CLOSER_LOOK_SECOND_APPROACH)
    if cornice_owed(rules, design) is not None or parapet_owed(rules, design):
        closer = (*closer, CLOSER_LOOK_ROOF_CORNICE)
    if height_floor_unshown(rules, design) is not None:
        closer = (*closer, CLOSER_LOOK_HEIGHT_AS_MEASURED)
    if roof_garden_owed(rules, design) is not None:
        closer = (*closer, CLOSER_LOOK_ROOF_GARDEN)
    if alley_read_as_street(rules):
        closer = (*closer, CLOSER_LOOK_ALLEY_STREET)
    if rules.get("alley_driveway_intersection_min_ft") is not None:
        closer = (*closer, CLOSER_LOOK_ALLEY_DRIVEWAY)
    if rules.get("townhouse_density_plan_unread") is True:
        closer = (*closer, CLOSER_LOOK_PLAN_DENSITY)
    if rules.get("planned_development_required") is True:
        closer = (*closer, CLOSER_LOOK_PLANNED_DEVELOPMENT)
    if parking_setback_doubt:
        closer = (*closer, PARKING_SETBACK_DOUBT)
    if stated_fit_fails:
        closer = (*closer, SIDE_YARD_PARKING_SILENT)
    if lot.sight_corner_doubt and lot.sight_corner_doubt != SIGHT_CORNER_ENGINEER:
        # The engineer-set area is a flag below the yellow line, not a hold.
        closer = (*closer, lot.sight_corner_doubt)
    if lot.sight_driveway_doubt:
        closer = (*closer, SIGHT_DRIVEWAY)
    if lot.sight_driveway_unread:
        closer = (*closer, SIGHT_DRIVEWAY_UNREAD)
    if lot.sight_corner_parking:
        closer = (*closer, SIGHT_CORNER_PARKING)

    # A Durham apron miss is no longer RED: it stays in ``reasons`` and holds
    # the lot YELLOW with its flag (2026-11-09-busy-road-driveway-spacing-yellow).
    if min_far_no_room:
        return Screening(triage=Triage.red, reasons=tuple(reasons), **common)

    if any(not o.available for o in walls):
        # A verified standard the code offers no way around. Nothing still
        # unencoded can rescue this — missing rules only ever add constraints.
        return Screening(triage=Triage.red, reasons=tuple(reasons), **common)

    if outcomes:
        # Definite failures, every one of them with a path. That is an answer,
        # so it outranks whatever else is still missing: the gaps ride along in
        # `reasons` and can only add asks, never remove this one.
        return Screening(
            triage=Triage.yellow,
            reasons=(*reasons, *_unconfirmed(walls), *closer),
            **common,
        )

    # A fit inside its tolerance is GREEN with the flag (``tight_fit``, Steph
    # 2026-09-25); any other check inside its tolerance still holds the lot.
    if reasons or any(
        c.verdict is Verdict.tolerated and c.check != "fit_ft" for c in checks
    ):
        # Nothing definitely failed, and nothing can be certified either.
        return Screening(triage=Triage.unknown, reasons=tuple(reasons), **common)

    if closer:
        # Every standard cleared, on ground that falls enough to price.
        return Screening(triage=Triage.yellow, reasons=closer, **common)

    return Screening(triage=Triage.green, reasons=(), **common)


def front_max_owed(
    rules: ZoneResolution, lot: LotFacts
) -> tuple[str, tuple[tuple[bool, float, float, float], ...]] | None:
    """How the maximum front setback is read on this lot: ``(how, streets)``
    where ``streets`` are the measured streets the code may hold the
    building to and ``how`` is ``every`` (each of them), ``one`` (any one,
    the applicant's pick) or ``unheld`` (the code holds it to some of them
    and nothing here says which). None where nothing was measured.

    ``setback_front_max_streets`` says which (FOLLOWUPS 147): ``every``
    street line; the ``front`` lot line alone (where the lot's street lines
    carry one front; several fronts are ``unheld``), and
    :data:`NAMED_FRONT`, the same on the front a corner's plan names;
    ``one`` street at the
    applicant's choice; ``corner_every``, both streets of a corner lot and,
    on any other lot, the streets of the highest transit street class where
    the city's map settles them (:data:`HIGHEST`,
    :attr:`LotFacts.front_max_highest`; holds-pdx 2026-12-05) and ``unheld``
    where it does not (Portland 33.130.215.C.2.c); ``transit_or_district``, the streets
    :attr:`LotFacts.front_max_reach` marks (``none`` where it marks none: the
    maximum does not reach the lot). Absent, nothing says which, and the lot
    is ``unheld``."""
    streets = lot.front_max_streets
    if not streets:
        return None
    which = rules.get("setback_front_max_streets")
    if which == "every":
        return "every", streets
    if which == "one":
        return "one", streets
    if which == "corner_every":
        # A street measured only as a question (its slack reaches its far end:
        # :func:`flats.ingest.quadfit.front_max_streets`) does not make a third.
        held = [s for s in streets if s[3] < s[2]]
        corner = lot.front_max_corner or (lot.corner and len(held) == 2)
        if corner:
            return "every", streets
        # A through lot, or three or more streets, whose highest-classed
        # streets the map settles (:attr:`LotFacts.front_max_highest`).
        owed = lot.front_max_highest
        if owed is not None and len(owed) == len(streets) and any(owed):
            return HIGHEST, streets
        return "unheld", streets
    if which in ("front", NAMED_FRONT):
        # Under NAMED_FRONT the flags come from the plan's named front
        # (:func:`flats.ingest.quadfit.front_max_streets`); the reading is
        # ``front``'s on them.
        fronts = tuple(s for s in streets if s[0])
        if len(fronts) == 1:
            return "every", fronts
        return "unheld", fronts or streets
    if which in TRANSIT_READINGS:
        # Portland 33.120.220.C.1 (FOLLOWUPS 205 item 1): the streets the
        # city's transit map or a Pedestrian District holds; none, and the
        # maximum does not reach the lot. Never failed
        # (:func:`_front_max_conditional`), so which of several is the
        # applicant's to pick never turns a pass into a fail.
        reach = lot.front_max_reach
        if reach is None or len(reach) != len(streets):
            return "unheld", streets
        owed = tuple(s for s, r in zip(streets, reach, strict=True) if r)
        return ("every", owed) if owed else ("none", ())
    if which == TRANSIT_ELSE_ONE:
        # Portland CE (33.130.215.C.2.c-d; :data:`TRANSIT_ELSE_ONE`). Off the
        # maps, or beside a lot line that may be a transit street nothing
        # measured, unset's answer.
        reach = lot.front_max_reach
        if reach is None or len(reach) != len(streets) or lot.front_max_reach_hidden:
            return "unheld", streets
        if not any(reach):
            return "one", streets
        return TRANSIT_ELSE_ONE, streets
    # ``conditional`` is read below (:func:`_front_max_conditional`); on this
    # question it is unset's answer.
    return "unheld", streets


#: Facts that lift a zone's maximum front setback itself, and that nothing here
#: holds. Fairview's infill rule for established residential areas moves the
#: printed 30 ft towards the neighbours' average, up to a cap of 40 ft: FMC
#: 19.30.030(D)(3), or/multnomah/fairview/19.30/19.30.030.txt#L286-L307. Named
#: rather than every ``qualified_by`` on a maximum: the others ask a different
#: question of the lot (a water feature, an accessway), and read as read before.
FRONT_MAX_LIFTED_BY = frozenset({"established_residential_area"})


def _front_max_conditional(rules: ZoneResolution) -> bool:
    """Whether the maximum may not reach this lot, or may be higher here, on a
    fact nothing here holds: the code's streets or districts
    (``setback_front_max_streets: conditional``), or a rule beside the figure
    (:data:`FRONT_MAX_LIFTED_BY`). A building within it passes on any reading;
    one beyond it may owe nothing more, so it is held out of GREEN and never
    failed."""
    if rules.get("setback_front_max_streets") in ("conditional", *TRANSIT_READINGS):
        return True
    value = rules.values.get("setback_front_max_ft")
    return value is not None and bool(FRONT_MAX_LIFTED_BY & set(value.unencoded))


def _front_max(
    rules: ZoneResolution,
    lot: LotFacts,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
    *,
    raster_ft: float = 0.0,
) -> None:
    """The drawn building against a stated maximum front setback
    (FOLLOWUPS 147).

    Each street the code may hold the building to (:func:`front_max_owed`)
    is read two ways. Strictly: the facade's reach -- the nearest point,
    plus the share of the walls facing that street the code asks to stand
    within the maximum (``setback_front_max_facade_pct``; absent, the whole
    wall) -- from the street line less its right-of-way strip. Leniently:
    the nearest point, plus only the share the code states (absent, none),
    measured from a sidewalk easement where the lot may carry one. A street
    clears where the strict reach is within the maximum and misses where
    even the lenient reach is beyond it; between, the reading decides.

    ``every`` passes where every street clears and fails where any misses;
    ``one`` passes where any clears and fails where every one misses;
    ``unheld`` passes only where every street clears and fails only where
    every one misses. A maximum that may not reach the lot at all
    (:func:`_front_max_conditional`) never fails. Anything else is
    :data:`FRONT_MAX_STREET`: held out of GREEN, never failed. A zone that asks a building share of the frontage
    is measured there (:func:`_building_frontage`) and not again here.

    A miss past the allowance by no more than ``raster_ft`` (the fit's own
    tolerance, ``fit_ft``, half a foot: the drawing stands on the fit's
    raster, and every acquisition is surveyed) is ``tolerated`` -- held out
    of GREEN with MEASURE-TOLERANCE, the way the drive's gap to a lot line
    is (:func:`flats.ingest.quadfit.driveway_lot_line_checked`) -- not
    failed. Never a pass (rel11 move read N1: Tigard RES-B and Wilsonville V,
    whose minimum and maximum front are both 20 ft, left 0.2 to 0.6 ft past
    the maximum by the envelope's widened minimum strip)."""
    cap = _pct(rules, "setback_front_max_ft")
    if cap is None or _pct(rules, "building_frontage_min_pct") is not None:
        return
    which = rules.get("setback_front_max_streets")
    transit = which in TRANSIT_READINGS
    if transit and lot.front_max_reach_hidden:
        # A lot line nothing calls a street line may be a transit street
        # nothing measured (:func:`flats.geom.pdx_transit.front_max_reach`).
        unchecked.append(FRONT_MAX)
        unmeasured.add(FRONT_MAX_STREET)
        return
    owed = front_max_owed(rules, lot)
    if owed is None:
        if transit and lot.front_max_reach and not any(lot.front_max_reach):
            # Nothing drawn, but the maximum reaches none of the streets.
            return
        unchecked.append(FRONT_MAX)
        if lot.front_max_tried:
            unmeasured.add(FRONT_MAX_DRAWN)
        return
    how, streets = owed
    if how == "none":
        # The maximum reaches none of the lot's streets.
        return
    share = _pct(rules, "setback_front_max_facade_pct")
    strict_part = 1.0 if share is None else share / 100.0
    lenient_part = 0.0 if share is None else share / 100.0
    strict = [near + strict_part * max(0.0, far - near) for _, near, far, _ in streets]
    lenient = [
        near - slack + lenient_part * max(0.0, far - near) for _, near, far, slack in streets
    ]
    line = cap + FRONT_MAX_DRAWN_TOL_FT
    clears = [x <= line for x in strict]
    misses = [x > line for x in lenient]
    if how == "one":
        passed, failed = any(clears), all(misses)
    elif how == "every":
        passed, failed = all(clears), any(misses)
    elif how == TRANSIT_ELSE_ONE:
        # The streets the map may call transit streets must clear; failing
        # needs every street to miss (:data:`TRANSIT_ELSE_ONE`).
        owed_at = [i for i, r in enumerate(lot.front_max_reach or ()) if r]
        passed, failed = all(clears[i] for i in owed_at), all(misses)
        if lot.front_max_settled:
            # The map settles the owed streets with no choice left
            # (:func:`flats.ingest.quadfit.front_max_settled`, 33.130.215.C.2.c-d):
            # a miss on any of them fails.
            failed = any(misses[i] for i in owed_at)
        strict = [strict[i] for i in owed_at] if passed else strict
    elif how == HIGHEST:
        # Only the highest-classed streets are owed (:data:`HIGHEST`).
        owed_at = [i for i, r in enumerate(lot.front_max_highest or ()) if r]
        passed, failed = all(clears[i] for i in owed_at), all(misses)
        strict = [strict[i] for i in owed_at] if passed else strict
    else:
        passed, failed = all(clears), all(misses)
    if _front_max_conditional(rules) and not (
        which == TRANSIT_OR_DISTRICT_SETTLED and lot.front_max_settled and how == "every"
    ):
        # A miss on a street the code settles fails
        # (:data:`TRANSIT_OR_DISTRICT_SETTLED`); every other is held.
        failed = False
    if (
        passed
        and lot.front_max_reach_hidden
        and rules.get("setback_front_max_streets") in FRONT_MAX_HIDDEN_HELD
    ):
        # A lot line nothing calls a street line may be a street the maximum
        # is held on, and nothing measured it (:data:`FRONT_MAX_HIDDEN_HELD`).
        passed = False
    if passed:
        observed = min(strict) if how == "one" else max(strict)
        # Within the raster's allowance reads as on the line.
        check(FRONT_MAX, min(observed, cap), cap, is_maximum=True)
    elif failed:
        observed = max(lenient) if how == "every" else min(lenient)
        if how == TRANSIT_ELSE_ONE and lot.front_max_settled:
            # The worst of the owed streets, every one of which is held.
            observed = max(x for x, r in zip(lenient, lot.front_max_reach or (), strict=False) if r)
        check(
            FRONT_MAX, observed - FRONT_MAX_DRAWN_TOL_FT, cap, is_maximum=True, tolerance=raster_ft
        )
    else:
        unchecked.append(FRONT_MAX)
        unmeasured.add(FRONT_MAX_STREET)


def _side_max(
    rules: ZoneResolution,
    lot: LotFacts,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
) -> None:
    """The drawn building against a stated maximum side setback, held to
    every side lot line (FOLLOWUPS 170; Steph 2026-11-09, "I'd say it's
    both ... I'm good with yellow and ask").

    Passes where the building stands within the maximum of every side lot
    line, each wall allowed the raster's cell (:data:`FRONT_MAX_DRAWN_TOL_FT`,
    a slide toward that line the drawing could still make), and where two
    side lines face each other the two distances together within twice the
    maximum with no allowance: a slide toward one line is a slide away from
    the other, so no placement can bring both nearer than their sum allows.
    Anything else -- beyond on a side line, or nothing drawn -- is
    :data:`SIDE_MAX_BOTH`: held out of GREEN, never failed, because the code
    may yet be read as one wall (12.50.130 C.3.a's "at least 1 façade"), the
    reading the lot fits on. A lot with no side lot line owes none."""
    cap = _pct(rules, "setback_side_max_ft")
    if cap is None:
        return
    gaps = lot.side_max_gaps
    if gaps is None:
        unchecked.append(SIDE_MAX)
        if lot.side_max_tried:
            unmeasured.add(SIDE_MAX_BOTH)
        return
    if not gaps:
        return
    worst = max(gaps)
    pair = sum(sorted(gaps)[-2:]) if len(gaps) > 1 else None
    if worst <= cap + FRONT_MAX_DRAWN_TOL_FT and (pair is None or pair <= 2 * cap):
        # Within the raster's allowance reads as on the line.
        check(SIDE_MAX, min(worst, cap), cap, is_maximum=True)
        return
    unchecked.append(SIDE_MAX)
    unmeasured.add(SIDE_MAX_BOTH)


def _street_side_max(
    rules: ZoneResolution,
    lot: LotFacts,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
) -> None:
    """The drawn building against a stated maximum corner side yard
    (``setback_street_side_max_ft``; Oregon City MUC-2, 17.29.060.G.3:
    "Corner side yard abutting street: Twenty feet", 17.zoning.txt#L7162).

    A corner side yard's width is "the minimum distance from the side lot
    line abutting the street to the main building" (OCMC 17.04.1530,
    17.zoning.txt#L3871-L3875), so the building's NEAREST point to the street
    is what is held. Read on the streets the maximum front setback measures
    (:attr:`LotFacts.front_max_streets`): with exactly one of them holding the
    front lot line, every other one is a corner side street; with none or
    several, any of them may be, and every one is held. Passes where each
    held street is within the maximum (the raster's cell allowed, as
    :func:`_side_max`). Anything else is :data:`STREET_SIDE_MAX_HELD`: held
    out of GREEN, never failed -- the drawing was not placed to meet this, so
    a miss on it does not prove no placement does. A lot with one street
    owes none, unless it reads as a corner (``corner`` or
    ``front_max_corner``): its second street went unmeasured, and it is held.
    Nothing drawn, or no maximum front setback in the zone to measure the
    streets by, is held too."""
    cap = _pct(rules, "setback_street_side_max_ft")
    if cap is None:
        return
    streets = lot.front_max_streets
    if not streets:
        unchecked.append(STREET_SIDE_MAX)
        if lot.front_max_tried or _pct(rules, "setback_front_max_ft") is None:
            unmeasured.add(STREET_SIDE_MAX_HELD)
        return
    if len(streets) < 2:
        if lot.corner or lot.front_max_corner:
            unchecked.append(STREET_SIDE_MAX)
            unmeasured.add(STREET_SIDE_MAX_HELD)
        return
    fronts = [s for s in streets if s[0]]
    owed = [s for s in streets if not s[0]] if len(fronts) == 1 else list(streets)
    worst = max(near for _, near, _, _ in owed)
    if worst <= cap + FRONT_MAX_DRAWN_TOL_FT:
        # Within the raster's allowance reads as on the line.
        check(STREET_SIDE_MAX, min(worst, cap), cap, is_maximum=True)
        return
    unchecked.append(STREET_SIDE_MAX)
    unmeasured.add(STREET_SIDE_MAX_HELD)


def _drive_grade(rules: ZoneResolution, lot: LotFacts, unmeasured: set[str]) -> None:
    """The ground along the drawn drive against the driveway grades a code
    states (:data:`DRIVE_GRADE_HELD`): its steepest run
    (``driveway_max_grade_pct``, over the slope ruling's run, ``run_m``), its
    fall end to end (``driveway_avg_grade_pct``) and its last stretch before
    the court (``driveway_end_grade_pct`` over ``driveway_end_run_ft``).

    Read off the drive's profile from the 1 m model where it is held
    (:attr:`LotFacts.drive_profile`), from the street line to the court; else
    off the plane under the drive (``drive_grade_pct``, the 10 m model, which
    may answer a slope check: rulings.yaml 2026-09-03-coarse-elevation-may-
    grade-green), every cap against that one figure. Over any cap, a drive
    too short to read the cap's run on, or a lane drawn that no model
    covered, is held out of GREEN, never failed: the ground's fall is not the
    finished drive's, which may be cut or filled. No lane (the court opens
    straight off the street, or off an alley) owes nothing."""
    top = _pct(rules, "driveway_max_grade_pct")
    mean = _pct(rules, "driveway_avg_grade_pct")
    last = _pct(rules, "driveway_end_grade_pct")
    last_run = _pct(rules, "driveway_end_run_ft")
    if last is not None and last_run is None:
        last = None
    if top is None and mean is None and last is None:
        return
    prof = lot.drive_profile
    if prof is not None:
        run_ft = slope_rules().run_m * FT_PER_M
        if dg.length(prof) < run_ft:
            unmeasured.add(DRIVE_GRADE_HELD)
            return
        got = dg.steepest(prof, run_ft)
        if top is not None and (got is None or got > top):
            unmeasured.add(DRIVE_GRADE_HELD)
            return
        got = dg.average(prof)
        if mean is not None and (got is None or got > mean):
            unmeasured.add(DRIVE_GRADE_HELD)
            return
        if last is not None and last_run is not None:
            got = dg.end_grade(prof, last_run)
            if got is None or got > last:
                unmeasured.add(DRIVE_GRADE_HELD)
        return
    if lot.drive_grade_pct is None:
        if lot.drive_grade_tried:
            unmeasured.add(DRIVE_GRADE_HELD)
        return
    if any(cap is not None and lot.drive_grade_pct > cap for cap in (top, mean, last)):
        unmeasured.add(DRIVE_GRADE_HELD)


def _drive_cross_over(rules: ZoneResolution, lot: LotFacts) -> tuple[float, float] | None:
    """``(cap, cross-fall)`` where the ground falls across the drawn drive
    more steeply than the strictest grade the code states for the drive
    (:data:`DRIVE_CROSS_SLOPE`, a note); else None. Read only where a cap is
    stated, as the drive's own grade is."""
    caps = [
        c for c in (
            _pct(rules, "driveway_max_grade_pct"),
            _pct(rules, "driveway_avg_grade_pct"),
            _pct(rules, "driveway_end_grade_pct") if _pct(rules, "driveway_end_run_ft") is not None else None,
        )
        if c is not None
    ]
    if not caps or lot.drive_cross_pct is None:
        return None
    cap = min(caps)
    return (cap, lot.drive_cross_pct) if lot.drive_cross_pct > cap else None


def _wall_openings(
    rules: ZoneResolution,
    lot: LotFacts,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
) -> None:
    """Every outside wall that must carry openings stands where a wall may
    have them (:data:`WALL_OPENINGS`; ORSC Table R302.1; Gresham 7.0420(I)(2);
    Steph 2026-11-12, "fine to exclude"). The pod's two door walls always
    carry doors, so this is read in every zone that states the building
    code's distance (FOLLOWUPS 226); the end walls are added where the zone
    asks for glass on the pod's non-street walls (:data:`WALL_GLASS_FIELDS`,
    FOLLOWUPS 187) -- which walls is the bridge's measure. Nothing drawn to
    measure is held out of GREEN, never passed."""
    floor = wall_opening_floor(rules)
    if floor is None:
        return
    gap = lot.wall_opening_gap_ft
    if gap is None:
        unchecked.append(WALL_OPENINGS)
        if lot.wall_opening_tried:
            unmeasured.add(WALL_OPENINGS_DRAWN)
        return
    check(WALL_OPENINGS, gap, floor, is_maximum=False)


def _front_porch(
    rules: ZoneResolution,
    lot: LotFacts,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
    *,
    raster_ft: float | None = None,
) -> None:
    """The building stands farther from the street than the distance within
    which the code asks a front porch (:data:`FRONT_PORCH`; Oregon City OCMC
    17.22.050.A). A miss inside the drawing's raster (``raster_ft``) is
    tolerated, held out of GREEN; nothing drawn to measure is held out of
    GREEN, never passed."""
    within = porch_within_ft(rules)
    if within is None:
        return
    gap = lot.front_porch_gap_ft
    if gap is None:
        unchecked.append(FRONT_PORCH)
        if lot.front_porch_tried:
            unmeasured.add(FRONT_PORCH_DRAWN)
        return
    check(FRONT_PORCH, gap, within + FRONT_PORCH_PAST_FT, is_maximum=False, tolerance=raster_ft)


def _front_porch_area(rules: ZoneResolution, check: Callable[..., None]) -> None:
    """The pod's porch against a porch every home must have
    (:data:`FRONT_PORCH_AREA`; Oregon City OCMC 17.21.050.A)."""
    least = _pct(rules, "front_porch_min_sqft")
    if least is None or least <= 0:
        return
    check(FRONT_PORCH_AREA, POD_PORCH_SQFT, least, is_maximum=False)


def _front_porch_depth(
    rules: ZoneResolution,
    lot: LotFacts,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
) -> None:
    """The pod's porch against a covered porch of a least depth every
    primary entrance must have (:data:`FRONT_PORCH_DEPTH`; Sandy SDC 17.82.20
    C). Where the code owes it only beside a transit street
    (``front_porch_streets: transit``, 17.82.10), the lot's streets as the
    city's map reads them decide (:attr:`LotFacts.front_max_classes`): a
    street it reads ``transit`` and the check fails; every street ``clear``
    (and no lot line nothing calls a street line with a transit segment
    abreast) and the porch is not owed; anything else is
    :data:`FRONT_PORCH_STREET`, held out of GREEN, never failed."""
    least = _pct(rules, "front_porch_min_depth_ft")
    if least is None or least <= 0:
        return
    if rules.get("front_porch_streets") == FRONT_PORCH_TRANSIT:
        from flats.geom.pdx_transit import CLEAR as MAP_CLEAR, TRANSIT as MAP_TRANSIT

        classes = lot.front_max_classes
        if not classes or MAP_TRANSIT not in classes:
            if classes and not lot.front_max_reach_hidden and all(c == MAP_CLEAR for c in classes):
                return
            unchecked.append(FRONT_PORCH_DEPTH)
            unmeasured.add(FRONT_PORCH_STREET)
            return
    check(FRONT_PORCH_DEPTH, POD_PORCH_DEPTH_FT, least, is_maximum=False)


def _townhouse_offset(rules: ZoneResolution, check: Callable[..., None]) -> None:
    """The pod's one straight front against a step every so many townhouses
    (:data:`TOWNHOUSE_OFFSET`; Gresham 4.1252 S9, 4.1152 S10, 7.0512 S10)."""
    every = _pct(rules, "townhouse_offset_every_units")
    if every is None or every <= 0:
        return
    check(TOWNHOUSE_OFFSET, POD_STRAIGHT_RUN_UNITS, every, is_maximum=True)


def porch_within_ft(rules: Any) -> float | None:
    """The distance from the street within which the zone asks a front porch
    the pod does not have (``front_porch_within_ft``), else None."""
    return _pct(rules, "front_porch_within_ft")


#: The fields by which a zone puts glass on a wall other than the street wall
#: (FOLLOWUPS 186/187): a share of the facade, or a window every so many feet
#: of each elevation. Either one means the pod's end and back walls carry
#: windows.
WALL_GLASS_FIELDS: tuple[str, ...] = ("facade_glass_other_pct", "window_spacing_ft")


def wall_glass_floor(rules: Any) -> float | None:
    """The no-openings distance (`wall_opening_min_ft`) where this zone asks
    for glass on the pod's non-street walls, else None."""
    if not any(_pct(rules, name) for name in WALL_GLASS_FIELDS):
        return None
    return _pct(rules, "wall_opening_min_ft")


def wall_opening_floor(rules: Any) -> float | None:
    """The no-openings distance (`wall_opening_min_ft`, ORSC Table R302.1) the
    pod's door walls are held to in every zone (FOLLOWUPS 226); None where the
    zone's resolution does not state it."""
    return _pct(rules, "wall_opening_min_ft")


def _pct(rules: ZoneResolution, name: str) -> float | None:
    got = rules.get(name)
    if isinstance(got, bool) or not isinstance(got, (int, float)):
        return None
    return float(got)


def _building_frontage(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    beside: Beside | None,
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
    *,
    counted: Callable[..., None] | None = None,
) -> None:
    """The building's share of the street frontage (FOLLOWUPS 109):
    Beaverton 60.05.15.6.A and Downtown 70.20.05.4 S1-S2, Washington County
    392-8 and 392-9.5, Gresham 7.0420(J)(1)(a) and 7.0512(A)(2) S2.

    One pod fills at most its own width (or depth) of a street, and less
    the driveway where the code takes it off (``building_frontage_less_drive``).
    So, read on the street lengths alone, with the primary on whichever
    street serves the pod best and the lowest share any street type asks
    (``*_least``): a pod short of that on every reading FAILS -- a measured
    standard the pod cannot meet, wherever it stands -- unless enough pods
    side by side would fill the street (:func:`_more_pods_fill`, Steph
    2026-10-21), which holds the lot out of GREEN on :data:`MORE_BUILDINGS`.

    Each share is measured on what its code measures it on
    (``building_frontage_basis``, Steph 2026-10-21): the site -- the
    original lot, for both forms -- unless the code says each lot, where the
    townhouse form is held out of GREEN.

    Clearing that is not a pass. GREEN needs the drawn plan
    (:attr:`LotFacts.building_frontage_pct`) to clear the highest share on
    every street the code may make the primary frontage, unless the
    primary is held (below: by class, or Beaverton's transit-then-class
    order, :func:`_transit_primary`). A corner lot
    owes ``building_frontage_other_pct`` on the other street as well; a
    through lot under ``building_frontage_through_one`` owes one street.
    Anything between is held out of GREEN on what is not held --
    :data:`FRONTAGE_STREET` where a street type or the choice of primary
    decides, :data:`BUILDING_FRONTAGE` where the plan was not measured or
    another placement could clear it.

    Where the code names the primary of a corner (or through) lot by class
    (``building_frontage_corner: highest_class``; GDC 3.0100 Primary Street,
    Rockwood 7.0512(A)(2) S3.a, Steph 2026-10-22) and every street's class
    was read (:attr:`LotFacts.street_line_ranks`), the share is owed on the
    highest-classed street alone (:func:`_primary_streets`): RED where the
    pod cannot fill that street, GREEN where the drawn plan fills it. Two
    streets of the same measured class leave the pick to the applicant, so
    either one filled is enough. A street whose class was not read leaves
    the lot as above: every street for GREEN, :data:`FRONTAGE_STREET`
    between.
    """
    need = _pct(rules, "building_frontage_min_pct")
    if need is None:
        return
    if rules.get("building_frontage_basis") == "lot" and design.plat is Plat.unit_lots:
        # The code measures each lot on its own, and the townhouse form makes
        # four. Nothing here measures a unit lot's share, and the original
        # lot's is no stand-in: its long street line lands on the end lots,
        # so a share the whole row clears an end lot can miss. Held out of
        # GREEN, never failed (Steph 2026-10-21, measured as coded).
        unchecked.append(BUILDING_SHARE)
        unmeasured.add(BUILDING_FRONTAGE)
        return
    least = _pct(rules, "building_frontage_min_pct_least")
    banded = least is not None
    least = need if least is None else min(least, need)
    other = _pct(rules, "building_frontage_other_pct")
    # One share on the other street, whatever its type -- except where the
    # share turns on the street type (Beaverton Downtown: S2's 25-point drop
    # leaves a floor the table prints nowhere). There the other street makes
    # no lot RED; what it owes only holds the lot out of GREEN, below.
    other_least = None if banded else other
    kept = tuple(i for i, x in enumerate(lot.street_lines_ft) if x > 0)
    lines = tuple(float(lot.street_lines_ft[i]) for i in kept)
    if (
        lot.landlocked
        or not lines
        or (rules.get("setback_front_max_ft") is None and _stated_band(rules) is None)
    ):
        unchecked.append(BUILDING_SHARE)
        unmeasured.add(BUILDING_FRONTAGE)
        return
    if len(lines) == 1 or (
        rules.get("building_frontage_through_one") is True and not lot.corner
    ):
        # One street, or a through lot that owes one of its two.
        other = other_least = None
    # The streets the code may make the primary, where it names it by class
    # and every class was read; None where the primary is not held.
    primaries = _primary_streets(rules, lot, kept)
    drive = 0.0
    if rules.get("building_frontage_less_drive") is True:
        drive = drive_at_street(design, rules, lot.alley, corner=lot.corner, beside=beside) or 0.0
    w, d = float(design.footprint.width_ft), float(design.footprint.depth_ft)
    # A plaza the applicant may take off the frontage (Beaverton
    # 60.05.15.6.A.4.c, up to a share of the site's total street frontage):
    # the plan draws none, so it is taken on the reading that decides RED --
    # on every street at once, the lenient way -- and never toward GREEN.
    plaza = (_pct(rules, "building_frontage_plaza_pct") or 0.0) / 100.0 * sum(lines)

    def most(face: float, line: float) -> float:
        net = line - drive - min(plaza, line)
        return 100.0 if net <= 0 else min(100.0, 100.0 * face / net)

    typed = _typed_needs(rules, lot, kept)
    if typed is not None:
        # Beaverton Downtown, every street typed off Figure 70.15.15.1: each
        # street owes its own row's share and the primary is the highest type.
        _typed_share(
            rules, lot, design, beside, kept, lines, typed, most, check, unchecked, unmeasured, counted=counted
        )
        return
    # The best any one placement could do, on the most lenient reading.
    best: tuple[float, float, float | None] | None = None
    for a, line in enumerate(lines):
        if primaries is not None and a not in primaries:
            continue
        for face, back in ((w, d), (d, w)):
            primary = most(face, line)
            rest = [most(back, x) for b, x in enumerate(lines) if b != a]
            second = max(rest) if (other_least is not None and rest) else None
            margin = primary - least
            if second is not None:
                margin = min(margin, second - float(other_least))  # type: ignore[arg-type]
            if best is None or margin > best[0]:
                best = (margin, primary, second)
    assert best is not None
    margin, primary, second = best
    if margin < 0 and _more_pods_fill(
        rules, lot, design, beside, kept, need=least, other=other_least, most=most,
        primaries=primaries,
    ):
        # One pod is short, but enough of them would fill the street.
        unchecked.append(BUILDING_SHARE)
        unmeasured.add(MORE_BUILDINGS)
        return
    if margin < 0:
        if primary < least:
            check(BUILDING_SHARE, primary, least, is_maximum=False)
        else:
            check(BUILDING_OTHER_SHARE, float(second), other_least, is_maximum=False)
        return
    drawn = lot.building_frontage_pct
    if drawn is None or len(drawn) != len(lines):
        unchecked.append(BUILDING_SHARE)
        unmeasured.add(BUILDING_FRONTAGE)
        return
    # The shares at the least the measuring looks allow (FOLLOWUPS 195): a
    # pass that holds only as counted is tolerated, never a pass.
    low = lot.building_frontage_least_pct
    if low is not None and len(low) != len(drawn):
        low = None

    def passed(observed: float, least: float | None, threshold: float, name: str = BUILDING_SHARE) -> None:
        if counted is None or least is None:
            check(name, observed, threshold, is_maximum=False)
        else:
            counted(name, observed, least, threshold, is_maximum=False)

    if primaries is not None:
        # The primary is held: the share is owed there, and the other streets
        # owe what the code asks of them, if anything.
        for a in primaries:
            rest = [float(drawn[b]) for b in range(len(drawn)) if b != a]
            if float(drawn[a]) >= need and (other is None or all(x >= other for x in rest)):
                passed(float(drawn[a]), None if low is None else float(low[a]), need)
                if other is not None and low is not None and rest:
                    least_rest = min(float(low[b]) for b in range(len(low)) if b != a)
                    if least_rest < other:
                        passed(min(rest), least_rest, float(other), BUILDING_OTHER_SHARE)
                return
        unchecked.append(BUILDING_SHARE)
        if any(most(max(w, d), lines[a]) >= need for a in primaries):
            unmeasured.add(BUILDING_FRONTAGE)
        else:
            unmeasured.add(FRONTAGE_STREET)
        return
    if min(drawn) >= need:
        passed(min(drawn), None if low is None else min(float(x) for x in low), need)
        return
    unchecked.append(BUILDING_SHARE)
    if len(lines) == 1 and most(max(w, d), lines[0]) >= need:
        unmeasured.add(BUILDING_FRONTAGE)
    else:
        unmeasured.add(FRONTAGE_STREET)


def _typed_needs(
    rules: ZoneResolution, lot: LotFacts, kept: Sequence[int]
) -> tuple[tuple[float, ...], tuple[int, ...]] | None:
    """Each street's share and the streets the code may make the primary,
    where the zone prints the share by street type
    (``building_frontage_min_pct_by_street_type``, Beaverton Downtown Table
    70.20.05.4.A S1) and every street with a length was typed off the traced
    figure (:attr:`LotFacts.street_line_typology`) with a row the table
    lists; None otherwise, which leaves the zone's band.

    The shares are indices into ``kept``'s streets. The primary is the
    street of the highest type in 70.15.15.1.B's order (one street: that
    street), every street sharing it where two are of one type ("the
    primary street may be determined by the applicant")."""
    from flats.geom.street_typology import primary_rank

    table = rules.get("building_frontage_min_pct_by_street_type")
    typology = lot.street_line_typology
    if not isinstance(table, (list, tuple)) or len(typology) != len(lot.street_lines_ft) or not kept:
        return None
    shares = {str(r[0]): r[1] for r in table if isinstance(r, (list, tuple)) and len(r) == 2}
    needs: list[float] = []
    ranks: list[int] = []
    for i in kept:
        got = typology[i]
        if got is None:
            return None
        kind, row = got
        share = shares.get(row)
        if isinstance(share, bool) or not isinstance(share, (int, float)):
            return None
        try:
            ranks.append(primary_rank(kind))
        except ValueError:
            return None
        needs.append(float(share))
    top = min(ranks)
    return tuple(needs), tuple(a for a, r in enumerate(ranks) if r == top)


def _typed_share(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    beside: Beside | None,
    kept: Sequence[int],
    lines: tuple[float, ...],
    typed: tuple[tuple[float, ...], tuple[int, ...]],
    most: Callable[[float, float], float],
    check: Callable[..., None],
    unchecked: list[str],
    unmeasured: set[str],
    *,
    counted: Callable[..., None] | None = None,
) -> None:
    """:func:`_building_frontage` where every street's type was read
    (:func:`_typed_needs`): Beaverton Downtown 70.20.05.4 S1 by Figure
    70.15.15.1.

    RED where, on every street the code may make the primary, one pod in
    either orientation falls short of that street's own share and no row of
    pods could fill it (:func:`_more_pods_fill`, which holds the lot out of
    GREEN on :data:`MORE_BUILDINGS` instead). GREEN where the drawn plan
    fills one such primary to its share and every other street to ITS OWN
    full share. S2 lets one non-primary street that is not a Major Street
    drop 25 points; that drop is not taken here, so a lot it alone would
    pass is held, never passed (the stricter reading). Another street never
    makes the lot RED, as under the band. Anything else is held out of GREEN
    on :data:`BUILDING_FRONTAGE`: the street types are read, so what is left
    is the placement."""
    needs, primaries = typed
    w, d = float(design.footprint.width_ft), float(design.footprint.depth_ft)
    best: tuple[float, float, float] | None = None
    for a in primaries:
        for face in (w, d):
            got = most(face, lines[a])
            if best is None or got - needs[a] > best[0]:
                best = (got - needs[a], got, needs[a])
    assert best is not None
    margin, primary, need = best
    if margin < 0 and any(
        _more_pods_fill(
            rules, lot, design, beside, kept, need=needs[a], other=None, most=most, primaries=(a,)
        )
        for a in primaries
    ):
        unchecked.append(BUILDING_SHARE)
        unmeasured.add(MORE_BUILDINGS)
        return
    if margin < 0:
        check(BUILDING_SHARE, primary, need, is_maximum=False)
        return
    drawn = lot.building_frontage_pct
    if drawn is None or len(drawn) != len(lines):
        unchecked.append(BUILDING_SHARE)
        unmeasured.add(BUILDING_FRONTAGE)
        return
    low = lot.building_frontage_least_pct
    if low is not None and len(low) != len(drawn):
        low = None

    def passed(name: str, observed: float, least: float | None, threshold: float) -> None:
        if counted is None or least is None:
            check(name, observed, threshold, is_maximum=False)
        else:
            counted(name, observed, least, threshold, is_maximum=False)

    for a in primaries:
        rest = [b for b in range(len(drawn)) if b != a]
        if float(drawn[a]) >= needs[a] and all(float(drawn[b]) >= needs[b] for b in rest):
            passed(BUILDING_SHARE, float(drawn[a]), None if low is None else float(low[a]), needs[a])
            if rest:
                # The other street nearest its own share stands for them all.
                b = min(rest, key=lambda j: float(drawn[j]) - needs[j])
                passed(BUILDING_OTHER_SHARE, float(drawn[b]), None if low is None else float(low[b]), needs[b])
            return
    unchecked.append(BUILDING_SHARE)
    unmeasured.add(BUILDING_FRONTAGE)


def _stated_band(rules: ZoneResolution) -> float | None:
    """The band the code counts the building's share within, where it
    states one as a number (``building_frontage_band_ft``), else None. It
    bounds the share where the zone states no maximum front setback: South
    Hillsboro's Table 12.65.850-1 counts the property line coverage within
    its own 10 or 15 feet, while 12.65.130.A leaves the base zone's maximum
    -- none, in the multi-dwelling zones -- as the setback test (FOLLOWUPS
    147)."""
    got = rules.get("building_frontage_band_ft")
    if isinstance(got, bool) or not isinstance(got, (int, float)) or got <= 0:
        return None
    return float(got)


def _primary_streets(
    rules: ZoneResolution, lot: LotFacts, kept: Sequence[int]
) -> tuple[int, ...] | None:
    """Which of a corner lot's streets the code may make its primary frontage,
    as indices into the streets the share is read against (``kept``, the
    indices of :attr:`LotFacts.street_lines_ft` with a length), or None where
    that is not held.

    Held only where the code names the primary by class
    (``building_frontage_corner: highest_class``: GDC 3.0100, "the primary
    street shall be the street with the highest classification"; Rockwood
    7.0512(A)(2) S3.a) on a corner lot, and every street's class was read
    (:attr:`LotFacts.street_line_ranks`, the same chains in the same order).
    The highest-classed street, or every street sharing the highest class:
    "When two streets have the same classification, the applicant shall
    identify the primary street frontage." A street whose class was not read
    could be the busier one, so one unread street leaves the primary unheld.

    A through lot (:attr:`LotFacts.through_lot`) is read the same way
    (front-max-l8, 2026-12-10, a coordinator call Steph confirmed the same day,
    ``2026-12-10-gresham-through-frontage-main-street``): 3.0100's Primary
    Street is not a corner-lot rule, and Steph's "main street only" of
    2026-10-22 settles that the share is owed on that one street. Before,
    a through lot owed it on both ends for GREEN and was held YELLOW
    (MEASURE-FRONTAGE-STREET) on one.
    """
    if rules.get("building_frontage_corner") == TRANSIT_THEN_CLASS:
        return _transit_primary(lot, kept)
    if rules.get("building_frontage_corner") == MAJOR_TRANSIT_THEN_CLASS:
        return _major_transit_primary(lot, kept)
    if rules.get("building_frontage_corner") != "highest_class":
        return None
    if not (lot.corner or lot.through_lot):
        return None
    ranks = lot.street_line_ranks
    if len(kept) < 2 or len(ranks) != len(lot.street_lines_ft):
        return None
    got = [ranks[i] for i in kept]
    if any(r is None for r in got):
        return None
    top = max(r for r in got if r is not None)
    return tuple(a for a, r in enumerate(got) if r == top)



#: ``building_frontage_corner`` where the code orders the primary frontage
#: by transit, then class: Beaverton 60.05.15.6.A.1 (:func:`_transit_primary`).
TRANSIT_THEN_CLASS = "transit_then_class"

#: ``building_frontage_corner`` where the code names the one frontage by a
#: major transit street, then class, then length: Clackamas ZDO
#: 1005.02(E)(3) (:func:`_major_transit_primary`).
MAJOR_TRANSIT_THEN_CLASS = "major_transit_then_class"

#: Two frontages closer in length than this are not told apart by
#: 1005.02(E)(3)(c)'s "longest frontage": the lot lines are measured, not
#: surveyed.
LONGEST_FRONTAGE_TIE_FT = 1.0

#: The highest class rank step (c) of that order may pick: 60.05.15.6.A.1.c
#: excepts "those with freeway or principal arterial functional
#: classifications". The rank is the city's TSP map's
#: (:data:`flats.geom.street_class.CLASS_MAPS` ``street_class_beaverton``:
#: 0 Local, 1 Neighborhood Route, 2 Collector, 3 Arterial, 4 Principal
#: Arterial, 5 Freeway), the only map serving a place in this mode.
TRANSIT_CLASS_TOP_RANK = 3


def _transit_primary(lot: LotFacts, kept: Sequence[int]) -> tuple[int, ...] | None:
    """The one street the code makes the primary frontage where it orders it
    by transit, then class (``building_frontage_corner: transit_then_class``,
    Beaverton 60.05.15.6.A.1, 60.05/60.05.15.txt#L93-L98: "a. Street with
    Frequent Transit Service b. Street with non-frequent transit service c.
    Street with the highest classification, (excepting those with freeway or
    principal arterial functional classifications) d. A Primary Accessway"),
    as an index into ``kept``'s streets; None where the order does not settle
    it on what was read, which leaves every street for GREEN.

    Read off :attr:`LotFacts.street_line_transit` and
    :attr:`LotFacts.street_line_ranks`:

    * any street unread: None;
    * streets a flagged frequent route runs along (``F``): every one of them,
      so any one filled is enough. Two or more frequent streets are a tie the
      code breaks for nobody, and the owner chooses (Steph 2026-12-07,
      ``2026-12-07-beaverton-frequent-tie-owner-chooses``). A street carrying
      a route of unknown frequency (``T``, which may run four times an hour
      at the peak) does not unsettle that: frequent, it ties with the ``F``
      streets and the owner may still pick one of them; not, the ``F`` street
      is the primary. The ``T`` street itself is never picked beside an
      ``F`` street;
    * no ``F``: one ``T`` street is the primary (frequent or not, it ranks
      above a street with no transit); two: None;
    * no transit on any street: the highest-classed street at or below
      :data:`TRANSIT_CLASS_TOP_RANK`, where every street's class was read.
      Two or more streets tied at that class: every one of them, so either
      one filled is enough -- the owner chooses (Steph 2026-12-07,
      ``2026-12-07-beaverton-tie-owner-chooses``; the share check takes
      whichever street the building meets best, as ``highest_class`` does).
      None where only freeways and principal arterials remain, which sends
      the pick to a Primary Accessway this screen does not map.

    Any lot with two or more streets, corner or through: "the site's Primary
    Frontage" and 6.A.2's secondary frontage are asked of every parcel that
    "abuts more than one public street".
    """
    transit = lot.street_line_transit
    n = len(lot.street_lines_ft)
    if len(kept) < 2 or len(transit) != n:
        return None
    got = [transit[i] for i in kept]
    if any(t is None for t in got):
        return None
    frequent = [a for a, t in enumerate(got) if t == "F"]
    other = [a for a, t in enumerate(got) if t == "T"]
    if frequent:
        # A tie of frequent streets: the owner chooses (Steph 2026-12-07); an
        # unknown-frequency street beside them leaves any F street a pick.
        return tuple(frequent)
    if other:
        return (other[0],) if len(other) == 1 else None
    ranks = lot.street_line_ranks
    if len(ranks) != n:
        return None
    classes = [ranks[i] for i in kept]
    if any(r is None for r in classes):
        return None
    eligible = [(r, a) for a, r in enumerate(classes) if r is not None and r <= TRANSIT_CLASS_TOP_RANK]
    if not eligible:
        return None
    top = max(r for r, _ in eligible)
    # A tie at the top class: the owner chooses (Steph 2026-12-07).
    return tuple(a for r, a in eligible if r == top)


def _major_transit_primary(lot: LotFacts, kept: Sequence[int]) -> tuple[int, ...] | None:
    """The one street on which Clackamas ZDO 1005.02(E) must be met where a
    development has frontage on more than one street
    (``building_frontage_corner: major_transit_then_class``, 1005.02(E)(3),
    or/clackamas/_unincorporated/1005/1005.02.txt#L56-L62: "a. If one of the
    streets is a major transit street, the standard shall be met on that
    street. b. If neither or both are a major transit street, then the
    standard shall be met on the street with the higher functional
    classification. c. If neither 1005.02(E)(3)(a) or (b) applies, then the
    standard shall be met on the longest frontage."), as a one-index tuple
    into ``kept``'s streets; None where that is not settled on what was read,
    which leaves every street for GREEN.

    Read off :attr:`LotFacts.street_line_transit` (``M`` a major transit
    street, ``N`` not, :mod:`flats.geom.major_transit`) and
    :attr:`LotFacts.street_line_ranks` (the county's functional class):

    * any street's transit unread: None;
    * exactly one ``M`` street: that street (a);
    * two or more ``M`` streets beside an ``N`` street: None -- (b) speaks of
      two streets, and which ones it compares is not read here;
    * none, or every one, ``M``: the one highest-classed street (b), where
      every street's class was read; else None;
    * a tie at the top class: (c), the longest frontage -- held only where the
      one longest street of all is also one of the top-classed (the answer is
      the same whether (c) measures every street or only the tied ones), and
      is longer than the next by :data:`LONGEST_FRONTAGE_TIE_FT`.

    "Frontage on more than one street": any lot with two or more streets,
    corner or through.
    """
    transit = lot.street_line_transit
    n = len(lot.street_lines_ft)
    if len(kept) < 2 or len(transit) != n:
        return None
    got = [transit[i] for i in kept]
    if any(t not in ("M", "N") for t in got):
        return None
    major = [a for a, t in enumerate(got) if t == "M"]
    if len(major) == 1:
        return (major[0],)
    if major and len(major) != len(got):
        return None
    ranks = lot.street_line_ranks
    if len(ranks) != n:
        return None
    classes = [ranks[i] for i in kept]
    if any(r is None for r in classes):
        return None
    top = max(r for r in classes if r is not None)
    tied = [a for a, r in enumerate(classes) if r == top]
    if len(tied) == 1:
        return (tied[0],)
    lengths = [float(lot.street_lines_ft[i]) for i in kept]
    order = sorted(range(len(lengths)), key=lambda a: lengths[a], reverse=True)
    first, second = order[0], order[1]
    if first not in tied or lengths[first] - lengths[second] < LONGEST_FRONTAGE_TIE_FT:
        return None
    return (first,)


def _pods_to_fill(
    rules: ZoneResolution,
    design: Design,
    line: float,
    need: float,
    most: Callable[[float, float], float],
    *,
    lane: float,
    corner: bool,
    first: float | None = None,
    ends: tuple[float, float] | None = None,
) -> int | None:
    """The fewest pods, two or more, that standing side by side along a street
    line ``line`` feet long would fill ``need`` percent of it, or None where
    that many cannot stand there (Steph 2026-10-21: "if there's enough room
    for a 2nd pod, even suboptimally placed, we make it yellow").

    A rough count, not a site plan. Each pod turns either side to the
    street -- every mix of long and short sides is tried, since where the
    room is short two pods end-on can stand where two side-on cannot and
    still fill more than one; between two of them stands the zone's separation between
    buildings (`min_building_separation_ft`, else
    :data:`DEFAULT_BUILDING_SEPARATION_FT`), and inside the two end yards
    (the side setback, and on a corner lot the street-side one at one end).
    The pods share one drive (``lane``, nothing where the cars come in off
    the alley), which stands in one of the gaps where it is no wider than the
    separation. What each count fills is read through ``most``, the same
    reading of the frontage (the driveway and a plaza off it where the code
    takes them) the one-pod check uses. The depth of the lot is not asked
    again: the pods stand in the same band along the street the one pod
    already fits in.

    ``first`` is what the first pod presents to this street where it is not
    the pod's own choice: on a corner lot's other street, the end of the pod
    that already stands along the primary one. ``ends`` are the yards at the
    two ends of this street, each its own, where the zone draws them by the
    way a lot line faces (:attr:`LotFacts.street_end_yards_ft`).
    """
    long = float(max(design.footprint.width_ft, design.footprint.depth_ft))
    short = float(min(design.footprint.width_ft, design.footprint.depth_ft))
    got = rules.get("min_building_separation_ft")
    gap = (
        float(got)
        if isinstance(got, (int, float)) and not isinstance(got, bool)
        else DEFAULT_BUILDING_SEPARATION_FT
    )
    side = _side_yard(rules)
    end = side
    if corner:
        street = rules.get("setback_street_side_ft")
        if isinstance(street, (int, float)) and not isinstance(street, bool):
            end = max(side, float(street))
    if ends is not None:
        side, end = ends
    room = line - side - end
    n = 2
    while True:
        # The pods free to turn: all n, or all but the fixed first one.
        free = n if first is None else n - 1
        base = 0.0 if first is None else float(first)
        stood = False
        for longs in range(free, -1, -1):
            built = base + longs * long + (free - longs) * short
            run = built + (n - 1) * gap + max(0.0, lane - gap)
            if run > room:
                continue
            stood = True
            if most(built, line) >= need:
                return n
        if not stood:
            # Not even n pods end-on stand here; more never will.
            return None
        n += 1


def _more_pods_fill(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    beside: Beside | None,
    kept: Sequence[int],
    *,
    need: float,
    other: float | None,
    most: Callable[[float, float], float],
    primaries: Sequence[int] | None = None,
) -> bool:
    """Whether, on some choice of the primary street, every street the share
    is owed on is filled either by the one pod or by enough pods side by side
    (:func:`_pods_to_fill`), and at least one needs more than one -- the lot
    Steph's wide-lot ruling makes YELLOW where one pod alone is RED. The
    other streets are counted on their own: the pod at the corner shows them
    its end, and the pods added along them either side. ``kept`` are the
    streets counted, as indices of :attr:`LotFacts.street_lines_ft`;
    ``primaries`` (see :func:`_primary_streets`), indices of ``kept``, limits
    the choice of the primary street."""
    w, d = float(design.footprint.width_ft), float(design.footprint.depth_ft)
    lane = drive_at_street(design, rules, lot.alley, corner=lot.corner, beside=beside) or 0.0

    ends = lot.street_end_yards_ft if len(lot.street_end_yards_ft) == len(lot.street_lines_ft) else None

    def filled(street: int, share: float, face: float, *, first: float | None = None) -> bool:
        line = float(lot.street_lines_ft[street])
        if most(face, line) >= share:
            return True
        n = _pods_to_fill(
            rules, design, line, share, most, lane=lane, corner=lot.corner, first=first,
            ends=None if ends is None else ends[street],
        )
        return n is not None

    for a, street in enumerate(kept):
        if primaries is not None and a not in primaries:
            continue
        rest = [x for b, x in enumerate(kept) if b != a]
        for face, back in ((w, d), (d, w)):
            if not filled(street, need, face):
                continue
            if other is None or not rest or any(filled(x, other, back, first=back) for x in rest):
                return True
    return False


#: Why :func:`review_with_conditions` holds, and the field whose citation
#: names the review.
REVIEW_FIELDS: dict[str, str] = {
    "conditions": "review_discretion",
    "judgement": "review_discretion",
    "buildable_area": "type_i_max_buildable_sqft",
    "standard_plat": "type_i_standard_plat_required",
}


def review_with_conditions(rules: ZoneResolution, lot: LotFacts, design: Design) -> str | None:
    """Why the pod's path on this lot is a review that may add conditions,
    or None where it is not (Steph 2026-10-14: YELLOW with the review
    flagged, never red, never green).

    ``"conditions"`` or ``"judgement"``: the zone says so
    (``review_discretion``) -- a review whose decider may add conditions, or
    a mixed one weighing words like "compatible" beside its standards.

    Otherwise Washington County's split between its reviews: the middle-
    housing Type I path (302-2.14 .. 307-2.13, 390-8.2 E .. 390-10.2 K,
    375-7 30.c) holds on a lot within a buildable area
    (``type_i_max_buildable_sqft``) OR, past it, where the homes meet the
    district's minimum density (``type_i_density_escape_du_per_acre``); a
    zone stating neither limb sets no size gate. Past them the path is the
    Type II review, on which the county may add conditions (207-5).
    Buildable area is the lot less unbuildable land and never more than the
    lot, so the lot's own area is read: the most buildable area can be, the
    lowest density the homes can score. A lot over either line on its own
    area is flagged even where mapped flood or resource land might bring it
    under -- the flag is the question, not a miss. In the denser zones the
    Type I path is open only on a lot a standard subdivision or partition
    plat created (``type_i_standard_plat_required``): read off the lot's
    legal description (:attr:`LotFacts.plat_origin`, FOLLOWUPS 83), a lot a
    plat older than middle housing land divisions made passes; a lot no
    plat made, one a middle housing land division made, and one nothing
    read are flagged (``"buildable_area"`` named before ``"standard_plat"``,
    the first that holds). Working reading 2026-11-03, Steph GO 2026-11-07:
    "Standard" is set against the Middle Housing Land Division alone
    (CDC 106-107), so any recorded subdivision or partition plat, a PUD's
    included, counts.
    """
    if (how := rules.get("review_discretion")) is not None:
        return str(how)
    size = rules.get("type_i_max_buildable_sqft")
    escape = rules.get("type_i_density_escape_du_per_acre")
    if size is not None or escape is not None:
        within = size is not None and lot.lot_sqft <= float(size)
        dense = (
            escape is not None
            and lot.lot_sqft > 0
            and design.units / (lot.lot_sqft / SQFT_PER_ACRE) >= float(escape)
        )
        if not (within or dense):
            return "buildable_area"
    if rules.get("type_i_standard_plat_required") is True and lot.plat_origin != "platted":
        return "standard_plat"
    return None


#: The flag type for each verdict that leaves a rule set untrusted.
_VERDICT_FLAG: dict[RuleVerdict, str] = {
    RuleVerdict.unverified: "RULE-UNSIGNED",
    RuleVerdict.zone_not_encoded: "ZONE-NOT-ENCODED",
    RuleVerdict.zone_reference_missing: "ZONE-REFERENCE-MISSING",
    RuleVerdict.zone_reference_cycle: "ZONE-REFERENCE-CYCLE",
    RuleVerdict.jurisdiction_not_encoded: "JURISDICTION-NOT-ENCODED",
}


def _driveway_spacing_reason(rules: ZoneResolution, lot: LotFacts) -> str | None:
    """The driveway-spacing reason a lot carries (FOLLOWUPS 169): none where
    the layer holds no spacing rule or the reading cleared the lot."""
    from flats.geom.driveway_spacing import BLOCKED, CLEAR, load_rules

    if rules.jurisdiction not in load_rules() or lot.driveway_spacing == CLEAR:
        return None
    return DRIVEWAY_SPACING_BLOCKED if lot.driveway_spacing == BLOCKED else DRIVEWAY_SPACING_UNREAD


def held_open(
    rules: ZoneResolution, config: Configuration | None, lot: LotFacts | None = None
) -> tuple[str, ...]:
    """Facts measured TRUE on this lot that move a standard here in a way
    no number states (:attr:`flats.rules.resolver.Resolved.unencoded`).

    Measuring such a fact answers the lot only one way. False says the
    qualifying rule does not reach it, and the stated number is the answer.
    True says it does -- and the number carried is still the unqualified
    one, so certifying the lot on it would certify a standard the code says
    has been replaced. Gresham's double-frontage note is the case: measured
    from the street lines, a lot with streets on two opposite sides holds
    ``through_lot`` and every frontage is a front yard, which no setback
    value here says. Such a lot stays an open question, named.
    """
    if config is None:
        return ()
    held = set(config.conditions) - set(config.assumed)
    # A lot measured to be a flag lot where the city writes flag-lot
    # standards no field holds (flats/config/flag_lot.yaml ``held``;
    # FOLLOWUPS 247): the same case, named by the city rather than a value.
    from flats.geom.flag_lot import held_on_true

    return tuple(
        sorted(
            n
            for n in rules.unencoded | held_on_true(rules.jurisdiction)
            if n in held
            and not (
                n == "driveway_near_intersection_100ft"
                and rules.jurisdiction == "or/washington/durham"
                and lot is not None
                and lot.durham_apron_clearance_ft is not None
            )
        )
    )

#: The flag type for each quantity the screen itself left unmeasured. A
#: name not here is a site fact a rate is stated per, and takes that fact's
#: own type (:func:`flats.score.flags.fact_code`).
def fire_on_wide_road(lot: LotFacts, reach: float) -> bool:
    """Whether the fire check is made on the route with the engine stood on
    a wide main road (:attr:`LotFacts.fire_route_wide_ft`): the code's
    reading misses, that route reaches, and none of the long dead end's, the
    gravel street's and the narrow street's questions is the lot's -- a lot they hold stays
    held."""
    wide = lot.fire_route_wide_ft
    if not lot.fire_route_tried or lot.fire_road_unclear or wide is None or wide > reach:
        return False
    if lot.fire_route_ft is not None and lot.fire_route_ft <= reach:
        return False
    return not any(
        v is not None and v <= reach
        for v in (lot.fire_route_freed_ft, lot.fire_route_gravel_ft, lot.fire_route_row_ft)
    )


_MEASURED_FLAG: dict[str, str] = {
    UNPAVED: "MEASURE-PAVEMENT",
    UNSHAPED: "MEASURE-OUTDOOR-SHAPE",
    FIRE_ROUTE: "MEASURE-FIRE-ROUTE",
    FIRE_DEAD_END: "FIRE-DEAD-END",
    FIRE_NARROW_STREET: "FIRE-NARROW-STREET",
    FIRE_GRAVEL_STREET: "FIRE-GRAVEL-STREET",
    FIRE_ROAD_UNCLEAR: "FIRE-ROAD-UNCLEAR",
    FIRE_WIDENED_STREET: "FIRE-WIDENED-STREET",
    SITE_GRADE: "MEASURE-SITE-GRADE",
    COURT_UNDRIVEN: "MEASURE-COURT-TURNS",
    PARKING_LAYOUT: "MEASURE-PARKING-LAYOUT",
    DRIVE_STREET: "MEASURE-DRIVE-STREET",
    SPRINGWATER_STRIP: "MEASURE-SPRINGWATER-STRIP",
    DRIVE_SETBACK_STREET: "MEASURE-DRIVE-SETBACK-STREET",
    LOT_OF_RECORD_CONDITION: "MEASURE-LOT-OF-RECORD",
    BUILDING_FRONTAGE: "MEASURE-BUILDING-FRONTAGE",
    FRONTAGE_STREET: "MEASURE-FRONTAGE-STREET",
    FRONTAGE_LINE: "MEASURE-FRONTAGE-LINE",
    MORE_BUILDINGS: "FRONTAGE-MORE-BUILDINGS",
    FRONT_MAX_DRAWN: "MEASURE-FRONT-MAX-DRAWN",
    FRONT_MAX_STREET: "MEASURE-FRONT-MAX-STREET",
    SIDE_MAX_BOTH: "MEASURE-SIDE-MAX-BOTH",
    STREET_SIDE_MAX_HELD: "MEASURE-STREET-SIDE-MAX",
    DRIVE_GRADE_HELD: "MEASURE-DRIVE-GRADE",
    WALL_OPENINGS_DRAWN: "MEASURE-WALL-OPENINGS",
    FRONT_PORCH_DRAWN: "MEASURE-FRONT-PORCH",
    FRONT_PORCH_STREET: "MEASURE-FRONT-PORCH-STREET",
    ENTRANCE_TURNED: "ENTRANCE-TURNED",
    ENTRANCE_STREET: "ENTRANCE-STREET",
    ENTRANCE_DRAWN: "ENTRANCE-DRAWN",
    STREET_DIRECTION: "MEASURE-STREET-DIRECTION",
    CORNER_HOME_LOT: "MEASURE-CORNER-HOME-LOT",
    LOT_WIDTH_LINE: "MEASURE-LOT-WIDTH-LINE",
    LOT_DEPTH_LINE: "MEASURE-LOT-DEPTH",
}

#: Screen reasons with no flag of their own: RELIEF_UNCONFIRMED is logged on
#: the bind it qualifies; USE_PROHIBITED and MAPPED_OPEN_SPACE have theirs.
UNFLAGGED_REASONS: frozenset[str] = frozenset(
    {RELIEF_UNCONFIRMED, USE_PROHIBITED, MAPPED_OPEN_SPACE}
)


def _flagged(
    rules: ZoneResolution,
    design: Design,
    raised: Sequence[tuple[str, str, Mapping[str, Any]]],
) -> tuple[Flag, ...]:
    """Each ``(type code, screen reason, details)`` as a :class:`Flag`, its
    key filled in the order the type names its parts, one flag per key."""
    reg = _registry()
    out: dict[tuple[str, str], Flag] = {}
    for code, by, extra in raised:
        parts = {
            "jurisdiction": rules.jurisdiction,
            "zone": rules.zone or "(none)",
            "lot": _THIS_LOT,
            "design": design.key,
            **{k: v for k, v in extra.items() if k not in ("bounds", "source")},
        }
        made = make_flag(
            code, by, parts, bounds=extra.get("bounds"), source=extra.get("source", ""), reg=reg
        )
        out.setdefault((made.code, made.key), made)
    return tuple(out.values())


#: Why a plan whose place takes a street-end front door is held all the same:
#: the search with that door on it found none that passes.
END_DOOR_NO_PLAN = ("the place takes one front door on the street end of the building, and no plan with that door "
                    "was found that passes every other check")


def _end_door(rules: ZoneResolution, lot: LotFacts, design: Design) -> end_doors.Answer:
    """Whether the front door on the building's street end meets the zone's
    street-door rule, on a lot searched with one (:attr:`LotFacts.end_door`);
    never on one that was not."""
    got = end_doors.read(rules, design)
    if lot.end_door or got.place is None:
        return got
    own = got.place.features
    near = "" if own is None or own.near_front_ft is None else (
        f"; the home must also stand within {own.near_front_ft:g} ft of the front yard setback ({own.section})")
    return end_doors.Answer(why=END_DOOR_NO_PLAN + near)


def _cite(rules: ZoneResolution, field: str | None) -> str:
    r = rules.values.get(field) if field else None
    return r.prov.cite if r is not None and r.prov is not None else ""


def _account(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    config: Configuration | None,
    checks: Sequence[CheckResult],
    unchecked: Sequence[str],
    unmeasured: set[str],
    outcomes: Sequence[ReliefOutcome],
    use_path: ReliefOutcome | None,
    *,
    review: str | None = None,
    parking_setback_doubt: bool = False,
    reach: bool = False,
    cleared_use: tuple[str, str] | None = None,
    tight: bool,
    fit_slack_ft: float | None,
    optimistic: Sequence[str],
    warnings: Sequence[str],
    min_far_no_room: bool,
    side_yard_silent: bool = False,
    access_strip_close: Sequence[str] = (),
) -> tuple[tuple[Flag, ...], tuple[Bind, ...]]:
    """The flag plan's record of one screening: every unknown as a flag and
    every confirmed miss as a bind (Steph's flag plan, 2026-10-02).

    The same facts ``screen`` turns into ``triage`` and ``reasons``, written
    one question at a time, on every path -- a red lot keeps its flags, an
    unsigned one keeps its gaps -- so the colour can be recomputed from them
    under any rule set. A rule set nobody trusts binds nothing: a draft
    number must never delete a lot, here as in ``triage``.
    """
    raised: list[tuple[str, str, Mapping[str, Any]]] = []

    def flag(code: str, by: str, **extra: Any) -> None:
        raised.append((code, by, extra))

    if side_yard_silent:
        flag("SIDE-YARD-PARKING-SILENT", SIDE_YARD_PARKING_SILENT)
    reason = rules.reason
    if rules.verdict is RuleVerdict.ambiguous:
        for name in rules.ambiguous or ("(unnamed)",):
            flag("RULE-AMBIGUOUS", reason or "RULE_AMBIGUOUS", field=name)
    elif not rules.trusted and reason:
        flag(_VERDICT_FLAG[rules.verdict], reason)
    if rules.values and rules.get("quadplex_allowed") is None:
        flag("USE-NOT-ENCODED", USE_NOT_ENCODED)
    if config is not None:
        for name in config.leans_on(_active_levers(rules)):
            if name in config.unknown:
                flag(fact_code(name), FACT_UNOBSERVED, fact=name, source="unobserved")
            elif name in config.assumed:
                flag(fact_code(name), FACT_ASSUMED, fact=name, source="assumed")
        for name in held_open(rules, config, lot):
            flag(fact_code(name), FACT_UNOBSERVED, fact=name, source="held")
    for name in sorted(unmeasured):
        flag(_MEASURED_FLAG.get(name) or fact_code(name), FACT_UNOBSERVED, fact=name, source="unmeasured")
    if lot.landlocked:
        flag("ACCESS-NO-FRONTAGE", NO_FRONTAGE)
    if lot.geometry is GeometryTier.irregular and not lot.geometry_lines_by:
        flag("GEOM-UNREADABLE", GEOMETRY_UNREADABLE, source=lot.geometry_why)
    if lot.geometry_lines_by:
        flag("GEOM-LINES-BY-RULE", LINES_BY_RULE, source=lot.geometry_lines_by)
    if access_strip_close:
        flag(
            "AREA-ACCESS-STRIP-UNSEEN",
            AREA_ACCESS_STRIP_UNSEEN,
            source=f"passes only by less than a {lot.access_strip_sqft:,.0f} sq ft access strip: "
            + ", ".join(access_strip_close),
        )
    if lot.street_unconfirmed:
        flag("ACCESS-STREET-UNCONFIRMED", STREET_UNCONFIRMED)
    if lot.road_right_assumed:
        flag(
            "ACCESS-ROAD-RIGHT-ASSUMED",
            ROAD_RIGHT_ASSUMED,
            source=(
                "the only street line is a private road over a neighbour's land or across the lot; "
                "the right to use it is assumed (Steph 2026-12-05, "
                "2026-12-05-private-road-right-assumed) and is for the title report to confirm; "
                "the road's surface is not known and not assumed paved: paving is for the title report "
                "and the site visit (Steph 2026-12-06, 2026-12-06-private-road-green-without-paving)"
            ),
        )
    if any(
        c.check == DRIVEWAY_NEAR_INTERSECTION_100FT and c.verdict is Verdict.fails
        for c in checks
    ):
        flag(
            "ACCESS-DRIVEWAY-SPACING",
            DRIVEWAY_NEAR_INTERSECTION_100FT,
            source="Durham 3.7.1.7: no apron placement keeps 100 ft from a street intersection",
        )
    spacing = _driveway_spacing_reason(rules, lot)
    if spacing == DRIVEWAY_SPACING_BLOCKED:
        flag("ACCESS-DRIVEWAY-SPACING", spacing, source=lot.driveway_spacing_why)
    elif spacing == DRIVEWAY_SPACING_UNREAD:
        flag("ACCESS-DRIVEWAY-SPACING-UNREAD", spacing, source=lot.driveway_spacing_why)
    if lot.owner_hold:
        flag("OWNER-HOUSING-AUTHORITY", HOUSING_AUTHORITY_LAND, source=lot.owner_hold)
    if lot.minor_access_only:
        flag(
            "ACCESS-MINOR-STREET-HOMES",
            MINOR_ACCESS_HOMES_UNCOUNTED,
            source="Gresham A5.501(F)1: no more than ten homes on a Minor Access Street; the homes are not counted",
        )
    if lot.limited_way:
        flag("ACCESS-LIMITED-WAY", STREET_LINE_LIMITED_WAY, source=lot.limited_way)
    if lot.strip_waived:
        flag("PARKING-STRIP-UNCONFIRMED", PARKING_STRIP_UNCONFIRMED, field=STRIP_FIELD)
    if lot.stalls_assigned:
        flag("PARKING-STALLS-ASSIGNED", PARKING_STALLS_ASSIGNED, source=PARKING_STALLS_ASSIGNED_RULING)
    if lot.strip_drawn:
        flag("PARKING-STRIP-DRAWN", PARKING_STRIP_DRAWN, field=STRIP_FIELD)
    if lot.rear_court_short:
        flag("PARKING-REAR-COURT-SHORT", REAR_COURT_SHORT)
    if lot.court_front_yard:
        flag("PARKING-COURT-FRONT-YARD", COURT_FRONT_YARD, source=COURT_FRONT_YARD_RULING)
    if lot.doors_far_from_vehicle:
        flag(
            "ACCESS-VEHICLE-TO-DOORS",
            VEHICLE_FAR_FROM_DOORS,
            source=_cite(rules, "vehicle_access_to_entrance_max_ft"),
        )
    if lot.alley_court_off_stretch:
        flag(
            "PARKING-ALLEY-COURT-OFF-STRETCH",
            ALLEY_COURT_OFF_STRETCH,
            source=ALLEY_COURT_OFF_STRETCH_RULING,
        )
    if lot.court_in_drive_throat:
        flag(
            "PARKING-COURT-IN-DRIVE-THROAT",
            COURT_IN_DRIVE_THROAT,
            source=COURT_IN_DRIVE_THROAT_RULING,
        )
    if lot.court_ground_unread:
        flag("PARKING-COURT-GROUND-UNREAD", COURT_GROUND_UNREAD)
    # The clear-vision areas (FOLLOWUPS 161): "check where the curb is" or
    # "read the city's rule" holds a green; Portland's driveway zone is a note.
    sight = {
        SIGHT_CORNER_CURB: "SIGHT-CORNER-CURB",
        SIGHT_CORNER_UNSETTLED: "SIGHT-CORNER-UNSETTLED",
        SIGHT_CORNER_ALLEY: "SIGHT-CORNER-ALLEY",
        SIGHT_CORNER_ENGINEER: "SIGHT-CORNER-ENGINEER",
    }
    if lot.sight_corner_doubt in sight:
        flag(
            sight[lot.sight_corner_doubt], lot.sight_corner_doubt,
            source=lot.sight_cite or SIGHT_RULINGS[lot.sight_corner_doubt],
        )
    if lot.sight_driveway_doubt:
        flag("SIGHT-DRIVEWAY", SIGHT_DRIVEWAY, source=lot.sight_cite or SIGHT_RULINGS[SIGHT_DRIVEWAY])
    if lot.sight_driveway_unread:
        flag("SIGHT-DRIVEWAY-UNREAD", SIGHT_DRIVEWAY_UNREAD, source=SIGHT_RULINGS[SIGHT_DRIVEWAY_UNREAD])
    if lot.sight_driveway_engineer:
        # Below the yellow line (Steph 2026-12-13): a flag, not a hold.
        flag(
            "SIGHT-DRIVEWAY-ENGINEER", SIGHT_DRIVEWAY_ENGINEER,
            source=lot.sight_cite or SIGHT_RULINGS[SIGHT_DRIVEWAY_ENGINEER],
        )
    if lot.sight_driveway_note:
        flag("SIGHT-DRIVEWAY-NOTE", SIGHT_DRIVEWAY_NOTE, source=SIGHT_RULINGS[SIGHT_DRIVEWAY_NOTE])
    if lot.sight_curb_recorded:
        flag("SIGHT-CURB-RECORDED", SIGHT_CURB_RECORDED, source=SIGHT_RULINGS[SIGHT_CURB_RECORDED])
    if lot.sight_corner_parking:
        flag(
            "SIGHT-CORNER-PARKING", SIGHT_CORNER_PARKING,
            source=lot.sight_cite or SIGHT_RULINGS[SIGHT_CORNER_PARKING],
        )
    if parking_setback_doubt:
        flag(
            "PARKING-SETBACK-DOUBT",
            PARKING_SETBACK_DOUBT,
            source=PARKING_SETBACK_DOUBT_RULING,
        )
    if "fit_across_ft" in unchecked:
        flag("FIT-COURT-WIDTH", COURT_WIDTH_UNMEASURED)
    if rules.values:
        for name in unchecked:
            field = CHECK_FIELD.get(name, name)
            if _unencoded(field, rules):
                flag("STD-NOT-ENCODED", STANDARD_NOT_ENCODED, field=field)
    for c in checks:
        if c.verdict is Verdict.tolerated and c.check != "fit_ft":
            span = (min(c.observed, c.threshold), max(c.observed, c.threshold))
            inch = lot_inch.short(c)
            flag(
                lot_inch.SHORT_FLAG if inch else "MEASURE-TOLERANCE",
                lot_inch.REASON if inch else "TOLERATED",
                check=c.check,
                bounds=span,
            )
    if tight:
        fit_check = next(c for c in checks if c.check == "fit_ft")
        flag(
            "FIT-TIGHT",
            "TIGHT_FIT",
            bounds=(fit_check.slack - fit_check.tolerance, fit_check.slack + fit_check.tolerance),
        )
    for name in optimistic:
        flag("CHECK-OPTIMISTIC", "OPTIMISTIC", check=name)
    if SOLAR_SHADE in warnings:
        flag("SOLAR-SHADE", SOLAR_SHADE)
    if lot.corner_read_as_bend:
        flag("CORNER-READ-AS-BEND", CORNER_READ_AS_BEND)
    if lot.curve_on_the_line is not None:
        angle, ceiling = lot.curve_on_the_line
        flag("CURVE-ON-THE-LINE", CURVE_ON_THE_LINE, bounds=(min(angle, ceiling), max(angle, ceiling)))
    if lot.through_front_guessed:
        flag("THROUGH-FRONT-GUESSED", THROUGH_FRONT_GUESSED)
    # Red on the hose alone measured from 10 ft out from the curb, and
    # clear measured from the curb (Steph 2026-10-05: "stricter", "with a
    # flag to check later"). The bind stands; the flag says one answer
    # from the fire marshal would lift it -- so only where the hose is the
    # one bind (a minimum density missed is a flag, never a bind).
    # The fire check stands on an engine on a wide main road, or on a state
    # highway across a wide right-of-way (Steph 2026-11-19: "wide main
    # road, I'm good with green"; "The fire chief makes the call, but I'd
    # say it's green"). The note says which and how far out, so the
    # answers that rest on those rulings can be found.
    fire_reach = fire_reach_ft(rules)
    if fire_reach is not None and lot.fire_route_tried and not lot.fire_road_unclear:
        on_wide = fire_on_wide_road(lot, fire_reach)
        route = lot.fire_route_wide_ft if on_wide else lot.fire_route_ft
        if route is not None and route <= fire_reach and (on_wide or lot.fire_on_state_road):
            code_reach = float(rules.get("fire_access_max_ft"))
            gap = lot.fire_wide_gap_ft
            flag(
                "FIRE-WIDE-ROAD",
                FIRE_WIDE_ROAD,
                bounds=(min(float(route), code_reach), max(float(route), code_reach)),
                source=(
                    "the engine stands on a "
                    + ("state highway" if lot.fire_on_state_road else "wide road")
                    + (f", its centre line {gap:.0f} ft from the lot line" if gap is not None else "")
                    + f"; hose route {route:.0f} ft"
                ),
            )
    fire_code = rules.get("fire_access_max_ft")
    for c in checks:
        if c.check == "fire_access_ft" and fire_code is not None and c.observed > float(fire_code):
            code = float(fire_code)
            flag(
                "FIRE-HOSE-VALIDATE",
                FIRE_HOSE_VALIDATE,
                bounds=(code, float(c.observed)),
                source=(
                    f"hose route {c.observed:.1f} ft against the code's {code:g} ft (OFC 503.1.1)"
                    f" and the {FIRE_HOSE_ALLOWANCE_FT:g} ft allowed for the cautious hose start"
                    f" (Steph 2026-11-21): {'inside' if c.verdict is Verdict.passes else 'past'} it"
                ),
            )
    # A lot held YELLOW for another fire reason -- the long dead end, the
    # narrow street, the road not told from a freeway -- made no fire check,
    # and its routes past 150 ft are as much to validate (FOLLOWUPS 215 F6).
    # The note names the held reading's route and the code reading's; it
    # never moves the colour.
    held = {
        FIRE_DEAD_END: lot.fire_route_freed_ft,
        FIRE_NARROW_STREET: lot.fire_route_row_ft,
        FIRE_GRAVEL_STREET: lot.fire_route_gravel_ft,
        FIRE_ROAD_UNCLEAR: lot.fire_route_unclear_ft
        if lot.fire_route_unclear_ft is not None
        else lot.fire_route_ft,
        FIRE_WIDENED_STREET: lot.fire_route_widened_ft,
    }
    why = next((k for k in held if k in unmeasured), None)
    if fire_code is not None and why is not None:
        code = float(fire_code)
        on_held, on_code = held[why], lot.fire_route_ft
        longest = max((v for v in (on_held, on_code) if v is not None), default=None)
        if longest is not None and longest > code:
            words = {
                FIRE_DEAD_END: "the long dead end driven",
                FIRE_NARROW_STREET: "the narrow street driven",
                FIRE_GRAVEL_STREET: "the street on record as gravel driven",
                FIRE_ROAD_UNCLEAR: "the engine on the road not told from a freeway",
                FIRE_WIDENED_STREET: "the truck on the widened street",
            }[why]
            parts = []
            if on_held is not None and on_held != on_code:
                parts.append(f"hose route {on_held:.1f} ft with {words} (held YELLOW)")
            if on_code is not None:
                parts.append(f"{on_code:.1f} ft on the code's reading")
            flag(
                "FIRE-HOSE-VALIDATE",
                FIRE_HOSE_VALIDATE,
                bounds=(code, float(longest)),
                source=(
                    "; ".join(parts)
                    + f", against the code's {code:g} ft (OFC 503.1.1) and the"
                    f" {FIRE_HOSE_ALLOWANCE_FT:g} ft allowed for the cautious hose start"
                    " (Steph 2026-11-21)"
                ),
            )
    curb_route = lot.fire_route_curb_ft
    walls = [
        c for c in checks
        if c.verdict is Verdict.fails and not _soft_floor(c.check, rules, min_far_no_room)
    ]
    if curb_route is not None and use_path is None and [c.check for c in walls] == ["fire_access_ft"]:
        (c,) = walls
        if curb_route <= c.threshold:
            flag("FIRE-HOSE-START", FIRE_HOSE_START, bounds=(min(curb_route, c.observed), c.observed))
    # A minimum density missed is a flag, never a bind (Steph 2026-10-02:
    # "Make it a flag for sure ... It would just be a low risk flag").
    for c in checks:
        if (
            c.check in MIN_DENSITY_CHECKS
            and c.verdict is Verdict.fails
            and _soft_floor(c.check, rules, min_far_no_room)
        ):
            span = (min(c.observed, c.threshold), max(c.observed, c.threshold))
            if use_density(rules):
                # The use itself depends on the density (FOLLOWUPS 203).
                flag(
                    "DENSITY-USE",
                    CLOSER_LOOK_USE_DENSITY,
                    bounds=span,
                    source=_cite(rules, "min_density_conditions_use"),
                )
            else:
                flag("DENSITY-MIN", CLOSER_LOOK_MIN_DENSITY, bounds=span, source=c.check)
        if c.check == "min_far" and c.verdict is Verdict.fails and not min_far_no_room:
            span = (min(c.observed, c.threshold), max(c.observed, c.threshold))
            flag("FAR-MIN", CLOSER_LOOK_MIN_FAR, bounds=span, source=_cite(rules, "min_far"))
    if _slope_closer(lot):
        ruling = slope_rules()
        flag(
            "SLOPE-GRADE",
            CLOSER_LOOK_SLOPE,
            bounds=(ruling.grade_green_max_pct, float(lot.site_grade_pct or 0.0)),
            source=lot.site_grade_source or "",
        )
    for key in lot.resource_permits:
        flag("RESOURCE-PERMIT", CLOSER_LOOK_RESOURCE, fact=key, source="mapped")
    if lot.steep_unconfirmed:
        flag("SLOPE-STEEP-COARSE", CLOSER_LOOK_STEEP_COARSE, source=lot.steep_source or "")
    if (cross := _drive_cross_over(rules, lot)) is not None:
        flag("DRIVE-CROSS-SLOPE", DRIVE_CROSS_SLOPE, bounds=cross,
             source=STATE_1M if lot.site_grade_source == STATE_1M else ONE_M)
    if lot.entrance_side_fit is not None:
        # The street-facing miss, reported honestly: the fit the code's
        # entrance standard allows, against what it needed (Steph 2026-11-10);
        # or, with a front door on the street end, the text that takes it.
        observed, threshold = lot.entrance_side_fit
        end = _end_door(rules, lot, design)
        if end.place is not None:
            flag(
                "END-DOOR",
                END_DOOR,
                source=end_doors.words(end.place),
            )
        else:
            flag(
                "ENTRANCE-SIDE-DOOR",
                CLOSER_LOOK_ENTRANCE_SIDE,
                bounds=(min(observed, threshold), max(observed, threshold)),
                source=f"{end.why} -- {_cite(rules, 'entrance_faces_street')}",
            )
    if review is not None:
        # ORS 197A.400 reaching the lot turns the review's yellow into a
        # record below the yellow line (Steph 2026-10-15).
        code, by = ("CLEAR-OBJECTIVE", CLEAR_OBJECTIVE) if reach else ("REVIEW-CONDITIONS", CLOSER_LOOK_REVIEW_CONDITIONS)
        flag(code, by, fact=review, source=_cite(rules, REVIEW_FIELDS[review]))
    if cleared_use is not None:
        flag("CLEAR-OBJECTIVE", CLEAR_OBJECTIVE, fact=cleared_use[0], source=cleared_use[1])
    if (area := area_review(config, lot)) is not None:
        code, by = ("CLEAR-OBJECTIVE", CLEAR_OBJECTIVE) if reach else ("REVIEW-CONDITIONS", CLOSER_LOOK_REVIEW_CONDITIONS)
        flag(code, by, fact=area, source=AREA_REVIEWS[area])
    if config is not None:
        for name, (code, by) in sorted(AREA_FLAGS.items()):
            # A lot the area's line cuts carries the record too: it is below
            # the yellow line, so it costs the lot nothing (FOLLOWUPS 188).
            if name in config.conditions or name in lot.drawn_cut:
                flag(code, by, fact=name, source="drawn")
    for name, (code, by) in sorted(LEVER_FLAGS.items()):
        if name in rules.levers:
            flag(code, by, fact=name, source="drawn")
    zone_flag = ZONE_FLAGS.get((rules.jurisdiction, rules.zone))
    if zone_flag is not None and lot.lot_sqft >= zone_flag[2]:
        flag(zone_flag[0], zone_flag[1], fact=rules.zone, source=zone_flag[3])
    if (grids := street_features.grids(rules.jurisdiction, rules.zone)) is not None:
        flag("WINDOW-GRIDS", WINDOW_GRIDS, source=f"{grids.section} wants {grids.wants} design features -- {grids.asks}")
    elements = roof_elements_owed(rules, design)
    if elements is not None:
        flag(
            "ROOF-ELEMENTS",
            CLOSER_LOOK_ROOF_ELEMENTS,
            bounds=(0.0, float(elements)),
            source=_cite(rules, "roof_design_elements_min"),
        )
    commercial = ground_floor_commercial_owed(rules)
    if commercial is not None:
        # The pod's ground floor is all homes (FOLLOWUPS 203).
        flag(
            "GROUND-FLOOR-USE",
            CLOSER_LOOK_GROUND_FLOOR_USE,
            bounds=(0.0, commercial),
            source=_cite(rules, "ground_floor_commercial_min_pct"),
        )
    if roof_book_unread(rules, design):
        flag(
            "ROOF-STYLE-BOOK-UNREAD",
            CLOSER_LOOK_ROOF_BOOK,
            source=_cite(rules, "roof_style_book_unread"),
        )
    cornice = cornice_owed(rules, design)
    if cornice is not None:
        flag(
            "ROOF-CORNICE",
            CLOSER_LOOK_ROOF_CORNICE,
            bounds=(0.0, cornice),
            source=_cite(rules, "flat_roof_cornice_min_in"),
        )
    if parapet_owed(rules, design):
        # A parapet the code prints no height for (2026-12-12 coordinator
        # calls, by analogy with 2026-12-09-beaverton-parapet-yellow).
        flag(
            "ROOF-PARAPET",
            CLOSER_LOOK_ROOF_CORNICE,
            source=_cite(rules, "flat_roof_parapet_required"),
        )
    floor_unshown = height_floor_unshown(rules, design)
    if floor_unshown is not None:
        flag(
            "HEIGHT-AS-MEASURED",
            CLOSER_LOOK_HEIGHT_AS_MEASURED,
            bounds=(float(design.structure_height_ft or 0.0), floor_unshown),
            source=_cite(rules, "min_building_height_ft"),
        )
    if roof_garden_owed(rules, design) is not None:
        flag(
            "ROOF-GARDEN",
            CLOSER_LOOK_ROOF_GARDEN,
            source=_cite(rules, "flat_roof_outdoor_use_max_stories"),
        )
    if alley_read_as_street(rules):
        flag(
            "ALLEY-AS-STREET",
            CLOSER_LOOK_ALLEY_STREET,
            source=_cite(rules, "alley_read_as_street"),
        )
    if rules.get("alley_driveway_intersection_min_ft") is not None:
        flag(
            "ALLEY-DRIVEWAY-INTERSECTION",
            CLOSER_LOOK_ALLEY_DRIVEWAY,
            source=_cite(rules, "alley_driveway_intersection_min_ft"),
        )
    if rules.get("townhouse_density_plan_unread") is True:
        flag(
            "PLAN-DENSITY-UNREAD",
            CLOSER_LOOK_PLAN_DENSITY,
            source=_cite(rules, "townhouse_density_plan_unread"),
        )
    if rules.get("planned_development_required") is True:
        flag(
            "PLANNED-DEVELOPMENT-REQUIRED",
            CLOSER_LOOK_PLANNED_DEVELOPMENT,
            source=_cite(rules, "planned_development_required"),
        )
    if rules.get("open_space_set_aside_overridden") is True:
        flag(
            "OPEN-SPACE-SET-ASIDE",
            OPEN_SPACE_SET_ASIDE,
            source=_cite(rules, "open_space_set_aside_overridden"),
        )
    if front_yard_averaging(rules):
        flag(
            "FRONT-YARD-AVERAGING",
            FRONT_YARD_AVERAGING,
            source=_cite(rules, "front_yard_averaging"),
        )
    if _has_street_lines(lot) and (gap := neighbour_driveway_gap(rules)) is not None:
        flag("NEIGHBOUR-DRIVEWAY-GAP", NEIGHBOUR_DRIVEWAY_GAP, source=gap.source)
    missing = approaches_missing(rules, design)
    if missing:
        flag(
            "DRIVEWAY-SECOND-APPROACH",
            CLOSER_LOOK_SECOND_APPROACH,
            bounds=(PLAN_APPROACHES, PLAN_APPROACHES + missing),
            source=_cite(rules, "driveway_units_per_approach"),
        )
    asked = approaches_overridden(rules, design)
    if asked:
        flag(
            "DRIVEWAY-STATE-OVERRIDE",
            "DRIVEWAY_STATE_OVERRIDE",
            bounds=(PLAN_APPROACHES, asked),
            source=_cite(rules, "driveway_units_per_approach"),
        )
    # Fitted clear of an easement assumed along every street line (Steph
    # 2026-10-01): a plat showing a wider one, or one on a side or rear
    # line, would move the building. A record, below the yellow line.
    if lot.easement_street_ft is not None:
        ft = float(lot.easement_street_ft)
        flag("UTILITY-EASEMENT-ASSUMED", "UTILITY_EASEMENT_ASSUMED", bounds=(ft, ft))
    # Parking reached from an alley the code accepts only once it is
    # improved (Washington County CDC 430-84, citing 409-3.3 A): the
    # alley's width is measured, its paving is not. A record, below the
    # yellow line (coordinator 2026-11-08, FOLLOWUPS 105).
    if rules.get("alley_improved_required") is True and alley_fed(rules, lot.alley):
        flag("ALLEY-IMPROVEMENT-UNCONFIRMED", "ALLEY_IMPROVEMENT_UNCONFIRMED")

    binds: list[Bind] = []
    if rules.trusted:
        paths = {o.check: o for o in outcomes}
        for c in checks:
            if c.verdict is not Verdict.fails or _soft_floor(c.check, rules, min_far_no_room):
                continue
            # A Durham apron miss is a flag, not a bind: YELLOW, never RED on
            # this ground alone (2026-11-09-busy-road-driveway-spacing-yellow).
            if c.check == DRIVEWAY_NEAR_INTERSECTION_100FT:
                continue
            o = paths.get(c.check)
            binds.append(
                Bind(
                    c.check,
                    c.observed,
                    c.threshold,
                    c.shortfall,
                    source=SLOPE_RULING
                    if c.check in (STEEP_GROUND, SITE_GRADE_CHECK)
                    else _cite(rules, CHECK_FIELD.get(c.check)),
                    relief=o.condition if o is not None else None,
                    relief_tier=o.tier.value if o is not None else None,
                    relief_confirmed=bool(o is not None and o.confirmed),
                )
            )
        if use_path is not None:
            binds.append(
                Bind(
                    "use",
                    None,
                    None,
                    None,
                    source=_cite(rules, "quadplex_allowed"),
                    relief=use_path.condition,
                    relief_tier=use_path.tier.value,
                    relief_confirmed=use_path.confirmed,
                )
            )
    # Mapped open space the lot touches binds whatever the zone's standards
    # are worth: the ruling is Steph's, not the zone's, and no path round it
    # is taken.
    for key in lot.open_space:
        binds.append(Bind(OPEN_SPACE_CHECK, None, None, None, source=_open_space_source(key)))
    return _flagged(rules, design, raised), tuple(binds)


def _open_space_source(key: str) -> str:
    """Where the RED on mapped open space comes from: the ruling's id."""
    from flats.rules.resource_overlays import AREAS

    ruling = getattr(AREAS.get(key), "red_ruling", "")
    return f"Steph's ruling {ruling} (flats/config/rulings.yaml)" if ruling else ""


@dataclass(frozen=True, slots=True)
class BindingHistogram:
    """How often each constraint was the tightest one — the rule-cost ledger."""

    counts: dict[str, int] = _dc_field(default_factory=dict)

    def ranked(self) -> list[tuple[str, int]]:
        return sorted(self.counts.items(), key=lambda kv: (-kv[1], kv[0]))


def histogram(results: Sequence[Screening]) -> BindingHistogram:
    """Count the head constraint across a run.

    The point is not the total. It is seeing that one setback line costs eight
    thousand lots, which turns an encoded number into an argument worth having
    with a planning department.
    """
    counts: dict[str, int] = {}
    for r in results:
        if r.dominant is not None:
            counts[r.dominant] = counts.get(r.dominant, 0) + 1
    return BindingHistogram(counts)


def backlog(results: Sequence[Screening]) -> dict[str, int]:
    """Reason codes across a run, most common first — the encoding work queue.

    Counted from ``reasons`` rather than from the UNKNOWN colour on purpose. A
    lot can be YELLOW on a definite miss and still be missing an encoded
    parking standard, and that gap is just as much work as one holding a lot in
    UNKNOWN. Counting colours would hide it.
    """
    counts: dict[str, int] = {}
    for r in results:
        for reason in r.reasons:
            counts[reason] = counts.get(reason, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


__all__ = [
    "SIGHT_CORNER_CURB",
    "SIGHT_CORNER_UNSETTLED",
    "SIGHT_DRIVEWAY",
    "SIGHT_DRIVEWAY_UNREAD",
    "SIGHT_DRIVEWAY_NOTE",
    "SIGHT_CURB_RECORDED",
    "SIGHT_DRIVEWAY_ENGINEER",
    "SIGHT_CORNER_ALLEY",
    "SIGHT_CORNER_PARKING",
    "SIGHT_CORNER_ENGINEER",
    "ALLEY_COURT_OFF_STRETCH",
    "ALLEY_COURT_OFF_STRETCH_RULING",
    "COURT_IN_DRIVE_THROAT",
    "COURT_IN_DRIVE_THROAT_RULING",
    "COURT_GROUND_UNREAD",
    "CORNER_READ_AS_BEND",
    "COURT_FRONT_YARD",
    "COURT_FRONT_YARD_RULING",
    "VEHICLE_FAR_FROM_DOORS",
    "CLOSER_LOOK_ALLEY_DRIVEWAY",
    "CLOSER_LOOK_PLAN_DENSITY",
    "CURVE_ON_THE_LINE",
    "THROUGH_FRONT_GUESSED",
    "CLOSER_LOOK_MIN_DENSITY",
    "CLOSER_LOOK_MIN_FAR",
    "CLOSER_LOOK_USE_DENSITY",
    "CLOSER_LOOK_GROUND_FLOOR_USE",
    "USE_DENSITY_MISS_IS_WALL",
    "CLOSER_LOOK_RESOURCE",
    "CLOSER_LOOK_SPLIT_ZONE",
    "CLOSER_LOOK_DISTRICT_EDGE",
    "CLOSER_LOOK_PLAN_OFF_LOT",
    "CLOSER_LOOK_PLAN_ON_CARVE",
    "CLOSER_LOOK_PLAN_UNDRAWN",
    "CLOSER_LOOK_CORNER_RADIUS",
    "CLOSER_LOOK_LEVEE_REVIEW",
    "CLOSER_LOOK_POCKET_CITY_CODE",
    "CLOSER_LOOK_LOT_LINE_BUFFER",
    "CLOSER_LOOK_ALLEY_CENTRELINE",
    "CLOSER_LOOK_ENTRANCE_WALKWAY",
    "CLOSER_LOOK_STREET_THROUGH_LOT",
    "CLOSER_LOOK_ROW_WIDTH_UNREAD",
    "CLOSER_LOOK_ROW_WIDTH_RANGE",
    "CLOSER_LOOK_PARALLEL_UNREAD",
    "PARALLEL_COURT_READ",
    "EDGE_SAG_READ",
    "DEDICATION_JOG_READ",
    "CLOSER_LOOK_DRIVE_TOUCH",
    "CLOSER_LOOK_COURT_END",
    "CLOSER_LOOK_COURT_MOUTH",
    "CLOSER_LOOK_REAR_YARD_SHARE",
    "CLOSER_LOOK_ALLEY_APRON",
    "CLOSER_LOOK_WINDOWS_LINE",
    "CLOSER_LOOK_FRONT_WALK",
    "FRONT_WALK_IN_DRIVE",
    "CLOSER_LOOK_FRONTAGE_LANE",
    "CLOSER_LOOK_DRIVE_NO_STREET",
    "CLOSER_LOOK_DRIVE_UNDRAWN",
    "CLOSER_LOOK_DRIVE_BEND",
    "DRIVE_BENDS",
    "CLOSER_LOOK_DRIVE_ANGLE",
    "CLOSER_LOOK_PLAN_ON_STEEP",
    "CLOSER_LOOK_STREET_CLIMB",
    "STREET_CLIMB_CHECK",
    "STREET_CLIMB_NOTED",
    "GROUND_CLOSE_NOTED",
    "PARKING_GRADE_NOTED",
    "CLOSER_LOOK_PARKING_GRADE",
    "POWER_OVER_PAVING_NOTED",
    "RECORDED_EASEMENT_NOTED",
    "PIPE_MAP_NOT_HELD",
    "DRIVE_IN_SIDE_YARD",
    "CLOSER_LOOK_L_COURT_UNDRAWN",
    "CLOSER_LOOK_DRIVEWAY_SIDEWALK",
    "CLOSER_LOOK_DRIVEWAY_LOT_LINE",
    "CLOSER_LOOK_ALLEY_STREET",
    "CLOSER_LOOK_SINGLE_HOUSE_SETBACKS",
    "FRONT_YARD_AVERAGING",
    "OPEN_SPACE_SET_ASIDE",
    "CLOSER_LOOK_PLANNED_DEVELOPMENT",
    "NEIGHBOUR_DRIVEWAY_GAP",
    "SETBACK_DOUBT_FIELDS",
    "setback_doubts",
    "front_yard_averaging",
    "neighbour_driveway_gap",
    "DRIVEWAY_LOT_LINE",
    "PDX_PLAN_VEHICLE_AREA",
    "DRIVE_NO_STREET_CHECK",
    "DRIVE_STRIP_CHECK",
    "CLOSER_LOOK_DRIVE_STRIP",
    "DRIVE_STRIP_TIGHT",
    "CORNER_TIE_PLANNER",
    "FRONT_PORCH",
    "FRONT_PORCH_DRAWN",
    "FRONT_PORCH_AREA",
    "POD_PORCH_SQFT",
    "FRONT_PORCH_DEPTH",
    "POD_PORCH_DEPTH_FT",
    "FRONT_PORCH_TRANSIT",
    "FRONT_PORCH_STREET",
    "CLOSER_LOOK_SECOND_APPROACH",
    "CLOSER_LOOK_ROOF_CORNICE",
    "CLOSER_LOOK_HEIGHT_AS_MEASURED",
    "CLOSER_LOOK_ROOF_GARDEN",
    "CLOSER_LOOK_STEEP_COARSE",
    "CLOSER_LOOK_ENTRANCE_SIDE",
    "END_DOOR",
    "WINDOW_GRIDS",
    "CLOSER_LOOK_ROOF_BOOK",
    "CLOSER_LOOK_ROOF_ELEMENTS",
    "CLOSER_LOOK_REVIEW_CONDITIONS",
    "GEOMETRY_UNREADABLE",
    "LINES_BY_RULE",
    "AREA_ACCESS_STRIP_UNSEEN",
    "MIN_DENSITY_CHECKS",
    "SOFT_FLOOR_CHECKS",
    "NO_FRONTAGE",
    "OPTIMISTIC_CHECKS",
    "PARKING_STRIP_UNCONFIRMED",
    "PARKING_STALLS_ASSIGNED",
    "PARKING_STALLS_ASSIGNED_RULING",
    "PARKING_STRIP_DRAWN",
    "PARKING_SETBACK_DOUBT",
    "PARKING_SETBACK_DOUBT_RULING",
    "REAR_COURT_SHORT",
    "RELIEF_UNCONFIRMED",
    "STANDARD_NOT_ENCODED",
    "STREET_RANK_UNKNOWN",
    "THROUGH_ACCESS_BACK_STREET",
    "STREET_UNCONFIRMED",
    "ROAD_RIGHT_ASSUMED",
    "DRIVEWAY_SPACING_BLOCKED",
    "DRIVEWAY_SPACING_UNREAD",
    "STATE_HIGHWAY_DRIVEWAY",
    "DRIVE_BUSIER_STREET",
    "DRIVE_ON_OTHERS_GROUND",
    "HOUSING_AUTHORITY_LAND",
    "MINOR_ACCESS_HOMES_UNCOUNTED",
    "STREET_LINE_LIMITED_WAY",
    "STRIP_FIELD",
    "USE_NOT_ENCODED",
    "USE_PROHIBITED",
    "MAPPED_OPEN_SPACE",
    "OPEN_SPACE_CHECK",
    "BindingHistogram",
    "LotFacts",
    "ReliefPolicy",
    "RuleVerdict",
    "Screening",
    "Tier",
    "Triage",
    "backlog",
    "histogram",
    "screen",
    "review_with_conditions",
]
