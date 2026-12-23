"""The county map as quadfit measured it, read into the screen's inputs.

:func:`flats.score.screen.screen` had no production caller until 2026-09-17.
The gap was never code: ``flats.lots``, ``flats.runs`` and
``flats.lot_results`` were all empty, because the acquire / normalize /
assign ingest in ``flats/config/pipeline.yaml`` names its sources and
nothing downloads them. Asked which way to fill it, Steph ruled: *"bridge
from the county map for now, but we will need an authoritative offline
source."* This module is the bridge. The offline source is FOLLOWUPS item 2
and replaces this module when it is built; nothing here should be read as
the product's data layer.

**What it reads.** quadfit's stage files, where s4 and s5o leave them
(``data/quadfit/``): the lot's area, frontage, width and depth; its edges
with their classes and the clustered street directions; whether its front
is on a cul-de-sac bulb; the carved buildable envelope; the FEMA flood
columns; the sanitary-main distance and the Clackamas district flag. The
same files :mod:`flats.geom.alley` and :mod:`flats.geom.culdesac` already
read one fact each from. quadfit's own verdict (``lots_results.csv``) is
read only by :func:`compare`, to sit beside FLATS's, never to inform it.

**What it hands the screen.** One :class:`~flats.score.screen.LotFacts`
per lot; the site facts quadfit measured *with the registry's meaning* --
see :func:`observed_facts`, which names each one and refuses the rest; a
:class:`~flats.rules.resolver.ZoneResolution` from the corpus under
:func:`~flats.score.configure.configure`; and a
:class:`~flats.fit.rectangle.Fit` searched by :func:`~flats.score.screen.fit_for`
at the width the zone's parking asks. The envelope is FLATS's own
(:func:`envelope_for`): the taxlot cut at the setbacks the corpus resolved
for that lot and design -- the variant a commercial neighbour, an alley or
a corner fired -- less the ground s5o's carve overlays took. quadfit's
carved envelope is used only where FLATS cannot cut one (no taxlot, no
street, a yard with no number), and each row says which
(``envelope_source``). A lot with a rear line on the alley and another off
it is cut with both rear numbers, the alley's on the one and the ordinary
on the other (:func:`rear_off_alley`).

**What the verdict is today.** Every value in the corpus is ``draft`` --
no ``flats/config/verifications.jsonl`` exists -- so the screen answers
UNKNOWN / ``RULE_UNVERIFIED`` on every lot whose zone it holds. That is the
Phase 0 exit state the plan asked for ("everything in REVIEW pending
verification"), and it is reported as the verdict. Beside it,
:attr:`Screened.signed` is the same checks with the one ``unverified``
reason lifted and nothing else changed: what the lot would be once the
numbers are signed. Its colour is the ``if_signed`` column of every output
and the one the comparison against quadfit reads, because a table of
289,845 UNKNOWNs measures nothing.

**What it does not see.** Slope, held on the registry's assumption
(``steep_slope`` False) although quadfit carries a DEM percentile and
Gresham's hillside overlay: the condition is "steep enough to trigger a
hillside overlay", a per-city threshold nothing here holds, and the
assumption is named on every lot where a standard turns on it. Flag lots
the same way. The lots quadfit excluded before it fit anything (condos,
stacked parcels, non-residential zones) are screened here like any other;
the comparison shows them as quadfit RED against whatever FLATS found.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import functools
import io
import itertools
import json
import math
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flats.designs.model import Design, Orientation, Plat, StairRoom
from flats.encode.port_quadfit import COUNTY, layer_id_for
from flats.fit import building_line, easement, finer, kept_plan, turning_circle
from flats.fit.angles import DEFAULT_STEP_DEG, angles_for, normalize
from flats.fit.draw import (
    COURT_BETWEEN_TOL_FT,
    COURT_BUILDING_LINE_SLIVER_FT,
    AlleyStretch,
    StairLot,
    court_end_opening_ft,
    court_on_stretch,
    draw,
    stretch_window,
)
from flats.fit.frontage import (
    _runs,
    _streets_of_run,
    building_runs_bounded,
    drive_street_crossed,
    parking_share_bounded,
    side_street_takes_drive,
    street_chains,
    street_lines_to_curve_ft,
    street_runs_bounded,
    two_straight_streets,
    with_strips,
)
from flats.fit.outdoor import largest_square, open_ground
from flats.fit.raster import GRID_FT
from flats.fit.rectangle import Fit, Fitter, only_orientation
from flats.fit.searches import Searches
from flats.fit.slope import ONE_M, TEN_M, load_rules as slope_rules
from flats.geom.alley import (
    ALLEY_CLASS,
    ALLEY_FACTS,
    S4_LOTS,
    alley_lines,
    cover_stretches,
    decode_cover,
    RUN_PROBE_FT,
    observed_alley,
    rear_cover_runs,
    registry_alley,
    side_alley_along,
    usable_run_ft,
    whole,
)
from flats.geom.bearing import true_north_deg
from flats.geom.corridor import (
    CORRIDOR_FACTS,
    FRONT_REACH_FT,
    STREET_CLASS,
    Corridor,
    observed_corridors,
    off_corridor_lines,
    on_line_maps,
)
from flats.geom.corridor import load_maps as load_corridor_maps
from flats.geom.corner import (
    CORNER_MIN_DEG,
    DRIVE_READ,
    ENTRANCE as CORNER_ENTRANCE,
    THROUGH_MIN_FT,
    WORSE as CORNER_WORSE,
    _split_ends,
    code_fronts,
    corner_rear_plans,
    entrance_doors,
    front_bearings as corner_fronts,
    front_doubt,
    is_corner,
    line_length,
    name_front,
    quieter_end_lines,
    through_back_access,
    through_drive_held,
    through_guessed,
    through_lot,
    through_plans,
    two_streets,
)
from flats.geom import any_front_width, corner_radius, dedication, front_line, row_width
from flats.geom import private_street, shared_court
from flats.geom import springwater
from flats.geom import pdx_plan_parking
from flats.geom import pdx_plan_rules
from flats.geom.culdesac import CUL_DE_SAC_FACTS, observed_cul_de_sac
from flats.geom.drawn import (
    edge_piece,
    load_area,
    load_edged_area,
    observed_drawn,
    observed_within,
    reaches_past_edge,
    touches_area,
)
from flats.geom.edges import (
    BEARING_CLUSTER_TOL_DEG,
    Edge,
    EdgeClass,
    LotEdges,
    Tier,
    bearing_deg,
    bearing_delta,
)
from flats.geom.envelope import Setbacks, side_lines
from flats.geom.frontage_curve import BAND_DEG, angle_of, is_unbroken, makes_corner
from flats.geom.neighbour import (
    NEIGHBOUR_FACTS,
    Line as NeighbourLine,
    lines_from_quadfit,
    observed_neighbours,
    street_line_zones,
    street_lines_clear,
)
from flats.geom.park import PARK_FACTS, observed_parks
from flats.geom import assigned_stalls, historic_lists
from flats.geom import lot_line_buffer
from flats.geom import others_way
from flats.geom import plan_clearances
from flats.geom import pdx_overlays as pdx
from flats.geom import split_zone as split_zones
from flats.geom.sidewalk import (
    depth_for,
    easement_depth_ft,
    easement_shifted,
    load_streets,
    observed_sidewalk_easement,
)
from flats.geom.active_frontage import FACTS as ACTIVE_FRONTAGE_FACTS, observed_active_frontage
from flats.geom.active_use import FACTS as ACTIVE_USE_FACTS, observed_active_use
from flats.geom.first_floor_uses import CONDITION as FIRST_FLOOR_FACT, observed_first_floor_uses
from flats.geom.street_types import CONDITION as STREET_TYPE_FACT, observed_street_types
from flats.geom.street_typology import observed_typology
from flats.geom import street_names
from flats.geom import major_transit, transit_streets
from flats.geom.street_class import (
    LOCAL_STREET,
    forget_maps,
    load_class_maps,
    access_record,
    access_settled,
    measured_access,
    observed_local_street,
    street_ranks,
    through_ranks,
    unknown_access,
)
from flats.geom.named_street import (
    AVENUE_FACT,
    NAMED_STREET_FACT,
    avenue_column,
    beyond_reach_column,
    named_street_column,
    observed_avenue,
    observed_named_street,
)
from flats.geom.one_street import one_street_column
from flats.geom.roll import NO_DWELLING_FACT, no_existing_dwelling, owner_hold
from flats.geom.roll import load_rules as load_roll_rules
from flats.geom.minor_access import dead_end_only_column, ends_long_column
from flats.geom.street_end import STREET_END_FACT, observed_street_end, street_end_column
from flats.geom.stub_end import ROW_KEY as STUB_ENDS_KEY
from flats.geom.stub_end import (
    STREET_END_FRONTAGE_FACT,
    decode_rays,
    observed_street_end_frontage,
    street_lines_off_end_ft,
    stub_end_column,
)
from flats.geom.stub_street import ROW_KEY as STUB_STREETS_KEY
from flats.geom.stub_street import observed_stub_street, stub_street_column
from flats.geom.durham_apron import (
    DURHAM_APRON_MIN_CLEARANCE_FT,
    load_street_network,
    maximum_clearance_ft,
)
from flats.geom import access_setback, access_strip, corner_rank, driveway_lot_line, driveway_spacing
from flats.geom.flag_lot import observed_flag_lot, shape_record
from flats.geom import sewer
from flats.ingest import foundation_cap
from flats.foundation import settings as foundation_settings
from flats.rules import step_projections
from flats.ingest.flatter import (
    DRIVE_TOL_FT,
    _angles as _flatter_angles,
    _drive_clear,
    _lane_in_from_street,
    _no_worse,
    first_spot,
    flatter_checked,
)
from flats.ingest import (
    all_holds,
    cap_layouts,
    court_spot,
    door_spot,
    drive_elsewhere,
    each_reading,
    front_max_place,
    held_plan,
    hose_yard,
    load_rows,
    passing_plan,
    pdx_behind,
    porch,
    side_drive,
    stair_slide,
    state_highway,
    stream_corridor,
    stream_setback,
    strip_lines,
    washington_streams,
)
from flats.ingest.finished_forms import APARTMENT, LAND_DIVISION, TOWNHOMES, works_as
from flats.ingest.finished_forms import finished as forms_finished
from flats.ingest.normalize import zone_for
from flats.ingest.shared_court import with_ruled_out
from flats.ingest.turned import turned_checked
from flats.ingest.wall_openings import stood_elsewhere, wall_opening_gap, wall_openings_checked
from flats.rules.conditions import (
    ACROSS_STREET_CONDITIONS,
    CONDITIONS,
    LAND_DIVISION_FOLDS,
    fold_land_division,
)
from flats.rules.fields import BEARING_FIELDS
from flats.rules.definitions import Abuts, Definition, Side, decide
from flats.rules.model import POCKET_ZONE_FROM_MAP, TRANSIT_MEASURES, Layer
from flats.rules.net_area import MEASURED as NET_MEASURED, SLOPES as NET_SLOPES, measured_deductions
from flats.rules.resolver import RuleSet, Verdict as RuleVerdict, ZoneResolution
from flats.rules.resource_overlays import (
    COLUMNS as PERMIT_COLUMNS,
    CROSSING_BY_KEY,
    CROSSING_COLUMNS,
    RED_COLUMNS as RED_PERMIT_COLUMNS,
    TRACED,
    crossings_on,
    permits_on,
)
from flats.score.configure import Configuration, configure
from flats.score import cites as reason_cites
from flats.score import flags as flag_plan
from flats.score.parallel_court import MAX_STALLS as PARALLEL_MAX_STALLS
from flats.score.parallel_court import PARALLEL_FIELDS, ParallelRules, parallel_design
from flats.score.parallel_court import unread as parallel_unread
from flats.score.two_rows import TwoShape, two_row_design
from flats.fit.parallel import is_parallel
from flats.score import margins as margin_record
from flats.score import screen as screen_mod
from flats.score.relief import ReliefPolicy
from flats.score.room import Room, room_for
from flats.score.paper import (
    ENTRANCE_TURN_DEG,
    _number,
    _backout_shortfall,
    backs_out_within_share,
    _row_ft,
    alley_fed,
    court_across,
    court_depth,
    door_limit,
    door_rule,
    door_turned,
    doors_to_the_side,
    drive_at_street,
    drive_width,
    entrance_unsettled,
    faces_the_street,
    front_lot_line_rule,
    front_lot_line_through_rule,
    front_min_depth_ft,
    kept_rear_yard_ft,
    larger_side_yard_ft,
    narrow_lane_rules,
    lot_line_buffer_doubt_ft,
    lot_line_buffer_ft,
    side_column,
    side_column_across,
    side_yard_mode,
    side_yard_stated_mode,
    side_court,
    side_yard_court_overlap_ft,
    side_yard_lane_overlap_ft,
    strip_reaches_lane,
    side_street_fed,
    two_rows_narrower,
)
from flats.score.screen import (
    AREA_FLAGS,
    AREA_REVIEWS,
    CORNER_TIE_PLANNER,
    COURT_FRONT_YARD,
    COURT_FRONT_YARD_RULING,
    PARKING_FRONT_SHARE,
    BUILDING_SHARE,
    CLOSER_LOOK_COURT_END,
    CLOSER_LOOK_L_COURT_UNDRAWN,
    CLOSER_LOOK_DRIVE_TOUCH,
    CLOSER_LOOK_DRIVEWAY_LOT_LINE,
    CLOSER_LOOK_DRIVEWAY_SIDEWALK,
    CLOSER_LOOK_PLAN_OFF_LOT,
    CLOSER_LOOK_PLAN_ON_CARVE,
    CLOSER_LOOK_PLAN_UNDRAWN,
    CLOSER_LOOK_CORNER_RADIUS,
    CLOSER_LOOK_LEVEE_REVIEW,
    CLOSER_LOOK_POCKET_CITY_CODE,
    CLOSER_LOOK_SINGLE_HOUSE_SETBACKS,
    FACT_UNOBSERVED,
    CLOSER_LOOK_STREET_THROUGH_LOT,
    CLOSER_LOOK_ROW_WIDTH_RANGE,
    CLOSER_LOOK_ROW_WIDTH_UNREAD,
    CLOSER_LOOK_PARALLEL_UNREAD,
    PARALLEL_COURT_READ,
    TWO_ROW_COURT,
    DEDICATION_JOG_READ,
    DRIVE_NO_STREET_CHECK,
    DRIVE_STRIP_CHECK,
    CLOSER_LOOK_DRIVE_STRIP,
    DRIVE_STRIP_TIGHT,
    DRIVEWAY_LOT_LINE,
    PDX_PLAN_VEHICLE_AREA,
    EDGE_SAG_READ,
    CLOSER_LOOK_SPLIT_ZONE,
    CLOSER_LOOK_DISTRICT_EDGE,
    FRONT_MAX,
    FRONT_MAX_DRAWN_TOL_FT,
    NAMED_FRONT,
    COURT_SHAPED,
    PARKING_SETBACK_DOUBT,
    SIDE_YARD_PARKING_SILENT,
    SIGHT_CORNER_ENGINEER,
    STEEP_GROUND,
    STREET_LINE_LIMITED_WAY,
    STREET_RANK_UNKNOWN,
    STREET_SIDE_MAX,
    STREET_UNCONFIRMED,
    STRIP_FIELD,
    THROUGH_ACCESS_BACK_STREET,
    MIN_DENSITY_CHECKS,
    LotFacts,
    Screening,
    Triage,
    _beside_beyond,
    _court_beyond_rear,
    _fix,
    _soft_floor,
    fire_reach_ft,
    fit_for,
    screen,
    setback_doubts,
)
from flats.score.slack import SlackPolicy, Verdict as CheckVerdict
from flats.score.turns import Fix

#: quadfit's per-lot stage record after the envelope was cut and carved
#: (s5o): the same columns as s4 plus the envelope, the strips s5 cut it
#: with (``env_setbacks_json``), slope, sewer and the overlay flags. The
#: envelope is here and nowhere else.
S5O_LOTS = S4_LOTS.with_name("s5o_lots.parquet")

#: quadfit's own verdict per lot, for :func:`compare` only.
LOTS_RESULTS = S4_LOTS.with_name("lots_results.csv")

#: s4's tier letter -> the screen's geometry tier. Same four states, same
#: meaning: ``B`` is two or more street directions, ``C`` is concave or
#: many-sided or pole-shaped, ``D`` is no street within reach.
TIER: dict[str, Tier] = {
    "A": Tier.clean,
    "B": Tier.corner,
    "C": Tier.irregular,
    "D": Tier.landlocked,
}

#: How close a mapped sanitary main has to be for ``public_sewer`` to be
#: observed True. quadfit's figure (``s7_report.SEWER_REVIEW_FT``): a
#: four-plex ties into a main at the street, and a main farther off than
#: this is not confirmed to serve the lot. Copied rather than imported
#: because ``Lot Analysis/quadfit`` is not a package this product depends on.
SEWER_MAIN_REACH_FT = 50.0

#: Jurisdictions whose sewer *district* layer quadfit holds. Only here does
#: "outside every district and no main in reach" mean no public sewer; a
#: Multnomah lot with no main in reach is unconfirmed, not unserved.
CLACKAMAS: frozenset[str] = frozenset(j for j, c in COUNTY.items() if c == "clackamas")

#: Where the district flag is the fact itself, not a stand-in for a main.
#: ORS 197A.015(12)(c) makes "within the boundaries of a sanitary district"
#: part of what urban unincorporated land IS, so a Portland main next door
#: does not answer it. The district layer (Clackamas County's, which draws
#: every district whole, Dunthorpe-Riverdale and Clean Water Services
#: included) covers unincorporated Multnomah: the county assessor's own tax
#: districts list those two as the only sewer districts in the county
#: (checked 2026-10-01). Outside one is False here and says nothing about
#: sewer service -- a city may serve the lot by contract -- so it never
#: answers ``public_sewer``.
DISTRICT_ONLY: frozenset[str] = frozenset({"multnomah_unincorporated"})

#: Where the city's own adopted natural-resource map answers
#: ``protected_water_feature``. Oregon City's NROD is drawn 10 ft beyond the
#: 17.49.110 vegetated corridor (17.49.030(1) makes the map the regulatory
#: boundary), so a lot it does not touch holds no corridor the 17.49.110
#: footnotes could widen, and a lot it touches keeps the question open --
#: the corridor is measured from a water feature nothing here locates, and
#: the map may be re-delineated either way. The NROD itself is carved from
#: the envelope already (quadfit overlays.yaml). Only Oregon City: no other
#: layer turns on the fact, and another city's water map is not this one.
NROD_ANSWERS: frozenset[str] = frozenset({"oregon_city"})
NROD_SQFT = "ovl_oregon_city_nrod_sqft"

#: Where Portland's zoning map answers ``constrained_sites_overlay``: the city
#: and the unincorporated pockets it administers, which its map covers with the
#: same letters (quadfit s2 ``has_z_overlay``). Nowhere else does a "z" mean
#: anything, and s2's False there is only "outside Portland's map".
Z_ANSWERS: frozenset[str] = frozenset({"portland", "multnomah_unincorporated"})

#: Where a Willamette Greenway map answers ``willamette_greenway_zone``, and
#: the s5o column that does: Milwaukie's WG zone off the city's own Zoning
#: Map service (quadfit ``milwaukie_greenway``), and Oregon City's WRG
#: overlay district off the city's (``oregon_city_greenway``, FOLLOWUPS 204,
#: 2026-11-18). s5o measures each for its own city's lots only, and another
#: city's map is not this one.
GREENWAY_COLUMNS: dict[str, str] = {
    "milwaukie": "ovl_milwaukie_greenway",
    "oregon_city": "ovl_oregon_city_greenway",
}
GREENWAY_ANSWERS: frozenset[str] = frozenset(GREENWAY_COLUMNS)
#: Milwaukie's column, under the name it had while it was the only one.
GREENWAY_COLUMN = GREENWAY_COLUMNS["milwaukie"]

#: s5o's any-touch column for Portland's Scenic Resource overlay (quadfit
#: ``pdx_scenic``). PCC 33.480.035 applies the chapter to development
#: "within the Scenic Resource zone", so a lot the overlay is answered NOT to
#: touch owes no scenic corridor setback, whatever street it is on
#: (:func:`lot_edges`); a row without the answer keeps the setback.
SCENIC_COLUMN = "ovl_pdx_scenic"

#: Where the assessor roll answers ``no_existing_dwelling``: Wilsonville, whose
#: Village zone writes its quadplex standards for lots "previously developed
#: with at least one residential unit" (4.125(.23), FOLLOWUPS 110). No other
#: layer turns on the fact, so no other lot is asked.
DWELLING_ANSWERS: frozenset[str] = frozenset({"wilsonville"})

#: Which s4 width answers which of the screen's two width rows, where a city
#: prints two (FOLLOWUPS 234). ``lot_width_ft`` is s4's own column, taken on
#: the city's ``lot_width_measure``; any other name is a measure s4 took as a
#: second width (``extra_width_measures``, column ``lot_widths_json``).
#: Everywhere else s4's column is :attr:`LotFacts.lot_width_ft` and the average
#: is unmeasured -- which, where a zone states one, holds the lot
#: (``LOT_WIDTH_LINE``), never passes it.
#:
#: * West Linn: s4's column is the "Average minimum lot width" row
#:   (``side_midpoints``, CDC 02.030 "measured at the midpoints of opposite lot
#:   lines", ``or/clackamas/west-linn/02/02.030.txt#L911-L912``), and the "Minimum lot width at front lot
#:   line" row is taken at the front lot line. Until 2026-11-29 the average
#:   was read against the front-line row and the average row went unchecked.
#: * Wilsonville: s4's column is "at building line" (4.122-4.124); RN and V
#:   print plain lot width, the 4.001 mean (``4.001.txt#L297``).
#:
#: A tuple names two lines and the screen takes the NARROWER, unmeasured if
#: either is (FOLLOWUPS 232, blindspots-3). It is for a city whose glossary
#: defines "lot width" on one line while its width rows name another, and
#: whose one :attr:`LotFacts.lot_width_ft` also feeds the standards that say
#: plain "lot width" (a depth ceiling, a front- or rear-yard vehicle share):
#: the narrower is the strict side of both readings, so no row passes on the
#: wider line. Until 2026-11-30 both were read midway only.
#:
#: * Fairview: 19.13 defines lot width midway between front and rear
#:   (``fairview/19.13/19.13.120.txt#L49``); Table 19.30.030.A row 5 is
#:   "Minimum Lot Width at Front Property Line"
#:   (``fairview/19.30/19.30.030.txt#L134``).
#: * Multnomah unincorporated: 39.2000 defines it midway
#:   (``_unincorporated/39.2000.definitions.txt#L867-L870``); every zone
#:   stating one prints "minimum lot width at the building line" (MR-4
#:   ``39/39.4990.txt#L11``, LR-7 ``39/39.4862.txt#L10``, LR-10
#:   ``39/39.4878.txt#L7``).
WIDTH_LINES: dict[str, dict[str, str | tuple[str, ...] | None]] = {
    "west_linn": {"lot_width_ft": "front_line", "avg_lot_width_ft": "lot_width_ft"},
    "wilsonville": {"lot_width_ft": "lot_width_ft", "avg_lot_width_ft": "mean_width"},
    "fairview": {"lot_width_ft": ("lot_width_ft", "front_line"), "avg_lot_width_ft": None},
    "multnomah_unincorporated": {
        "lot_width_ft": ("lot_width_ft", "building_line"),
        "avg_lot_width_ft": None,
    },
}


#: The same, for one zone of a city, where the zone's width row names a
#: measurement the city's other rows do not (FOLLOWUPS 234, width-234). Read
#: before :data:`WIDTH_LINES`. A third item names a lot fact the entry is for;
#: a lot without it reads the city's own entry (or s4's one width).
#:
#: * Tualatin: TDC 31.060 defines "Lot Width" at the centre of the lot
#:   (s4's ``center_parallel``, ``tualatin/31.definitions.txt#L22-L24``) and,
#:   separately, "Average Lot Width. The sum of the length of the front lot
#:   line and the rear lot line divided by 2." (``tualatin/31.definitions.txt#L25``).
#:   RML, RMH, RH, RH/HR and CO print only a "MINIMUM AVERAGE LOT WIDTH" row
#:   (``41/41.300.txt#L54``, ``42/42.300.txt#L36``, ``43/43.300.txt#L39``,
#:   ``44/44.300.txt#L33``, ``50/50.300.txt#L9``), which the corpus files on
#:   ``min_lot_width_ft``; until 2026-12-03 it was read at the centre, so a lot
#:   wide in the middle and short along its front and rear lines passed it.
#:   RL's quadplex row is a centre width "reduced to 30 feet if on a
#:   cul-de-sac. Average minimum lot width is 30 feet." (``40/40.300.txt#L56-L60``):
#:   on a bulb lot both are 30, so the narrower of the two is the row exactly.
#:   :data:`FRONT_REAR_LINES` is measured by the bridge off s4's edges, never
#:   by s4.
ZONE_WIDTH_LINES: dict[
    tuple[str, str], tuple[str | tuple[str, ...] | None, str | tuple[str, ...] | None, str | None]
] = {
    **{
        ("tualatin", zone): (("lot_width_ft", "front_rear_lines"), None, None)
        for zone in ("RML", "RMH", "RH", "RH/HR", "CO")
    },
    ("tualatin", "RL"): (("lot_width_ft", "front_rear_lines"), None, "fronts_cul_de_sac"),
    # Forest Grove CC: Table 3-9 has no "measured at the front building line"
    # footnote (17.3.330.txt#L17), so the glossary's average answers it
    # (17.12/17.12.210.txt#L356-L357) and s4's building-line width does not;
    # the CC row is read on its bounds (WIDTH_BOUNDS, fg-molalla-width).
    ("forest_grove", "CC"): (None, None, None),
}

#: The measure :data:`ZONE_WIDTH_LINES` names for Tualatin's average lot width.
FRONT_REAR_LINES = "front_rear_lines"


def front_rear_lines_ft(row: Mapping[str, Any]) -> float | None:
    """Half the sum of the lengths of the front and the rear lot lines, off
    s4's classified edges (Tualatin's "Average Lot Width", TDC 31.060).

    None -- unmeasured, which holds a lot whose zone states the width -- on
    any lot whose front lot line the edges do not settle: a lot s4 did not
    rate clean (tier ``A``: one street direction, near-convex), since on a
    corner every street edge is still class ``F`` and the sum would take both
    streets. None too on a lot with no front or no rear line (a triangle),
    where the code's rear line is a construction nobody drew."""
    if str(row.get("tier")) != "A":
        return None
    raw = json.loads(row.get("edges_json") or "[]")
    if not raw:
        return None
    bearings = json.loads(row.get("front_bearings_json") or "[]")
    alleys = iter(alley_lines(raw, [float(b) for b in bearings]))
    front = rear = 0.0
    for x1, y1, x2, y2, letter in raw:
        length = math.hypot(float(x2) - float(x1), float(y2) - float(y1))
        if letter == "F":
            front += length
        elif letter == "R" or (letter == ALLEY_CLASS and next(alleys) == "rear"):
            rear += length
    if front <= 0.0 or rear <= 0.0:
        return None
    return round((front + rear) / 2.0, 2)


def lot_widths(row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """``(lot_width_ft, avg_lot_width_ft)`` for the screen, each the width
    taken on the line its row names, or None where s4 did not take it."""
    lines = WIDTH_LINES.get(str(row.get("jurisdiction")))
    zoned = ZONE_WIDTH_LINES.get((str(row.get("jurisdiction")), str(row.get("zone"))))
    if zoned is not None and (zoned[2] is None or _is_true(row.get(zoned[2]))):
        lines = {"lot_width_ft": zoned[0], "avg_lot_width_ft": zoned[1]}
    own = _finite(row.get("lot_width_ft"))
    if lines is None:
        return own, None
    raw = row.get("lot_widths_json")
    try:
        more = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        more = {}
    if not isinstance(more, dict):
        more = {}

    def taken(name: str | tuple[str, ...] | None) -> float | None:
        if name is None:
            return None
        if isinstance(name, tuple):
            got = [taken(n) for n in name]
            return None if any(w is None for w in got) else min(got)
        if name == FRONT_REAR_LINES:
            return front_rear_lines_ft(row)
        return own if name == "lot_width_ft" else _finite(more.get(name))

    return taken(lines["lot_width_ft"]), taken(lines["avg_lot_width_ft"])


#: Rows a city states on no one line, answered by BOUNDS s4 took (holds-lotdims,
#: 2026-12-05): ``(least, most)`` measure names in ``lot_widths_json``, read by
#: the screen as :attr:`LotFacts.lot_width_bounds` /
#: :attr:`LotFacts.avg_lot_width_bounds` (``flats.score.screen._bounded``:
#: passes on the least, fails on the most, holds between). Only where the
#: point value is unmeasured.
#:
#: * Cornelius: "Lot width" is "the horizontal distance between the side lot
#:   lines, ordinarily measured parallel to the front lot line"
#:   (``cornelius/18.195/18.195.120.txt#L27``), with no place along the depth;
#:   s4's ``band_least``/``band_most`` are the narrowest and widest such lines.
#: * Washington County: NMU and CCMU print "Lot Width, Minimum Average" 85 ft
#:   (``_unincorporated/392/392-8.txt#L11-L13``) that CDC 106 never defines (106-121 defines plain "Lot Width", midway,
#:   ``_unincorporated/cdc.106.definitions.txt#L669-L670``); an average of
#:   widths lies between the least and the most of them.
#: * Molalla: Table 17-2.2.040.D prints "Minimum Lot Width" and the code
#:   defines lot width nowhere (``molalla/17-2.2/17-2.2.040.txt#L63``; 17-5.1.030
#:   defines no width); every reading lies between the least and the most.
#: * Forest Grove: CC's row (Table 3-9) is the glossary's "average horizontal
#:   distance between the side lot lines measured within the building
#:   envelope" (``forest-grove/17.12/17.12.210.txt#L356-L357``), read here
#:   (:data:`ZONE_WIDTH_LINES` leaves its point unmeasured). R-5, R-7, RM and
#:   RH read s4's building-line width (Tables 3-3, 3-4 footnote [1]); a lot
#:   where that was not taken reads these bounds too, which hold the line at
#:   the front setback between them.
WIDTH_BOUNDS: dict[str, dict[str, tuple[str, str]]] = {
    "cornelius": {"lot_width_ft": ("band_least", "band_most")},
    "washington_unincorporated": {"avg_lot_width_ft": ("band_least", "band_most")},
    "molalla": {"lot_width_ft": ("band_least", "band_most")},
    "forest_grove": {"lot_width_ft": ("band_least", "band_most")},
}


def _rectangle_width(
    row: Mapping[str, Any],
    layers: Mapping[str, Layer] | None,
    lot_geom: Any,
    edges: LotEdges | None,
    observed: Mapping[str, bool],
) -> tuple[float, float] | None:
    """Bounds on the lot width by the rectangle test where the code measures
    width so (:mod:`flats.geom.width_rectangle`; Portland's single-dwelling
    zones, PCC 33.930.100.A), on a lot s4 left unmeasured: every street line
    tried as the front, every front setback the zone block states (base and
    variants). Only on a lot read plainly not a flag lot (``pdx_flag_lot``
    False): a flag lot's width is measured on the flag (Table 110-3 note
    [5]). None everywhere else (holds-batch-6, 2026-12-19)."""
    from flats.geom import width_rectangle

    layer_id = _layer_id(row)
    if layer_id not in width_rectangle.PLACES or layers is None or edges is None:
        return None
    if lot_widths(row)[0] is not None or observed.get("pdx_flag_lot") is not False:
        return None
    setbacks = _front_setbacks(row, layers)
    if setbacks is None:
        return None
    return width_rectangle.rectangle_bounds(
        layer_id, screened_zone(row, layers), lot_geom, edges.edges, setbacks
    )


def _front_setbacks(row: Mapping[str, Any], layers: Mapping[str, Layer]) -> list[float] | None:
    """Every front setback the lot's zone block states, the base figure and
    each variant's; None where one is not a number or none is stated."""
    home = layers.get(_layer_id(row))
    block = home.zones.get(screened_zone(row, layers)) if home is not None else None
    front = block.values.get("setback_front_ft") if block is not None else None
    if front is None:
        return None
    figures = [front.value, *(v.value for v in front.variants)]
    setbacks = [float(f) for f in figures if isinstance(f, (int, float)) and not isinstance(f, bool)]
    return setbacks if len(setbacks) == len(figures) else None


def _width_bounds(
    row: Mapping[str, Any],
    layers: Mapping[str, Layer] | None,
    lot_geom: Any,
    edges: LotEdges | None,
    observed: Mapping[str, bool],
) -> tuple[tuple[float, float] | None, tuple[float, float] | None]:
    """``(lot_width_bounds, avg_lot_width_bounds)``: s4's bounds, else the
    rectangle's, and where s4 took no width the least of either raised to the
    narrowest the place's own measure gives from every street line taken as the
    front (:mod:`flats.geom.any_front_width`; FOLLOWUPS 328)."""
    width, avg, _ = lot_dim_bounds(row)
    width = width or _rectangle_width(row, layers, lot_geom, edges, observed)
    rows = zip(("lot_width_ft", "avg_lot_width_ft"), lot_widths(row))
    unmeasured = [name for name, taken in rows if taken is None]
    least: Mapping[str, float] = {}
    if layers is not None and edges is not None and unmeasured:
        least = any_front_width.least_widths(
            _layer_id(row),
            screened_zone(row, layers),
            lot_geom,
            edges.edges,
            _front_setbacks(row, layers) or (),
            observed,
            unmeasured,
        )
    return (
        any_front_width.raised(width, least.get("lot_width_ft")),
        any_front_width.raised(avg, least.get("avg_lot_width_ft")),
    )


def _rectangle_cap(
    row: Mapping[str, Any],
    layers: Mapping[str, Layer] | None,
    lot_geom: Any,
    edges: LotEdges | None,
    observed: Mapping[str, bool],
) -> float | None:
    """The rectangle's width on a lot s4 measured at its midpoints
    (:func:`flats.geom.width_rectangle.measured_cap`; FOLLOWUPS 311), or None.
    Read at every front setback the zone may take here, the narrowest kept: the
    base figure and each variant no condition of which is read False. Not on a
    lot read as a flag lot, whose width is measured on the flag (Table 110-3
    note [5])."""
    from flats.geom import width_rectangle

    layer_id = _layer_id(row)
    if layer_id not in width_rectangle.CAPPED or layers is None or edges is None:
        return None
    if lot_widths(row)[0] is None or observed.get("pdx_flag_lot") is True:
        return None
    home = layers.get(layer_id)
    zone = screened_zone(row, layers)
    block = home.zones.get(zone) if home is not None else None
    front = block.values.get("setback_front_ft") if block is not None else None
    if front is None:
        return None
    figures = [front.value] + [
        v.value for v in front.variants if all(observed.get(c) is not False for c in v.when)
    ]
    got = [
        width_rectangle.measured_cap(layer_id, zone, lot_geom, edges.edges, float(f))
        for f in figures
        if isinstance(f, (int, float)) and not isinstance(f, bool)
    ]
    return min((w for w in got if w is not None), default=None)


def lot_dim_bounds(
    row: Mapping[str, Any],
) -> tuple[tuple[float, float] | None, tuple[float, float] | None, tuple[float, float] | None]:
    """``(lot_width_bounds, avg_lot_width_bounds, lot_depth_bounds)`` for the
    screen, off s4's ``lot_widths_json`` (holds-lotdims, 2026-12-05).

    Two sources. :data:`WIDTH_BOUNDS` names, per city, the pair of s4 measures
    that bound a row the code puts on no one line. And a corner lot in a city
    whose front rule is ``every`` (Tualatin, Sherwood: quadfit ``rules.yaml``)
    carries ``every_width`` / ``every_depth``, the least and the most across
    its fronts; those bound the city's own width column and its depth, and are
    read only where neither :data:`WIDTH_LINES` nor :data:`ZONE_WIDTH_LINES`
    (on a lot its entry applies to) sends that column to another row. Any bound not measured whole is None.
    """
    raw = row.get("lot_widths_json")
    try:
        more = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        more = {}
    if not isinstance(more, dict):
        return None, None, None

    def pair(least: object, most: object) -> tuple[float, float] | None:
        lo, hi = _finite(least), _finite(most)
        if lo is None or hi is None or lo > hi:
            return None
        return lo, hi

    def every(key: str) -> tuple[float, float] | None:
        got = more.get(key)
        if not isinstance(got, list) or len(got) != 2:
            return None
        return pair(got[0], got[1])

    city = str(row.get("jurisdiction"))
    named = WIDTH_BOUNDS.get(city, {})
    width = avg = None
    if "lot_width_ft" in named:
        width = pair(*(more.get(m) for m in named["lot_width_ft"]))
    if "avg_lot_width_ft" in named:
        avg = pair(*(more.get(m) for m in named["avg_lot_width_ft"]))
    # The same routing :func:`lot_widths` applies: a zone entry counts only on
    # a lot carrying its fact (Tualatin RL's cul-de-sac row).
    zoned = ZONE_WIDTH_LINES.get((city, str(row.get("zone"))))
    routed = city in WIDTH_LINES or (
        zoned is not None and (zoned[2] is None or _is_true(row.get(zoned[2])))
    )
    if width is None and not routed:
        width = every("every_width")
    return width, avg, every("every_depth")


#: The s4 columns the bridge reads, and the s5o ones. Columns a stage file
#: written before they existed lacks are read as absent (see
#: :func:`iter_rows`); the bridge then answers those facts the way the
#: registry does rather than inventing a False.
S4_COLUMNS: tuple[str, ...] = (
    "TLID",
    "jurisdiction",
    "zone",
    "tier",
    # Why s4 left the lot tier C (GEOM-UNREADABLE's source), which reading
    # labelled an odd-shaped lot's lines (GEOM-LINES-BY-RULE's source), and
    # the imaginary rear lot lines that reading drew (Steph 2026-12-05,
    # rulings.yaml 2026-12-05-odd-shapes-screen-decides).
    "tier_why",
    "lines_by",
    "rear_lines_json",
    "area_sqft",
    "frontage_ft",
    "lot_width_ft",
    "lot_depth_ft",
    # s4's second widths ({measure: feet}), FOLLOWUPS 234: see
    # :data:`WIDTH_LINES`.
    "lot_widths_json",
    "edges_json",
    "front_bearings_json",
    "fronts_cul_de_sac",
    "split_zone",
    "has_z_overlay",
    # ORS 197A.400 reaches an unincorporated lot only inside a UGB
    # (:func:`inside_ugb_of`); without the column every such lot reads None.
    "inside_ugb",
    "neighbour_zones_json",
    "park_across_json",
    "alley_width_ft",
    "alley_cover_json",
    "street_across_json",
    "street_kind_json",
    "sans_drive_json",
    # The assessor's roll, for ``no_existing_dwelling`` (:data:`DWELLING_ANSWERS`).
    "LANDUSE",
    "PROP_CODE",
    "BLDGVAL",
    # And for the housing-authority hold (:func:`with_owner_hold`): bare and
    # untaxed is read off these two beside PROP_CODE and BLDGVAL.
    "BLDGSQFT",
    "ASSESSVAL",
)
S5O_COLUMNS: tuple[str, ...] = (
    "TLID",
    "ovl_fema_sfha",
    "ovl_fema_floodway",
    "sewer_main_dist_ft",
    "in_sewer_district",
    "wkb",
    "env_setbacks_json",
    "carve_wkb",
    *GREENWAY_COLUMNS.values(),
    # The mapped areas a house goes up in only with a permit
    # (:mod:`flats.rules.resource_overlays`); the FEMA fringe and the two city
    # greenways (permits too since Steph 2026-12-12) are already above, and
    # pandas refuses a column named twice.
    *(c for c in PERMIT_COLUMNS if c != "ovl_fema_sfha" and c not in GREENWAY_COLUMNS.values()),
    # The carves with no flag twin, named when the plan or its drive touches
    # one (:data:`flats.rules.resource_overlays.CROSSINGS`, FOLLOWUPS 206);
    # the floodway is already above.
    *(c for c in CROSSING_COLUMNS if c != "ovl_fema_floodway" and c not in PERMIT_COLUMNS),
    # Each deduction a city's net area may take off the lot, in square feet
    # (:data:`flats.rules.net_area.MEASURED`).
    *sorted({c for cols in NET_MEASURED.values() for c in cols}),
    # The area of each measured RED-on-touch layer on the lot, so a sliver
    # under 1 sq ft is no touch (:func:`flats.rules.resource_overlays.red_on`).
    *sorted(
        {f"{c}_sqft" for c in RED_PERMIT_COLUMNS}
        - {c for cols in NET_MEASURED.values() for c in cols}
    ),
)

#: The measured negation of ``alley_at_rear`` -- the trigger Springwater's
#: THR-SW rear yard is qualified by (Rear No Alley N/A; Steph 2026-10-28).
NO_REAR_ALLEY = "no_alley_at_rear"

#: The site facts this bridge can observe, in the order they are reported.
#: Anything not here is left to the registry -- assumed and named, or
#: unknown -- exactly as if no data layer had been consulted.
OBSERVABLE: tuple[str, ...] = (
    *ALLEY_FACTS,
    # Wherever alley_at_rear is answered, its negation (Springwater THR-SW).
    NO_REAR_ALLEY,
    *CUL_DE_SAC_FACTS,
    # Only ever False, and only where no street ends near the lot.
    STREET_END_FACT,
    # Only ever False: no end near, a cul-de-sac, or every street line read
    # against the ends (Hillsboro 12.50.110 D.4, flats.geom.stub_end).
    STREET_END_FRONTAGE_FACT,
    # True within 200 ft of a street the code names, False beyond.
    NAMED_STREET_FACT,
    # Gladstone's lots only: True touching Portland Avenue, False off it.
    AVENUE_FACT,
    # Only where a city's TSP map serves the lot (flats.geom.street_class).
    LOCAL_STREET,
    *NEIGHBOUR_FACTS,
    *PARK_FACTS,
    *CORRIDOR_FACTS,
    # Gresham RTC lots only: True touching SE Stark (corridors.yaml).
    "rockwood_stark_frontage",
    # Gresham DMU/DEM/DCL lots only, from the traced Map 4.1140
    # (flats.geom.street_types).
    STREET_TYPE_FACT,
    # Gresham Downtown lots only, from the RLIS centrelines typed by the
    # stretches GDC 4.1121(A) names (flats.geom.first_floor_uses).
    FIRST_FLOOR_FACT,
    # Hillsboro lots only, from the traced Figure 12.65.930-A
    # (flats.geom.active_use).
    *ACTIVE_USE_FACTS,
    # Beaverton lots only, from the traced Figure 70.20.10.6.2
    # (flats.geom.active_frontage).
    *ACTIVE_FRONTAGE_FACTS,
    "corner_lot",
    "through_lot",
    "split_zone",
    "in_floodplain",
    "protected_water_feature",
    "constrained_sites_overlay",
    "willamette_greenway_zone",
    # Only where a map code settles it (an alias ruling's ``observes``) or a
    # layer's ``drawn_areas`` traces it.
    "inside_mapped_use_area",
    "north_of_marine_drive",
    "willamette_historic_district",
    "public_sewer",
    "in_sewer_district",
    # Wilsonville's lots only, off the assessor roll.
    NO_DWELLING_FACT,
    # Portland's flag-lot zones only, and only ever False (flats.geom.flag_lot).
    "pdx_flag_lot",
    # The other cities' flag-lot zones (Canby, Cornelius, Estacada, Tigard),
    # only ever False (FOLLOWUPS 232).
    "flag_lot_by_code",
    # Portland's zones that limit housing on a shared court, only ever False
    # (pdx-gaps-1204, :func:`observed_shared_court_front`).
    "pdx_shared_court_front",
)


def _is_true(value: object) -> bool:
    """A parquet boolean that may arrive as numpy.bool_, None or NaN."""
    if value is None or isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)


def _answered(value: object) -> bool:
    """Whether a nullable boolean column holds an answer on this row."""
    if value is None:
        return False
    return not (isinstance(value, float) and math.isnan(value))


def _finite(value: object) -> float | None:
    """A float column's value, or None where it was null."""
    if value is None:
        return None
    try:
        f = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def observed_facts(
    row: Mapping[str, Any],
    layers: Mapping[str, Layer] | None = None,
    corridors: Sequence[Corridor] = (),
) -> dict[str, bool]:
    """The site facts quadfit measured, in the registry's words.

    Each key is present only where quadfit took the measurement the
    condition's ``evidence`` line describes; a key absent here is a question
    nobody asked, which :func:`~flats.score.configure.configure` treats
    differently from an answer of False.

    * ``abuts_alley`` / ``alley_at_rear`` / ``alley_at_side`` -- s4's edge
      classes, through :func:`flats.geom.alley.registry_alley`: ``alley_at_rear``
      only where s4's ``alley_cover_json`` says the alley runs the whole rear
      line (FOLLOWUPS 3(e)) -- the rear setback's alley variant is one number
      for the line, and a stub along part of it leaves the rest across from
      the neighbour; no cover on record is no rear alley line. Only where the
      lot has edges: a lot s4 could not trace (tier ``D``) has no alley record
      and gets the registry's assumption, named, rather than a False that
      reads as a measurement.
    * ``no_alley_at_rear`` -- ``alley_at_rear`` negated, on every lot that
      answers it: the fact Springwater's THR-SW rear yard is qualified by,
      so a townhouse lot with no alley along its whole rear is held open
      by name (YELLOW, never GREEN; rulings.yaml
      2026-10-28-gresham-springwater-no-alley-yellow).
    * ``fronts_cul_de_sac`` -- s4's bulb test; False is the conservative
      row and so is answered on every lot.
    * ``at_street_end`` -- False only where no street ends within
      :data:`~flats.geom.street_end.REACH_FT` of the taxlot (``street_end_ft``,
      measured by :func:`iter_rows`), or, in Gresham, where every end within
      reach closes a dead-end run measured longer than A5.501(F)'s 250 ft
      (``street_end_runs_long``, :mod:`flats.geom.minor_access`); never True, so near an end, or where
      nothing measured, Gresham's Minor Access Street maximum is tried at
      both answers by :func:`_bounded`.
    * ``near_named_street_200ft`` -- True where the taxlot lies within 200 ft of
      Eagle Creek Rd or Hinman Rd, or (Estacada lots) a street the traced 2024
      TSP Figure 12 classes Major Collector or Arterial (``named_street_ft``,
      measured by :func:`iter_rows`), False beyond; Estacada's NCR fourplex
      path. A Minor Collector or a planned line is not an origin (RED, never a
      false GREEN). The code asks for the DWELLING
      within 200 ft, so in NCR the lot ground beyond the band is also taken
      off the placement area (``reach_off_wkb``).
    * ``along_portland_avenue`` -- on Gladstone's lots only, True where the
      taxlot lies within :data:`~flats.geom.named_street.AVENUE_REACH_FT` of
      Portland Avenue's centreline (``avenue_ft``, measured by
      :func:`iter_rows`), False beyond; GMC 17.18.050(3)'s limits on
      development along the avenue in C-2.
    * ``local_street`` -- from ``local_street_obs``, which
      :func:`with_local_street` reads off a city's TSP map: True only where
      every street line is local by the map AND by Metro's street type,
      False where every one is a collector or an arterial, else unasked.
      Sandy's is the traced TSP Figure 13 beside the quiet-street rule
      (:func:`traced_local_street`, FOLLOWUPS 53(f)).
    * ``corner_lot`` -- True where the frontage runs in two directions at
      least :data:`~flats.geom.corner.CORNER_MIN_DEG` apart, the test that
      names a corner lot's front (:func:`flats.geom.corner.two_streets`);
      False on a lot with one street direction. Two directions closer than
      that (s4 splits a street at 20 degrees) are a street that bends OR two
      streets meeting at a shallow angle, and the fact is left UNASKED there:
      a corner variant tightens some standards (Gresham's corner lot width,
      Wood Village's corner side and rear yard) and relaxes others (Gresham's
      unit-lot corner frontage, Multnomah LR-5's conditional use), so
      neither answer is the safe one, and the registry's assumption is named
      wherever a standard turns on it. Where the lot's own code counts
      streets rather than asking them to meet (Gresham 3.0100: "a lot that
      has frontage on two or more streets"; :func:`_counts_streets`), a
      through lot -- street along two opposite lines,
      :func:`flats.geom.corner.through_lot` -- is True as well: s4 clusters
      the two ends into one direction, and the 45-degree test alone read
      them False. Same caveat as the alley: only with edges.
    * ``through_lot`` -- street along two opposite lines
      (:func:`flats.geom.corner.through_lot`, alley edges are not street
      edges); only with edges. Gresham's Table 4.0131 note 2 is the reader:
      every street frontage of a double-frontage lot is a front yard. A
      True keeps that note an open question (``held_open`` in the screen),
      because no setback value here says what the second front becomes.
    * ``protected_water_feature`` -- Oregon City only, off the city's NROD
      map (:data:`NROD_ANSWERS`): False where the lot does not touch it.
    * ``constrained_sites_overlay`` -- Portland and its pockets only
      (:data:`Z_ANSWERS`), off the "z" letters on Portland's zoning map: True
      where any part of the lot is inside one (PCC 33.418.040 is "any portion").
    * ``willamette_greenway_zone`` -- Milwaukie and Oregon City only
      (:data:`GREENWAY_ANSWERS`), each off its own city's greenway map: True
      where any part of the lot is inside it.
    * ``split_zone`` -- s2's majority rule: the winning zone covers under
      90 % of the lot. A sliver under that is read by quadfit as zoning-map
      noise against the taxlot fabric, and the bridge carries that reading
      both ways.
    * ``in_floodplain`` -- inside FEMA's special flood hazard area or its
      floodway, the registry's evidence line verbatim.
    * ``public_sewer`` -- True where a mapped main is within
      :data:`SEWER_MAIN_REACH_FT`; False only in Clackamas, outside every
      sanitary district, with no main in reach -- quadfit's ``no_public_sewer``.
      Everywhere else it is left unasked: a Multnomah lot with no main in
      reach is unconfirmed, and the registry refuses to guess sewer.
    * ``in_sewer_district`` -- the Clackamas district flag, where the layer
      answered; on unincorporated Multnomah (:data:`DISTRICT_ONLY`) always,
      main or no main, because there it is the state's test, not a sewer
      signal.
    * ``abuts_residential_zone`` / ``abuts_lower_density_zone`` /
      ``abuts_nonresidential_zone`` -- s4's zone across each non-street
      line (``neighbour_zones_json``), through
      :func:`flats.geom.neighbour.observed_neighbours` against the lot's
      layer's own lists of which codes are which (``Layer.neighbours``).
      Only with ``layers`` in hand, only where the layer declares the
      condition, and only where the lines settle it: a line across a park,
      a split-zone neighbour or another city's lot leaves the permissive
      answer unstated, and the lot screens UNKNOWN on the fact as before.
    * ``abuts_park`` -- s4's ORCA unit types across each non-street line
      (``park_across_json``), through :func:`flats.geom.park.observed_parks`
      against the lot's layer's own list of which types its code calls a
      park (``Layer.parks``). Only with ``layers`` in hand and only where
      the layer declares it; ANY line in a park settles True, False needs
      every line read. A whole block (every edge a street edge, a clean or
      corner lot) abuts no park and is answered False with or without the
      column; otherwise a stage file s4 wrote without the ORCA layer leaves
      it unasked.
    * ``civic_corridor`` / ``civic_corridor_setback`` -- a street line
      running along a line of Portland's corridor maps, through
      :func:`flats.geom.corridor.observed_corridors`. Only with the maps in
      hand (the bridge's ``--sources``), only on lots of the layers a map
      serves, and only with edges. ``civic_corridor_setback_all_streets``
      beside it -- EVERY street line on a Map 130-1 stretch by the street it
      abuts -- only where the snapshot also holds the street network.
      Gresham's ``civic_corridor`` (CMF on NE Glisan and NE 162nd, named by
      the code, not mapped) through the same call from the street network
      and the CMF blocks (``flats/config/corridors.yaml``), on CMF lots only,
      with the lot's shape (``lot_wkb``) for the block it lies in.
    * ``no_existing_dwelling`` -- Wilsonville only (:data:`DWELLING_ANSWERS`),
      off the assessor roll on the s4 row through
      :func:`flats.geom.roll.no_existing_dwelling`: True on vacant land with
      no building value, False where a home's value stands on residential
      land, unasked otherwise.
    * ``pdx_flag_lot`` -- Portland's RF to R2.5 and RM1 to RM4 lots only
      (``flats/config/flag_lot.yaml``): False where the lot's own ring is
      plainly an ordinary lot's (:func:`flats.geom.flag_lot.observed_flag_lot`),
      never True; any other lot there is unanswered and held out of GREEN
      on the fact (PCC 33.110.255, 33.120.284). Only with edges.
    * ``flag_lot_by_code`` -- the same, on each other listed city's own
      definition (Canby, Cornelius, Estacada, Tigard; FOLLOWUPS 232), with
      the street frontage as a third test where the definition turns on it.
    * ``pdx_shared_court_front`` -- Portland's R20 to R2.5, RM1 to RM4, RX
      and CI1 lots only (:data:`SHARED_COURT_ZONES`): False where no street
      line of the lot is one only a private road or drive makes, or the
      bridge ruled the private way out as a court on its front, never True
      (:func:`observed_shared_court_front`). Only with edges.
    * a fact the lot's own map code settles -- an alias ruling's
      ``observes`` (Fairview's ``FLX`` is the VC flex area, so
      ``inside_mapped_use_area``). True only, and only with ``layers``.
    * a fact an area the layer traced settles (``drawn_areas``: Tualatin's
      Residential Sub-District, West Linn's Willamette Historic District,
      Gresham's land north of Marine Drive) -- the lot's share inside it,
      through :func:`flats.geom.drawn.observed_drawn`. Only with ``layers``,
      only on lots of the zones the area names, and only from the lot's own
      shape (``lot_wkb``); a lot the boundary cuts through is unanswered.
    * ``hillsboro_active_use_street`` / ``hillsboro_active_use_1`` /
      ``hillsboro_active_use_2`` -- Hillsboro lots only: the street lines
      against South Hillsboro's Active Use Streets, traced off Figure
      12.65.930-A, through :func:`flats.geom.active_use.observed_active_use`;
      a lot with no street lines from its shape (``lot_wkb``), False only
      well clear of every traced Active Use line.
    * ``beaverton_active_frontage`` / ``beaverton_type_a_frontage`` --
      Beaverton lots only: the street lines and outline against the Downtown
      Active Frontage Design Map, traced off Figure 70.20.10.6.2, through
      :func:`flats.geom.active_frontage.observed_active_frontage`; the Area C
      and D tax lots of 70.20.10.6.D.4 by their ``TLID``.
    """
    out: dict[str, bool] = {}
    edges = json.loads(row.get("edges_json") or "[]")
    bearings = json.loads(row.get("front_bearings_json") or "[]")
    if edges:
        out.update(registry_alley(edges, bearings, _cover(row, edges)))
        out[NO_REAR_ALLEY] = not out["alley_at_rear"]
        through = through_lot(edges, bearings)
        out["through_lot"] = through
        if _counts_streets(row, layers) and through:
            out["corner_lot"] = True
        elif len(bearings) < 2 or two_streets(bearings):
            out["corner_lot"] = len(bearings) >= 2
        if corridors:
            out.update(
                observed_corridors(
                    edges, _layer_id(row), corridors, zone=row.get("zone"), lot=row.get("lot_wkb")
                )
            )
        out.update(observed_street_types(edges, _layer_id(row), row.get("zone")))
        out.update(observed_first_floor_uses(edges, _layer_id(row), row.get("zone")))
        # The zone block the lot screens under: Canby's regional layer spells
        # R-1.5 "R1.5" (an alias ruling), and the flag-lot zones are blocks.
        out.update(
            observed_flag_lot(
                edges,
                _layer_id(row),
                screened_zone(row, layers) if layers is not None else row.get("zone"),
            )
        )
        out.update(
            observed_shared_court_front(
                row,
                _layer_id(row),
                screened_zone(row, layers) if layers is not None else row.get("zone"),
            )
        )
    out.update(observed_active_use(edges, _layer_id(row), row.get("lot_wkb")))
    out.update(
        observed_active_frontage(edges, _layer_id(row), row.get("lot_wkb"), row.get("TLID"))
    )
    if layers is not None and row.get("neighbour_zones_json"):
        out.update(_neighbour_facts(row, layers))
    if layers is not None and edges:
        out.update(_park_facts(row, edges, layers))
    if layers is not None:
        out.update(_map_code_facts(row, layers))
        for name, inside in _drawn_facts(row, layers).items():
            out[name] = out.get(name) or inside
    out.update(observed_cul_de_sac(_is_true(row.get("fronts_cul_de_sac"))))
    out.update(observed_street_end(_finite(row.get("street_end_ft")), _is_true(row.get("street_end_runs_long"))))
    apron_clearance = _finite(row.get("durham_apron_clearance_ft"))
    if _layer_id(row) == "or/washington/durham" and apron_clearance is not None:
        out["driveway_near_intersection_100ft"] = (
            apron_clearance < DURHAM_APRON_MIN_CLEARANCE_FT
        )
    out.update(observed_named_street(_finite(row.get("named_street_ft"))))
    out.update(observed_avenue(_finite(row.get("avenue_ft"))))
    if isinstance(row.get("local_street_obs"), bool):
        out[LOCAL_STREET] = row["local_street_obs"]
    out.update(observed_sidewalk_easement(_finite(row.get("sidewalk_easement_ft"))))
    if _answered(row.get("split_zone")):
        out["split_zone"] = _is_true(row.get("split_zone"))
    if _answered(row.get("ovl_fema_sfha")) or _answered(row.get("ovl_fema_floodway")):
        out["in_floodplain"] = _is_true(row.get("ovl_fema_sfha")) or _is_true(
            row.get("ovl_fema_floodway")
        )
    dist = _finite(row.get("sewer_main_dist_ft"))
    near_main = dist is not None and dist <= SEWER_MAIN_REACH_FT
    if near_main:
        out["public_sewer"] = True
    elif row.get("jurisdiction") in CLACKAMAS and _answered(row.get("in_sewer_district")):
        in_district = _is_true(row.get("in_sewer_district"))
        out["in_sewer_district"] = in_district
        if not in_district:
            out["public_sewer"] = False
    if row.get("jurisdiction") in DISTRICT_ONLY and _answered(row.get("in_sewer_district")):
        out["in_sewer_district"] = _is_true(row.get("in_sewer_district"))
    nrod = _finite(row.get(NROD_SQFT))
    if row.get("jurisdiction") in NROD_ANSWERS and nrod is not None:
        out["protected_water_feature"] = nrod > 0
    if row.get("jurisdiction") in Z_ANSWERS and _answered(row.get("has_z_overlay")):
        out["constrained_sites_overlay"] = _is_true(row.get("has_z_overlay"))
    greenway = GREENWAY_COLUMNS.get(str(row.get("jurisdiction")))
    if greenway is not None and _answered(row.get(greenway)):
        out["willamette_greenway_zone"] = _is_true(row.get(greenway))
    if row.get("jurisdiction") in DWELLING_ANSWERS:
        vacant = no_existing_dwelling(row)
        if vacant is not None:
            out[NO_DWELLING_FACT] = vacant
    return out


def _layer_id(row: Mapping[str, Any]) -> str | None:
    try:
        return layer_id_for(str(row.get("jurisdiction")))
    except KeyError:
        return None


def _home_layer(row: Mapping[str, Any], layers: Mapping[str, Layer]) -> Layer | None:
    layer_id = _layer_id(row)
    return layers.get(layer_id) if layer_id is not None else None


def _counts_streets(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> bool:
    """Whether the lot's own code makes a corner of ANY two street frontages.

    True where the jurisdiction's ``corner_lot`` definition is the
    ``frontage_count`` test (:mod:`flats.rules.definitions`) -- Gresham's
    "a lot that has frontage on two or more streets", which asks nothing
    about the streets meeting, so a through lot is a corner there. Every
    other code read asks for intersecting or adjacent frontages, which a
    through lot does not have. Definitions are the layer's own or adopted by
    ``definitions_from``, as :meth:`~flats.rules.resolver.RuleSet.definitions_for`
    walks them; without ``layers`` the question is not asked.
    """
    if layers is None:
        return False
    queue = [_layer_id(row)]
    seen: set[str] = set()
    while queue:
        current = queue.pop(0)
        if current is None or current in seen or current not in layers:
            continue
        seen.add(current)
        defn = layers[current].definitions.get("corner_lot")
        if defn is not None:
            return getattr(defn, "test", None) == "frontage_count"
        queue.extend(layers[current].definitions_from)
    return False


def _boundary_of_one_street(edges: Sequence[Sequence[Any]]) -> list[Side]:
    """The lot's ring as a definition reads it, every street edge on the one
    street (``one_street``): length, direction and what each line abuts."""
    out: list[Side] = []
    for e in edges:
        x1, y1, x2, y2 = (float(v) for v in e[:4])
        cls = e[4] if len(e) >= 5 else ""
        abuts = Abuts.street if cls == STREET_CLASS else Abuts.alley if cls == ALLEY_CLASS else Abuts.none
        out.append(
            Side(
                length_ft=math.hypot(x2 - x1, y2 - y1),
                bearing_deg=math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0,
                abuts=abuts,
                street_id="street" if abuts is Abuts.street else "",
            )
        )
    return out


def _corner_lot_definition(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> Definition | None:
    """The ``corner_lot`` test the lot's code writes: its own layer's, or the
    first adopted through ``definitions_from`` (as :func:`_counts_streets`
    walks them). None where the code writes none, or without ``layers``."""
    if layers is None:
        return None
    queue = [_layer_id(row)]
    seen: set[str] = set()
    while queue:
        current = queue.pop(0)
        if current is None or current in seen or current not in layers:
            continue
        seen.add(current)
        defn = layers[current].definitions.get("corner_lot")
        if defn is not None:
            return defn
        queue.extend(layers[current].definitions_from)
    return None


def _bend_is_no_corner(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> bool:
    """Whether the lot's own code leaves a bend in ONE street unmade a corner.

    A code that writes a ``corner_lot`` test (Portland, Gresham, Oregon City,
    Beaverton, Clackamas County) is asked through
    :func:`flats.rules.definitions.decide` on the lot's ring with every street
    edge one street: False means the code reads the bend as one street. A code
    that answers True (Portland's curve of 120 degrees or less, Gresham's
    delta of 60) governs its own lot, and so does one that cannot answer
    (``None``). A curve clause measured as ONE angle across the frontage is
    pulled in by :data:`~flats.geom.frontage_curve.BAND_DEG`, the digitising
    error: a curve within a degree of the ceiling is a bend. A jurisdiction
    that writes no test is silent, and Steph's 2026-10-09 ruling takes the
    more conservative reading with a flag: one street name on one run is a
    bend. Without ``layers`` the question is not asked.
    """
    if layers is None:
        return False
    defn = _corner_lot_definition(row, layers)
    if defn is None:
        return True
    ring = _boundary_of_one_street(json.loads(row.get("edges_json") or "[]"))
    if defn.curve_by == "vertex":
        return decide({"corner_lot": defn}, "corner_lot", ring) is False
    # A curve clause written as ONE angle across the whole curve is
    # measured on the lot's frontage, not bend by bend.
    plain = dataclasses.replace(defn, curve_at_or_below_deg=None, curve_by="vertex")
    return decide({"corner_lot": plain}, "corner_lot", ring) is False and not makes_corner(
        defn.curve_by,
        defn.curve_at_or_below_deg or 0.0,
        inclusive=defn.curve_inclusive,
        inside_only=defn.curve_inside_only,
        edges_json=row.get("edges_json"),
        margin_deg=BAND_DEG,
    )


def curve_on_the_line(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> tuple[float, float] | None:
    """``(measured angle, the clause's ceiling)`` when the lot's code writes a
    curve clause measured as one angle and the lot lies within
    :data:`~flats.geom.frontage_curve.BAND_DEG` of its ceiling, else None.
    Called on a lot already read as a bend: the flag says which way the
    reading would have gone without the margin (CURVE-ON-THE-LINE)."""
    defn = _corner_lot_definition(row, layers)
    if defn is None or defn.curve_by == "vertex" or defn.curve_at_or_below_deg is None:
        return None
    angle = angle_of(defn.curve_by, inside_only=defn.curve_inside_only, edges_json=row.get("edges_json"))
    if angle is None or abs(angle - defn.curve_at_or_below_deg) > BAND_DEG:
        return None
    return round(angle, 2), float(defn.curve_at_or_below_deg)


def read_as_bend(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> bool:
    """Whether a lot s4 read as a corner is ONE street that bends, and is
    screened as one front (:data:`~flats.score.screen.CORNER_READ_AS_BEND`).

    All of: the street directions pass the corner test
    (:func:`~flats.geom.corner.two_streets`), every street edge lies on one
    street (``one_street``, :mod:`flats.geom.one_street`), and the lot's code
    states no corner test that would make the bend a corner
    (:func:`_bend_is_no_corner`), and the street edges are ONE unbroken run
    of the ring (:func:`~flats.geom.frontage_curve.is_unbroken`) -- one name
    on two fronts parted by a rear or side line is two fronts, not a bend.
    Steph, 2026-10-09: where the code is silent, take the more conservative
    reading, with a flag.
    """
    bearings = json.loads(row.get("front_bearings_json") or "[]")
    return (
        len(bearings) >= 2
        and row.get("one_street") is True
        and two_streets(bearings)
        and is_unbroken(row.get("edges_json"))
        and _bend_is_no_corner(row, layers)
    )


def _map_code_facts(row: Mapping[str, Any], layers: Mapping[str, Layer]) -> dict[str, bool]:
    """The site facts the lot's own map code settles (an alias ruling's
    ``observes``): Fairview's ``FLX`` IS the VC flex area, so a lot mapped
    with it holds ``inside_mapped_use_area``. True only -- the aliased
    block's own code says nothing about where the area stops."""
    home = _home_layer(row, layers)
    if home is None or row.get("zone") is None:
        return {}
    return {name: True for name in home.observed_by_code(str(row.get("zone")))}


def _drawn_facts(row: Mapping[str, Any], layers: Mapping[str, Layer]) -> dict[str, bool]:
    """The site facts an area the lot's layer traced settles (see
    :class:`~flats.rules.model.DrawnArea`), for a lot of a zone the area
    names. :func:`observed_facts` keeps a True a map code already holds."""
    return {k: v for k, v in _drawn_answers(row, layers).items() if v is not None}


#: The drawn facts no standard's lever reaches: the screen applies their rule
#: itself (:data:`flats.score.screen.AREA_REVIEWS`, ``AREA_FLAGS``), so a lot
#: their line cuts has to be named to it (:func:`drawn_cut`).
_SCREEN_AREAS: frozenset[str] = frozenset(AREA_REVIEWS) | frozenset(AREA_FLAGS)


def drawn_cut(
    row: Mapping[str, Any], layers: Mapping[str, Layer] | None, observed: Mapping[str, bool]
) -> tuple[str, ...]:
    """The screen-applied drawn facts (:data:`_SCREEN_AREAS`) whose traced
    line cuts through this lot, for :attr:`flats.score.screen.LotFacts.drawn_cut`
    (FOLLOWUPS 188). A fact something else already answered (a map code) is
    not cut; nor is a lot with no shape, which no area was asked about."""
    if layers is None:
        return ()
    got = _drawn_answers(row, layers, only=_SCREEN_AREAS)
    return tuple(sorted(n for n, v in got.items() if v is None and n not in observed))


@dataclass(frozen=True, slots=True)
class DrawnEdge:
    """Ground of an answered lot on the other side of a traced district's
    line (FOLLOWUPS 188): the lot was answered ``inside`` (or not) on the
    share of it the area holds, and ``geom`` (the lot's coordinates) is the
    part where the other answer holds."""

    condition: str
    inside: bool
    sqft: float
    geom: Any


def drawn_edges(
    row: Mapping[str, Any], layers: Mapping[str, Layer] | None, observed: Mapping[str, bool]
) -> tuple[DrawnEdge, ...]:
    """Every traced district of the lot's zone that answered the lot (inside
    or outside, :func:`flats.geom.drawn.observed_drawn`) while a piece of it
    over the split-zone noise line lies on the other side
    (:func:`flats.geom.drawn.edge_piece`), for :func:`drawn_edge_checked`.
    A lot the line cuts is not here: it is unanswered, and the levers hold
    it (:func:`drawn_cut`). Nor is an answer a map code or another area
    overrode (``observed`` differs), nor a lot with no shape."""
    if layers is None:
        return ()
    home = _home_layer(row, layers)
    lot_wkb = row.get("lot_wkb")
    if home is None or not home.drawn_areas or row.get("zone") is None or not lot_wkb:
        return ()
    zone = screened_zone(row, layers)
    areas = [a for a in home.drawn_areas.values() if zone in a.zones]
    if not areas:
        return ()
    import shapely

    lot_geom = shapely.from_wkb(lot_wkb)
    own = None
    out: list[DrawnEdge] = []
    for area in areas:
        # A line measured from (``within_ft``) has no other side: the lot is
        # answered on distance alone.
        if area.within_ft is not None:
            continue
        # The same ground :func:`_drawn_answers` asks the area about.
        if area.condition == "inside_mapped_use_area":
            own = _own_ground(row, lot_geom) if own is None else own
            ground = own
        else:
            ground = lot_geom
        traced = load_area(area.file)
        shapely.prepare(traced)
        # Wholly on one side: nothing across the line (the cheap test first).
        if traced.disjoint(ground) or traced.contains(ground):
            continue
        got = observed_drawn(ground, traced)
        if got is None or observed.get(area.condition) is not got:
            continue
        piece = edge_piece(ground, traced, got)
        if piece is not None:
            out.append(DrawnEdge(area.condition, got, float(piece.area), piece))
    return tuple(out)


def _drawn_answers(
    row: Mapping[str, Any],
    layers: Mapping[str, Layer],
    only: frozenset[str] | None = None,
) -> dict[str, bool | None]:
    """Each traced area of the lot's zone and its answer: True inside,
    False outside, None where the line cuts the lot
    (:func:`flats.geom.drawn.observed_drawn`). ``only`` limits the areas
    asked to those conditions."""
    home = _home_layer(row, layers)
    if home is None or not home.drawn_areas or row.get("zone") is None:
        return {}
    zone = screened_zone(row, layers)
    areas = [
        a
        for a in home.drawn_areas.values()
        if zone in a.zones and (only is None or a.condition in only)
    ]
    lot_wkb = row.get("lot_wkb")
    if not areas or not lot_wkb:
        return {}
    import shapely

    lot_geom = shapely.from_wkb(lot_wkb)
    own = _own_ground(row, lot_geom)
    out: dict[str, bool | None] = {}
    for area in areas:
        # A use area is a part of the zone the code maps (Tualatin's
        # Residential Sub-District is blocks of CC, 58.200(2)(a)): only the
        # zone's own ground can lie in it, so a lot in two districts is
        # asked about that ground. An overlay drawn across districts (a
        # historic district) is asked about the whole lot, as before.
        ground = own if area.condition == "inside_mapped_use_area" else lot_geom
        if area.within_ft is not None:
            # A line the code measures from (OCMC 17.10.070.C): any portion
            # of the whole lot within the distance, never a share.
            got = observed_within(lot_geom, area.file, area.within_ft)
        else:
            got = observed_drawn(ground, load_area(area.file))
        if got is not None:
            out[area.condition] = got
        else:
            out.setdefault(area.condition, None)
    return out


def _traced_on(row: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The traced areas this lot meets (:data:`flats.rules.resource_overlays.TRACED`),
    as ``(closer look, red)`` keys: areas no layer carries, read against the
    lot's own shape. Only a lot of the area's jurisdiction is asked, under its
    own or its home jurisdiction as s5o's overlays are; a row with no shape
    says nothing.

    Whether a lot touches the area is a question of fact, and a tracing
    answers it only to the width of the line it was traced from (14 ft for
    Map 4-06). Red is a lot the area is on by more than that
    (:func:`flats.geom.drawn.reaches_past_edge`), where a ruling makes
    touching RED (``Traced.red_ruling``). The closer look is every other lot
    within that width of the traced line, on either side of it: a strip of
    overlap along a shared lot line no deeper than the line is wide, or a
    lot that stops short of the traced area by less than that
    (``EDGE_FT``). The tracing cannot say whether such a lot touches. Both
    readings shrink the lot by :data:`flats.geom.drawn.TOUCH_SHRINK_FT`
    (0.5 ft) first, so a shared lot line alone is nothing."""
    reach = {row.get("jurisdiction"), row.get("home_jurisdiction")}
    areas = [t for t in TRACED if t.jurisdiction in reach]
    lot_wkb = row.get("lot_wkb")
    if not areas or not isinstance(lot_wkb, (bytes, bytearray, memoryview)):
        return (), ()
    import shapely

    lot_geom = shapely.from_wkb(bytes(lot_wkb))
    closer: list[str] = []
    red: list[str] = []
    for t in areas:
        if t.red_ruling and reaches_past_edge(lot_geom, t.file):
            red.append(t.key)
        elif touches_area(lot_geom, load_edged_area(t.file)):
            closer.append(t.key)
    return tuple(closer), tuple(red)


def traced_permits_on(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The keys of every traced permit area this lot holds as a closer look:
    within its drawn line's width of the traced edge, inside or outside it,
    or on an area no ruling makes RED (:func:`open_space_on`)."""
    return _traced_on(row)[0]


#: Clackamas County's High, Moderate and Low habitat conservation areas near
#: every lot s5o flags ``clackamas_hca``, and the ground they were clipped to
#: (``scripts/flats_clackamas_hca_near.py``), under ``flats/config/areas``.
HCA_NEAR_FILE = "or/clackamas/_unincorporated/zdo-706-hca-near-flagged-lots.geojson"
#: ZDO 706.02(A): the HCA District is "all parcels containing a Habitat
#: Conservation Area (HCA)" and "any area that is less than 100 feet outside
#: the boundary of an HCA" (flats/provenance/docs/or/clackamas/_unincorporated/zdo.706.txt#L7).
HCA_DISTRICT_FT = 100.0
#: The file's coordinates are rounded to 0.1 ft; a lot is asked to stand this
#: much further off than the district's 100 ft.
HCA_ROUNDING_FT = 0.5


def _read_held(file: str, keep: str) -> tuple[Any, Any]:
    """The ``role: <keep>`` polygons of a held areas file (one prepared
    geometry) and the ``role: coverage`` ground they were drawn or clipped to."""
    import shapely
    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    held, cover = [], []
    for f in data["features"]:
        role = (f.get("properties") or {}).get("role")
        geom = shape(f["geometry"]).buffer(0)
        (cover if role == "coverage" else held if role == keep else []).append(geom)
    area = shapely.union_all(held) if held else shapely.Polygon()
    ground = shapely.union_all(cover) if cover else shapely.Polygon()
    shapely.prepare(area)
    shapely.prepare(ground)
    return area, ground


@functools.lru_cache(maxsize=1)
def _hca_near() -> tuple[Any, Any]:
    """The held HCAs (one prepared geometry) and the coverage they were clipped
    to, from :data:`HCA_NEAR_FILE`."""
    return _read_held(HCA_NEAR_FILE, "hca")


def _flagged_lot(row: Mapping[str, Any], column: str) -> Any | None:
    """The shape of a lot the flag ``column`` is set on; None where the flag
    is not set or the lot has no shape."""
    value = row.get(column)
    if value is None or isinstance(value, float) and math.isnan(value) or not value:
        return None
    lot_wkb = row.get("lot_wkb")
    if not isinstance(lot_wkb, (bytes, bytearray, memoryview)):
        return None
    import shapely

    lot = shapely.from_wkb(bytes(lot_wkb))
    if lot is None or lot.is_empty:
        return None
    return lot if lot.is_valid else lot.buffer(0)


def _stands_clear(row: Mapping[str, Any], column: str, near: Callable[[], tuple[Any, Any]], reach: float) -> bool:
    """Whether a lot the flag ``column`` is set on holds none of the area
    ``near()`` returns (the lot shrunk by :data:`flats.geom.drawn.TOUCH_SHRINK_FT`,
    as s5o's flag is), stands ``reach`` ft from all of it, and has that whole
    reach inside the file's coverage. Every other answer, a lot with no shape
    included, is False: the flag stays."""
    lot = _flagged_lot(row, column)
    if lot is None:
        return False
    area, cover = near()
    if cover.is_empty or not cover.covers(lot.buffer(reach)):
        return False
    if touches_area(lot, area):
        return False
    return bool(area.is_empty or lot.distance(area) >= reach)


def clackamas_hca_released(row: Mapping[str, Any]) -> bool:
    """Whether a lot s5o flags ``clackamas_hca`` stands outside ZDO 706's HCA
    District, so Section 706 asks nothing of it (FOLLOWUPS 58, 2026-11-29).

    The flag fires on a touch of any polygon of Metro's Title 13 layer,
    ``NO HCA`` ones included (quadfit's ``clackamas_hca`` overlay keeps every
    value; its carve ``clackamas_hca_core`` keeps High, Moderate and Low). The
    district is a parcel holding an HCA and any area under 100 ft outside one
    (706.02(A), zdo.706.txt#L7); the construction management plan, the map
    verification and the development permit are all owed only in it
    (706.06, zdo.706.txt#L174-L186). Released only where every answer is
    measured: the lot holds no High, Moderate or Low HCA (shrunk by
    :data:`flats.geom.drawn.TOUCH_SHRINK_FT`, as s5o's flag is), stands
    :data:`HCA_DISTRICT_FT` plus :data:`HCA_ROUNDING_FT` from every one, and
    that whole reach lies inside the file's coverage. A lot with no shape, or
    one the file does not cover, keeps its flag."""
    return _stands_clear(row, "ovl_clackamas_hca", _hca_near, HCA_DISTRICT_FT + HCA_ROUNDING_FT)


#: Metro's High, Moderate and Low HCAs within 200 ft of Gladstone, and that
#: ground (``scripts/flats_habitat_held_areas.py gladstone``).
GLADSTONE_HCA_FILE = "or/clackamas/gladstone/gmc-17-25-hca-near-city.geojson"
#: GMC 17.25.020(A): the HCAD "applies to all parcels containing a Habitat
#: Conservation Area (HCA)" and "to any area that is less than 100 feet
#: outside the boundary of an HCA"
#: (flats/provenance/docs/or/clackamas/gladstone/17.25.hcad.txt#L25).
GLADSTONE_HCAD_FT = 100.0
#: A coordinator margin for the map's own error (coordinator 2026-11-29,
#: habitat-yg), on top of the district's 100 ft and the file's rounding.
#: Neither the chapter nor Metro's layer states the habitat line's
#: positional accuracy: 17.25.090(A)(2) (17.25.hcad.txt#L479) admits the
#: vegetative cover layer "does not align precisely with the tax lot layer"
#: with no figure, and the layer's metadata gives only its base's ("Street
#: center lines were digitized from aerial orthophotography at +/- 10 feet
#: accuracy. Tax lots were fit to the street centerlines") while Metro
#: "cannot accept any responsibility for errors, omissions, or positional
#: accuracy" (RLIS item 42a6afe7097443989e31964a09e1eb73 metadata, read
#: 2026-11-29). No stated accuracy: a 50 ft allowance.
GLADSTONE_MAP_MARGIN_FT = 50.0


@functools.lru_cache(maxsize=1)
def _gladstone_hca_near() -> tuple[Any, Any]:
    """Gladstone's held HCAs and their coverage, from :data:`GLADSTONE_HCA_FILE`."""
    return _read_held(GLADSTONE_HCA_FILE, "hca")


def gladstone_hca_released(row: Mapping[str, Any]) -> bool:
    """Whether a Gladstone lot s5o flags ``gladstone_hca`` stands outside the
    Habitat Conservation Area District, so Chapter 17.25 asks nothing of it
    (2026-11-29; the chapter is written as ZDO 706 is, see
    :func:`clackamas_hca_released`).

    The flag fires on any Title 13 polygon, ``NO HCA`` included. 17.25.020(A)
    reaches parcels holding an HCA, "categorized as High, Moderate, or Low",
    and any area under 100 ft outside one (17.25.hcad.txt#L25); the
    construction management plan, map verification and HCA development
    permit are owed only for development in the HCAD (17.25.060,
    #L209-L227). The map governs as drawn: verification is owed only for
    development in or under 100 ft from an HCA "as shown on the HCA Map"
    (17.25.060(B)(1)(a), #L223), and the map "shall be deemed to be accurate"
    save a computer mapping error (17.25.090(C), #L487). Released where the
    lot holds no High, Moderate or Low HCA, stands :data:`GLADSTONE_HCAD_FT`
    plus :data:`GLADSTONE_MAP_MARGIN_FT` plus :data:`HCA_ROUNDING_FT` from
    every one, and the file covers that whole reach."""
    if row.get("jurisdiction") not in (None, "gladstone"):
        return False
    reach = GLADSTONE_HCAD_FT + GLADSTONE_MAP_MARGIN_FT + HCA_ROUNDING_FT
    return _stands_clear(row, "ovl_gladstone_hca", _gladstone_hca_near, reach)


#: Washington County's adopted SNR map (Ordinances 901 and 902, 2024) and the
#: ground it is the map for, the named community plans inside the Metro UGB
#: (``scripts/flats_habitat_held_areas.py washington``).
WASHINGTON_SNR_FILE = "or/washington/_unincorporated/cdc-422-snr-map-2024.geojson"
#: CDC 422-2 reaches "properties within the regional UGB that contain
#: Significant Habitat" (cdc.422...txt#L31-L33) and states no distance beyond
#: the property. The map states no positional accuracy of its own (service
#: SNR_2024_Adopted_UGB, read 2026-11-29), so a lot has to stand off it by a
#: coordinator margin, one per kind of habitat (2026-12-23, rulings.yaml
#: 2026-12-23-washington-habitat-on-the-lot).
#:
#: Upland: the drawn line is the line. An applicant confirms it by accepting
#: it in writing or asks for a map modification (422-6.3.A, #L232-L238), so
#: the margin is only for how the map sits on the tax lots.
WASHINGTON_UPLAND_MARGIN_FT = 10.0
#: Riparian: the drawn line is "the general location" and the real one is
#: found on the ground (422-8.1, #L309-L313), so the 2026-11-29 margin stays.
WASHINGTON_RIPARIAN_MARGIN_FT = 50.0


@functools.lru_cache(maxsize=1)
def _washington_snr() -> tuple[Any, Any, Any]:
    """The adopted Upland habitat, the adopted Riparian habitat and the ground
    the map covers, from :data:`WASHINGTON_SNR_FILE`. A polygon of any other
    kind counts as Riparian, the wider margin."""
    import shapely
    from shapely.geometry import shape

    from flats.rules.loader import AREAS_ROOT

    data = json.loads((AREAS_ROOT / WASHINGTON_SNR_FILE).read_text(encoding="utf-8"))
    upland, riparian, cover = [], [], []
    for f in data["features"]:
        what = f.get("properties") or {}
        geom = shape(f["geometry"]).buffer(0)
        if what.get("role") == "coverage":
            cover.append(geom)
        elif what.get("role") == "snr":
            (upland if what.get("habitat") == "Upland Wildlife Habitat" else riparian).append(geom)
    out = tuple(shapely.union_all(part) if part else shapely.Polygon() for part in (upland, riparian, cover))
    for part in out:
        shapely.prepare(part)
    return out[0], out[1], out[2]


def washington_habitat_released(row: Mapping[str, Any]) -> bool:
    """Whether an unincorporated Washington County lot s5o flags
    ``washington_habitat`` holds none of the county's mapped Significant
    Habitat, so CDC 422-2 to 422-12 ask nothing of it (2026-11-29; the margin
    split by habitat 2026-12-23).

    The flag is Metro's Title 13 layer standing in for the SNR Maps, any
    polygon, ``NO HCA`` included. 422-2 applies those sections "to properties
    within the regional UGB that contain Significant Habitat"
    (cdc.422.significant-natural-resources.txt#L31-L33): Riparian and Upland
    Wildlife Habitat, whose location the SNR Maps identify (#L36-L54). The
    county's adopted map is held. Released where the whole lot lies inside
    the held coverage and stands :data:`WASHINGTON_UPLAND_MARGIN_FT` from
    every mapped Upland polygon and :data:`WASHINGTON_RIPARIAN_MARGIN_FT` from
    every Riparian one, each plus the file's rounding. The property is what
    has to contain the habitat, so ground past its lines need not be on the
    map. Riparian habitat verified wider than the map is the CWS vegetated
    corridor's outer boundary (422-8.1.A, #L309-L317), which
    ``washington_cws_corridor`` flags on its own. A lot near a stream no other
    flag reads (:mod:`flats.ingest.washington_streams`) is kept. The other places this flag
    serves keep their own maps and are not released."""
    if row.get("jurisdiction") != "washington_unincorporated":
        return False
    lot = _flagged_lot(row, "ovl_washington_habitat")
    if lot is None:
        return False
    upland, riparian, cover = _washington_snr()
    if cover.is_empty or not cover.covers(lot) or not washington_streams.clear(lot):
        return False
    return all(
        area.is_empty or lot.distance(area) >= margin + HCA_ROUNDING_FT
        for area, margin in (
            (upland, WASHINGTON_UPLAND_MARGIN_FT),
            (riparian, WASHINGTON_RIPARIAN_MARGIN_FT),
        )
    )


#: A permit-area flag, and the measurement that says its chapter does not
#: reach the lot.
RELEASES: dict[str, Callable[[Mapping[str, Any]], bool]] = {
    "clackamas_hca": lambda row: clackamas_hca_released(row),
    "gladstone_hca": lambda row: gladstone_hca_released(row),
    "washington_habitat": lambda row: washington_habitat_released(row),
    # Clackamas County's stream corridors, their width measured (FOLLOWUPS 349).
    **{key: stream_corridor.released for key in stream_corridor.KEYS},
}


def held_permits_on(row: Mapping[str, Any]) -> tuple[str, ...]:
    """Every permit area the lot is held for (:func:`flats.rules.resource_overlays.permits_on`
    and :func:`traced_permits_on`), less each flag whose chapter a measurement
    says does not reach the lot (:data:`RELEASES`)."""
    keys = tuple(k for k in permits_on(row) if not (k in RELEASES and RELEASES[k](row)))
    return keys + traced_permits_on(row)


def open_space_on(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The keys of the mapped open space this lot touches, where a standing
    ruling makes touching it RED outright
    (:attr:`flats.score.screen.LotFacts.open_space`; Steph 2026-11-18,
    rulings.yaml 2026-11-18-clackamas-open-space-red): the area is on the
    lot by more than the width of its own drawn line
    (:func:`flats.geom.drawn.reaches_past_edge`). A thinner overlap is a
    closer look (:func:`traced_permits_on`). A measured layer whose touch a
    ruling makes RED (``Permit.red_ruling``: Gresham's Open Space Overlay,
    2026-11-28-gresham-open-space-red) is read off its s5o column."""
    from flats.rules.resource_overlays import red_on

    return _traced_on(row)[1] + red_on(row)


def _own_ground(row: Mapping[str, Any], lot_geom: Any) -> Any:
    """The lot less the pieces the zoning maps put in other districts
    (:func:`with_split_zones`); the whole lot where it lies in one, or where
    its own district's ground could not be found (``unresolved``)."""
    split = split_zones.decode(row.get(split_zones.ROW_KEY))
    if not split.pieces or split.unresolved:
        return lot_geom
    import shapely

    rest = lot_geom.difference(shapely.union_all([p.geom for p in split.pieces]))
    return lot_geom if rest.is_empty else rest


def screened_zone(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> str:
    """The zone block the lot screens under: its map code, or the block an
    alias ruling names (``FLX`` -> ``VC``), as normalize assigns it."""
    code = str(row.get("zone"))
    home = _home_layer(row, layers) if layers is not None else None
    return (home.holds(code) or code) if home is not None else code


def _normaliser(layers: Mapping[str, Layer]) -> Callable[[str, str], str | None]:
    """A neighbour's map code spelled the way ITS layer screens it, or None
    where the corpus has no layer for its jurisdiction (see
    :func:`_neighbour_facts`)."""

    def normalise(neighbour_juris: str, raw: str) -> str | None:
        try:
            layer = layers.get(layer_id_for(neighbour_juris))
        except KeyError:
            return None
        if layer is None:
            return None
        code, held = zone_for(layer, raw)
        return held or code

    return normalise


def _across_clear(
    row: Mapping[str, Any], n_edges: int, layers: Mapping[str, Layer] | None
) -> tuple[bool, ...]:
    """Per s4 edge: a street line surely facing none of the zones the lot's
    layer names for its across-the-street setback
    (:func:`flats.geom.neighbour.street_lines_clear`, Portland
    33.130.215.B.1.b). All False without the corpus, without s4's
    ``street_across_json`` (a stage file older than the column: nothing
    read across the street), where the record does not match the edges,
    and where the lot's layer declares no across-the-street list."""
    none = (False,) * n_edges
    raw = row.get("street_across_json")
    if layers is None or not raw:
        return none
    home = _home_layer(row, layers)
    if home is None:
        return none
    rule = next((home.neighbours[c] for c in ACROSS_STREET_CONDITIONS if c in home.neighbours), None)
    if rule is None:
        return none
    across = json.loads(raw)
    if not isinstance(across, list) or len(across) != n_edges:
        return none
    return street_lines_clear(across, rule, str(row.get("jurisdiction")), _normaliser(layers))


def _across_zones(
    row: Mapping[str, Any], n_edges: int, layers: Mapping[str, Layer] | None
) -> tuple[tuple[str, ...] | None, ...]:
    """Per s4 edge: the zones across the street, where every ray across
    found one of the lot's own jurisdiction its layer can spell
    (:func:`flats.geom.neighbour.street_line_zones`); None elsewhere, and on
    every edge without the corpus, without s4's ``street_across_json``, or
    where the record does not match the edges. Read by Oregon City's
    right-of-way stand-in (:meth:`flats.geom.dedication.Rule.standin`)."""
    none: tuple[tuple[str, ...] | None, ...] = (None,) * n_edges
    raw = row.get("street_across_json")
    if layers is None or not raw:
        return none
    across = json.loads(raw)
    if not isinstance(across, list) or len(across) != n_edges:
        return none
    return street_line_zones(across, str(row.get("jurisdiction")), _normaliser(layers))


def _neighbour_facts(row: Mapping[str, Any], layers: Mapping[str, Layer]) -> dict[str, bool]:
    """The three neighbour-zoning facts for one s4 row, or nothing.

    The lot's layer supplies the lists; each neighbour's code is spelled
    the way ITS layer screens it (`zone_for`: that layer's
    ``strip_lowercase_suffix``, then the block an alias ruling names), so
    a Portland ``R5a`` across the line is ``R5`` on Portland's list and
    Fairview's ``FLX`` is ``VC``. A code the layer holds no block for keeps
    its map spelling, so an ``OS`` that is only a zone ruling can still be
    listed. A neighbour in a jurisdiction the corpus has no layer for
    cannot be spelled and counts as unresolved.
    """
    juris = str(row.get("jurisdiction"))
    try:
        home = layers.get(layer_id_for(juris))
    except KeyError:
        home = None
    if home is None or not home.neighbours:
        return {}
    across = json.loads(row["neighbour_zones_json"])
    lines = lines_from_quadfit(across, _normaliser(layers))
    # Traced, and every edge a street edge: a whole block. An empty list is
    # a lot s4 never traced and stays unanswered, and so does an irregular
    # lot, whose edge classes are the guesswork the uniform buffer exists
    # for -- a side line misread as a street there would be read as no line.
    all_street = (
        bool(across)
        and all(edge is None for edge in across)
        and TIER.get(str(row.get("tier"))) in (Tier.clean, Tier.corner)
    )
    return observed_neighbours(lines, home.neighbours, juris, all_street=all_street)


def _neighbour_lines(
    row: Mapping[str, Any], layers: Mapping[str, Layer] | None
) -> tuple[NeighbourLine | None, ...]:
    raw = row.get("neighbour_zones_json")
    if not raw or layers is None:
        return ()
    normalise = _normaliser(layers)
    return tuple(
        None if edge is None else lines_from_quadfit((edge,), normalise)[0]
        for edge in json.loads(raw)
    )


#: The neighbour condition whose relaxing side lets the planted strip off a
#: lot line, per layer, where the code owes the strip line by line by the
#: zone across it. Portland's commercial and employment zones: "There is no
#: minimum setback required from a lot line that abuts an OS, RX, C, E or CI
#: zone", and the 10 ft setback "from a lot line that abuts an RF through
#: RM4, RMP, or IR zone ... must be landscaped to the L3 standard"
#: (33.130.215.B.2.a-b, ``or/multnomah/portland/33.130/33.130.215.txt#L42,L44-L46``;
#: 33.140.210 the same for EX). The zone file states the strip with a 0 ft
#: variant on ``abuts_nonresidential_zone``, which as a lot-level fact needs
#: EVERY line clear, so one residential or unread line kept the strip on all
#: of them; :func:`strip_free_edges` reads it per line (holds-batch-6,
#: rulings.yaml 2026-12-19-portland-strip-owed-per-line).
STRIP_BY_LINE: dict[str, str] = {"or/multnomah/portland": "abuts_nonresidential_zone"}


def strip_free_edges(
    lines: Sequence[NeighbourLine | None],
    home: Layer | None,
    jurisdiction: str,
    zone: str | None,
    n_edges: int,
) -> tuple[bool, ...]:
    """Per edge, whether the planted strip is not owed along it: the layer
    owes its strip line by line (:data:`STRIP_BY_LINE`), the zone's
    ``parking_lot_line_buffer_ft`` drops to 0 on exactly that condition, and
    every sample across the line found a lot of the lot's own jurisdiction
    in a zone on the condition's ``true_for`` list. A street edge, an
    unread or split line, a neighbour in another city or a zone on neither
    list owes the strip (False). Empty -- every line owes -- where the
    readings do not line up with the edges or the layer reads nothing so."""
    if home is None or zone is None or not lines or len(lines) != n_edges:
        return ()
    cond = STRIP_BY_LINE.get(home.layer)
    rule = home.neighbours.get(cond) if cond else None
    block = home.zones.get(zone)
    held = block.values.get(STRIP_FIELD) if block is not None else None
    if rule is None or held is None:
        return ()
    if not any(v.value == 0 and tuple(v.when) == (cond,) for v in held.variants):
        return ()
    clear = frozenset(rule.true_for)
    return tuple(
        line is not None
        and not line.unresolved
        and bool(line.zones)
        and all(j == jurisdiction and z in clear for j, z in line.zones)
        for line in lines
    )


def _park_facts(row: Mapping[str, Any], edges: Sequence[Any], layers: Mapping[str, Layer]) -> dict[str, bool]:
    """``abuts_park`` for one s4 row, or nothing.

    The lot's layer supplies which ORCA unit types are a park; a layer that
    declares no ``parks:`` block answers nothing. A whole block is read off
    the edge classes rather than off the ORCA column -- no lot line, no park
    across one -- on the same trust (a clean or corner lot) the neighbour
    facts put in s4's street classes.
    """
    home = _home_layer(row, layers)
    if home is None or not home.parks:
        return {}
    all_street = (
        all(str(e[4]) == "F" for e in edges)
        and TIER.get(str(row.get("tier"))) in (Tier.clean, Tier.corner)
    )
    raw = row.get("park_across_json")
    across = json.loads(raw) if raw else None
    return observed_parks(across, home.parks, all_street=all_street)


@dataclass(frozen=True, slots=True)
class QuadfitLot:
    """One lot as the bridge hands it to the screen."""

    tlid: str
    jurisdiction: str
    zone: str
    #: The corpus layer for the jurisdiction, or None where
    #: :func:`~flats.encode.port_quadfit.layer_id_for` knows no county for
    #: it -- resolved then as ``jurisdiction_not_encoded``.
    layer_id: str | None
    facts: LotFacts
    observed: Mapping[str, bool]
    #: s4's clustered street directions, the angles an ``axis_required``
    #: zone confines the search to.
    front_bearings: tuple[float, ...]
    #: quadfit's carved envelope; None where s5o left none. What the lot is
    #: fitted on only where FLATS cannot cut its own (:func:`envelope_for`).
    envelope: Any
    #: The taxlot polygon (s4's ``wkb``); None from a row that lacks it.
    lot_geom: Any = None
    #: s4's edges, classed the way :mod:`flats.geom.envelope` cuts them;
    #: None where s4 traced none.
    edges: LotEdges | None = None
    #: The ground s5o's carve overlays take off the lot (``carve_wkb``);
    #: None where none touches it.
    carve: Any = None
    #: The carves with no flag twin this lot touches
    #: (:func:`flats.rules.resource_overlays.crossings_on`), named with what
    #: their code asks of a drive across them when the plan touches the
    #: carve (:func:`plan_on_carve_checked`, FOLLOWUPS 206).
    carved_by: tuple[str, ...] = ()
    #: The lot ground beyond 200 ft of the named streets, where the code
    #: asks for the dwelling within that reach (``reach_off_wkb``,
    #: :mod:`flats.geom.named_street`); taken off like the carve. None
    #: elsewhere.
    reach_off: Any = None
    #: The Springwater Corridor's 20 ft strip along the lot lines that abut
    #: it (PCC 33.537.130, :func:`flats.geom.springwater.strip`); taken off
    #: like the carve, and the drawn plan checked clear of it. None where
    #: the lot does not abut the corridor or could not be measured.
    corridor_off: Any = None
    #: Somebody else's road or driveway on the lot (FOLLOWUPS 336,
    #: :mod:`flats.geom.others_way`): why the lot is held, what came off it,
    #: and the strip nothing stands on where the code keeps the lot line.
    others_way: others_way.Reading = others_way.NONE
    #: The permit flags for the state's 100 ft from a stream, river or lake
    #: held off :attr:`LotFacts.resource_permits` for the plan drawn to settle
    #: (:mod:`flats.ingest.stream_setback`, FOLLOWUPS 349).
    stream_setback: tuple[str, ...] = ()
    #: The plan district whose vehicle-area location rules the drawn plan is
    #: measured against (:mod:`flats.geom.pdx_plan_parking`: Gateway "GA",
    #: East Corridor "EC"; :mod:`flats.geom.pdx_plan_rules`: the smaller
    #: districts by ``PLDIST``), "" elsewhere; :func:`plan_parking_checked`.
    plan_parking: str = ""
    #: The ground too steep to build or park on (:func:`with_steep`, Steph
    #: 2026-10-04): taken off the envelope and the court's ground like the
    #: carve, but not off the yard an outdoor area may use -- a code's open
    #: space may slope. None where nothing measured it or none is steep.
    steep: Any = None
    #: Where a rear alley runs, per rear line
    #: (:func:`flats.geom.alley.rear_cover_runs`); empty where the alley is
    #: not at the rear or nothing measured it. :func:`screen_lot` measures
    #: the run behind each envelope from it where the alley runs only PART of
    #: the line, and reads it for which way the court faces on every one.
    rear_runs: tuple[Any, ...] = ()
    #: The zones quadfit read across each line; None marks a street edge.
    #: Empty where no line-by-line zoning record was available.
    neighbour_lines: tuple[NeighbourLine | None, ...] = ()
    #: Per edge of :attr:`edges`, whether the planted strip is read as NOT
    #: owed along it (:func:`strip_free_edges`): a line read wholly across
    #: zones the code owes no strip beside. Empty where the strip is not
    #: owed line by line, or nothing read the lines -- every line owes.
    strip_free: tuple[bool, ...] = ()
    #: The outlines of the public or institutional lots beside the lot
    #: (:func:`with_public_beside`), an empty geometry where none is; None
    #: where nothing measured them. :func:`flats.geom.lot_line_buffer.checked`
    #: owes a buffer across such a lot's line whatever its zone.
    public_beside: Any = None
    #: The same lot read without the street lines only a private drive
    #: makes (:func:`drive_reading`): :func:`screen_lot` screens both and
    #: keeps the worse answer -- the better where ``second_better``. None
    #: where no drive's standing is in doubt.
    second: "QuadfitLot | None" = None
    #: The applicant chooses between the two readings (``private_drives.
    #: access_choice``), so :func:`screen_lot` keeps the better.
    second_better: bool = False
    #: Set only on the further screens of a lot held on its drive's spot:
    #: the plan is stood where its drive clears (:class:`flats.ingest.
    #: drive_elsewhere.DriveTry`, FOLLOWUPS 318). None on every row's own lot
    #: and on every answer kept.
    drive_try: drive_elsewhere.DriveTry | None = dataclasses.field(default=None, compare=False, repr=False)
    #: The one reading of the lot's lines and its driveway's street to screen
    #: it on; None screens every one and keeps the worse
    #: (:func:`flats.ingest.each_reading.checked`).
    only_line: each_reading.LineReading | None = None
    #: Set where this lot IS the reading without a freeway line the code
    #: says is no street (:func:`limited_reading`, ``replace``): which line,
    #: in words. :func:`screen_lot` holds such a lot where its envelope is
    #: s5o's, cut with the line as a street line. Empty on every other lot.
    limited_replaced: str = ""
    #: Lines the car may come in from that are not front lot lines: a
    #: private road the code does not count as a street for the yards
    #: (Steph, 2026-09-30), as ``(x1, y1, x2, y2)``; and their directions,
    #: which the court beside the building is searched at. Empty on every
    #: other lot.
    access: tuple[tuple[float, float, float, float], ...] = ()
    access_bearings: tuple[float, ...] = ()
    #: Each street frontage's own driveway spacing
    #: (:data:`flats.geom.driveway_spacing.FrontageAt`,
    #: :func:`with_driveway_spacing`): what a drive drawn at a known spot is
    #: read on (:mod:`flats.ingest.side_drive`). Empty where nothing read it.
    driveway_spacing_at: tuple[Any, ...] = ()
    #: Each street line on a state highway, with the highway's words
    #: (:mod:`flats.ingest.state_highway`): a drive opening on one is held.
    state_highway_at: tuple[state_highway.HighwayAt, ...] = ()
    #: How far inside the street lot lines a sidewalk easement is taken to
    #: reach, at its worst (:func:`with_sidewalk_easement`): every street
    #: setback is measured from there. None where the code asks nothing of
    #: one, or nothing was read.
    sidewalk_easement_ft: float | None = None
    #: The lot has street lines and every one is a private road or drive
    #: (:func:`back_lot_of`): no frontage on a public street, a "back lot"
    #: where the code writes its own standards for one
    #: (:data:`BACK_LOT_CODES`, :func:`back_lot_checked`).
    back_lot: bool = False
    #: Every street line of the lot is private -- a private road or drive, or
    #: a street run on a private lot of the taxlot fabric (a tract) -- in a
    #: place whose code caps the homes a private street may serve
    #: (:func:`flats.geom.private_street.private_only`,
    #: :func:`private_street_homes_checked`). False elsewhere.
    private_street_only: bool = False
    #: The ground of other districts this lot lies in, where the maps put it
    #: in more than one (:mod:`flats.geom.split_zone`,
    #: :func:`with_split_zones`); empty on a lot in one.
    split: split_zones.Split = split_zones.Split()
    #: The traced districts that answered this lot while a real piece of it
    #: lies across their line (:func:`drawn_edges`, FOLLOWUPS 188); empty on
    #: a lot wholly on one side of every line.
    drawn_edges: tuple[DrawnEdge, ...] = ()
    #: What Portland's Centers Main Street overlay, pattern areas and
    #: historic resources say about the lot (:mod:`flats.geom.pdx_overlays`,
    #: FOLLOWUPS 78); None where nothing read it.
    pdx_overlays: pdx.Reading | None = None
    #: Whether the lot lies outside public sewer service (Steph 2026-11-10,
    #: :mod:`flats.geom.sewer`); None where nothing read it.
    sewer: sewer.Reading | None = None
    #: The lot's ground classes for the six-step cap (``ground_class``,
    #: ``alt_ground_class``; :func:`flats.ingest.foundation_cap.with_classes`);
    #: None where the run gave none -- unread, the conservative case.
    foundation_classes: tuple[str | None, str | None] | None = None
    #: Whether this is the side-door lot (:func:`side_doors`) of a sideways
    #: reading :func:`side_door_checked` shows in place of a street-facing
    #: plan RED on its fit, that plan having missed on its court with its
    #: building strip standing (:func:`court_short`), set on the rectangle's
    #: answer (:func:`side_court_marked`): the swap changes the reason shown,
    #: not what the L and parallel courts are asked (rel22 move read,
    #: finding A; FOLLOWUPS 298). False on every other lot.
    side_court_short: bool = False
    #: The lot's code's clear-vision areas (``Layer.clear_vision``,
    #: FOLLOWUPS 161; :mod:`flats.geom.sight_triangle`); None where no layer
    #: was in hand or the layer declares none -- nothing is then checked.
    clear_vision: Any = None
    #: How many of the lot's street lines the dedication's jog reading
    #: (FOLLOWUPS 158, :func:`flats.geom.dedication.measure` ``jogs``) read as
    #: across the street (``road_jogs_json``); 0 where none or nothing
    #: measured. A mark for the bound (:func:`marks_checked`), read nowhere
    #: else.
    road_jogs: int = 0
    #: Whether the hose's searches (:func:`fire_checked`) pass over a placement
    #: whose court only the full width of a silent code's front yard holds
    #: (:data:`BEHIND_FRONT`). Off on the second look
    #: :func:`foundation_checked` takes at a plan that went RED after one was
    #: passed over (:mod:`flats.ingest.hose_yard`, FOLLOWUPS 329).
    hose_full_width: bool = True
    #: Whether the search for flatter ground (:func:`flats.ingest.flatter.
    #: flatter_checked`) may stand a plan elsewhere. Off on the second look
    #: :func:`foundation_checked` takes at a plan it moved that is not GREEN
    #: after the checks that follow (FOLLOWUPS 370).
    flatter_ground: bool = True
    #: What the lot's shape says about the flag-lot fact its city's entry in
    #: ``flats/config/flag_lot.yaml`` names (:func:`flats.geom.flag_lot.shape_record`):
    #: the answer's kind, the test that settled it and, where measured, the
    #: pole's width and length and the body's area. None where no entry reads
    #: the lot (FOLLOWUPS 247).
    flag_shape: dict[str, Any] | None = None
    #: ``"<home layer> <map code>"`` where the lot is a ``zone: map`` pocket
    #: (land a city annexed that keeps the county's zoning) measured under
    #: the other layer's district (:func:`map_pocket_home`); None otherwise.
    map_pocket: str | None = None
    #: The searches already built on this lot's ground, each handed back only
    #: for the exact ground and angles it was built on. Every ``replace`` of
    #: the lot carries the same ones; no other lot does.
    searches: Searches = dataclasses.field(default_factory=Searches, compare=False, repr=False)


def carved_rear_ft(row: Mapping[str, Any], observed: Mapping[str, bool]) -> float | None:
    """The rear strip s5 cut off this lot's envelope, in feet.

    s5 records what it cut per edge class (``env_setbacks_json``: F, R, S
    and A, the alley). The court sits behind the building, against the
    rear line -- an alley where the lot has one at the rear (the alley edge
    is the rear lot line, and takes its own cut), the rear edge otherwise.
    ``None`` from a stage file written before s5 recorded its cuts, or a
    lot s5 never traced: the screen then charges the court as though the
    envelope was cut with the corpus's own number, as it did before
    2026-09-22.
    """
    raw = row.get("env_setbacks_json")
    if not raw:
        return None
    cuts = json.loads(raw)
    if not isinstance(cuts, dict):
        return None
    key = "A" if observed.get("alley_at_rear") else "R"
    return _finite(cuts.get(key))


#: s4's edge class letter -> the class :mod:`flats.geom.envelope` cuts by.
#: ``A`` is absent: an alley edge is rear or side by its bearing
#: (:func:`flats.geom.alley.alley_lines`), with the alley flag set.
_EDGE_CLASS: dict[str, EdgeClass] = {
    "F": EdgeClass.front,
    "R": EdgeClass.rear,
    "S": EdgeClass.side,
}


def lot_edges(
    row: Mapping[str, Any],
    geom: Any = None,
    corridors: Sequence[Corridor] = (),
    layers: Mapping[str, Layer] | None = None,
) -> LotEdges | None:
    """s4's edge record as the envelope reads it, or None where s4 traced none.

    The class letters map one to one, but for the alley: s4 records it as
    ``A`` whatever side of the lot it runs along, and the corpus holds the
    alley rules per line (``alley_at_rear`` on the rear setback,
    ``setback_alley_side_ft`` for the side), so the edge is named rear or
    side by the same bearing test the alley facts use and carries the flag.

    With the corridor maps in hand, a street edge read surely off every Map
    130-1 stretch serving the lot carries ``off_corridor``
    (:func:`flats.geom.corridor.off_corridor_lines`), for
    ``setback_street_off_corridor_ft``. Without them no edge does. A street
    edge read on a scenic corridor serving the lot carries ``on_scenic``
    (:func:`flats.geom.corridor.on_line_maps`), for
    ``setback_scenic_corridor_ft``, on the same terms.

    With the corpus in hand and s4's ``street_across_json`` on the row, a
    street edge whose every ray across the street found a zone the lot's
    layer does not name for its across-the-street setback carries
    ``across_clear`` (:func:`_across_clear`), for
    ``setback_street_across_nonresidential_ft``. Without either, no edge does.
    """
    raw = json.loads(row.get("edges_json") or "[]")
    if not raw:
        return None
    bearings = tuple(float(b) for b in json.loads(row.get("front_bearings_json") or "[]"))
    named = iter(alley_lines(raw, bearings))
    # Where along each alley edge the alley runs (FOLLOWUPS 3(e)); "" on an
    # alley edge with none on record, so the envelope vouches for no stretch.
    cover = _cover(row, raw) or [None] * len(raw)
    off = off_corridor_lines(raw, _layer_id(row), corridors) if corridors else (False,) * len(raw)
    # The scenic corridor setback reaches a lot in the Scenic Resource zone
    # only (PCC 33.480.035): a lot s5o answered clear of the overlay is not
    # read; one with no answer is, the tight side.
    in_scenic = not _answered(row.get(SCENIC_COLUMN)) or _is_true(row.get(SCENIC_COLUMN))
    scenic = (
        on_line_maps(raw, _layer_id(row), corridors, "scenic_corridor")
        if corridors and in_scenic
        else (False,) * len(raw)
    )
    clear = _across_clear(row, len(raw), layers)
    facing = _across_zones(row, len(raw), layers)
    # Each street line's class rank off the city's TSP map
    # (:func:`with_local_street`); none where no map serves the lot.
    ranks = json.loads(row.get("street_ranks_json") or "[]")
    if len(ranks) != len(raw):
        ranks = [None] * len(raw)
    # The same off a map read only for a through lot's two ends.
    end_ranks = json.loads(row.get("through_ranks_json") or "[]")
    if len(end_ranks) != len(raw):
        end_ranks = [None] * len(raw)
    # Each street line's measured half-width and class for the right-of-way a
    # lot gives up (:func:`with_local_street`), looked up by the line's
    # coordinates so a second reading of the lot finds its remaining lines.
    widths = {dedication.key(*m[:4]): m for m in json.loads(row.get("road_widths_json") or "[]")}
    # The named street each street line lies on (:func:`with_street_names`),
    # looked up the same way.
    names = {dedication.key(*m[:4]): m[4] for m in json.loads(row.get("street_names_json") or "[]")}
    # The transit each street line's street carries (:func:`with_street_transit`),
    # looked up the same way.
    transit = {
        dedication.key(*m[:4]): m[4] for m in json.loads(row.get("street_transit_json") or "[]")
    }
    # The gap across the street from each street line to the first private
    # lot (:func:`with_row_gaps`, FOLLOWUPS 239), looked up the same way.
    row_gaps = {dedication.key(*m[:4]): m[4] for m in json.loads(row.get("row_gaps_json") or "[]")}
    # Which street lines are on a public way (ZDO 1005.02(L)'s "public,
    # County or state road"); none where s4 recorded no kinds.
    kinds = _street_kinds(row) or []
    if len(kinds) != len(raw):
        kinds = [None] * len(raw)
    # Whether a front door may face a line only a private drive makes
    # (:attr:`Edge.door_street`): where the lot's code counts the drive the
    # lot abuts as a street for it; never one on other land or through the
    # lot; and not where no code was read -- unless no public street serves
    # the lot (below).
    home = _home_layer(row, layers) if layers is not None else None
    drives_face = home is not None and home.private_drives is not None and home.private_drives.faces_doors
    edges: list[Edge] = []
    for (x1, y1, x2, y2, letter), stretch, off_line, scenic_line, clear_line, rank, end_rank_, kind, faces in zip(
        raw, cover, off, scenic, clear, ranks, end_ranks, kinds, facing, strict=True
    ):
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
        road = widths.get(dedication.key(x1, y1, x2, y2)) if letter == STREET_CLASS else None
        if letter == ALLEY_CLASS:
            cls = EdgeClass.rear if next(named) == "rear" else EdgeClass.side
        else:
            cls = _EDGE_CLASS[str(letter)]
        edges.append(
            Edge(
                x1,
                y1,
                x2,
                y2,
                length_ft=math.hypot(x2 - x1, y2 - y1),
                bearing_deg=bearing_deg(x1, y1, x2, y2),
                cls=cls,
                alley=letter == ALLEY_CLASS,
                cover=(stretch or "") if letter == ALLEY_CLASS else None,
                off_corridor=bool(off_line),
                on_scenic=bool(scenic_line),
                across_clear=bool(clear_line) and letter == STREET_CLASS,
                street_rank=int(rank) if rank is not None and letter == STREET_CLASS else None,
                through_rank=(
                    int(end_rank_) if end_rank_ is not None and letter == STREET_CLASS else None
                ),
                half_width_ft=None if road is None or road[4] is None else float(road[4]),
                row_gap_ft=(
                    _finite(row_gaps.get(dedication.key(x1, y1, x2, y2)))
                    if letter == STREET_CLASS
                    else None
                ),
                road_private=False if road is None else not bool(road[5]),
                road_names=None if road is None or road[6] is None else tuple(str(n) for n in road[6]),
                street_name=names.get(dedication.key(x1, y1, x2, y2)) if letter == STREET_CLASS else None,
                street_transit=(
                    transit.get(dedication.key(x1, y1, x2, y2)) if letter == STREET_CLASS else None
                ),
                road_classes=() if road is None else tuple(sorted((road[7] or {}).items())),
                road_stretches=(
                    () if road is None or len(road) < 9 else tuple(sorted((road[8] or {}).items()))
                ),
                across_zones=faces if letter == STREET_CLASS else None,
                public_road=letter == STREET_CLASS and kind == "street",
                door_street=not (
                    letter == STREET_CLASS
                    and kind in DRIVE_STREET_KINDS
                    and (kind in DOUBTFUL_STREET_KINDS or not drives_face)
                ),
            )
        )
    # Where no public street serves the lot, the private drive it abuts is
    # its street for the doors (Steph 2026-11-28, rulings
    # 2026-11-28-private-drive-is-the-street-for-doors), the drive s4 doubts
    # (:data:`DOUBTFUL_STREET_KINDS`) too: :func:`drive_reading` screens such
    # a lot without those lines as well and keeps the worse, so the doubt
    # still holds it out of GREEN (every such lot was yellow in run 134).
    if not any(
        letter == STREET_CLASS and kind not in DRIVE_STREET_KINDS
        for (*_xy, letter), kind in zip(raw, kinds, strict=True)
    ):
        edges = [
            dataclasses.replace(e, door_street=True) if kind in DRIVE_STREET_KINDS and not e.door_street else e
            for e, kind in zip(edges, kinds, strict=True)
        ]
    hull = geom.convex_hull.area if geom is not None else 0.0
    return LotEdges(
        tier=TIER.get(str(row.get("tier")), Tier.irregular),
        edges=tuple(edges),
        front_bearings=bearings,
        frontage_ft=_finite(row.get("frontage_ft")) or 0.0,
        convexity=geom.area / hull if hull else 1.0,
        rear_lines=rear_lines_of(row),
    )


def rear_lines_of(row: Mapping[str, Any]) -> tuple[tuple[float, float, float, float], ...]:
    """s4's imaginary rear lot lines (``rear_lines_json``), or none."""
    raw = row.get("rear_lines_json")
    if not isinstance(raw, str) or not raw:
        return ()
    try:
        got = json.loads(raw)
    except ValueError:
        return ()
    return tuple(
        (float(a), float(b), float(c), float(d))
        for a, b, c, d in (line[:4] for line in got if isinstance(line, list) and len(line) >= 4)
    )


def _yard(rules: ZoneResolution, name: str) -> float | None:
    """One yard as the envelope cuts it: zero where the code exempts it, the
    number where it states one, None where it states none."""
    if name in set(rules.exempted):
        return 0.0
    got = rules.get(name)
    if isinstance(got, bool) or not isinstance(got, (int, float)):
        return None
    return float(got)


def setbacks_for(
    rules: ZoneResolution,
    plain: ZoneResolution | None = None,
    alleyed: ZoneResolution | None = None,
    *,
    depth_rear_ft: float | None = None,
) -> Setbacks | None:
    """The yards these rules resolve, as the envelope cuts them.

    None where the front, side or rear is not a number: the screen reports
    that lot UNKNOWN on the missing yard anyway, and the envelope it is
    fitted on stays quadfit's rather than one cut with a guess. A yard the
    code EXEMPTS is a number -- zero: the standard does not exist here
    (Portland's rear setback where the rear line is an alley). A combined
    side-yard minimum wider than two single sides is split evenly between
    them -- the fit measures the width between the two, and that width is
    the same however the total is divided.

    A side line on an alley, where the code states no alley-side setback,
    takes the larger of the side and the rear: Gresham, Oregon City and
    Wilsonville define the alley line as a rear lot line, and s5 cuts it at
    the rear for that reason. A city that waives it says so in
    ``setback_alley_side_ft``.

    ``plain`` is the same lot and design resolved with ``alley_at_rear``
    False, handed over where ``rules`` hold it True and the lot has a rear
    line off the alley (:func:`envelope_for`). Its rear setback is the
    ordinary one, for that line; ``rules``' rear -- the alley's variant,
    exempt or a number -- goes to :attr:`Setbacks.alley_rear_ft`, for the
    rear edges on the alley. Where the two agree nothing is split. Where
    ``plain`` states no rear number the line off the alley has none, and the
    answer is None like any other yard without one.

    ``alleyed`` is the other way round: the same lot and design resolved
    with ``alley_at_rear`` True, handed over where ``rules`` hold it False
    because the alley runs only PART of the rear line (:func:`envelope_for`).
    ``rules``' rear stays the ordinary one; ``alleyed``'s goes to
    :attr:`Setbacks.alley_rear_ft`, which the envelope cuts along the
    stretches s4's cover found the alley on and nowhere else
    (:func:`flats.geom.envelope._pieces`). Where ``alleyed`` states no rear
    number, or the same one, nothing is split: every rear line keeps the
    ordinary rear, the answer before 2026-09-29.
    """

    def number(name: str) -> float | None:
        return _yard(rules, name)

    front, side, rear = (number(f"setback_{c}_ft") for c in ("front", "side", "rear"))
    if front is None or side is None or rear is None:
        return None
    # ZDO 1005.02(L): a side or rear yard that says "See 1005.02(L)" is
    # stated EQUAL TO the north separation, the answer a reader that knows no
    # bearing must take on every line. The envelope cuts each line by the way
    # it faces instead (:mod:`flats.geom.bearing`), so the stand-in gives way
    # to what its own sentence floors it at -- RCHDR's 20 ft rear, its 15 ft
    # side -- or to nothing.
    north = number("setback_north_ft") or 0.0
    east_west = number("setback_east_west_ft") or 0.0
    if north > 0 or east_west > 0:
        side = _stand_in(rules, "setback_side_ft", side)
        rear = _stand_in(rules, "setback_rear_ft", rear)
    total = number("setback_side_total_ft")
    if total is not None:
        side = max(side, total / 2)
    # The larger of two unequal side yards (Milwaukie 19.301.5.A, Steph
    # 2026-11-18): on one side lot line, which one the caller chooses
    # (:func:`larger_side_choices`); the height plane added once.
    larger = larger_side_yard_ft(rules)
    side_larger = None if larger is None or larger <= side else larger
    alley_side = number("setback_alley_side_ft")
    street_side = number("setback_street_side_ft")
    # The smaller street side yard where the drive uses another street (Canby
    # 16.18.030.D.1), only on :func:`street_side_drive_checked`'s second
    # screen, which keeps its answer only where the drawn drive does.
    no_drive = number("setback_street_side_no_drive_ft") if _STREET_SIDE_NO_DRIVE.get() else None
    if no_drive is not None and street_side is not None and no_drive < street_side:
        street_side = no_drive
    # The street line off a mapped corridor (Portland Map 130-1): the zone's
    # one number for a street lot line off the stretch. Passed only where the
    # zone states no street-side setback -- then it stands in for the front
    # number on any street line, which is what it is; beside a street-side
    # number it would have to say which of the two it replaces, and it is
    # dropped rather than guessed (every street line keeps its class's).
    off_corridor = number("setback_street_off_corridor_ft") if street_side is None else None
    # The side alley line's default is the rear as ``rules`` read it, the
    # same whether or not a rear line off the alley splits the rear below.
    alley_side_ft = max(side, rear) if alley_side is None else alley_side
    alley_rear: float | None = None
    if plain is not None:
        ordinary = _yard(plain, "setback_rear_ft")
        if ordinary is None:
            return None
        if ordinary != rear:
            alley_rear, rear = rear, ordinary
    elif alleyed is not None:
        on_alley = _yard(alleyed, "setback_rear_ft")
        if on_alley is not None and on_alley != rear:
            alley_rear = on_alley
    # The street line across from no residential zone (Portland
    # 33.130.215.B.1.b): the zone's plain street row, on a line off the
    # corridor whose every ray across the street was read clear. Passed on
    # the same terms as the off-corridor number, which it refines.
    clear = (
        number("setback_street_across_nonresidential_ft")
        if street_side is None and off_corridor is not None
        else None
    )
    return Setbacks(
        front_ft=front,
        side_ft=side,
        rear_ft=rear,
        depth_rear_ft=depth_rear_ft,
        street_side_ft=street_side,
        alley_side_ft=alley_side_ft,
        street_off_corridor_ft=off_corridor,
        # The scenic corridor setback (Portland 33.480.040.B.2.a): a minimum
        # on a street line read on a scenic corridor, beside whatever the
        # line takes (:meth:`flats.geom.envelope.Setbacks._plain`).
        scenic_corridor_ft=number("setback_scenic_corridor_ft"),
        alley_rear_ft=alley_rear,
        street_clear_ft=clear,
        north_ft=north,
        east_west_ft=east_west,
        north_street_credit_ft=number("setback_north_street_credit_ft") or 0.0,
        side_larger_ft=side_larger,
    )


def larger_side_choices(lot: QuadfitLot, rules: ZoneResolution) -> tuple[int | None, ...]:
    """Which side lot line may take the larger of two unequal side yards
    (``setback_side_larger_ft``; Milwaukie 19.301.5.A, "one side yard shall
    be at least 5 ft and one side yard shall be at least 10 ft").

    ``(0, 1)`` where the rules state one and the lot's side lines fall in
    two: the code leaves the choice to the builder, so an envelope is cut
    each way and the better answer kept (Steph 2026-11-18, rulings.yaml
    2026-11-18-milwaukie-side-yards-5-and-10). ``(None,)`` everywhere else:
    no larger yard, or a lot whose side lines do not fall in two, where the
    envelope lays the larger yard on every side line."""
    if lot.edges is None or lot.edges.tier not in (Tier.clean, Tier.corner):
        return (None,)
    setbacks = setbacks_for(rules)
    if setbacks is None or setbacks.side_larger_ft is None:
        return (None,)
    return (0, 1) if len(side_lines(lot.edges)) == 2 else (None,)


def _stand_in(rules: ZoneResolution, name: str, held: float) -> float:
    """The yard ``name`` comes to where the envelope cuts by bearing: its
    floor where it is stated equal to a bearing field, else ``held``."""
    got = rules.values.get(name)
    if getattr(got, "same_as", None) not in BEARING_FIELDS:
        return held
    return float(getattr(got, "floor_ft", None) or 0.0)


def _bearing_rear_cut(edges: LotEdges, setbacks: Setbacks, lot: Any, at_least: float) -> float:
    """The strip a lot's rear lines lost, where the envelope was also cut by
    bearing: on each rear line the larger of ``at_least`` (the class yard the
    envelope took) and the depth of the sweep square to it, and the smallest
    of those over the rear lines -- the court is charged against the least
    the envelope gave up (never larger than the legal envelope). A lot with
    no rear line reports ``at_least``."""
    depths = []
    for e in edges.edges:
        if e.cls is not EdgeClass.rear:
            continue
        depths.append(max(at_least, _swept_depth(e, setbacks, lot)))
    return min(depths) if depths else at_least


def _swept_depth(edge: Edge, setbacks: Setbacks, lot: Any) -> float:
    """How deep :func:`flats.geom.bearing.bearing_cut` reaches square to one
    straight line: the north separation times the share of the line facing
    north, the east-west one times the share facing east or west."""
    length = math.hypot(edge.x2 - edge.x1, edge.y2 - edge.y1)
    if length <= 0 or lot is None:
        return 0.0
    # The outward normal: the side of the midpoint that is off the lot.
    ux, uy = (edge.y2 - edge.y1) / length, -(edge.x2 - edge.x1) / length
    mx, my = (edge.x1 + edge.x2) / 2, (edge.y1 + edge.y2) / 2
    import shapely

    if lot.contains(shapely.Point(mx + 0.5 * ux, my + 0.5 * uy)):
        ux, uy = -ux, -uy
    road = edge.public_road and edge.cls in (EdgeClass.front, EdgeClass.street_side)
    north = (
        max(0.0, setbacks.north_ft - setbacks.north_street_credit_ft) if road else setbacks.north_ft
    )
    east_west = 0.0 if road else setbacks.east_west_ft
    out = 0.0
    tn = setbacks.true_north_deg
    for az in {0.0} if tn is None else {0.0, tn}:
        r = math.radians(az)
        facing_north = ux * math.sin(r) + uy * math.cos(r)
        facing_east = ux * math.cos(r) - uy * math.sin(r)
        out = max(out, north * max(0.0, facing_north), east_west * abs(facing_east))
    return out


@dataclass(frozen=True, slots=True)
class Envelope:
    """The ground one design is fitted on, and where it came from."""

    geom: Any
    #: The rear strip this envelope lost when that is not the resolved rear
    #: setback (:attr:`LotFacts.envelope_rear_ft`); None when it is.
    rear_cut_ft: float | None
    #: ``flats`` -- cut here from the corpus's resolved setbacks;
    #: ``quadfit`` -- s5o's, where FLATS could not cut its own.
    source: str
    setbacks: Setbacks | None = None
    #: Where the parking court may stand (FOLLOWUPS 33): the lot cut by
    #: every yard but the rear, the carve taken off too -- the envelope plus
    #: the rear strip the screen credits the court with
    #: (:func:`flats.score.screen._court_beyond_rear`). Where the envelope
    #: is s5o's, no yard is known and the lot less the carve stands in: the
    #: court at least stays on the lot. None without a lot polygon.
    ground: Any = None
    #: Whether :attr:`ground` was cut from the yards the corpus resolved
    #: (FOLLOWUPS 33(c)). False where the envelope is s5o's and FLATS could
    #: not name the yards (no taxlot or edges, a landlocked lot, a yard with
    #: no number): the court's ground is then the lot less the carve, which
    #: lets the court stand in a front or side yard, so the screen holds the
    #: lot out of GREEN on it (:attr:`flats.score.screen.LotFacts.
    #: court_ground_unread`).
    yards_read: bool = True
    #: :attr:`ground` with the SIDE yards open to the court too, less the
    #: planted strip: where the column of a plan stood endwise to the rear
    #: alley may stand (:func:`_endwise_plan`), its court running toward a
    #: side line. Only where the code lets parking and its court into a side
    #: yard (``parking_side_yard_allowed`` ``lane_and_court``) on a lot with
    #: a rear alley whose back-out it states; None anywhere else.
    side_ground: Any = None

    @property
    def court_in_unread_yards(self) -> bool:
        """Whether the court may stand in a yard nobody read: the yards are
        unread AND there is a ground past the envelope. With no ground (no
        lot polygon) the court is held inside s5o's envelope itself
        (:meth:`flats.fit.rectangle.Fitter._over_cells` is 0), which already
        keeps out of every yard s5o cut."""
        return not self.yards_read and self.ground is not None and not self.ground.is_empty

    @property
    def sqft(self) -> float:
        return 0.0 if self.geom is None or self.geom.is_empty else float(self.geom.area)


def rear_off_alley(edges: LotEdges | None) -> bool:
    """Whether this lot has a rear edge on the alley AND a rear edge off it
    -- two rear lines the rules' one rear setback cannot both describe
    (FOLLOWUPS 12(b)): a corner lot's line opposite the side street, the
    second leg of a jogged rear. Read on the edges as the envelope is cut,
    after a named front has turned the line opposite the side street into a
    side (:func:`flats.geom.corner.name_front`)."""
    if edges is None:
        return False
    rear = [e for e in edges.edges if e.cls is EdgeClass.rear]
    return any(e.alley for e in rear) and any(not e.alley for e in rear)


def part_rear_alley(lot: QuadfitLot) -> bool:
    """Whether this lot's rear alley runs only PART of its rear line and the
    envelope can cut that line stretch by stretch (FOLLOWUPS 3, Steph's
    careful reading of 2026-09-28): s4 names a rear line an alley line, the
    registry's ``alley_at_rear`` is off because the cover does not vouch for
    the whole line, the lot is cut with per-edge strips, and the cover
    vouches for at least one stretch of a rear alley edge. A tier C lot is
    shrunk uniformly by its largest yard, and there is no stretch to cut; a
    lot with no cover on record has no stretch either, and keeps the
    ordinary rear on the whole line, the court charged against it."""
    if not lot.facts.alley_at_rear or lot.facts.alley_rear_whole or lot.edges is None:
        return False
    if lot.edges.tier not in (Tier.clean, Tier.corner):
        return False
    return any(
        e.alley and e.cls is EdgeClass.rear and e.cover and cover_stretches(e.length_ft, e.cover)
        for e in lot.edges.edges
    )


def dedicated(edges: LotEdges, rules: ZoneResolution, zone: str | None = None) -> LotEdges:
    """``edges`` with each street line carrying the strip its lot gives up
    there (:attr:`Edge.dedication_ft`), where the lot's code states a
    distance to centre line (:func:`flats.geom.dedication.rule_of`):
    Washington County's dedication (CDC 302-2.14 C(1)) and Oregon City's
    (16.12.011.B), Sherwood's, King City's and Milwaukie's added setbacks
    (16.106.030 D, 16.80.060 A, 19.501.2.A). Unchanged otherwise.

    The strip is the distance for the line's street -- by its class, or its
    name where the code lists streets -- less the measured half-width, never
    below zero; an unmeasured line gives up the whole distance and an unread
    class or name takes the deepest the zone states. A line on a private
    road gives up nothing.

    Where the code keys the distance to the plan designation of the land on
    both sides too (Oregon City Table 16.12.016), the lot's ``zone`` and the
    zones across the street stand in for it (:meth:`dedication.Rule.
    standin`, Steph 2026-10-14) and the narrower answer is taken; the lot
    is flagged for it (:func:`road_standin_checked`).

    Where the code sets a special setback on arterials (Wilsonville
    4.177(.02)C.3), each line carries the least yard it takes behind its new
    lot line too (:attr:`Edge.yard_floor_ft`, :meth:`dedication.Rule.
    yard_floor`)."""
    rule = dedication.rule_of(rules)
    if rule is None:
        return edges
    out = []
    for e in edges.edges:
        if e.alley or e.cls not in (EdgeClass.front, EdgeClass.street_side) or e.road_private:
            out.append(e)
            continue
        need = _line_need(rule, e, zone)[0]
        strip = dedication.depth_ft(need, e.half_width_ft)
        # The new lot line's distance from the centre line, for an arterial
        # special setback (:meth:`dedication.Rule.yard_floor`): an unmeasured
        # line is read as standing on the centre line, so the strip is all.
        from_centre = max(e.half_width_ft or 0.0, 0.0) + strip
        floor = rule.yard_floor(dict(e.road_classes), from_centre)
        out.append(dataclasses.replace(e, dedication_ft=strip, yard_floor_ft=floor))
    return dataclasses.replace(edges, edges=tuple(out))


def _sidewalk_shift_ft(rules: ZoneResolution, name: str, depth_ft: float) -> float:
    """How far :func:`flats.geom.sidewalk.easement_shifted` moved the yard
    ``name`` for a sidewalk easement ``depth_ft`` deep: ``depth_ft`` where it
    did (the code's own figure kept as ``shadowed``), else 0."""
    held = rules.values.get(name)
    if held is None or held.shadowed is None:
        return 0.0
    value, own = held.value, held.shadowed
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (value, own)):
        return 0.0
    return depth_ft if abs((float(value) - float(own)) - depth_ft) < 1e-6 else 0.0


def sidewalk_in_strip(
    edges: LotEdges, setbacks: Setbacks, rules: ZoneResolution, depth_ft: float | None
) -> LotEdges:
    """``edges`` (already :func:`dedicated`) with the road strip of each
    street line shortened by the worst-case sidewalk easement the line's yard
    already stands behind, so the two are not stacked.

    Both are measured inward from the same street lot line. The easement
    (Gresham Table 4.0131 note 1, taken at its worst, :mod:`flats.geom.
    sidewalk`) is assumed to run ``depth_ft`` deep from it, and the yard is
    measured from its inner edge; the dedication (GDC A5.409, Table A5.501)
    hands over a strip to the full right-of-way, whose cross section holds
    the sidewalk (every class but the Minor Access Street prints one), and
    the yard is measured from the new line. The setback runs from whichever
    line is nearer the house, so the building stands ``yard + max(strip,
    easement)`` off the old line, never ``yard + strip + easement``: where the
    strip is deeper the assumed easement lies wholly inside it, and where
    the easement is deeper it reaches only that much past the new line
    (behind-ground-392, 2026-12-05). The strip itself, and the lot area it
    takes (:func:`dedicated_sqft`), are untouched.

    Only on a line whose yard is the class's own shifted figure: a corridor,
    scenic or arterial floor that replaced it carries no easement, and that
    line keeps its whole strip (conservative)."""
    if not depth_ft:
        return edges
    shift = {
        EdgeClass.front: _sidewalk_shift_ft(rules, "setback_front_ft", depth_ft),
        EdgeClass.street_side: (
            _sidewalk_shift_ft(rules, "setback_street_side_ft", depth_ft)
            if setbacks.street_side_ft is not None
            else _sidewalk_shift_ft(rules, "setback_front_ft", depth_ft)
        ),
    }
    out = []
    for e in edges.edges:
        credit = shift.get(e.cls, 0.0) if not e.alley else 0.0
        if credit > 0 and e.dedication_ft > 0 and setbacks._plain(e) == setbacks.for_class(e.cls):
            e = dataclasses.replace(e, dedication_ft=max(0.0, e.dedication_ft - credit))
        out.append(e)
    return dataclasses.replace(edges, edges=tuple(out))


#: The layer whose urban yards grow for street widening (MCC 39.4910(F),
#: 39.4782(E)), the condition that holds them, and the class map they read.
WIDENING_LAYER = "or/multnomah/_unincorporated"
WIDENING_FACT = "multco_street_widening_unmeasured"
WIDENING_MAP = dedication.CLASS_BY_MAP["multnomah_county"]


def observed_widening(layer_id: str | None, edges: LotEdges | None) -> dict[str, bool]:
    """``multco_street_widening_unmeasured`` for one unincorporated
    Multnomah lot: False -- the hold lifts, and :func:`dedicated` cuts the
    measured strip -- only where every public street line of the lot has a
    measured half-width AND a class the county's map reads
    (:data:`flats.geom.dedication.BUCKETS`). Anything less -- a line with
    no centreline beside it, a street the county map does not draw (a city
    or state road, a rural class), a lot with no street lines at all --
    leaves the fact unasked, so the lot stays YELLOW under the
    FACT-MULTCO-STREET-WIDENING-UNMEASURED flag. A private road line asks
    nothing: the widening is a public street's (:func:`dedicated` cuts no
    strip there either). Empty everywhere else."""
    if layer_id != WIDENING_LAYER or edges is None:
        return {}
    lines = [
        e for e in edges.edges if not e.alley and e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.road_private
    ]
    if not lines:
        return {}
    read = set(dedication.BUCKETS[WIDENING_MAP].values())
    for e in lines:
        if e.half_width_ft is None or dict(e.road_classes).get(WIDENING_MAP) not in read:
            return {}
    return {WIDENING_FACT: False}


def dedicated_sqft(lot: QuadfitLot, rules: ZoneResolution) -> float:
    """The lot area the road strips of :func:`dedicated` take
    (:func:`flats.geom.dedication.strip_sqft`), for the minimum lot area and
    coverage the screen measures on what is left (``LotFacts.kept_sqft``,
    FOLLOWUPS 77). Zero where the zone states no distance, and where the lot
    has no shape or no street lines the envelope cuts (a landlocked lot):
    the envelope takes no strip there either."""
    if lot.lot_geom is None or lot.edges is None or lot.edges.tier is Tier.landlocked:
        return 0.0
    if dedication.rule_of(rules) is None:
        return 0.0
    return round(dedication.strip_sqft(dedicated(lot.edges, rules, lot.zone).edges, lot.lot_geom), 1)


def _line_need(rule: dedication.Rule, e: Edge, zone: str | None) -> tuple[float, float]:
    """The distance one street line must reach, and the distance it would
    without the zone stand-in (the same where none applies)."""
    widest = rule.required(e.road_names, dict(e.road_classes), dict(e.road_stretches), zone, e.across_zones)
    alt = rule.standin(dict(e.road_classes), zone, e.across_zones)
    return (alt if alt is not None and alt < widest else widest), widest


def road_standin(
    edges: LotEdges | None, rules: ZoneResolution, zone: str | None
) -> tuple[float, float] | None:
    """The strip the zone stand-in saved on the line it saved most on, as
    ``(strip taken, strip at the widest row)`` in feet, or None where it
    narrowed no strip -- no stand-in, or a street already wide enough for
    the widest row."""
    rule = dedication.rule_of(rules)
    if rule is None or edges is None or not rule.by_designation:
        return None
    best: tuple[float, float] | None = None
    for e in edges.edges:
        if e.alley or e.cls not in (EdgeClass.front, EdgeClass.street_side) or e.road_private:
            continue
        need, widest = _line_need(rule, e, zone)
        got = (dedication.depth_ft(need, e.half_width_ft), dedication.depth_ft(widest, e.half_width_ft))
        if got[0] < got[1] and (best is None or got[1] - got[0] > best[1] - best[0]):
            best = got
    return best


#: Oregon City's right-of-way read with the zones on both sides standing in
#: for the plan designation (FOLLOWUPS 82). Severity 2 in the registry: below
#: the yellow line, so a lot otherwise GREEN stays GREEN with the flag beside
#: it (Steph 2026-10-14).
ROAD_ZONE_STANDIN = "OC-ROAD-ZONE-STANDIN"
ROAD_ZONE_STANDIN_REASON = "OC_ROAD_ZONE_STANDIN"
EASTERN_PATTERN_AREA = "pdx_eastern_pattern_area"


def road_standin_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` with OC-ROAD-ZONE-STANDIN raised where its envelope gave up a
    narrower right-of-way strip because the zones on both sides of a street
    stood in for the plan designation Table 16.12.016 reads (Steph
    2026-10-14, FOLLOWUPS 82: "FLAG the lot as low-risk"). A record beside
    the colour: the triage and the reasons are not touched, and the flag's
    severity is below the yellow line, so the colour does not move. Only an
    envelope FLATS cut carries the strip; quadfit's fallback raises nothing.
    The bounds are the strip taken and the strip the widest row would take,
    feet, on the line where the two differ most."""
    if s.envelope is None or s.envelope.source != "flats":
        return s
    got = road_standin(lot.edges, s.rules, lot.zone)
    if got is None:
        return s
    flag = flag_plan.Flag(
        ROAD_ZONE_STANDIN,
        flag_plan.LOT,
        ROAD_ZONE_STANDIN_REASON,
        bounds=(round(got[0], 2), round(got[1], 2)),
        source="Table 16.12.016 read with each side's zone standing in for its plan designation",
    )

    def add(x: Screening) -> Screening:
        if any(f.code == ROAD_ZONE_STANDIN for f in x.flags):
            return x
        return dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def envelope_for(
    lot: QuadfitLot,
    rules: ZoneResolution,
    plain: ZoneResolution | None = None,
    alleyed: ZoneResolution | None = None,
    *,
    setback_rules: ZoneResolution | None = None,
    depth_rear_ft: float | None = None,
    larger_side: int | None = None,
) -> Envelope:
    """The envelope this lot offers under these rules (FOLLOWUPS 12).

    ``larger_side`` is which side lot line takes the larger of two unequal
    side yards, where the rules state one (:func:`larger_side_choices`);
    None lays it on every side line.

    Cut from the taxlot with :func:`flats.geom.envelope.buildable` at the
    setbacks the corpus RESOLVED for this lot and design -- the variant a
    commercial neighbour, an alley or a corner fired, not quadfit's one
    figure per zone, which is ported at its largest limb precisely because
    s5 cannot tell the limbs apart -- and then s5o's carve overlays taken
    off, the same ground s5o took off its own.

    Falls back to s5o's envelope, and says so, where there is nothing to
    cut from (a stage file without the taxlot polygon or the edges), where
    the lot is tier D (s5 keeps nothing on a lot no street reaches, and
    the screen names it ``NO_FRONTAGE``), and where the rules leave a yard
    without a number.

    Tier C is cut uniformly at the largest yard, the same conservative
    shape s5 cuts, so its rear strip is that largest yard and is reported
    as the cut the court is charged against.

    ``plain`` is the same lot and design resolved with ``alley_at_rear``
    False (:func:`screen_lot` resolves it where ``rules`` hold the fact
    True). Read only on a lot with a rear line on the alley and another off
    it (:func:`rear_off_alley`): the alley's rear setback -- Portland's
    waiver, Gresham's rear-with-alley number -- goes to the rear edges on
    the alley and the ordinary one to the rest (:func:`setbacks_for`). A
    caller that hands no ``plain`` for such a lot gets quadfit's envelope
    where the alley's rear is an exemption, as before 2026-09-29.

    ``alleyed`` is the same lot and design resolved with ``alley_at_rear``
    True, read only on a lot whose alley runs PART of its rear line
    (:func:`part_rear_alley`): the covered stretches take its rear, the rest
    of the line the larger of it and the ordinary rear (:func:`setbacks_for`).
    The court is then charged against the smaller strip: where the alley's
    rear is the smaller the envelope reports it as its rear cut
    (:attr:`Envelope.rear_cut_ft`), since behind the covered stretch that is
    all the envelope lost -- charging the ordinary rear there would credit
    the court with ground the envelope still holds.
    """
    strip = lot_line_buffer_ft(rules)
    in_yards = slope_rules().steep_in_setbacks
    steep = lot.steep if in_yards else _within(lot.steep, lot.envelope)
    taken = _taken(lot, steep)
    on_lot = None if lot.lot_geom is None else _less_carve(lot.lot_geom, taken)
    if on_lot is not None and strip > 0:
        # No line named: keep the strip off every line (conservative).
        on_lot = on_lot.buffer(-strip)
    fallback = (
        None
        if lot.envelope is None
        else _less_carve(
            _less_carve(
                _less_carve(_less_carve(lot.envelope, lot.steep), lot.reach_off), lot.corridor_off
            ),
            lot.others_way.off,
        )
    )
    quadfit = Envelope(
        fallback, lot.facts.envelope_rear_ft, "quadfit", ground=on_lot, yards_read=False
    )
    if lot.lot_geom is None or lot.edges is None or lot.edges.tier is Tier.landlocked:
        return quadfit
    edges = dedicated(lot.edges, rules, lot.zone)
    split = rear_off_alley(lot.edges)
    part = alleyed is not None and part_rear_alley(lot)
    setbacks = setbacks_for(
        rules if setback_rules is None else setback_rules,
        plain if split else None,
        alleyed if part else None,
        depth_rear_ft=depth_rear_ft,
    )
    if setbacks is None:
        return quadfit
    # A utility easement the code forbids building on, assumed along every
    # street line where Steph's ruling reaches the lot (FOLLOWUPS 43).
    setbacks = easement.floored(setbacks, lot.facts.easement_street_ft)
    if larger_side is not None and setbacks.side_larger_ft is not None:
        setbacks = dataclasses.replace(setbacks, larger_side=larger_side)
    strips = lot.edges.tier in (Tier.clean, Tier.corner)
    # The exemption is about the rear line on the alley; a rear line that is
    # not on it has a setback this resolution does not carry, and the caller
    # did not resolve it (``plain``): the envelope stays s5o's, below.
    unsplit = split and plain is None and strips and "setback_rear_ft" in rules.exempted
    if strip > 0:
        # A side yard narrower than the planted strip: the court and the
        # lane are searched inside the envelope, so the envelope's sides
        # stand the strip off (conservative -- the building alone could go
        # nearer).
        setbacks = dataclasses.replace(
            setbacks,
            side_ft=max(setbacks.side_ft, strip),
            alley_side_ft=None
            if setbacks.alley_side_ft is None
            else max(setbacks.alley_side_ft, strip),
        )
    # The road strip and the worst-case sidewalk easement are measured from
    # the same street line: the deeper governs, they do not stack.
    edges = sidewalk_in_strip(
        edges, setbacks, rules if setback_rules is None else setback_rules, lot.sidewalk_easement_ft
    )
    if not in_yards and lot.steep is not None and not lot.steep.is_empty:
        # Steep ground in the setbacks is left to the grader (Steph
        # 2026-10-04): only what lies where the building may stand comes
        # off, the court's ground included.
        taken = _taken(lot, _within(lot.steep, lot.searches.ground(lot.lot_geom, edges, setbacks)))
    if setbacks.by_bearing:
        # Both norths, grid and true (:mod:`flats.geom.bearing`).
        at = lot.lot_geom.centroid
        setbacks = dataclasses.replace(setbacks, true_north_deg=true_north_deg(at.x, at.y))
    if unsplit:
        # Only the rear is in doubt, and the court's ground takes no rear:
        # it is cut from the front and side yards these rules do resolve
        # (FOLLOWUPS 33(c)), not the whole lot.
        return dataclasses.replace(
            quadfit, ground=lot.searches.ground(lot.lot_geom, edges, _open_rear(setbacks, strip), less=taken),
            yards_read=True,
        )
    geom = lot.searches.ground(lot.lot_geom, edges, setbacks, less=taken)
    cut = None if strips else setbacks.largest_ft
    if part and setbacks.alley_rear_ft is not None and setbacks.alley_rear_ft < setbacks.rear_ft:
        cut = setbacks.alley_rear_ft
    if setbacks.by_bearing:
        # The rear strip the sweep took, so the court is charged against the
        # ground the envelope really lost behind the building.
        cut = _bearing_rear_cut(
            lot.edges,
            setbacks,
            lot.lot_geom,
            setbacks.rear_ft if cut is None else cut,
        )
    # The court may use the rear yard, less any planted strip the code keeps
    # between parking and the line (``parking_lot_line_buffer_ft``). A
    # separation 1005.02(L) draws off the top of a STRUCTURE does not reach
    # the court. Nor does Portland's Eastern Pattern Area depth yard
    # (`depth_rear_ft`): the share of it the court may use is charged in
    # `behind_wall_ft`, so cutting it off the ground too charged the overlap
    # twice (held bound pdx_map_120c, 1S2E21CB -00600, 2026-11-05).
    ground = lot.searches.ground(lot.lot_geom, edges, _open_rear(setbacks, strip), less=taken)
    side_ground = None
    if (
        strips
        and lot.facts.alley_at_rear
        and side_yard_mode(rules) == "lane_and_court"
        and rules.get("parking_alley_backout_ft") is not None
    ):
        opened = dataclasses.replace(
            _open_rear(setbacks, strip), side_ft=strip, side_larger_ft=None, larger_side=None
        )
        side_ground = lot.searches.ground(lot.lot_geom, edges, opened, less=taken)
    return Envelope(geom, cut, "flats", setbacks, ground, side_ground=side_ground)


def _open_rear(setbacks: Setbacks, strip: float) -> Setbacks:
    """``setbacks`` with the rear yard opened to the court
    (:attr:`Envelope.ground`): only the planted ``strip`` stays off the rear
    line, the alley's rear too."""
    return dataclasses.replace(
        setbacks,
        rear_ft=strip,
        depth_rear_ft=None,
        alley_rear_ft=None if setbacks.alley_rear_ft is None else strip,
        north_ft=0.0,
        east_west_ft=0.0,
    )


def _taken(lot: QuadfitLot, steep: Any = None) -> Any:
    """What nothing is built or parked on: the carve, and the steep ground
    (``steep``, or the lot's own where the caller hands none)."""
    steep = lot.steep if steep is None else steep
    carve = lot.carve
    for off in (lot.reach_off, lot.corridor_off, lot.others_way.off):
        if off is not None:
            carve = off if carve is None or carve.is_empty else carve.union(off)
    if steep is None or steep.is_empty:
        return carve
    if carve is None or carve.is_empty:
        return steep
    return carve.union(steep)


def _within(steep: Any, where: Any) -> Any:
    """The steep ground inside ``where``; all of it where ``where`` is
    unknown (conservative)."""
    if steep is None or steep.is_empty or where is None:
        return steep
    return steep.intersection(where)


def _less_carve(geom: Any, carve: Any) -> Any:
    """The lot less the carve: the ground nothing is built or parked on."""
    if carve is None or carve.is_empty:
        return geom
    return geom.difference(carve)


def _cover(row: Mapping[str, Any], edges: Sequence[Any]) -> list[str | None] | None:
    """s4's ``alley_cover_json`` on one stage-file row, parallel to ``edges``
    (:func:`flats.geom.alley.decode_cover`); None where s4 predates the
    column or the record does not match the edges."""
    return decode_cover(row.get("alley_cover_json"), len(edges))


def _side_alley_along(row: Mapping[str, Any]) -> bool:
    """:func:`flats.geom.alley.side_alley_along` on one stage-file row; False
    where s4 predates ``alley_cover_json`` (nothing measured the stretch)."""
    edges = json.loads(row.get("edges_json") or "[]")
    return side_alley_along(
        edges,
        json.loads(row.get("front_bearings_json") or "[]"),
        _cover(row, edges),
    )


#: s4's ``street_kind_json`` values for a street edge that is a street by no
#: code: the only centreline within 50 ft is a private road or an unnamed
#: drive (RLIS TYPE 1700 / 1800) that runs through the lot itself, or across
#: someone else's built parcel beyond the line -- a school's bus loop, a park's
#: service road, a mobile-home park's aisle behind the rear fence. Wilsonville
#: 4.001(157) and Wood Village 720.030 count a private drive the lot ABUTS;
#: neither counts one the lot only sits near.
DOUBTFUL_STREET_KINDS: frozenset[str] = frozenset({"drive_on_lot", "drive_off_lot"})
#: ... and every street edge only a private road or drive makes, the lot's
#: own or not.
DRIVE_STREET_KINDS: frozenset[str] = DOUBTFUL_STREET_KINDS | {"drive"}


def _street_kinds(row: Mapping[str, Any]) -> list[Any] | None:
    raw = row.get("street_kind_json")
    if not raw:
        return None
    try:
        kinds = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return kinds if isinstance(kinds, list) else None


#: s4's ``street_kind_json`` values for a street line on a public way: a
#: public street, or a slip road of the ordinary street grid (``connector``,
#: RLIS 1321/1421/1471/1521 -- public, whatever the code makes of it).
PUBLIC_STREET_KINDS: frozenset[str] = frozenset({"street", "connector"})


def back_lot_of(row: Mapping[str, Any]) -> bool:
    """Whether the lot has no frontage on a public street, reached only by a
    private road or drive: it has street lines (s4's class ``F``), s4 read
    a kind for every line, none of its street lines is on a public way
    (:data:`PUBLIC_STREET_KINDS`) and at least one is a line only a private
    road or drive makes (:data:`DRIVE_STREET_KINDS`).

    False where s4 recorded no kinds (the row is read as s4 read it, with
    no drive, as :func:`drive_reading` reads it), where no line is a street
    (a landlocked lot keeps its own NO_FRONTAGE answer), and where the only
    street lines are a freeway's or across a railroad (the limited reading's
    own hold). Answered for every lot; read only where the lot's code
    writes back-lot standards (:data:`BACK_LOT_CODES`)."""
    kinds = _street_kinds(row)
    if not kinds:
        return False
    try:
        raw = json.loads(row.get("edges_json") or "[]")
    except (TypeError, ValueError):
        return False
    if len(raw) != len(kinds):
        return False
    street = [k for e, k in zip(raw, kinds, strict=True) if len(e) > 4 and e[4] == STREET_CLASS]
    if not street or any(k in PUBLIC_STREET_KINDS for k in street):
        return False
    return any(k in DRIVE_STREET_KINDS for k in street)


#: The fact (pdx-gaps-1204, 2026-12-04): a lot with a front lot line on a
#: shared court may hold only a house, an attached house or a duplex, with or
#: without an ADU (PCC 33.110.263.C.1 in R20 to R2.5; 33.120.282.C.1 in the
#: multi-dwelling zones, and in CI1 through 33.150.200). A shared court is a
#: street (33.910.030) paved as one space for cars and people, and no layer
#: here marks one: the city's tracts and PBOT's streets do not say which way
#: is paved that way.
SHARED_COURT_FACT = "pdx_shared_court_front"
SHARED_COURT_LAYER = "or/multnomah/portland"
#: The zones whose ``quadplex_allowed`` turns on the fact (portland.yaml).
SHARED_COURT_ZONES: frozenset[str] = frozenset(
    {"R20", "R10", "R7", "R5", "R2.5", "RM1", "RM2", "RM3", "RM4", "RX", "CI1"}
)


def observed_shared_court_front(
    row: Mapping[str, Any], layer_id: str | None, zone: object
) -> dict[str, bool]:
    """``{SHARED_COURT_FACT: False}`` on a Portland lot of the listed zones
    none of whose street lines s4 drew from a private road or an unnamed
    drive (``street_kind_json`` ``drive``, ``drive_on_lot``,
    ``drive_off_lot``: RLIS TYPE 1700 / 1800), or whose private lines the
    bridge ruled out (:data:`flats.geom.shared_court.ROW_KEY`, FOLLOWUPS
    326), else nothing.

    A shared court in private ownership is a private way, so a lot that
    touches none is not on one. A lot that touches one is ruled out two
    ways: no land division since shared courts were written into the code
    reaches the way (a court lies in a tract, and a land division makes a
    tract), or the lot is a plain corner whose front lot line (33.910.030,
    the shortest street line) is its public street. A lot neither reaches,
    and a row the bridge did not read, is left unanswered and held out of
    GREEN by name: telling a court from another private drive is a reading
    of the paving no layer holds. Never True. A shared court dedicated as a PUBLIC street is not seen (no layer
    marks one); that reading rests on the rule's own purpose, courtyard
    housing in a project's own tract (33.110.263.A). A row with no kinds is
    read as s4 read it, with no drive, as :func:`drive_reading` reads it
    (release 14: every Portland row has kinds).
    """
    if layer_id != SHARED_COURT_LAYER or str(zone) not in SHARED_COURT_ZONES:
        return {}
    if any(k in DRIVE_STREET_KINDS for k in _street_kinds(row) or []):
        if row.get(shared_court.ROW_KEY) not in shared_court.RULED_OUT:
            return {}
    return {SHARED_COURT_FACT: False}


def drive_reading(
    row: Mapping[str, Any], layers: Mapping[str, Layer] | None
) -> tuple[str | None, str | None]:
    """Which of s4's second readings (``sans_drive_json``) this lot is
    screened on, and how it stands to the first: ``worse`` (both screened,
    the worse kept), ``replace`` (the only reading) or ``better`` (both
    screened, the better kept).

    * A street line only a drive on other land makes (``drive_on_lot`` /
      ``drive_off_lot``) is a street by no code, but the reading could be
      s4's error either way: the lot is screened as s4 read it AND without
      those lines, and the worse answer kept.
    * A private drive the lot abuts (``drive``): where the lot's code counts
      it (``private_drives.street: true``) the line is a street and nothing
      more is asked; where the code says a street is a public way
      (``street: false``) the line is an ordinary lot line, and the lot is
      screened on that reading alone; where the code is silent (no
      ``private_drives``), both ways, the worse kept. Where the line is a
      front only if the car comes in from it (``access_choice``), both
      ways, the better kept.

    ``(None, None)``: one reading, s4's own. The key is ``drives`` where
    the drives go too and s4 wrote a separate reading for that, else
    ``doubtful``.
    """
    kinds = _street_kinds(row)
    if not kinds:
        return None, None
    doubtful = any(k in DOUBTFUL_STREET_KINDS for k in kinds)
    drives = any(k == "drive" for k in kinds)
    if not (doubtful or drives):
        return None, None
    home = _home_layer(row, layers) if layers is not None else None
    ruling = home.private_drives if home is not None else None
    if doubtful:
        counted = ruling is not None and ruling.street
        return ("doubtful" if not drives or counted else "drives"), "worse"
    if ruling is None:
        return "drives", "worse"
    if not ruling.street:
        return "drives", "replace"
    if getattr(ruling, "access_choice", False):
        return "drives", "better"
    return None, None


def road_right_assumed(
    row: Mapping[str, Any], layers: Mapping[str, Layer] | None, key: str | None
) -> bool:
    """Whether a lot left with no street but a private road s4 doubts is
    read on that road with the right to use it assumed (Steph 2026-12-05,
    rulings.yaml ``2026-12-05-private-road-right-assumed``: "Assume the
    right exists", as lots are taken as legal).

    The road is a mapped private road (RLIS 1700/1800) that runs over a
    neighbour's land or across the lot itself (``drive_off_lot`` /
    ``drive_on_lot``, :data:`DOUBTFUL_STREET_KINDS`), and without it s4
    found no street (the caller's case). With the right assumed the road
    stands to the lot as a road it abuts does, so the city's own
    ``private_drives`` setting decides, as it does for every such road
    (:func:`drive_reading`): where the code counts a private road as a
    street (``street: true``, with or without ``access_choice`` -- the road
    is then the only way in, and so the front) the line is the lot's street
    and the lot is screened on s4's reading; where the code says a street is
    a public way (``street: false``) or says nothing, there is no reading
    to screen and the lot stays STREET_UNCONFIRMED. ``key`` must be
    ``doubtful``: a lot whose lines also include a private road the code
    does not count (``drives``) keeps the hold. The road's surface is never
    read here, and never assumed paved: nothing in the release rests on it.
    """
    if key != "doubtful" or layers is None:
        return False
    kinds = _street_kinds(row) or []
    if not any(k in DOUBTFUL_STREET_KINDS for k in kinds):
        return False
    home = _home_layer(row, layers)
    ruling = home.private_drives if home is not None else None
    return ruling is not None and bool(ruling.street)


#: s4's ``street_kind_json`` values for a street edge whose way gives a lot
#: no frontage, driveway or fire standing (``s4_edges.LIMITED_KINDS``):
#: ``connector`` -- a slip road of the ordinary street grid (RLIS
#: 1321/1421/1471/1521), a street where the code's definition takes it in
#: (``freeways.connectors_street``; FOLLOWUPS 215, 220) and read as ``limited``
#: everywhere else; ``freeway`` -- an interstate, the Sunset or one of
#: their ramps; ``limited`` -- any other freeway-class road and the ramp of
#: any other road; ``rail`` -- a street the line reaches only across a
#: railroad.
LIMITED_STREET_KINDS: frozenset[str] = frozenset({"connector", "freeway", "limited", "rail"})
#: The key of s4's reading without those lines in ``sans_drive_json``.
LIMITED_KEY = "limited"

_COMPASS = (
    "north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west",
)
_LIMITED_WORDS = {
    "freeway": "a freeway or its ramp",
    # The words ``limited`` had for these lines before s4 told them apart.
    "connector": "a ramp or limited-access road",
    "limited": "a ramp or limited-access road",
    "rail": "a street on the far side of a railroad",
}


def limited_way_side(row: Mapping[str, Any], streets: frozenset[str] = frozenset()) -> str:
    """Which street lines of the row s4 marked with `LIMITED_STREET_KINDS`,
    in words a person can find on the map: the side of the lot, the line's
    length and what it faces. Never empty where a line is so marked.
    ``streets`` names kinds the lot's code calls a street (``connector``
    where ``freeways.connectors_street``): those lines are not named."""
    raw = json.loads(row.get("edges_json") or "[]")
    kinds = _street_kinds(row) or []
    held = LIMITED_STREET_KINDS - streets
    marked = [k for k in kinds if k in held]
    if not marked:
        return ""
    parts: list[str] = []
    if len(kinds) == len(raw) and raw:
        # The way the line faces: its normal on the side off the lot, which
        # is the right-hand one on a counter-clockwise ring.
        ox, oy = float(raw[0][0]), float(raw[0][1])
        turn = sum(
            (float(e[0]) - ox) * (float(e[3]) - oy) - (float(e[2]) - ox) * (float(e[1]) - oy)
            for e in raw
        )
        out = 1.0 if turn > 0 else -1.0
        for e, k in zip(raw, kinds):
            if k not in held:
                continue
            x1, y1, x2, y2 = (float(v) for v in e[:4])
            bearing = math.degrees(math.atan2(out * (y2 - y1), -out * (x2 - x1))) % 360
            side = _COMPASS[int((bearing + 22.5) // 45) % 8]
            parts.append(
                f"the {side} line ({math.hypot(x2 - x1, y2 - y1):.0f} ft) faces {_LIMITED_WORDS[k]}"
            )
    if not parts:
        parts = [f"a street line faces {_LIMITED_WORDS[k]}" for k in sorted(set(marked))]
    return "; ".join(parts)


def limited_reading(
    row: Mapping[str, Any], layers: Mapping[str, Layer] | None
) -> tuple[str | None, str]:
    """How a lot with a street line on a freeway, a ramp or beyond a
    railroad (`LIMITED_STREET_KINDS`) is read, and which line
    (:func:`limited_way_side`). ``(None, "")`` on every other lot.

    * ``replace`` -- every such line is a freeway line and the lot's code
      says a freeway is no street (``freeways.street: false``, Portland
      33.910.030): the lot is the reading without those lines, no way in
      given back.
    * ``worse`` -- every other case: the code is silent, or the line is a
      ramp of another road or behind a railroad, which no stored code
      speaks of. The lot is screened as s4 read it (the larger street
      setback) AND without the lines (no frontage, driveway or fire
      standing off them), the worse answer kept, and held YELLOW
      (:data:`~flats.score.screen.STREET_LINE_LIMITED_WAY`): never GREEN.
      RED on one reading alone is held YELLOW too (:func:`_worse`).
    * ``mixed`` -- the lot also has a street line only a private drive
      makes: s4 wrote no reading without both, so the lot is held as s4
      read it and its street is unconfirmed. Not where the lot's code
      counts its abutting drive as a street (``private_drives.street``,
      no ``access_choice``: :func:`drive_reading` returns ``(None, None)``):
      that line is an ordinary street line, and the lot is ``replace`` or
      ``worse`` on its freeway-side lines alone.

    A ``connector`` line (a slip road of the street grid) is an ordinary
    street line where the code says so (``freeways.connectors_street``:
    Portland 33.910.030, FOLLOWUPS 215 F2; Clackamas County ZDO 202,
    Milwaukie 19.200, Multnomah County 39.2000, FOLLOWUPS 220): it is not marked, and a lot with
    no other such line is read as s4 read it, ``(None, "")``. With a freeway
    line beside it the lot is ``worse``, not ``replace``: s4's reading
    without the marked lines drops the slip road's line too.

    A ``replace`` or ``worse`` lot with no street left without the lines
    (or no reading written) is held as s4 read it: nobody can say it
    fronts a street, and nothing here makes it RED on that alone.
    """
    kinds = _street_kinds(row)
    if not kinds:
        return None, ""
    marked = {k for k in kinds if k in LIMITED_STREET_KINDS}
    if not marked:
        return None, ""
    home = _home_layer(row, layers) if layers is not None else None
    ruling = home.freeways if home is not None else None
    streets = frozenset({"connector"}) if ruling is not None and ruling.connectors_street else frozenset()
    marked -= streets
    if not marked:
        return None, ""
    side = limited_way_side(row, streets)
    if any(k in DRIVE_STREET_KINDS for k in kinds) and drive_reading(row, layers) != (None, None):
        # A drive line the lot's code does not simply count as a street
        # (doubtful, silent, ``street: false`` or ``access_choice``): s4 wrote
        # no reading without both. Where the code counts the abutting drive
        # as a street (:func:`drive_reading` asks nothing more), the drive's
        # line is a street line like any other, and s4's reading without the
        # marked lines keeps it (access-street-400, 2026-12-05).
        return "mixed", side
    if ruling is not None and ruling.street is False and marked == {"freeway"} and not streets & set(kinds):
        return "replace", side
    return "worse", side


def _sans_row(row: Mapping[str, Any], key: str) -> dict[str, Any] | None:
    """The stage-file row as s4 would have written it without the street
    lines ``key`` names (``sans_drive_json``), or None where s4 wrote no
    such reading."""
    raw = row.get("sans_drive_json")
    if not raw:
        return None
    try:
        got = json.loads(raw)
    except (TypeError, ValueError):
        return None
    alt = got.get(key) if isinstance(got, dict) else None
    if not isinstance(alt, dict) or "tier" not in alt:
        return None

    def dumped(v: Any) -> str | None:
        return None if v is None else json.dumps(v)

    # The reading's own driveway spacing (:func:`with_driveway_spacing`);
    # never the first reading's, whose clear may stand on a line this one
    # drops. Unread where it was not read (None: held, never clear).
    spacing = (row.get("driveway_spacing_sans") or {}).get(key)
    return {
        **row,
        "driveway_spacing": spacing[0] if spacing else None,
        "driveway_spacing_why": spacing[1] if spacing else "",
        "driveway_spacing_at": spacing[2] if spacing and len(spacing) > 2 else None,
        "driveway_spacing_sans": None,
        "tier": alt["tier"],
        "tier_why": alt.get("tier_why", ""),
        "lines_by": alt.get("lines_by", ""),
        "rear_lines_json": dumped(alt.get("rear_lines")),
        "edges_json": json.dumps(alt.get("edges") or []),
        "front_bearings_json": json.dumps(alt.get("front_bearings") or []),
        "frontage_ft": alt.get("frontage_ft"),
        "lot_width_ft": alt.get("lot_width_ft"),
        "lot_widths_json": alt.get("lot_widths_json"),
        "lot_depth_ft": alt.get("lot_depth_ft"),
        "fronts_cul_de_sac": bool(alt.get("fronts_cul_de_sac")),
        "alley_cover_json": dumped(alt.get("alley_cover")),
        "alley_width_ft": alt.get("alley_width_ft"),
        "neighbour_zones_json": dumped(alt.get("neighbour_zones")),
        "park_across_json": dumped(alt.get("park_across")),
        "street_kind_json": None,
        "street_ranks_json": None,
        "through_ranks_json": None,
        "sans_drive_json": None,
    }


def inside_ugb_of(row: Mapping[str, Any]) -> bool | None:
    """Whether the lot lies inside an urban growth boundary, for ORS
    197A.400 (Steph 2026-10-15, FOLLOWUPS 85; :attr:`LotFacts.inside_ugb`).

    An incorporated city's lot is inside its city's UGB: Goal 14 draws every
    UGB round a city, and a city annexes only inside its own. quadfit s2's
    ``inside_ugb`` reads Metro's boundary alone, so a Canby or Sandy lot
    reads False there and is not asked. An unincorporated lot takes s2's
    answer; None where the row does not carry one.
    """
    if not str(row.get("jurisdiction") or "").endswith("_unincorporated"):
        return True
    got = row.get("inside_ugb")
    if got is None or (isinstance(got, float) and math.isnan(got)):
        return None
    return bool(got)


def plat_origin_of(row: Mapping[str, Any]) -> str | None:
    """How a Washington County lot was made, off its legal description
    (:mod:`flats.ingest.plats`, joined by :func:`iter_rows`; FOLLOWUPS 83).

    Read only where the lot is a Washington County lot: a TLID names a lot
    in one county's map, and the same string elsewhere is another lot. None
    -- unread, the gate unmeasured -- everywhere else and where the row
    carries no answer.
    """
    got = row.get("plat_origin")
    if not isinstance(got, str) or not got:
        return None
    try:
        layer = layer_id_for(str(row.get("jurisdiction")))
    except KeyError:
        return None
    return got if layer.startswith("or/washington/") else None


def _corridor_off(
    layer_id: str | None,
    row: Mapping[str, Any],
    observed: dict[str, bool],
    lot_geom: Any,
    edges: LotEdges | None,
    layers: Mapping[str, Layer] | None,
) -> Any:
    """The Springwater Corridor's strip on a Portland lot the Johnson Creek
    trace holds (:func:`flats.geom.springwater.strip`), or None. Where it is
    measured the strip stands for the setback and the observed
    ``pdx_johnson_creek_unmeasured`` is answered False in place: the lot is
    fitted with the strip off and its drawn plan checked clear of it
    (FOLLOWUPS 58). The townhouse form's land-division rules still fold into
    the fact (:data:`flats.rules.conditions.LAND_DIVISION_FOLDS`)."""
    if layer_id != springwater.PORTLAND or observed.get(springwater.FACT) is not True:
        return None
    lines = [] if edges is None else [(e.x1, e.y1, e.x2, e.y2) for e in edges.edges]
    got = springwater.strip(lot_geom, lines, screened_zone(row, layers))
    if got is not None:
        observed[springwater.FACT] = False
    return got


def _plan_parking(layer_id: str | None, observed: dict[str, bool], lot_geom: Any, zone: str = "") -> str:
    """The plan district (:func:`flats.geom.pdx_plan_parking.district_of`)
    whose vehicle-area location rules a Portland lot's drawn plan is measured
    against, or "". Where the lot lies in it and the plan-district trace
    holds it, the observed ``pdx_plan_district_unmeasured`` is answered False
    in place: the only rules the trace holds there are the ones
    :func:`plan_parking_checked` measures on the plan the lot ends on
    (pdx-plan-measures, 2026-12-05). Every lot of the district is measured,
    held or not.

    The smaller districts (:func:`flats.geom.pdx_plan_rules.district_of`;
    pdx-plan-measures-2, 2026-12-05) likewise, but the hold is answered only
    where :func:`flats.geom.pdx_plan_rules.answers` says every rule the trace
    holds the lot for is measured on the plan or read in the zone file.
    A district with no rule on the drawn plan
    (:data:`flats.geom.pdx_plan_rules.NO_PLAN`; pdx-plan-measures-3) is
    answered and not returned, so nothing is asked of its plan."""
    if layer_id != pdx_plan_parking.SERVES:
        return ""
    got = pdx_plan_parking.district_of(lot_geom)
    if got:
        if observed.get(pdx_plan_parking.FACT) is True:
            observed[pdx_plan_parking.FACT] = False
        return got
    got = pdx_plan_rules.district_of(lot_geom)
    if got and observed.get(pdx_plan_rules.FACT) is True and pdx_plan_rules.answers(got, lot_geom, zone)[0]:
        observed[pdx_plan_rules.FACT] = False
    return "" if got in pdx_plan_rules.NO_PLAN else got


def lot_from_row(
    row: Mapping[str, Any],
    layers: Mapping[str, Layer] | None = None,
    corridors: Sequence[Corridor] = (),
) -> QuadfitLot:
    """Build the screen's inputs for one stage-file row.

    ``layers`` is the loaded corpus, for the neighbour-zoning facts; without
    it those facts are left unasked, as they were before 2026-09-21.
    ``corridors`` likewise for the corridor facts (before 2026-09-27).
    """
    import shapely

    bend = read_as_bend(row, layers)
    if bend:
        row = {**row, "front_bearings_json": json.dumps(json.loads(row["front_bearings_json"])[:1])}
    key, how = drive_reading(row, layers)
    second: QuadfitLot | None = None
    unconfirmed = False
    right_assumed = False
    limited, limited_side = limited_reading(row, layers)
    if limited is not None:
        # A street line on a freeway, a ramp or beyond a railroad: the drive
        # readings are not asked on such a lot (s4 wrote none without both).
        key = how = None
        unconfirmed = limited == "mixed"
        sans = None if limited == "mixed" else _sans_row(row, LIMITED_KEY)
        if sans is not None and sans["tier"] != "D":
            without = lot_from_row(sans, layers, corridors)
            if limited == "replace":
                return dataclasses.replace(without, limited_replaced=limited_side)
            second = dataclasses.replace(
                without, facts=dataclasses.replace(without.facts, limited_way=limited_side)
            )
    if key is not None:
        alt = _sans_row(row, key)
        if how == "replace" and alt is not None:
            # The code says a private drive is not a street: that reading
            # is the lot's only one, and the car may still come in off it.
            return _with_drive_lines(_with_access(lot_from_row(alt, layers, corridors), row), row)
        if how == "better":
            # The drive line is a front only where the car comes in from
            # it: the lot as s4 read it, and -- where a street is left --
            # the lot without it, the better kept. With none left the drive
            # is the lot's only way in, and so its front.
            if alt is not None and alt["tier"] != "D":
                second = _with_drive_lines(lot_from_row(alt, layers, corridors), row)
        elif alt is None or alt["tier"] == "D":
            # No second reading to screen, or no street left without the
            # drive: nobody can say this lot fronts a street -- unless the
            # right to use the road is all that is in doubt (below).
            if road_right_assumed(row, layers, key):
                right_assumed = True
            else:
                unconfirmed = True
        else:
            second = _with_drive_lines(lot_from_row(alt, layers, corridors), row)
            if key == "drives":
                second = _with_access(second, row)

    tier = TIER.get(str(row.get("tier")), Tier.irregular)
    frontage = _finite(row.get("frontage_ft"))
    observed = observed_facts(row, layers, corridors)
    lot_wkb = row.get("lot_wkb")
    lot_geom = shapely.from_wkb(lot_wkb) if lot_wkb else None
    edges = lot_edges(row, lot_geom, corridors, layers)
    observed.update(observed_widening(_layer_id(row), edges))
    off_end = stub_frontage_of(row, edges)
    observed.update(
        observed_street_end_frontage(
            _finite(row.get("street_end_ft")), _is_true(row.get("fronts_cul_de_sac")), off_end
        )
    )
    # Washington County CDC 408-5.3 / 408-6.2 E: a public street stopping
    # at the lot is carried on through it (flats.geom.stub_street).
    observed.update(
        observed_stub_street(
            row.get(STUB_STREETS_KEY),
            lot_geom,
            [e for chain in street_chains(edges) for e in chain] if edges is not None else (),
            _finite(row.get("street_end_ft")),
            cul_de_sac=_is_true(row.get("fronts_cul_de_sac")),
        )
    )
    raw_edges = json.loads(row.get("edges_json") or "[]")
    s4_alley = (
        observed_alley(raw_edges, json.loads(row.get("front_bearings_json") or "[]"))
        if raw_edges
        else {}
    )
    width_bounds, avg_width_bounds = _width_bounds(row, layers, lot_geom, edges, observed)
    facts = LotFacts(
        lot_sqft=_finite(row.get("area_sqft")) or 0.0,
        frontage_ft=frontage if frontage is not None else 0.0,
        lot_width_ft=lot_widths(row)[0],
        avg_lot_width_ft=lot_widths(row)[1],
        lot_depth_ft=_finite(row.get("lot_depth_ft")),
        lot_width_bounds=width_bounds,
        lot_width_cap_ft=_rectangle_cap(row, layers, lot_geom, edges, observed),
        avg_lot_width_bounds=avg_width_bounds,
        lot_depth_bounds=lot_dim_bounds(row)[2],
        geometry=tier,
        geometry_why=row["tier_why"]
        if tier is Tier.irregular and isinstance(row.get("tier_why"), str)
        else "",
        geometry_lines_by=row["lines_by"] if isinstance(row.get("lines_by"), str) else "",
        # West Linn's lot area leaves out an access strip nobody has mapped
        # (Steph 2026-12-05, rulings.yaml 2026-12-05-west-linn-access-strip-
        # close-calls): the area a typical one could take, for the close calls.
        access_strip_sqft=access_strip.strip_sqft(
            _layer_id(row),
            lot_geom,
            edges,
            _finite(row.get("area_sqft")) or 0.0,
            _finite(row.get("lot_depth_ft")),
        ),
        # s5 recorded its cut under s4's own class letter, so the key is s4's
        # reading of the rear line, not the registry's stricter one.
        envelope_rear_ft=carved_rear_ft(row, s4_alley),
        # The alley behind or beside the lot and how wide s4 measured it: the
        # court it feeds (FOLLOWUPS 4(b), :func:`flats.score.paper.court_depth`,
        # :func:`flats.score.paper.side_column`). A rear alley on s4's three
        # rays of five is enough to reach the court from (the court's own
        # aisle meets it wherever it runs); the row of stalls backs out into
        # it only where it runs the whole rear line (FOLLOWUPS 3(d)) -- the
        # registry's ``alley_at_rear``, :func:`flats.geom.alley.registry_alley`.
        alley_at_rear=bool(s4_alley.get("alley_at_rear")),
        alley_rear_whole=bool(observed.get("alley_at_rear")),
        # A side alley feeds the court only where it runs the whole side
        # line (FOLLOWUPS 3(c)): s4 names a line an alley line on three rays
        # of five, and a stub along half of it would park the court against
        # a fence. The registry's ``alley_at_side`` -- the line abuts an
        # alley, for its setback -- is left as s4 read it.
        alley_at_side=bool(observed.get("alley_at_side")) and _side_alley_along(row),
        alley_width_ft=_finite(row.get("alley_width_ft")),
        # Two streets that really are two: the side street may take the
        # driveway (:func:`flats.score.paper.side_street_fed`).
        corner=is_corner(edges),
        # Two straight streets meeting at one corner: a townhouse plat's
        # middle home lots are interior lots (FOLLOWUPS 191).
        two_straight_streets=two_straight_streets(edges),
        # The shortest street's line: what a cap on a share of "any street
        # lot line" is read against (FOLLOWUPS 84), not the summed frontage.
        street_line_min_ft=street_line_min_ft(edges),
        street_line_max_ft=street_line_max_ft(edges),
        # Every street's line, for a building share of each street's
        # frontage (FOLLOWUPS 109).
        street_lines_ft=street_lines_ft(edges),
        # No street line faces an RF-RM2/RMP zone: Portland's bar on a drive
        # through that setback reaches none (33.130.215.B.1.b, FOLLOWUPS 222).
        streets_across_clear=streets_across_clear(edges, _layer_id(row), row.get("zone")),
        # The same streets each measured only to where the rounded corner
        # begins: Gresham's corner frontage, "from the corner radius end
        # point to the property corner" (FOLLOWUPS 175).
        street_lines_curve_end_ft=street_lines_to_curve_ft(edges) if edges is not None else (),
        # The same streets less the lines that abut a street end
        # (Hillsboro 12.50.110 D.4, flats.geom.stub_end).
        street_lines_off_end_ft=off_end,
        # Each of those streets' class rank, on the same chains in the same
        # order: which is the primary street of a corner lot (GDC 3.0100).
        street_line_ranks=street_line_ranks(edges),
        # Each of those streets' transit (frequent / other / none), on the
        # same chains: Beaverton's primary frontage order (60.05.15.6.A.1).
        street_line_transit=street_line_transit(edges),
        # Each of those streets' Beaverton Downtown street type and S1 row,
        # off the traced Figure 70.15.15.1 (flats.geom.street_typology).
        street_line_typology=observed_typology(edges, _layer_id(row), row.get("zone")),
        durham_apron_clearance_ft=_finite(row.get("durham_apron_clearance_ft")),
        # Driveway spacing from intersections and along busy streets
        # (FOLLOWUPS 169): clear / blocked / unread, None where no rule.
        driveway_spacing=row.get("driveway_spacing") or None,
        driveway_spacing_why=str(row.get("driveway_spacing_why") or ""),
        # A housing authority's bare, untaxed lot: held YELLOW (Steph
        # 2026-11-18, rulings.yaml 2026-11-18-housing-authority-land-yellow).
        owner_hold=str(row.get("owner_hold") or ""),
        minor_access_only=_is_true(row.get("minor_access_only")),
        # A street line on a freeway, a ramp or beyond a railroad, held for
        # a closer look wherever this reading is screened at all.
        limited_way=limited_side if limited is not None else "",
        private_drive_lines_ft=drive_lines_ft(row) or private_drive_lines_ft(edges),
        # A street line only a drive makes, with no reading of the lot
        # without it to screen, or none with a street left (FOLLOWUPS 4).
        # Every street line behind another owner's strip: as doubtful a street.
        street_unconfirmed=unconfirmed or _is_true(row.get(strip_lines.UNSURE)),
        # The private road is the only street, its right of use assumed
        # (Steph 2026-12-05): a note for the title report.
        road_right_assumed=right_assumed,
        transit_ft=transit_from_row(row),
        # What a city's net area may take off the lot (option A, Steph
        # 2026-10-02): an existing lot dedicates nothing, so only what s5o
        # measured comes off it.
        net_deductions=measured_deductions(row) or None,
        # A permit to build on mapped stream, wetland, habitat or flood
        # ground: a closer look (FOLLOWUPS 42(b)/(c)).
        resource_permits=held_permits_on(row),
        # Mapped open space the lot touches: RED outright (Steph 2026-11-18).
        open_space=open_space_on(row),
        corner_read_as_bend=bend,
        curve_on_the_line=curve_on_the_line(row, layers) if bend else None,
        inside_ugb=inside_ugb_of(row),
        plat_origin=plat_origin_of(row),
        drawn_cut=drawn_cut(row, layers, observed),
    )
    juris = str(row.get("jurisdiction"))
    try:
        layer_id: str | None = layer_id_for(juris)
    except KeyError:
        layer_id = None
    corridor_off = _corridor_off(layer_id, row, observed, lot_geom, edges, layers)
    # The state's 100 ft from a stream is asked of the homes, not the lot: the
    # plan drawn settles it at the end (FOLLOWUPS 349).
    permits, by_plan = stream_setback.split(facts.resource_permits, lot_geom)
    if by_plan:
        facts = dataclasses.replace(facts, resource_permits=permits)
    plan_parking = _plan_parking(layer_id, observed, lot_geom, screened_zone(row, layers))
    wkb = row.get("wkb")
    envelope = shapely.from_wkb(wkb) if wkb else None
    carve_wkb = row.get("carve_wkb")
    return QuadfitLot(
        tlid=str(row["TLID"]),
        driveway_spacing_at=tuple(row.get("driveway_spacing_at") or ()),
        state_highway_at=tuple(row.get(state_highway.ROW_KEY) or ()),
        jurisdiction=juris,
        zone=screened_zone(row, layers),
        layer_id=layer_id,
        back_lot=back_lot_of(row),
        private_street_only=private_street.applies(layer_id) and private_street.private_only(row),
        facts=facts,
        observed=observed,
        front_bearings=tuple(float(b) for b in json.loads(row.get("front_bearings_json") or "[]")),
        envelope=envelope,
        lot_geom=lot_geom,
        edges=edges,
        neighbour_lines=_neighbour_lines(row, layers),
        strip_free=strip_free_edges(
            _neighbour_lines(row, layers), _home_layer(row, layers) if layers is not None else None,
            juris, screened_zone(row, layers), len(edges.edges) if edges is not None else 0,
        ),
        public_beside=_public_beside(row),
        carve=shapely.from_wkb(carve_wkb) if carve_wkb else None,
        carved_by=crossings_on(row, juris),
        reach_off=shapely.from_wkb(row["reach_off_wkb"]) if row.get("reach_off_wkb") else None,
        corridor_off=corridor_off,
        others_way=others_way.of_row(row),
        stream_setback=by_plan,
        plan_parking=plan_parking,
        rear_runs=(
            rear_cover_runs(
                raw_edges,
                json.loads(row.get("front_bearings_json") or "[]"),
                _cover(row, raw_edges),
            )
            if facts.alley_at_rear
            else ()
        ),
        second=second,
        second_better=how == "better" and second is not None,
        sidewalk_easement_ft=_finite(row.get("sidewalk_easement_ft")),
        split=split_zones.decode(row.get(split_zones.ROW_KEY)),
        drawn_edges=drawn_edges(row, layers, observed),
        pdx_overlays=pdx.decode(row.get(pdx.ROW_KEY)),
        sewer=sewer.reading_of(row),
        foundation_classes=foundation_cap.classes_of(row),
        clear_vision=_clear_vision(row, layers),
        road_jogs=_count_json(row.get("road_jogs_json")),
        map_pocket=map_pocket_home(row, layers),
        flag_shape=shape_record(
            raw_edges, layer_id, screened_zone(row, layers) if layers is not None else row.get("zone")
        ),
    )


def map_pocket_home(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> str | None:
    """``"<home layer> <map code>"`` where quadfit's s3 measured this lot
    under another layer's district read off that layer's map, because its
    own map's label names no district (``zone: map`` pocket rulings,
    ``s3_filter.map_pocket_rewrites``); None for every other lot, and for
    a pocket whose ruling names its block (those are read; this hold is not
    theirs). Read from s3's ``pocket_of`` / ``home_jurisdiction`` /
    ``home_zone_raw``."""
    if not layers or not row.get("pocket_of") or not row.get("home_jurisdiction"):
        return None
    try:
        home_id = layer_id_for(str(row.get("home_jurisdiction")))
    except KeyError:
        return None
    home = layers.get(home_id)
    if home is None:
        return None
    code, held = zone_for(home, row.get("home_zone_raw"))
    ruling = home.zone_rulings.get(code) if code is not None and held is None else None
    if ruling is None or ruling.outcome != "pocket" or ruling.zone != POCKET_ZONE_FROM_MAP:
        return None
    return f"{home_id} {code}"


def _count_json(raw: object) -> int:
    """The length of a JSON list on a row; 0 where absent or unreadable."""
    if not raw:
        return 0
    try:
        got = json.loads(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return len(got) if isinstance(got, list) else 0


def _clear_vision(row: Mapping[str, Any], layers: Mapping[str, Layer] | None) -> Any:
    """The home layer's ``clear_vision`` block, or None."""
    if not layers:
        return None
    home = _home_layer(row, layers)
    return None if home is None else home.clear_vision


def _with_access(lot: QuadfitLot, row: Mapping[str, Any]) -> QuadfitLot:
    """``lot`` -- read with a private road as an ordinary lot line -- with
    the road given back as a way in (:attr:`QuadfitLot.access`): every
    street line and direction s4 read on ``row``, the drive's among them.
    The yards stay as ``lot`` cuts them; only where the court's drive may
    come from changes (Steph, 2026-09-30)."""
    raw = json.loads(row.get("edges_json") or "[]")
    kinds = _street_kinds(row) or []
    # A line only a drive on other land (or across the lot itself) makes is
    # no road the lot abuts, and no way in.
    doubtful = [i < len(kinds) and kinds[i] in DOUBTFUL_STREET_KINDS for i in range(len(raw))]
    lines = tuple(
        (float(e[0]), float(e[1]), float(e[2]), float(e[3]))
        for e, bad in zip(raw, doubtful)
        if len(e) >= 5 and e[4] == "F" and not bad
    )
    bearings = ()
    if not any(doubtful):
        bearings = tuple(float(b) for b in json.loads(row.get("front_bearings_json") or "[]"))
    return dataclasses.replace(lot, access=lines, access_bearings=bearings)


def drive_lines_ft(row: Mapping[str, Any]) -> tuple[float, ...]:
    """The lot's lines s4 read as street only because a private drive runs by
    them (``street_kind_json`` ``drive``, ``drive_on_lot``, ``drive_off_lot``),
    each contiguous run in feet, no longer than the row's frontage.

    The lot's frontage on its private drive lies somewhere on these lines:
    the reading without the doubtful lines (``sans_drive_json``) keeps only
    the part s4 could vouch for, the lines themselves are the most it can be.
    Empty where s4 recorded no kinds or no drive made a street line.
    """
    raw = json.loads(row.get("edges_json") or "[]")
    kinds = _street_kinds(row) or []
    if not raw or len(kinds) != len(raw):
        return ()
    marked = [
        len(e) >= 5 and e[4] == STREET_CLASS and kinds[i] in DRIVE_STREET_KINDS
        for i, e in enumerate(raw)
    ]
    if not any(marked):
        return ()
    limit = _finite(row.get("frontage_ft"))
    start = next((i for i in range(len(raw)) if marked[i] and not marked[i - 1]), 0)
    runs: list[float] = []
    length = 0.0
    for offset in range(len(raw)):
        i = (start + offset) % len(raw)
        if marked[i]:
            x1, y1, x2, y2 = (float(v) for v in raw[i][:4])
            length += math.hypot(x2 - x1, y2 - y1)
        elif length:
            runs.append(length)
            length = 0.0
    if length:
        runs.append(length)
    if limit is not None and limit > 0:
        runs = [min(r, limit) for r in runs]
    return tuple(runs)


def _with_drive_lines(lot: QuadfitLot, row: Mapping[str, Any]) -> QuadfitLot:
    """A second reading of ``row`` (without its drive lines) that still knows
    how long those lines were, so a driveway cap can take them as the most the
    drive's frontage can be (FOLLOWUPS 120, held bound hv_cap2 2026-11-05)."""
    lines = drive_lines_ft(row)
    if not lines:
        return lot
    return dataclasses.replace(
        lot, facts=dataclasses.replace(lot.facts, private_drive_lines_ft=lines)
    )


def _side_street_lines(lot: QuadfitLot) -> tuple[tuple[float, float, float, float], ...]:
    """A corner's side-street lot lines (``street_side``, never an alley):
    not where the building is set back from (:func:`_street_lines`), but a
    street it stands nearest in its corner (:func:`flats.fit.draw.draw`'s
    ``side_streets``; rel4 move-read finding 3)."""
    if lot.edges is None:
        return ()
    return tuple(
        (e.x1, e.y1, e.x2, e.y2)
        for e in lot.edges.of_class(EdgeClass.street_side)
        if not e.alley
    )


def _side_alley_lines(lot: QuadfitLot) -> tuple[tuple[float, float, float, float], ...]:
    """The lot's side lines on an alley: the side a column of stalls along a
    side alley stands at (:func:`flats.fit.draw.draw`'s ``alley_lines``;
    FOLLOWUPS 5). Empty without edges."""
    if lot.edges is None:
        return ()
    return tuple(
        (e.x1, e.y1, e.x2, e.y2) for e in lot.edges.of_class(EdgeClass.side) if e.alley
    )


def _aisle_runs(lot: QuadfitLot) -> tuple[Any, ...]:
    """The stretches of alley a row of stalls may back into on a lot with a
    rear alley: the rear line's (:attr:`QuadfitLot.rear_runs`), and, where
    an alley runs the whole of a side line too, that line's
    (:attr:`flats.score.screen.LotFacts.alley_at_side`). Without the second
    a court backing straight into the side alley read as off every alley
    (1N1E08AC 06100, 60 x 100 with an alley on two sides). Only side lines
    the alley was found along at every point; none where the rear alley runs
    part of its line, whose court is kept to that part."""
    facts = lot.facts
    if not (facts.alley_at_side and facts.alley_rear_whole) or lot.edges is None:
        return lot.rear_runs
    side = tuple(
        (e.x1, e.y1, e.x2, e.y2)
        for e in lot.edges.of_class(EdgeClass.side)
        if e.alley and whole(e.cover)
    )
    return (*lot.rear_runs, side) if side else lot.rear_runs


def _column_lines(lot: QuadfitLot) -> tuple[tuple[float, float, float, float], ...]:
    """The alley lines this plan's column of stalls stands along: the side
    alley's, or, for a plan stood endwise to the REAR alley
    (:attr:`flats.score.screen.LotFacts.alley_endwise`), the stretches of the
    rear line that alley covers (:attr:`QuadfitLot.rear_runs`)."""
    if lot.facts.alley_endwise:
        return tuple(line for run in lot.rear_runs for line in run)
    return _side_alley_lines(lot)


def _column_draw(
    design: Design, got: ZoneResolution, alley: Any, fit: Fit, lot: QuadfitLot
) -> dict[str, Any]:
    """The column keywords :func:`flats.fit.draw.draw` takes for ``fit``:
    nothing unless the fit stood its stalls in a column along an alley."""
    if not fit.column:
        return {}
    across = side_column_across(design, got, alley)
    if across is None:
        return {}
    return {"column_across_ft": across, "alley_lines": _column_lines(lot)}


def _street_lines(lot: QuadfitLot) -> tuple[tuple[float, float, float, float], ...]:
    """The lines the car may come in from: the front lot lines, and a
    private road the yards do not count (:attr:`QuadfitLot.access`)."""
    fronts: tuple[tuple[float, float, float, float], ...] = ()
    if lot.edges is not None:
        fronts = tuple((e.x1, e.y1, e.x2, e.y2) for e in lot.edges.of_class(EdgeClass.front))
    return fronts + tuple(a for a in lot.access if a not in fronts)


#: The field whose ``True`` bans parking between the building and ANY street
#: (Portland 33.266.120.C.1.a, Milwaukie 19.505.3.D.4.a).
PARKING_FRONT_BAN = "parking_front_prohibited"
#: The field whose ``True`` keeps parking behind the BUILDING LINE of every
#: street line (Portland 33.266.120.C.1.a(1), FOLLOWUPS 223).
PARKING_BEHIND_LINES = "parking_behind_building_lines"
#: The field naming the one street :data:`PARKING_BEHIND_LINES` holds the
#: court behind, where the code names one (Estacada NCR, Eagle Creek Rd);
#: absent or ``every`` is every street line, :data:`BEHIND_FRONT` the front
#: lot lines only.
PARKING_BEHIND_STREET = "parking_behind_building_lines_street"
#: The :data:`PARKING_BEHIND_STREET` value of a code silent on front-yard
#: parking whose front yard runs the lot's full width back to the building
#: (FOLLOWUPS 322).
BEHIND_FRONT = "front"


def court_yard_lines(s: "Screened") -> tuple[tuple[float, float, float, float], ...]:
    """The lines whose yard this plan's parking court may not stand in
    (Steph 2026-11-08, rulings.yaml
    ``2026-11-08-no-front-yard-parking-silent-codes``: "no" parking in the
    front yard where the code is silent; FOLLOWUPS 142).

    A yard is the code's, named by the plan's own lot lines
    (:attr:`Screened.lot` edges, as the plan resolved them):

    * every FRONT lot line: the front yard. That is both ends of a through
      lot where the code makes each a front (``front_lot_line_through``
      ``both``, ``manager``, and the both-fronts reading the unread and
      ``both_unless_no_access`` codes keep at its worst), and every street
      of a corner lot whose front is not named (``front_lot_line_corner``
      ``both``, an alley lot whose alley no namable front runs with). A
      through lot's far end the code lets the owner name the rear
      (``owner``) is a rear yard, and a court there is behind the building;
    * a private road only where the city counts it as a front lot line for
      the yards -- then it is a front edge of this reading (``private_drives
      .street``; Clackamas ZDO 202 exception 2 in the reading that takes
      access from it; Fairview's both readings, the worse kept). Steph
      2026-09-30: a private road is a way in for parking, and governs
      setbacks only where the city says so. A private road the yards do not
      count (:attr:`QuadfitLot.access`) makes no front yard: parking may
      face it;
    * where the code bans parking between the building and the street
      outright (``parking_front_prohibited`` true and not waived), EVERY
      street line -- the corner's side street and a through lot's far end
      renamed rear included (:attr:`Screened.street_edges`): the ban says
      "the street", not "the front yard".

    NOT a corner's side street (``street_side``) elsewhere: the code names
    that yard a street side yard, not a front yard, and a court reached
    from the side street (Steph 2026-10-02 / 10-05) stands in the side or
    rear yard. Alley lines are never streets.
    """
    lines: list[tuple[float, float, float, float]] = []

    def add(edges: LotEdges | None, classes: tuple[EdgeClass, ...]) -> None:
        if edges is None:
            return
        for e in edges.edges:
            line = (e.x1, e.y1, e.x2, e.y2)
            if e.cls in classes and not e.alley and line not in lines:
                lines.append(line)

    add(s.lot.edges, (EdgeClass.front,))
    if s.rules.get(PARKING_FRONT_BAN) is True and PARKING_FRONT_BAN not in set(s.rules.exempted):
        every = (EdgeClass.front, EdgeClass.street_side)
        add(s.lot.edges, every)
        add(getattr(s, "street_edges", None), every)
    return tuple(lines)


def court_behind_lines(s: "Screened") -> tuple[tuple[float, float, float, float], ...]:
    """The street lines whose BUILDING LINE this plan's parking court must
    stand behind (FOLLOWUPS 223): every front and street-side line, the
    corner's side street and a through lot's far end included, where
    ``parking_behind_building_lines`` holds and is not waived; none
    elsewhere.

    Portland 33.266.120.C.1.a bars vehicle area "between the primary
    structure and the street" except parking "located entirely behind the
    front and side street building lines of a primary structure", and a
    building line runs parallel to the lot line at the distance of the
    building's closest portion (33.910, Building Line). :func:`court_yard_lines`
    reads "between" over the stretch of a line the building and the court
    both face, which a court behind the building reaching past its flank
    toward the side street never does; these lines are read whole
    (:func:`flats.fit.draw.court_between`'s ``building_line``). A lane on
    the side street's flank of the building is kept out with the court, the
    court standing the room's whole width, so what C.1.b's 20 percent still
    measures in the side street yard is the drive in off the side street
    (``parking_side_street_yard_max_pct``, :func:`flats.score.paper.
    drive_in_side_street_yard`).

    A code that names one street, or the front lot lines alone
    (``parking_behind_building_lines_street``), holds only those."""
    if s.rules.get(PARKING_BEHIND_LINES) is not True or PARKING_BEHIND_LINES in set(
        s.rules.exempted
    ):
        return ()
    named = s.rules.get(PARKING_BEHIND_STREET)
    if named == BEHIND_FRONT:
        # Steph's answer for a silent code, over the front yard that code
        # draws. A zone that says where parking stands is not silent: its own
        # words (PARKING_FRONT_BAN) are read as they are.
        if s.rules.get(PARKING_FRONT_BAN) is True and PARKING_FRONT_BAN not in set(
            s.rules.exempted
        ):
            return ()
        return building_line.front_lines(s.lot.edges)
    only = None if named in (None, "every") else str(named)
    lines: list[tuple[float, float, float, float]] = []
    every = (EdgeClass.front, EdgeClass.street_side)
    for edges in (s.lot.edges, getattr(s, "street_edges", None)):
        if edges is None:
            continue
        for e in edges.edges:
            line = (e.x1, e.y1, e.x2, e.y2)
            if e.cls not in every or e.alley or line in lines:
                continue
            # A code naming one street (Steph 2026-12-08, Estacada NCR: the
            # Eagle Creek side only) releases a line read as lying on another
            # street; a line whose name is unread is held as the named one.
            if only is not None and e.street_name is not None and e.street_name != only:
                continue
            lines.append(line)
    return tuple(lines)


#: The field holding how far a parking area must stand off a street lot line
#: (Portland 33.266.120.C.2, "not allowed within the first 10 feet from a
#: front lot line").
PARKING_STREET_SETBACK = "parking_street_setback_ft"
#: The field whose ``True`` says :data:`PARKING_STREET_SETBACK` is stated of
#: the FRONT lot line only (Portland 33.266.120.C.2, Canby 16.41.050
#: (A)(4)(b)(1), Forest Grove Table 3-5).
PARKING_STREET_SETBACK_FRONT_ONLY = "parking_street_setback_front_only"
#: The side street's own required setback, which a front-only parking
#: setback, or one stated as "the required building setback", asks of a
#: corner's side street (Portland 33.266.120.C.2: "on corner lots, parking
#: spaces are not allowed within the side street setback").
SIDE_STREET_SETBACK = "setback_street_side_ft"
#: Whether the court-setback hold reads (:func:`court_setback_readings`):
#: None outside a lot's screen and at its top, where :func:`screen_lot`
#: answers the lot with the hold off first (False) and, only where that
#: answer's court stands in the setback, again with it on (True) -- so the
#: hold can only lower a colour (court-setback-2 finding 5).
_COURT_SETBACK: contextvars.ContextVar[bool | None] = contextvars.ContextVar(
    "court_setback", default=None
)
#: Feet a drawn court may come nearer a street line than the parking setback
#: and still be read clear of it: the drawing rounds every corner to 0.1 ft
#: (:func:`flats.fit.draw._coords`).
COURT_STREET_SETBACK_TOL_FT = 0.1


def court_setback_readings(
    s: "Screened",
) -> tuple[tuple[tuple[float, float, float, float, float], ...], ...]:
    """The street lot lines this plan's parking court must stand back from,
    each with the distance, as ``(x1, y1, x2, y2, feet)`` (the court-setback
    hold, rel20 move-read 1S2E17BD08000), one tuple of them per reading of
    which street is the front: one reading, except on a corner whose plan
    named no front and whose code lets the owner choose (below). Empty where
    the place states no ``parking_street_setback_ft``, or exempts it, or
    while the hold is off (:data:`_COURT_SETBACK`): the hold never fires.

    The number is a parking area's distance from a street lot line
    (:mod:`flats.rules.fields`), so it reaches:

    * every FRONT lot line (:attr:`Screened.lot` edges, as the plan resolved
      them: a through lot's two fronts, a private road the yards count),
      at the number;
    * every other street line -- a corner's side street, and a through lot's
      far end the owner may name the rear (:attr:`Screened.street_edges`) --
      at the number too, EXCEPT where the code states it of the front lot
      line only (``parking_street_setback_front_only``; Portland
      33.266.120.C.2, whose corner half is "within the side street setback")
      or as the required building setback (``same_as``; Troutdale 9.095(D)
      "the same distance as required building setbacks", Multnomah 39.6580
      "any required yard which abuts upon a street lot line"): there the
      side street is held to its own setback, as the envelope cut that line
      (``setback_street_side_ft``, or the front's where the zone states
      none, or Portland's off-corridor number), the parking number where
      nothing was read.

    Alley lines are never streets, and a private road the yards do not count
    (:attr:`QuadfitLot.access`) makes no street lot line (Steph 2026-09-30).
    The court is measured whole, stalls and aisle: the drawing does not seat
    the stalls inside it, so a court whose aisle alone stands in the setback
    is held too (conservative)."""
    if _COURT_SETBACK.get() is False:
        return ()
    rules = s.rules
    exempted = set(rules.exempted)
    if PARKING_STREET_SETBACK in exempted:
        return ()
    feet = rules.get(PARKING_STREET_SETBACK)
    if isinstance(feet, bool) or not isinstance(feet, (int, float)) or feet <= 0:
        return ()
    front = float(feet)
    side = front
    values = getattr(rules, "values", None)
    held = values.get(PARKING_STREET_SETBACK) if isinstance(values, Mapping) else None
    own_yard = rules.get(PARKING_STREET_SETBACK_FRONT_ONLY) is True or (
        getattr(held, "same_as", None) is not None
    )
    # The side street's own setback, line by line, as the envelope cut it
    # (:meth:`flats.geom.envelope.Setbacks.for_edge`: the street-side
    # number, or the front's where the zone states none, the Map 130-1
    # off-corridor number on a line read off it). Without the envelope's
    # numbers, the street-side number, else the front's, else the parking
    # number.
    cut = getattr(getattr(s, "envelope", None), "setbacks", None) if own_yard else None
    if own_yard:
        for name in (SIDE_STREET_SETBACK, "setback_front_ft"):
            own = 0.0 if name in exempted else rules.get(name)
            if isinstance(own, (int, float)) and not isinstance(own, bool):
                side = float(own)
                break
    # A corner the plan named a front on (Portland 33.910: the shortest
    # street line) has one front; the other street is its side street.
    # A corner the plan named none on -- its alley would be renamed under
    # the code's front (:func:`flats.geom.corner.front_bearings`), or the
    # front was put back -- is still read against the front its code makes
    # (:func:`flats.geom.corner.code_fronts`; court-setback-2 finding 1:
    # 14 Portland corners on an alley held at 10 ft along the side street).
    # Where the owner may choose between two, the court is held only where
    # it stands in the setback under each (finding 2): the rest of such a
    # plan was read with every street a front, stricter than either.
    lot_edges = s.lot.edges
    named = getattr(s, "front_deg", None)
    fronts: tuple[float | None, ...] = (None,)
    # Two streets of which nobody can say which is the front are no choice
    # (FOLLOWUPS 361): the court must clear the lines of each.
    doubt = named is None and front_doubt(lot_edges, front_lot_line_rule(rules))
    if lot_edges is not None and is_corner(lot_edges):
        if named is not None:
            fronts = (float(named),)
        else:
            design = getattr(s, "design", None)
            rule = front_lot_line_rule(rules)
            fronts = code_fronts(
                lot_edges,
                rule,
                min_depth_ft=front_min_depth_ft(rules, design) if rule == "depth" and design else None,
            ) or (None,)
    street_edges = getattr(s, "street_edges", None)
    readings: list[tuple[tuple[float, float, float, float, float], ...]] = []
    for f in fronts:
        got = _setback_reading(
            lot_edges if f is None or lot_edges is None else name_front(lot_edges, f),
            street_edges, front, side, cut,
        )
        if not got:
            if doubt:
                continue
            # Clear of every line under this front: nothing is held.
            return ()
        if got not in readings:
            readings.append(got)
    if doubt and readings:
        return (tuple(dict.fromkeys(line for reading in readings for line in reading)),)
    return tuple(readings)


def _setback_reading(
    lot_edges: LotEdges | None,
    street_edges: LotEdges | None,
    front: float,
    side: float,
    cut: Any,
) -> tuple[tuple[float, float, float, float, float], ...]:
    """One reading of :func:`court_setback_readings`: the street lines of
    ``lot_edges`` (as named) and ``street_edges``, each with its distance."""
    out: list[tuple[float, float, float, float, float]] = []
    seen: set[tuple[float, float, float, float]] = set()
    if lot_edges is not None:
        for e in lot_edges.edges:
            line = (e.x1, e.y1, e.x2, e.y2)
            if e.cls is EdgeClass.front and not e.alley and line not in seen:
                seen.add(line)
                out.append((*line, front))
    for edges in (lot_edges, street_edges):
        if edges is None:
            continue
        for e in edges.edges:
            line = (e.x1, e.y1, e.x2, e.y2)
            if e.cls not in (EdgeClass.front, EdgeClass.street_side) or e.alley or line in seen:
                continue
            seen.add(line)
            need = cut.for_edge(e) if cut is not None and edges is lot_edges else side
            if need > 0:
                out.append((*line, float(need)))
    return tuple(out)


def court_setback_lines(s: "Screened") -> tuple[tuple[float, ...], ...]:
    """:func:`court_setback_readings` as the drawing's rows: each line
    ``(x1, y1, x2, y2, feet)`` where there is one reading, and with the
    reading's number as a sixth value where there are several -- a court is
    held only where it stands too near a line of EVERY reading
    (:func:`flats.fit.draw._setback_bad`). Empty where nothing is held."""
    readings = court_setback_readings(s)
    if len(readings) == 1:
        return readings[0]
    return tuple((*line, float(k)) for k, lines in enumerate(readings) for line in lines)


def court_in_street_setback(s: "Screened", parked: Any) -> bool:
    """Whether the court ``parked`` stands nearer one of the lines of every
    reading of :func:`court_setback_readings` than its distance, past the
    drawing's rounding (:data:`COURT_STREET_SETBACK_TOL_FT`)."""
    from shapely.geometry import LineString

    readings = court_setback_readings(s)
    return bool(readings) and all(
        any(
            parked.distance(LineString(((x1, y1), (x2, y2)))) < feet - COURT_STREET_SETBACK_TOL_FT
            for x1, y1, x2, y2, feet in lines
        )
        for lines in readings
    )


def _building_line_tol(s: "Screened") -> float:
    """Feet a court may stand past a street's building line read whole: the 3
    ft Steph lets a corner's skewed street leave (rulings.yaml
    ``2026-11-28-corner-court-sliver-3ft``), and only the drawing's own
    rounding on a lot with no corner whose code keeps the front yard alone
    clear (``2026-12-22-front-yard-full-width-silent-codes``)."""
    if s.rules.get(PARKING_BEHIND_STREET) == BEHIND_FRONT and not s.lot.facts.corner:
        return building_line.AHEAD_TOL_FT
    return COURT_BUILDING_LINE_SLIVER_FT


def court_in_front_yard(
    s: "Screened", drawing: Mapping[str, Any] | None = None, *, full_width: bool = True
) -> bool:
    """Whether ``drawing`` (``s``'s own where omitted) stands its parking
    court between its building and one of :func:`court_yard_lines`, or in
    front of the building line of one of :func:`court_behind_lines`
    (FOLLOWUPS 223), or nearer a street lot line than the code lets parking
    stand (:func:`court_setback_lines`; Portland 33.266.120.C.2, the rel20
    move-read's 1S2E17BD08000, whose court behind a zero-setback building
    ran to 0.1 ft of the front lot line). False where nothing fitting is
    drawn, or no court: a fit that fell short shows its shortfall, not a
    place the court would stand. ``full_width`` off leaves out a silent code's
    front yard read across the whole lot (:data:`BEHIND_FRONT`)."""
    from shapely.geometry import Polygon

    from flats.fit.draw import court_between

    drawing = s.drawing if drawing is None else drawing
    if not drawing or not drawing.get("fits"):
        return False
    ring, court = drawing.get("building"), drawing.get("court")
    if not (ring and len(ring) >= 4 and court and len(court) >= 4):
        return False
    building, parked = Polygon(ring), Polygon(court)
    if court_in_street_setback(s, parked):
        return True
    silent = s.rules.get(PARKING_BEHIND_STREET) == BEHIND_FRONT
    behind = () if silent and not full_width else court_behind_lines(s)
    if court_between(building, parked, behind, building_line=True):
        return True
    if building_line.court_ahead(
        building, parked, (s.lot.edges, getattr(s, "street_edges", None)), behind,
        _building_line_tol(s),
    ):
        return True
    lines = court_yard_lines(s)
    if not court_between(building, parked, lines):
        return False
    return not front_parking_allowed(s, building, parked, lines)


def front_parking_allowed(
    s: "Screened",
    building: Any,
    court: Any,
    lines: Sequence[tuple[float, float, float, float]],
) -> bool:
    """Whether the code itself lets ``court`` stand between ``building`` and
    the street lines of :func:`court_yard_lines` it stands in front of
    (Steph 2026-11-09, rulings.yaml
    ``2026-11-09-clackamas-front-parking-follow-zdo``: "Follow the county's
    rules.").

    Clackamas ZDO 845.02(D): garages and off-street parking areas "shall
    not be located between a building and a public street ... except" where
    (1) "separated from the street by a dwelling", or (2) "the combined width
    of all garages and off-street parking areas located between a building
    and a public street does not exceed a total of 50 percent of the street
    frontage". True only where the zone says so
    (``parking_front_share_allowed``), no outright ban stands, EVERY line
    the court stands in front of is read as a public street
    (:attr:`flats.geom.edges.Edge.public_road`: a private road the yards
    count, or a street s4 did not read, keeps the hold), and the court on
    this drawing faces no more than ``parking_area_max_frontage_pct`` of any
    one street's frontage (:func:`flats.fit.frontage.street_runs`, every
    street: Steph 2026-10-14's any-street reading of the same cap). The
    court's whole ring is the parking measured -- at least the stalls and
    aisle, never the lane. Limb (1) is never measured, so never opens a lot.
    Anything unmeasured is False: the hold stays.
    """
    import shapely

    from flats.fit.draw import court_between

    rules = s.rules
    if rules.get(PARKING_FRONT_SHARE) is not True:
        return False
    if rules.get(PARKING_FRONT_BAN) is True and PARKING_FRONT_BAN not in set(rules.exempted):
        return False
    cap = rules.get("parking_area_max_frontage_pct")
    edges = getattr(s, "street_edges", None) or s.lot.edges
    ground = s.lot.lot_geom
    if cap is None or edges is None or ground is None or ground.is_empty:
        return False
    public = {
        (e.x1, e.y1, e.x2, e.y2)
        for lot_edges in (s.lot.edges, edges)
        if lot_edges is not None
        for e in lot_edges.edges
        if e.public_road and not e.alley and e.cls in (EdgeClass.front, EdgeClass.street_side)
    }
    faced = [line for line in lines if court_between(building, court, (line,))]
    if not faced or any(line not in public for line in faced):
        return False
    parked = shapely.make_valid(court).intersection(ground)
    if parked.is_empty:
        return False
    # At the most the looks allow (:func:`street_runs_bounded`): a court
    # counted at the cap may be over it, and the hold stays (rel9 F1).
    runs = street_runs_bounded(ground, edges, parked, building)
    if not runs:
        return False
    return max(r[2] for r in runs) <= float(cap)


#: Shortest street lot line whose direction the doors may face
#: (:func:`door_bearings`): a corner's rounding or a chamfer is a few feet of
#: line at half the corner's angle, which a building does not face.
DOOR_LINE_MIN_FT = 20.0
#: How much further from a street than the building's nearest point the
#: wall carrying the doors may stand and still face that street, as drawn
#: (:func:`drawn_door_turned`). A judgement (rel4 move-read finding 2): a
#: corner building in its corner stands each wall off its own street by
#: that street's setback, and the two setbacks differ by up to about a front
#: yard; a wall that looks across the whole lot to a street hundreds of feet
#: away while the building's end sits on the near street (Hillsboro
#: 1N227DD17200, 388 ft) does not face it.
DOOR_STREET_REACH_FT = 20.0
#: The drawn wall's bearing may differ from the street line's by the
#: placement's rounding as well as the code's angle: the fit stands at the
#: lot's measured front bearing, the drawn ring is rounded to 0.1 ft.
DOOR_DRAWN_SLACK_DEG = 2.0


def _door_streets(edges: "LotEdges") -> tuple[Edge, ...]:
    """The street lot lines a front door may face: front or a corner's side
    street, never an alley, never a line only a private drive makes where
    the code does not count it (:attr:`Edge.door_street`)."""
    return tuple(
        e
        for e in edges.edges
        if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley and e.door_street
    )


#: The most two touching short door-street pieces may turn at their joint
#: and still be one curved frontage (:func:`_curved`). A judgement
#: (coordinator 2026-11-28, fg5 Q2): a street corner turns 60 degrees or
#: more; the bowed frontage of 1S123AB00100 turns at most 39.
CURVE_TURN_MAX_DEG = 45.0
#: Two pieces touch where their ends lie this close (s4 rounds to 0.01 ft).
_TOUCH_FT = 0.5


def _touch(a: Edge, b: Edge) -> bool:
    return any(
        math.hypot(p[0] - q[0], p[1] - q[1]) <= _TOUCH_FT
        for p in ((a.x1, a.y1), (a.x2, a.y2))
        for q in ((b.x1, b.y1), (b.x2, b.y2))
    )


def _curved(lines: Sequence[Edge]) -> frozenset[int]:
    """The indexes of ``lines`` that are pieces of a curved frontage: runs of
    two or more touching pieces, each shorter than :data:`DOOR_LINE_MIN_FT`,
    each joint turning no more than :data:`CURVE_TURN_MAX_DEG`, together at
    least :data:`DOOR_LINE_MIN_FT` long. Each piece's own direction is a
    street direction: the street bends past it. A lone short piece -- a jog
    where two plats meet, a corner stub -- is no run (coordinator
    2026-11-28, fg5 Q2: 1S123AB00100 against 1S201DD04000)."""
    short = [i for i, e in enumerate(lines) if e.length_ft < DOOR_LINE_MIN_FT]
    group = {i: i for i in short}

    def root(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    for n, i in enumerate(short):
        for j in short[n + 1:]:
            a, b = lines[i], lines[j]
            if _touch(a, b) and bearing_delta(a.bearing_deg, b.bearing_deg) <= CURVE_TURN_MAX_DEG:
                group[root(i)] = root(j)
    runs: dict[int, list[int]] = {}
    for i in short:
        runs.setdefault(root(i), []).append(i)
    return frozenset(
        i
        for run in runs.values()
        if len(run) >= 2 and sum(lines[k].length_ft for k in run) >= DOOR_LINE_MIN_FT
        for i in run
    )


def _direction_ft(bearing: float, lines: Sequence[Edge], skip: Iterable[int] = ()) -> float:
    """How much of ``lines`` runs within :data:`BEARING_CLUSTER_TOL_DEG` of
    ``bearing``: the street line behind one street direction. A direction
    one piece of a curved frontage runs (:func:`_curved`) has the whole
    run behind it. The lines indexed in ``skip`` (the pieces of a bent
    frontage, :func:`_bent_runs`) are left out."""
    if skip:
        gone = set(skip)
        lines = [e for i, e in enumerate(lines) if i not in gone]
    tol = BEARING_CLUSTER_TOL_DEG
    got = sum(e.length_ft for e in lines if bearing_delta(e.bearing_deg, bearing) <= tol)
    curve = _curved(lines)
    if any(bearing_delta(lines[i].bearing_deg, bearing) <= tol for i in curve):
        got = max(got, DOOR_LINE_MIN_FT)
    return got


#: Longest door street line that is a piece of a bent frontage
#: (:func:`_bent_runs`) rather than a street the doors may face on its own
#: bearing. A judgement (coordinator call 2026-12-12, curve-entrance; FOLLOWUPS
#: 261 (b)): s4 draws a cul-de-sac bulb or a curving street as chords of 13 to
#: 28 ft (1S128CB02600, 1N128DC00400, 22E07AC02700), and a corner's straight
#: street runs longer.
CURVE_PIECE_MAX_FT = 40.0
#: How far out from a door wall the street in front of it is looked for
#: (:func:`_run_faced`): past any lot; the reach is held separately
#: (:data:`DOOR_STREET_REACH_FT`).
_BAND_FT = 2000.0


def _bent_runs(lines: Sequence[Edge]) -> tuple[tuple[int, ...], ...]:
    """The bent frontages among the door street ``lines``, each as the
    indexes of its pieces in order along the street: touching lines each
    shorter than :data:`CURVE_PIECE_MAX_FT`, each joint turning no more than
    :data:`CURVE_TURN_MAX_DEG`, together at least :data:`DOOR_LINE_MIN_FT`
    long, whose directions spread more than :data:`BEARING_CLUSTER_TOL_DEG`
    -- a cul-de-sac bulb, a curving street -- never a straight frontage
    drawn in two pieces, nor a corner's rounding between two straight
    streets at least :data:`~flats.geom.corner.CORNER_MIN_DEG` apart, whose
    streets are read line by line as before.

    On such a frontage "the street" a main entrance faces, or stands within
    the code's angle of (WashCo CDC 430-84, Beaverton 60.05.60.2.S1, ZDO
    845.02(B), Portland 33.110.230.C), is the stretch of it the door wall
    looks at (:func:`_run_faced`), never the bearing of one short piece of
    it: a bulb's pieces fan 40 degrees and more, and a building turned 70
    to 90 degrees off the bulb passed against a 22 ft piece past its end
    (FOLLOWUPS 261, 1N128DC00400). A judgement where no code defines the
    street of a curve (coordinator call 2026-12-12)."""
    short = [i for i, e in enumerate(lines) if e.length_ft < CURVE_PIECE_MAX_FT]
    near: dict[int, list[int]] = {i: [] for i in short}
    for n, i in enumerate(short):
        for j in short[n + 1:]:
            a, b = lines[i], lines[j]
            if _touch(a, b) and bearing_delta(a.bearing_deg, b.bearing_deg) <= CURVE_TURN_MAX_DEG:
                near[i].append(j)
                near[j].append(i)
    seen: set[int] = set()
    out: list[tuple[int, ...]] = []
    for i in short:
        if i in seen:
            continue
        group, todo = [], [i]
        while todo:
            k = todo.pop()
            if k in seen:
                continue
            seen.add(k)
            group.append(k)
            todo.extend(near[k])
        if len(group) < 2 or sum(lines[k].length_ft for k in group) < DOOR_LINE_MIN_FT:
            continue
        spread = max(
            bearing_delta(lines[a].bearing_deg, lines[b].bearing_deg) for a in group for b in group
        )
        if spread <= BEARING_CLUSTER_TOL_DEG:
            continue
        # A corner's rounding between two straight streets is no bent
        # frontage: each street is read on its own line, as before.
        beside = [
            j
            for j, e in enumerate(lines)
            if e.length_ft >= CURVE_PIECE_MAX_FT and any(_touch(e, lines[k]) for k in group)
        ]
        if any(
            bearing_delta(lines[a].bearing_deg, lines[b].bearing_deg) >= CORNER_MIN_DEG
            for a in beside
            for b in beside
        ):
            continue
        ends = [k for k in group if len(near[k]) == 1]
        chain = [min(ends)] if ends else []
        while chain:
            step = [k for k in near[chain[-1]] if k not in chain]
            if not step:
                break
            chain.append(step[0])
        # A branching or closed group has no order along a street: it is
        # kept unordered, and no stretch of it is credited (:func:`_run_faced`).
        out.append(tuple(chain) if len(chain) == len(group) else tuple(sorted(group)) + (-1,))
    return tuple(out)


def _run_points(lines: Sequence[Edge], run: Sequence[int]) -> tuple[tuple[float, float], ...]:
    """The bent frontage ``run`` (:func:`_bent_runs`) as one line of points
    in order along the street; empty where it has no order."""
    if not run or run[-1] < 0:
        return ()
    pts: list[tuple[float, float]] = []
    for n, k in enumerate(run):
        e = lines[k]
        a, b = (e.x1, e.y1), (e.x2, e.y2)
        if n == 0:
            if len(run) > 1:
                nxt = lines[run[1]]
                ends = ((nxt.x1, nxt.y1), (nxt.x2, nxt.y2))
                if min(math.dist(a, q) for q in ends) < min(math.dist(b, q) for q in ends):
                    a, b = b, a
            pts.extend((a, b))
            continue
        if math.dist(pts[-1], b) < math.dist(pts[-1], a):
            a, b = b, a
        pts.append(b)
    return tuple(pts)


def _run_faced(
    wall: tuple[Sequence[float], Sequence[float]],
    centre: tuple[float, float],
    run: Sequence[tuple[float, float]],
    tol_deg: float,
    reach_ft: float,
) -> bool:
    """Whether the door ``wall`` of a building centred on ``centre`` faces
    the bent frontage ``run`` (:func:`_run_points`): the stretch of it
    straight out in front of the wall -- between the lines square to the
    wall at its two ends, on the side away from the building -- is at
    least :data:`DOOR_LINE_MIN_FT` long, its chord stands within
    ``tol_deg`` (and :data:`DOOR_DRAWN_SLACK_DEG`) of the wall, and it lies
    no further from the wall than ``reach_ft``. A piece of the bend beside
    the building's end, or a sliver of it, is no street the doors face
    (FOLLOWUPS 261 (b); coordinator call 2026-12-12)."""
    from shapely.geometry import LineString, Point, Polygon

    if len(run) < 2:
        return False
    (ax, ay), (bx, by) = (float(wall[0][0]), float(wall[0][1])), (float(wall[1][0]), float(wall[1][1]))
    length = math.hypot(bx - ax, by - ay)
    if length <= 0.0:
        return False
    nx, ny = -(by - ay) / length, (bx - ax) / length
    mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
    if (centre[0] - mx) * nx + (centre[1] - my) * ny > 0.0:
        nx, ny = -nx, -ny
    band = Polygon(
        (
            (ax, ay),
            (bx, by),
            (bx + nx * _BAND_FT, by + ny * _BAND_FT),
            (ax + nx * _BAND_FT, ay + ny * _BAND_FT),
        )
    )
    street = LineString(run)
    seen = street.intersection(band)
    if seen.is_empty or seen.length < DOOR_LINE_MIN_FT:
        return False
    parts = getattr(seen, "geoms", (seen,))
    along = [street.project(Point(p)) for g in parts if hasattr(g, "coords") for p in g.coords]
    if not along:
        return False
    p0, p1 = street.interpolate(min(along)), street.interpolate(max(along))
    chord = bearing_deg(p0.x, p0.y, p1.x, p1.y)
    face = bearing_deg(ax, ay, bx, by)
    if bearing_delta(face, chord) > tol_deg + DOOR_DRAWN_SLACK_DEG:
        return False
    return LineString(((ax, ay), (bx, by))).distance(seen) <= reach_ft


def street_directions(lot: "QuadfitLot", edges: "LotEdges | None" = None) -> tuple[float, ...]:
    """``lot``'s front bearings that a front door may face: each with at
    least :data:`DOOR_LINE_MIN_FT` of door street line running its way
    (:func:`_door_streets`, :func:`_direction_ft`). s4 clusters the frontage
    by length, but a lone short piece far off the rest -- a 2 ft jog where
    two plats meet, an 8 ft corner stub -- starts its own cluster, and a
    door turned 80 degrees off the street passed facing it (FOLLOWUPS 64
    round 5, fg5 #35: 1S201DD04000). A frontage bowed into pieces none 20 ft
    long keeps every direction it bends through (:func:`_curved`,
    1S123AB00100). Where s4
    traced no edges the front bearings stand as read."""
    edges = lot.edges if edges is None else edges
    if edges is None:
        return tuple(float(b) for b in lot.front_bearings)
    lines = _door_streets(edges)
    got = tuple(float(b) for b in lot.front_bearings if _direction_ft(float(b), lines) >= DOOR_LINE_MIN_FT)
    if got or not lines:
        return got
    # A lot whose whole street frontage is short (a flag lot's pole end) has
    # no other street its doors could face: the short line is its street,
    # no jog off another. A judgement (fg5 worker 2026-11-28, after the
    # coordinator's Q2 call that only a jog is dropped); run 134 read it so.
    return tuple(float(b) for b in lot.front_bearings if _direction_ft(float(b), lines) > 0.0)


def door_bearings(lot: "QuadfitLot", edges: "LotEdges | None" = None) -> tuple[float, ...]:
    """The directions of the streets ``lot`` abuts, the ones its doors may
    face where the code makes them face a street
    (:func:`flats.score.paper.door_limit`): its front bearings with a street
    line behind them (:func:`street_directions`), and every street lot line
    a door may face (:func:`_door_streets`) at least
    :data:`DOOR_LINE_MIN_FT` long (rel4 move-read finding 2)."""
    edges = lot.edges if edges is None else edges
    out = list(street_directions(lot, edges))
    if edges is not None:
        for e in _door_streets(edges):
            if e.length_ft >= DOOR_LINE_MIN_FT and all(bearing_delta(e.bearing_deg, b) > 1e-6 for b in out):
                out.append(float(e.bearing_deg))
    return tuple(out)


def front_doors(
    here: "QuadfitLot",
    rules: "ZoneResolution",
    design: Design,
    front: float | None,
    streets: "LotEdges | None" = None,
) -> tuple[tuple[float, ...], float] | None:
    """The directions and angle ``design``'s door face is bound to on the
    plan that takes ``front`` as a corner lot's front, where the code makes
    the front the street the building faces (``front_lot_line_corner:
    entrance``; :func:`flats.geom.corner.entrance_doors`, FOLLOWUPS 233).
    None where nothing ties the doors to the front: another rule, no front
    named, a design whose door face is not stated (the screen keeps the
    worse front for it instead), or the side-door search, whose doors face
    a side yard and which is held out of GREEN already (:func:`side_doors`).
    ``streets`` is the lot's edges as the streets lie (``here.edges`` where
    not given)."""
    if design.door_face != "width" or here.facts.entrance_side_fit is not None:
        return None
    return entrance_doors(
        front_lot_line_rule(rules),
        front,
        door_bearings(here, streets),
        here.front_bearings,
        door_limit(rules, design),
    )


def _door_lines(lot: "QuadfitLot") -> tuple[tuple[float, float, float, float], ...]:
    """The street lot lines the doors may face, as drawn: every door street
    line (:func:`_door_streets`) whose direction has
    :data:`DOOR_LINE_MIN_FT` of such line behind it (:func:`_direction_ft`)
    -- so a wall is credited only against the stretch of street it faces,
    never a short stub of a line the rest of which is a drive or a side
    lot line (FOLLOWUPS 64 round 5, fg5 #22)."""
    if lot.edges is None:
        return ()
    lines = _door_streets(lot.edges)
    bent = {k for run in _bent_runs(lines) for k in run if k >= 0}
    got = tuple(
        (e.x1, e.y1, e.x2, e.y2)
        for i, e in enumerate(lines)
        if i not in bent and _direction_ft(e.bearing_deg, lines, bent) >= DOOR_LINE_MIN_FT
    )
    if got or bent:
        # A bent frontage's pieces are faced as one street, as drawn
        # (:func:`_door_runs`), never one by one (FOLLOWUPS 261 (b)).
        return got
    # A frontage short all along is still the street (:func:`street_directions`).
    return tuple((e.x1, e.y1, e.x2, e.y2) for e in lines)


def _door_runs(lot: "QuadfitLot") -> tuple[tuple[tuple[float, float], ...], ...]:
    """The bent frontages the doors may face (:func:`_bent_runs`), each as
    one line of points along the street (:func:`_run_points`); a frontage
    with no order stands as no points, faced by no wall."""
    if lot.edges is None:
        return ()
    lines = _door_streets(lot.edges)
    return tuple(_run_points(lines, run) for run in _bent_runs(lines))


def _doors_face_a_street(
    ring: Sequence[Sequence[float]],
    width_ft: float,
    lines: Sequence[tuple[float, float, float, float]],
    tol_deg: float,
    runs: Sequence[Sequence[tuple[float, float]]] = (),
) -> bool:
    """Whether the drawn building ``ring`` stands one of its long walls --
    the faces as long as the design's ``width``, either of which may carry
    the doors -- toward one of the street ``lines``: within ``tol_deg``
    (and :data:`DOOR_DRAWN_SLACK_DEG`) of the line's direction, and no more
    than :data:`DOOR_STREET_REACH_FT` further from it than the building's
    nearest point is from any street line. A bent frontage in ``runs``
    (:func:`_door_runs`) is faced only by a wall it lies in front of
    (:func:`_run_faced`)."""
    from shapely.geometry import LineString, Polygon

    pts = [tuple(p) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    runs = [tuple(r) for r in runs if len(r) >= 2]
    if len(pts) < 3 or not (lines or runs):
        return False
    sides = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    longest = max(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in sides)
    walls = [
        (a, b)
        for a, b in sides
        if abs(math.hypot(b[0] - a[0], b[1] - a[1]) - width_ft) <= 1.0
        or math.hypot(b[0] - a[0], b[1] - a[1]) >= longest - 1e-6
    ]
    streets = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in lines]
    bends = [LineString(r) for r in runs]
    building = Polygon(pts)
    nearest = min(building.distance(line) for line in (*streets, *bends))
    centre = (building.centroid.x, building.centroid.y)
    for a, b in walls:
        wall = LineString((a, b))
        face = bearing_deg(a[0], a[1], b[0], b[1])
        for (x1, y1, x2, y2), line in zip(lines, streets):
            if bearing_delta(face, bearing_deg(x1, y1, x2, y2)) > tol_deg + DOOR_DRAWN_SLACK_DEG:
                continue
            if wall.distance(line) <= nearest + DOOR_STREET_REACH_FT:
                return True
        for run in runs:
            if _run_faced((a, b), centre, run, tol_deg, nearest + DOOR_STREET_REACH_FT):
                return True
    return False


def drawn_door_turned(s: "Screened", drawing: Mapping[str, Any] | None = None) -> bool:
    """Whether ``drawing`` (``s``'s own where omitted) stands the building
    with its door face more than :data:`flats.score.paper.ENTRANCE_TURN_DEG`
    off every street direction, where the zone's entrance standard is
    unsettled (:func:`flats.score.paper.entrance_unsettled`; FOLLOWUPS 153).

    The screen reads the fit's angle; the court's turn, the hose's, the
    flatter spot's and the maximum front setback's search draw the same fit
    at other angles and keep only the drawing, so the building shown can
    stand turned while the fit faced the street (rel4). The door face is the
    drawn building's side as long as the design's ``width``. False where
    nothing fitting is drawn, the lot names no street direction, or the
    standard is settled.

    Where the code settles it -- the doors must face a street
    (:func:`flats.score.paper.door_limit`) -- the fit already stands the
    door face along a street the lot abuts, and the drawing is read for
    whether it holds that face TOWARD one (:func:`_doors_face_a_street`):
    True where it does not (rel4 move-read finding 2)."""
    if s.design.door_face != "width":
        return False
    limit = door_limit(s.rules, s.design)
    if limit is not None:
        drawing = s.drawing if drawing is None else drawing
        if not drawing or not drawing.get("fits"):
            return False
        ring = drawing.get("building")
        lines = _door_lines(s.lot)
        runs = _door_runs(s.lot)
        if (lines or runs) and front_doors(s.lot, s.rules, s.design, s.front_deg) is not None:
            # The front is the street the building faces (FOLLOWUPS 233):
            # only the front street's lines count.
            front = float(s.front_deg)
            lines = tuple(
                ln for ln in lines
                if bearing_delta(bearing_deg(*ln), front) <= BEARING_CLUSTER_TOL_DEG
            )
            runs = tuple(
                run for run in runs
                if any(
                    bearing_delta(bearing_deg(*p, *q), front) <= BEARING_CLUSTER_TOL_DEG
                    for p, q in zip(run, run[1:])
                )
            )
            if not (lines or runs):
                return True
        if not ring or len(ring) < 4:
            return False
        if not lines and not runs:
            return False
        if not lines and not any(runs):
            # Only a bent frontage with no order along it: nothing the
            # doors are seen to face (FOLLOWUPS 261 (b)).
            return True
        return not _doors_face_a_street(ring, s.design.footprint.width_ft, lines, limit, runs)
    if not entrance_unsettled(s.rules, s.design):
        return False
    drawing = s.drawing if drawing is None else drawing
    if not s.lot.front_bearings or not drawing or not drawing.get("fits"):
        return False
    # A front bearing with no street line behind it is no street the door
    # faces (:func:`street_directions`); a lot left with none stands turned.
    bearings = street_directions(s.lot)
    if not bearings:
        return True
    ring = drawing.get("building")
    if not ring or len(ring) < 4:
        return False
    pts = [tuple(p) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    sides = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    width = s.design.footprint.width_ft
    a, b = min(
        sides,
        key=lambda w: abs(math.hypot(w[1][0] - w[0][0], w[1][1] - w[0][1]) - width),
    )
    face = bearing_deg(a[0], a[1], b[0], b[1])
    lines = _door_streets(s.lot.edges) if s.lot.edges is not None else ()
    bent = {k for run in _bent_runs(lines) for k in run if k >= 0}
    if not bent:
        return min(bearing_delta(face, x) for x in bearings) > ENTRANCE_TURN_DEG
    # A bent frontage is faced as one street, by the wall it lies in front
    # of, never by one piece's bearing (FOLLOWUPS 261 (b)).
    straight = [x for x in bearings if _direction_ft(x, lines, bent) >= DOOR_LINE_MIN_FT]
    if straight and min(bearing_delta(face, x) for x in straight) <= ENTRANCE_TURN_DEG:
        return False
    runs = [r for r in _door_runs(s.lot) if r]
    return not (runs and _doors_face_a_street(ring, width, (), ENTRANCE_TURN_DEG, runs))


#: How far out behind its court a WHOLE rear alley (or a side alley, beside a
#: column) is looked for: past any lot's depth. What lies between is the
#: lot's own ground (:func:`flats.fit.draw.court_on_stretch` ``ground``).
ALLEY_OUT_FT = 10_000.0


def alley_stretch(
    lot: QuadfitLot,
    design: Design,
    rules: ZoneResolution,
    envelope: "Envelope | None",
    fit: Fit,
) -> AlleyStretch | None:
    """Where this plan's court has to stand when a rear alley is its aisle
    (Steph 2026-09-28, rulings.yaml ``2026-09-28-partial-alley``; FOLLOWUPS
    3(c)); None where it is not -- no rear alley, a column or beside court,
    or a court that keeps its own aisle
    (:func:`flats.score.paper.court_depth` charged no back-out).

    An alley along PART of the line serves only against the covered run. One
    along the WHOLE line serves a court anywhere along it, but only one that
    FACES it: straight out behind the court's far edge over the lot's own
    ground (``out_ft``). A corner lot's building can face the side street,
    its court backing onto the neighbour with the alley at its end only, and
    until 2026-12-15 such a court was let off its aisle too (fg7 read W1:
    149 Portland GREENs, 102 of them too shallow for a court of their own).

    The row is the charged floor (:func:`flats.score.paper._row_ft`), as the
    depth is charged. The court's far edge may stand off the alley by the
    strip the envelope lost at the rear -- or the planted strip kept off the
    line, where that is wider -- and the probe's foot, as
    :func:`flats.geom.alley.usable_run_ft` measured the run."""
    alley = lot.facts.alley
    if alley is None or not alley.at_rear or not lot.rear_runs:
        return None
    if fit.column or fit.beside:
        return None
    _court, used = court_depth(design, rules, alley, corner=lot.facts.corner, fix=_fix(fit))
    if "parking_alley_backout_ft" not in used:
        return None
    rear = 0.0 if envelope is None else _rear_ft(envelope, rules)
    reach = max(rear, lot_line_buffer_ft(rules)) + RUN_PROBE_FT
    return AlleyStretch.of(
        _aisle_runs(lot),
        _row_ft(design, rules, alley, None),
        reach,
        out_ft=ALLEY_OUT_FT if alley.rear_whole else 0.0,
    )


def _court_reaches_stretch(
    lot: QuadfitLot,
    design: Design,
    rules: ZoneResolution,
    envelope: "Envelope",
    fit: Fit,
    fitter: Fitter,
    stretch: AlleyStretch,
    short_ft: float = 0.0,
) -> bool:
    """Whether any window ``fitter`` holds stands this plan's court -- the
    shallow one the alley's back-out allows -- against the stretch of alley
    it backs into (:func:`flats.fit.draw.stretch_window`): the court the fit
    charged, drawn as :func:`drawing_for` draws it."""
    alley, corner = lot.facts.alley, lot.facts.corner
    court = court_depth(design, rules, alley, corner=corner, fix=_fix(fit))[0]
    across = court_across(design, rules, alley, corner=corner)
    beyond = _court_beyond_rear(
        design, rules, envelope.rear_cut_ft, alley, corner=corner, fix=_fix(fit),
        lot_width_ft=lot.facts.lot_width_ft,
    )
    return stretch_window(
        fitter,
        fit,
        width_ft=design.footprint.width_ft,
        depth_ft=design.footprint.depth_ft,
        court_depth_ft=court,
        court_beyond_ft=beyond,
        stretch=stretch,
        court_overlap_ft=side_yard_court_overlap_ft(
            rules, across.width_ft, lane_ft=across.lane_ft, corner=corner
        ),
        short_ft=short_ft,
    )


def _over_yard_share(s: "Screened") -> bool:
    """Whether the cars of a row backing into the rear alley take more of
    the rear yard than the code gives them, wherever the row stands
    (:func:`flats.score.paper.backs_out_within_share`)."""
    held = s.rules.get("setback_rear_ft")
    rear = float(held) if isinstance(held, (int, float)) else 0.0
    facts = s.lot.facts
    return not backs_out_within_share(s.design, s.rules, facts.alley, rear, facts.lot_width_ft)


def _column_off_alley(s: "Screened", ring: Any, court: Any) -> bool:
    """Whether a column of stalls along a side alley
    (:attr:`flats.fit.rectangle.Fit.column`) is drawn where it does not back
    onto that alley: the side alley's line has to lie straight out beside
    the column, over the lot's own ground, along every stall of it. A
    building turned to the other street turns its column with it. A plan
    stood endwise to the rear alley (:func:`_column_lines`) is read against
    that alley, the same way."""
    from shapely.geometry import Polygon

    edges = s.lot.edges.edges if s.lot.edges is not None else ()
    if s.lot.facts.alley_endwise:
        # The rear alley, along the stretches it covers: a run shorter than
        # the column backs the end stalls into a neighbour's yard (Steph
        # 2026-09-28, rulings.yaml 2026-09-28-partial-alley).
        runs = s.lot.rear_runs
    else:
        runs = (_side_alley_lines(s.lot) or tuple((e.x1, e.y1, e.x2, e.y2) for e in edges if e.alley),)
    stretch = AlleyStretch.of(
        runs, _row_ft(s.design, s.rules, s.lot.facts.alley, None), RUN_PROBE_FT, out_ft=ALLEY_OUT_FT
    )
    if stretch is None:
        return True
    return not court_on_stretch(
        Polygon(ring), Polygon(court), stretch, ground=s.lot.lot_geom, beside=True
    )


def court_off_stretch(s: "Screened", drawing: Mapping[str, Any] | None = None) -> bool:
    """Whether ``drawing`` (``s``'s own where omitted) stands a court the
    rear alley serves as the aisle of anywhere but against that alley
    (:func:`alley_stretch`, :func:`flats.fit.draw.court_on_stretch`), or a
    column of stalls anywhere but along its side alley
    (:func:`_column_off_alley`). False
    where the alley is not this plan's aisle. A plan that needs the stretch
    and shows no fitting drawing is read as off it: nothing showed where
    the court would stand."""
    from shapely.geometry import Polygon

    stretch = alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit)
    if stretch is None and not s.fit.column:
        return False
    drawing = s.drawing if drawing is None else drawing
    if not drawing or not drawing.get("fits"):
        return True
    ring, court = drawing.get("building"), drawing.get("court")
    if not (ring and len(ring) >= 4 and court and len(court) >= 4):
        return True
    if stretch is None:
        return _column_off_alley(s, ring, court)
    if _over_yard_share(s):
        return True
    return not court_on_stretch(
        Polygon(ring), Polygon(court), stretch, ground=s.lot.lot_geom if stretch.out_ft else None
    )


#: The field holding a code's stall-free drive throat, in feet from the
#: street line (Wilsonville PWS 201.2.23(m)1; Steph 2026-12-08).
DRIVE_CLEAR = "parking_drive_clear_ft"
#: How far along the drive the court may meet it and still stand at the
#: drive's END rather than beside it: the court is read against the lane
#: grown 1 ft, so an end-on court meets about 1 ft of it; past this it runs
#: alongside the drive, and its stalls open off the drive itself.
DRIVE_FLANK_FT = 3.0
#: A court this near a street line with no lane drawn meets the street
#: itself: a drive of no length, its stalls at the right-of-way line.
DRIVE_TOUCH_FT = 1.5


def court_in_drive_throat(s: "Screened", drawing: Mapping[str, Any] | None = None) -> bool:
    """Whether ``drawing`` (``s``'s own where omitted) opens a stall off the
    drive within ``parking_drive_clear_ft`` of the street the drive leaves
    by (Wilsonville PWS 201.2.23(m): a clear drive aisle "containing no
    parking spaces" within 50 ft of the back of sidewalk or right-of-way
    boundary, pws.201.2.23.txt#L87-L91).

    Read as Steph ruled 2026-12-08 (rulings.yaml
    ``2026-12-08-wilsonville-drive-throat-no-stalls``): "for the length of
    a driveway, up to 50 feet, no parking slots; once the driveway ends, you
    can have parking slots right away". So a court standing at the drawn
    lane's far end is clear however near the street; one that runs
    alongside the lane (more than :data:`DRIVE_FLANK_FT` of the lane's
    length, measured away from the street) within the band is held, and so
    is a court that meets a street line (:data:`DRIVE_TOUCH_FT`) with no
    lane drawn: a drive of no length. The band is measured from the street
    lot line the lane lies nearest, moved in by any dedication held on that
    line (the right-of-way boundary after it). False where the field is not
    held. A plan that needs the reading and shows no fitting drawing with a
    court is held: nothing showed where the stalls stand."""
    from shapely.geometry import LineString, Point, Polygon

    clear = s.rules.get(DRIVE_CLEAR)
    if not isinstance(clear, (int, float)) or clear <= 0:
        return False
    drawing = s.drawing if drawing is None else drawing
    if not drawing or not drawing.get("fits"):
        return True
    court_ring, lane_ring = drawing.get("court"), drawing.get("lane")
    if not (court_ring and len(court_ring) >= 4):
        return True
    court = Polygon(court_ring)
    edges = s.lot.edges.edges if s.lot.edges is not None else ()
    street = [
        (e, LineString([(e.x1, e.y1), (e.x2, e.y2)]))
        for e in edges
        if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley
    ]
    street += [
        (None, LineString([(a[0], a[1]), (a[2], a[3])]))
        for a in _street_lines(s.lot)
        if not any((e.x1, e.y1, e.x2, e.y2) == tuple(a) for e, _ in street)
    ]
    if not street:
        return False
    if not (lane_ring and len(lane_ring) >= 4):
        return any(court.distance(line) < DRIVE_TOUCH_FT for _, line in street)
    lane = Polygon(lane_ring)
    edge, line = min(street, key=lambda pair: lane.distance(pair[1]))
    band = float(clear) + (float(edge.dedication_ft) if edge is not None else 0.0)
    contact = court.buffer(1.0).intersection(lane).intersection(line.buffer(band))
    if contact.is_empty:
        return False
    hull = contact.convex_hull
    coords = list(getattr(getattr(hull, "exterior", None), "coords", None) or hull.coords)
    near = [Point(c).distance(line) for c in coords]
    return max(near) - min(near) > DRIVE_FLANK_FT


def transit_from_row(row: Mapping[str, Any]) -> tuple[tuple[str, float], ...]:
    """The lot's distances to transit, where the row carries them.

    Joined from the per-release distance file (:mod:`flats.ingest.transit`,
    ``--transit``). A measure the row lacks is left out, so a band on it
    stays unplaceable rather than reading the lot as far from transit.
    """
    out = []
    for name in TRANSIT_MEASURES:
        got = _finite(row.get(name))
        if got is not None and got >= 0:
            out.append((name, got))
    # Hillsboro's station read as the land its code defines, both ways
    # (flats.geom.station_land), from the lot's shape and its point distance.
    from flats.geom.station_land import from_row as station_land_from_row

    out.extend(station_land_from_row(row, _layer_id(row)))
    return tuple(out)


def iter_rows(
    s4: Path = S4_LOTS,
    s5o: Path = S5O_LOTS,
    *,
    transit: Path | None = None,
    limit: int | None = None,
    sample: int | None = None,
    seed: int = 0,
    jurisdictions: Iterable[str] = (),
    zones: Iterable[str] = (),
    tlids: Iterable[str] = (),
    streets: Path | None = None,
    plats: Path | None = None,
) -> Iterator[dict[str, Any]]:
    """Every lot's bridge row, s4 facts joined to s5o's envelope on TLID.

    Read from two files rather than one because s4 is re-run alone (a width
    or alley refresh) and s5o then predates its newest columns -- s7 joins
    them the same way. A column either file lacks is simply absent from the
    row, and :func:`observed_facts` leaves that fact unasked.

    ``jurisdictions``, ``zones`` (``"<jurisdiction>:<zone>"``) and ``tlids``
    select the lots a partial re-screen covers (:mod:`flats.ingest.splice`);
    a lot matching ANY of them is kept, and none given keeps every lot.

    ``streets`` is quadfit s1's street centrelines; with it each row gains
    ``street_end_ft``, the taxlot's distance to the nearest place a street
    ends (:func:`flats.geom.street_end.street_end_column`). Measured after
    the scope is cut, so a partial measures only its own lots.

    ``plats`` is the Washington County plat reading
    (:mod:`flats.ingest.plats`); each row gains ``plat_origin``, read only
    for a Washington County lot (:func:`plat_origin_of`).
    """
    import pandas as pd
    import pyarrow.parquet as pq

    have4 = set(pq.read_schema(s4).names)
    have5 = set(pq.read_schema(s5o).names)
    # s4's ``wkb`` is the taxlot, s5o's the envelope: the lot's is renamed.
    lot_wkb = ["wkb"] if "wkb" in have4 else []
    left = pd.read_parquet(s4, columns=[c for c in S4_COLUMNS if c in have4] + lot_wkb)
    # A street line another owner's strip cuts off is not one (FOLLOWUPS 331).
    left = strip_lines.apply(left).rename(columns={"wkb": "lot_wkb"})
    right = pd.read_parquet(s5o, columns=[c for c in S5O_COLUMNS if c in have5])
    frame = left.merge(right, on="TLID", how="left")
    if transit is not None:
        # Measured once per transit release, keyed by TLID; a lot the file
        # does not hold simply has no distance (:func:`transit_from_row`).
        near = pd.read_parquet(transit, columns=["TLID", *TRANSIT_MEASURES])
        frame = frame.merge(near.drop_duplicates("TLID"), on="TLID", how="left")
    if plats is not None:
        from flats.ingest.plats import read as read_plats
        from flats.ingest.plats import tlid_key

        frame = frame.assign(plat_key=[tlid_key(t) for t in frame["TLID"]])
        frame = frame.merge(read_plats(plats), on="plat_key", how="left").drop(columns="plat_key")
    keep = scope_mask(frame, jurisdictions, zones, tlids)
    if keep is not None:
        frame = frame[keep]
    if sample is not None and sample < len(frame):
        frame = frame.sample(n=sample, random_state=seed)
    if limit is not None:
        frame = frame.head(limit)
    if streets is not None:
        frame = frame.assign(
            street_end_ft=street_end_column(frame, streets),
            # Gresham: whether every street end near the lot closes a dead
            # end longer than A5.501(F)'s 250 ft Minor Access Street limit.
            street_end_runs_long=ends_long_column(frame, streets),
            minor_access_only=dead_end_only_column(frame, streets),
            # The street ends near each lot, with the way each street runs
            # into its end: Hillsboro 12.50.110 D.4, line by line.
            stub_ends_json=stub_end_column(frame, streets),
            # The same ends read for Washington County CDC 408-5.3: a public
            # street that truly stops (flats.geom.stub_street).
            stub_streets_json=stub_street_column(frame, streets),
            named_street_ft=named_street_column(frame, streets),
            avenue_ft=avenue_column(frame, streets),
            one_street=one_street_column(frame, streets),
            reach_off_wkb=beyond_reach_column(frame, streets),
        )
    # Every null -- NaN, NaT, pandas' NA -- leaves as None, so the readers
    # above see one shape of "no answer" whatever dtype the column arrived in.
    frame = frame.astype(object).where(frame.notna(), None)
    yield from frame.to_dict("records")


def _durham_apron_clearance_column(
    rows: Sequence[Mapping[str, Any]], streets: Path
) -> list[float | None]:
    """Bound Durham's apron clearance using street widths held on each row."""
    from flats.rules.loader import load_rules

    network = load_street_network(streets)
    if network is None:
        return [None] * len(rows)
    rules = RuleSet(load_rules())
    out: list[float | None] = []
    for row in rows:
        if _layer_id(row) != "or/washington/durham":
            out.append(None)
            continue
        resolved = rules.resolve(
            "or/washington/durham",
            str(row.get("zone") or ""),
            ("multi_story", "attached_wall"),
        )
        width = _finite(resolved.get("driveway_min_width_two_way_ft"))
        try:
            bearings = tuple(float(b) for b in json.loads(row.get("front_bearings_json") or "[]"))
        except (TypeError, ValueError):
            bearings = ()
        half_widths: dict[str, float] = {}
        try:
            width_rows = json.loads(row.get("road_widths_json") or "[]")
        except (TypeError, ValueError):
            width_rows = []
        for width_row in width_rows:
            if not isinstance(width_row, (list, tuple)) or len(width_row) < 7:
                continue
            half_width = _finite(width_row[4])
            names = width_row[6]
            if half_width is None or not isinstance(names, list):
                continue
            # The dedication reads a centre line on the lot's side as a
            # negative half-width (FOLLOWUPS 67 (b)); the curb return here
            # reads the distance either way, as before.
            half_width = abs(half_width)
            for name in names:
                key = dedication.street_key(name)
                if key:
                    half_widths[key] = max(half_widths.get(key, 0.0), half_width)
        out.append(
            maximum_clearance_ft(
                row.get("edges_json") or "[]",
                bearings,
                network,
                width,
                half_widths,
            )
        )
    return out


#: What :func:`flats.geom.roll.owner_hold` reads off a row, beside its
#: county and parcel number.
OWNER_HOLD_COLUMNS = ("PROP_CODE", "BLDGVAL", "BLDGSQFT", "ASSESSVAL")


def _public_beside(row: Mapping[str, Any]) -> Any:
    """The row's :data:`flats.geom.lot_line_buffer.PUBLIC_BESIDE_KEY` as a
    geometry: empty where the bridge found none, None where it measured
    nothing (:func:`with_public_beside`)."""
    import shapely

    raw = row.get(lot_line_buffer.PUBLIC_BESIDE_KEY)
    if raw is None:
        return None
    return shapely.from_wkb(bytes(raw)) if len(raw) else shapely.Polygon()


def with_public_beside(rows: list[dict[str, Any]], fabric: Path, skip: set[str]) -> int:
    """Record, in place, on every row of a place that owes a lot-line buffer
    (:func:`flats.geom.lot_line_buffer.places`), the outlines of the public
    or institutional lots of the taxlot ``fabric`` within
    :data:`~flats.geom.lot_line_buffer.PUBLIC_REACH_FT` of it, other than
    itself (:data:`~flats.geom.lot_line_buffer.PUBLIC_BESIDE_KEY`; ``b""``
    where none is), and say on how many rows one was found. Public or
    institutional is the owner data the screen already uses: the roll's
    public-owner list (any owner group) and ``skip``, the institutional
    lots the bridge leaves out of the scan (coordinator 2026-11-28, rel12
    (a): an LDR-5/LDR-7/TR/TLDR neighbour is houses unless it is public or
    institutional). A row with no lot outline is left unmeasured: its lines
    owe the buffer. A place whose buffer turns on the neighbour's zone alone
    (``owner_matters`` False, Multnomah MR-4) is not measured."""
    import pandas as pd
    import shapely

    places = {k: v for k, v in lot_line_buffer.places().items() if v.owner_matters}
    reached = [r for r in rows if _layer_id(r) in places and r.get("lot_wkb")]
    if not reached:
        return 0
    rules = load_roll_rules()
    public: set[str] = set()
    for county in sorted({(_layer_id(r) or "").split("/")[1] for r in reached}):
        public |= lot_line_buffer.public_tlids(rules, skip, county)
    frame = pd.read_parquet(fabric, columns=["TLID", "wkb"])
    names = frame["TLID"].astype(str).str.rstrip()
    keep = names.isin(public).to_numpy()
    polys = shapely.from_wkb(frame.loc[keep, "wkb"].to_numpy())
    held = names[keep].to_numpy()
    tree = shapely.STRtree(polys)
    found = 0
    for row in reached:
        lot = shapely.from_wkb(bytes(row["lot_wkb"]))
        own = str(row["TLID"]).rstrip()
        near = [
            polys[i]
            for i in tree.query(lot, predicate="dwithin", distance=lot_line_buffer.PUBLIC_REACH_FT)
            if held[i] != own
        ]
        row[lot_line_buffer.PUBLIC_BESIDE_KEY] = shapely.to_wkb(shapely.union_all(near)) if near else b""
        found += bool(near)
    return found


def with_row_gaps(rows: list[dict[str, Any]], fabric: Path) -> int:
    """Record, in place, on every row of a :data:`flats.geom.row_width.LAYERS`
    layer, the gap across the street from each street line to the first
    private lot of the taxlot ``fabric`` (``row_gaps_json``,
    :func:`flats.geom.row_width.gaps`; FOLLOWUPS 239), and say on how many
    rows some line was read. Private is :data:`NOT_A_TAXLOT_RE`'s side, as
    the fire road widths read it: right-of-way, river and rail polygons are
    looked through. A row with no lot outline is left unmeasured."""
    import pandas as pd
    import shapely

    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    reached = [r for r in rows if row_width.applies(_layer_id(r)) and r.get("lot_wkb")]
    if not reached:
        return 0
    frame = pd.read_parquet(fabric, columns=["TLID", "wkb"])
    private = ~frame["TLID"].astype(str).str.contains(NOT_A_TAXLOT_RE.pattern, regex=True).to_numpy()
    polys = shapely.from_wkb(frame.loc[private, "wkb"].to_numpy())
    tree = shapely.STRtree(polys)
    read = 0
    for row in reached:
        lot = shapely.from_wkb(bytes(row["lot_wkb"]))
        got = row_width.gaps(json.loads(row.get("edges_json") or "[]"), lot, tree, polys)
        row["row_gaps_json"] = json.dumps(got)
        read += any(g[4] is not None for g in got)
    return read


def with_private_street(rows: list[dict[str, Any]], fabric: Path) -> int:
    """Record, in place, on every row of a place whose code caps the homes a
    private street may serve (:func:`flats.geom.private_street.applies`),
    whether each street line runs on a private lot of the taxlot ``fabric``
    (``private_street_json``, :func:`flats.geom.private_street.lines`), and
    say on how many rows some line was read so. Private is
    :data:`NOT_A_TAXLOT_RE`'s side, as :func:`with_row_gaps` reads it. A row
    with no lot outline is left unread (fg6 leftovers, West Linn CDC
    48.030(D))."""
    import pandas as pd
    import shapely

    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    reached = [r for r in rows if private_street.applies(_layer_id(r)) and r.get("lot_wkb")]
    if not reached:
        return 0
    frame = pd.read_parquet(fabric, columns=["TLID", "wkb"])
    private = ~frame["TLID"].astype(str).str.contains(NOT_A_TAXLOT_RE.pattern, regex=True).to_numpy()
    polys = shapely.from_wkb(frame.loc[private, "wkb"].to_numpy())
    tree = shapely.STRtree(polys)
    read = 0
    for row in reached:
        lot = shapely.from_wkb(bytes(row["lot_wkb"]))
        got = private_street.lines(json.loads(row.get("edges_json") or "[]"), lot, tree, polys)
        row[private_street.ROW_KEY] = json.dumps(got)
        read += any(g is True for g in got)
    return read


def with_owner_hold(rows: list[dict[str, Any]]) -> int:
    """Mark, in place, every row a housing authority owns bare and untaxed
    (``owner_hold``: the roll's account, off the checked-in owner list of
    flats/config/roll_red.yaml), and say how many. The lot stays in the scan
    and the screen holds it YELLOW (Steph 2026-11-18, rulings.yaml
    2026-11-18-housing-authority-land-yellow). The county is the row's
    layer's; a roll value the row lacks is neither taxed nor built, so the
    hold stands."""
    rules = load_roll_rules()
    held = 0
    for row in rows:
        layer = (_layer_id(row) or "").split("/")
        record = {c: row.get(c) for c in OWNER_HOLD_COLUMNS}
        record.update(county=layer[1] if len(layer) > 1 else "", tlid=row.get("TLID"))
        why = owner_hold(record, rules)
        if why:
            row["owner_hold"] = why
            held += 1
    return held


def with_driveway_spacing(
    rows: list[dict[str, Any]],
    sources: Path | None,
    streets: Path,
    fabric: Path | None = None,
    log: Any = None,
) -> int:
    """Answer driveway spacing (FOLLOWUPS 169) on every row whose layer
    :mod:`flats.geom.driveway_spacing` holds rules for, in place
    (``driveway_spacing``: clear / blocked / unread, and
    ``driveway_spacing_why``), and say how many rows it reached. A row of
    such a layer the reading cannot reach (no snapshot, no centrelines) is
    left unread, the conservative answer. ``fabric``, the taxlot fabric,
    measures each cross street's right-of-way where the row holds no width
    for it (:func:`flats.geom.driveway_spacing.fabric_half_width`; None:
    the 40 ft default)."""
    rules = driveway_spacing.load_rules()
    reached = [r for r in rows if _layer_id(r) in rules]
    if not reached:
        return 0
    maps = driveway_spacing.load_maps(sources) if sources is not None else {}
    network = load_street_network(streets)
    lots = driveway_spacing.load_fabric(fabric)
    # Where the streets end and meet: a frontage at a dead end is read off
    # the dead-end street (driveway-street-end, 2026-12-05).
    ends = driveway_spacing.load_street_ends(streets, network)
    # Where a street may be one of the code's industrial streets (Cornelius),
    # per layer; unread (every local reading held) without the snapshot.
    industrial: dict[str, driveway_spacing.IndustrialReach] = {}
    for layer_id in sorted({_layer_id(r) for r in reached}):
        spec = rules[layer_id].industrial
        if spec is not None:
            polygons = (
                driveway_spacing.industrial_polygons(sources, layer_id, spec)
                if sources is not None
                else None
            )
            industrial[layer_id] = driveway_spacing.industrial_reach(network, polygons, spec.reach_ft)
    # Signals settle a rule of two figures, and pavement widths measure the
    # top of a "T" (Portland TRN-10.40, FOLLOWUPS 227); without them neither
    # is read, the conservative answer.
    signals: dict[str, driveway_spacing.SignalPoints | None] = {}
    widths = None
    if sources is not None:
        specs = {rules[_layer_id(r)].signals.map: rules[_layer_id(r)].signals for r in reached if rules[_layer_id(r)].signals}
        for key in sorted(specs):
            signals[key] = driveway_spacing.load_signals(sources, specs[key])
        if any(rules[_layer_id(r)].t_intersection is not None for r in reached):
            from flats.geom.curbs import load as load_street_edges

            widths = load_street_edges(sources)

    def answers(
        row: dict[str, Any],
    ) -> tuple[tuple[str, str, tuple[Any, ...]], dict[str, tuple[str, str, tuple[Any, ...]]] | None, str | None]:
        # A zone whose own code relieves the corner clearance (Beaverton S12).
        spacing = rules[_layer_id(row)].for_zone(row.get("zone"))
        cmap = driveway_spacing.map_for(spacing, maps.get(spacing.map or ""), row.get("zone"))

        def read(
            edges_json: Any, bearings_json: Any, classed: list[Any] | None = None
        ) -> tuple[str, str, tuple[Any, ...]]:
            try:
                bearings = tuple(float(b) for b in json.loads(bearings_json or "[]"))
            except (TypeError, ValueError):
                bearings = ()
            each: list[driveway_spacing.FrontageAt] = []
            answer, why = driveway_spacing.read_lot(
                edges_json or "[]",
                bearings,
                network,
                cmap,
                spacing,
                driveway_spacing.half_widths_of(row),
                industrial.get(_layer_id(row)),
                signals.get(spacing.signals.map) if spacing.signals is not None else None,
                widths,
                _county_road_map(spacing, rules, maps),
                lots,
                ends,
                each,
                classed=classed,
            )
            if maps.get(spacing.map or "") is None and spacing.map:
                why = f"no {spacing.map} map in the snapshot; " + why
            return answer, why, tuple(each)

        # The last of the three, ``driveway_spacing_at``: each street frontage's
        # own answer, and the distances a drive on it keeps, for a plan whose
        # drive has a place (:mod:`flats.ingest.side_drive`).
        classed: list[Any] = []
        own = read(row.get("edges_json"), row.get("front_bearings_json"), classed)
        # A street line the corner's lowest-class rule has no rank for takes
        # the class just read (FOLLOWUPS 359).
        ranks = None
        if spacing.corner_rank is not None and cmap is not None:
            held = row.get("street_ranks_json")
            ranks = json.dumps(
                corner_rank.filled(
                    json.loads(row.get("edges_json") or "[]"), json.loads(held) if held else None,
                    classed, cmap, spacing, driveway_spacing.spec_of(spacing.map),
                )
            )
        # Each of s4's second readings (without a drive's or a freeway's
        # lines, ``sans_drive_json``) is screened as a lot of its own, so it
        # takes the answer of its own street lines (:func:`_sans_row`): a
        # frontage that cleared on the dropped line is not there to clear it.
        return own, {
            key: read(json.dumps(alt.get("edges") or []), json.dumps(alt.get("front_bearings") or []))
            for key, alt in _sans_readings(row).items()
        } or None, ranks

    got = load_rows.each(reached, answers, label="driveway spacing", log=log)
    for row, (own, sans, ranks) in zip(reached, got, strict=True):
        if ranks is not None:
            row["street_ranks_json"] = ranks
        row["driveway_spacing"], row["driveway_spacing_why"], row["driveway_spacing_at"] = own
        row["driveway_spacing_sans"] = sans
    return len(reached)


def _sans_readings(row: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """s4's second readings of the row (``sans_drive_json``) by key, each
    with ``edges``; empty where it wrote none."""
    raw = row.get("sans_drive_json")
    if not raw:
        return {}
    try:
        got = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(got, dict):
        return {}
    return {str(k): v for k, v in got.items() if isinstance(v, dict) and "tier" in v}


def _county_road_map(spacing: Any, rules: Mapping[str, Any], maps: Mapping[str, Any]) -> Any:
    """The county map an entry's ``county_roads`` reads (Canby), or None."""
    if spacing.county_roads is None:
        return None
    county = rules.get(spacing.county_roads.rules_of)
    return maps.get(county.map or "") if county is not None else None


@functools.lru_cache(maxsize=1)
def stretch_labels() -> tuple[str, ...]:
    """Every stretch-limited row label of a named-street table any zone a
    dedication reaches states (:meth:`flats.geom.dedication.Rule.
    stretch_labels`): Milwaukie Table 19.501.2.A's bracketed rows, King City
    16.80.060 A.2's "between" rows. The bridge reads each for every street
    line on such a street; a zone's own rule decides whether it applies.
    A row stated only under a condition (``only_when``, a variant: Washington
    County's Cedar Mill ASC 12 rows, inside a traced area) is read too, the
    zone resolved under each condition that moves one of its standards."""
    from flats.rules.loader import load_rules

    layers = load_rules()
    rules = RuleSet(layers)
    out: set[str] = set()
    for layer_id in dedication.LAYERS:
        layer = layers.get(layer_id)
        if layer is None:
            continue
        for zone in layer.zones:
            try:
                base = rules.resolve(layer_id, zone)
                each = [base, *(rules.resolve(layer_id, zone, (c,)) for c in sorted(base.levers))]
            except Exception:  # noqa: BLE001 -- a zone that does not resolve states no row
                continue
            for got in each:
                rule = dedication.rule_of(got)
                if rule is not None:
                    out.update(rule.stretch_labels())
    return tuple(sorted(out))


#: The map whose undrawn streets rank Local only where Metro types the street
#: local AND OpenStreetMap calls it residential (``unlisted``; Steph
#: 2026-10-09, "yes, when both agree"), read beside a traced TSP map for the
#: ``local_street`` fact (:func:`traced_local_street`). Clackamas County's
#: road inventory, read for the city's dedication (it ranks nothing it draws).
TRACED_LOCAL_QUIET_MAP = "street_row_clackamas_city"


def traced_local_street(
    edges: Sequence[Sequence[object]], layer_id: str | None, lot: Any, maps: Sequence[Any]
) -> bool | None:
    """The ``local_street`` fact for a lot of a place whose "collector or
    arterial street" rule reads a traced TSP map
    (:data:`flats.geom.pdx_transit.LOCAL_STREET_MAPS`; Sandy SDC 17.80.20,
    FOLLOWUPS 53(f)): False where the map draws every street line of the lot
    as a collector or an arterial; True only where it draws none of them --
    no drawn, partly drawn or bus-route line near any (``CLEAR``) -- AND each
    one is a street Metro and OpenStreetMap both call local
    (:data:`TRACED_LOCAL_QUIET_MAP`, the standing quiet-street rule); None
    (unasked, the wider yard held) otherwise, off the map, or where a line
    nothing calls a street line may be one."""
    from flats.geom import pdx_transit
    from flats.geom.street_class import edge_rank

    read = pdx_transit.street_lines_read(layer_id, lot, edges, STREET_CLASS)
    if not read:
        return None
    if all(r == pdx_transit.TRANSIT for r in read):
        return False
    if not all(r == pdx_transit.CLEAR for r in read):
        return None
    # By key, as the dedication reads it (flats.geom.dedication): the
    # registry's places stay the county's so its access spacing does not
    # reach the cities, and the place gate is the traced map's own.
    quiet = [m for m in maps if m.key == TRACED_LOCAL_QUIET_MAP]
    if not quiet:
        return None
    street = [e for e in edges if len(e) >= 5 and e[4] == STREET_CLASS]
    return True if all(edge_rank(e, m) == 0 for e in street for m in quiet) else None  # type: ignore[arg-type]


#: In :func:`with_local_street`'s answers: a key the row must not hold.
_GONE = "\0gone"


def with_local_street(rows: list[dict[str, Any]], sources: Path | None, log: Any = None) -> int:
    """Answer ``local_street`` on every row a city's TSP map serves, in place
    (``local_street_obs``: True, False, or absent), and say how many. The
    same rows carry each street line's class rank (``street_ranks_json``,
    :func:`flats.geom.street_class.street_ranks`) for the lowest-class
    driveway rule, and, where the layer's code makes a lot dedicate
    right-of-way, each street line's measured half-width
    (``road_widths_json``, :func:`flats.geom.dedication.measure`). Durham also
    reads these widths to bound the driveway's curb-return distance.

    Read off the row's own s4 edges, so a lot screened a second way without
    its private drive (:func:`_sans_row`) carries the first reading -- where
    the drive was a street line it has no TSP class, and the fact is absent.
    """
    if sources is None:
        return 0
    maps = load_class_maps(sources)
    if not maps:
        return 0
    import shapely

    from flats.geom import pdx_transit

    places = {_layer_id(row) for row in rows}
    ranked_at = {p for p in places if any(m.access and m.covers(p) for m in maps)}
    # A map read for a through lot's two ends alone (Clackamas County's
    # road inventory, ZDO 845.02(C)(3); ClassSpec.through_access).
    through_at = {p for p in places if any(m.through_access and m.covers(p) for m in maps)}
    measured_at = {p for p in places if dedication.applies(p) or p == "or/washington/durham"}
    traced_at = {p for p in places if p in pdx_transit.LOCAL_STREET_MAPS}

    def answers(row: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """What the row takes (:data:`_GONE`: the key it must not hold), and
        how many times its street's class was read."""
        out: dict[str, Any] = {}
        answered = 0
        layer_id = _layer_id(row)
        measure_widths = layer_id in measured_at
        ranked = layer_id in ranked_at
        through_ranked = layer_id in through_at
        traced_local = layer_id in traced_at
        edges = json.loads(row.get("edges_json") or "[]")
        if traced_local:
            lot_wkb = row.get("lot_wkb")
            local = traced_local_street(
                edges, layer_id, shapely.from_wkb(lot_wkb) if lot_wkb else None, maps
            )
            if local is None:
                out["local_street_obs"] = _GONE
            else:
                out["local_street_obs"] = local
                answered += 1
        if through_ranked:
            try:
                bearings = [float(b) for b in json.loads(row.get("front_bearings_json") or "[]")]
            except (TypeError, ValueError):
                bearings = []
            if through_lot(edges, bearings):
                out["through_ranks_json"] = json.dumps(through_ranks(edges, layer_id, maps))
            else:
                out["through_ranks_json"] = _GONE
        if measure_widths:
            # The tax lot's shape tells which side of each street line the
            # centre line is on (FOLLOWUPS 67 (b)); the stretch-limited rows
            # of the named-street tables are read for every line (77).
            lot_wkb = row.get("lot_wkb")
            lot = shapely.from_wkb(lot_wkb) if lot_wkb else None
            stretches = stretch_labels() if dedication.applies(layer_id) else ()
            jogs: list[tuple[float, float, float, float]] = []
            out["road_widths_json"] = json.dumps(
                dedication.measure(edges, layer_id, maps, lot, stretches, jogs=jogs)
            )
            # The lines the jog reading (FOLLOWUPS 158) read as across the
            # street: a mark for the bound (:func:`marks_checked`).
            if jogs:
                out["road_jogs_json"] = json.dumps([list(k) for k in jogs])
            else:
                out["road_jogs_json"] = _GONE
        if not ranked:
            return out, answered
        out["street_ranks_json"] = json.dumps(street_ranks(edges, layer_id, maps))
        got = observed_local_street(edges, layer_id, maps)
        if LOCAL_STREET in got:
            out["local_street_obs"] = got[LOCAL_STREET]
            answered += 1
        return out, answered

    read_at = measured_at | ranked_at | through_at | traced_at
    asked = [r for r in rows if _layer_id(r) in read_at]
    total = 0
    got_each = load_rows.each(asked, answers, label="street class and widths", log=log)
    for row, (out, answered) in zip(asked, got_each, strict=True):
        for key, value in out.items():
            if value == _GONE:
                row.pop(key, None)
            else:
                row[key] = value
        total += answered
    return total


#: The places whose code holds the parking court behind ONE named street
#: (``parking_behind_building_lines_street``; Estacada NCR 16.25.050 (6)(2),
#: Eagle Creek Rd, Steph 2026-12-08): every street line there is named, a
#: lot's only one included.
ONE_STREET_NAMED_LAYERS: frozenset[str] = frozenset({"or/clackamas/estacada"})


def with_street_names(rows: list[dict[str, Any]], sources: Path | None, log: Any = None) -> int:
    """Read the named street each street line lies on, in place
    (``street_names_json``, :mod:`flats.geom.street_names`), and say on how many
    lots. Only where more than one line could be two streets: a single street
    line has nothing to be told apart from. Without the snapshot's centrelines
    no name is read, and the maximum front setback reads the lot by its turns
    (:func:`_named_stretches`). In a place whose code holds parking behind
    one NAMED street (:data:`ONE_STREET_NAMED_LAYERS`), a lot with a single
    street line is read too: its line is released only where its name is
    read as another street (:func:`court_behind_lines`)."""
    if sources is None:
        return 0
    streets = street_names.load(sources)
    if streets is None:
        return 0

    def names(row: dict[str, Any]) -> str | None:
        edges = json.loads(row.get("edges_json") or "[]")
        floor = 1 if _layer_id(row) in ONE_STREET_NAMED_LAYERS else 2
        if sum(1 for e in edges if len(e) >= 5 and e[4] == STREET_CLASS) < floor:
            return None
        return json.dumps(street_names.read(edges, streets))

    read = 0
    for row, got in zip(rows, load_rows.each(rows, names, label="street names", log=log), strict=True):
        if got is not None:
            row["street_names_json"] = got
            read += 1
    return read


def with_street_transit(rows: list[dict[str, Any]], sources: Path | None) -> int:
    """Read the transit each street line's street carries, in place
    (``street_transit_json``, :mod:`flats.geom.transit_streets`), and say on
    how many lots. Only on a lot with more than one street line in a place
    whose code orders the primary frontage by transit
    (:data:`flats.geom.transit_streets.SERVES`): one street has nothing to be
    ranked against. Without the snapshot's routes or centrelines nothing is
    read, and the primary stays unheld."""
    if sources is None:
        return 0
    asked: list[tuple[dict[str, Any], list[Any]]] = []
    for row in rows:
        if _layer_id(row) not in transit_streets.SERVES:
            continue
        edges = json.loads(row.get("edges_json") or "[]")
        street = [e for e in edges if len(e) >= 5 and e[4] == STREET_CLASS]
        if len(street) < 2:
            continue
        asked.append((row, edges))
    bounds = transit_streets.bounds_of(
        [[e for e in edges if len(e) >= 5 and e[4] == STREET_CLASS] for _, edges in asked]
    )
    if bounds is None:
        return 0
    maps = transit_streets.load(sources, bounds)
    if maps is None:
        return 0
    for row, edges in asked:
        row["street_transit_json"] = json.dumps(transit_streets.read(edges, maps))
    return len(asked)


def with_major_transit(rows: list[dict[str, Any]]) -> int:
    """Read which street lines lie on a major transit street, in place
    (``street_transit_json``, :mod:`flats.geom.major_transit`), and say on how
    many lots. Only on a lot with more than one street line in a place whose
    code names the frontage by it (:data:`flats.geom.major_transit.SERVES`,
    ZDO 1005.02(E)(3)). The layer is held in the repo, so no snapshot is
    needed; a lot with no shape is not read."""
    import shapely

    mt: major_transit.MajorTransit | None = None
    n = 0
    for row in rows:
        if _layer_id(row) not in major_transit.SERVES or not row.get("lot_wkb"):
            continue
        edges = json.loads(row.get("edges_json") or "[]")
        if sum(1 for e in edges if len(e) >= 5 and e[4] == STREET_CLASS) < 2:
            continue
        mt = mt or major_transit.load()
        lot = shapely.from_wkb(bytes(row["lot_wkb"]))
        row["street_transit_json"] = json.dumps(major_transit.read(edges, mt, lot))
        n += 1
    return n


def with_sidewalk_easement(rows: list[dict[str, Any]], sources: Path | None) -> int:
    """Take the worst-case sidewalk easement on every row whose code measures
    a setback from one (:mod:`flats.geom.sidewalk`), in place
    (``sidewalk_easement_ft``), and say how many.

    Only with the snapshot's street centrelines in hand: a line is read as on
    a local street off Metro's TYPE, and without them the run leaves the
    fact unasked rather than take every line at the deepest.
    """
    if sources is None:
        return 0
    asked = [(row, depth_for(_layer_id(row))) for row in rows]
    asked = [(row, d) for row, d in asked if d is not None]
    edges = {id(row): json.loads(row.get("edges_json") or "[]") for row, _ in asked}
    xs = [float(v) for e in edges.values() for line in e for v in (line[0], line[2])]
    ys = [float(v) for e in edges.values() for line in e for v in (line[1], line[3])]
    if not xs:
        return 0
    reach = 2 * FRONT_REACH_FT
    streets = load_streets(sources, (min(xs) - reach, min(ys) - reach, max(xs) + reach, max(ys) + reach))
    if streets is None:
        return 0
    taken = 0
    for row, depth in asked:
        got = easement_depth_ft(edges[id(row)], depth, streets)
        if got is not None:
            row["sidewalk_easement_ft"] = got
            taken += 1
    return taken


def with_split_zones(rows: list[dict[str, Any]], stage_dir: Path, layers: Mapping[str, Layer]) -> int:
    """Join the ground each split-zoned lot has in other districts onto its
    row, in place, and say how many (:mod:`flats.geom.split_zone`).

    The district a map code names is spelled the way the corpus screens it
    (:func:`_normaliser`), so a polygon the map writes ``R-10`` is the lot's
    own ``R10`` and not another district. Read off the zoning maps quadfit s1
    stored beside the lot file; without them nothing is joined, and the lot
    is screened as before.
    """
    from flats.encode.port_quadfit import QUADFIT_RULES

    normalise = _normaliser(layers)

    def spelled(row: Mapping[str, Any], code: str) -> str | None:
        return normalise(str(row.get("jurisdiction")), code)

    def own(row: Mapping[str, Any], code: str) -> bool:
        got = spelled(row, code)
        return got is not None and got in {screened_zone(row, layers), str(row.get("zone"))}

    def name(row: Mapping[str, Any], code: str) -> str:
        return spelled(row, code) or code

    return split_zones.with_split_zones(
        rows, stage_dir, split_zones.zoning_layers(QUADFIT_RULES), own=own, name=name
    )


def scope_mask(frame: Any, jurisdictions: Iterable[str] = (), zones: Iterable[str] = (), tlids: Iterable[str] = ()) -> Any:
    """The rows of ``frame`` inside a declared scope, or None for no scope.

    A zone is named with its jurisdiction (``"Wood Village:TC"``) because the
    same code means different districts in different cities.
    """
    juris, pairs, ids = set(jurisdictions), set(zones), set(tlids)
    for z in pairs:
        if ":" not in z:
            raise ValueError(f"zone {z!r}: name it as <jurisdiction>:<zone>")
    if not (juris or pairs or ids):
        return None
    keep = frame["jurisdiction"].isin(juris) | frame["TLID"].isin(ids)
    if pairs:
        keep |= (frame["jurisdiction"].astype(str) + ":" + frame["zone"].astype(str)).isin(pairs)
    return keep


@dataclass(frozen=True, slots=True)
class Screened:
    """One lot x design through the screen, with what it was screened under."""

    lot: QuadfitLot
    design: Design
    rules: ZoneResolution
    config: Configuration
    fit: Fit
    screening: Screening
    #: The same checks with ``RULE_UNVERIFIED`` lifted and nothing else
    #: changed -- what this lot becomes when the corpus is signed -- and
    #: ``screening`` itself for every other rule verdict. Its checks, head
    #: and ask are the verdict's own; only the colour and the reasons can
    #: differ. Named, never mistaken for the verdict.
    signed: Screening
    #: How many angles the envelope was searched at, and the sweep step.
    angles: int
    step_deg: float
    #: The ground this design was fitted on (:func:`envelope_for`).
    envelope: Envelope | None = None
    #: The street this corner lot was screened as fronting, where the code
    #: named one (:func:`flats.geom.corner.front_bearings`); None where no
    #: front was named and every street edge is a front.
    front_deg: float | None = None
    #: Where the fit stood the building and its parking, as the lot page
    #: draws it (:func:`drawing_for`); None where the search found no room
    #: at the parking's width at all.
    drawing: dict[str, Any] | None = None
    #: The measurements ``screening`` was made on -- the lot's own, with the
    #: envelope's rear cut and the outdoor square this plan measured -- so a
    #: fact measured after the drawing (:func:`fire_checked`) re-screens on
    #: the same ground. None from a caller that built one by hand.
    facts: LotFacts | None = None
    #: The lot's street edges before a through-lot plan renames one end rear.
    street_edges: LotEdges | None = None
    #: How much bigger the pod could be on this lot, each way
    #: (:func:`flats.score.room.room_for`, FOLLOWUPS 37(ii)): for the pod
    #: report, never read by the colour. None where the fit did not pass,
    #: the lot is red (it stays red whatever the pod's size) or nobody asked.
    room: Room | None = None
    #: Which street each plan of a corner lot took its driveway from and why
    #: (:func:`flats.geom.street_class.access_record`, FOLLOWUPS 49(c)); the
    #: plan this row stands on carries ``won``. None off the named-front path.
    access: tuple[dict[str, Any], ...] | None = None
    #: Why :func:`fire_checked` found no hose route for this plan
    #: (:func:`_fire_why`); a diagnostic column, never read by the colour.
    fire_why: str | None = None
    #: How the pod fares as each of its two forms -- one apartment building
    #: on one lot, four townhouses on four unit lots -- and which of them
    #: works (:func:`forms_record`, Steph 2026-10-15). None for a design
    #: that has only one form.
    forms: dict[str, Any] | None = None
    #: The six-step cap at the doors on the drawing (FD8, Steph 2026-11-20;
    #: :func:`flats.ingest.foundation_cap.checked`): its state, the door that
    #: decides it and by how much, which face takes the front doors and why.
    #: None where nothing is drawn or the run has no elevation models.
    foundation: dict[str, Any] | None = None
    #: The reading of the lot the pass that answered was handed (the side-door
    #: lot, the floored yard, the second drive reading ...): the six-step cap
    #: is framed against its street lines (:func:`foundation_checked`). None
    #: before :func:`_screen_lot_once` sets it.
    screened_on: QuadfitLot | None = None
    #: On a plan RED for want of room for its steps, the YELLOW the last
    #: tries for that room found (:func:`_foundation_one`). It stands only
    #: where every later search, each of which asks a RED plan alone, leaves
    #: the RED (:func:`spared`): a YELLOW found here never hides a GREEN the
    #: alley's other plan, the strip read again or the building turned has.
    spare: "Screened | None" = None
    #: Whether :func:`strip_drive_placed` stood this plan elsewhere to keep
    #: the planted strip. :func:`foundation_checked` then also reads the plan
    #: as first drawn, whole, where the moved one is not GREEN on its doors
    #: (rel21b move read, finding 2).
    strip_moved: bool = False
    #: Whether :func:`driveway_lot_line_placed` slid this plan to draw the gap
    #: it is credited with, or :func:`paving_placed` stood it elsewhere
    #: (FOLLOWUPS 319). Read again as first drawn the same way, and where a
    #: placement tried for the steps' room was slid too.
    slid: bool = False
    #: Whether :func:`driveway_lot_line_checked` held this plan because no
    #: placement was found that draws its drive's gap, though its measured room
    #: to slide would give it (FOLLOWUPS 319): searched once more for a spot
    #: that keeps the gap and its doors (:mod:`flats.ingest.passing_plan`).
    gap_undrawn: bool = False
    #: The parking's share and run of a street frontage where the fit first
    #: put a one-street lot's plan over the zone's cap (:func:`cap_deferred`), the check
    #: waiting for the drawing kept (:func:`cap_settled`); None on every
    #: other plan and once it is settled.
    cap_first: tuple[float | None, float | None, float | None, float | None] | None = None
    #: Whether :mod:`flats.ingest.door_spot` stood this plan elsewhere (its
    #: doors toward a street, or its side-street court's end to the street).
    #: :func:`foundation_checked` then also reads the plan as first drawn,
    #: whole, where the moved one is not GREEN.
    door_moved: bool = False
    #: The court :func:`cap_layout_placed` stood this plan with, as drawn; None
    #: where it did not. A plan that draws it is drawn whole, whatever court
    #: its fit was found on (:func:`_court_stood`).
    cap_court: Any = None
    #: Whether the hose's search passed over a placement it reaches because a
    #: silent code's front yard, read across the whole lot, holds its court
    #: (:mod:`flats.ingest.hose_yard`). A plan that ends RED is then read again
    #: with that placement allowed, held YELLOW for its court.
    hose_passed_over: bool = False
    #: Whether :func:`flats.ingest.flatter.flatter_checked` stood this plan on
    #: flatter ground. :func:`foundation_checked` then also reads the plan with
    #: that search off, whole, where the moved one is not GREEN (FOLLOWUPS 370).
    flat_moved: bool = False
    #: Whether :func:`drive_spot_checked` held this plan, or the first plan
    #: :func:`foundation_checked` was handed: what
    #: :func:`flats.ingest.drive_elsewhere.replaced` looks for.
    drive_held: bool = False
    #: Whether something shows this plan's lot cannot meet the maximum front
    #: setback (:func:`_front_max_proven`); :func:`front_max_held` reads it
    #: last, and a settled miss without it is one drawing's alone.
    front_max_proven: bool = False
    #: Places at the owed street that failed, of a listing too long to ask
    #: whole: not a proof, and said on the hold.
    front_max_failed: int = 0
    #: Whether :func:`front_max_placed` stood this plan at the street the
    #: maximum is owed on. Not GREEN there, the building is still tried the
    #: other way round (:func:`flats.ingest.turned.worth_turning`).
    front_moved: bool = False
    #: The other readings of the lot's lines and its driveway's street this
    #: answer was kept over as the worse (:func:`flats.ingest.each_reading.
    #: lost_to`), each compared on its fit before anything was drawn. Empty
    #: where there was one reading, or the owner chooses.
    other_lines: tuple[each_reading.LineReading, ...] = ()


def spared(got: Sequence[Screened]) -> list[Screened]:
    """``got``, done being searched, with each plan still RED read as its
    :attr:`Screened.spare` where it has one of the better colour."""
    return [
        s.spare if s.spare is not None and _red(s) and _colour_rank(s.spare) > _colour_rank(s) else s
        for s in got
    ]


def _room(s: Screened, fitter: Fitter) -> Room | None:
    """:func:`flats.score.room.room_for` for the plan ``s`` took on
    ``fitter``, with the arguments :func:`_screen_on` gave the fit."""
    facts = s.facts if s.facts is not None else s.lot.facts
    return room_for(
        fitter,
        s.design,
        s.rules,
        s.fit,
        carved_rear_ft=s.envelope.rear_cut_ft if s.envelope is not None else None,
        alley=facts.alley,
        corner=facts.corner,
        frontage_ft=facts.cap_frontage_ft,
        street_deg=_access_deg(s.lot, s.front_deg),
        lot_width_ft=facts.lot_width_ft,
    )


def _if_signed(
    rules: ZoneResolution,
    lot: LotFacts,
    design: Design,
    fit: Fit,
    screening: Screening,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    config: Configuration,
) -> Screening:
    if rules.verdict is not RuleVerdict.unverified:
        return screening
    signed = dataclasses.replace(rules, verdict=RuleVerdict.trusted, untrusted=())
    return screen(signed, lot, design, fit, policy=policy, relief=relief, config=config)


def _rear_ft(env: Envelope, rules: ZoneResolution) -> float:
    """How deep the strip this envelope lost at the rear is: the recorded
    cut, else the rear setback it was cut with, else the rules' number (0
    where they waive it or state none) -- where :func:`usable_run_ft`
    probes for the envelope behind the alley."""
    if env.rear_cut_ft is not None:
        return float(env.rear_cut_ft)
    if env.setbacks is not None:
        return float(env.setbacks.rear_ft)
    held = rules.get("setback_rear_ft")
    return float(held) if isinstance(held, (int, float)) else 0.0


def _access_deg(here: QuadfitLot, front: float | None) -> tuple[float, ...]:
    """The street directions the court beside the building is searched at:
    the named front, or every street direction and a private road's."""
    if front is not None:
        return (front,)
    return here.front_bearings + tuple(
        b for b in here.access_bearings if b not in here.front_bearings
    )


# FOLLOWUPS 94: real side lot lines can differ slightly in their measured bearings.
TOWNHOUSE_SIDE_PARALLEL_DEG = 1.0


def _townhouse_row_angles(
    lot: QuadfitLot,
    design: Design,
    rules: ZoneResolution,
    front: float | None,
    street_angles: Sequence[float],
) -> tuple[float, ...]:
    """Also try a townhouse row square to its side lines where all home lots
    still reach the selected street frontage. Party walls meet the street at
    intervals stretched by the secant of the row-to-street angle."""
    if design.plat is not Plat.unit_lots or not faces_the_street(rules, design) or lot.edges is None:
        return tuple(street_angles)
    if front is None:
        if len(lot.front_bearings) != 1:
            return tuple(street_angles)
        front = lot.front_bearings[0]

    frontage = sum(
        edge.length_ft
        for edge in lot.edges.of_class(EdgeClass.front)
        if bearing_delta(edge.bearing_deg, front) <= 1e-6
    )
    if frontage <= 0:
        return tuple(street_angles)

    side_edges = lot.edges.of_class(EdgeClass.side)
    if len(side_edges) < 2 or any(
        bearing_delta(edge.bearing_deg, other.bearing_deg)
        > TOWNHOUSE_SIDE_PARALLEL_DEG
        for index, edge in enumerate(side_edges)
        for other in side_edges[index + 1 :]
    ):
        return tuple(street_angles)

    bearing_x = sum(
        edge.length_ft * math.cos(math.radians(2.0 * edge.bearing_deg))
        for edge in side_edges
    )
    bearing_y = sum(
        edge.length_ft * math.sin(math.radians(2.0 * edge.bearing_deg))
        for edge in side_edges
    )
    side_bearing = normalize(math.degrees(math.atan2(bearing_y, bearing_x)) / 2.0)
    angle = normalize(side_bearing + 90.0)
    delta = bearing_delta(angle, front)
    if delta <= 1e-6:
        return tuple(street_angles)
    row_frontage = design.footprint.width_ft / math.cos(math.radians(delta))
    if row_frontage > frontage + 1e-6:
        return tuple(street_angles)
    return tuple(sorted(set(street_angles) | {angle}))


def _search_key(env: Envelope) -> tuple[bytes | None, bytes | None]:
    """What one envelope search is shared by: the exact ground it is built
    on, the envelope and the court's ground (FOLLOWUPS 74). A
    :class:`~flats.fit.rectangle.Fitter` reads nothing else (the angles key
    the pool around it), so two designs share a search only where they
    would have built the same one. The yards the envelope was cut with are
    not enough: a planted strip, a carve or which end of a through lot is
    named the rear changes the ground under the same yards, and a design
    searched on another design's larger envelope can come out GREEN on
    ground it does not have."""
    import shapely

    return (
        None if env.geom is None else shapely.to_wkb(env.geom),
        None if env.ground is None else shapely.to_wkb(env.ground),
    )


FIELD_YARD_KEPT = "parking_required_yard_prohibited"
_TROUTDALE_HOUSE_SIDE_FT: dict[str, float | None] = {
    "LDR-1": 10.0,
    "LDR-2": 7.5,
    "MDR": 5.0,
    "MDR(TC)": 5.0,
    "HDR": None,
    "HDR(TC)": 5.0,
}
_TROUTDALE_RESIDENTIAL_ZONES = frozenset(_TROUTDALE_HOUSE_SIDE_FT)
_TROUTDALE_NONRESIDENTIAL_ZONES = frozenset(
    {"MU-1", "MU-2", "MU-3", "CC", "GC", "IP", "LI", "GI", "OS"}
)
_TROUTDALE_MAX_HOUSE_SIDE_FT = 10.0
#: Sandy's corpus layer. Compared with ``QuadfitLot.layer_id``: the lot's
#: ``jurisdiction`` is quadfit's bare spelling ("sandy"), so a compare on it
#: never matched and the strip check ran on no real lot (FOLLOWUPS 150
#: round-4 mini check, 24E14DA00700).
_SANDY = "or/clackamas/sandy"
_GRESHAM = "or/multnomah/gresham"
_TROUTDALE = "or/multnomah/troutdale"
#: The cities whose rear court was read off the rear yard (FOLLOWUPS 150).
#: Cornelius and Gladstone hold the same field and their rear-line definitions
#: are unread here, so they keep the classes.
_REAR_COURT_LAYERS = frozenset({_GRESHAM, _SANDY, _TROUTDALE})
#: A line running further than this off the front is not "opposite" it, whatever
#: its distance: on a through lot the far non-street line is a side.
_OPPOSITE_MAX_DEG = 60.0


def _opposite_line(lot: QuadfitLot) -> Edge | None:
    """The non-street line opposite and most distant from the front.

    TDC 1.020 (1.020.definitions.txt#L559): the rear line is one "not abutting
    a street which is opposite and most distant from the front lot line". The
    classes in :mod:`flats.geom.edges` go by bearing, so a line more than 30
    degrees off the front reads as a side, and :func:`flats.geom.corner.name_front`
    can turn a rear into a side the same way; that stays right for the setbacks,
    which this does not touch. It is the court's checks that must not take such
    a line for a side (FOLLOWUPS 150 round 5, 1N3E36AC  -06300: 33 degrees off,
    court 17.2 ft from it, classed side).
    """
    if lot.edges is None:
        return None
    fronts = lot.edges.of_class(EdgeClass.front)
    boundary = _yard_neighbour_edges(lot)
    if not fronts or not boundary:
        return None
    import shapely

    front = shapely.MultiLineString(
        [((e.x1, e.y1), (e.x2, e.y2)) for e in fronts]
    )

    def away(edge: Edge) -> float:
        return front.distance(shapely.Point((edge.x1 + edge.x2) / 2, (edge.y1 + edge.y2) / 2))

    far = max((edge for edge, _ in boundary), key=away)
    along = max(fronts, key=lambda e: e.length_ft).bearing_deg
    return far if bearing_delta(far.bearing_deg, along) < _OPPOSITE_MAX_DEG else None


def _imaginary_rear_line(lot: QuadfitLot, front_deg: float | None) -> Any | None:
    """Gresham's rear lot line, drawn as 3.0100 draws it, or None if unreadable.

    "In the case of an irregular or triangular shaped lot, an imaginary lot
    line ten feet in length shall be drawn within the lot parallel to and at the
    maximum distance from the front lot line" (3.0100.definitions.txt#L1345-L1347),
    and an irregular lot is any "other than rectangular in shape" (#L1316). On a
    rectangle it is the rear line itself. Returned at its full run across the
    lot, which only ever stands nearer the court than ten feet of it would.
    """
    if lot.edges is None or lot.lot_geom is None:
        return None
    fronts = lot.edges.of_class(EdgeClass.front)
    if not fronts:
        return None
    import shapely

    longest = max(fronts, key=lambda e: e.length_ft)
    bearing = math.radians(longest.bearing_deg if front_deg is None else float(front_deg))
    ux, uy = math.cos(bearing), math.sin(bearing)
    nx, ny = -uy, ux
    across = (longest.x1 + longest.x2) / 2 * nx + (longest.y1 + longest.y2) / 2 * ny
    centre = lot.lot_geom.centroid
    if (centre.x * nx + centre.y * ny) < across:
        nx, ny = -nx, -ny
        across = -across
    ring = shapely.get_coordinates(lot.lot_geom)
    deepest = float((ring[:, 0] * nx + ring[:, 1] * ny).max())
    along = centre.x * ux + centre.y * uy
    span = ring.max(axis=0) - ring.min(axis=0)
    reach = math.hypot(float(span[0]), float(span[1])) + 1.0

    def chord(at: float) -> Any | None:
        base = (at * nx + along * ux, at * ny + along * uy)
        ruler = shapely.LineString(
            (
                (base[0] - reach * ux, base[1] - reach * uy),
                (base[0] + reach * ux, base[1] + reach * uy),
            )
        )
        cut = ruler.intersection(lot.lot_geom)
        pieces = [p for p in getattr(cut, "geoms", (cut,)) if p.geom_type == "LineString"]
        pieces = [p for p in pieces if p.length >= 10.0]
        return max(pieces, key=lambda p: p.length) if pieces else None

    at = deepest - 0.5
    while at > across and chord(at) is None:
        at -= 0.5
    found = chord(at)
    if found is None:
        return None
    # Walked in half-feet: narrow it to the true depth, or a square rear line
    # would read half a foot nearer the court than it stands.
    high = at + 0.5
    for _ in range(8):
        middle = (at + high) / 2
        got = chord(middle)
        if got is None:
            high = middle
        else:
            at, found = middle, got
    return found


def _rear_court_short(
    lot: QuadfitLot, rules: ZoneResolution, court: Any | None, front_deg: float | None
) -> bool:
    """Whether the drawn court misses the rear yard the code keeps it out of,
    measured from the line that code calls the rear (FOLLOWUPS 150 round 5).

    Gresham draws its own rear line on any lot but a rectangle
    (:func:`_imaginary_rear_line`), so a slanted line only counts through that
    line; where the far end of the lot is a street there is no rear line to
    stand off. Sandy and Troutdale read the actual line opposite the front
    (:func:`_opposite_line`), Sandy's own 10 ft line standing further off than
    the real ones. Anything that cannot be read holds the lot out of GREEN.
    Moves no setback: this only answers for the court.
    """
    if lot.layer_id not in _REAR_COURT_LAYERS or rules.get(FIELD_YARD_KEPT) is not True:
        return False
    rear = rules.get("setback_rear_ft")
    if not isinstance(rear, (int, float)) or lot.edges is None:
        return False
    yard = kept_rear_yard_ft(float(rear), rules)
    if court is None:
        return True
    import shapely

    if lot.layer_id == _GRESHAM:
        line = _imaginary_rear_line(lot, front_deg)
        if line is None:
            return True
        middle = line.interpolate(0.5, normalized=True)
        for edge in lot.edges.edges:
            if edge.cls in (EdgeClass.front, EdgeClass.street_side) or edge.street_rank is not None:
                run = shapely.LineString(((edge.x1, edge.y1), (edge.x2, edge.y2)))
                if run.distance(middle) < 1.0:
                    return False
        if court.distance(line) + 0.01 < yard:
            return True
        # A surveyed rear line a degree off the front makes the lot "irregular"
        # to the letter and its 10 ft line a far corner: the real line is still
        # the one opposite, and a court inside the yard off it is held.
        real = _opposite_line(lot)
        if real is None or real.cls is not EdgeClass.rear:
            return False
        far = shapely.LineString(((real.x1, real.y1), (real.x2, real.y2)))
        return court.distance(far) + 0.01 < yard
    opposite = _opposite_line(lot)
    if opposite is None or opposite.cls is EdgeClass.rear:
        return False
    line = shapely.LineString(((opposite.x1, opposite.y1), (opposite.x2, opposite.y2)))
    return court.distance(line) + 1e-6 < yard


def _troutdale_line_doubt_ft(
    lot: QuadfitLot,
    edge: Edge,
    neighbour: NeighbourLine | None,
    maximum_rear_ft: float,
    *,
    opposite: bool = False,
) -> float | None:
    """Single-house figure for one residential or potentially residential line.

    ``opposite`` is the rear line the classes called a side (:func:`_opposite_line`)."""
    at_rear = opposite or edge.cls is EdgeClass.rear
    maximum = maximum_rear_ft if at_rear else _TROUTDALE_MAX_HOUSE_SIDE_FT
    if neighbour is None or neighbour.unresolved or not neighbour.zones:
        return maximum

    figures: list[float] = []
    unknown = neighbour.unresolved > 0
    for jurisdiction, zone in neighbour.zones:
        if jurisdiction != lot.jurisdiction:
            unknown = True
        elif zone in _TROUTDALE_RESIDENTIAL_ZONES:
            figure = maximum_rear_ft if at_rear else _TROUTDALE_HOUSE_SIDE_FT[zone]
            if figure is not None:
                figures.append(figure)
        elif zone not in _TROUTDALE_NONRESIDENTIAL_ZONES:
            unknown = True
    if unknown:
        figures.append(maximum)
    return max(figures, default=None)


def _parking_doubt_drawn_fails(
    lot: QuadfitLot, rules: ZoneResolution, drawing: Any | None
) -> bool:
    """Whether the selected court misses the line-specific single-house yard.

    Not gated on ``rules.trusted``: Troutdale's rules are unsigned, and the
    gate switched the whole check off (FOLLOWUPS 150 round-3 read, finding 1).
    An unsigned rule only ever holds a lot out of GREEN, so a check that can
    only add the doubt runs on it as well."""
    if rules.get("parking_required_yard_prohibited") is not True:
        return False
    maximum_rear = lot_line_buffer_doubt_ft(rules)
    if maximum_rear <= 0 or lot.edges is None:
        return True

    import shapely

    boundary = _yard_neighbour_edges(lot)
    if not boundary:
        return True
    far = _opposite_line(lot)
    for edge, neighbour in boundary:
        at_rear = edge is far
        required = _troutdale_line_doubt_ft(lot, edge, neighbour, maximum_rear, opposite=at_rear)
        if required is None:
            continue
        yard = 0.0
        if rules.get("parking_required_yard_prohibited") is True:
            value = rules.get("setback_rear_ft" if at_rear else f"setback_{edge.cls.value}_ft")
            if isinstance(value, (int, float)):
                yard = float(value)
        if required <= max(yard, lot_line_buffer_ft(rules)):
            continue
        if drawing is None or drawing.court is None:
            return True
        line = shapely.LineString(((edge.x1, edge.y1), (edge.x2, edge.y2)))
        if drawing.court.distance(line) + 1e-6 < required:
            return True
    return False


def rear_court_checked(
    s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` answered on the court it finally drew (FOLLOWUPS 150 round 5).

    The search's checks measure :func:`_court_drawn`, an earlier drawing, and the
    fire and slope steps can move the plan after that, so the drawing the lot page
    shows (:func:`drawing_for`) can stand somewhere else. This one measures that
    court, both ways: a court short of a line holds the lot out of GREEN, and a
    hold set on the earlier drawing lifts where the court shown clears every line
    (Troutdale's ruling asks only that the lot fit the stricter figure, and this
    one does). A strip the bridge waived on its second reading of the lot is a
    fit question and is not this check's to lift. Nothing else about the lot is
    decided here: the screen reads the answers again.
    """
    lot, got = s.lot, s.rules
    if lot.layer_id not in _REAR_COURT_LAYERS or got.get(FIELD_YARD_KEPT) is not True:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    if not _fit_stands(s.screening):
        return s
    from types import SimpleNamespace

    from shapely.geometry import Polygon

    ring = s.drawing.get("court") if s.drawing else None
    court = Polygon(ring) if ring else None
    drawn = SimpleNamespace(court=court)
    facts = s.facts if s.facts is not None else lot.facts
    doubt = lot_line_buffer_doubt_ft(got) > 0 and _parking_doubt_drawn_fails(lot, got, drawn)
    strip = lot.facts.strip_waived or _sandy_strip_drawn_fails(lot, got, drawn)
    short = _rear_court_short(lot, got, court, s.front_deg)
    if (
        doubt == facts.parking_setback_doubt_failed
        and strip == facts.strip_waived
        and short == facts.rear_court_short
    ):
        return s
    facts = dataclasses.replace(
        facts,
        parking_setback_doubt_failed=doubt,
        parking_setback_doubt_checked=facts.parking_setback_doubt_checked or doubt,
        strip_waived=strip,
        rear_court_short=short,
    )
    result = screen(got, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        got, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


#: At most this many angles besides the fit's own are drawn looking for a
#: court clear of the front yard (:func:`court_turned`): each is a window
#: search, and the flatter search reads as many.
COURT_TURN_MAX = 6


def court_turned(
    s: Screened, fitter: Fitter | None, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` drawn at another angle where its first drawing stands the court
    in a front yard (Steph 2026-11-08; :func:`court_yard_lines`) and another
    angle keeps it out.

    The first drawing already takes the nearest window at the fit's angle
    whose court stands clear (:func:`drawing_for`); on a through lot whose
    ends are both fronts none does, the court behind the building facing the
    far street. Turned, the building and court can stand side by side along
    the street. The angles nearest square to a street are drawn first
    (:func:`flats.ingest.flatter._angles`, at most :data:`COURT_TURN_MAX`
    besides the fit's), and the first drawing that holds the plan (``fits``,
    no tighter than the first), whose court stands clear and whose drive in
    from the street is clear (:func:`flats.ingest.flatter._drive_clear`) is
    kept. Only a court reached down a lane from the street moves
    (:func:`flats.ingest.flatter._lane_in_from_street`): any other has a way
    in the drawing does not place. Runs before anything measures the
    drawing (the maximum front setback, the hose, the grade), so each reads
    the plan where it now stands. Changes no verdict:
    :func:`court_yard_checked` reads the drawing finally kept -- but the
    building's share of the frontage, read on the fit's first placement, is
    measured again where the turned building stands, never higher
    (:func:`_share_redrawn`, FOLLOWUPS 160)."""
    drawing = s.drawing or {}
    if fitter is None or s.fit.angle_deg is None or not court_in_front_yard(s):
        return s
    if not (drawing.get("lane") and _lane_in_from_street(s)):
        return s
    street = _street_lines(s.lot)
    if not street:
        return s
    for angle in _flatter_angles(s, fitter)[1 : COURT_TURN_MAX + 1]:
        at = dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=angle))
        drawn = drawing_for(at, fitter)
        if not drawn or not drawn.get("fits") or (drawn.get("tight") and not drawing.get("tight")):
            continue
        if court_in_front_yard(s, drawn) or not _drive_clear(drawn, at, street):
            continue
        if drawn_door_turned(s, drawn) and not drawn_door_turned(s):
            # Turned off the street where the entrance standard is unread
            # (FOLLOWUPS 153): one hold traded for another, and the drawing
            # shown worse; the fit's own placement stays.
            continue
        return _share_redrawn(
            dataclasses.replace(s, drawing=drawn), policy=policy, relief=relief
        )
    return s


def _no_street_yards(env: Envelope) -> bool:
    """Whether the rules here keep no yard off the street lines (a code
    that lets a building into the clear-vision area where no setbacks are
    required: Sherwood 16.58.010(C)(3), Troutdale 5.040(D)(9))."""
    sb = env.setbacks
    return sb is not None and not sb.front_ft and not (sb.street_side_ft or 0.0)


def sight_cut(
    here: QuadfitLot, lot: QuadfitLot, env: Envelope
) -> list[tuple[Envelope, QuadfitLot]]:
    """``env`` with the lot's corner clear-vision areas off its building
    ground (FOLLOWUPS 161; :mod:`flats.geom.sight_triangle`), each with the
    reading of ``here`` it is screened on.

    The area the rule surely keeps (``low``) comes off always. Where the
    larger area it may be (``high``: the curb at the lot line, the largest
    figure, every reading) still reaches the ground left, the lot is tried
    twice and the better kept: cut by ``high`` as it stands, and cut by
    ``low`` with ``sight_corner_doubt`` set, which holds a fit there YELLOW
    (rulings.yaml 2026-11-09-curb-position-middle-way and
    2026-11-09-sight-triangle-corner-check). So a lot is GREEN only clear
    of ``high`` and RED on the area only inside ``low``. Only the
    building's ground is cut; the court's (``ground``) is not. The streets
    are ``lot``'s, as they lie."""
    from flats.geom import sight_triangle as sight
    from flats.geom.envelope import MIN_PART_SQFT, _clean

    cv = lot.clear_vision
    rule = None if cv is None else cv.corner
    if rule is None or env.geom is None or env.geom.is_empty or lot.lot_geom is None:
        return [(env, here)]
    if rule.exempt_no_setback and _no_street_yards(env):
        return [(env, here)]
    areas = sight.corner_areas(lot.lot_geom, lot.edges, rule, lot.zone)
    if areas is None:
        return [(env, here)]

    def carved(area: Any) -> Envelope:
        if area is None or area.is_empty:
            return env
        return dataclasses.replace(env, geom=_clean(env.geom.difference(area), MIN_PART_SQFT))

    low = carved(areas.low)
    if low.geom.is_empty or low.geom.intersection(areas.high).area <= sight.OVERLAP_SQFT:
        return [(low, here)]
    doubt = dataclasses.replace(
        here,
        facts=dataclasses.replace(
            here.facts, sight_corner_doubt=areas.reason, sight_cite=areas.cite or None
        ),
    )
    return [(carved(areas.high), here), (low, doubt)]


def _curb_ft(x: float, y: float, roads: Any, layer_id: str | None = None) -> float | None:
    """The drawn curb's distance from this street lot line point, where the
    curb layer holds one (``Source.curb``, :mod:`flats.geom.curbs`); None
    where it does not -- a width-placed curb is not taken.

    ``roads`` is the worker's tuple, or a :class:`flats.fit.fire_roads.Network`
    (a run with per-place dead-end lengths), read at ``layer_id``'s length."""
    if roads is not None and hasattr(roads, "at"):
        net = roads.at(layer_id)
        roads = (net.tree, net.geoms, roads.edges)
    if not roads or len(roads) < 3 or roads[2] is None or roads[0] is None:
        return None
    import numpy as np
    import shapely

    from flats.geom.curbs import Source

    tree, geoms, edges = roads[0], roads[1], roads[2]
    if not len(geoms):
        return None
    pts = shapely.points(np.array([[x, y]]))
    lines = np.asarray(geoms, dtype=object)[tree.nearest(pts)]
    feet = shapely.get_coordinates(shapely.shortest_line(pts, lines)).reshape(-1, 2, 2)[:, 1]
    near, src = edges.near(np.array([[x, y]], dtype=float), feet, lines)
    if src[0] != Source.curb or not np.isfinite(near[0]):
        return None
    return float(near[0])


def sight_driveway_checked(
    s: Screened,
    lot: QuadfitLot,
    roads: Any = None,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
) -> Screened:
    """``s`` answered on whether the drive's clear-vision area reaches the
    drawn building (FOLLOWUPS 161; ``clear_vision.driveway``).

    Read on the drawing finally kept, where the plan's lane comes in off a
    street: the area is drawn at the lane's mouth with the curb at the lot
    line, or, where the curb layer holds the curb, at the curb. A building
    it reaches is held YELLOW (``sight_driveway_doubt``) -- never RED: the
    drive's place along the frontage is not searched, and moving it may
    clear the area. Where the city's zone is a note only (Portland
    TRN-10.40, rulings.yaml 2026-11-09-portland-driveway-clear-zone-note)
    the colour stands and the note is raised; where the city engineer sizes
    the area case by case (``engineer_set``, Hillsboro, Steph 2026-12-13)
    the colour stands and its flag is raised
    (``sight_driveway_engineer``). A plan RED both ways is not read."""
    from shapely.geometry import LineString, Polygon

    from flats.geom import sight_triangle as sight

    cv = lot.clear_vision
    rule = None if cv is None else cv.driveway
    if s.facts is None or rule is None or rule.status == "none":
        return s
    if lot.zone in rule.except_zones or lot.lot_geom is None:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    if rule.exempt_no_setback and s.envelope is not None and _no_street_yards(s.envelope):
        return s
    drawing = s.drawing or {}
    lane, ring = drawing.get("lane"), drawing.get("building")
    # A moved side-street drive is drawn, its end on the street line
    # (:mod:`flats.ingest.side_drive`): read as the lane is.
    side = None if lane else drawing.get("drive")
    lane = lane or side
    if not (drawing.get("fits") and lane and len(lane) >= 4 and ring and len(ring) >= 4):
        return s
    if not (side or _lane_in_from_street(s)):
        return s
    building = Polygon(ring)
    mouth = sight.drive_mouth(Polygon(lane), lot.lot_geom, lot.edges)
    if mouth is None:
        return s
    if rule.exempt_at_lot_line:
        line = LineString([
            (mouth.cx - mouth.tx * 500, mouth.cy - mouth.ty * 500),
            (mouth.cx + mouth.tx * 500, mouth.cy + mouth.ty * 500),
        ])
        if building.distance(line) <= 0.5:
            return s
    d = 0.0
    if rule.basis != "lot_line":
        d = _curb_ft(mouth.cx, mouth.cy, roads, lot.layer_id) or 0.0
    front = None
    if s.envelope is not None and s.envelope.setbacks is not None:
        front = s.envelope.setbacks.front_ft
    area = sight.driveway_area(
        mouth, rule, d, front_setback_ft=front,
        drive_ft=drive_width(s.rules, s.design.parking.lane_width_ft),
    )
    held = sight.reaches(area, building, lot.lot_geom)
    if rule.note_only:
        if held == s.facts.sight_driveway_note:
            return s
        facts = dataclasses.replace(s.facts, sight_driveway_note=held)
    elif rule.engineer_set:
        # The city engineer sizes the drive's area case by case (Hillsboro
        # DCS 230.5.1(A)): a building it reaches is flagged on a GREEN, never
        # held (Steph 2026-12-13, rulings.yaml
        # 2026-12-13-hillsboro-driveway-engineer-sight-green).
        if held == s.facts.sight_driveway_engineer:
            return s
        facts = dataclasses.replace(s.facts, sight_driveway_engineer=held)
        if held and not facts.sight_cite:
            facts = dataclasses.replace(facts, sight_cite=rule.cite or None)
    else:
        if held == s.facts.sight_driveway_doubt:
            return s
        facts = dataclasses.replace(s.facts, sight_driveway_doubt=held)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def sight_corner_court_checked(
    s: Screened, lot: QuadfitLot, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` answered on whether the drawn court or drive stands in the
    corner clear-vision area (FOLLOWUPS 161; ``clear_vision.corner``).

    Where the city's area keeps parked vehicles out (``vehicles``: Gresham
    9.0200.A, Tigard 18.930, ...) the drawn court, and where it keeps
    driveways out (``driveways``: Gresham 9.0200.A.5) the drawn lane, is
    held YELLOW (``sight_corner_parking``) when it reaches the area at its
    largest (``high``: the curb at the lot line, the largest figure, the
    alley corners). Never RED: the court's and the drive's place is not
    searched for it, and the curb may stand back. A plan RED both ways is
    not read. Where the city engineer sizes the area (``engineer_set``,
    Steph 2026-11-14) the reach is flagged on a GREEN instead
    (``sight_corner_doubt`` = :data:`~flats.score.screen.SIGHT_CORNER_ENGINEER`),
    never held."""
    from shapely.geometry import Polygon

    from flats.geom import sight_triangle as sight

    cv = lot.clear_vision
    rule = None if cv is None else cv.corner
    if s.facts is None or rule is None or not (rule.vehicles or rule.driveways):
        return s
    if lot.lot_geom is None:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    drawing = s.drawing or {}
    if not drawing.get("fits"):
        return s
    areas = sight.corner_areas(lot.lot_geom, lot.edges, rule, lot.zone)
    held = False
    if areas is not None:
        rings = []
        if rule.vehicles:
            rings.append(drawing.get("court"))
        if rule.driveways:
            rings.extend((drawing.get("lane"), drawing.get("drive")))
        for ring in rings:
            if ring and len(ring) >= 4 and sight.reaches(areas.high, Polygon(ring), lot.lot_geom):
                held = True
                break
    if areas is not None and areas.reason == SIGHT_CORNER_ENGINEER:
        # The engineer-set area flags, never holds: the court or drive in it
        # raises the area's own flag (the building's, if it stands there).
        if not held or s.facts.sight_corner_doubt == SIGHT_CORNER_ENGINEER:
            return s
        facts = dataclasses.replace(
            s.facts,
            sight_corner_doubt=s.facts.sight_corner_doubt or SIGHT_CORNER_ENGINEER,
            sight_cite=s.facts.sight_cite or areas.cite or None,
        )
        result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
        shadow = _if_signed(
            s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
        )
        return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)
    if held == s.facts.sight_corner_parking:
        return s
    facts = dataclasses.replace(s.facts, sight_corner_parking=held)
    if held and areas is not None and not facts.sight_cite:
        facts = dataclasses.replace(facts, sight_cite=areas.cite or None)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def court_yard_checked(
    s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` answered on whether the court it finally drew stands in a front
    yard (Steph 2026-11-08, rulings.yaml
    ``2026-11-08-no-front-yard-parking-silent-codes``; FOLLOWUPS 142).

    Every step that stands the plan somewhere -- the first drawing, the
    turn for a clear court (:func:`court_turned`), the maximum front
    setback's search, the hose's, the flatter spot's -- keeps the court out
    of the yards :func:`court_yard_lines` names where it can. Where the
    drawing kept still stands it there, nothing tried found a place for this
    plan's court outside the front yard: the lot is held out of GREEN
    (``court_front_yard``, COURT_FRONT_YARD), and a hold set earlier lifts
    where the court shown is clear. The fit is not undone -- the court
    beside the building, or the plan at an angle nothing drew, may yet
    stand it -- so the hold is a closer look, not a red. A plan RED both
    ways is not read."""
    if s.facts is None:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    held = court_in_front_yard(s)
    if held == s.facts.court_front_yard:
        return s
    facts = dataclasses.replace(s.facts, court_front_yard=held)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def alley_court_checked(
    s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` answered on whether the court it finally drew stands against
    the stretch of alley that serves as its aisle (Steph 2026-09-28,
    rulings.yaml ``2026-09-28-partial-alley``; FOLLOWUPS 3(c)), the whole
    rear line or part of it, or a side alley a column of stalls backs into.

    The fit takes the rear alley as the aisle only where some window at its
    angle stands the court against it (:func:`_screen_on`), and
    every drawing step prefers such a window (:func:`drawing_for`); the
    fire, flatter and front-maximum steps can still stand the plan where no
    window at that angle does. Where the drawing kept stands the court off
    the stretch, its stalls would back out into a neighbour's yard, not the
    alley: the lot is held out of GREEN (``alley_court_off_stretch``,
    ALLEY_COURT_OFF_STRETCH), and a hold set earlier lifts where the court
    shown stands on it. The fit is not undone -- the court with its own
    aisle may yet stand -- so the hold is a closer look, not a red. A plan
    RED both ways is not read."""
    if s.facts is None:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    if (s.lot.facts.alley_rear_whole or s.fit.column) and s.signed.colour is flag_plan.Colour.red:
        # Read since 2026-12-15: a plan the map shows RED on something else
        # gains nothing by the note.
        return s
    held = court_off_stretch(s)
    if held == s.facts.alley_court_off_stretch:
        return s
    facts = dataclasses.replace(s.facts, alley_court_off_stretch=held)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def drive_throat_checked(
    s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` answered on whether the court it finally drew opens a stall
    off the drive within the code's stall-free throat
    (:func:`court_in_drive_throat`; Wilsonville PWS 201.2.23(m), Steph
    2026-12-08). Held out of GREEN (``court_in_drive_throat``,
    COURT_IN_DRIVE_THROAT), and a hold set earlier lifts where the court
    shown is clear. The fit is not undone -- the court at the drive's end,
    or the plan at another angle, may yet stand -- so the hold is a closer
    look, not a red. A plan RED both ways is not read."""
    if s.facts is None:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    held = court_in_drive_throat(s)
    if held == s.facts.court_in_drive_throat:
        return s
    facts = dataclasses.replace(s.facts, court_in_drive_throat=held)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def entrance_drawn_checked(
    s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` answered on whether the drawing it finally kept stands the
    building turned, its doors off every street, where the entrance standard
    is unsettled (:func:`drawn_door_turned`; FOLLOWUPS 153, rel4).

    The screen holds a TURNED FIT out of GREEN (ENTRANCE-TURNED); the steps
    after the fit (:func:`court_turned`, :func:`front_max_checked`,
    :func:`fire_checked`, the flatter spot) may draw a facing fit at another
    angle and keep only the drawing. Where the building shown is turned, the
    same hold applies (``entrance_drawn_turned``), and a hold set earlier
    lifts where it is not. A closer look, never a red. A plan RED both ways
    is not read."""
    if s.facts is None:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    held = drawn_door_turned(s)
    if held == s.facts.entrance_drawn_turned:
        return s
    facts = dataclasses.replace(s.facts, entrance_drawn_turned=held)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


#: Feet between the points read along a door face
#: (:func:`doors_far_from_vehicle`).
DOOR_LOOK_FT = 1.0


def doors_far_from_vehicle(s: Screened, drawing: Mapping[str, Any] | None = None) -> bool:
    """Whether ``drawing`` (``s``'s own where omitted) stands some point of
    the building's door faces further than the code's distance
    (``vehicle_access_to_entrance_max_ft``) from its drawn lane and court,
    in a straight line: Canby CMC 16.10.070(B)(4), "Vehicular access for
    residential uses shall be brought to within fifty (50) feet of the
    ground floor entrances" (clack-gaps-1204).

    The door faces are the walls as long as the design's width, either of
    which may carry the doors (:func:`_doors_face_a_street`); every wall
    where the design names none. Every point of them is read, so the worse
    wall governs wherever the doors stand on it. The street is not counted:
    no curb is mapped, and the lot line is not where cars travel. True,
    too, where nothing fitting was drawn or no lane or court was: unmeasured
    is held. False where the code states no such distance."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    reach = s.rules.get("vehicle_access_to_entrance_max_ft")
    if isinstance(reach, bool) or not isinstance(reach, (int, float)):
        return False
    drawing = s.drawing if drawing is None else drawing
    if not drawing or not drawing.get("fits"):
        return True
    ring = drawing.get("building")
    if not ring or len(ring) < 4:
        return True
    shapes = [
        Polygon(r) for r in (drawing.get("lane"), drawing.get("court")) if r and len(r) >= 4
    ]
    shapes = [g for g in shapes if g.is_valid and not g.is_empty]
    if not shapes:
        return True
    vehicle = unary_union(shapes)
    pts = [tuple(p) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    sides = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    walls = sides
    if s.design.door_face == "width":
        width = float(s.design.footprint.width_ft)
        walls = [
            (a, b) for a, b in sides if abs(math.hypot(b[0] - a[0], b[1] - a[1]) - width) <= 1.0
        ] or sides
    far = 0.0
    for a, b in walls:
        n = max(1, math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / DOOR_LOOK_FT))
        for i in range(n + 1):
            t = i / n
            p = Point(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            far = max(far, float(vehicle.distance(p)))
    return far > float(reach)


def doors_vehicle_checked(
    s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` answered on whether the drawing it finally kept brings its lane
    or court within the code's distance of every door
    (:func:`doors_far_from_vehicle`; Canby CMC 16.10.070(B)(4)). Held out of
    GREEN where it does not (``doors_far_from_vehicle``,
    VEHICLE_FAR_FROM_DOORS), never RED; a hold set earlier lifts where it
    does. A plan RED both ways is not read."""
    if s.facts is None:
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    held = doors_far_from_vehicle(s)
    if held == s.facts.doors_far_from_vehicle:
        return s
    facts = dataclasses.replace(s.facts, doors_far_from_vehicle=held)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def _yard_neighbour_edges(
    lot: QuadfitLot,
) -> tuple[tuple[Edge, NeighbourLine | None], ...]:
    if lot.edges is None:
        return ()
    if len(lot.neighbour_lines) == len(lot.edges.edges):
        return tuple(
            (edge, neighbour)
            for edge, neighbour in zip(lot.edges.edges, lot.neighbour_lines, strict=True)
            if neighbour is not None and edge.cls in (EdgeClass.rear, EdgeClass.side)
        )
    return tuple(
        (edge, None)
        for edge in lot.edges.edges
        if edge.cls in (EdgeClass.rear, EdgeClass.side)
        and edge.street_rank is None
    )


def _fit_stands(result: Screening) -> bool:
    """Whether the screen took the fit as standing: passed, or short by less
    than the tolerance -- a tolerated fit still reads GREEN, so its drawn
    court is checked too. Round 4 checked only an outright pass and let 45
    Troutdale GREENs keep a court under the single-house yard (FOLLOWUPS 150
    round-4 mini check, 1N3E35DB  -06900: court 9.6 ft off the rear line)."""
    fit_check = next((check for check in result.checks if check.check == "fit_ft"), None)
    return fit_check is not None and fit_check.verdict is not CheckVerdict.fails


def _sandy_strip_drawn_fails(
    lot: QuadfitLot, rules: ZoneResolution, drawing: Any | None
) -> bool:
    """Check Sandy's SFR strip against the court that the screen actually drew.

    17.98.50 A gives the court the setback of the most restrictive adjoining
    residential district. On each non-street line the drawn court must clear
    the strip the screen resolved, or SFR's 20 ft
    (:data:`_SANDY_SFR_STRIP_FT`) where SFR lies across the line or the
    neighbour is not fully read: a line partly unread, across another
    jurisdiction, or a zone outside the ones the YAML rules on
    (``abuts_lower_density_zone``). Round 3 read the resolved 5 ft only and
    quit, which let 24E14DA00700 stand GREEN with its court 18.4 ft off a
    partly unread line (FOLLOWUPS 150 round-3 read, finding 2)."""
    strip = lot_line_buffer_ft(rules)
    if lot.layer_id != _SANDY or strip <= 0:
        return False
    import shapely

    boundary = _yard_neighbour_edges(lot)
    if not boundary or drawing is None or drawing.court is None:
        return True
    for edge, neighbour in boundary:
        required = max(strip, _sandy_line_strip_ft(lot, neighbour))
        line = shapely.LineString(((edge.x1, edge.y1), (edge.x2, edge.y2)))
        if drawing.court.distance(line) + 1e-6 < required:
            return True
    return False


#: SFR's rear yard, which 17.98.50 A carries onto the court beside SFR
#: (sandy.yaml ``parking_lot_line_buffer_ft`` variant; sdc.17.34 L151-L152).
_SANDY_SFR_STRIP_FT = 20.0
#: Sandy districts the YAML rules are no stricter neighbour
#: (sandy.yaml ``abuts_lower_density_zone.false_for``).
_SANDY_NOT_STRICTER = frozenset(
    {"R-1", "R-2", "R-3", "POS", "C-1", "C-2", "C-3", "I-1", "I-2", "I-3"}
)


def _sandy_line_strip_ft(lot: QuadfitLot, neighbour: NeighbourLine | None) -> float:
    """The strip one Sandy line owes from its neighbour: 0 where every point
    across it is a district no stricter than ours, else SFR's 20 ft."""
    if neighbour is None or neighbour.unresolved or not neighbour.zones:
        return _SANDY_SFR_STRIP_FT
    for jurisdiction, zone in neighbour.zones:
        if jurisdiction != lot.jurisdiction or zone not in _SANDY_NOT_STRICTER:
            return _SANDY_SFR_STRIP_FT
    return 0.0


def _screen_on(
    here: QuadfitLot,
    design: Design,
    config: Configuration,
    got: ZoneResolution,
    env: Envelope,
    front: float | None,
    angles: Sequence[float],
    fitters: dict[Any, Fitter],
    step_deg: float,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    plan: Any = None,
    streets: LotEdges | None = None,
) -> tuple[Screened, Fitter]:
    """:func:`_screen_aisle`, with the rear alley taken as the court's aisle
    only where the court backs onto it.

    The fit measures how deep the court is and not which way it faces, so on
    a corner lot it can stand the building to the side street with its court
    against the neighbour and still charge the shallow court the alley's
    back-out allows (fg7 read W1). Where no window at the angle the plan was
    fitted at stands its court against the alley (:func:`alley_stretch`),
    that reading is thrown out and two others are tried: the plan confined
    to the angles that can turn the court to the alley (within 45 degrees of
    a line it runs along),
    and the court with an aisle of its own, at any angle. The better colour
    is kept, then the better stall band, then the one on the alley. A lot
    neither stands on fails on its own depth.

    Where every one of those is RED, the building is stood ENDWISE to the
    rear alley -- on a corner lot, facing the side street -- with its stalls
    in a column along it, nosed in and backing straight out
    (:func:`_endwise_plan`; second read of 5a6cd0709, 2026-12-16: 85 of 95
    Portland corner lots had that plan and the screen never tried it). Kept
    only where it is not RED.

    :func:`alley_next_checked` screens the lot again with the kinds of plan
    that failed a later check held back (:data:`_ALLEY_HELD`)."""
    held = _ALLEY_HELD.get()
    kw: dict[str, Any] = dict(policy=policy, relief=relief, plan=plan, streets=streets)
    args = (here, design, config, got, env, front, angles, fitters, step_deg)
    first = _screen_aisle(*args, **kw)
    if _backs_onto_alley(*first) and not (held and _alley_kind(first[0]) in held):
        return _endwise_or(first, here, args, kw, held)
    tried = [] if ALLEY_OWN in held else [_screen_aisle(*args, **kw, aisle=0.0)]
    bearings = [
        bearing_deg(*line) for run in _aisle_runs(here) for line in run if line[:2] != line[2:]
    ]
    pool = [
        g.angle_deg
        for g in first[1].grids
        if any(bearing_delta(g.angle_deg, b) <= 45.0 for b in bearings)
        and not math.isclose(g.angle_deg, first[0].fit.angle_deg or 0.0, abs_tol=1e-6)
    ]
    while pool and ALLEY_ROW not in held:
        against = _screen_aisle(*args, **kw, facing=tuple(pool))
        if _backs_onto_alley(*against):
            tried.insert(0, against)
            break
        pool = [
            a for a in pool if not math.isclose(a, against[0].fit.angle_deg, abs_tol=1e-6)
        ]

    def rank(s: Screened) -> tuple[float, ...]:
        # Between two misses, the nearer one; between two plans that stand
        # alike, the one on the alley (first in the list).
        return _front_rank(s) if _red(s) else _front_rank(s)[:4]

    return _endwise_or(
        min(tried, key=lambda t: rank(t[0])) if tried else first, here, args, kw, held
    )


#: The kinds of plan a lot on a rear alley is tried in, where the code lets
#: the alley be the aisle: the row behind the building backing into it, the
#: court with an aisle of its own, and the column along it beside a building
#: stood endwise to it.
ALLEY_ROW = "row"
ALLEY_OWN = "own"
ALLEY_ENDWISE = "endwise"

#: The kinds :func:`_screen_on` holds back, and the kinds it handed on not
#: RED, for one lot's screen (:func:`alley_next_checked`).
_ALLEY_HELD: contextvars.ContextVar[frozenset[str]] = contextvars.ContextVar(
    "alley_held", default=frozenset()
)
_ALLEY_TAKEN: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "alley_taken", default=None
)


def _alley_kind(s: Screened) -> str | None:
    """Which of the rear alley's plans ``s`` stands on; None where the code
    does not let a rear alley be the aisle here, so there is only one."""
    facts = s.lot.facts
    if not facts.alley_at_rear or not s.lot.rear_runs or s.fit.beside:
        return None
    if _backout_shortfall(s.rules, facts.alley) is None:
        return None
    if facts.alley_endwise:
        return ALLEY_ENDWISE
    if s.fit.column:
        return None  # a side alley's, on a lot with both
    if alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit) is not None:
        return ALLEY_ROW
    return ALLEY_OWN


def _endwise_or(
    best: tuple[Screened, Fitter],
    here: QuadfitLot,
    args: tuple[Any, ...],
    kw: dict[str, Any],
    held: frozenset[str],
) -> tuple[Screened, Fitter]:
    """``best``, or the plan stood endwise to the rear alley where ``best``
    is RED (or of a kind held back) and that plan is not."""
    s = best[0]
    kind = _alley_kind(s)
    if kind is not None and (_red(s) or kind in held) and ALLEY_ENDWISE not in held:
        got = _endwise_plan(best[1], here, args, kw)
        if got is not None:
            best, kind = got, ALLEY_ENDWISE
    taken = _ALLEY_TAKEN.get()
    if taken is not None and kind is not None and kind not in taken and not _red(best[0]):
        taken.append(kind)
    return best


def _endwise_plan(
    fitter: Fitter, here: QuadfitLot, args: tuple[Any, ...], kw: dict[str, Any]
) -> tuple[Screened, Fitter] | None:
    """The plan with the building endwise to the rear alley and its stalls
    in a column along it (:func:`flats.score.paper.side_column`), screened
    like any other; None where none stands, or where it is RED.

    Searched only at the angles more than 45 degrees off every line the
    alley covers (the rest are the row's), and kept only where the column as
    drawn backs onto the alley: a stretch at least as long as the column
    straight out beside it, over the lot's own ground
    (:func:`_column_off_alley`). An angle whose column does not is dropped
    and the next is tried."""
    design, rules = args[1], args[3]
    alley = dataclasses.replace(here.facts, alley_endwise=True).alley
    if side_column(design, rules, alley) is None:
        return None
    bearings = [
        bearing_deg(*line) for run in here.rear_runs for line in run if line[:2] != line[2:]
    ]
    if not bearings or AlleyStretch.of(
        here.rear_runs, _row_ft(design, rules, alley, None), RUN_PROBE_FT, out_ft=ALLEY_OUT_FT
    ) is None:
        return None
    pool = [
        g.angle_deg
        for g in fitter.grids
        if all(bearing_delta(g.angle_deg, b) > 45.0 for b in bearings)
    ]
    while pool:
        got = _screen_aisle(*args, **kw, aisle=0.0, facing=tuple(pool), endwise=True)
        s = got[0]
        if s.fit.angle_deg is None or not s.fit.column or _red(s):
            return None
        drawn = drawing_for(s, got[1].only((s.fit.angle_deg,)))
        if not court_off_stretch(s, drawn or {}):
            return _off_the_line(got, drawn, args, kw)
        pool = [a for a in pool if not math.isclose(a, s.fit.angle_deg, abs_tol=1e-6)]
    return None


def _off_the_line(
    got: tuple[Screened, Fitter], drawn: Mapping[str, Any] | None, args: tuple[Any, ...], kw: dict[str, Any]
) -> tuple[Screened, Fitter]:
    """``got`` -- an endwise plan -- stood with its long walls the distance
    off the side line at which the code lets a wall have doors and windows
    (``wall_opening_min_ft``), where it is drawn nearer and the lot has the
    room; else as it was, for the check to answer (:mod:`flats.ingest.
    wall_openings`, which moves only plans with a lane beside the building:
    1S2E16CC12600, a zone with no side setback and 13 ft to spare, stood on
    its side line). Kept through the steps' room
    (:attr:`flats.designs.model.StairRoom.lot_ft`), which every later
    placement only widens."""
    s, fitter = got
    floor = screen_mod.wall_opening_floor(s.rules)
    room = args[1].stairs or StairRoom()
    if floor is None or room.lot_ft >= floor:
        return got

    def gap(x: Screened, at: Mapping[str, Any] | None) -> float | None:
        return wall_opening_gap(dataclasses.replace(x, drawing=dict(at or {})))

    near = gap(s, drawn)
    if near is None or near >= floor:
        return got
    kept = args[1].reserving(room.model_copy(update={"lot_ft": floor}))
    alt = _screen_aisle(
        args[0], kept, *args[2:], **kw, aisle=0.0, facing=(s.fit.angle_deg,), endwise=True
    )
    if _red(alt[0]) or not alt[0].fit.column or alt[0].fit.angle_deg is None:
        return got
    at = drawing_for(alt[0], alt[1].only((alt[0].fit.angle_deg,)))
    clear = gap(alt[0], at)
    if clear is None or clear < floor or court_off_stretch(alt[0], at or {}):
        return got
    return alt


def alley_next_checked(
    designs: Sequence[Design],
    got: list[Screened],
    taken: Sequence[str],
    *,
    again: Callable[[Sequence[Design]], list[Screened]],
) -> list[Screened]:
    """``got`` -- the whole screen's answers on a lot with a rear alley --
    with each plan RED on where it stands screened again on the alley's other
    plans (second read of 5a6cd0709, 2026-12-16).

    :func:`_screen_on` chooses between the row on the alley, the court with
    its own aisle and the column beside a building stood endwise on their own
    colours, before the steps, the six-step cap, the fire hose and the
    placement checks are worked. Where the plan it handed on then fails one
    of those (:data:`STRIP_PLACED`), the lot is screened the whole way again
    with the kinds it had handed on held back, one at a time and then all of
    them, and the best answer kept, never one that is RED. ``taken`` is the
    kinds handed on not RED: none, and no plan stood to begin with, so there
    is nothing to go on to. Every check runs on the plan kept exactly as on
    any other; nothing is carried over from the one that failed. Last, for a
    column whose steps find no room, the townhouse form (:func:`_other_form`)."""
    if not taken:
        return got
    out = list(got)
    for i, (design, s) in enumerate(zip(designs, got)):
        if not _red(s):
            continue
        failed = {b.check for x in (s.screening, s.signed) for b in x.binds}
        if not failed or not failed <= STRIP_PLACED:
            continue
        seen: list[str] = list(taken)
        done: set[frozenset[str]] = set()
        best: Screened | None = None
        while best is None or best.signed.colour is not flag_plan.Colour.green:
            sets = [frozenset({k}) for k in seen] + [frozenset(seen)]
            left = [h for h in sets if h not in done and len(h) < 3]
            if not left:
                break
            done.add(left[0])
            held = _ALLEY_HELD.set(left[0])
            log = _ALLEY_TAKEN.set(seen)
            try:
                (alt,) = again([design])
            finally:
                _ALLEY_HELD.reset(held)
                _ALLEY_TAKEN.reset(log)
            if not _red(alt) and (best is None or _front_rank(alt)[:3] < _front_rank(best)[:3]):
                best = alt
        if best is None and ALLEY_ENDWISE in seen:
            best = _other_form(design, s, again)
        if best is not None:
            out[i] = best
    return out


def _other_form(
    design: Design, s: Screened, again: Callable[[Sequence[Design]], list[Screened]]
) -> Screened | None:
    """The townhouse form's answer on a lot whose apartment form, kept on a
    tie before the steps were worked (:func:`townhouse_checked`), came out
    RED for want of room for them; None where it is RED too, or was not in
    question. Where the code lets a townhouse's stalls be narrower (Portland,
    8.5 ft for 9) the column beside an endwise building is that much shorter,
    and the difference is room for the steps (1N1E24BC21300: 3.7 ft wanted,
    3.5 ft to spare, 5.5 ft as townhouses)."""
    forms = s.forms or {}
    if (
        not _stair_red(s)
        or design.plat is not Plat.one_lot
        or forms.get("kept") != APARTMENT
        or (forms.get(TOWNHOMES) or {}).get("colour") in (None, flag_plan.Colour.red.value)
    ):
        return None
    (alt,) = again([townhouse(design)])
    if _red(alt):
        return None
    return dataclasses.replace(land_division_flagged(alt), forms=forms_record(s, alt, kept=TOWNHOMES))


def _backs_onto_alley(s: Screened, fitter: Fitter) -> bool:
    """Whether the plan ``s`` fitted may lean on the rear alley as its
    court's aisle: some window at its own angle stands the court against it.
    True where it does not lean on it, or stands nowhere."""
    if s.fit.angle_deg is None or not (s.fit.fits or s.screening.tight_fit or s.signed.tight_fit):
        return True
    stretch = alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit)
    if stretch is None:
        return True
    if _over_yard_share(s):
        # Backing out would take more of the rear yard than cars may have:
        # the court is tried with an aisle of its own.
        return False
    at = fitter.only((s.fit.angle_deg,))
    short = _tight_ft(s)
    if stretch.out_ft > 0 and s.screening.fit_slack_ft is not None and -s.screening.fit_slack_ft > short:
        # A plan that misses its depth is RED wherever it stands; it is read
        # for which way it faces, its court hanging over by the miss, so its
        # shortfall stays the one on the alley.
        short = -s.screening.fit_slack_ft
        stretch = dataclasses.replace(stretch, reach_ft=stretch.reach_ft + short)
    return _court_reaches_stretch(
        s.lot, s.design, s.rules, s.envelope, s.fit, at, stretch, short
    )


def _screen_aisle(
    here: QuadfitLot,
    design: Design,
    config: Configuration,
    got: ZoneResolution,
    env: Envelope,
    front: float | None,
    angles: Sequence[float],
    fitters: dict[Any, Fitter],
    step_deg: float,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    plan: Any = None,
    streets: LotEdges | None = None,
    aisle: float | None = None,
    facing: tuple[float, ...] | None = None,
    endwise: bool = False,
) -> tuple[Screened, Fitter]:
    """:func:`_aisle_on`, a near miss measured again on a finer grid
    (:mod:`flats.fit.finer`, FOLLOWUPS 334): where the fit is all that fails
    the plan, and the finer grid's plan is shown better, the plan screened,
    and the search every later step draws from, are the finer grid's."""
    kw: dict[str, Any] = dict(
        policy=policy, relief=relief, plan=plan, streets=streets, aisle=aisle, facing=facing, endwise=endwise
    )
    args = (here, design, config, got, env, front, angles, fitters, step_deg)
    first = _aisle_on(*args, **kw)
    if not _near_miss(first[0]):
        return first
    again = _aisle_on(*args, **kw, res=finer.FINE_FT)
    return again if _shown(again[0]) < _shown(first[0]) else first


def _near_miss(s: Screened) -> bool:
    """Whether the fit is all that fails ``s``, by no more than
    :data:`flats.fit.finer.WITHIN_FT`."""
    failing = [c for c in s.signed.checks if c.verdict is CheckVerdict.fails]
    return bool(failing) and all(
        c.check in _FIT_CHECKS and c.shortfall <= finer.WITHIN_FT for c in failing
    )


def _aisle_on(
    here: QuadfitLot,
    design: Design,
    config: Configuration,
    got: ZoneResolution,
    env: Envelope,
    front: float | None,
    angles: Sequence[float],
    fitters: dict[Any, Fitter],
    step_deg: float,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    plan: Any = None,
    streets: LotEdges | None = None,
    aisle: float | None = None,
    facing: tuple[float, ...] | None = None,
    endwise: bool = False,
    res: float = GRID_FT,
) -> tuple[Screened, Fitter]:
    """One design screened on one envelope and one named front, for
    :func:`_screen_on` to rank against the others it tries. ``aisle`` names
    the run of rear alley a court may back into instead of measuring it (0.0:
    none, the court keeps its own aisle); ``facing`` confines every fit to
    those angles; ``endwise`` stands the stalls in a column along the rear
    alley (:func:`_endwise_plan`). ``plan`` names
    the reading of a through lot's ends (FOLLOWUPS 6(i)); the search itself
    is shared by the ground it stands on (:func:`_search_key`). ``streets``
    is the lot's edges as the streets lie, before ``plan`` renamed any
    (:func:`parking_frontage`); ``here.edges`` where not given. ``res`` is
    the cell the envelope is searched in."""
    if streets is None:
        streets = here.edges
    if endwise and env.side_ground is not None:
        env = dataclasses.replace(env, ground=env.side_ground)
    key = (*_search_key(env), res)
    if key not in fitters:
        fitters[key] = here.searches.fitter(env.geom, angles, env.ground, res=res)
    fitter = fitters[key]
    limit = door_limit(got, design)
    tied = front_doors(here, got, design, front, streets)
    if tied is not None:
        # The front is the street the building faces (FOLLOWUPS 233): every
        # fit on this plan stands the door face toward the street it took
        # as the front, never the other.
        fitter = fitter.facing(*tied)
    elif limit is not None:
        # The code makes the doors face a street: every fit, here and in
        # the searches after it, stands the door face along a street the
        # lot abuts (rel4 move-read finding 2).
        fitter = fitter.facing(door_bearings(here, streets), limit)
    whole = fitter
    if facing is not None:
        fitter = fitter.only(facing)
    if aisle is not None:
        here = dataclasses.replace(
            here,
            facts=dataclasses.replace(
                here.facts, alley_rear_run_ft=aisle, alley_endwise=endwise
            ),
        )
    elif here.facts.alley_at_rear and not here.facts.alley_rear_whole:
        # A rear alley along PART of the rear line is the court's
        # aisle only where the stretch it runs, with this envelope
        # behind it, is as long as the row (Steph 2026-09-28).
        run = usable_run_ft(here.rear_runs, here.lot_geom, env.geom, _rear_ft(env, got))
        here = dataclasses.replace(
            here, facts=dataclasses.replace(here.facts, alley_rear_run_ft=run)
        )
    facts = dataclasses.replace(
        here.facts,
        envelope_rear_ft=env.rear_cut_ft,
        buildable_area_sqft=env.sqft if env.source == "flats" else None,
        dedicated_sqft=dedicated_sqft(here, got),
        # The court's ground is the lot less the carve where FLATS could not
        # name the yards (FOLLOWUPS 33(c)): held out of GREEN.
        court_ground_unread=env.court_in_unread_yards and bool(design.parking.court_depth_ft),
        street_bearings=here.front_bearings,
        # Unobserved is read as a through lot: the named-street hold
        # (ENTRANCE-STREET) is the only reader.
        through_lot=here.observed.get("through_lot") is not False,
    )

    def fitted(facts: LotFacts) -> Fit:
        fit = fit_for(
            fitter,
            design,
            got,
            placement=False,
            carved_rear_ft=env.rear_cut_ft,
            alley=facts.alley,
            corner=facts.corner,
            frontage_ft=facts.cap_frontage_ft,
            street_deg=_access_deg(here, front),
            lot_width_ft=facts.lot_width_ft,
        )
        if fit.beside and not beside_reaches_street(here, design, got, fit, fitter, env):
            # The court beside the building has its aisle in from the street;
            # where the only room for it stands back from the street (the wide
            # back of an L-shaped lot, behind a flag pole) no drive reaches it,
            # so the lot is read on the row behind the building as before.
            fit = fit_for(
                fitter,
                design,
                got,
                placement=False,
                carved_rear_ft=env.rear_cut_ft,
                alley=facts.alley,
                corner=facts.corner,
                frontage_ft=facts.cap_frontage_ft,
                street_deg=(),
                lot_width_ft=facts.lot_width_ft,
            )
        return fit

    fit = fitted(facts)
    base = facts

    def screened(fit: Fit) -> tuple[LotFacts, Screening, Screening]:
        facts = base
        doubt_checked = lot_line_buffer_doubt_ft(got) > 0
        if doubt_checked:
            facts = dataclasses.replace(
                facts, parking_setback_doubt_checked=True, parking_setback_doubt_failed=False
            )
        result = screen(got, facts, design, fit, policy=policy, relief=relief, config=config)
        if (doubt_checked or here.layer_id in _REAR_COURT_LAYERS) and _fit_stands(result):
            drawing = _court_drawn(here, design, got, fit, fitter, env, _street_lines(here))
            doubt_failed = doubt_checked and _parking_doubt_drawn_fails(here, got, drawing)
            strip_failed = _sandy_strip_drawn_fails(here, got, drawing)
            short = _rear_court_short(
                here, got, None if drawing is None else drawing.court, front
            )
            if doubt_failed or strip_failed or short:
                facts = dataclasses.replace(
                    facts,
                    parking_setback_doubt_failed=doubt_failed,
                    strip_waived=facts.strip_waived or strip_failed,
                    rear_court_short=short,
                )
                result = screen(
                    got, facts, design, fit, policy=policy, relief=relief, config=config
                )
        if here.corridor_off is not None and _fit_stands(result):
            # The Springwater Corridor's strip is off the envelope; the drawn
            # plan, the drive's run to the street with it, must stand clear
            # of it too (PCC 33.537.130, FOLLOWUPS 58).
            drawing = _court_drawn(here, design, got, fit, fitter, env, _street_lines(here))
            if springwater.breached(here.corridor_off, drawing, here.lot_geom):
                facts = dataclasses.replace(facts, corridor_strip_failed=True)
                result = screen(
                    got, facts, design, fit, policy=policy, relief=relief, config=config
                )
        if "open_space_shape" in result.unchecked:
            # The screen's window could not prove the outdoor square; measure it
            # on the lot's own ground and screen again on the answer.
            square = outdoor_square(here, design, got, fit, fitter, env)
            if square is not None:
                facts = dataclasses.replace(facts, outdoor_square_ft=square)
                result = screen(
                    got, facts, design, fit, policy=policy, relief=relief, config=config
                )
        if (
            "parking_frontage_share" in result.unchecked
            or "parking_frontage_width" in result.unchecked
        ):
            # The zone caps the parking on every street frontage: measure
            # this plan's share (and run in feet) on the drawn plan and
            # screen again on it.
            share = parking_frontage(
                here, streets, design, got, fit, fitter, env, front=front
            )
            if share is not None:
                facts = dataclasses.replace(
                    facts,
                    parking_frontage_share_pct=share[0],
                    parking_frontage_run_ft=share[1],
                    parking_frontage_share_most_pct=share[2],
                    parking_frontage_run_most_ft=share[3],
                )
                result = screen(
                    got, facts, design, fit, policy=policy, relief=relief, config=config
                )
        if (
            "driveway_frontage_share" in result.unchecked
            and facts.drive_street_index is None
            and any(f.code == "MEASURE-DRIVE-STREET" for f in result.flags)
        ):
            # The driveway clears the cap on a longer street and not on the
            # shortest (FOLLOWUPS 100(a)): find the street the drawn drive
            # crosses and screen again on it.
            crossed = drive_street_of(here, streets, design, got, fit, fitter, env)
            if crossed is not None and _same_streets(streets, facts.street_lines_ft):
                facts = dataclasses.replace(facts, drive_street_index=crossed)
                result = screen(
                    got, facts, design, fit, policy=policy, relief=relief, config=config
                )
        if BUILDING_SHARE in result.unchecked and facts.building_frontage_pct is None:
            # The zone asks the building to fill a share of the street
            # frontage (FOLLOWUPS 109): measure this plan's share on the
            # drawn plan and screen again on it.
            bounded = building_frontage_bounded(here, streets, design, got, fit, fitter, env)
            if bounded is not None and not _same_streets(streets, facts.street_lines_ft):
                # Drawn on other streets than the lot's facts name: the shares
                # would be read against the wrong lines and the wrong ranks.
                bounded = None
            if bounded is not None:
                facts = dataclasses.replace(
                    facts, building_frontage_pct=bounded[0], building_frontage_least_pct=bounded[1]
                )
                result = screen(
                    got, facts, design, fit, policy=policy, relief=relief, config=config
                )
        shadow = _if_signed(
            got, facts, design, fit, result, policy=policy, relief=relief, config=config
        )
        return facts, result, shadow

    def refit_on(fitter: Fitter, face_street: bool) -> Callable[[Sequence[Fix] | None], Fit]:
        def refit(menu: Sequence[Fix] | None) -> Fit:
            return fit_for(
                fitter,
                design,
                got,
                placement=False,
                carved_rear_ft=env.rear_cut_ft,
                alley=base.alley,
                corner=base.corner,
                frontage_ft=base.cap_frontage_ft,
                street_deg=_access_deg(here, front),
                menu=menu,
                face_street=face_street,
            )

        return refit

    def reading(fit: Fit, facts: LotFacts, result: Screening, shadow: Screening) -> Screened:
        return Screened(
            lot=here,
            design=design,
            rules=got,
            config=config,
            fit=fit,
            screening=result,
            signed=shadow,
            angles=len(angles),
            step_deg=step_deg,
            envelope=env,
            front_deg=front,
            facts=facts,
            street_edges=streets,
        )

    offered = court_across(design, got, base.alley, corner=base.corner).fixes
    facts, result, shadow = screened(fit)
    fit, facts, result, shadow = _other_fixes(
        fit, facts, result, shadow, screened, refit_on(fitter, False), offered
    )
    chosen = reading(fit, facts, result, shadow)
    if (
        here.front_bearings
        and entrance_unsettled(got, design)
        and door_turned(design, fit, here.front_bearings)
    ):
        # The best fit stands the building turned, its front doors off the
        # street, where nobody has read whether the code allows that
        # (FOLLOWUPS 153): the screen holds that fit out of GREEN. Try the
        # building facing the street too, and keep whichever the map shows
        # better -- the facing one where they tie, since it carries no hold.
        facing = _facing_reading(
            here, design, got, env, base, fitter, screened,
            refit_on(fitter.only(here.front_bearings), True), offered, reading,
        )
        if facing is not None and _shown(facing) <= _shown(chosen):
            chosen = facing
    if here.front_bearings and (
        _frontage_missed(chosen.signed)
        # Or, of a cap on the one front yard, only at the most: the court
        # beside the building may be stood on into the yard by a later step
        # (FOLLOWUPS 319, 32E08BC00602).
        or (_one_front_yard(streets, got) and _frontage_missed(chosen.signed, CheckVerdict.tolerated))
    ):
        # The best fit's court takes more of a street frontage than the code
        # allows. That is one placement, not the lot: a cap miss is RED only
        # where no placement passes (FOLLOWUPS 189 F4, 22E06AD01800). Try
        # the building squared to each street the lot abuts -- its court
        # then behind it from that street -- and keep a reading only where
        # the map shows it better. Each is a whole screen of a real fit, its
        # share measured on its own drawing.
        for bearing in here.front_bearings:
            turned = _facing_reading(
                here, design, got, env, base, fitter, screened,
                refit_on(fitter.only((bearing,)), False), offered, reading,
                angles=(bearing,), face_street=False,
            )
            if turned is not None and _shown(turned) < _shown(chosen):
                chosen = turned
        chosen = cap_deferred(chosen, policy=policy, relief=relief)
    return chosen, whole


#: The checks a parking-frontage cap fails on (:func:`flats.score.screen`):
#: the share, and the same sentence's ceiling in feet.
FRONTAGE_CAPS: frozenset[str] = frozenset({"parking_frontage_share", "parking_frontage_width"})


def _frontage_missed(signed: Screening, verdict: CheckVerdict = CheckVerdict.fails) -> bool:
    """Whether ``signed`` fails a parking-frontage cap, or is within one look
    of failing it (:func:`_over_cap`); or reads it as another ``verdict``."""
    if verdict is CheckVerdict.fails and _over_cap(signed):
        return True
    return any(c.check in FRONTAGE_CAPS and c.verdict is verdict for c in signed.checks)


def _over_cap(signed: Screening) -> bool:
    """Whether ``signed`` counts the parking past a frontage cap, whether that
    is a miss or, within one look of it, a question (``counted``, in
    :mod:`flats.score.screen`)."""
    return any(
        c.check in FRONTAGE_CAPS and c.verdict in (CheckVerdict.fails, CheckVerdict.tolerated) and c.slack < 0
        for c in signed.checks
    )


def _facing_reading(
    here: QuadfitLot,
    design: Design,
    got: ZoneResolution,
    env: Envelope,
    base: LotFacts,
    fitter: Fitter,
    screened: Callable[[Fit], tuple[LotFacts, Screening, Screening]],
    refit: Callable[[Sequence[Fix] | None], Fit],
    offered: Sequence[Fix],
    reading: Callable[[Fit, LotFacts, Screening, Screening], Screened],
    *,
    angles: Sequence[float] | None = None,
    face_street: bool = True,
) -> Screened | None:
    """The lot read with the building's front doors to the street: the fit
    confined to the lot's front bearings, unflipped (``face_street``), its
    court beside the building dropped where no drive reaches it, as
    :func:`_screen_on` does for the free fit. None where it does not fit.
    ``angles`` and ``face_street`` read it at other directions than the
    front bearings, or flipped (the frontage-cap retry, FOLLOWUPS 189 F4)."""
    fit = refit(None)
    if fit.beside and not beside_reaches_street(here, design, got, fit, fitter, env):
        fit = fit_for(
            fitter.only(here.front_bearings if angles is None else angles),
            design,
            got,
            placement=False,
            carved_rear_ft=env.rear_cut_ft,
            alley=base.alley,
            corner=base.corner,
            frontage_ft=base.cap_frontage_ft,
            street_deg=(),
            face_street=face_street,
        )
    if not fit.fits:
        return None
    facts, result, shadow = screened(fit)
    fit, facts, result, shadow = _other_fixes(
        fit, facts, result, shadow, screened, refit, offered
    )
    return reading(fit, facts, result, shadow)


def _other_fixes(
    fit: Fit,
    facts: LotFacts,
    result: Screening,
    shadow: Screening,
    screened: Callable[[Fit], tuple[LotFacts, Screening, Screening]],
    refit: Callable[[Sequence[Fix]], Fit],
    offered: Sequence[Fix],
) -> tuple[Fit, LotFacts, Screening, Screening]:
    """The court's next fix where the one taken fits but fails a rule its
    shape moves (:data:`COURT_SHAPED`) -- a dead end that leaves no outdoor
    square where a deeper aisle would. Each fix the ledger offers after it
    is tried in turn, least paving first; the first that passes every rule
    signed is taken, else the one taken first stands. Every fix tried is
    one the car was seen to use, so a fix taken here is never a court
    nobody drove (Steph 2026-10-03: the least paving the lot holds)."""
    if fit.court_fix is None or fit.beside or fit.column or shadow.triage is Triage.green:
        return fit, facts, result, shadow
    failing = {c.check for c in shadow.checks if c.verdict is CheckVerdict.fails}
    # An L court's other rows are other Ls, which :func:`l_court_next` tries.
    capped = _over_cap(shadow) and fit.court_across_ft is None
    others = COURT_SHAPED | FRONTAGE_CAPS if capped else COURT_SHAPED
    # A court that does not fit was the nearest miss of every fix already.
    if not (failing or capped) or not failing <= others or failing & {"fit_ft", "fit_across_ft"}:
        return fit, facts, result, shadow
    taken = Fix(*fit.court_fix)
    if taken not in offered:
        return fit, facts, result, shadow
    held: tuple[Fit, LotFacts, Screening, Screening] | None = None
    for option in offered[offered.index(taken) + 1 :]:
        other = refit((option,))
        if other.beside or other.court_fix != tuple(option):
            continue
        got = screened(other)
        if got[2].triage is Triage.green:
            return (other, *got)
        # A row that faces less of the street than its cap, where the one
        # taken faces more, stands even on a question: the cap is what failed,
        # and it is a miss only where every row misses it (FOLLOWUPS 345).
        if capped and held is None and not _over_cap(got[2]) and not any(
            c.verdict is CheckVerdict.fails for c in got[2].checks
        ):
            held = (other, *got)
    return (fit, facts, result, shadow) if held is None else held


#: Which of two answers is the worse, for :func:`screen_lot`'s two
#: readings: a definite failure over a question over a path over a pass.
_WORSE: dict[Triage, int] = {Triage.green: 0, Triage.yellow: 1, Triage.unknown: 2, Triage.red: 3}

#: The colour the map shows, worst last (Steph's flag plan, 2026-10-02): a
#: miss is RED whatever path round it the triage still names (FOLLOWUPS 44).
_COLOUR: dict[flag_plan.Colour, int] = {
    flag_plan.Colour.green: 0, flag_plan.Colour.yellow: 1, flag_plan.Colour.red: 2,
}


def _shown(s: Screened) -> tuple[int, int]:
    """How bad one reading's answer is: the colour the map shows it, then
    the triage underneath -- a question over a path over a pass."""
    return _COLOUR[s.signed.colour], _WORSE[s.signed.triage]


def split_zone_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` with the district across the zone line named where its plan
    stands on one (FOLLOWUPS 76(b), Steph 2026-10-14: "first check if the city
    has a rule on this. If no, I would say yellow").

    Every standard was read from the one district the lot screens under. A
    lot in two is answered by its city's rule where it has one
    (:func:`flats.geom.split_zone.governed`: the whole lot in the district
    covering most of it, within a stated distance); otherwise the building,
    its lane and its court are laid over the other districts' ground
    (:func:`flats.geom.split_zone.reached`) and ZONE-SPLIT is raised, naming
    them, with the cite of the rule or the plain statement that none was
    found. A plan that was not drawn, or a lot whose own district the maps
    do not show, reaches every other district: unmeasured is the worst case.
    The colour reads the flag; a red lot keeps it, and only a lot that would
    have been GREEN is moved.
    """
    split = lot.split
    if not split:
        return s
    ruling = split_zones.ruling_for(lot.layer_id)
    if split_zones.governed(split, ruling):
        return s
    plan = s.drawing
    if split.unresolved or plan is None:
        zones = tuple(p.zone for p in split.pieces)
        if split.unresolved and not zones:
            # The lot's own district is not on the maps and nothing else is
            # big enough to name: every plan is in doubt (FOLLOWUPS 201).
            zones = (split_zones.UNMAPPED,)
    else:
        zones = split_zones.reached(split, _plan_shapes(plan))
    if not zones:
        return s
    flag = flag_plan.Flag(
        ZONE_SPLIT,
        flag_plan.LOT,
        CLOSER_LOOK_SPLIT_ZONE,
        source=f"across the line: {', '.join(zones)}; {ruling.says()}",
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_SPLIT_ZONE in x.reasons else (*x.reasons, CLOSER_LOOK_SPLIT_ZONE)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def drawn_edge_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where its plan stands across a traced
    district's line the lot was answered on (FOLLOWUPS 188; ruling
    2026-10-14-split-zones, read the same way as :func:`split_zone_checked`).

    A traced district answers a lot by the share of it inside
    (:func:`flats.geom.drawn.observed_drawn`): 90 % or more is inside, 10 %
    or less outside, and the district's rules were applied (or not) to the
    whole lot. A lot the line cuts between is unanswered and the levers try
    both sides (:func:`_bounded`). What neither reads is a building, lane or
    court standing on the answered lot's other piece -- over the split-zone
    noise line (:data:`flats.geom.drawn.EDGE_MIN_SQFT`) and by more than
    :data:`flats.geom.split_zone.REACH_MIN_SQFT` of plan: there the other
    answer's rules govern ground the plan uses and nothing tested them. That
    lot is YELLOW with DISTRICT-EDGE naming the district, as a plan across a
    zone line is YELLOW with ZONE-SPLIT. A plan that was not drawn reaches
    every such piece: unmeasured is the worst case. Only a lot that would
    have been GREEN is moved.
    """
    edges = lot.drawn_edges
    if not edges:
        return s
    plan = s.drawing
    if plan is None:
        reached = list(edges)
    else:
        import shapely

        shapes = [g if g.is_valid else g.buffer(0) for g in _plan_shapes(plan)]
        shapes = [g for g in shapes if not g.is_empty]
        stood = shapely.union_all(shapes) if shapes else None
        reached = [
            e
            for e in edges
            if stood is not None and stood.intersection(e.geom).area > split_zones.REACH_MIN_SQFT
        ]
    if not reached:
        return s
    across = ", ".join(
        f"{e.condition} ({'outside' if e.inside else 'inside'} the line, {e.sqft:,.0f} sq ft of the lot)"
        for e in reached
    )
    flag = flag_plan.Flag(
        DISTRICT_EDGE,
        flag_plan.LOT,
        CLOSER_LOOK_DISTRICT_EDGE,
        source=f"the plan stands across a traced district's line: {across}",
    )

    def ask(x: Screening) -> Screening:
        reasons = (
            x.reasons
            if CLOSER_LOOK_DISTRICT_EDGE in x.reasons
            else (*x.reasons, CLOSER_LOOK_DISTRICT_EDGE)
        )
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def plan_on_lot_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where its drawn lane or court stands past the
    lot line by more than :data:`PLAN_OFF_LOT_FT` (FOLLOWUPS 201).

    The fit takes a lane and court overlap of the side setback on trust
    (:func:`flats.score.paper.side_yard_lane_overlap_ft`), and the court's
    ground check (FOLLOWUPS 33) reads only the court's run past the window's
    far end; on a through lot the flank can face a street line, so the
    overlap strip lands past it (Portland 1N1E23CB -21200: lane 322 sq ft and
    court 203 sq ft off the lot, GREEN on run 128). Nothing measured the
    drawing against the lot, so this does, last: a GREEN plan whose lane or
    court leaves the lot is YELLOW with MEASURE-PLAN-OFF-LOT, never moved
    toward GREEN, and a red lot keeps its colour (the flag rides along).
    No drawing, a drawing that did not fit, or no lot polygon, is not
    asked: other checks hold those."""
    plan = s.drawing
    geom = lot.lot_geom
    if not plan or not plan.get("fits") or geom is None or geom.is_empty:
        # A plan that did not fit is drawn as far as it goes, past the lot
        # where it must: the fit's own miss answers it.
        return s
    from shapely.geometry import Polygon

    grown = geom.buffer(PLAN_OFF_LOT_FT)
    off: list[str] = []
    for name in ("lane", "court"):
        ring = plan.get(name)
        if not ring or len(ring) < 4:
            continue
        shape = Polygon(ring)
        if not shape.is_valid:
            shape = shape.buffer(0)
        past = shape.difference(grown).area
        if past > PLAN_OFF_LOT_MIN_SQFT:
            off.append(f"{name} {past:,.0f} sq ft")
    if not off:
        return s
    flag = flag_plan.Flag(
        PLAN_OFF_LOT,
        flag_plan.LOT,
        CLOSER_LOOK_PLAN_OFF_LOT,
        source=f"drawn past the lot line by more than {PLAN_OFF_LOT_FT:g} ft: {', '.join(off)}",
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_PLAN_OFF_LOT in x.reasons else (*x.reasons, CLOSER_LOOK_PLAN_OFF_LOT)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def plan_on_carve_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where its drawn building, lane or court stands
    on ground an overlay carve takes off the lot (``carve_wkb``), or where a
    carve touches the lot and nothing fitting was drawn (carve-overlap,
    2026-11-18).

    The fit stands the building inside the envelope less the carve, and the
    court's run behind it on the lot less the carve; the lane and court it
    draws into a side setback (:func:`flats.score.paper.side_yard_lane_overlap_ft`,
    :func:`flats.score.paper.side_yard_court_overlap_ft`) lie outside both and
    were measured against no carve, in any city. Every carve is ground
    "nothing is built or parked on" (:func:`_less_carve`), and the River
    Environmental ruling keeps a lot GREEN only where "the drawn building,
    court and lane sit clear of it" (rulings.yaml
    ``2026-11-18-river-e-clear-stays-green``). So this measures the drawing
    against the carve, last: a GREEN plan with any part more than
    :data:`PLAN_ON_CARVE_FT` onto it is YELLOW with MEASURE-PLAN-ON-CARVE,
    never moved toward GREEN. Only a GREEN is asked (on either reading): a
    YELLOW or RED lot is already held, and leaving it untouched keeps every
    move this check makes a GREEN that lost it. A lot no carve touches is not
    asked. Unlike :func:`plan_on_lot_checked`, a missing or non-fitting
    drawing on a carved GREEN is not passed: nothing showed where the plan
    stands, so nothing showed it clear (unmeasured = the conservative
    answer). The drive from the street to the parking is measured too
    (FOLLOWUPS 206, :func:`_front_drives`): the drawing stops the lane at the
    building's street face, so the run across the front yard (or a side
    yard, where the court is fed from the side) is drawn here, out to the
    street line, and held as the drawn parts are.

    The flag names each carve with no flag twin the lot touches
    (``lot.carved_by``: River "e", Gresham's HSS, Oregon City's NROD,
    Tualatin's no-build wetland, the FEMA floodway, Title 3 in unincorporated
    Multnomah) with what its code asks of a drive across it
    (:data:`flats.rules.resource_overlays.CROSSINGS`): none lets one across by
    right, so the hold stands. Such a carve touching the lot with no carved
    ground measured (``carve_wkb`` empty) is held too: nothing showed the
    plan clear of it."""
    carve = lot.carve
    named = tuple(CROSSING_BY_KEY[k] for k in lot.carved_by if k in CROSSING_BY_KEY)
    uncarved = carve is None or carve.is_empty
    if uncarved and not named:
        return s
    if not _shown_green(s):
        return s
    from shapely.geometry import Polygon

    plan = s.drawing
    on: list[str] = []
    if uncarved:
        on.append("a mapped no-build area touches the lot but no carved ground was measured")
    elif not plan or not plan.get("fits"):
        on.append("no fitting plan drawn")
    else:
        inner = carve.buffer(-PLAN_ON_CARVE_FT)
        for name in ("building", "lane", "court"):
            ring = plan.get(name)
            if not ring or len(ring) < 4 or inner.is_empty:
                continue
            shape = Polygon(ring)
            if not shape.is_valid:
                shape = shape.buffer(0)
            under = shape.intersection(inner).area
            if under > PLAN_ON_CARVE_MIN_SQFT:
                on.append(f"{name} {under:,.0f} sq ft")
        if not inner.is_empty:
            # The drive from the street to the parking, which the drawing
            # does not draw (FOLLOWUPS 206): out to the street line.
            under = max(
                (d.intersection(inner).area for d in _front_drives(s, lot, plan)),
                default=0.0,
            )
            if under > PLAN_ON_CARVE_MIN_SQFT:
                on.append(f"drive {under:,.0f} sq ft")
    if not on:
        return s
    source = f"drawn on carved ground more than {PLAN_ON_CARVE_FT:g} ft in: {', '.join(on)}"
    if uncarved:
        source = ", ".join(on)
    if named:
        source += " -- carved by " + "; ".join(f"{c.words}: {c.asks}" for c in named)
    flag = flag_plan.Flag(PLAN_ON_CARVE, flag_plan.LOT, CLOSER_LOOK_PLAN_ON_CARVE, source=source)

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_PLAN_ON_CARVE in x.reasons else (*x.reasons, CLOSER_LOOK_PLAN_ON_CARVE)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _undrawn(plan: Mapping[str, Any] | None) -> str | None:
    """What a kept drawing lacks for the drawn-plan checks to read it, or
    None where it fits and shows a building and a parking court."""
    if not plan:
        return "no plan drawn"
    if not plan.get("fits"):
        return "no fitting plan drawn"
    lacks = [
        name
        for name, ring in (("building", plan.get("building")), ("parking court", plan.get("court")))
        if not (ring and len(ring) >= 4)
    ]
    return f"no {' or '.join(lacks)} drawn" if lacks else None


def plan_drawn_checked(s: Screened) -> Screened:
    """``s`` held out of GREEN where the drawing it kept is missing, did not
    fit, or shows no building or no parking court (undrawn-greens,
    2026-11-30).

    The checks that read the drawn plan -- the court in a front yard or
    ahead of a building line (:func:`court_in_front_yard`, FOLLOWUPS 142 and
    223), the alley stretch (:func:`court_off_stretch`), the turned door
    (:func:`drawn_door_turned`), the sight areas, the plan on the lot, the
    drive's touch and its lot line -- each pass a lot with nothing fitting
    drawn, so a GREEN there rests on rules nobody read. Run on the colour
    that stands, after them: a lot GREEN on either reading (its triage or
    the map's colour) with such a drawing is YELLOW with
    MEASURE-PLAN-UNDRAWN; a YELLOW or RED lot is not asked. Nothing moves
    toward GREEN."""
    if not _shown_green(s):
        return s
    lacks = _undrawn(s.drawing)
    if lacks is None:
        return s
    flag = flag_plan.Flag(
        PLAN_UNDRAWN,
        flag_plan.LOT,
        CLOSER_LOOK_PLAN_UNDRAWN,
        source=f"{lacks}: the drawn-plan checks were not read",
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_PLAN_UNDRAWN in x.reasons else (*x.reasons, CLOSER_LOOK_PLAN_UNDRAWN)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def corner_radius_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where its drawing stands on the corner a
    street intersection's curb return dedicates (mil-wl-read, 2026-11-29).

    Milwaukie dedicates right-of-way "at the corners of street Intersections
    to accommodate the required turning radii" (MMC 19.708.1.D.3), beyond
    the straight strip each line gives up (:func:`dedicated`), and no fit
    input cuts that rounded corner: :mod:`flats.geom.corner_radius` draws it
    at the dedicated lines. A GREEN whose building stands inside the street
    yard measured from the arc (the deeper of the zone's front and
    street-side yards: which one the arc takes is not read), or whose lane
    or court stands on the dedicated corner, by more than
    :data:`PLAN_ON_CARVE_FT`, is YELLOW with MEASURE-CORNER-RADIUS, never
    moved toward GREEN. A corner lot with no fitting drawing, or no yard
    read, is held too (unmeasured = the conservative answer). A lot whose
    layer states no corner dedication, a lot that is not on a corner, and a
    lot that is not GREEN on either reading are not asked."""
    if not _shown_green(s):
        return s
    rule = corner_radius.rule_for(lot.layer_id)
    if rule is None or lot.lot_geom is None or lot.edges is None:
        return s
    edges = lot.edges
    drule = dedication.rule_of(s.rules) if s.rules is not None else None
    if drule is not None:
        edges = dedicated(edges, s.rules, lot.zone)

    def need_of(e: Any) -> float | None:
        return None if drule is None else _line_need(drule, e, lot.zone)[0]

    found = corner_radius.fillets(lot.lot_geom, edges, rule, need_of, lot.zone)
    if not found:
        return s
    from shapely.geometry import Polygon

    plan = s.drawing
    sb = s.envelope.setbacks if s.envelope is not None else None
    on: list[str] = []
    if not plan or not plan.get("fits"):
        on.append("no fitting plan drawn")
    elif sb is None:
        on.append("no street yard read")
    else:
        yard = max(sb.front_ft, sb.street_side_ft if sb.street_side_ft is not None else sb.front_ft)
        for name in ("building", "lane", "court"):
            ring = plan.get(name)
            if not ring or len(ring) < 4:
                continue
            shape = Polygon(ring)
            if not shape.is_valid:
                shape = shape.buffer(0)
            under = 0.0
            for f in found:
                area = f.barred(yard) if name == "building" else f.ground
                inner = area.buffer(-PLAN_ON_CARVE_FT)
                if not inner.is_empty:
                    under = max(under, shape.intersection(inner).area)
            if under > PLAN_ON_CARVE_MIN_SQFT:
                on.append(f"{name} {under:,.0f} sq ft")
    if not on:
        return s
    radii = sorted({f.curb_radius_ft for f in found})
    flag = flag_plan.Flag(
        CORNER_RADIUS,
        flag_plan.LOT,
        CLOSER_LOOK_CORNER_RADIUS,
        source=(
            f"curb return {'/'.join(f'{r:g}' for r in radii)} ft ({rule.cite}): "
            f"drawn on the dedicated corner or its yard: {', '.join(on)}"
        ),
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_CORNER_RADIUS in x.reasons else (*x.reasons, CLOSER_LOOK_CORNER_RADIUS)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


SPRINGWATER_STRIP = "MEASURE-SPRINGWATER-STRIP"


def springwater_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where the plan it ends on stands in the
    Springwater Corridor's strip (:attr:`QuadfitLot.corridor_off`, PCC
    33.537.130; FOLLOWUPS 58).

    The screen checks the fit's first drawing against the strip
    (:func:`flats.geom.springwater.breached`); the chain after it may stand
    the plan elsewhere (a turned court, the fire route, a flatter spot), and
    a court or lane drawn into a yard lies outside the envelope the strip
    was taken off. So the plan the lot ends on is measured again, last, as
    :func:`plan_on_carve_checked` measures the carve: its building, lane,
    court and the drive out to the street (:func:`_front_drives`). A GREEN
    with any of them more than :data:`flats.geom.springwater.TOL_SQFT` in the
    strip, or with no fitting plan drawn, is YELLOW with
    MEASURE-SPRINGWATER-STRIP (``FACT_UNOBSERVED``: another placement may
    stand clear), never moved toward GREEN. A YELLOW or RED is left as it
    is, and a lot without the strip is not asked."""
    off = lot.corridor_off
    if off is None or off.is_empty:
        return s
    if not _shown_green(s):
        return s
    from shapely.geometry import Polygon

    plan = s.drawing
    on: list[str] = []
    if not plan or not plan.get("fits"):
        on.append("no fitting plan drawn")
    else:
        for name in ("building", "lane", "court"):
            ring = plan.get(name)
            if not ring or len(ring) < 4:
                continue
            shape = Polygon(ring)
            if not shape.is_valid:
                shape = shape.buffer(0)
            under = shape.intersection(off).area
            if under > springwater.TOL_SQFT:
                on.append(f"{name} {under:,.0f} sq ft")
        under = max((d.intersection(off).area for d in _front_drives(s, lot, plan)), default=0.0)
        if under > springwater.TOL_SQFT:
            on.append(f"drive {under:,.0f} sq ft")
    if not on:
        return s
    flag = flag_plan.Flag(
        SPRINGWATER_STRIP,
        flag_plan.LOT,
        FACT_UNOBSERVED,
        source=(
            f"in the Springwater Corridor's {springwater.STRIP_FT:g} ft strip "
            f"({springwater.QUOTE}): {', '.join(on)}"
        ),
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if FACT_UNOBSERVED in x.reasons else (*x.reasons, FACT_UNOBSERVED)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


PLAN_PARKING = "MEASURE-PDX-PLAN-PARKING"
PLAN_RULE = "MEASURE-PDX-PLAN-RULE"
#: Northwest 33.562.240.E: the pod's building counted as meeting D only until
#: the residential exemption ends on 2029-01-01 (Steph 2026-12-07). Severity 2
#: in the registry: below the yellow line, so a GREEN stays GREEN beside it.
NW_ACTIVE_USE_2029 = "PDX-NW-ACTIVE-USE-2029"
NW_ACTIVE_USE_2029_REASON = "PDX_NW_ACTIVE_USE_2029"
#: Hollywood Subdistrict A's single-dwelling prohibition read as not binding
#: the pod, a fourplex under the middle-housing rules (Steph 2026-12-07).
#: Severity 2: below the yellow line.
HOLLYWOOD_FOURPLEX = "PDX-HOLLYWOOD-FOURPLEX"
HOLLYWOOD_FOURPLEX_REASON = "PDX_HOLLYWOOD_FOURPLEX"


def _with_flag(s: Screened, flag: flag_plan.Flag) -> Screened:
    """``s`` with ``flag`` beside both readings' colours (once): the triage
    and the reasons are not touched, so only a flag below the yellow line
    belongs here."""

    def add(x: Screening) -> Screening:
        if any(f.code == flag.code for f in x.flags):
            return x
        return dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def hollywood_fourplex_flagged(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` with PDX-HOLLYWOOD-FOURPLEX on a lot more than a tenth in
    Hollywood Subdistrict A (:func:`flats.geom.pdx_plan_rules.in_hollywood_a`),
    where 33.536.210.B prohibits "Single-Dwelling residential development",
    a phrase 33.910 never defines. Steph 2026-12-07 (rulings.yaml
    ``2026-12-07-hollywood-subdistrict-a-fourplex-green-flag``): the pod is
    read as a fourplex under the middle-housing rules, so the prohibition
    does not bind it, and the lot carries this flag below the yellow line.
    The colour is not touched; whether the lot was released from the
    plan-district hold is :func:`flats.geom.pdx_plan_rules.answers`'."""
    if lot.plan_parking != pdx_plan_rules.HOLLYWOOD or lot.lot_geom is None:
        return s
    if not pdx_plan_rules.in_hollywood_a(lot.lot_geom):
        return s
    return _with_flag(
        s,
        flag_plan.Flag(
            HOLLYWOOD_FOURPLEX,
            flag_plan.LOT,
            HOLLYWOOD_FOURPLEX_REASON,
            source=(
                "Hollywood 33.536.210.B prohibits single-dwelling residential development in "
                "Subdistrict A (or/multnomah/portland/33.536/33.536.210.txt#L5-L6), a phrase 33.910 "
                "never defines; a fourplex on a site divided through a middle housing land division "
                "remains a fourplex (33.910/33.910.030.txt#L807-L809), and an attached house excludes "
                "units on lots so created (#L781): the pod is treated as a fourplex -- confirm with the "
                f"city (Steph, rulings.yaml {pdx_plan_rules.HOLLYWOOD_FOURPLEX_RULING})"
            ),
        ),
    )


def _r_lines(lot: QuadfitLot) -> tuple[tuple[float, float, float, float], ...] | None:
    """The lot's non-street lines an R zone may abut (Powell's 33.567.040
    wall): every rear and side line whose neighbour reading finds an R zone,
    or could not read every point; None where the readings do not line up
    with the edges (every non-street line is then read so)."""
    if lot.edges is None or len(lot.neighbour_lines) != len(lot.edges.edges):
        return None
    got: list[tuple[float, float, float, float]] = []
    for edge, neighbour in zip(lot.edges.edges, lot.neighbour_lines, strict=True):
        if edge.cls not in (EdgeClass.rear, EdgeClass.side) or edge.street_rank is not None:
            continue
        if (
            neighbour is None
            or neighbour.unresolved
            or any(z.upper().startswith(pdx_plan_rules.R_ZONE_PREFIXES) for _, z in neighbour.zones)
        ):
            got.append((edge.x1, edge.y1, edge.x2, edge.y2))
    return tuple(got)


def plan_parking_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where the plan it ends on keeps a vehicle area
    where the Gateway or East Corridor plan district bars it, or nothing was
    drawn to show it clear (:mod:`flats.geom.pdx_plan_parking`; PCC
    33.526.340.C, 33.521.290.C; pdx-plan-measures 2026-12-05).

    Asked of every lot the bridge reads in either district
    (:attr:`QuadfitLot.plan_parking`), the plan as it finally stands: its
    court, lane and the drive out to the street (:func:`_front_drives`),
    against every street line of the lot (front, side street, a through
    lot's far end, a private road a car may come in from) and the MAX
    centrelines. A miss is MEASURE-PDX-PLAN-PARKING (``FACT_UNOBSERVED``:
    another placement, a narrower street, or a building between may clear
    it): a GREEN is YELLOW, a YELLOW or RED keeps its colour and carries the
    flag, never moved toward GREEN. A GREEN with no fitting building and
    court drawn is held too; any other lot without one is left as it is.

    The smaller districts (:mod:`flats.geom.pdx_plan_rules`) are asked the
    same way, each against its own rules, with the lot's alleys and private
    roads passed apart from its street lines (frontage that is not the named
    street); a miss is MEASURE-PDX-PLAN-RULE."""
    district = lot.plan_parking
    if not district:
        return s
    from shapely.geometry import Polygon

    plan = s.drawing
    building = None
    barred: list[str] = []
    if plan and plan.get("fits"):
        ring = plan.get("building")
        if ring and len(ring) >= 4:
            building = Polygon(ring)
            if not building.is_valid:
                building = building.buffer(0)
    on: list[str]
    if building is None or not plan or not plan.get("court") or len(plan["court"]) < 4:
        if not _shown_green(s):
            return s
        on = ["no fitting building and court drawn"]
    else:
        parts: list[tuple[str, Any]] = []
        for name in ("court", "lane"):
            ring = plan.get(name)
            if not ring or len(ring) < 4:
                continue
            shape = Polygon(ring)
            parts.append((name, shape if shape.is_valid else shape.buffer(0)))
        parts.extend(("drive", d) for d in _front_drives(s, lot, plan))
        lines: list[tuple[float, float, float, float]] = []
        for edges in (s.lot.edges, getattr(s, "street_edges", None)):
            if edges is None:
                continue
            for e in edges.edges:
                line = (e.x1, e.y1, e.x2, e.y2)
                if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley and line not in lines:
                    lines.append(line)
        if district in pdx_plan_parking.NAMES:
            alley = any(
                e.alley
                for edges in (s.lot.edges, getattr(s, "street_edges", None))
                if edges is not None
                for e in edges.edges
            )
            barred = pdx_plan_parking.barred(
                district, building, parts, tuple(lines), alley=alley, private_road=bool(lot.access)
            )
            lines.extend(a for a in lot.access if a not in lines)
            on = pdx_plan_parking.misses(district, lot.lot_geom, building, parts, tuple(lines))
        else:
            other: list[tuple[float, float, float, float]] = []
            for edges in (s.lot.edges, getattr(s, "street_edges", None)):
                if edges is None:
                    continue
                for e in edges.edges:
                    line = (e.x1, e.y1, e.x2, e.y2)
                    if e.alley and line not in other:
                        other.append(line)
            other.extend(a for a in lot.access if a not in other and a not in lines)
            barred = pdx_plan_rules.barred(district, building, parts, tuple(lines), tuple(other))
            floor = float(s.design.ground_sqft) * float(s.design.stories)
            on = pdx_plan_rules.misses(
                district,
                lot.lot_geom,
                building,
                parts,
                tuple(lines),
                tuple(other),
                floor,
                zone=lot.zone,
                edges=s.lot.edges,
                drawing=plan,
                r_lines=_r_lines(lot),
                on=_WORKER.get("law_on"),
            )
            if (
                district == pdx_plan_rules.NORTHWEST
                and pdx_plan_rules.nw_parking_fronts(lot.lot_geom, tuple(lines))
                and pdx_plan_rules.nw_excused(_WORKER.get("law_on"))
                and not pdx_plan_rules.nw_parking_misses(
                    building, parts, pdx_plan_rules.nw_parking_fronts(lot.lot_geom, tuple(lines))
                )
            ):
                s = _with_flag(
                    s,
                    flag_plan.Flag(
                        NW_ACTIVE_USE_2029,
                        flag_plan.LOT,
                        NW_ACTIVE_USE_2029_REASON,
                        source=(
                            "Northwest 33.562.240.E.1: surface parking must be separated from the main "
                            "street or streetcar frontage by buildings meeting the ground floor active use "
                            "standard (12 ft floor to structure), and the pod's building counts only because "
                            "development with a residential use is exempt from it until January 1, 2029 "
                            "(or/multnomah/portland/33.562.txt#L301-L304,L314-L316; Steph, rulings.yaml "
                            f"{pdx_plan_rules.NW_EXCUSED_RULING}); the parking is drawn behind the building"
                        ),
                    ),
                )
    if barred:
        if district in pdx_plan_parking.NAMES:
            name_of, quote_of = pdx_plan_parking.NAMES[district], pdx_plan_parking.QUOTES[district]
        else:
            name_of = pdx_plan_rules.NAMES.get(district, district)
            quote_of = pdx_plan_rules.QUOTES.get(district, "")
        ruled = (
            pdx_plan_parking.STEPH_RULING
            if district == pdx_plan_parking.GATEWAY
            else pdx_plan_parking.SAME_AS_GATEWAY
        )
        if district == pdx_plan_parking.EAST_CORRIDOR:
            quote_of += "; a straight driveway as C.3.b grants is not counted (33.521.txt#L332-L336)"
        bind = flag_plan.Bind(
            PDX_PLAN_VEHICLE_AREA,
            float(len(barred)),
            0.0,
            -float(len(barred)),
            source=(
                f"{name_of}: vehicle areas are not allowed between the building and the street "
                f"({quote_of}), a drive or lane past the building's side read as between (Steph, rulings.yaml "
                f"{ruled}); one street frontage, no alley, no private road, so every placement is barred: "
                f"{'; '.join(dict.fromkeys(barred))}"
            ),
        )

        def red(x: Screening) -> Screening:
            if any(b.check == PDX_PLAN_VEHICLE_AREA for b in x.binds):
                return x
            reasons = x.reasons if PDX_PLAN_VEHICLE_AREA in x.reasons else (*x.reasons, PDX_PLAN_VEHICLE_AREA)
            return dataclasses.replace(x, triage=Triage.red, binds=(*x.binds, bind), reasons=reasons)

        s = dataclasses.replace(s, screening=red(s.screening), signed=red(s.signed))
    if not on:
        return s
    if district in pdx_plan_parking.NAMES:
        flag = flag_plan.Flag(
            PLAN_PARKING,
            flag_plan.LOT,
            FACT_UNOBSERVED,
            source=(
                f"{pdx_plan_parking.NAMES[district]} keeps vehicle areas from between the building and "
                f"any street and from within {pdx_plan_parking.BAN_FT:g} ft of a light rail alignment "
                f"({pdx_plan_parking.QUOTES[district]}): {'; '.join(dict.fromkeys(on))}"
            ),
        )
    else:
        flag = flag_plan.Flag(
            PLAN_RULE,
            flag_plan.LOT,
            FACT_UNOBSERVED,
            source=(
                f"{pdx_plan_rules.NAMES.get(district, district)} "
                f"({pdx_plan_rules.QUOTES.get(district, '')}): {'; '.join(dict.fromkeys(on))}"
            ),
        )

    def ask(x: Screening) -> Screening:
        if any(f.code == flag.code for f in x.flags):
            return x
        reasons = x.reasons if FACT_UNOBSERVED in x.reasons else (*x.reasons, FACT_UNOBSERVED)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def levee_review_checked(s: Screened, lot: QuadfitLot, area: Any = None) -> Screened:
    """``s`` held out of GREEN where its drawn building stands inside the
    drainage districts' 100 ft levee review area (Steph 2026-11-28,
    rulings.yaml ``2026-11-28-levee-review-zone-yellow``: "Yellow for a
    look").

    The Columbia River and Columbia Slough levees are run by the drainage
    districts (MCDD and its three sister districts, now the Urban Flood
    Safety and Water Quality District), whose own rules -- not the city's
    code -- review development within 100 ft of a levee, and those rules
    could not be read (pdx-flood-left, 2026-11-28). So a building drawn in
    that area is a closer look: YELLOW with LEVEE-REVIEW-ZONE, never RED and
    never moved toward GREEN; a lot already YELLOW or RED keeps its colour
    and the flag rides along. ``area`` is the buffer
    (:data:`LEVEE_REVIEW_FILE` when None). A lot the area does not reach
    (less the usual 0.5 ft rim, :func:`flats.geom.drawn.touches_area`) is
    not asked. On a lot it reaches, a missing or non-fitting drawing is
    held too: nothing showed the building clear of it (unmeasured = the
    conservative answer)."""
    geom = lot.lot_geom
    if geom is None or geom.is_empty:
        return s
    if area is None:
        area = load_area(LEVEE_REVIEW_FILE)
    if not touches_area(geom, area):
        return s
    from shapely.geometry import Polygon

    plan = s.drawing
    ring = plan.get("building") if plan and plan.get("fits") else None
    if ring and len(ring) >= 4:
        shape = Polygon(ring)
        if not shape.is_valid:
            shape = shape.buffer(0)
        if not shape.intersects(area):
            return s
        inside = shape.intersection(area).area
        where = f"the drawn building stands {inside:,.0f} sq ft inside it"
    else:
        where = "no fitting building drawn on a lot it reaches"
    flag = flag_plan.Flag(
        LEVEE_REVIEW,
        flag_plan.LOT,
        CLOSER_LOOK_LEVEE_REVIEW,
        source=(
            "within the drainage districts' 100 ft levee review area (Portland Maps "
            f"PPD_Flood_and_Natural_Resources/13): {where}"
        ),
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_LEVEE_REVIEW in x.reasons else (*x.reasons, CLOSER_LOOK_LEVEE_REVIEW)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


BACK_LOT = "BACK-LOT-STANDARDS"
#: The places whose code writes standards for a back lot, a lot with no
#: frontage on a public street, that no field holds: (cite, the definition's
#: quote, the standards' quote). Milwaukie MMC 19.201 "Back lot" means "a lot
#: that does not have frontage on a public street, typically accessed via an
#: easement over another property" (19/19.201.txt#L362), and 19.504.6.C
#: holds one to 20 ft front and rear yards for middle housing, 10 ft side
#: yards, a driveway paved 14 to 20 ft and an access easement 6 ft wider
#: than the drive its whole length (19.504/19.504.6.txt#L80-L110); the
#: easement is on other land and nothing measures it, and the yards are not
#: the zone's (lane cards-live-clack, 2026-12-10).
BACK_LOT_CODES: dict[str, tuple[str, str, str]] = {
    "or/clackamas/milwaukie": (
        "Milwaukie MMC 19.504.6.C, back lots: front and rear yards 20 ft for middle housing, side "
        "yards 10 ft, a driveway paved at least 14 ft and at most 20 ft wide, and an access "
        "easement at least 6 ft wider than the driveway throughout its length",
        "or/clackamas/milwaukie/19/19.201.txt#L362",
        "or/clackamas/milwaukie/19.504/19.504.6.txt#L80-L110",
    ),
}


def back_lot_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where the lot is a back lot
    (:attr:`QuadfitLot.back_lot`, every street line a private road or drive)
    in a place whose code writes back-lot standards no field holds
    (:data:`BACK_LOT_CODES`): YELLOW with BACK-LOT-STANDARDS, never RED on
    this alone; a lot already YELLOW or RED keeps its colour and the flag
    rides along. The lot was screened on the ordinary yards (the private
    drive read as its street, rulings.yaml
    2026-11-28-private-drive-is-the-street-for-doors), and the access
    easement the code sizes off the drive is on land nothing measures."""
    code = BACK_LOT_CODES.get(str(lot.layer_id or ""))
    if code is None or not lot.back_lot:
        return s
    cite, defined, quote = code
    flag = flag_plan.Flag(
        BACK_LOT,
        flag_plan.LOT,
        FACT_UNOBSERVED,
        source=(
            f"every street line of the lot is a private road or drive, so it has no frontage on a "
            f"public street ({defined}); {cite} ({quote}): screened on the ordinary yards, and the "
            f"easement is not measured"
        ),
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if FACT_UNOBSERVED in x.reasons else (*x.reasons, FACT_UNOBSERVED)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


PRIVATE_STREET_HOMES = "PRIVATE-STREET-HOMES"


def private_street_homes_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where every street line of the lot is private
    (:attr:`QuadfitLot.private_street_only`) in a place whose code caps the
    homes a private street may serve (``flats/config/private_street_homes.yaml``;
    West Linn CDC 48.030(D): five or more single-family homes take a public
    street, waivable only by variance). The pod's four homes plus any one home
    already on the street reach five; how many the street serves is not
    measured, and whether the code reaches a street already platted turns on
    the land division chapter, which is not stored. YELLOW with
    PRIVATE-STREET-HOMES, never RED on this alone; a lot already YELLOW or RED
    keeps its colour and the flag rides along (fg6 leftovers, 2026-12-12)."""
    place = private_street.place_for(lot.layer_id)
    if place is None or not lot.private_street_only:
        return s
    flag = flag_plan.Flag(
        PRIVATE_STREET_HOMES,
        flag_plan.LOT,
        FACT_UNOBSERVED,
        source=(
            f"every street line of the lot is a private road or runs on a private lot (a tract); "
            f"{place.section} ({place.quote}) makes access to more than {place.max_homes_on_private} "
            f"single-family homes ({place.single_family}) a public street, waivable only by variance: "
            f"the pod's four plus any home already on the street reach it. How many homes the street "
            f"serves is not measured, and whether the rule reaches a street already platted "
            f"({place.reaches}) is not read"
        ),
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if FACT_UNOBSERVED in x.reasons else (*x.reasons, FACT_UNOBSERVED)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def pocket_city_code_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where the lot is a ``zone: map`` pocket
    (:attr:`QuadfitLot.map_pocket`): land a city annexed that keeps the
    county's zoning, measured under the county's district.

    The city is where the lot lies, and its code may replace part of the
    county's on such land -- Beaverton BDC 10.40.1: the city "shall enforce
    the zoning regulations of the former jurisdiction ... except that the
    provisions of Chapters 30 through 80 of this Code shall supersede
    comparable provisions" (10.40.txt L1-L4), the doubt the WAcnty ruling
    names and leaves unruled. Which of the city's parking and design
    figures give way is not read, so the county's numbers alone never make
    the lot GREEN: YELLOW with POCKET-CITY-CODE, never RED on this alone, a
    lot already YELLOW or RED keeps its colour and the flag rides along
    (pockets-measure, 2026-11-30)."""
    if not lot.map_pocket:
        return s
    flag = flag_plan.Flag(
        POCKET_CITY_CODE,
        flag_plan.LOT,
        CLOSER_LOOK_POCKET_CITY_CODE,
        source=f"measured under {lot.layer_id} {lot.zone}; the map of {lot.map_pocket} names no district",
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_POCKET_CITY_CODE in x.reasons else (*x.reasons, CLOSER_LOOK_POCKET_CITY_CODE)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _front_drives(s: Screened, lot: QuadfitLot, plan: Mapping[str, Any]) -> tuple[Any, ...]:
    """The drive runs ``plan`` needs from a street to its parking, on the lot
    (:func:`flats.fit.front_drive.corridors`): the lot's own lines extend a
    lot polygon that stops short of the street line, and the street lines,
    alleys and any private road are where a car may come in. A drive meets
    one of them across its whole width, routed over the lot where no straight
    run does (drive-to-side-line, 2026-12-06), as wide as the drawn lane, or
    where none is drawn the drive :func:`flats.score.paper.drive_width` asks."""
    from flats.fit.front_drive import corridors

    own = pdx_behind.drives_of(plan)
    if own is not None:
        # The court stood behind the building from every street: its one
        # drive, proven (:mod:`flats.ingest.pdx_behind`).
        return own
    return corridors(plan, lot.lot_geom, angle_deg=s.fit.angle_deg, **_drive_lines(s, lot))


def drive_needs_route(s: Screened, lot: QuadfitLot) -> bool:
    """Whether ``s``'s drive has to be routed over the lot: its way in is not
    drawn, and no straight run of it meets a street line across its width
    (:func:`flats.fit.front_drive.straight`)."""
    from flats.fit.front_drive import straight

    plan = s.drawing or {}
    if plan.get(side_drive.KEY) or not plan.get("fits"):
        return False
    return not straight(plan, lot.lot_geom, angle_deg=s.fit.angle_deg, **_drive_lines(s, lot))


def _drive_lines(s: Screened, lot: QuadfitLot) -> dict[str, Any]:
    """What :func:`flats.fit.front_drive.corridors` reads of the lot: all
    its classified lines, the ones a car may come in from (street lines,
    alleys, a private road) and the drive's width where no lane is drawn."""
    edges = getattr(s, "street_edges", None) or lot.edges
    lines = () if edges is None else tuple((e.x1, e.y1, e.x2, e.y2) for e in edges.edges)
    streets = () if edges is None else tuple(
        (e.x1, e.y1, e.x2, e.y2)
        for e in edges.edges
        if e.alley or e.cls in (EdgeClass.front, EdgeClass.street_side)
    )
    streets = streets + tuple(lot.access)
    wide = drive_width(s.rules, s.design.parking.lane_width_ft) or None
    return {"lines": lines, "streets": streets, "width_ft": wide}


DRIVE_NO_STREET = "ACCESS-DRIVE-NO-STREET"
#: Steph 2026-12-07 (FOLLOWUPS 245 q27): parking no drive reaches, with the
#: building placed as the fit placed it, is RED, not a closer look.
DRIVE_NO_STREET_RULING = "2026-12-07-no-drive-as-placed-red"


def drive_street_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` failed where no drive reaches the drawn parking from a street
    (drive-to-side-line, 2026-12-06; RED since Steph 2026-12-07).

    The drive is drawn as :func:`_front_drives` draws it: the lane run on
    straight where its whole width meets a street line (a street, an alley
    or a private road a car may come in from), else routed over the lot,
    clear of the building, as wide as the drawn lane or the drive the code
    asks (:func:`flats.fit.front_drive.reaches_street`). Where neither
    reaches one -- a flag lot's pole narrower than the drive, a lane boxed
    in a corner by a skewed side line -- the parking as drawn has no way in,
    and the lot fails :data:`flats.score.screen.DRIVE_NO_STREET_CHECK`: RED on
    both readings (Steph 2026-12-07, rulings.yaml
    ``2026-12-07-no-drive-as-placed-red``; it was the YELLOW hold
    ACCESS-DRIVE-NO-STREET from 2026-12-06). Asked, as the hold was, only of
    a GREEN (on either reading) with a fitting drawing and street lines
    known: a GREEN with no drawing is MEASURE-PLAN-UNDRAWN's, and
    ``reaches_street`` answers None (nothing asked) where no street line is
    known. A YELLOW or RED on both readings is left as it is. Never moves a
    lot toward GREEN."""
    from flats.fit.front_drive import DRIVE_FT, _poly, _width, reaches_street

    if not _shown_green(s):
        return s
    plan = s.drawing
    if not plan or not plan.get("fits"):
        return s
    lines = _drive_lines(s, lot)
    got = reaches_street(plan, lot.lot_geom, angle_deg=s.fit.angle_deg, **lines)
    if got is not False:
        return s
    building = _poly(plan.get("building"))
    drawn = _width(_poly(plan.get("lane")), building) if building is not None else None
    wide = round(drawn or lines["width_ft"] or DRIVE_FT, 1)
    bind = flag_plan.Bind(
        DRIVE_NO_STREET_CHECK,
        0.0,
        wide,
        -wide,
        source=(
            f"no drive {wide:g} ft wide (the plan's lane, else the drive the code asks) runs from the "
            "drawn parking to a street, alley or private road line over the lot, clear of the building "
            "and the neighbours' lines, with the building placed as the fit placed it: the parking has no "
            f"way in (Steph, rulings.yaml {DRIVE_NO_STREET_RULING})"
        ),
    )

    def red(x: Screening) -> Screening:
        if x.triage is Triage.red and any(b.check == DRIVE_NO_STREET_CHECK for b in x.binds):
            return x
        reasons = x.reasons if DRIVE_NO_STREET_CHECK in x.reasons else (*x.reasons, DRIVE_NO_STREET_CHECK)
        binds = x.binds if any(b.check == DRIVE_NO_STREET_CHECK for b in x.binds) else (*x.binds, bind)
        return dataclasses.replace(x, triage=Triage.red, binds=binds, reasons=reasons)

    return dataclasses.replace(s, screening=red(s.screening), signed=red(s.signed))


DRIVE_SPOT = "ACCESS-DRIVEWAY-SPACING-UNREAD"


def drive_spot_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where the lot's driveway spacing clears, but
    not where the drawn drive meets the street line (rel24 move read,
    finding 1; rel25 read; fg-drive-spot-313).

    The spacing reading clears a lot where some spot on some frontage keeps
    the code's distances (:func:`flats.geom.driveway_spacing.read_lot`); a
    frontage a street runs beside for only part of its length is read on
    that stretch alone (:func:`flats.geom.driveway_spacing.partial_reading`,
    lane proposal 2026-12-19-driveway-spacing-part-frontage: "the driveway's
    spot must lie on it"), as a lot line running past a street's end is cut
    back to the part beside the street (:func:`flats.geom.driveway_spacing.trim_end_runs`).
    That clear holds only for a drive placed where it clears. So on a lot
    whose reading clears, the drives the drawn plan may mean from a street to
    its parking -- the moved corner plan's ``drive``, else the lane or the
    court run out to a street line (:func:`_front_drives`) -- are read where
    they meet the street line (:func:`flats.geom.driveway_spacing.span_clear`):
    on a frontage that reads clear, the drive's width must lie on the lines
    (or the stretch) it was read on and keep every distance recorded there;
    on a frontage that does not read clear it does not stand. A drive meeting
    no frontage the spacing read (an alley) stands only where a whole
    frontage reads clear. The lot stands where one drive does at every line
    it meets (a court behind the building may be fed out either side: either
    serves). Else, or with no drive drawn, it is YELLOW on
    DRIVEWAY_SPACING_UNREAD, never RED on this alone, never moved toward
    GREEN. No mirrored plan is tried here (the searches that stand a plan
    elsewhere run this pass on each spot they try); YELLOW is the cautious
    answer, and :mod:`flats.ingest.drive_elsewhere` looks for another plan
    once the whole screen is done. A lot whose reading does not clear, or not
    shown GREEN, is not asked.

    Then, in every place, a plan none of whose drives stands clear of a state
    highway is YELLOW too (:func:`flats.ingest.state_highway.hold`). That is
    asked too of a plan an unanswered fact alone holds YELLOW: each answer
    stops at the same highway, so :func:`_bounded` could not clear the fact,
    and the row would show the fact and never the highway."""
    if not _shown_green(s) and not (lot.state_highway_at and _green_once_bounded(s)):
        return s
    off = drive_spot_missed(s, lot, highways=False)
    if not off:
        opens = drive_spot_missed(s, lot) if lot.state_highway_at else ()
        return state_highway.hold(s, opens) if opens else s
    flag = flag_plan.Flag(
        DRIVE_SPOT,
        flag_plan.LOT,
        screen_mod.DRIVEWAY_SPACING_UNREAD,
        source=(
            "the driveway spacing clears only at spots the drawn plan's drive does not stand on (another "
            "frontage, another stretch of the frontage -- a street beside part of it, "
            f"{driveway_spacing.PARTIAL_RULING}, or a lot line past a street's end -- or too near an "
            "intersection): "
            + "; ".join(dict.fromkeys(off))
        ),
    )

    def ask(x: Screening) -> Screening:
        code = screen_mod.DRIVEWAY_SPACING_UNREAD
        reasons = x.reasons if code in x.reasons else (*x.reasons, code)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed), drive_held=True)


def drive_spot_missed(
    s: Screened, lot: QuadfitLot, lets: Callable[[Any], bool] | None = None, *, highways: bool = True
) -> tuple[str, ...]:
    """Why no drive of ``s``'s plan stands where ``lot``'s driveway spacing
    clears (:func:`drive_spot_checked`), off every state highway
    (``highways`` False: the spacing alone), in words; empty where one does,
    or where neither is asked.
    ``lets`` is asked of each place a drive meets a street line too: False
    where the code sends the drive to another street
    (:func:`flats.ingest.drive_elsewhere.street_lets`).

    The drive the row shows must stand as well as the one the checks read:
    where the planted strip's drive was routed over the lot
    (:data:`STRIP_ROUTE_KEY`), :func:`shown_drawing` puts that route in the
    drive's place, and it may meet the street somewhere else (FOLLOWUPS
    318)."""
    state = tuple(lot.state_highway_at) if highways else ()
    if not state and not driveway_spacing.spot_asked(tuple(lot.driveway_spacing_at or ())):
        return ()
    off = _drive_spot_missed_on(s, lot, s.drawing, lets, state)
    if not off and s.drawing and STRIP_ROUTE_KEY in s.drawing:
        off = _drive_spot_missed_on(s, lot, shown_drawing(s.drawing), lets, state)
    return off


def _drive_spot_missed_on(
    s: Screened,
    lot: QuadfitLot,
    plan: Mapping[str, Any] | None,
    lets: Callable[[Any], bool] | None = None,
    state: Sequence[state_highway.HighwayAt] = (),
) -> tuple[str, ...]:
    """:func:`drive_spot_missed` of one drawing."""
    import shapely
    from shapely.geometry import LineString, Polygon

    each = tuple(lot.driveway_spacing_at or ())
    spaced = driveway_spacing.spot_asked(each)
    whole_clear = any(got[1] == driveway_spacing.CLEAR and not (len(got) > 3 and got[3]) for got in each)
    lines = _drive_lines(s, lot)
    off: list[str] = []
    runs: tuple[Any, ...] = ()
    if plan and plan.get("fits"):
        ring = plan.get(side_drive.KEY)
        if ring and len(ring) >= 4:
            shape = Polygon(ring)
            runs = (shape if shape.is_valid else shape.buffer(0),)
        else:
            runs = _front_drives(s, lot, plan)
    if not plan or not plan.get("fits"):
        off.append("no fitting plan drawn")
    elif not runs or not lines["streets"]:
        off.append("no drive drawn from the parking to a street line")
    else:
        from flats.fit.front_drive import DRIVE_FT, LINE_FT, _poly, _width

        street = shapely.union_all([LineString(((a, b), (c, d))) for a, b, c, d in lines["streets"]])
        building = _poly(plan.get("building"))
        lane_w = _width(_poly(plan.get("lane")), building) if building is not None else None
        wide = max(lane_w or lines["width_ft"] or DRIVE_FT, driveway_spacing.PASS_APRON_FT)
        for run in runs:
            mouth = shapely.line_merge(street.intersection(run.buffer(LINE_FT)))
            parts = [g for g in shapely.get_parts(mouth) if g.geom_type == "LineString" and g.length >= 1.0]
            if not parts:
                off.append("a drive meets no street line")
                continue
            missed: list[str] = []
            for part in parts:
                highway = state_highway.met(state, part)
                if highway is not None:
                    missed.append(f"a drive meets the lot line {part.length:.0f} ft wide on {highway}")
                    continue
                got = driveway_spacing.span_clear(each, part, wide) if spaced else True
                if lets is not None and not lets(part):
                    missed.append("a drive meets a street the code does not send it to")
                    continue
                if got is True or (got is None and whole_clear):
                    continue
                front = driveway_spacing.frontage_of(each, part)
                c = part.interpolate(0.5, normalized=True)
                where = (
                    "on no frontage the spacing read" if front is None
                    else f"on a frontage whose spacing reads {front[1]}" if front[1] != driveway_spacing.CLEAR
                    else "where the frontage read clear does not hold it with its distances"
                )
                missed.append(f"a drive meets the lot line {part.length:.0f} ft wide at ({c.x:.0f}, {c.y:.0f}) {where}")
            if not missed:
                return ()
            off.extend(missed)
    return tuple(off)


STREET_THROUGH = "MEASURE-STREET-THROUGH-LOT"


def street_through_checked(s: Screened, lot: QuadfitLot, streets: Any) -> Screened:
    """``s`` held out of GREEN where a street centreline runs through the lot
    within reach of the drawn building, lane or court (rel11 move read G2,
    :func:`flats.geom.street_through.crossings`).

    Clackamas unincorporated 21E11AB01100 (R7) went GREEN on rel11 with WALTER
    (RLIS TYPE 1500) running 160 ft through the lot and the drawn court
    25.8 ft from it: the lot is probably cut by a road it does not own, so
    the plan may stand on road land. A GREEN (on either reading) so placed is
    YELLOW with MEASURE-STREET-THROUGH-LOT, naming the street, never moved
    toward GREEN; a GREEN with no fitting drawing and such a street through
    it is held too (nothing showed the plan clear of it). Only a GREEN is
    asked, as :func:`plan_on_carve_checked` asks: a YELLOW or RED lot is
    already held. ``streets`` None (no centrelines loaded) asks nothing."""
    if streets is None or lot.lot_geom is None or lot.lot_geom.is_empty:
        return s
    if flag_plan.Colour.green not in (s.screening.colour, s.signed.colour):
        return s
    from shapely.geometry import Polygon

    from flats.geom import street_through

    plan = s.drawing
    shapes: list[Any] = []
    if plan and plan.get("fits"):
        for name in ("building", "lane", "court"):
            ring = plan.get(name)
            if not ring or len(ring) < 4:
                continue
            shape = Polygon(ring)
            shapes.append(shape if shape.is_valid else shape.buffer(0))
    got = street_through.crossings(lot.lot_geom, _street_lines(lot), shapes or None, streets)
    if not got:
        return s
    said = "; ".join(c.words() for c in got[:3])
    if not shapes:
        said = f"no fitting plan drawn; {said}"
    flag = flag_plan.Flag(STREET_THROUGH, flag_plan.LOT, CLOSER_LOOK_STREET_THROUGH_LOT, source=said)

    def ask(x: Screening) -> Screening:
        reasons = (
            x.reasons
            if CLOSER_LOOK_STREET_THROUGH_LOT in x.reasons
            else (*x.reasons, CLOSER_LOOK_STREET_THROUGH_LOT)
        )
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))



ROW_WIDTH_UNREAD = "MEASURE-ROW-WIDTH-UNREAD"


def row_width_unread_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` held out of GREEN where the lot's code takes a right-of-way
    dedication on its street lines at building permit and a line's width
    cannot be read (:func:`flats.geom.dedication.widths_unread`; Wilsonville,
    lane pws-gw, coordinator 2026-11-29).

    The city's own streets take the width their class's drawings print
    (:func:`dedicated`). A street line -- front or street side, no alley --
    that the city's class map does not read (no class, or a state, county or
    private road the map is kept from) or that runs on a private road has a
    strip nothing held measures: a GREEN (on either reading) with one is
    YELLOW with MEASURE-ROW-WIDTH-UNREAD, and so is one whose lines are
    unread. A lot whose every street line is read is untouched; a YELLOW or
    RED lot is already held; nothing moves toward GREEN.

    Where the widest strip bounds every street the city owns
    (:func:`flats.geom.dedication.owned_bound`; Forest Grove, fg-street-width
    2026-12-14), a public line whose class is unread but which the owner map
    reads as the city's is not held: it already gives up the widest strip
    (:func:`dedicated`)."""
    held = dedication.widths_unread(lot.layer_id)
    if held is None:
        return s
    if flag_plan.Colour.green not in (s.screening.colour, s.signed.colour):
        return s
    key, words = held
    owned = dedication.owned_bound(lot.layer_id)
    edges = lot.edges
    if edges is not None:
        lines = [
            e
            for e in edges.edges
            if not e.alley
            and e.cls in (EdgeClass.front, EdgeClass.street_side)
            and (
                e.road_private
                or (
                    dict(e.road_classes).get(key) is None
                    and (owned is None or dict(e.road_classes).get(owned[0]) != owned[1])
                )
            )
        ]
        if not lines:
            return s
        said = f"{words}; {len(lines)} such street line(s)"
    else:
        said = f"{words}; the lot's lines are unread"
    flag = flag_plan.Flag(ROW_WIDTH_UNREAD, flag_plan.LOT, CLOSER_LOOK_ROW_WIDTH_UNREAD, source=said)

    def ask(x: Screening) -> Screening:
        reasons = (
            x.reasons
            if CLOSER_LOOK_ROW_WIDTH_UNREAD in x.reasons
            else (*x.reasons, CLOSER_LOOK_ROW_WIDTH_UNREAD)
        )
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


EDGE_SAG = "EDGE-SAG"
DEDICATION_JOG = "DEDICATION-JOG"
#: A bow above this marks a lot. Zero: any widening can re-place a plan --
#: six of the eleven Fix 5 GREEN gains on the rel11 bound bowed only 0.0001 to
#: 0.005 ft (1N1E09DA -00500: 0.00013 ft), and the no-sag re-run kept each
#: one's old plan. On the rel11 lots 196,874 of 430,854 bow at all.
EDGE_SAG_MARK_FT = 0.0
#: Feet a drawn building may stand off the envelope and still be inside it:
#: the drawing's rings are rounded to a tenth of a foot.
IN_ENVELOPE_TOL_FT = 0.1


def _plan_held(s: Screened) -> bool:
    """Whether ``s``'s drawn plan fits, stands on the lot (no
    MEASURE-PLAN-OFF-LOT on either reading) and its building inside the
    envelope it was fitted on."""
    plan = s.drawing
    if not plan or not plan.get("fits") or s.envelope is None or s.envelope.geom is None:
        return False
    if any(f.code == PLAN_OFF_LOT for r in (s.screening, s.signed) for f in r.flags):
        return False
    ring = plan.get("building")
    if not ring or len(ring) < 4:
        return False
    from shapely.geometry import Polygon

    body = Polygon(ring)
    if not body.is_valid:
        body = body.buffer(0)
    return bool(s.envelope.geom.buffer(IN_ENVELOPE_TOL_FT).covers(body))


def marks_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` with records, below the yellow line, that name the lane a bound
    move came from where the row would otherwise carry none (rel11 move read
    G1). The colour, the triage and the reasons are not touched.

    * EDGE-SAG: the lot's yard strips were widened by its own line's bow
      inside a traced edge (FOLLOWUPS 205, gap-fixes Fix 5:
      :func:`flats.geom.envelope.edge_sags`), by more than
      :data:`EDGE_SAG_MARK_FT`; bounds 0 to the largest bow, feet. On a lot
      GREEN on either reading it is raised only where the drawn plan stands
      on the lot and its building inside the envelope (:func:`_plan_held`):
      a GREEN gained on a plan the bow re-placed is attributable to Fix 5
      only so, and a GREEN without the mark is read by hand.
    * DEDICATION-JOG: a street line's half-width was read with the street
      across it where the centreline stood on the lot's side of a jog but
      off the lot (FOLLOWUPS 158, false-reds-194 Fix C;
      :attr:`QuadfitLot.road_jogs`); bounds the number of lines so read.
      Only on an envelope FLATS cut, the only one the strip is cut from."""
    if s.envelope is None or s.envelope.source != "flats":
        return s
    marks: list[flag_plan.Flag] = []
    if lot.edges is not None and lot.lot_geom is not None and not lot.lot_geom.is_empty:
        from flats.geom.envelope import edge_sags

        bow = max(edge_sags(lot.lot_geom, lot.edges), default=0.0)
        green = flag_plan.Colour.green in (s.screening.colour, s.signed.colour)
        if bow > EDGE_SAG_MARK_FT and (not green or _plan_held(s)):
            marks.append(
                flag_plan.Flag(
                    EDGE_SAG,
                    flag_plan.LOT,
                    EDGE_SAG_READ,
                    bounds=(0.0, round(bow, 4)),
                    source="yard strips widened by the lot line's bow inside the traced edge (FOLLOWUPS 205)"
                    + ("; the drawn plan stands on the lot and inside the envelope" if green else ""),
                )
            )
    if lot.road_jogs:
        marks.append(
            flag_plan.Flag(
                DEDICATION_JOG,
                flag_plan.LOT,
                DEDICATION_JOG_READ,
                bounds=(float(lot.road_jogs), float(lot.road_jogs)),
                source="street half-width read across a jog in the lot line (FOLLOWUPS 158)",
            )
        )
    if not marks:
        return s

    def add(x: Screening) -> Screening:
        have = {f.code for f in x.flags}
        return dataclasses.replace(x, flags=(*x.flags, *(m for m in marks if m.code not in have)))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


DRIVE_TOUCH = "ACCESS-DRIVE-TOUCH"


def drive_touch_checked(s: Screened) -> Screened:
    """``s`` held out of GREEN where no street meets the lot along as much
    line as the narrowest driveway the code allows here (FOLLOWUPS 201).

    s4 cuts each street line where the right-of-way stops abutting it, so a
    street's run of line is the stretch a drive can cross
    (:func:`flats.fit.frontage.side_street_takes_drive`, FOLLOWUPS 172, asks
    the same of a corner lot's side street). Portland 1N2E25DA -10200 (R7,
    16001 NE San Rafael St) touches the street along 8.0 ft, the rest of its
    street side held off by a strip lot of its own (1N2E25DA -10300), and
    33.266.120.D.2 asks "The minimum driveway width on private property is 9
    feet" (``portland/33.266.txt#L332``): no drive reaches the court on the
    lot's own ground, yet it was GREEN on run 128. A shared driveway across
    the neighbour (33.266.120.D.3, a recorded easement) or a plan without
    parking may still answer it, so the lot is YELLOW with
    ACCESS-DRIVE-TOUCH, never RED here, and never moved toward GREEN.

    The width asked is the narrowest any reading lets this lot use: the
    screened reading's drive (:func:`flats.score.paper.drive_width`) or a
    ruled narrow lane (``driveway_lane_narrow_ft``), whichever is less. Not
    asked where the court is fed from an alley (the alley is the lane), where
    no drawing fit, or where nothing measured the lot's lines."""
    plan = s.drawing
    edges = s.street_edges or s.lot.edges
    if not plan or not plan.get("fits") or edges is None or not edges.edges:
        return s
    if any(e.alley for e in edges.edges) or s.lot.facts.alley_at_rear:
        return s
    width = drive_width(s.rules, s.design.parking.lane_width_ft)
    narrow = s.rules.get("driveway_lane_narrow_ft")
    if isinstance(narrow, (int, float)) and not isinstance(narrow, bool):
        width = min(width, float(narrow))
    runs = [sum(e.length_ft for e in c) for c in street_chains(edges)]
    longest = max(runs, default=0.0)
    if longest >= width:
        return s
    flag = flag_plan.Flag(
        DRIVE_TOUCH,
        flag_plan.LOT,
        CLOSER_LOOK_DRIVE_TOUCH,
        source=f"the longest street line is {longest:.1f} ft; the narrowest drive allowed here is {width:g} ft",
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_DRIVE_TOUCH in x.reasons else (*x.reasons, CLOSER_LOOK_DRIVE_TOUCH)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


#: The flag a court fed across a side yard carries where its drawn aisle
#: meets no line of what feeds it along a drive's width (FOLLOWUPS 4(e)(iii)).
COURT_END = "ACCESS-COURT-END"


def court_end_feed(
    s: Screened,
) -> tuple[str, tuple[tuple[float, float, float, float], ...]] | None:
    """What feeds this plan's court across a side yard, and the lot lines
    its aisle's end must meet: ``("street", lines)`` for a court reached
    straight off the side street (:func:`flats.score.paper.side_street_fed`),
    ``("alley", lines)`` for one whose aisle runs out into a side alley
    (:func:`flats.score.paper.alley_fed`). None where the court has a lane
    from the front (the lane is drawn and measured), a rear alley is the
    aisle (:func:`court_off_stretch` reads where it stands), the stalls stand in a column along the side alley (their own
    drive) or beside the building, or the plan parks nothing.

    The street lines are the corner's ``street_side`` runs; with no front
    named (every street a front) any street the court's end meets serves,
    as :func:`flats.fit.frontage.side_street_takes_drive` reads it. Empty
    where the lot has no edges: nothing measured a line to meet.

    A court with its own aisle on a lot the code sends to a REAR alley has
    to reach that alley too (``("rear alley", lines)``, the runs measured
    along it): out its far edge, or, where the building faces the side
    street, off its aisle's end."""
    facts = s.lot.facts
    if s.fit.beside or s.fit.column:
        return None
    if facts.alley_at_rear:
        if (
            not alley_fed(s.rules, facts.alley)
            or not s.lot.rear_runs
            or alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit) is not None
        ):
            return None
        return "rear alley", tuple(line for run in _aisle_runs(s.lot) for line in run)
    alley, corner = facts.alley, facts.corner
    across = court_across(s.design, s.rules, alley, corner=corner, fix=_fix(s.fit))
    if not (s.design.parking.parks and across.stalls) or across.lane_ft or (s.drawing or {}).get("lane"):
        return None
    edges = s.lot.edges.edges if s.lot.edges is not None else ()
    if alley_fed(s.rules, alley):
        return "alley", tuple(
            (e.x1, e.y1, e.x2, e.y2) for e in edges if e.alley and e.cls is not EdgeClass.rear
        )
    if side_street_fed(s.rules, alley, corner):
        side = _side_street_lines(s.lot)
        if side:
            return "street", side
        return "street", tuple(
            (e.x1, e.y1, e.x2, e.y2)
            for e in edges
            if not e.alley and e.cls in (EdgeClass.front, EdgeClass.street_side)
        )
    return None


#: The ``corner_access_street`` readings that let a court fed across a side
#: yard be reached off the named front instead: ``any`` names no street, and
#: ``lowest_class`` lets the front serve where it is no busier than the side
#: street (:func:`court_front_feed_lines`). ``side`` puts the drive on the
#: side street, so the front never feeds it.
FRONT_FEED_ACCESS = frozenset({"any", "lowest_class"})


def court_front_feed_lines(s: Screened) -> tuple[tuple[float, float, float, float], ...]:
    """The named front's lines a court charged to the side street may be
    reached from instead (rel16 Multnomah read, finding 3).

    The drawing stands the building toward the street it fits along and
    paves the court's band across the lot (:func:`flats.fit.draw.draw`'s
    ``side_drive``); where the building runs along the side street, that
    band runs out to the named front, not the side street, and
    :func:`court_end_checked` measured it against the side street only. A
    drive off the front is a drive the code allows only where it lets the
    car use that street: ``corner_access_street`` ``any``, or
    ``lowest_class`` where every side street carries a class
    (:func:`street_line_ranks`) and the front's is no busier than the
    quietest of them (PBOT TRN-10.40 D.6: of two streets of one class,
    either is the lowest). A front of unread class, a side street of unread
    class, or a code that names the side street gives nothing. Alley lines
    are never streets."""
    edges = s.lot.edges
    if edges is None or s.rules.get("corner_access_street") not in FRONT_FEED_ACCESS:
        return ()
    fronts: list[tuple[tuple[Edge, ...], int | None]] = []
    sides: list[int | None] = []
    for chain, rank in zip(street_chains(edges), street_line_ranks(edges)):
        if any(e.cls is EdgeClass.front for e in chain):
            fronts.append((chain, rank))
        if any(e.cls is EdgeClass.street_side for e in chain):
            sides.append(rank)
    if s.rules.get("corner_access_street") == "lowest_class":
        if not sides or None in sides:
            return ()
        low = min(r for r in sides if r is not None)
        fronts = [(c, r) for c, r in fronts if r is not None and r <= low]
    return tuple(
        (e.x1, e.y1, e.x2, e.y2)
        for chain, _ in fronts
        for e in chain
        if e.cls is EdgeClass.front and not e.alley
    )


def front_feed_yard_held(s: Screened, lines: Sequence[tuple[float, float, float, float]], width: float) -> str | None:
    """Why a court reached off the named front (:func:`court_front_feed_lines`)
    is still held: its drive crosses the front yard, and the code caps the
    share of that yard in vehicle area (``parking_front_yard_max_pct``;
    Portland 33.266.120.C.1.b, 40 percent). The drive's width
    (:func:`flats.score.paper.drive_at_street`, at least ``width``) against
    the share of the front's length -- the shorter of the front lines and
    the lot's width, the strict side, as the screen's own front-yard check
    reads the drive against the lot's width. None where it clears or the
    code states no cap. The screen charged that cap nothing (a side-street
    drive leaves the front yard unpaved, :func:`flats.score.paper.
    drive_in_front_yard`), so it is asked here."""
    cap = s.rules.get("parking_front_yard_max_pct")
    if not isinstance(cap, (int, float)) or isinstance(cap, bool):
        return None
    facts = s.lot.facts
    drive = drive_at_street(s.design, s.rules, facts.alley, corner=facts.corner) or 0.0
    drive = max(float(drive), width)
    run = sum(math.hypot(x2 - x1, y2 - y1) for x1, y1, x2, y2 in lines)
    lengths = [run] + ([float(facts.lot_width_ft)] if facts.lot_width_ft else [])
    front = min(lengths)
    if drive <= cap / 100.0 * front + 1e-9:
        return None
    return (
        f"the court is reached off the front street; its {drive:g} ft drive across the front yard "
        f"is more than {cap:g} percent of the {front:.1f} ft front"
    )


def court_end_checked(s: Screened) -> Screened:
    """``s`` held out of GREEN where its court is fed across a side yard and
    the court as drawn does not reach what feeds it (FOLLOWUPS 4(e)(iii)).

    A corner lot's court reached off the side street
    (:func:`flats.score.paper.side_street_fed`) -- or a court whose aisle
    runs out into a side alley -- is charged no lane: the screen takes it
    that the court's end meets that line, and the drawing paves the court's
    band clean across the lot (:func:`flats.fit.draw.draw`'s ``side_drive``).
    Nothing checked the band ever met it: a side street that ends before
    the rear of the lot, or a corner cut short of the court, leaves the
    court with no way in, and the plan read GREEN. Here the drawn aisle is
    run across the lot (:func:`flats.fit.draw.court_end_opening_ft`) and
    must meet the feeding line along the narrowest drive any reading lets
    this lot use (:func:`drive_width`, or a ruled narrow lane, as
    :func:`drive_touch_checked` asks). Where it does not, the lot is YELLOW
    with ACCESS-COURT-END, never RED: a lane from the front, a shared drive
    or the court stood elsewhere may still answer it. A plan that shows no
    court to measure is held too -- nothing showed the court reaching
    anything. Never moves a lot toward GREEN."""
    if not _shown_green(s):
        return s
    source = court_end_source(s)
    return s if source is None else court_end_held(s, source)


def court_end_source(s: Screened) -> str | None:
    """Why :func:`court_end_checked` holds ``s`` -- the hold's wording, on
    the drawing ``s`` carries -- or None where its court's end meets what
    feeds it (or it is fed no way this reads), whatever ``s``'s colour.
    Read on a candidate drawing too (:mod:`flats.ingest.door_spot`)."""
    from shapely.geometry import Polygon

    feed = court_end_feed(s)
    if feed is None:
        return None
    kind, lines = feed
    width = drive_width(s.rules, s.design.parking.lane_width_ft)
    narrow = s.rules.get("driveway_lane_narrow_ft")
    if isinstance(narrow, (int, float)) and not isinstance(narrow, bool):
        width = min(width, float(narrow))
    plan = s.drawing or {}
    ring, court = plan.get("building"), plan.get("court")
    ground = s.lot.lot_geom
    what = {"street": "side street", "alley": "side alley"}.get(kind, kind)
    if not (ring and len(ring) >= 4 and court and len(court) >= 4):
        source = f"the court is fed off the {what} and no court is drawn to measure"
    elif ground is None or ground.is_empty:
        source = f"the court is fed off the {what} and no {what} line is measured"
    else:
        gap = s.design.parking.building_gap_ft
        if (stated := s.rules.get("parking_building_buffer_ft")) is not None:
            gap = max(gap, float(stated))
        stall = s.design.parking.stall_depth_ft
        stated = s.rules.get("parking_stall_depth_ft")
        if isinstance(stated, (int, float)) and not isinstance(stated, bool):
            stall = max(stall, float(stated))

        def opening_on(at: Sequence[tuple[float, float, float, float]]) -> float:
            if not at:
                return 0.0
            return court_end_opening_ft(
                Polygon(ring), Polygon(court), ground, at, gap_ft=gap, stall_ft=stall
            )

        opening = opening_on(lines)
        if lines and opening + COURT_END_TOL_FT >= width:
            return None
        if kind == "rear alley":
            # Straight out the court's far edge, over the lot's own ground.
            behind = AlleyStretch.of(_aisle_runs(s.lot), width, RUN_PROBE_FT, out_ft=ALLEY_OUT_FT)
            if behind is not None and court_on_stretch(
                Polygon(ring), Polygon(court), behind, ground=ground
            ):
                return None
        source = (
            f"the court is fed off the {what}; its drawn aisle meets that line along "
            f"{opening:.1f} ft; the narrowest drive allowed here is {width:g} ft"
            if lines
            else f"the court is fed off the {what} and no {what} line is measured"
        )
        # The drawing's band may run out to the named front instead, where
        # the building stands along the side street (rel16 Multnomah read,
        # finding 3): measured there too where the code lets the drive use
        # the front, and then the front yard's own cap asked of the drive.
        if kind == "street":
            fronts = court_front_feed_lines(s)
            via = opening_on(fronts)
            if fronts and via + COURT_END_TOL_FT >= width:
                held = front_feed_yard_held(s, fronts, width)
                if held is None:
                    return None
                source = held
    return source


def court_end_held(s: Screened, source: str) -> Screened:
    """``s`` held YELLOW with ACCESS-COURT-END for ``source``, on each view
    that is GREEN, a note on it or not (:func:`flats.score.flags.view_green`)."""
    flag = flag_plan.Flag(COURT_END, flag_plan.LOT, CLOSER_LOOK_COURT_END, source=source)

    def ask(x: Screening) -> Screening:
        if not flag_plan.view_green(x):
            return x
        reasons = x.reasons if CLOSER_LOOK_COURT_END in x.reasons else (*x.reasons, CLOSER_LOOK_COURT_END)
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


#: Raster slack on a drawn court's opening: the page's rings are rounded.
COURT_END_TOL_FT = 0.2

L_COURT_UNDRAWN = "PLAN-L-COURT-UNDRAWN"


def l_court_drawn(drawing: Mapping[str, Any] | None) -> bool:
    """Whether a plan's drawing stands a fitting court drawn as an L."""
    drawing = drawing or {}
    court = drawing.get("court")
    return bool(
        drawing.get("fits") and drawing.get("court_shape") == "L" and court and len(court) >= 4
    )


def _court_stood(s: Screened) -> bool:
    """Whether the plan of an L court's fit draws a court: the L itself
    (:func:`l_court_drawn`), or the rectangle :func:`cap_layout_placed` stood
    it with, put through the whole chain where it stands (FOLLOWUPS 345)."""
    drawing = s.drawing or {}
    return l_court_drawn(drawing) or (
        s.cap_court is not None and bool(drawing.get("fits")) and drawing.get("court") == s.cap_court
    )


def l_court_checked(s: Screened) -> Screened:
    """``s`` held out of GREEN where its fit holds the court only as an L
    (:attr:`flats.fit.rectangle.Fit.court_across_ft`, FOLLOWUPS 4(a); Steph
    2026-11-30) and the plan kept does not draw one.

    The L is searched and drawn on the same masks (:meth:`flats.fit.
    rectangle.Fitter.l_masks`), so a fit that holds is one the drawing
    places; every check that reads the plan -- the front yard, the hose,
    the pavement, the plan on the lot and its carves -- then reads the L as
    drawn. A plan that shows no fitting L court (no drawing, one that did
    not fit, no court, or a court not drawn as an L) has had none of that
    measured, so a GREEN on it is YELLOW with PLAN-L-COURT-UNDRAWN. Never
    moves a lot toward GREEN; a rectangle's plan is never asked."""
    if s.fit is None or s.fit.court_across_ft is None or not _shown_green(s):
        return s
    if _court_stood(s):
        return s
    flag = flag_plan.Flag(
        L_COURT_UNDRAWN,
        flag_plan.LOT,
        CLOSER_LOOK_L_COURT_UNDRAWN,
        source="the fit holds the court only as an L and the plan kept draws none",
    )

    def ask(x: Screening) -> Screening:
        if not flag_plan.view_green(x):
            return x
        reasons = (
            x.reasons
            if CLOSER_LOOK_L_COURT_UNDRAWN in x.reasons
            else (*x.reasons, CLOSER_LOOK_L_COURT_UNDRAWN)
        )
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


DRIVEWAY_SIDEWALK = "ACCESS-DRIVEWAY-SIDEWALK-TYPE"
#: The lane misses even the smaller figure where the place's code offers a way
#: out the screen cannot weigh (Gladstone PWDS 5.0070(D)(5): "unless a shared
#: driveway is installed"): YELLOW, never RED.
DRIVEWAY_LOT_LINE_FLAG = "ACCESS-DRIVEWAY-LOT-LINE"
#: Raster slack on a drawn gap.
DRIVEWAY_GAP_TOL_FT = 0.1


def _run_out(s: Screened, plan: Mapping[str, Any], *, route: bool) -> tuple[Any, ...]:
    """The drive ``plan`` runs from its parking to a street over ``s``'s lot,
    each way it could run (FOLLOWUPS 340): the one drawn, where the drawing
    holds one of its own (the planted strip's, :data:`STRIP_ROUTE_KEY`; a side
    street's, :data:`flats.ingest.side_drive.KEY`); else the lane run straight
    on (:func:`flats.fit.front_drive.straight`; with no lane, each drive's
    width of the court's band); else, asked with ``route`` (a raster, too slow
    to ask of every placement listed), the one :func:`_front_drives` routes.
    Empty where none of those reaches a street: nothing to measure here
    (:func:`drive_street_checked` reads that)."""
    from flats.fit.front_drive import reaching, straight

    held = plan.get(STRIP_ROUTE_KEY) or {}
    own = _ring_poly(held.get("drive")) if held.get("building") == plan.get("building") else None
    if own is None:
        own = _ring_poly(plan.get(side_drive.KEY))
    if own is not None:
        return (own,)
    how = _drive_lines(s, s.lot)
    angle = None if s.fit is None else s.fit.angle_deg
    runs = straight(plan, s.lot.lot_geom, angle_deg=angle, one_drive=True, **how)
    return runs or (reaching(plan, s.lot.lot_geom, angle_deg=angle, **how) if route else ())


def _driveway_measured(
    s: Screened, plan: Mapping[str, Any] | None, *, route: bool = False
) -> tuple[Any, Any, float | None] | None:
    """``(place, gap, reach)`` for the drive ``plan`` draws on ``s``'s lot,
    the lane beside the building (:func:`flats.geom.driveway_lot_line.
    measure`) and its run out to the street (:func:`_run_out`, the best of the
    ways it could run): the code keeps the driveway off the line, not the part
    of it beside the building (FOLLOWUPS 340, 32E08AB02201: the lane 5 ft off,
    the same drive 3.4 ft off where it meets the street). ``reach`` is the
    slide's, read of the lane, and None where no side setback is stated to
    slide to; where only the run out falls short it is the figure itself: the
    plan may be slid or turned until it clears, and is never RED for it.
    None where no floor reaches the lot, nothing fitting is drawn, or the lot
    has no line to keep the drive off."""
    if not plan or not plan.get("fits"):
        return None
    place = driveway_lot_line.place_for(s.lot.layer_id, s.lot.zone)
    edges = s.lot.edges
    building = _ring_poly(plan.get("building"))
    if place is None or edges is None or building is None:
        return None
    lane, court = _ring_poly(plan.get("lane")), _ring_poly(plan.get("court"))
    most = place.figures_ft[-1]
    side = s.rules.get("setback_side_ft")
    side_ft = float(side) if isinstance(side, (int, float)) and not isinstance(side, bool) else None
    gap, reach = None, None
    if lane is not None:
        court_clear = (
            lot_line_buffer_ft(s.rules)
            if side_yard_mode(s.rules) == "lane_and_court" or side_ft is None
            else side_ft
        )
        gap = driveway_lot_line.measure(
            edges,
            lane,
            building,
            court,
            building_clear_ft=side_ft if side_ft is not None else 0.0,
            court_clear_ft=court_clear,
            lines_of=place.lines,
        )
        if gap is None:
            return None
        reach = gap.reach_ft if side_ft is not None else None
        if gap.drawn_ft + DRIVEWAY_GAP_TOL_FT < most and not route:
            return place, gap, reach
    outs = [d for run in _run_out(s, plan, route=route) if (d := driveway_lot_line.gap_ft(edges, run, place.lines)) is not None]
    if not outs or (gap is not None and max(outs) >= gap.drawn_ft):
        return None if gap is None else (place, gap, reach)
    if gap is None or gap.drawn_ft + DRIVEWAY_GAP_TOL_FT >= most:
        reach = most
    return place, driveway_lot_line.Gap(max(outs), None if gap is None else gap.reach_ft), reach


def drive_gap_kept(s: Screened, drawn: Mapping[str, Any] | None, *, route: bool = False) -> bool | None:
    """Whether the drive ``drawn`` draws on ``s``'s lot keeps the larger of
    the code's figures off the lot lines that are not streets, as drawn, all
    the way to the street; None where no figure reaches the lot or nothing
    measures it (:func:`_driveway_measured`, ``route`` as there)."""
    got = _driveway_measured(s, drawn, route=route)
    if got is None:
        return None
    return got[1].drawn_ft + DRIVEWAY_GAP_TOL_FT >= got[0].figures_ft[-1]


def _gap_routed(s: Screened, place: Any) -> Screened | None:
    """``s`` with its drive routed over the lot past this building at
    ``place``'s larger figure off the lot lines (:func:`flats.fit.front_drive.
    routed`), where its lane keeps the figure and only its run out to the
    street does not: the plan stands, and the route is the drive it shows
    (:data:`STRIP_ROUTE_KEY`), read as such by the checks that follow. None
    where the lane is the part too near, or no such route keeps the figure."""
    from flats.fit.front_drive import routed

    plan, most = s.drawing or {}, place.figures_ft[-1]
    lane = _ring_poly(plan.get("lane"))
    off = None if lane is None or s.lot.edges is None else driveway_lot_line.gap_ft(s.lot.edges, lane, place.lines)
    if off is None or off + DRIVEWAY_GAP_TOL_FT < most:
        return None
    clear = routed(plan, s.lot.lot_geom, keep_ft=most, **_drive_lines(s, s.lot))
    ring = _ring_of_shape(clear)
    if ring is None:
        return None
    route = {"building": plan.get("building"), "drive": [list(p) for p in ring]}
    out = dataclasses.replace(s, drawing={**plan, STRIP_ROUTE_KEY: route})
    return out if drive_gap_kept(out, out.drawing) else None


#: Placements :func:`_stood_nearby` screens the whole way when it looks past
#: the nearest few, spread evenly over what it listed.
STOOD_WIDE_MAX = 24


def _still_passes(base: Screened, cand: Screened, lot: QuadfitLot) -> bool:
    """Whether ``cand`` still passes everything ``base`` does: no worse in
    colour under either reading, nothing failed that ``base`` does not fail,
    and GREEN once its assumed facts are lowered where ``base`` is. A plan
    closer to a limit, or carrying one more note, passes. Both are read with
    their drives where they are drawn, as the end of the chain reads them: a
    street reached (:func:`drive_street_checked`) and a spot the lot's
    driveway spacing clears (:func:`drive_spot_checked`)."""
    base, cand = (drive_spot_checked(drive_street_checked(x, lot), lot) for x in (base, cand))
    for b, c in ((base.screening, cand.screening), (base.signed, cand.signed)):
        if _COLOUR[c.colour] > _COLOUR[b.colour]:
            return False
        if b.triage is Triage.green and c.triage is not Triage.green:
            return False
        if {x.check for x in c.binds} - {x.check for x in b.binds}:
            return False
    return _green_once_bounded(cand) or not _green_once_bounded(base)


def _stood_nearby(
    s: Screened,
    lot: QuadfitLot,
    fitter: Fitter,
    terrain: Any,
    keep: Callable[[Screened, dict[str, Any]], bool | None],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
    wide: bool = False,
) -> Screened | None:
    """``s``'s plan at the placement nearest the one drawn that ``keep``
    takes, at the angle it is drawn at, through the whole chain again and no
    worse than ``s`` in anything (:func:`flats.ingest.wall_openings.
    stood_elsewhere`); None where there is none. The listing is one angle's, swept across the lot
    a cell at a time, so a plan only a slide away from what the code asks is
    drawn slid rather than stood somewhere new (FOLLOWUPS 319).

    ``wide`` looks further, for a plan that has no other way to stand: every
    angle the fit holds (:func:`flats.ingest.flatter._angles`), the lane on
    either flank of the building, up to :data:`STOOD_WIDE_MAX` placements
    spread over the listing, and any that still passes everything ``s`` does
    is taken (:func:`_still_passes`)."""
    from shapely.geometry import MultiLineString, Polygon

    from flats.ingest import flatter, wall_openings

    drawing = s.drawing or {}
    if not (drawing.get("fits") and not drawing.get("tight") and drawing.get("lane")):
        return None
    street = _street_lines(lot)
    if not _lane_in_from_street(s) or not street:
        return None
    # Looking further, no further from the street than the code's maximum.
    cap = flatter._max_front_ft(s, street) if wide else None
    lines = MultiLineString([((x1, y1), (x2, y2)) for x1, y1, x2, y2 in street])
    straight = wide and wall_openings._way_in(drawing, s, street)
    drawn_at = _drawn_angle(s, fitter)
    own = s.fit.angle_deg if drawn_at is None else drawn_at
    angles = [own]
    if wide:
        angles += [a for a in flatter._angles(s, fitter) if own is None or abs(a - own) > 1e-6]
    # A spot whose walls stand too near the lot line for their openings only
    # after every one whose walls do not: that check comes later in the chain,
    # and moves a plan off such a spot, its drive with it.
    floor = wall_openings._applies(s) or 0.0
    found: list[tuple[bool, int, float, Screened, dict[str, Any]]] = []
    for i, angle in enumerate(angles):
        at = s if angle == s.fit.angle_deg else dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=angle))
        listing: list[Any] = []
        drawing_for(at, fitter, listing=listing, include_frontmost=True, across_sweep=True)
        for where in listing:
            drawn = drawing_for(at, fitter, where=where)
            if drawn and drawn.get("fits") and not drawn.get("tight") and keep(at, drawn):
                if cap is not None and Polygon(drawn["building"]).distance(lines) > cap + flatter.FRONT_TOL_FT:
                    continue
                if straight and not wall_openings._way_in(drawn, at, street):
                    continue
                wall = wall_openings.wall_opening_gap(dataclasses.replace(at, drawing=drawn)) if floor else None
                near = wall is not None and wall < floor
                found.append((near, i, kept_plan.moved_ft(drawing["building"], drawn["building"]), at, drawn))
    found.sort(key=lambda r: r[:3])
    if wide and len(found) > STOOD_WIDE_MAX:
        step = (len(found) - 1) / (STOOD_WIDE_MAX - 1)
        found = [found[round(i * step)] for i in range(STOOD_WIDE_MAX)]
    # A drive that runs to the street only on a route is measured on it now.
    return wall_openings.stood_elsewhere(
        s, lot, fitter, terrain, lambda at, drawn: drive_gap_kept(at, drawn, route=True) is not False, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads, given=[(at, drawn) for *_, at, drawn in found],
        accept=(lambda b, c: _still_passes(b, c, lot)) if wide else None,
    )


def driveway_lot_line_placed(
    s: Screened,
    lot: QuadfitLot,
    fitter: Fitter | None,
    terrain: Any,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
) -> Screened:
    """``s``, or the same plan stood where its drive lane keeps a code's gap
    from the lot lines that are not streets, all the way to the street
    (FOLLOWUPS 340; bvt-drive-side, after the rel10
    move read: 31 Beaverton greens and 52 yellows went RED on the one drawn
    plan, slid, with no other placement tried).

    Where the drawn plan, as drawn or slid (:func:`driveway_lot_line_checked`),
    keeps less than the larger figure, every placement the fit lists is tried
    (:func:`flats.ingest.wall_openings.stood_elsewhere`: each angle the
    flatter-spot search lists, the lane on either flank of the building,
    nearest the street first), and the first whose DRAWN lane clears the
    larger figure -- else, where the drawn plan misses the smaller too, the
    first that clears the smaller -- and that keeps every other check, through
    the whole chain again and no worse than ``s`` in anything, replaces it.
    A slide is never credited to a moved plan: the drawing it stands on is
    the one measured. A plan GREEN here or once its fact flags are lowered
    (:func:`_green_once_bounded`) that keeps the larger figure only slid, or
    whose lane keeps it and its run out to the street does not (FOLLOWUPS 340:
    26 GREENs), is drawn slid (FOLLOWUPS 319: 156 GREENs showed a drive nearer
    the side line than the code allows): the placement nearest the one drawn, at the same
    angle, whose drawn lane clears it (:func:`_stood_nearby`), marked
    (:attr:`Screened.slid`) so a plan not GREEN there is read again as first
    drawn; where there is none, the nearest at any angle that still passes
    everything (``wide``), else the same plan with its drive routed clear of
    the line (:func:`_gap_routed`, asked first where the screen routes the
    drive already). Where there is none of those either it is left as
    it is, and the check at the end holds it YELLOW. Never colours
    anything itself: the check at the end of the chain
    (:func:`driveway_lot_line_checked`) reads whatever plan stands then.
    Called before the glass check, so the walls it measures stand where the
    drive left them."""
    if fitter is None or s.facts is None:
        return s
    if s.screening.colour is flag_plan.Colour.red and s.signed.colour is flag_plan.Colour.red:
        return s
    got = _driveway_measured(s, s.drawing, route=True)
    if got is None:
        return s
    place, gap, reach = got
    least, most = place.figures_ft[0], place.figures_ft[-1]
    best = max(gap.drawn_ft, reach if reach is not None else gap.drawn_ft)
    if gap.drawn_ft + DRIVEWAY_GAP_TOL_FT >= most:
        return s
    floors = (most, least) if best + DRIVEWAY_GAP_TOL_FT < least else (most,)
    if best + DRIVEWAY_GAP_TOL_FT >= most:
        if not _STRIP_PLACING.get() or not _green_once_bounded(s):
            return s
        straight_out = bool(_run_out(s, s.drawing or {}, route=False))
        if not straight_out and (through := _gap_routed(s, place)) is not None:
            return dataclasses.replace(through, slid=True)
        near = None
        for wide in (False, True):
            got = _stood_nearby(
                s, lot, fitter, terrain, drive_gap_kept, rules=rules, policy=policy, relief=relief,
                step_deg=step_deg, roads=roads, wide=wide,
            )
            near = got or near
            if got is not None and _still_passes(s, got, lot):
                break
        else:
            # No spot whose lane runs straight out keeps it: the drive bent
            # clear of the line past the plan as it stands.
            if straight_out and (through := _gap_routed(s, place)) is not None:
                return dataclasses.replace(through, slid=True)
        return s if near is None else dataclasses.replace(near, slid=True)
    lane_only = False

    def keep(at: Screened, drawn: dict[str, Any], floor: float, out: bool) -> bool:
        nonlocal lane_only
        there = _driveway_measured(at, drawn, route=out)
        if there is None:
            return False
        if out and there[1].drawn_ft + DRIVEWAY_GAP_TOL_FT >= floor:
            return True
        lane = _ring_poly(drawn.get("lane"))
        off = None if lane is None else driveway_lot_line.gap_ft(at.lot.edges, lane, place.lines)
        beside = off is not None and off + DRIVEWAY_GAP_TOL_FT >= floor
        lane_only = lane_only or beside
        return beside and not out

    # The whole drive first. Then, where a miss is RED and only the run out to
    # the street kept a spot from being taken, the lane alone: that spot is
    # one to ask about, never a plan that fails (FOLLOWUPS 340).
    for out in (True, False):
        if not out and not (lane_only and place.miss == "red"):
            break
        for floor in floors:
            moved = stood_elsewhere(
                s, lot, fitter, terrain, functools.partial(keep, floor=floor, out=out), rules=rules,
                policy=policy, relief=relief, step_deg=step_deg, roads=roads,
            )
            if moved is not None:
                return moved
    return s


def driveway_lot_line_checked(s: Screened, policy: SlackPolicy | None = None) -> Screened:
    """``s`` measured against a code's floor on the gap between the drive,
    from its parking to the street, and the lot lines that are not streets
    (FOLLOWUPS 201 add-on G and 340, ``flats/config/driveway_lot_line.yaml``).

    Beaverton BDC Table 60.05.60.2 S12: "driveways may be located as close as
    3 or 6 feet from property lines depending on sidewalk type classified by
    the EDM" (``beaverton/60.05/60.05.60.txt#L397-L399``). The fit draws the
    lane into the side yard with no such gap (1S112CC06300, RMC: about 1 ft
    off the east line, GREEN on run 128). The sidewalk type is not held, so
    the larger figure is the one GREEN needs (an unmeasured condition takes
    the conservative value): a plan whose drawn lane clears it is untouched.
    One that would clear it only slid away from the line, as far as its
    building's side setback and its court allow
    (:func:`flats.geom.driveway_lot_line.measure`), and is GREEN, is YELLOW:
    :func:`driveway_lot_line_placed` found no placement that draws it, and a
    GREEN rests on a plan that can be drawn (coordinator 2026-12-22, FOLLOWUPS
    319). It is never RED, and one not GREEN is untouched. One that
    clears only the smaller is YELLOW with ACCESS-DRIVEWAY-SIDEWALK-TYPE; one
    that misses the smaller too fails the standard, RED with
    DRIVEWAY_LOT_LINE -- but only where the slide was measured; where it was
    not (no line opposite, no side setback stated) it is YELLOW with the
    flag. A miss of the smaller figure inside the fit's tolerance (``policy``'s
    ``fit_ft``, half a foot: the plan is drawn on the fit's raster, which is
    conservative to about a cell, and every acquisition is surveyed --
    flats/config/slack.yaml, rulings.yaml 2026-09-25-tight-fit-green) is
    YELLOW with the flag, not RED: a check inside tolerance moves from RED to
    REVIEW, never to a pass (bvt-drive-side: rel10's Beaverton reds on 100 ft
    lots that the plan needs exactly). A place whose code offers a way out of
    the smaller figure (``miss: yellow``, Gladstone's shared driveway) is
    YELLOW with ACCESS-DRIVEWAY-LOT-LINE on any miss of it instead, never RED,
    and the tolerance is not read there (it only ever spares a RED). Never
    moves a lot toward GREEN."""
    plan = s.drawing
    if not plan or not plan.get("fits"):
        return s
    if s.signed.triage is Triage.red and s.screening.triage is Triage.red and not _map_green(s):
        return s
    got = _driveway_measured(s, plan, route=True)
    if got is None:
        return s
    place, gap, reach = got
    least, most = place.figures_ft[0], place.figures_ft[-1]
    best = max(gap.drawn_ft, reach if reach is not None else gap.drawn_ft)
    undrawn = best + DRIVEWAY_GAP_TOL_FT >= most
    if undrawn and (gap.drawn_ft + DRIVEWAY_GAP_TOL_FT >= most or not _shown_green(s)):
        return s
    if undrawn:
        s = dataclasses.replace(s, gap_undrawn=True)
        if _STRIP_PLACING.get() is None:
            # Left for the end (:func:`gap_hold_waits`): the caller reads the
            # answer kept here again.
            return s
        # Only the drawn lane counts: no slide was found that can be drawn.
        best = gap.drawn_ft
    tight = 0.0 if policy is None else policy.tolerance_for("fit_ft", s.lot.layer_id)
    said = (
        f"drive drawn {gap.drawn_ft:.1f} ft from a lot line"
        + (
            ", and no placement that draws it further off passes every other check"
            if undrawn
            else f", at most {reach:.1f} ft with the plan slid away from it" if reach is not None else ""
        )
        + (
            f"; the code asks {least:g} ft ({place.quote})"
            if least == most
            else f"; the code asks {least:g} or {most:g} ft by {place.unmeasured} ({place.quote})"
        )
        + (
            f"; short of {least:g} ft by {least - best:.1f} ft, inside the fit's half-foot tolerance:"
            " a survey decides"
            if place.miss != "yellow"
            and not undrawn
            and reach is not None
            and best + DRIVEWAY_GAP_TOL_FT < least <= best + tight
            else ""
        )
    )
    if (undrawn or place.miss == "yellow") and best + DRIVEWAY_GAP_TOL_FT < least:
        short = flag_plan.Flag(DRIVEWAY_LOT_LINE_FLAG, flag_plan.LOT, CLOSER_LOOK_DRIVEWAY_LOT_LINE, source=said)

        def hold(x: Screening) -> Screening:
            reasons = (
                x.reasons
                if CLOSER_LOOK_DRIVEWAY_LOT_LINE in x.reasons
                else (*x.reasons, CLOSER_LOOK_DRIVEWAY_LOT_LINE)
            )
            triage = Triage.yellow if x.triage is Triage.green else x.triage
            flags = x.flags if any(f.code == short.code for f in x.flags) else (*x.flags, short)
            return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

        return dataclasses.replace(s, screening=hold(s.screening), signed=hold(s.signed))
    if reach is not None and best + DRIVEWAY_GAP_TOL_FT < least and best + tight < least:
        bind = flag_plan.Bind(DRIVEWAY_LOT_LINE, round(best, 1), least, round(best - least, 1), source=said)

        def red(x: Screening) -> Screening:
            if any(b.check == DRIVEWAY_LOT_LINE for b in x.binds):
                return x
            reasons = x.reasons if DRIVEWAY_LOT_LINE in x.reasons else (*x.reasons, DRIVEWAY_LOT_LINE)
            return dataclasses.replace(x, triage=Triage.red, binds=(*x.binds, bind), reasons=reasons)

        return dataclasses.replace(s, screening=red(s.screening), signed=red(s.signed))
    flag = flag_plan.Flag(DRIVEWAY_SIDEWALK, flag_plan.LOT, CLOSER_LOOK_DRIVEWAY_SIDEWALK, source=said)

    def ask(x: Screening) -> Screening:
        reasons = (
            x.reasons
            if CLOSER_LOOK_DRIVEWAY_SIDEWALK in x.reasons
            else (*x.reasons, CLOSER_LOOK_DRIVEWAY_SIDEWALK)
        )
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _plan_shapes(drawing: Mapping[str, Any]) -> list[Any]:
    """The building, lane and court of a stored drawing as polygons."""
    from shapely.geometry import Polygon

    return [
        Polygon(drawing[name])
        for name in ("building", "lane", "court")
        if drawing.get(name)
    ]


def _street_unconfirmed(s: Screening) -> Screening:
    """``s`` as a question (:data:`~flats.score.screen.STREET_UNCONFIRMED`),
    unless it is already the worse answer."""
    reasons = s.reasons if STREET_UNCONFIRMED in s.reasons else (*s.reasons, STREET_UNCONFIRMED)
    triage = s.triage if _WORSE[s.triage] >= _WORSE[Triage.unknown] else Triage.unknown
    flags = s.flags
    if not any(f.code == "ACCESS-STREET-UNCONFIRMED" for f in flags):
        flags = (*flags, flag_plan.Flag("ACCESS-STREET-UNCONFIRMED", flag_plan.LOT, STREET_UNCONFIRMED))
    return dataclasses.replace(s, triage=triage, reasons=reasons, flags=flags)


def _limited_replaced(lot: QuadfitLot, got: list[Screened]) -> list[Screened]:
    """``got`` for a lot read without its freeway line
    (:attr:`QuadfitLot.limited_replaced`): a design fitted on s5o's envelope
    was not screened on that reading at all -- s5o cut the envelope with
    the freeway line as a street line -- and is held
    (:data:`~flats.score.screen.STREET_LINE_LIMITED_WAY`). Every other lot
    and design comes back as it is."""
    if not lot.limited_replaced:
        return got

    def ask(x: Screening) -> Screening:
        if STREET_LINE_LIMITED_WAY in x.reasons:
            return x
        triage = x.triage if _WORSE[x.triage] >= _WORSE[Triage.unknown] else Triage.unknown
        held = flag_plan.Flag(
            "ACCESS-LIMITED-WAY", flag_plan.LOT, STREET_LINE_LIMITED_WAY, source=lot.limited_replaced
        )
        return dataclasses.replace(
            x, triage=triage, reasons=(*x.reasons, STREET_LINE_LIMITED_WAY), flags=(*x.flags, held)
        )

    return [
        dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))
        if s.envelope is not None and s.envelope.source == "quadfit"
        else s
        for s in got
    ]


def _rank_unknown(s: Screened) -> Screened:
    """``s`` as a question (:data:`~flats.score.screen.STREET_RANK_UNKNOWN`):
    a corner lot whose parking works off the street the measured plan chose
    and misses off the other, where nothing ranks one of its streets. Never
    applied to a red lot: the miss stands on either street."""

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if STREET_RANK_UNKNOWN in x.reasons else (*x.reasons, STREET_RANK_UNKNOWN)
        triage = x.triage if _WORSE[x.triage] >= _WORSE[Triage.unknown] else Triage.unknown
        flags = x.flags
        if not any(f.code == "ACCESS-STREET-RANK-UNKNOWN" for f in flags):
            flags = (
                *flags,
                flag_plan.Flag("ACCESS-STREET-RANK-UNKNOWN", flag_plan.LOT, STREET_RANK_UNKNOWN),
            )
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    if s.signed.colour is flag_plan.Colour.red:
        return s
    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _back_street(s: Screened) -> Screened:
    """``s`` held as a question (:data:`~flats.score.screen.THROUGH_ACCESS_BACK_STREET`):
    a through lot whose code may send the driveway to the street at its rear
    -- the far end ranks below the front, or an end has no class -- where
    the drawn plan reaches the court by a lane off the front. Never GREEN;
    never applied to a red lot, as :func:`_rank_unknown` is not."""

    def ask(x: Screening) -> Screening:
        reasons = (
            x.reasons
            if THROUGH_ACCESS_BACK_STREET in x.reasons
            else (*x.reasons, THROUGH_ACCESS_BACK_STREET)
        )
        triage = x.triage if _WORSE[x.triage] >= _WORSE[Triage.unknown] else Triage.unknown
        flags = x.flags
        if not any(f.code == "THROUGH-ACCESS-BACK-STREET" for f in flags):
            flags = (
                *flags,
                flag_plan.Flag("THROUGH-ACCESS-BACK-STREET", flag_plan.LOT, THROUGH_ACCESS_BACK_STREET),
            )
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    if s.signed.colour is flag_plan.Colour.red:
        return s
    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _pick_access(by_access: Sequence[tuple[Any, tuple[Screened, Any]]]) -> tuple[Any, Any, bool]:
    """The way in a corner plan is answered on: ``(access, shot, asked)``.

    ``by_access`` is the measured access first, then (where a street has no
    class) the driveway off the other street. The worse answer is kept, so
    an unmeasured fact takes its worst case -- except a RED that only the
    unranked street brings: the measured plan stands as a closer look,
    ``asked`` (Steph 2026-10-09: "yellow, then measure"). Only a plan that
    turns the colour or the triage worse replaces the measured one: a tie
    keeps it, so its drawing (and the flags that drawing owes) stands.
    """
    used, shot = max(by_access, key=lambda v: _front_rank(v[1][0])[:3])
    if (
        len(by_access) == 2
        and used is not by_access[0][0]
        and shot[0].signed.colour is flag_plan.Colour.red
        and by_access[0][1][0].signed.colour is not flag_plan.Colour.red
    ):
        used, shot = by_access[0]
        return used, shot, True
    return used, shot, False


def _worse(first: Screened, second: Screened) -> Screened:
    """The worse of one design's two readings (:func:`drive_reading`).

    Each is sound alone -- the line a street, the line an ordinary lot
    line -- so the worse cannot be a false GREEN. Compared on the colour
    the map shows (:func:`_shown`), where a miss is red: on the triage
    alone a reading waiting on an open fact outranked one the building
    misses on, whose variance path read yellow, and the miss was hidden
    (FOLLOWUPS 44). The verdict's own colour rides with it. A second
    reading fitted on s5o's envelope was not computed at all -- s5o cut
    that envelope with the drive as a street -- and makes the first a
    question.

    On a lot with a freeway-side line the map cannot tell
    (:func:`limited_reading`, ``worse``), a RED on one reading alone is not
    kept: the other reading is shown, held YELLOW with ACCESS-LIMITED-WAY
    naming the miss (:func:`_line_held`; Steph 2026-11-27). RED on both
    stays RED.
    """
    if second.envelope is not None and second.envelope.source == "quadfit":
        return dataclasses.replace(
            first,
            screening=_street_unconfirmed(first.screening),
            signed=_street_unconfirmed(first.signed),
        )
    kept, other = (second, first) if _shown(second) > _shown(first) else (first, second)
    side = getattr(getattr(getattr(second, "lot", None), "facts", None), "limited_way", "")
    if (
        side
        and kept.signed.colour is flag_plan.Colour.red
        and other.signed.colour is not flag_plan.Colour.red
    ):
        # RED only on one reading of a freeway-side line the map cannot tell
        # (Steph 2026-11-27, rulings.yaml 2026-11-27-freeway-line-red-only-
        # yellow: "Yellow for a look"): the other reading is shown, held
        # YELLOW and naming the miss. Never GREEN.
        held = _line_held(other, kept, side)
        if held is not None:
            return held
    if _COLOUR[kept.signed.colour] == _COLOUR[other.signed.colour]:
        # The colour rests on both readings: one that holds it only by a
        # measurement tolerance, or by the hose's 5 ft allowance, says so on
        # the shown row too (FOLLOWUPS 215 F5, 1S1E16CD  -03400). A note on a
        # tie: the colour does not move.
        kept = _tolerance_carried(kept, other)
    return kept


#: The ruling a lot RED on only one reading of its freeway-side line is held
#: YELLOW under (:func:`_line_held`).
LINE_RED_ONLY_RULING = "2026-11-27-freeway-line-red-only-yellow"


def _line_held(shown: Screened, red: Screened, side: str) -> Screened | None:
    """``shown`` (the reading of a limited-way lot that is not RED) held
    YELLOW for a look at the line: ACCESS-LIMITED-WAY on its screening and
    signed answer alike, its source naming the line and the checks the
    other reading misses. None where the held answer would not be YELLOW
    on both, so the caller keeps the RED: this never makes a GREEN."""
    missed = ", ".join(sorted({b.check for b in red.signed.binds})) or "a check"
    note = (
        f"{side}; RED on the other reading of that line (misses {missed}), "
        f"held YELLOW for a look (rulings.yaml {LINE_RED_ONLY_RULING})"
    )

    def hold(x: Screening) -> Screening:
        flags = tuple(
            dataclasses.replace(f, source=note) if f.code == "ACCESS-LIMITED-WAY" else f
            for f in x.flags
        )
        if not any(f.code == "ACCESS-LIMITED-WAY" for f in flags):
            flags = (
                *flags,
                flag_plan.Flag(
                    "ACCESS-LIMITED-WAY", flag_plan.LOT, STREET_LINE_LIMITED_WAY, source=note
                ),
            )
        reasons = x.reasons if STREET_LINE_LIMITED_WAY in x.reasons else (
            *x.reasons, STREET_LINE_LIMITED_WAY
        )
        triage = x.triage if _WORSE[x.triage] >= _WORSE[Triage.unknown] else Triage.unknown
        return dataclasses.replace(x, flags=flags, reasons=reasons, triage=triage)

    screening, signed = hold(shown.screening), hold(shown.signed)
    if signed.colour is not flag_plan.Colour.yellow or screening.colour is flag_plan.Colour.green:
        return None
    return dataclasses.replace(shown, screening=screening, signed=signed)


#: The flag a reading carries where a check clears or misses by less than
#: its measurement tolerance.
MEASURE_TOLERANCE = "MEASURE-TOLERANCE"

#: The notes one reading's colour may rest on that a tie carries onto the
#: shown row (:func:`_tolerance_carried`): a check held only by its
#: measurement tolerance, and a hose route past the code's 150 ft that
#: passes on the 5 ft allowance (rulings.yaml 2026-11-21-fire-hose-five-ft).
_CARRIED_ON_A_TIE = frozenset({MEASURE_TOLERANCE, "FIRE-HOSE-VALIDATE"})


def _tolerance_carried(kept: Screened, other: Screened) -> Screened:
    """``kept`` with every flag of ``other`` in :data:`_CARRIED_ON_A_TIE` it
    lacks (by code and key), on the screening and the signed answer alike, its source
    saying it came from the lot's other reading. Where carrying one would
    move that answer's colour, that answer is left as it was."""

    def add(x: Screening, y: Screening) -> Screening:
        have = {(f.code, f.key) for f in getattr(x, "flags", ())}
        extra = tuple(
            dataclasses.replace(
                f,
                source="; ".join(
                    p for p in (f.source, "on the lot's other reading of its street lines") if p
                ),
            )
            for f in getattr(y, "flags", ())
            if f.code in _CARRIED_ON_A_TIE and (f.code, f.key) not in have
        )
        if not extra:
            return x
        got = dataclasses.replace(x, flags=(*x.flags, *extra))
        # A note only: never one that would move this answer's colour.
        return got if got.colour == x.colour else x

    screening, signed = add(kept.screening, other.screening), add(kept.signed, other.signed)
    if screening is kept.screening and signed is kept.signed:
        return kept
    return dataclasses.replace(kept, screening=screening, signed=signed)


def _better(first: Screened, second: Screened) -> Screened:
    """The better of one design's two readings where the applicant chooses
    between them (``private_drives.access_choice``): each is the lot as the
    code reads it for one way in, so either is a lawful plan. A second
    reading fitted on s5o's envelope was not computed (s5o cut it with the
    drive as a street) and is not offered. Compared on the colour the map
    shows, as :func:`_worse` is."""
    if second.envelope is not None and second.envelope.source == "quadfit":
        return first
    if _shown(second) < _shown(first):
        return second
    return first


#: More open facts than this on one design and its worst reading is not
#: searched: every combination of answers is a screen of its own (2**k).
BOUND_FACTS = 3

#: Where a fact flag came from when the screen could have taken the other
#: answer: nobody observed it, or the registry assumed it. A fact measured
#: TRUE on a footnote that states no number (``held``) has no worse answer
#: to try, and a measurement the screen could not take (``unmeasured``) is
#: not a yes or a no.
_BOUNDABLE = frozenset({"unobserved", "assumed"})


def _same_numbers(a: ZoneResolution, b: ZoneResolution) -> bool:
    """Whether two resolutions state the same standards: every number, every
    exemption and every gap. Where they do, the screen cannot tell them apart."""
    return (
        a.verdict == b.verdict
        and a.exempted == b.exempted
        and a.ambiguous == b.ambiguous
        and a.missing_required == b.missing_required
        and a.untrusted == b.untrusted
        and {k: v.value for k, v in a.values.items()} == {k: v.value for k, v in b.values.items()}
    )


#: The flag a plan carries where no hose route was found for its drawing.
#: Not one of the facts :func:`_bounded` answers: a combination that finds no
#: route asks the question the bounded plan is asked anyway, on its own
#: drawing, before it may be GREEN (a route found past the limit is a bind,
#: and still ends the search).
FIRE_ROUTE_UNFOUND = "MEASURE-FIRE-ROUTE"
ZONE_SPLIT = "ZONE-SPLIT"
DISTRICT_EDGE = "DISTRICT-EDGE"
PLAN_OFF_LOT = "MEASURE-PLAN-OFF-LOT"

#: How far past the lot line a drawn lane or court may stand before the plan
#: is not one the lot holds, feet: the drawing's raster (0.5 ft cells) twice
#: over. The class hunt's nine 11-43 sq ft court slivers on Portland greens
#: spread along 100 ft or more of line, under half a foot deep; the lot that
#: found this stood 4 ft past (FOLLOWUPS 201).
PLAN_OFF_LOT_FT = 1.0
#: Ground past that line smaller than this is rounding, square feet.
PLAN_OFF_LOT_MIN_SQFT = 1.0
PLAN_ON_CARVE = "MEASURE-PLAN-ON-CARVE"
PLAN_UNDRAWN = "MEASURE-PLAN-UNDRAWN"
#: How far into carved ground a drawn part may stand before it is on it,
#: feet: one raster cell (0.5 ft), which also covers the drawing's 0.1 ft
#: rounding of its rings along a carve edge the room abuts.
PLAN_ON_CARVE_FT = 0.5
#: Carved ground under the plan smaller than this is rounding, square feet.
PLAN_ON_CARVE_MIN_SQFT = 1.0
CORNER_RADIUS = "MEASURE-CORNER-RADIUS"
LEVEE_REVIEW = "LEVEE-REVIEW-ZONE"
POCKET_CITY_CODE = "POCKET-CITY-CODE"
SINGLE_HOUSE_SETBACKS = "SINGLE-HOUSE-SETBACKS"
#: The drainage districts' 100 ft levee buffer (Portland Maps
#: PPD_Flood_and_Natural_Resources/13, under ``flats/config/areas``; the file
#: says how it was fetched and that its 100 ft runs from the levee toe).
LEVEE_REVIEW_FILE = "or/multnomah/levee-review-100ft.geojson"


def _bounded(
    s: Screened,
    lot: QuadfitLot,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
    pool: dict[Any, dict[Any, Fitter]],
    fitter: Fitter | None = None,
    terrain: Any = None,
) -> Screened:
    """``s`` with the facts it is waiting on set to severity 0 where no
    answer to them could turn it red (FOLLOWUPS 37 item 3; Steph's flag plan,
    2026-10-02: a flag the lot clears even at its worst reading stays a flag,
    at severity 0, and does not hold the lot out of GREEN).

    Only a design the fact flags alone hold at yellow is tried, and only the
    facts whose flags do it: the lot is screened again under every
    combination of yes and no for them, the whole way -- the yards, the fit,
    the court, the fire route -- and the flags drop to 0 only where every
    combination clears with no miss and no new question big enough to count.
    A combination whose standards come out the same as the lot's own is the
    same screen and is not run again, nor is one whose standards match a
    combination already screened. A fact on a footnote that states no
    number (``ZoneResolution.unencoded``) has no worst reading anybody can
    compute and keeps its flag; so does every fact on a design with more
    than :data:`BOUND_FACTS` of them. Only the code's answers change here:
    what the lot's geometry says (its edges, its alley, its corner) is the
    lot's own and is not re-guessed.

    A plan held short of GREEN skipped the fire route where no route was
    found (:func:`fire_checked`); one made GREEN here is held to it now, as
    every GREEN is, and keeps its lowered flags through that re-screen.
    """
    signed = s.signed
    if s.config is None:
        return s
    if signed.binds:
        corner_can_clear = (
            all(bind.check == "fit_ft" for bind in signed.binds)
            and "corner_lot" in s.config.assumed
            and s.lot.observed.get(EASTERN_PATTERN_AREA) is True
            and "parking_rear_yard_max_pct" in s.rules.values
        )
        assumed_corner = CONDITIONS["corner_lot"].assume
        if corner_can_clear and assumed_corner is not None:
            opposite = not assumed_corner
            observed = {**lot.observed, "corner_lot": opposite}
            (alternate,) = _screen_lot_once(
                dataclasses.replace(lot, observed=observed),
                [s.design],
                rules=rules,
                policy=policy,
                relief=relief,
                step_deg=step_deg,
                roads=roads,
                bound=False,
                pool=pool,
                terrain=terrain,
                room=False,
            )
            if not alternate.signed.binds:
                def held(screening: Screening) -> Screening:
                    return dataclasses.replace(
                        screening,
                        triage=Triage.yellow,
                        binds=tuple(bind for bind in screening.binds if bind.check != "fit_ft"),
                    )

                return dataclasses.replace(
                    s,
                    screening=held(s.screening),
                    signed=held(s.signed),
                )
        return s
    reg = flag_plan.registry()
    line = flag_plan.colour_rules().yellow_at_severity
    facts = {
        flag_plan.fact_code(n): n
        for n in s.config.leans_on(s.rules.levers)
        if n not in s.rules.unencoded
    }
    held = [
        f
        for f in signed.flags
        if f.source in _BOUNDABLE and f.code in facts and flag_plan.severity_of(f, reg) >= line
    ]
    if not held:
        return s
    keys = {(f.code, f.key) for f in held}

    def zeroed(flags: tuple[flag_plan.Flag, ...]) -> tuple[flag_plan.Flag, ...]:
        return tuple(
            dataclasses.replace(f, severity=0) if (f.code, f.key) in keys else f for f in flags
        )

    lowered = zeroed(signed.flags)
    if flag_plan.colour(signed.binds, lowered, reg=reg) is not flag_plan.Colour.green:
        return s
    names = sorted({facts[f.code] for f in held})
    if len(names) > BOUND_FACTS:
        return s
    known = {(f.code, f.key) for f in signed.flags}
    layer_id = lot.layer_id or f"or/?/{lot.jurisdiction}"
    # A miss the screen let off because a held fact may exempt the lot
    # (:func:`flats.score.screen._unwaived`) screens differently once that
    # fact is answered False, on the very same numbers: the unanswered
    # reading is then no stand-in for the answered one (FOLLOWUPS 68).
    waived = frozenset().union(*(r.waived_by for r in s.rules.values.values()))
    seen = [] if waived & set(names) else [s.rules]
    # Every answer True first: the worst reading is the likeliest to bind,
    # and the first combination that binds ends the search.
    for combo in itertools.product((True, False), repeat=len(names)):
        observed = {**lot.observed, **dict(zip(names, combo))}
        try:
            config = configure(lot.facts, s.design, observed=observed)
        except ValueError:
            continue  # a world that cannot be: a child fact beside its parent's denial
        got = rules.resolve(layer_id, lot.zone, config.conditions, lot=config.measures)
        if any(_same_numbers(got, other) for other in seen):
            continue
        seen.append(got)
        (alt,) = _screen_lot_once(
            dataclasses.replace(lot, observed=observed),
            [s.design],
            rules=rules,
            policy=policy,
            relief=relief,
            step_deg=step_deg,
            roads=roads,
            bound=False,
            pool=pool,
            terrain=terrain,
            room=False,
        )
        if alt.signed.binds or any(
            (f.code, f.key) not in known
            and f.code != FIRE_ROUTE_UNFOUND
            and f.code != ZONE_SPLIT
            and f.code != DISTRICT_EDGE
            and flag_plan.severity_of(f, reg) >= line
            for f in alt.signed.flags
        ):
            return s
    if s.facts is not None and not s.facts.fire_route_tried:
        placed = s.drawing
        s = fire_checked(s, lot, roads, policy=policy, relief=relief, fitter=fitter, green=True)
        s = moved_checked(s, placed, policy=policy, relief=relief)
    return dataclasses.replace(
        s,
        screening=dataclasses.replace(s.screening, flags=zeroed(s.screening.flags)),
        signed=dataclasses.replace(s.signed, flags=zeroed(s.signed.flags)),
    )


#: The pod screened as four townhouses, each home on its own lot, where only
#: that form clears the lot (Steph 2026-10-15). Severity 2 in the registry:
#: below the yellow line, so a lot GREEN as townhouses stays GREEN with the
#: flag beside it.
LAND_DIVISION_REASON = "TOWNHOUSE_PLAT"


def townhouse(design: Design) -> Design:
    """``design`` as four townhouses on four unit lots: the same building,
    platted the other way (:class:`flats.designs.model.Plat`). Its key is
    the pod's own, so the row it answers stays the pod's row."""
    return design.model_copy(update={"plat": Plat.unit_lots})


def _plat_matters(lot: QuadfitLot, s: Screened, rules: RuleSet) -> bool:
    """Whether the townhouse form could answer this lot differently from
    ``s``, the apartment form's answer: the zone states a number, a gap or
    an exemption for unit lots that it does not state for one lot, or names
    unit lots in a path round its use table (Fairview VMU's conditional
    use). Where neither, the twin would be the same screen twice. Nor where
    the use table shuts both forms out alike and ``s`` is red on it: no
    yard or lot size the townhouse rows state can open a door the table
    keeps shut (a farm zone whose parking rules differ for townhouses).
    Always on a lot in Portland's Centers Main Street overlay, where 33.415.300.B
    bars attached houses near a transit street and the townhouse form is
    asked about it (:data:`flats.geom.pdx_overlays.MAIN_STREET_TRANSIT_FLAG`).
    Always where a land-division fact folds into its parent differently on
    the two forms (:data:`flats.rules.conditions.LAND_DIVISION_FOLDS`): the
    rule reaches the unit lots and not the one lot, so the twin is asked."""
    if lot.pdx_overlays is not None and lot.pdx_overlays.main_street:
        return True
    if _land_division_reaches(lot.observed):
        return True
    layer_id = lot.layer_id or f"or/?/{lot.jurisdiction}"
    one = configure(lot.facts, s.design, observed=lot.observed)
    two = configure(lot.facts, townhouse(s.design), observed=lot.observed)
    a = rules.resolve(layer_id, lot.zone, one.conditions, lot=one.measures)
    b = rules.resolve(layer_id, lot.zone, two.conditions, lot=two.measures)
    use_a, use_b = a.values.get("quadplex_allowed"), b.values.get("quadplex_allowed")
    if use_b is not None and any("unit_lots" in when for when, _, _ in use_b.relief):
        return True
    if _same_numbers(a, b):
        return False
    shut_alike = (
        use_a is not None
        and use_b is not None
        and use_a.value is False
        and use_b.value is False
        and use_a.relief == use_b.relief
    )
    return not (shut_alike and any(x.check == "use" for x in s.signed.binds))


def _land_division_reaches(observed: Mapping[str, bool] | None) -> bool:
    """Whether folding the land-division facts answers a parent differently
    on the townhouse form than on the one-lot form (absent is unknown)."""
    seen = dict(observed or {})
    two = fold_land_division(seen, unit_lots=True)
    one = fold_land_division(seen, unit_lots=False)
    return any(two.get(p) != one.get(p) for p in set(LAND_DIVISION_FOLDS.values()))


def land_division_flagged(s: Screened) -> Screened:
    """``s``, the townhouse form's answer, with LAND-DIVISION beside it: the
    lot clears only once it is divided into four unit lots. A record beside
    the colour -- the triage and the reasons are the twin's own."""
    flag = flag_plan.Flag(
        LAND_DIVISION,
        flag_plan.LOT,
        LAND_DIVISION_REASON,
        source="needs a land division into 4 unit lots (townhouses, each home on its own lot)",
    )

    def add(x: Screening) -> Screening:
        if any(f.code == LAND_DIVISION for f in x.flags):
            return x
        return dataclasses.replace(x, flags=(*x.flags, flag))

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def form_record(s: Screened, *, screened: bool = True) -> dict[str, Any]:
    """One form's answer: its colour and, where it is not GREEN, what holds
    it there -- the standards it misses and the questions still open, in
    the flag plan's own records. ``screened`` False where the form was not
    screened on its own because the zone says nothing different for it
    (:func:`_plat_matters`) and its answer is the other form's."""
    out: dict[str, Any] = {"colour": s.signed.colour.value}
    if s.signed.colour is not flag_plan.Colour.green:
        where = s.lot.jurisdiction
        out["binds"] = [b.as_json() for b in reason_cites.cited(s.signed.binds, s.rules, jurisdiction=where)]
        out["flags"] = [
            f.as_json()
            for f in reason_cites.cited(s.signed.flags, s.rules, jurisdiction=where)
            if f.code != LAND_DIVISION
        ]
    if not screened:
        out["screened"] = False
    return out


def forms_record(
    apartment: Screened, townhomes: Screened, *, kept: str, screened: bool = True
) -> dict[str, Any]:
    """Both forms' answers on one lot x design, and which works. A form
    works when it comes out GREEN; the lot wears the better of the two
    (``kept``). Written part way through the screen: :func:`finished_forms`
    is what the row stores. A stream permit held off the screen is asked of
    each form's own plan here (:func:`stream_checked`), or a form would read
    GREEN on a lot the permit holds YELLOW."""
    apartment, townhomes = stream_checked(apartment, apartment.lot), stream_checked(townhomes, townhomes.lot)
    green = flag_plan.Colour.green
    return {
        "works_as": works_as(apartment.signed.colour is green, townhomes.signed.colour is green),
        "kept": kept,
        APARTMENT: form_record(apartment),
        TOWNHOMES: form_record(townhomes, screened=screened),
    }


def form_carried(first: Screened, found: Screened) -> Screened:
    """``found``, ``first``'s townhouse form screened at another spot, with
    the record of both forms and the land division it needs: a search screens
    the form kept alone, which records neither."""
    if found is first or found.design.plat is Plat.one_lot or found.forms is not None:
        return found
    found = land_division_flagged(found)
    if first.forms is None:
        return found
    green = flag_plan.Colour.green
    works = works_as(first.forms[APARTMENT]["colour"] == green.value, found.signed.colour is green)
    return dataclasses.replace(
        found, forms={**first.forms, "works_as": works, "kept": TOWNHOMES, TOWNHOMES: form_record(found)}
    )


def stream_checked(s: Screened, lot: QuadfitLot) -> Screened:
    """``s`` with the stream permits the plan settles asked of the plan its row
    shows (:func:`flats.ingest.stream_setback.checked`, FOLLOWUPS 349)."""
    return stream_setback.checked(s, lot.stream_setback, shown_drawing(s.drawing))


def finished_forms(s: Screened) -> dict[str, Any] | None:
    """The record of both forms as the finished answer ``s`` leaves it, for
    the row (:func:`flats.ingest.finished_forms.finished`, FOLLOWUPS 364)."""
    worn = form_record(s)
    return forms_finished(s.forms, worn["colour"], worn.get("binds", ()), worn.get("flags", ()))


def townhouse_checked(
    lot: QuadfitLot,
    got: list[Screened],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """``got`` with each pod also screened as four townhouses, and both
    answers recorded (Steph 2026-10-15: "'Townhomes' will have separate
    lots. If we build a 4 unit apartment building, they would not." and
    "I need to know which of the two works on every lot (or if
    both/neither).").

    The pod is one building either way; what changes is the plat. As an
    apartment building it sits on the one lot it is screened on, as today.
    As townhouses the lot is divided into four unit lots, and the zone's
    townhouse standards govern each of them -- its unit-lot area, width and
    frontage four times over along the street, its townhouse setbacks, and
    a use the code grants only to "attached single-unit dwellings" or
    townhouses on their own lots (:func:`flats.score.paper.lot_standard`,
    :func:`flats.score.paper.townhouse_only`).

    Both forms are screened on every lot, GREEN or not, so the record can
    say which works (:func:`forms_record`). A lot passes if either form
    does: the townhouse answer replaces the apartment one only where its
    colour is strictly better, and then carries LAND-DIVISION (severity 2,
    below the yellow line). A tie keeps the apartment answer and raises
    nothing, but where only the townhouse one is held on nothing but what the
    search for another spot clears (:func:`flats.ingest.all_holds.alone`):
    that one is kept, to be searched. A zone that says nothing different for unit lots
    (:func:`_plat_matters`) is not screened twice: the townhouse form's
    answer is the apartment form's, and the record says so.
    """
    out = list(got)
    todo: list[int] = []
    for i, s in enumerate(got):
        if s.design.plat is not Plat.one_lot:
            continue
        if _plat_matters(lot, s, rules):
            todo.append(i)
        else:
            out[i] = dataclasses.replace(s, forms=forms_record(s, s, kept=APARTMENT, screened=False))
    if not todo:
        return out
    twins = _screen_plat(
        lot, [townhouse(got[i].design) for i in todo], rules=rules, policy=policy,
        relief=relief, step_deg=step_deg, roads=roads, terrain=terrain,
    )
    for i, twin in zip(todo, twins):
        one = got[i]
        if _COLOUR[twin.signed.colour] < _COLOUR[one.signed.colour]:
            out[i] = dataclasses.replace(
                land_division_flagged(twin), forms=forms_record(one, twin, kept=TOWNHOMES)
            )
        elif _shows_red_elsewhere(lot, one, twin):
            # RED both ways on the side-door search: the form that fits is
            # the one whose RED is shown (:func:`_side_red_elsewhere`).
            out[i] = dataclasses.replace(twin, forms=forms_record(one, twin, kept=TOWNHOMES))
        elif one.signed.colour is twin.signed.colour and all_holds.alone(twin) and not all_holds.alone(one):
            # YELLOW both ways, and only the townhouses on what a search for
            # another spot may clear (FOLLOWUPS 363): that one is searched.
            out[i] = dataclasses.replace(
                land_division_flagged(twin), forms=forms_record(one, twin, kept=TOWNHOMES)
            )
        else:
            out[i] = dataclasses.replace(one, forms=forms_record(one, twin, kept=APARTMENT))
    return out


def _townhouse_unfinished(s: Screened) -> bool:
    """Whether ``s``, a finished answer short of GREEN, is the apartment form
    kept over townhouses that had come out as well or better part way
    through (``s.forms`` as :func:`townhouse_checked` wrote it). Not where
    they were RED there, nor where the zone asks nothing different of them."""
    forms = s.forms or {}
    twin = forms.get(TOWNHOMES) or {}
    colour = twin.get("colour")
    return (
        s.signed.colour is not flag_plan.Colour.green
        and forms.get("kept") == APARTMENT
        and twin.get("screened") is not False
        and colour in (flag_plan.Colour.green.value, flag_plan.Colour.yellow.value)
        and _COLOUR[flag_plan.Colour(colour)] <= _COLOUR[s.signed.colour]
    )


def townhouse_end_checked(
    designs: Sequence[Design], got: Sequence[Screened], *, again: Callable[[Sequence[Design]], list[Screened]]
) -> list[Screened]:
    """``got`` -- the whole screen's finished answers -- with each lot short of
    GREEN on the apartment form put through the whole screen as townhouses
    too, wherever those tied or beat it part way (FOLLOWUPS 369).

    :func:`townhouse_checked` compares the forms before the last checks and a
    tie keeps the apartment plan. Where a last check then fails that plan (the
    six-step cap, the room for the steps, a stream), the townhouses, often
    standing on another spot, were never asked (1S1E06CB  -02800). ``again``
    is every step there is, asked of the townhouse design from the start: its
    own yards, stalls and width per home, each doubtful reading of the lot,
    and nothing carried over from the apartment plan. Its answer is taken
    only where strictly better, with the land division beside it, and either
    way both finished answers are recorded. A GREEN lot is never asked, so
    none can fall."""
    out = list(got)
    for i, (design, s) in enumerate(zip(designs, got)):
        if not _townhouse_unfinished(s):
            continue
        (alt,) = again([townhouse(design)])
        if _COLOUR[alt.signed.colour] < _COLOUR[s.signed.colour]:
            out[i] = dataclasses.replace(land_division_flagged(alt), forms=forms_record(s, alt, kept=TOWNHOMES))
        else:
            out[i] = dataclasses.replace(s, forms=forms_record(s, alt, kept=APARTMENT))
    return out


def screen_lot(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """Screen one lot against every design, each as an apartment building
    on the one lot and as four townhouses on four unit lots, the better
    kept and both recorded (:func:`townhouse_checked`). Both forms go
    through :func:`_screen_plat`, which measures from the sidewalk
    easement line where the lot has one.

    A design the code's entrance standard makes face the street, and that
    missed its fit facing one, is searched once more with its doors free to
    face a side yard (:func:`side_door_checked`).

    Where a ruling lets the drive be narrower than the pod's lane and the
    lane missed, the whole of that is done once more with the narrow drive
    (:func:`narrow_lane_checked`).

    Last, once, on the answer all of that kept: the six-step cap at the
    doors and the room for their steps (:func:`foundation_checked`).

    And where the lot's code prints a street's right-of-way as a range, a
    plan RED at the widest is all of that once more at the narrowest
    (:func:`road_range_checked`).

    Last of all, a plan RED only on where it stands is all of that once more
    with the building turned the other way round, kept where its colour is the
    better (:func:`flats.ingest.turned.turned_checked`). A plan RED through
    all of it on its steps' room alone takes the YELLOW the last tries for
    that room found, if any (:func:`spared`).

    And after everything, a plan still RED whose one row of stalls stands
    wider than two facing rows would is all of that once more with the
    stalls in two rows on one aisle, kept only where strictly better
    (:func:`two_rows_checked`, FOLLOWUPS 282).

    And a GREEN kept as the worse of two readings of the lot is screened with
    each other reading alone, and stands only where that is GREEN too
    (:func:`flats.ingest.each_reading.checked`, FOLLOWUPS 302(b)).

    A lot all of that (:func:`_finished`) leaves short of GREEN as an
    apartment building is all of it once more as townhouses alone, taken only
    where strictly better (:func:`townhouse_end_checked`, FOLLOWUPS 369)."""
    def finished(some: Sequence[Design]) -> list[Screened]:
        return _finished(
            lot, some, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )

    return townhouse_end_checked(designs, finished(designs), again=finished)


def _finished(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """Every step :func:`screen_lot` describes, up to its last: the finished
    answer on the form the two were chosen between early."""
    def full(some: Sequence[Design]) -> list[Screened]:
        return _screen_lot_full(
            lot, some, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )

    def plain(some: Sequence[Design]) -> list[Screened]:
        return _screen_lot_plain(
            lot, some, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )

    # A plan held only on its court drawn in a front yard is screened again
    # with other spots tried for it (sizer lead 4, PARKING-COURT-FRONT-YARD).
    def placed(some: Sequence[Design]) -> list[Screened]:
        return court_spot.court_spot_checked(lot, some, full(some), again=full)

    def whole(some: Sequence[Design]) -> list[Screened]:
        return spared(
            turned_checked(lot, some, placed(some), again=lambda more: spared(placed(more)), first=plain)
        )

    # The two-row court (FOLLOWUPS 282) is the whole screen's last try, so it
    # runs inside the court-setback hold like every other try (rel22 merge).
    def once(some: Sequence[Design]) -> list[Screened]:
        return two_rows_checked(some, whole(some), again=whole)

    if _COURT_SETBACK.get() is not None:
        return once(designs)
    got = court_setback_settled(lot, designs, once)
    # A plan held on the spot its drive was drawn at: the whole of that once
    # more with the plan stood where the drive clears, kept only where every
    # check passes (FOLLOWUPS 318).
    by = drive_elsewhere.DriveTry(
        missed=drive_spot_missed, ranks=street_line_ranks, doors=_doors_clear, routed=drive_needs_route,
    )

    def again(here: QuadfitLot, design: Design) -> Screened | None:
        found = _finished(
            here, [design], rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
            terrain=terrain,
        )
        return next((s for s in found if s.design.key == design.key), None)

    first = list(got)
    got = drive_elsewhere.replaced(
        lot, got, by=by, run=again, fronts=lambda s: _fronts_on_offer(lot, s), fronting=_front_taken,
    )
    # And a plan held on two or more readings of its spot at once: the same,
    # each spot asked for all of them together (FOLLOWUPS 325).
    got = drive_elsewhere.replaced(
        lot, got,
        by=dataclasses.replace(
            by,
            every=lambda s, here: _spot_holds_clear(s, here, policy=policy, relief=relief),
            end=lambda s, here: all_holds.end_clear(_end_read(s, here, roads, policy=policy, relief=relief)),
        ),
        run=again, fronts=lambda s: _fronts_on_offer(lot, s),
        fronting=lambda way: only_orientation(way) if isinstance(way, Orientation) else _front_taken(way),
        search=all_holds.SEARCH,
    )
    got = [form_carried(a, b) for a, b in zip(first, got, strict=True)]
    settled = [front_max_held(planner_tie_noted(lot, s)) for s in got]

    def stated(here: QuadfitLot, design: Design) -> Screened:
        (one,) = screen_lot(
            here, [design], rules=_StatedSideYard(rules),  # type: ignore[arg-type]
            policy=policy, relief=relief, step_deg=step_deg, roads=roads, terrain=terrain,
        )
        return one

    def alone(here: QuadfitLot, design: Design, yards: Mapping[str, float] | None = None) -> Screened:
        (one,) = _finished(
            here, [design], rules=_Raised(rules, yards) if yards else rules,  # type: ignore[arg-type]
            policy=policy, relief=relief, step_deg=step_deg, roads=roads, terrain=terrain,
        )
        return one

    def depths(here: QuadfitLot) -> tuple[float, ...]:
        bound = depth_bound_ft(here)
        return depth_readings_to(rules, bound) if bound is not None else ()

    def standards(here: QuadfitLot, design: Design, answers: dict[str, bool]) -> ZoneResolution | None:
        try:
            config = configure(here.facts, design, observed={**here.observed, **answers})
        except ValueError:
            return None  # a world that cannot be, as in _bounded
        eased = _Eased(rules, here.sidewalk_easement_ft) if here.sidewalk_easement_ft else rules
        layer_id = here.layer_id or f"or/?/{here.jurisdiction}"
        return eased.resolve(layer_id, here.zone, config.conditions, lot=config.measures)

    # Every check above ran on the reading kept: each other reading a GREEN
    # rests on is put through them on its own (FOLLOWUPS 302(b)).
    final = each_reading.checked(lot, designs, settled, each_reading.Screen(
        run=alone, depths=depths, standards=standards, same=_same_numbers,
        rank_unknown=_rank_unknown, boundable=_BOUNDABLE,
        yards=lambda s: setback_doubts(s.rules), yards_held=_single_house_held,
        side_yard=_in_silent_side_yard,
        run_stated=stated, side_yard_held=_side_yard_held,
    ))
    # Last, on the plan the row shows: every step above may stand it elsewhere
    # (FOLLOWUPS 349). A step added later goes above this line.
    return [stream_checked(s, lot) for s in final]


def _spot_holds_clear(s: Screened, lot: QuadfitLot, *, policy: SlackPolicy, relief: ReliefPolicy) -> bool:
    """Whether ``s``, a plan drawn at another spot and not screened there yet,
    clears there what is read off the drawing: its court, doors and court's
    end (:func:`flats.ingest.all_holds.spot_clear`), a buffer owed along a lot
    line, an alley's fire corridor and an entrance walkway, the maximum front
    setback and the setback the code bars a drive through."""
    if not all_holds.spot_clear(s) or lot_line_buffer.stands_in(s, lot) or not plan_clearances.stands_clear(s, lot):
        return False
    if s.facts is not None and s.rules.get("setback_front_max_ft") is not None:
        if not _front_max_clear(_front_max_screened(s, policy=policy, relief=relief)):
            return False
    read = drive_setback_checked(s, policy=policy, relief=relief)
    return screen_mod.DRIVE_SETBACK_CHECK not in read.signed.unchecked


def _end_read(s: Screened, lot: QuadfitLot, roads: Any, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s``, a plan screened at another spot, as the checks at the end of
    :func:`_screen_lot_once` that read a drawing leave it. The whole screen
    asks them all again of the plan it keeps: this only passes a spot over."""
    s = moved_checked(s, None, policy=policy, relief=relief)
    s = kept_checked(s, lot, policy=policy, relief=relief)
    s = side_max_checked(s, policy=policy, relief=relief)
    s = drive_setback_checked(s, policy=policy, relief=relief)
    s = strip_drive_checked(s, lot, policy)
    s = rear_court_checked(s, policy=policy, relief=relief)
    s = court_yard_checked(s, policy=policy, relief=relief)
    s = alley_court_checked(s, policy=policy, relief=relief)
    s = drive_throat_checked(s, policy=policy, relief=relief)
    s = sight_driveway_checked(s, lot, roads, policy=policy, relief=relief)
    s = sight_corner_court_checked(s, lot, policy=policy, relief=relief)
    s = entrance_drawn_checked(s, policy=policy, relief=relief)
    s = doors_vehicle_checked(s, policy=policy, relief=relief)
    s = plan_on_carve_checked(plan_on_lot_checked(s, lot), lot)
    s = plan_parking_checked(s, lot)
    s = lot_line_buffer.checked(s, lot)
    s = plan_clearances.entrance_walkway_checked(plan_clearances.alley_centreline_checked(s, lot), lot)
    s = court_end_checked(drive_touch_checked(s))
    s = drive_spot_checked(drive_street_checked(s, lot), lot)
    s = access_setback.checked(l_court_checked(s))
    return driveway_lot_line_checked(s, policy)


def _doors_clear(s: Screened, terrain: Any) -> Callable[[Screened], bool]:
    """Whether ``s`` stood at another spot has its doors' steps clear there
    (:func:`flats.ingest.foundation_cap.clear_of`, as
    :func:`flats.ingest.passing_plan.spot_checked` reads it)."""
    inputs = cap_inputs(s)

    def clear(at: Screened) -> bool:
        plan = at.drawing or {}
        use = {**inputs, **drive_inputs(at)}
        if not plan.get("lane") and plan.get(side_drive.KEY):
            use = {
                **inputs,
                "drive": steps_drive_of(at, at.screened_on or at.lot),
                "drive_key": (side_drive.KEY, tuple(map(tuple, plan[side_drive.KEY]))),
            }
        return foundation_cap.clear_of(foundation_cap.facts_of(at, terrain=terrain, **use))

    return clear


@contextlib.contextmanager
def _front_taken(front: float) -> Iterator[None]:
    """Screen with ``front`` the one street the owner names the front
    (:data:`_FRONT_TAKEN`)."""
    token = _FRONT_TAKEN.set(front)
    try:
        yield
    finally:
        _FRONT_TAKEN.reset(token)


def _with_court_setback(on: bool, run: Callable[[], Any]) -> Any:
    """``run()`` with the court-setback hold on or off (:data:`_COURT_SETBACK`)."""
    token = _COURT_SETBACK.set(on)
    try:
        return run()
    finally:
        _COURT_SETBACK.reset(token)


def _shown_both(s: Screened) -> tuple[int, int]:
    """Both readings' colours, as the map ranks them (green lowest)."""
    return _COLOUR[s.signed.colour], _COLOUR[s.screening.colour]


def setback_held(s: Screened) -> bool:
    """Whether ``s``'s drawn court stands inside the code's parking setback
    from a street lot line (:func:`court_in_street_setback`, the hold on),
    on a plan not RED both ways."""
    from shapely.geometry import Polygon

    if s.signed.colour is flag_plan.Colour.red and s.screening.colour is flag_plan.Colour.red:
        return False
    drawing = s.drawing
    if not drawing or not drawing.get("fits"):
        return False
    court = drawing.get("court")
    if not (court and len(court) >= 4):
        return False
    return bool(_with_court_setback(True, lambda: court_in_street_setback(s, Polygon(court))))


def _court_held(s: Screened) -> Screened:
    """``s`` held out of GREEN on the court setback (COURT_FRONT_YARD,
    PARKING-COURT-FRONT-YARD), as :func:`court_yard_checked` holds it,
    without screening again: the answer ``s`` is final, and a screen from
    its facts would drop what the steps after the hold added. A RED
    reading is left as it is."""
    from flats.score.screen import _flagged

    (flag,) = _flagged(
        s.rules, s.design, [("PARKING-COURT-FRONT-YARD", COURT_FRONT_YARD, {"source": COURT_FRONT_YARD_RULING})]
    )

    def hold(x: Screening) -> Screening:
        if x.colour is flag_plan.Colour.red:
            return x
        reasons = x.reasons if COURT_FRONT_YARD in x.reasons else (*x.reasons, COURT_FRONT_YARD)
        triage = x.triage if _WORSE[x.triage] >= _WORSE[Triage.unknown] else Triage.unknown
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    facts = s.facts if s.facts is None else dataclasses.replace(s.facts, court_front_yard=True)
    return dataclasses.replace(s, screening=hold(s.screening), signed=hold(s.signed), facts=facts)


#: Places whose code lets an official, not the owner, name the front of a
#: corner lot whose street sides are of equal length, though the screen tries
#: each as an owner's choice: Canby 16.04.320, "If the sides are of
#: approximately equal length, the City Planner may designate the lot front"
#: (``or/clackamas/canby/16.04/16.04.320.txt#L5``). Multnomah 39.2000 says
#: nothing of ties and is left as it is (coordinator 2026-12-18).
PLANNER_TIE_PLACES = frozenset({"or/clackamas/canby"})
#: The ruling the note rests on (:func:`planner_tie_noted`).
PLANNER_TIE_RULING = (
    "coordinator call, rulings.yaml 2026-12-18-canby-equal-corner-planner-flag, on Steph's "
    "2026-10-15-clear-objective-green-flag; or/clackamas/canby/16.04/16.04.320.txt#L5"
)


def planner_tie_noted(lot: QuadfitLot, s: Screened) -> Screened:
    """``s`` with the note CORNER-FRONT-PLANNER where the screen took the
    owner's choice between two equal street sides of a corner lot in a place
    whose code gives that choice to the City Planner
    (:data:`PLANNER_TIE_PLACES`): "Canby: on an equal corner the City Planner
    may designate the front (16.04.320); the screen took the front that
    fits". The planner's pick is a judgement, so the colour does not move
    (coordinator call 2026-12-18, on Steph's 2026-10-15 judgement-only rule).
    A RED reading is left as it is; the rest of the corner's screen and the
    court-setback hold (:func:`court_setback_readings`) both try each front."""
    rules = s.rules
    if rules is None or getattr(rules, "jurisdiction", None) not in PLANNER_TIE_PLACES:
        return s
    if front_lot_line_rule(rules) != "shortest" or len(code_fronts(lot.edges, "shortest")) < 2:
        return s
    if front_doubt(lot.edges, "shortest"):
        return s  # not equal, but unread: the plan is held to each front
    from flats.score.screen import _flagged

    (note,) = _flagged(
        rules, s.design, [("CORNER-FRONT-PLANNER", CORNER_TIE_PLANNER, {"source": PLANNER_TIE_RULING})]
    )

    def noted(x: Screening) -> Screening:
        if x.colour is flag_plan.Colour.red or any(f.code == note.code for f in x.flags):
            return x
        return dataclasses.replace(x, flags=(*x.flags, note))

    return dataclasses.replace(s, screening=noted(s.screening), signed=noted(s.signed))


#: The street a corner's plan is made to front (:func:`court_setback_settled`):
#: :func:`_screen_lot_once` offers only it where the code offers it. None:
#: every front the code offers.
_FRONT_TAKEN: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "front_taken", default=None
)


def _settled_once(
    designs: Sequence[Design], run: Callable[[Sequence[Design]], list[Screened]]
) -> tuple[list[Screened], list[Screened]]:
    """:func:`court_setback_settled`'s answer for one choice of front, and
    the answer with the hold off it was capped by."""
    off = _with_court_setback(False, lambda: run(designs))
    off = spot_redrawn(designs, run, off)
    if not any(setback_held(p) for p in off):
        return off, off
    on = _with_court_setback(True, lambda: run(designs))
    by_key = {r.design.key: r for r in on}
    out: list[Screened] = []
    for p in off:
        if not setback_held(p):
            out.append(p)
            continue
        r = by_key.get(p.design.key)
        kept = r is not None and (_shown_both(r) == _shown_both(p) or court_spot.opens(p, r))
        out.append(r if kept else _court_held(p))
    return out, off


#: Whether :func:`spot_redrawn` runs: off only for a test that wants the
#: screen without it.
SPOT_REDRAWN = True


def spot_redraw_worth(p: Screened) -> bool:
    """Whether ``p`` -- a plan's answer with the court-setback hold off --
    might give way to the plan the hold-on screen draws (:func:`spot_redrawn`):
    its map colour (the signed reading) YELLOW with the ground grade under its
    spot among what holds it (CLOSER_LOOK_SLOPE), drawn, with no bind and
    neither reading RED, in a place whose code keeps parking back from this
    plan's street lines (:func:`court_setback_lines`, the hold on): only
    there does the hold-on screen draw the plan anywhere else."""
    views = (p.screening, p.signed)
    if p.signed.colour is not flag_plan.Colour.yellow or "CLOSER_LOOK_SLOPE" not in getattr(p.signed, "reasons", ()):
        return False
    if not (p.drawing or {}).get("fits") or any(foundation_cap._red(x) or x.binds for x in views):
        return False
    return bool(_with_court_setback(True, lambda: court_setback_lines(p)))


def spot_redraw_kept(p: Screened, r: Screened | None) -> Screened:
    """``p``, or ``r`` -- the same plan from the screen with the court-setback
    hold on -- where ``r`` passes everything ``p`` does and is GREEN: drawn,
    its court clear of the setback, the signed reading GREEN, the other
    reading no worse, no bind, no failed check ``p`` lacks, its steps with
    room, nothing held that ``p`` did not hold, and what ``p`` held that ``r``
    does not only what the spot reads (:data:`flats.ingest.passing_plan.
    SPOT_HELD`: the ground grade, the doors' readings). The court-setback
    redraw is then the other spot the passing-plan search would have taken
    (Steph 2026-11-03, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred:
    "If any layout passes every check, show green with that layout")."""
    if r is None or not (r.drawing or {}).get("fits") or setback_held(r):
        return p
    if r.signed.colour is not flag_plan.Colour.green or _COLOUR[r.screening.colour] > _COLOUR[p.screening.colour]:
        return p
    if any(foundation_cap._red(x) or x.binds for x in (r.screening, r.signed)) or foundation_cap.stair_hits(r):
        return p
    if _fails(r) - _fails(p):
        return p
    held = passing_plan.held
    if held(r.signed) - held(p.signed) or held(r.screening) - held(p.screening):
        return p
    if not (held(p.signed) - held(r.signed)) <= passing_plan.SPOT_HELD:
        return p
    return r


def spot_redrawn(
    designs: Sequence[Design], run: Callable[[Sequence[Design]], list[Screened]], off: list[Screened]
) -> list[Screened]:
    """``off`` -- the screen's answers with the court-setback hold off -- with
    each plan YELLOW on the ground grade under its spot (:func:`spot_redraw_worth`)
    screened again with the hold on, and that answer kept where it passes
    every check ``off``'s does and is GREEN (:func:`spot_redraw_kept`).

    The hold-on screen ranks the court's windows by the setback and may
    stand the building elsewhere; a spot that reads flatter there is a
    layout that passes every check, which the hold-off answer's own spot
    searches (:mod:`flats.ingest.flatter`, :mod:`flats.ingest.passing_plan`)
    did not list (rel22 move read, finding C: 1S2E15DD-02700, 5.29% on the
    first spot, 4.71% on the redrawn one, against the 5% line). Before this,
    a redraw that raised a colour was never taken (court-setback-2 finding
    5); it is still not, but for this: a YELLOW only on its spot's grade to
    the GREEN of a plan whose court the hold has cleared."""
    if not SPOT_REDRAWN:
        return off
    keys = {p.design.key for p in off if spot_redraw_worth(p)}
    if not keys:
        return off
    on = _with_court_setback(True, lambda: run([d for d in designs if d.key in keys]))
    by_key = {r.design.key: r for r in on}
    return [spot_redraw_kept(p, by_key.get(p.design.key)) if p.design.key in keys else p for p in off]


def _fronts_on_offer(lot: QuadfitLot, s: Screened) -> tuple[float, ...]:
    """The other streets ``s``'s owner could have named the front of a corner
    lot, where the code lets the owner choose and keeps the better answer;
    empty where the code fixes the front or keeps the worse."""
    if s.front_deg is None or lot.edges is None or s.rules is None:
        return ()
    rule = front_lot_line_rule(s.rules)
    if rule == CORNER_WORSE or (rule == CORNER_ENTRANCE and s.design.door_face != "width"):
        return ()
    if front_doubt(lot.edges, rule):
        return ()
    fronts = corner_fronts(
        lot.edges,
        rule,
        min_depth_ft=front_min_depth_ft(s.rules, s.design),
        rear_rule=s.rules.get("rear_lot_line_corner"),
    )
    if len(fronts) < 2:
        return ()
    return tuple(f for f in fronts if bearing_delta(float(f), float(s.front_deg)) > 1e-6)


def court_setback_settled(
    lot: QuadfitLot,
    designs: Sequence[Design],
    run: Callable[[Sequence[Design]], list[Screened]],
) -> list[Screened]:
    """``run(designs)`` (a lot's whole screen) with the court-setback hold
    (:func:`court_setback_readings`) only ever LOWERING a colour
    (court-setback-2, rel20b move read findings 2 to 5).

    First the screen with the hold off (the answer before it). A plan whose
    court stands clear of the setback, or that is RED, is that answer. A plan
    whose court stands in it is screened again with the hold on -- the
    drawing searches for a window whose court clears it, and every step
    reads the hold -- and that answer is kept only where it shows the same
    colours; otherwise the first answer is held YELLOW on the court
    (:func:`_court_held`). So a redraw that clears the court keeps a GREEN,
    a redraw that turns a plan RED on another check (findings 3 and 4: the
    searches with every window excluded) leaves it the YELLOW of the hold,
    and a redraw that would raise a colour (finding 5: 1S2E07DD-06900,
    1S2E15DD-02700) is not taken -- but for a plan YELLOW only on its spot's
    grade whose redraw passes every check (:func:`spot_redrawn`, the rel22
    move read's finding C: 1S2E15DD-02700 is GREEN on the redrawn spot), and
    a plan YELLOW only on where its court and drive are drawn, stood at a spot
    that passes every check (:func:`flats.ingest.court_spot.opens`).

    On a corner whose owner may name either street the front (Portland
    33.910, ``or/multnomah/portland/33.910/33.910.030.txt#L543-L544``: "If
    two or more street lot lines are of equal length, then the applicant or
    property owner can choose"), a plan still held is screened again under
    each other front on offer, the whole screen under that one front
    (:data:`_FRONT_TAKEN`), and that answer kept where it is better -- never
    better than the first answer under the front first chosen (finding 2)."""
    got, first = _settled_once(designs, run)
    out: list[Screened] = []
    for s in got:
        others = _fronts_on_offer(lot, s) if setback_held(s) else ()
        cap = next((p for p in first if p.design.key == s.design.key), None)
        best = s
        for f in others if cap is not None else ():
            token = _FRONT_TAKEN.set(float(f))
            try:
                alt = next(
                    (a for a in _settled_once([s.design], run)[0] if a.design.key == s.design.key),
                    None,
                )
            finally:
                _FRONT_TAKEN.reset(token)
            # Better than the plan held, and never better than the first
            # answer under the front first chosen, on either reading.
            if (
                alt is not None
                and _shown_both(alt) < _shown_both(best)
                and all(a >= c for a, c in zip(_shown_both(alt), _shown_both(cap)))
            ):
                best = alt
        out.append(best)
    return out


def _screen_lot_full(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """:func:`screen_lot` with the building whichever way round the fit stands it."""
    def whole(some: Sequence[Design]) -> list[Screened]:
        return _screen_lot_whole(
            lot, some, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )

    def answered(some: Sequence[Design]) -> list[Screened]:
        return spared(whole(some))

    got = road_range_checked(lot, designs, whole(designs), again=answered)
    got = street_side_drive_checked(lot, designs, got, again=answered)

    def unstripped(marked: QuadfitLot, some: Sequence[Design]) -> list[Screened]:
        return spared(_screen_lot_full(
            marked, some, rules=_Waived(rules, (STRIP_FIELD,)),  # type: ignore[arg-type]
            policy=policy, relief=relief, step_deg=step_deg, roads=roads, terrain=terrain,
        ))

    def stated(s: Screened) -> float:
        here = s.screened_on or lot
        config = configure(here.facts, s.design, observed=here.observed)
        layer_id = here.layer_id or f"or/?/{here.jurisdiction}"
        return lot_line_buffer_ft(rules.resolve(layer_id, here.zone, config.conditions, lot=config.measures))

    return strip_held_checked(lot, designs, got, again=unstripped, stated=stated)


def _read_waived(s: Screened) -> bool:
    """Whether ``s`` was already read on rules that state no strip
    (:func:`strip_waived`), so its own rules say 0 ft."""
    facts = getattr(s, "facts", None)
    return facts is not None and bool(facts.strip_waived)


def _strip_held_red(s: Screened, lot: QuadfitLot, strip_ft: float | None = None) -> bool:
    """Whether ``s`` is RED only on checks its placement decides
    (:data:`STRIP_PLACED`), in a zone that holds a planted strip off the lot
    lines it has not bound (``parking_lot_line_buffer_binds`` unset: Steph
    2026-10-04, "Let's have strips be a flag for yellow at this time";
    Beaverton's 6 ft curb, rulings.yaml 2026-12-10-beaverton-parking-curb-owed,
    "never RED"). ``strip_ft`` is the width the code states, where ``s``'s
    own rules no longer do (:func:`_read_waived`); None reads them."""
    if not _red(s) or s.rules is None:
        return False
    facts = lot.facts
    if facts.strip_waived or facts.strip_drawn or facts.stalls_assigned:
        return False
    strip = lot_line_buffer_ft(s.rules) if strip_ft is None else strip_ft
    if strip <= 0 or s.rules.get("parking_lot_line_buffer_binds") is True:
        return False
    # What makes it RED is its binds; a check that fails only as a note (a
    # near miss, a flag) is not what holds it, and the second reading
    # answers for itself whatever it finds.
    binds = [b for x in (s.screening, s.signed) for b in x.binds]
    failed = {b.check for b in binds}
    if not failed or not failed <= STRIP_PLACED:
        return False
    return not any(
        b.check in ("fit_ft", "fit_across_ft", STEEP_GROUND) and (b.shortfall or 0.0) > STRIP_HELD_REACH * strip
        for b in binds
    )


def strip_held_checked(
    lot: QuadfitLot,
    designs: Sequence[Design],
    got: list[Screened],
    *,
    again: Callable[[QuadfitLot, Sequence[Design]], list[Screened]],
    stated: Callable[[Screened], float],
) -> list[Screened]:
    """``got`` with each plan RED only where it stands
    (:func:`_strip_held_red`) screened once more, the whole way -- the fit,
    every re-placement, the six-step cap and the room for the steps -- on
    rules that state no strip (rel19-fix, Beaverton's 6 ft curb).

    :func:`strip_waived` reads the plan again without the strip inside the
    chain, so it reaches only a miss the fit's sums make; a placement the
    strip pushed onto steeper ground, against a lot line or out of room for
    its steps fails after it, on checks it never saw (rel19 bound: 184
    Beaverton lots RED where the ruling says YELLOW), and on a roomy lot the
    strip moved a building that stood clear of it to a spot that fails (29
    lots). So, once, on the answer every search kept:

    1. The plan without the strip, marked drawn
       (:attr:`LotFacts.strip_drawn`). Kept where it is not RED and its
       drawn court (and lane, where the strip reaches it) stands the
       strip's width off every lot line that is not a street
       (:func:`strip_drawn_clear`): the strip is kept as drawn, a note
       below the yellow line (PARKING-STRIP-DRAWN). Measured, not assumed.
    2. Else the plan without the strip, marked waived
       (:attr:`LotFacts.strip_waived`). Kept where it is not RED: YELLOW
       with PARKING-STRIP-UNCONFIRMED, never GREEN.
    3. Else the RED stands.

    A plan :func:`strip_waived` had already read without the strip, RED
    since on its steps or its cap (rel19-fix move read, finding 2: 324 lots,
    1S102CC02700), starts at step 2: its own rules say 0 ft, so the width is
    read off the zone's (``stated``) and it is never measured against its
    own (:func:`strip_drawn_clear` calls any plan clear of 0 ft).

    Only ever RED -> YELLOW, or RED -> the colour of a drawn plan that keeps
    the strip."""
    todo = [
        i for i, s in enumerate(got)
        if _red(s) and _strip_held_red(s, lot, stated(s) if _read_waived(s) else None)
    ]
    if not todo:
        return got
    out = list(got)
    drawn = dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, strip_drawn=True))
    left = [i for i in todo if _read_waived(got[i])]
    fresh = [i for i in todo if i not in left]
    for i, a in zip(fresh, again(drawn, [designs[i] for i in fresh]) if fresh else ()):
        if not _red(a) and strip_drawn_clear(a, lot, got[i].rules):
            out[i] = a
        else:
            left.append(i)
    if not left:
        return out
    left.sort()
    waived = dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, strip_waived=True))
    for i, a in zip(left, again(waived, [designs[i] for i in left])):
        if not _red(a):
            out[i] = a
    return out


def _screen_lot_whole(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """:func:`screen_lot` at the widths the jurisdiction files hold, the
    strip's other readings kept only where no worse
    (:func:`strip_alternates_kept`)."""
    def whole() -> list[Screened]:
        return _screen_lot_whole_once(
            lot, designs, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )

    got = whole()
    if not any(_took_alternate(s) for s in got):
        return got
    with strip_alternates_off():
        plain = whole()
    return [strip_alternate_kept(a, p) if _took_alternate(a) else a for a, p in zip(got, plain)]


#: Whether :func:`strip_waived`'s drawn-strip reading (in the places where the
#: strip is designed in) and :func:`stalls_assigned` may be tried. Switched
#: off for :func:`_screen_lot_whole`'s second screen of a lot that took one.
_STRIP_ALTERNATES: contextvars.ContextVar[bool] = contextvars.ContextVar("strip_alternates", default=True)

#: Whether :func:`strip_drive_placed` may stand a plan elsewhere for its
#: planted strip. Switched off for :func:`foundation_checked`'s reading of the
#: plan as first drawn (rel21b move read, finding 2). None: off, and a drive's
#: gap no plan draws only marked (:func:`gap_hold_waits`).
_STRIP_PLACING: contextvars.ContextVar[bool | None] = contextvars.ContextVar("strip_placing", default=True)


@contextlib.contextmanager
def strip_placing_off() -> Iterator[None]:
    """Screen with no plan stood elsewhere for its planted strip, slid off a
    lot line it is credited with clearing, or stood elsewhere for its paving
    (:attr:`Screened.strip_moved`, :attr:`Screened.slid`)."""
    token = _STRIP_PLACING.set(False)
    try:
        yield
    finally:
        _STRIP_PLACING.reset(token)


@contextlib.contextmanager
def gap_hold_waits() -> Iterator[None]:
    """:func:`strip_placing_off`, and a plan whose drive's gap no placement
    draws only marked (:attr:`Screened.gap_undrawn`), so the YELLOW it takes
    for that does not choose another plan over it. The caller reads
    :func:`driveway_lot_line_checked` on the answer kept, outside."""
    token = _STRIP_PLACING.set(None)
    try:
        yield
    finally:
        _STRIP_PLACING.reset(token)


#: The notes the strip's other readings leave on the answer they win.
_ALTERNATE_FLAGS = frozenset({"PARKING-STRIP-DRAWN", "PARKING-STALLS-ASSIGNED"})


@contextlib.contextmanager
def strip_alternates_off() -> Iterator[None]:
    """Screen with neither the drawn-strip reading nor assigned stalls."""
    token = _STRIP_ALTERNATES.set(False)
    try:
        yield
    finally:
        _STRIP_ALTERNATES.reset(token)


def _took_alternate(s: Screened) -> bool:
    """Whether ``s`` stands on the drawn-strip reading or assigned stalls."""
    facts = s.facts
    if facts is not None and (facts.strip_drawn or facts.stalls_assigned):
        return True
    return any(f.code in _ALTERNATE_FLAGS for x in (s.screening, s.signed) for f in x.flags)


def _holding_flags(s: Screened) -> frozenset[str]:
    """The flags on ``s``, either reading, at a severity that holds a lot
    out of GREEN (``yellow_at_severity``)."""
    line = flag_plan.colour_rules().yellow_at_severity
    return frozenset(
        f.code for x in (s.screening, s.signed) for f in x.flags if flag_plan.severity_of(f) >= line
    )


def strip_alternate_kept(alt: Screened, plain: Screened) -> Screened:
    """``alt`` -- the whole screen's answer standing on the strip's other
    reading (the drawn strip, or Hillsboro's assigned stalls) -- where it is
    no worse than ``plain``, the whole screen's answer without it; else
    ``plain`` (coordinator 2026-12-06, the rule the re-stands keep).

    The other reading replaces a plan the strip's sums missed at the point
    it is taken, but what follows reads only the plan kept: the side-door
    and narrow-lane searches run only for a plan that missed, and the
    six-step cap and stair room land on the new placement. So the swap can
    end worse (lane drive-to-side-line's sample: 1N127DB04600 YELLOW to
    RED on the steps cap, 1S113BB05000 GREEN to YELLOW). Kept only where
    neither reading's colour is worse; where the map colour is the same,
    also no check failed that ``plain`` passes and no flag at the holding
    severity ``plain`` lacks. A strictly better map colour is kept: a
    YELLOW is no worse than the RED the strip's sums leave."""
    for a, p in ((alt.screening, plain.screening), (alt.signed, plain.signed)):
        if _COLOUR[a.colour] > _COLOUR[p.colour]:
            return plain
    if _COLOUR[alt.signed.colour] < _COLOUR[plain.signed.colour]:
        return alt
    if _fails(alt) - _fails(plain):
        return plain
    if _holding_flags(alt) - _holding_flags(plain):
        return plain
    return alt


def _screen_lot_whole_once(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """:func:`_screen_lot_whole` with whatever strip readings it takes."""
    def once(some: Sequence[Design] = designs) -> list[Screened]:
        got = _screen_lot_plain(
            lot, some, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )
        return foundation_checked(
            lot, some, got, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )

    def answered(some: Sequence[Design] = designs) -> list[Screened]:
        return spared(once(some))

    # The rectangle first, whole; the L only for a plan that still misses
    # on its court, and kept only where it does better (FOLLOWUPS 4(a)).
    kinds: list[str] = []
    seen: set[str] = set()
    log = _ALLEY_TAKEN.set(kinds)
    side = _SIDE_COURT_SHORT.set(seen)
    try:
        rect = once()
    finally:
        _SIDE_COURT_SHORT.reset(side)
        _ALLEY_TAKEN.reset(log)
    rect = alley_next_checked(designs, rect, tuple(kinds), again=answered)
    # A street-facing court miss shown sideways is still the L's and the
    # parallel court's to answer (rel22 move read, finding A).
    rect = side_court_marked(rect, seen)
    got = rect
    if any(d.parking.rows != 1 for d in designs):
        # Two facing rows (FOLLOWUPS 282) are the screen's last try, not a
        # court to bend into an L or turn parallel in its turn.
        return got
    if screen_mod.L_COURT and any(court_short(s) for s in rect):
        taken: set[screen_mod.LKey] = set()
        with screen_mod.l_court_pass(taken=taken):
            ell = {s.design.id: s for s in answered()}
        got = l_court_next(designs, rect, ell, taken, again=answered)

    # Then, for a plan whose court still misses, the stalls turned parallel
    # along the back of the court (FOLLOWUPS 92, Steph 2026-12-13): the
    # whole screen again under the parallel reading of every zone.
    def parallel(some: Sequence[Design]) -> list[Screened]:
        prules = ParallelRules(rules)
        got = _screen_lot_plain(
            lot, some, rules=prules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        )
        return spared(foundation_checked(
            lot, some, got, rules=prules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, terrain=terrain,
        ))

    return parallel_court_checked(designs, rect, got, again=parallel)


ROW_WIDTH_RANGE = "MEASURE-ROW-WIDTH-RANGE"


def _red(s: Screened) -> bool:
    """Whether either reading of ``s`` is RED, by triage or on the map."""
    return (
        flag_plan.Colour.red in (s.screening.colour, s.signed.colour)
        or Triage.red in (s.screening.triage, s.signed.triage)
    )


def range_narrows(lot: QuadfitLot, s: Screened) -> tuple[float, float] | None:
    """The strip ``s``'s widest-range reading takes and the strip the
    narrowest takes, feet, on the street line where they differ most -- or
    None where no line's strip narrows (:func:`flats.geom.dedication.
    narrowed`): no printed range, a range no read class takes, or a street
    already as wide as the narrowest."""
    if s.rules is None:
        return None
    best: tuple[float, float] | None = None
    for here in (lot, lot.second):
        if here is None or here.edges is None or here.edges.tier is Tier.landlocked:
            continue
        top = dedicated(here.edges, s.rules, here.zone)
        with dedication.narrowed():
            low = dedicated(here.edges, s.rules, here.zone)
        for a, b in zip(top.edges, low.edges):
            if b.dedication_ft < a.dedication_ft - 1e-6 and (
                best is None or a.dedication_ft - b.dedication_ft > best[0] - best[1]
            ):
                best = (a.dedication_ft, b.dedication_ft)
    return best


def range_held(s: Screened, wide: Screened, strips: tuple[float, float]) -> Screened:
    """``s`` -- the plan screened at the narrowest printed right-of-way --
    held out of GREEN with MEASURE-ROW-WIDTH-RANGE: ``wide`` was RED at the
    widest. Never moved toward GREEN past YELLOW."""
    top, low = strips
    flag = flag_plan.Flag(
        ROW_WIDTH_RANGE,
        flag_plan.LOT,
        CLOSER_LOOK_ROW_WIDTH_RANGE,
        source=(
            f"red with the widest printed right-of-way (strip {top:.1f} ft on a street line), "
            f"fits with the narrowest (strip {low:.1f} ft); "
            f"wide-reading reasons: {', '.join(wide.signed.reasons) or 'none'}"
        ),
        bounds=(low, top),
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if CLOSER_LOOK_ROW_WIDTH_RANGE in x.reasons else (*x.reasons, CLOSER_LOOK_ROW_WIDTH_RANGE)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


#: Whether :func:`setbacks_for` takes ``setback_street_side_no_drive_ft`` on
#: the street side: on only for :func:`street_side_drive_checked`'s second screen.
_STREET_SIDE_NO_DRIVE: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "street_side_no_drive", default=False
)
STREET_SIDE_NO_DRIVE_RULING = "2026-12-07-canby-street-side-15-drive-elsewhere"


@contextlib.contextmanager
def street_side_no_drive() -> Iterator[None]:
    """Screen with the street side yard of a drive on another street."""
    token = _STREET_SIDE_NO_DRIVE.set(True)
    try:
        yield
    finally:
        _STREET_SIDE_NO_DRIVE.reset(token)


def _no_drive_yard_smaller(s: Screened) -> bool:
    """Whether ``s``'s zone states a smaller street side yard where the drive
    uses another street (``setback_street_side_no_drive_ft``)."""
    rules = getattr(s, "rules", None)
    if rules is None:
        return False
    small, large = rules.get("setback_street_side_no_drive_ft"), rules.get("setback_street_side_ft")
    numbers = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (small, large))
    return numbers and float(small) < float(large)


def _triage_rank(t: Triage) -> int:
    return {Triage.red: 0, Triage.yellow: 1, Triage.green: 2}.get(t, 0)


def _better_on_both(a: Screened, b: Screened) -> bool:
    """``a`` no worse than ``b`` on either reading and better on one."""
    pairs = ((a.screening, b.screening), (a.signed, b.signed))
    ranks = [(_triage_rank(x.triage), _triage_rank(y.triage)) for x, y in pairs]
    return all(p >= q for p, q in ranks) and any(p > q for p, q in ranks)


def drive_off_street_side(s: Screened, lot: QuadfitLot) -> bool:
    """Whether ``s``'s drawn drive reaches its parking from a street line that
    is not one of the lot's street side lines -- the front, an alley or a
    private road (:func:`flats.fit.front_drive.reaches_street`, read with
    those lines alone). False where nothing is drawn, no such line is known,
    or the drive reaches only from the street side."""
    from flats.fit.front_drive import reaches_street

    plan = s.drawing
    if not plan or not plan.get("fits") or s.fit is None or lot.lot_geom is None:
        return False
    edges = getattr(s, "street_edges", None) or lot.edges
    if edges is None:
        return False
    others = tuple(
        (e.x1, e.y1, e.x2, e.y2) for e in edges.edges if e.alley or e.cls is EdgeClass.front
    ) + tuple(lot.access)
    if not others:
        return False
    lines = _drive_lines(s, lot)
    got = reaches_street(
        plan, lot.lot_geom, angle_deg=s.fit.angle_deg, lines=lines["lines"], streets=others,
        width_ft=lines["width_ft"],
    )
    return got is True


def street_side_drive_checked(
    lot: QuadfitLot,
    designs: Sequence[Design],
    got: list[Screened],
    *,
    again: Callable[[Sequence[Design]], list[Screened]],
) -> list[Screened]:
    """``got`` with each plan that is not GREEN on both readings screened once
    more, the whole way, with the street side yard the code states where the
    drive uses another street (``setback_street_side_no_drive_ft``; Canby
    16.16-16.20 D.1, "twenty feet on side with driveway; fifteen feet for all
    other street sides"; Steph 2026-12-07, rulings.yaml
    ``2026-12-07-canby-street-side-15-drive-elsewhere``).

    The first screen holds the driveway side's larger yard on the street
    side, since which street the drive uses is the drawn plan's. The second
    answer is kept only where it is better on one reading and worse on
    neither AND its drawn drive reaches the parking from a street line that
    is not a street side line (:func:`drive_off_street_side`); otherwise the
    first stands. A corner lot only (a street side line). Only ever toward
    GREEN, and only on a plan whose drive is drawn off the other street."""
    if lot.edges is None or not lot.edges.of_class(EdgeClass.street_side):
        return got
    todo = [
        i for i, s in enumerate(got)
        if _no_drive_yard_smaller(s) and not (s.screening.triage is s.signed.triage is Triage.green)
    ]
    if not todo:
        return got
    with street_side_no_drive():
        alt = again([designs[i] for i in todo])
    out = list(got)
    for i, a in zip(todo, alt):
        if _better_on_both(a, got[i]) and drive_off_street_side(a, lot):
            out[i] = a
    return out


def road_range_checked(
    lot: QuadfitLot,
    designs: Sequence[Design],
    got: list[Screened],
    *,
    again: Callable[[Sequence[Design]], list[Screened]],
) -> list[Screened]:
    """``got`` with each RED plan screened once more, the whole way, at the
    bottom of every right-of-way range its code prints (coordinator call
    2026-12-04, rulings.yaml 2026-12-04-road-width-range;
    ``flats/config/road_ranges.yaml``).

    The jurisdiction files hold the TOP of a printed range ("ROW 56' -
    105'"), so a plan that fits there is answered as before, GREEN included.
    A plan RED there whose street lines' strips narrow at the bottom
    (:func:`range_narrows`; only a line whose class is read takes the
    bottom) is screened again with :func:`flats.geom.dedication.narrowed`
    open, by ``again`` -- every search, re-screen and foundation pass inside
    it reads the narrow strips. Not RED there: that answer, held YELLOW with
    MEASURE-ROW-WIDTH-RANGE (:func:`range_held`). RED there too: the widest
    reading's answer stands. Only ever RED -> YELLOW."""
    if not dedication.ranges_for(lot.layer_id):
        return got
    strips = {i: range_narrows(lot, s) for i, s in enumerate(got) if _red(s)}
    todo = [i for i, st in strips.items() if st is not None]
    if not todo:
        return got
    with dedication.narrowed():
        alt = again([designs[i] for i in todo])
    out = list(got)
    for i, a in zip(todo, alt):
        if not _red(a):
            out[i] = range_held(a, got[i], strips[i])  # type: ignore[arg-type]
    return out


#: How many more L courts :func:`l_court_next` tries after the first, each
#: a whole screen of the designs still waiting: past it the rectangle's
#: answer stands (a wrong red at worst, never a false green).
L_NEXT_TRIES = 4


def _fails(s: Screened) -> frozenset[str]:
    """Every check ``s`` fails, either reading."""
    return frozenset(
        c.check
        for x in (s.screening, s.signed)
        for c in x.checks
        if c.verdict is CheckVerdict.fails
    )


def l_next_worth(rect: Screened, ell: Screened | None) -> bool:
    """Whether another L court might do what ``ell``'s did not: ``rect``
    misses on its court (:func:`court_short`), ``ell`` stands on an L and
    was not kept (:func:`l_court_kept`), and what refused it is the drawing
    (an L the plan does not draw, :func:`l_court_drawn`) or only checks
    where the L stands decides (:data:`L_NEXT_CHECKS`: the hose's route,
    the court's ground and shape, the street frontage, steep ground, the
    plan drawn there) -- or nothing but the room its doors' steps have
    there (:func:`_l_placement_refused`). An L refused on anything else --
    a height, the lot's size, the use, a red flag -- is refused on every
    L."""
    if ell is None or ell.fit is None or ell.fit.court_across_ft is None:
        return False
    if not court_short(rect) or l_court_kept(rect, ell) is ell:
        return False
    return _l_placement_refused(ell)


def _l_placement_refused(ell: Screened) -> bool:
    """Whether the L ``ell`` stands on was refused only where it stands
    (:func:`l_next_worth`): undrawn, failing only :data:`L_NEXT_CHECKS`, or
    failing no check and bound only on its steps' room
    (:data:`flats.ingest.foundation_cap.STAIR_CHECK`).

    The steps' room is a bind the foundation pass adds, not a check
    (:func:`flats.ingest.foundation_cap.no_room`), so an L RED only there
    failed nothing, read here as refused on every L, and the rectangle's
    court miss stood (lost-green-fix 2026-12-17, the rel20 move read's F3:
    29 lots lost their L court when rel20 began reading the steps against
    the drive to the street and the required yards; 2S126CA04100's L was
    RED on a back door's steps 0.7 ft into a yard). Where the steps land is
    where that L's building and court stand: another court fix or
    orientation stands them elsewhere."""
    if not _court_stood(ell):
        return True
    fails = _fails(ell)
    if fails:
        return fails <= L_NEXT_CHECKS
    binds = {b.check for x in (ell.screening, ell.signed) for b in x.binds}
    return bool(binds) and binds <= {foundation_cap.STAIR_CHECK}


def l_court_next(
    designs: Sequence[Design],
    rect: list[Screened],
    first: Mapping[str, Screened],
    taken: set[screen_mod.LKey],
    *,
    again: Callable[[Sequence[Design]], list[Screened]],
) -> list[Screened]:
    """Each plan's answer after the L pass (:func:`l_court_kept`), with the
    next L court tried where the one taken was refused on a check another L
    could pass (:func:`l_next_worth`; FOLLOWUPS 4(a), lane l-court-next).

    The L search keeps one candidate: the least-paving fix that holds an L
    (the fix sets the court's width), and of its orientations and angles
    the deepest court run (:meth:`flats.fit.rectangle.Fitter.fit_l`). The
    pass's own retries then draw that L at other placements and angles
    where the hose misses it (:func:`fire_checked`), but never another
    fix or orientation: an L refused there was RED even where a wider
    court or the building turned the other way would have passed (Gresham
    1S3E16BD -07500, behind-ground-392: with more ground the 35 ft court
    at 88 degrees fitted and missed the hose; before, the 45 ft court at
    28 degrees had passed). Here every L candidate the pass took
    (:data:`flats.score.screen.LKey`, a fix and an orientation; ``taken``
    is the whole search's, every form and re-placement inside it) is
    withheld and the waiting designs are screened again, whole, so the
    search takes the next candidate in its own order; at most
    :data:`L_NEXT_TRIES` times, and only while each pass still finds an L
    it had not taken.

    A next L is kept only where :func:`l_court_kept` keeps it -- drawn, the
    map colour strictly better than the rectangle's, unsigned no worse --
    AND it fails no check the first L passed (``first``), so a later court
    never trades a miss the first had for one it did not. Never moves a
    lot toward GREEN past what that L's own whole screen answers; the
    rectangle is still tried first, and the L only where it misses on its
    court (Steph 2026-11-30)."""
    out = [l_court_kept(s, first.get(s.design.id)) for s in rect]
    by_id = {d.id: i for i, d in enumerate(designs)}
    todo = [
        i for i, s in enumerate(rect)
        if s.design.id in by_id and l_next_worth(s, first.get(s.design.id))
    ]
    withheld = set(taken)
    for _ in range(L_NEXT_TRIES):
        if not todo:
            break
        got: set[screen_mod.LKey] = set()
        with screen_mod.l_court_pass(withheld=frozenset(withheld), taken=got):
            alt = again([designs[by_id[rect[i].design.id]] for i in todo])
        withheld |= got
        nxt: list[int] = []
        for i, a in zip(todo, alt):
            r, one = rect[i], first[rect[i].design.id]
            if a.fit is None or a.fit.court_across_ft is None:
                continue  # no L left to take
            if l_court_kept(r, a) is a and _fails(a) <= _fails(one):
                out[i] = a
                continue
            if _l_placement_refused(a) and any(k[0] == r.design.id for k in got):
                nxt.append(i)
        todo = nxt
    return out


def _l_colour(x: Screening) -> int:
    """The map colour of ``x`` for :func:`l_court_kept`, best first (the
    flag plan's colour, :attr:`flats.score.screen.Screening.colour`)."""
    return _COLOUR[x.colour]


def court_short(s: Screened) -> bool:
    """``s`` misses on its court's depth (the ``fit_ft`` check, outside its
    tolerance) on a lot whose building strip itself stands -- the plan an L
    court (:meth:`flats.fit.rectangle.Fitter.fit_l`) might rescue.

    A side-door reading shown in place of such a plan, still RED on a check
    that is not its fit (:func:`side_door_checked`, :func:`_side_red_elsewhere`,
    :attr:`QuadfitLot.side_court_short`), is read as that plan's miss: the
    swap names the reason shown, and must not hide the miss from the L and
    parallel courts (rel22 move read, finding A: 17 lots lost their rel20b
    YELLOW L or parallel plan)."""
    if any(getattr(x, "side_court_short", False) for x in (s.lot, getattr(s, "screened_on", None))):
        if _side_red_elsewhere(s):
            return True
    return (
        s.fit is not None
        and s.fit.court_across_ft is None
        and s.fit.slack_ft is not None
        and s.fit.slack_ft >= 0
        and any(
            c.check == "fit_ft" and c.verdict is CheckVerdict.fails for c in s.signed.checks
        )
    )


def l_court_kept(rect: Screened, ell: Screened | None) -> Screened:
    """The rectangle's answer, or the L's where that is strictly better.

    The L is a rescue for a lot the rectangle refuses on its court (Steph
    2026-11-30), never a second opinion on one it answers: a lot whose kept
    plan does not miss on its court keeps it, whatever the L pass found;
    and an L that colours the lot no better -- one whose drawn plan then
    fails something the rectangle never reached -- leaves the rectangle's
    answer, so the L only ever moves a lot toward GREEN. The L's own
    answer must stand on an L (``fit.court_across_ft``) the plan DRAWS
    (:func:`l_court_drawn`, FOLLOWUPS 4(a) slice (b)'s safety rule: an L
    the fit found and the drawing does not place is no plan, and holding it
    only where it is GREEN would let it lift a RED it never earned) and be
    the better colour on the map: signed strictly better, unsigned no
    worse."""
    if ell is None or not court_short(rect) or ell.fit is None or ell.fit.court_across_ft is None:
        return rect
    if not _court_stood(ell):
        return rect
    if _l_colour(ell.signed) >= _l_colour(rect.signed):
        return rect
    if _l_colour(ell.screening) > _l_colour(rect.screening):
        return rect
    return ell


#: Whether :func:`parallel_court_checked` runs (Steph 2026-12-13, "Yes,
#: build it"). Off only for a test that wants the screen without it.
PARALLEL_COURT = True
PARALLEL_UNREAD = "PARKING-PARALLEL-UNREAD"
PARALLEL_READ = "PARKING-PARALLEL"


def parallel_court_checked(
    designs: Sequence[Design],
    rect: list[Screened],
    got: list[Screened],
    *,
    again: Callable[[Sequence[Design]], list[Screened]],
) -> list[Screened]:
    """Each plan's answer, or its answer with the stalls parallel along the
    back of the court where that is strictly better (FOLLOWUPS 92; Steph
    2026-12-13, rulings.yaml ``2026-12-13-parallel-stalls-along-back-wall``:
    "Yes, build it").

    Asked only of a plan not GREEN whose rectangle missed on its court
    (:func:`court_short`): a lot whose building strip stands and whose court
    is too deep for it. The design is screened again whole, every check the
    rectangle's plan answers (:func:`flats.score.parallel_court.
    parallel_design`, :class:`~flats.score.parallel_court.ParallelRules`):
    a row of stalls 26 ft along the aisle and 9 ft deep, which trades the
    90-degree court's depth for a row four times as long. Kept by
    :func:`parallel_court_kept`; held YELLOW where the place's parallel
    standards are unread (:func:`parallel_court_flagged`)."""
    if not PARALLEL_COURT:
        return got
    by_id = {d.id: d for d in designs}
    todo = [
        i
        for i, (r, g) in enumerate(zip(rect, got))
        if r.design.id in by_id and court_short(r) and g.signed.colour is not flag_plan.Colour.green
    ]
    if not todo:
        return got
    alt = again([parallel_design(by_id[rect[i].design.id]) for i in todo])
    out = list(got)
    for i, a in zip(todo, alt):
        out[i] = parallel_court_kept(got[i], parallel_court_flagged(a))
    return out


def parallel_court_drawn(s: Screened) -> bool:
    """Whether ``s``'s plan stands a rectangular parallel court the car was
    searched in: drawn and fitting, behind the building (no column, no court
    beside it, no L), its row parallel and no longer than
    :data:`flats.score.parallel_court.MAX_STALLS`, and every stall usable
    in the ledger (``court_across(...).turns`` True). A court the car was
    never asked about -- a rear alley's, a shape the ledger lacks -- is not
    one the pass may keep: it would lift a RED it never earned."""
    fit, facts = s.fit, s.facts
    if fit is None or facts is None or fit.column or fit.beside or fit.court_across_ft is not None:
        return False
    drawing = s.drawing or {}
    court = drawing.get("court")
    if not drawing.get("fits") or not court or len(court) < 4:
        return False
    across = court_across(s.design, s.rules, facts.alley, corner=facts.corner)
    shape = across.turn_shape
    return (
        shape is not None
        and is_parallel(shape.stall_w_ft, shape.stall_d_ft)
        and shape.stalls <= PARALLEL_MAX_STALLS
        and across.turns is True
    )


def parallel_court_flagged(s: Screened) -> Screened:
    """``s``, a plan with its stalls parallel, flagged: held out of GREEN
    with PARKING-PARALLEL-UNREAD where its zone states no parallel stall or
    aisle the screen has read (:func:`flats.score.parallel_court.unread`;
    the brief, 2026-12-13: never GREEN on an unread rule), else noted below
    the yellow line with PARKING-PARALLEL; the drawing marked parallel for
    the lot page. Never moves a lot toward GREEN."""
    missing = parallel_unread(s.rules) if s.rules is not None else PARALLEL_FIELDS
    if missing:
        flag = flag_plan.Flag(
            PARALLEL_UNREAD,
            flag_plan.LOT,
            CLOSER_LOOK_PARALLEL_UNREAD,
            source=(
                f"stalls parallel along the back of the court; unread here: {', '.join(missing)} "
                f"({s.rules.jurisdiction if s.rules is not None else 'no zone'} "
                f"{s.rules.zone if s.rules is not None else ''})"
            ).strip(),
        )
        reason = CLOSER_LOOK_PARALLEL_UNREAD
    else:
        flag = flag_plan.Flag(
            PARALLEL_READ,
            flag_plan.LOT,
            PARALLEL_COURT_READ,
            source="stalls parallel along the back of the court, sized to the code's parallel stall and aisle",
        )
        reason = PARALLEL_COURT_READ

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if reason in x.reasons else (*x.reasons, reason)
        triage = Triage.yellow if missing and x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    drawing = {**s.drawing, "court_kind": "parallel"} if s.drawing else s.drawing
    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed), drawing=drawing)


def parallel_court_kept(plan: Screened, alt: Screened) -> Screened:
    """``plan``, or ``alt`` -- the same lot with its stalls parallel, flagged
    -- where ``alt`` stands a searched parallel court it draws
    (:func:`parallel_court_drawn`) and is the better colour on the map:
    signed strictly better, unsigned no worse, as :func:`l_court_kept`."""
    if not parallel_court_drawn(alt):
        return plan
    if _l_colour(alt.signed) >= _l_colour(plan.signed):
        return plan
    if _l_colour(alt.screening) > _l_colour(plan.screening):
        return plan
    return alt


#: Whether :func:`two_rows_checked` runs (FOLLOWUPS 282). Off only for a
#: test that wants the screen without it.
TWO_ROWS = True
TWO_ROWS_READ = "PARKING-TWO-ROWS"


def two_rows_wanted(s: Screened, design: Design) -> bool:
    """Whether the last try is asked of ``s``: a plan RED on the map whose
    one row of stalls, lane-fed, stands wider than two facing rows would and
    wider than the building's end and its lane
    (:func:`flats.score.paper.two_rows_narrower`). Every other plan -- a
    GREEN, a YELLOW, a court fed from an alley or at its end -- is left as
    it is; but a YELLOW stood at the street its front maximum is owed on was
    RED as first drawn, and is asked (:func:`front_max_placed`)."""
    moved = s.front_moved and s.signed.colour is flag_plan.Colour.yellow
    if s.signed.colour is not flag_plan.Colour.red and not moved or s.rules is None:
        return False
    facts = s.facts
    alley = facts.alley if facts is not None else None
    corner = facts.corner if facts is not None else False
    return two_rows_narrower(design, s.rules, alley, corner=corner)


def two_rows_checked(
    designs: Sequence[Design],
    got: list[Screened],
    *,
    again: Callable[[Sequence[Design]], list[Screened]],
) -> list[Screened]:
    """Each plan's answer, or its answer with the stalls in TWO FACING ROWS
    on one aisle where that is strictly better (FOLLOWUPS 282;
    :mod:`flats.score.two_rows`).

    The screen's last try: asked only of a plan still RED after every other
    (:func:`two_rows_wanted`), and the design screened again whole -- every
    try and every check the one-row plan answers, on the court a second
    stall's depth deeper and about half as wide
    (:func:`flats.score.two_rows.two_row_design`). Kept by
    :func:`two_rows_kept`, noted below the yellow line
    (:func:`two_rows_flagged`). A GREEN is never asked; a plan is never
    made worse."""
    if not TWO_ROWS:
        return got
    by_id = {d.id: d for d in designs}
    todo = [
        i
        for i, g in enumerate(got)
        if g.design.id in by_id and two_rows_wanted(g, by_id[g.design.id])
    ]
    if not todo:
        return got
    alt = again([two_row_design(by_id[got[i].design.id]) for i in todo])
    out = list(got)
    for i, a in zip(todo, alt):
        out[i] = two_rows_kept(got[i], two_rows_flagged(a))
    return out


def two_rows_drawn(s: Screened) -> bool:
    """Whether ``s``'s plan stands a two-row court the car was searched in:
    drawn and fitting, a rectangle behind the building (no column, no court
    beside it, no L), lane-fed, its shape held by the two-row ledger with
    every stall usable (``court_across(...).turns`` True). A court the car
    was never asked about is not one the last try may keep: it would lift a
    RED it never earned."""
    fit, facts = s.fit, s.facts
    if fit is None or facts is None or fit.column or fit.beside or fit.court_across_ft is not None:
        return False
    if s.design.parking.rows != 2 or s.rules is None:
        return False
    drawing = s.drawing or {}
    court = drawing.get("court")
    if not drawing.get("fits") or not court or len(court) < 4:
        return False
    across = court_across(s.design, s.rules, facts.alley, corner=facts.corner)
    return (
        across.rows == 2
        and bool(across.lane_ft)
        and isinstance(across.turn_shape, TwoShape)
        and across.turns is True
    )


def two_rows_flagged(s: Screened) -> Screened:
    """``s``, a plan with its stalls in two facing rows, noted below the
    yellow line (PARKING-TWO-ROWS, :data:`flats.score.screen.TWO_ROW_COURT`)
    and the drawing marked for the lot page. The stalls and aisle are the
    code's (or the design's where it states none), as the one row's:
    nothing here is unread that the one row had read, so nothing moves the
    colour."""
    flag = flag_plan.Flag(
        TWO_ROWS_READ,
        flag_plan.LOT,
        TWO_ROW_COURT,
        source="stalls in two facing rows on one aisle behind the building, at the court's own stall and aisle",
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if TWO_ROW_COURT in x.reasons else (*x.reasons, TWO_ROW_COURT)
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, reasons=reasons, flags=flags)

    drawing = {**s.drawing, "court_kind": "two_rows"} if s.drawing else s.drawing
    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed), drawing=drawing)


def two_rows_kept(plan: Screened, alt: Screened) -> Screened:
    """``plan``, or ``alt`` -- the same lot with its stalls in two facing
    rows, flagged -- where ``alt`` stands a searched two-row court it draws
    (:func:`two_rows_drawn`) and is the better colour on the map: signed
    strictly better, unsigned no worse, as :func:`parallel_court_kept`."""
    if not two_rows_drawn(alt):
        return plan
    if _l_colour(alt.signed) >= _l_colour(plan.signed):
        return plan
    if _l_colour(alt.screening) > _l_colour(plan.screening):
        return plan
    return alt


def _screen_lot_plain(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """:func:`screen_lot` before the foundation: both forms, the side-door
    search and the narrow-lane search, every choice between readings made
    without the six-step cap (:func:`foundation_checked`)."""
    got = _screen_lot_forms(
        lot, designs, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )
    return narrow_lane_checked(
        lot, designs, got, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )


def _screen_lot_forms(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """:func:`screen_lot` at the drive the zone's rules draw: both forms,
    then the side-door search."""
    got = _screen_plat(
        lot, designs, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )
    got = townhouse_checked(
        lot, got, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )
    return side_door_checked(
        lot, designs, got, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )


class _NarrowLane:
    """``rules`` with the drive to the rear court drawn at the narrowest
    lane a ruling opens to ``design`` (:func:`flats.score.paper.
    narrow_lane_rules`), for one lot's second screen: every resolution the
    screen asks for on the way -- and the drawing, the street-touch test and
    the frontage share, which read the lane off the resolution -- comes back
    with it. A resolution no narrower lane is open to is returned as is."""

    def __init__(self, rules: RuleSet, design: Design) -> None:
        self._rules = rules
        self._design = design

    def resolve(self, *args: Any, **kwargs: Any) -> ZoneResolution:
        got = self._rules.resolve(*args, **kwargs)
        return narrow_lane_rules(self._design, got) or got

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def _lane_missed(s: Screened) -> bool:
    """Whether a narrower drive could change ``s``: not GREEN, and either
    the fit is what failed (``fit_ft``, or the same miss on steep ground) or
    the pod fits only with its doors turned to a side yard."""
    if s.signed.colour is flag_plan.Colour.green:
        return False
    if s.lot.facts.entrance_side_fit is not None:
        return True
    return any(
        c.check in ("fit_ft", STEEP_GROUND) and c.verdict is CheckVerdict.fails
        for c in s.screening.checks
    )


def narrow_lane_checked(
    lot: QuadfitLot,
    designs: Sequence[Design],
    got: list[Screened],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """``got`` with each design the pod's own lane missed screened again with
    the narrow drive a ruling allows, and the better answer kept.

    Steph 2026-11-10 (rulings.yaml ``2026-11-10-portland-driveway-9ft``,
    "9ft in Portland"): in Portland -- and the Portland-administered pockets,
    which take Portland's parking rulings -- the drive to the rear court may
    be as narrow as 33.266.120.D.2's 9 ft (``driveway_lane_narrow_ft``). The
    pod's 12 ft lane is screened first and stands wherever it does as well;
    a design it leaves short of GREEN on the fit, or turned sideways for its
    doors (:func:`side_door_checked`), is screened the whole way again with
    the lane at the narrowest width the car can use the court from
    (:func:`flats.score.paper.narrow_lane_rules`), and that answer replaces
    the first only where its colour is better, or is the same colour with
    the doors to the street where the first had them turned to a side yard
    (the ENTRANCE-SIDE-DOOR design change gone). A narrower drive costs the
    court a deeper aisle, so it is never the first reading: a lot the wide
    lane fits keeps it."""
    out = list(got)
    for i, (design, s) in enumerate(zip(designs, got)):
        if s.rules.get("driveway_lane_narrow_ft") is None or not _lane_missed(s):
            continue
        if narrow_lane_rules(design, s.rules) is None and "unit_lots" not in s.rules.conditions:
            continue
        (narrow,) = _screen_lot_forms(
            lot, [design], rules=_NarrowLane(rules, design), policy=policy,  # type: ignore[arg-type]
            relief=relief, step_deg=step_deg, roads=roads, terrain=terrain,
        )
        better = _COLOUR[narrow.signed.colour] < _COLOUR[s.signed.colour]
        # A tie is kept narrow only where it faces the street the wide lane
        # could not: the same colour without the side-door design change.
        faced = (
            _COLOUR[narrow.signed.colour] == _COLOUR[s.signed.colour]
            and s.lot.facts.entrance_side_fit is not None
            and narrow.lot.facts.entrance_side_fit is None
        )
        if better or faced or _shows_red_elsewhere(lot, s, narrow):
            out[i] = narrow
    return out


def _shows_red_elsewhere(lot: QuadfitLot, kept: Screened, other: Screened) -> bool:
    """Whether, on the side-door search of ``lot`` (:func:`side_doors`),
    ``other`` -- a second reading of the same plan, the other form or the
    narrow drive -- is the RED shown in place of ``kept``: ``kept`` is RED on
    its fit and ``other`` fits and is RED on another check
    (:func:`_side_red_elsewhere`). The colour is RED either way; the reading
    shown is the one that says why, so :func:`side_door_checked` can show it
    (rel21b move read, finding 3: the Gateway lots' townhouse form, and
    1S2E09BB-08902's narrow drive, fitted turned sideways and were RED on
    the vehicle area and the fire route, but the reading kept was the one
    that missed its fit). Only on the side-door search, which is never
    searched again: elsewhere a RED fit miss is what asks for that search."""
    if lot.facts.entrance_side_fit is None or kept.signed.colour is not flag_plan.Colour.red:
        return False
    fit_red = not kept.fit.fits or any(b.check in _FIT_CHECKS for b in (*kept.signed.binds, *kept.screening.binds))
    return fit_red and _side_red_elsewhere(other)


def _street_fit_missed(s: Screened, design: Design) -> tuple[float, float] | None:
    """The street-facing fit's (observed, threshold) feet, where ``s`` is RED,
    the code makes ``design``'s doors face a street (:func:`flats.score.paper.
    door_rule`), and the fit is what it missed (``fit_ft``, or the same miss
    named :data:`flats.score.screen.STEEP_GROUND`); None otherwise."""
    if s.signed.colour is not flag_plan.Colour.red:
        return None
    if door_rule(s.rules, design) is None:
        return None
    for c in s.screening.checks:
        if c.check in ("fit_ft", STEEP_GROUND) and c.verdict is CheckVerdict.fails:
            return (float(c.observed), float(c.threshold))
    return None


def side_doors(lot: QuadfitLot, missed: tuple[float, float]) -> QuadfitLot:
    """``lot`` (and its second reading) marked as searched with the doors to
    a side yard, the street-facing fit ``missed`` (:attr:`flats.score.screen.
    LotFacts.entrance_side_fit`): every screen of it is held out of GREEN."""
    facts = dataclasses.replace(lot.facts, entrance_side_fit=missed)
    second = None if lot.second is None else side_doors(lot.second, missed)
    return dataclasses.replace(lot, facts=facts, second=second)


def side_door_checked(
    lot: QuadfitLot,
    designs: Sequence[Design],
    got: list[Screened],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """``got`` with each design that fits only turned sideways read YELLOW.

    Steph 2026-11-10 (rulings.yaml ``2026-11-10-side-door-fit-yellow``,
    FOLLOWUPS 177): the 2026-11-08 ruling stands for the design -- no
    street-facing door on the end home, so where the code makes the main
    entrance face the street (``entrance_faces_street`` ``required`` or
    ``required_named``) the pod is searched with its 80 ft door face toward
    a street (:func:`flats.score.paper.door_limit`). Where that search
    missed the fit and left the lot RED, the lot is screened again, the whole
    way, with the doors free to face a side yard
    (:func:`flats.score.paper.doors_to_the_side`) and marked so every screen
    holds it out of GREEN (:func:`side_doors`, flag ENTRANCE-SIDE-DOOR,
    whose bounds are the street-facing miss). That answer replaces the RED
    only where it is not RED itself: a lot that misses both ways keeps its
    street-facing answer, slack and binding unchanged -- except where the
    sideways plan fits and is RED on another check (:func:`_side_red_elsewhere`):
    still RED, shown on that check. A lot that fits
    facing the street, or that is RED on anything but the fit, is never
    searched again. Nothing gains GREEN here.
    """
    out = list(got)
    if lot.facts.entrance_side_fit is not None:
        # Already the side-door search: it is never searched a third time.
        return out
    if lot.facts.landlocked or not door_bearings(lot):
        # No street line at all: no street-facing fit could be searched, so
        # its miss says nothing about the doors. The lot keeps its answer
        # (NO_FRONTAGE, RED on access or fit; coordinator 2026-11-10, no
        # ruling opens landlocked lots).
        return out
    for i, (design, s) in enumerate(zip(designs, got)):
        missed = _street_fit_missed(s, design)
        if missed is None:
            continue
        with doors_to_the_side():
            (side,) = _screen_lot_plain(
                side_doors(lot, missed), [design], rules=rules, policy=policy,
                relief=relief, step_deg=step_deg, roads=roads, terrain=terrain,
            )
        if side.signed.colour is flag_plan.Colour.yellow:
            out[i] = side
        elif _side_red_elsewhere(side):
            # Shown in place of the street-facing miss, which the L court
            # and the parallel court still answer (:func:`court_short`).
            seen = _SIDE_COURT_SHORT.get()
            if seen is not None and court_short(s):
                seen.add(design.id)
            out[i] = side
    return out


#: The designs whose street-facing plan missed on its court, its strip
#: standing (:func:`court_short`), and was shown as a sideways reading RED on
#: another check (:func:`side_door_checked`), while
#: :func:`_screen_lot_whole_once` screens its rectangle; None elsewhere.
_SIDE_COURT_SHORT: contextvars.ContextVar[set[str] | None] = contextvars.ContextVar(
    "side_court_short", default=None
)


def _court_marked(s: Screened) -> Screened:
    """``s`` with the lot it carries and the lot it was screened on marked as
    standing in for a street-facing court miss
    (:attr:`QuadfitLot.side_court_short`), with their second readings."""
    def marked(lot: QuadfitLot | None) -> QuadfitLot | None:
        if lot is None:
            return None
        return dataclasses.replace(lot, side_court_short=True, second=marked(lot.second))

    return dataclasses.replace(s, lot=marked(s.lot), screened_on=marked(s.screened_on))


def side_court_marked(rect: Sequence[Screened], seen: set[str]) -> list[Screened]:
    """``rect``, each plan whose street-facing reading missed on its court
    and was shown sideways (``seen``, :data:`_SIDE_COURT_SHORT`) marked where
    the answer kept is still a sideways reading RED on a check that is not
    its fit (:func:`_side_red_elsewhere`). The later passes may stand the
    plan again (the steps' room, the alley's other plan) and hand back a new
    reading of it, so the mark is set on the answer, once its rectangle is
    settled (rel22 move read, finding A: 1S115CA00400)."""
    return [
        _court_marked(s)
        if s.design.id in seen
        and s.lot.facts.entrance_side_fit is not None
        and _side_red_elsewhere(s)
        else s
        for s in rect
    ]


#: The checks that say a plan does not fit: the street-facing miss's own.
_FIT_CHECKS = frozenset({"fit_ft", "fit_across_ft", STEEP_GROUND})


def _side_red_elsewhere(side: Screened) -> bool:
    """Whether the side-door reading ``side`` fits and is RED on a check that
    is not the fit: RED either way, but the reason the lot is lost is that
    check, not the street-facing fit, so that reading is the one shown, with
    its own if-signed answer.

    rel10 move read: 1S115CD10900, 1S115CD10901 and 1S128AB11200 showed
    ``fit_ft`` where the side-door plan that fitted lost its drive's gap to a
    lot line (:func:`driveway_lot_line_checked`). rel21b move read, finding 3:
    the same on any check -- 1N2E34CC-05600, 1N2E34BC-04300, 1N2E34CC-06500
    and 1N2E36CB-02300 (Gateway's vehicle area, PDX_PLAN_VEHICLE_AREA) and
    1S2E09BB-08902 (its fire route) showed the street-facing miss, whose
    variance path read the if-signed answer YELLOW."""
    return (
        side.signed.colour is flag_plan.Colour.red
        and bool(side.fit.fits)
        and not any(b.check in _FIT_CHECKS for b in (*side.signed.binds, *side.screening.binds))
    )


#: The lot measure :func:`depth_checked` reads the lot at, where nothing
#: measured it.
DEPTH = "lot_depth_ft"


def _refused_on_depth(s: Screened) -> bool:
    """Whether ``s`` is held only because a standard here is stated per a
    lot depth nobody measured (a band on it, or a share of it): every
    ambiguous value names ``lot_depth_ft`` and nothing else."""
    r = s.rules
    if r.verdict is not RuleVerdict.ambiguous or not r.ambiguous:
        return False
    for name in r.ambiguous:
        got = r.values.get(name)
        why = got.ambiguous if got is not None else ()
        if not why or not all(str(a).startswith(f"{DEPTH}:") for a in why):
            return False
    return True


def depth_readings(rules: RuleSet) -> tuple[float, ...]:
    """Every lot depth that opens a band on ``lot_depth_ft`` somewhere in
    ``rules``, each band's edge read from inside it: a depth at and just past
    every threshold, and 1 ft for the bottom of the scale. Within one band
    every depth-stated standard here grows with the depth (a share of it) or
    holds still, so the shallowest depth inside a band asks the least of the
    lot that band can ask (FOLLOWUPS 68: PCC 33.120.206, 160 ft; 33.120.220.B.2,
    100 ft and a quarter of the depth past it)."""
    edges = _depth_edges(rules)
    if not edges:
        return ()
    return tuple(sorted({1.0, *edges, *(t + 0.01 for t in edges)}))


def _depth_edges(rules: RuleSet) -> set[float]:
    """Every threshold of a band on ``lot_depth_ft`` in ``rules``."""
    edges: set[float] = set()
    for layer in getattr(rules, "layers", {}).values():
        values = [*(layer.defaults or {}).values()]
        for zone in (layer.zones or {}).values():
            values += [*(zone.values or {}).values()]
        for value in values:
            for variant in value.variants:
                band = getattr(variant, "band", None)
                if band is None or band.measure != DEPTH:
                    continue
                for t in (band.at_least, band.at_most, band.more_than, band.less_than):
                    if t is not None:
                        edges.add(float(t))
    return edges


def depth_checked(
    lot: QuadfitLot,
    got: list[Screened],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """``got`` RED where a design held for an unmeasured lot depth misses a
    standard at every depth the lot could have (FOLLOWUPS 68).

    A band or share on a depth nobody measured refuses the rule set, and a
    rule set nobody trusts binds nothing -- right where the depth could open
    the lot, wrong where the lot fails the fit, its coverage or its fire
    route whatever the depth is. So each such design is screened again at
    every reading :func:`depth_readings` names -- the rules read at that
    depth, no check measured against it (``LotFacts.depth_reading_ft``);
    where every one of them binds, the shallowest is the answer (its misses
    are owed at any depth), and the lot's own depth stays unmeasured.

    The other way (holds-misc 2026-12-05): the lot can be no deeper than
    its own diameter (:func:`depth_bound_ft`), so where the design clears
    at the DEEPEST depth of every band the lot can reach
    (:func:`depth_readings_to`), it clears at whatever depth the lot has --
    within a band a depth-stated standard only grows with the depth -- and
    the worst of those readings is the answer. Where readings disagree, the
    design keeps its hold.
    """
    if lot.facts.lot_depth_ft is not None:
        return got
    todo = [i for i, s in enumerate(got) if _refused_on_depth(s)]
    readings = depth_readings(rules) if todo else ()
    if not readings:
        return got
    first: dict[int, Screened] = {}
    for depth in readings:
        if not todo:
            break
        here = dataclasses.replace(
            lot, facts=dataclasses.replace(lot.facts, depth_reading_ft=depth)
        )
        out = _screen_lot_once(
            here, [got[i].design for i in todo], rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads, terrain=terrain,
        )
        kept: list[int] = []
        for i, s in zip(todo, out):
            if s.signed.binds and not _refused_on_depth(s):
                first.setdefault(i, s)
                kept.append(i)
        todo = kept
    result = list(got)
    for i in todo:
        result[i] = dataclasses.replace(first[i], lot=lot)
    held = [i for i, s in enumerate(got) if i not in todo and _refused_on_depth(s)]
    bound = depth_bound_ft(lot) if held else None
    deepest = depth_readings_to(rules, bound) if bound is not None else ()
    worst: dict[int, Screened] = {}
    for depth in deepest:
        if not held:
            break
        here = dataclasses.replace(
            lot, facts=dataclasses.replace(lot.facts, depth_reading_ft=depth)
        )
        out = _screen_lot_once(
            here, [got[i].design for i in held], rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads, terrain=terrain,
        )
        kept = []
        for i, s in zip(held, out):
            if s.signed.binds or _refused_on_depth(s):
                continue
            if i not in worst or _shown(s) > _shown(worst[i]):
                worst[i] = s
            kept.append(i)
        held = kept
    for i in held:
        result[i] = dataclasses.replace(worst[i], lot=lot)
    return result


def depth_bound_ft(lot: QuadfitLot) -> float | None:
    """The deepest ``lot`` can be measured: the greatest distance between
    two points of its taxlot, which every depth -- a distance between two
    points on its lot lines, Portland's "from the midpoints of opposite lot
    lines" (portland/33.930.txt#L376-L377) among them -- is at most. None
    without a taxlot shape."""
    geom = lot.lot_geom
    if geom is None or getattr(geom, "is_empty", True):
        return None
    hull = geom.convex_hull
    if hull.geom_type != "Polygon":
        return None
    import itertools
    import math

    pts = list(hull.exterior.coords)
    return max((math.dist(a, b) for a, b in itertools.combinations(pts, 2)), default=None)


def depth_readings_to(rules: RuleSet, bound: float) -> tuple[float, ...]:
    """The deepest depth of every band on ``lot_depth_ft`` a lot no deeper
    than ``bound`` can fall in: each edge at or under the bound, read at it
    and just short of it (an ``at_most`` band and a ``less_than`` one), and
    the bound itself for the band that runs past every edge it reaches."""
    edges = _depth_edges(rules)
    under = {t for t in edges if t <= bound} | {t - 0.01 for t in edges if t - 0.01 <= bound}
    return tuple(sorted({bound, *under}))


def _screen_plat(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """Screen one lot against every design, and where a street line rests
    only on a private drive whose standing is in doubt, screen the lot
    again without it and keep the worse answer (:func:`drive_reading`).

    ``roads`` is the street centreline index the fire route is measured to
    (:func:`flats.fit.fire.load_truck_roads`); without it the route starts
    at the street lot line, which only a test may accept.

    ``terrain`` is the elevation models the grade under each plan is read
    off (:class:`flats.fit.slope.Terrain`, :func:`slope_checked`); without
    it no grade is measured and the slope ruling goes unchecked. The steep
    ground comes on the lot itself (:func:`with_steep`).
    """
    if lot.sidewalk_easement_ft:
        # Every resolution this lot's screen asks for -- the yards, the
        # worst-bound readings, the strip's and the slope's re-screens --
        # measures the street setbacks from the easement line.
        rules = _Eased(rules, lot.sidewalk_easement_ft)  # type: ignore[assignment]
    got = _screen_lot_once(
        lot, designs, rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
        terrain=terrain,
    )
    got = easement_checked(
        lot, got, rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
        terrain=terrain,
    )
    got = depth_checked(
        lot, got, rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
        terrain=terrain,
    )
    if lot.second is None:
        return _limited_replaced(lot, got)
    alt = _screen_lot_once(
        lot.second, designs, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )
    alt = easement_checked(
        lot.second, alt, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )
    alt = depth_checked(
        lot.second, alt, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads, terrain=terrain,
    )
    if lot.second_better:
        return [_better(a, b) for a, b in zip(got, alt)]
    return [_worse(a, b) for a, b in zip(got, alt)]


def _chose(lot: QuadfitLot, s: Screened) -> bool:
    """Whether :func:`_screen_lot_once` chose between readings of ``lot`` for
    this design: a corner's fronts, a through lot's ends, a part-alley rear
    cut two ways."""
    if lot.edges is None:
        return False
    fronts = corner_fronts(
        lot.edges,
        front_lot_line_rule(s.rules),
        min_depth_ft=front_min_depth_ft(s.rules, s.design),
        rear_rule=s.rules.get("rear_lot_line_corner"),
    )
    if fronts and fronts != (None,):
        many = len(fronts) > 1 or len(
            corner_rear_plans(lot.edges, fronts[0], s.rules.get("rear_lot_line_corner"))
        ) > 1
    else:
        many = len(through_plans(lot.edges, front_lot_line_through_rule(s.rules))[0]) > 1
    return many or part_rear_alley(lot)


def _lost(s: Screened, before: Screened) -> bool:
    """Whether ``s`` -- a design screened with its street yards floored --
    misses where ``before``, the same design at the code's own yards, did
    not: its fit (:func:`_fit_missed`), or any check the deeper yard turned
    to a failure, as the fire hose's route the yard lengthens past its limit
    (FOLLOWUPS 43, 2026-10-06 bound: 3 big Oregon City lots red on the hose
    at 10 ft, never asked at 5)."""
    if _fit_missed(s):
        return True
    had = {c.check for c in before.screening.checks if c.verdict is CheckVerdict.fails}
    return any(
        c.verdict is CheckVerdict.fails and c.check not in had for c in s.screening.checks
    )


def _waits_on_easement(s: Screened) -> bool:
    """Whether this design's answer waits on the utility easement question."""
    if s.config is None:
        return False
    return easement.FACT in s.config.unknown and easement.FACT in s.config.leans_on(s.rules.levers)


def easement_checked(
    lot: QuadfitLot,
    got: list[Screened],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """``got`` with the utility easement question answered where Steph's
    ruling reaches the lot (FOLLOWUPS 43; ``flats/config/easements.yaml``).

    Steph, 2026-10-01: the building fits with a 10 ft yard on every street
    line -> green; fits at 5 ft but not 10 -> yellow; not even at 5 -> red.
    So each design that waits on ``utility_easement`` is screened again, the
    whole way, with every street yard floored at the city's ``green_ft`` and
    the question answered no: where that plan fits, it is the answer, and
    the lot waits on whatever else it waited on. Where it does not -- or
    fails a check it passed at the code's own yards (:func:`_lost`): the
    yard is still what stands in the way -- the design is screened at
    ``yellow_ft`` with the question still open: yellow where that plan
    holds, red on its miss where it does not
    (:func:`flats.fit.easement.pick`). Both carry the
    UTILITY-EASEMENT-ASSUMED flag through :attr:`LotFacts.easement_street_ft`.

    A design that misses at the code's own yards keeps its answer unless
    the green yard fits: the easement is not why it fails. The green yard is
    asked of it only where the screening chose between readings of the lot
    (:func:`_chose`), since there the open question can be what chose the
    reading it missed on (:func:`_front_rank`); one reading, and the floor
    can only shrink what missed. A plan the floor cannot reach -- fitted on
    quadfit's envelope, where FLATS cut none of its own -- keeps its answer
    too.
    """
    rule = easement.rule_for(lot.layer_id)
    if rule is None or easement.FACT in lot.observed:
        return got
    missed = {i: _fit_missed(s) for i, s in enumerate(got)}
    todo = [
        i for i, s in enumerate(got)
        if _waits_on_easement(s) and (not missed[i] or _chose(lot, s))
    ]
    if not todo:
        return got

    def floored(ft: float, answered: bool) -> QuadfitLot:
        observed = {**lot.observed, easement.FACT: False} if answered else lot.observed
        facts = dataclasses.replace(lot.facts, easement_street_ft=ft)
        return dataclasses.replace(lot, facts=facts, observed=observed, second=None)

    def screened(here: QuadfitLot, which: Sequence[int]) -> dict[int, Screened]:
        out = _screen_lot_once(
            here, [got[i].design for i in which], rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads, terrain=terrain,
        )
        return dict(zip(which, out))

    green = screened(floored(rule.green_ft, answered=True), todo)
    measured = {
        i: green[i].envelope is not None and green[i].envelope.source == "flats" for i in todo
    }
    lost = {i: _lost(green[i], got[i]) for i in todo}
    # The narrow yard leaves the question open, and so the same reading
    # first: it is not asked of a plan that missed as it stands.
    # A rule with no narrow yard (``yellow_ft`` None) keeps the code's own
    # yards short of the green one: the as-is plan, the question open.
    narrow = (
        [i for i in todo if measured[i] and lost[i] and not missed[i]]
        if rule.yellow_ft is not None else []
    )
    yellow = screened(floored(rule.yellow_ft, answered=False), narrow) if narrow else {}
    choice = {
        i: easement.pick(
            as_is_missed=missed[i],
            green_missed=lost[i],
            green_measured=measured[i],
            yellow_missed=i not in yellow or _lost(yellow[i], got[i]),
            yellow_asked=rule.yellow_ft is not None,
        )
        for i in todo
    }
    out = list(got)
    for i in todo:
        if choice[i] == "green":
            out[i] = green[i]
        elif choice[i] == "yellow":
            out[i] = yellow[i]
    return out


def _screen_lot_once(
    lot: QuadfitLot,
    designs: Sequence[Design],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    bound: bool = True,
    pool: dict[Any, dict[Any, Fitter]] | None = None,
    terrain: Any = None,
    fit_only: bool = False,
    room: bool = True,
) -> list[Screened]:
    """Screen one lot against every design, one envelope search for all.

    The configuration and the resolution are per design (a design's own
    conditions ride in); the :class:`~flats.fit.rectangle.Fitter` is built
    once, at the angles the zone allows: a zone that makes the building face
    the street confines the search to s4's street directions, every other
    zone gets the sweep with those directions folded in. A lot with no
    street direction is swept either way -- not knowing the front is not a
    reason to search nothing, and ``NO_FRONTAGE`` already names the lot.

    On a corner lot the code's ``front_lot_line_corner`` names the front
    (:mod:`flats.geom.corner`): the shorter street where the code fixes it,
    both streets tried and the better answer kept where the owner chooses.
    ``Screened.front_deg`` records the street taken; ``None`` is the old
    reading, every street a front.

    ``bound`` tries each design's worst reading of the facts it waits on
    (:func:`_bounded`); ``pool`` carries the envelope searches from one of
    those readings to the next, by the angles they were swept at -- the same
    lot, the same ground, only the code's answers differ.

    ``fit_only`` is for a caller that reads nothing but the fit
    (:func:`slope_checked`): the drawing, the fire route and the strip's
    second reading, the dearest steps on a big lot, are not run.

    ``room`` measures how much bigger each pod could be on a lot it is not
    red on (:attr:`Screened.room`); a caller that discards the answer
    (:func:`_bounded`) spares the search.
    """
    pool = {} if pool is None else pool
    layer_id = lot.layer_id or f"or/?/{lot.jurisdiction}"
    resolved: list[tuple[Design, Configuration, ZoneResolution]] = []
    for design in designs:
        config = configure(lot.facts, design, observed=lot.observed)
        got = rules.resolve(layer_id, lot.zone, config.conditions, lot=config.measures)
        resolved.append((design, config, got))

    # Keep the existing search for every form; townhouse rows add their
    # side-square angles separately, after each lot front has been named.
    axis_required = any(faces_the_street(got, design) for design, _, got in resolved)
    limits = [door_limit(got, design) for design, _, got in resolved]
    angles = angles_for(
        lot.front_bearings,
        axis_required=axis_required and bool(lot.front_bearings),
        step_deg=step_deg,
    )
    if any(limit is not None for limit in limits):
        # Doors the code makes face a street (rel4 move-read finding 2): the
        # building stands with its door face along any street the lot
        # abuts, either way round -- along it (``width_facing``) or end-on
        # to another (``depth_facing``, the angle a quarter turn off).
        streets = door_bearings(lot)
        doors = tuple(normalize(b + turn) for b in streets for turn in (0.0, 90.0))
        free = not axis_required and any(
            limit is None or limit > 0 for limit in limits
        )
        angles = angles_for(
            (*lot.front_bearings, *doors),
            axis_required=bool(streets) and not free,
            step_deg=step_deg,
        )

    out: list[Screened] = []
    for design, config, got in resolved:
        setback_rules = got
        depth_rear_ft = None
        rear_value = got.values.get("setback_rear_ft")
        if (
            lot.observed.get(EASTERN_PATTERN_AREA) is True
            and rear_value is not None
            and EASTERN_PATTERN_AREA in rear_value.when
        ):
            ordinary_config = configure(
                lot.facts,
                design,
                observed={**lot.observed, EASTERN_PATTERN_AREA: False},
            )
            ordinary = rules.resolve(
                layer_id, lot.zone, ordinary_config.conditions, lot=ordinary_config.measures
            )
            applied = _yard(got, "setback_rear_ft")
            ordinary_rear = _yard(ordinary, "setback_rear_ft")
            if applied is not None and ordinary_rear is not None and applied != ordinary_rear:
                setback_rules = ordinary
                depth_rear_ft = applied

        # WHICH STREET IS THE FRONT (FOLLOWUPS 4(e)): where the code names it
        # the lot is cut with that front; where it leaves it to the applicant
        # each street is tried and the better answer kept; where it names it
        # by what the screen does not hold (`worse`, FOLLOWUPS 232) each
        # street is tried and the WORSE kept. None: no front is named and every street edge is a front, as
        # before 2026-09-26.
        #
        # WHICH END OF A THROUGH LOT (FOLLOWUPS 6(i)): a lot with a street
        # at each end names its far line by `front_lot_line_through` --
        # `owner` tries each end as the front with the other the rear and
        # keeps the better; `both_unless_no_access` and unread screen both
        # fronts and each end as the rear and keep the WORSE, since nothing
        # says which is true; `both` is the lot as cut.
        #
        # `depth` (Gresham 3.0100) offers only the streets from which the lot
        # makes the zone's minimum depth, both where both do (Steph
        # 2026-10-20). `manager` (Gresham's double frontage lot) is the lot
        # as cut, each street a front, flagged as a guess (Steph 2026-10-20).
        fronts: tuple[float | None, ...] = corner_fronts(
            lot.edges,
            front_lot_line_rule(got),
            min_depth_ft=front_min_depth_ft(got, design),
            rear_rule=got.get("rear_lot_line_corner"),
        ) or (None,)
        # One front the owner might have named, the whole screen under it
        # (:func:`court_setback_settled`, court-setback-2 finding 2).
        taken = _FRONT_TAKEN.get()
        if taken is not None and fronts != (None,):
            fronts = tuple(
                f for f in fronts if f is not None and bearing_delta(float(f), taken) <= 1e-6
            ) or fronts
        plans: list[tuple[Any, LotEdges | None, float | None]] = []
        worst = False
        # Two streets of which nobody can say which is the front (FOLLOWUPS 361):
        # the better plan is shown, and stands GREEN only where the lot passes
        # with the other the front too (:mod:`flats.ingest.each_reading`).
        doubt = False
        guessed = False
        # Readings whose driveway the code may send to the street at the
        # REAR (Tualatin 36.400(1)(b), 75.020(1); FOLLOWUPS 41): a court
        # entered off the back street is not drawn, so the reading is held.
        back: tuple[bool, ...] = ()
        if fronts != (None,) and lot.edges is not None:
            # Under `entrance` a design whose door face is not stated cannot
            # bind its doors to the front (`front_doors`): the worse kept.
            doubt = len(fronts) > 1 and front_doubt(lot.edges, front_lot_line_rule(got))
            worst = len(fronts) > 1 and (
                front_lot_line_rule(got) == CORNER_WORSE
                or (front_lot_line_rule(got) == CORNER_ENTRANCE and design.door_face != "width")
            )
            # WHICH LINE IS THE REAR (FOLLOWUPS 222): where an official picks
            # it, each front is also tried with the other interior line the
            # rear, and the worse of a front's readings kept (`_worst_rear`).
            plans = [
                (f if k == 0 else ("rear", f), e, f)
                for f in fronts
                for k, e in enumerate(
                    corner_rear_plans(lot.edges, f, got.get("rear_lot_line_corner"))
                )
            ]
        else:
            through_rule = front_lot_line_through_rule(got)
            readings, worst = through_plans(lot.edges, through_rule)
            guessed = through_guessed(lot.edges, through_rule)
            back = through_back_access(
                lot.edges, through_rule, got.get("corner_access_street") == "lowest_class"
            )
            plans = [(("through", k), e, None) for k, e in enumerate(readings)]
            if not plans:
                plans = [(None, lot.edges, None)]
        # A through lot whose code leaves both ends a front, or names no
        # front (DRIVE_READ), and sends the driveway to the lowest-class
        # street: which street the drive takes is the drawn plan's, read after
        # it is drawn (:func:`through_drive_held`; lanes through-drive-5, -8).
        plans = each_reading.plans_held(plans, lot.only_line)
        both_rule = front_lot_line_through_rule(got)
        drive_read = fronts == (None,) and both_rule in DRIVE_READ
        lowest = got.get("corner_access_street") == "lowest_class"
        tried: list[tuple[Screened, Fitter]] = []
        # Each plan's answer and which of its driveway readings it stands on.
        lines_read: list[tuple[Any, Any, float | None, tuple[bool, ...], bool]] = []
        access_log: list[dict[str, Any]] = []
        unranked: list[bool] = []
        # Aligned with `tried`: the reading held for a driveway off the back
        # street (`back`), applied to the winner after its last pass, as
        # `unranked` is, since the passes below re-derive the screening.
        held: list[bool] = []
        plain: ZoneResolution | None = None
        alleyed: ZoneResolution | None = None
        geometry_observed = (
            {**lot.observed, EASTERN_PATTERN_AREA: False}
            if depth_rear_ft is not None
            else lot.observed
        )
        for plan_key, plan_edges, front in plans:
            here = lot
            if plan_edges is not lot.edges:
                here = dataclasses.replace(lot, edges=plan_edges)
            # The side street feeds the court only where it meets the lot along
            # a drive's width (FOLLOWUPS 172): a few feet of a street's end
            # beside a lot line that otherwise abuts a neighbour carries no
            # drive, and the court is reached by the lane from the front.
            if here.facts.corner and not side_street_takes_drive(
                plan_edges, drive_width(got, design.parking.lane_width_ft)
            ):
                here = dataclasses.replace(
                    here, facts=dataclasses.replace(here.facts, corner=False)
                )
            if guessed:
                here = dataclasses.replace(
                    here, facts=dataclasses.replace(here.facts, through_front_guessed=True)
                )
            # A lowest-class driveway off a corner lot whose named front is
            # the quieter street comes off the front (Steph 2026-10-05).
            plan_got = pdx_behind.access(got, measured_access(got, plan_edges, front))
            # A street class nobody measured: the driveway is tried off each
            # street and the worse answer kept (FOLLOWUPS 49(c)).
            other_got = unknown_access(got, plan_edges, front)
            # The drive off the front instead, where the code lets it, on the
            # drive's own further screens only (FOLLOWUPS 318).
            plan_got = drive_elsewhere.access(plan_got, lot, plan_edges, front)
            row_angles = _townhouse_row_angles(
                here, design, got, front, angles
            )
            # One search per distinct envelope and angle set: apartment and
            # townhouse forms may share the former without sharing the row.
            fitters = pool.setdefault(tuple(row_angles), {})
            if plain is None and lot.observed.get("alley_at_rear") and rear_off_alley(here.edges):
                # A rear line off the alley owes the ordinary rear setback:
                # the same lot resolved without the rear alley (FOLLOWUPS 12(b)).
                bare = configure(
                    lot.facts, design, observed={**geometry_observed, "alley_at_rear": False}
                )
                plain = rules.resolve(layer_id, lot.zone, bare.conditions, lot=bare.measures)
            if alleyed is None and part_rear_alley(here):
                # A rear alley along PART of the line: the covered stretch
                # abuts the alley and takes its rear (Steph 2026-09-28).
                on = configure(
                    lot.facts, design, observed={**geometry_observed, "alley_at_rear": True}
                )
                alleyed = rules.resolve(layer_id, lot.zone, on.conditions, lot=on.measures)
            envs = []
            # Two unequal side yards (Milwaukie 19.301.5.A): the code leaves
            # to the builder which side takes the larger, so the envelope is
            # cut each way and the better answer kept. One pass everywhere
            # else.
            for larger_side in larger_side_choices(here, got if setback_rules is None else setback_rules):
                whole_line = envelope_for(
                    here,
                    got,
                    plain,
                    setback_rules=setback_rules,
                    depth_rear_ft=depth_rear_ft,
                    larger_side=larger_side,
                )
                envs.append(whole_line)
                if alleyed is not None and part_rear_alley(here):
                    # Both cuts are tried and the better answer kept: the stretch
                    # cut is charged the court against the alley's (smaller) rear
                    # everywhere, since the fit does not say where along the line
                    # the court stands, which can cost more behind the uncovered
                    # stretch than it gains behind the covered one; the whole-line
                    # ordinary cut is the answer before 2026-09-29. Each is sound
                    # alone, so the better of the two is.
                    cut = envelope_for(
                        here,
                        got,
                        plain,
                        alleyed,
                        setback_rules=setback_rules,
                        depth_rear_ft=depth_rear_ft,
                        larger_side=larger_side,
                    )
                    if cut.setbacks != whole_line.setbacks:
                        envs.append(cut)
            # The corner clear-vision areas come off the building's ground
            # (FOLLOWUPS 161): the area surely kept always, and, where the
            # larger area it may be bites too, both cuts are tried -- the
            # larger clear, or the smaller held YELLOW (`sight_cut`).
            cuts = [cut for env in envs for cut in sight_cut(here, lot, env)]
            # The better of the envelope cuts for this reading of the lot;
            # the readings are ranked against each other below.
            variants = each_reading.variants_held(plan_got, other_got, lot.only_line)
            by_access = [
                (variant, min(
                    (
                        _screen_on(
                            sighted, design, config, variant, env, front, row_angles, fitters,
                            step_deg, policy=policy, relief=relief, plan=plan_key,
                            streets=lot.edges,
                        )
                        for env, sighted in cuts
                    ),
                    key=lambda t: _front_rank(t[0]),
                ))
                for variant in variants
            ]
            # Only a plan that turns the colour or the triage worse replaces
            # the one measured access chose: a tie keeps it, so its drawing
            # (and the flags that drawing owes) stands.
            used, shot, asked = _pick_access(by_access)
            streets = tuple(v is other_got for v in variants)
            if other_got is not None and access_settled(plan_edges, front):
                streets = (used is other_got,)  # no class could send it to the other street
            lines_read.append((shot[0], plan_key, front, streets, used is other_got))
            unranked.append(asked)
            held.append(
                isinstance(plan_key, tuple)
                and plan_key[0] == "through"
                and plan_key[1] < len(back)
                and back[plan_key[1]]
            )
            if front is not None:
                access_log.append(access_record(got, used, plan_edges, front))
            tried.append(shot)
        if any(_is_rear_reading(p[0]) for p in plans):
            tried, unranked, access_log = _worst_rear(plans, tried, unranked, access_log)
            # Rear readings are a corner lot's; `back` is a through lot's.
            held = [False] * len(tried)
        # Drawn for the winner only: one more window search per design.
        first: dict[str, Any] | None = None
        if worst:
            # The worse reading: the lower colour, the tighter fit, and on a
            # tie (the pod's slack is often measured across the lot, which
            # the ends do not touch) the smaller envelope.
            won, fitter = max(tried, key=lambda t: (*_front_rank(t[0]), -_env_sqft(t[0])))
        else:
            # A reading held for a driveway off the back street is weighed
            # as held: where the applicant names the front (`owner`), the
            # front on the quieter street is the plan the code allows, and
            # a held reading may not outrank it (FOLLOWUPS 41, Happy Valley
            # and Milwaukie through lots).
            view = [
                (_back_street(t[0]), t[1]) if held[i] else t for i, t in enumerate(tried)
            ]
            # And at the same colour, the reading the code allows outranks a
            # held one before the stall band or the court's exposure does.
            best = min(_COLOUR[t[0].signed.colour] for t in view)
            free = [
                t for i, t in enumerate(view) if not held[i] and _COLOUR[t[0].signed.colour] == best
            ]
            among = free or view
            if fit_only:
                pick = min(among, key=lambda t: _front_rank(t[0]))[0]
            else:
                # The front the applicant would choose, and on a tie the court
                # least exposed to a street (Steph 2026-09-19, step 3).
                pick, _, first = least_exposed(among, lot)
            at = next(i for i, t in enumerate(view) if t[0] is pick)
            won, fitter = tried[at]
        won_at = next(i for i, t in enumerate(tried) if t[0] is won)
        others = each_reading.lost_to(lines_read, won, worst=worst or doubt)
        ask_rank, ask_back = unranked[won_at], held[won_at]
        if access_log and len(access_log) == len(tried):
            won = dataclasses.replace(won, access=_access_won(access_log, tried, won))
        won = dataclasses.replace(won, other_lines=others)
        if fit_only:
            won = _rank_unknown(won) if ask_rank else won
            out.append(_back_street(won) if ask_back else won)
            continue
        if first is None:
            first = drawing_for(won, fitter)
        first = stair_slide.on_spot(won, fitter, first, drawing_for)
        if drive_read and through_drive_held(lot.edges, both_rule, lowest, first):
            # Drawn at the busier end (or not said): drawn again at the
            # quieter one where it is a front of this reading, and kept where
            # the drive then takes it.
            quiet = quieter_end_lines(lot.edges, both_rule, lowest)
            if quiet and set(quiet) <= set(_street_lines(won.lot)):
                alt = drawing_for(won, fitter, street=quiet)
                if alt is not None and not through_drive_held(lot.edges, both_rule, lowest, alt):
                    first = alt
        won = dataclasses.replace(won, drawing=first)
        won = court_turned(won, fitter, policy=policy, relief=relief)
        won = front_max_checked(won, fitter, policy=policy, relief=relief)
        placed = won.drawing
        won = fire_checked(won, lot, roads, policy=policy, relief=relief, fitter=fitter)
        won = slope_checked(
            won, lot, terrain, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads,
        )
        won = flatter_checked(
            won, lot, terrain, fitter, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # Within the maximum front setback of the street the code holds the
        # plan to, where the first search left it beyond (FOLLOWUPS 323).
        won = front_max_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # Only on the further screens of a plan held on two or more readings of
        # its spot (FOLLOWUPS 325, :mod:`flats.ingest.all_holds`): stood where
        # all of them clear at once, before the searches for one of them.
        won = all_holds.spot_checked(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # The doors drawn toward a street, where the code makes them face
        # one and the first drawing stood them off every street (sizer lead
        # 3, ENTRANCE-DRAWN); and a side-street court stood where its drive
        # is proven and its end meets the street (lead 5, ACCESS-COURT-END).
        # Before anything below reads the drawing again; both holds are read
        # once more at the end, on the drawing finally kept.
        won = door_spot.doors_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        won = door_spot.court_end_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # Only on the second screen of a plan held on its court alone
        # (:func:`flats.ingest.court_spot.court_spot_checked`): the court
        # stood clear of every front yard where the drawing stands it in one.
        # The hold is read again at the end, on the drawing finally kept.
        won = court_spot.court_yard_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # Only on the second screen of a plan YELLOW on its doors' spot alone
        # (FOLLOWUPS 267, :func:`foundation_checked`): stood where they read
        # clear, if the fit lists such a spot.
        won = passing_plan.spot_checked(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # Only on the further screens of a plan YELLOW on its drive's spot
        # (FOLLOWUPS 318, :func:`flats.ingest.drive_elsewhere.replaced`):
        # stood where the drive meets the street clear of its spacing.
        won = drive_elsewhere.spot_checked(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # Only on the second screen of a Gateway or East Corridor plan YELLOW
        # on where its parking stands (FOLLOWUPS 312).
        won = pdx_behind.checked(
            won, lot, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # The drive lane kept off the lot lines that are not streets
        # (Beaverton S12): stood elsewhere if the drawn spot is too near and
        # another spot is not; measured at the end of the chain.
        won = driveway_lot_line_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # The planted strip a zone designs into the plan (Washington County,
        # Hillsboro, Tualatin, Gladstone): stood elsewhere if the drawn spot's
        # paving stands inside it and another spot's does not; measured at the
        # end of the chain (lost-green-fix, 2026-12-17).
        won = strip_drive_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # The parking a street frontage faces, read on the plan as it stands
        # and stood elsewhere where it takes more than the code allows
        # (FOLLOWUPS 319).
        won = frontage_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # The front yard's paving, the same way.
        won = paving_placed(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # Glass on every non-street wall (Gresham 7.0420(I)(2)) and no window
        # within 3 ft of a side or rear line (ORSC R302.1): stood elsewhere if
        # the drawn spot is that near and another is not (FOLLOWUPS 186).
        won = wall_openings_checked(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # No home within the South End's porch distance of the street (OCMC
        # 17.22.050.A; the pod has no porch): stood elsewhere if the drawn
        # spot is that near and another is not.
        won = porch.porch_checked(
            won, lot, fitter, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        # The fire route or a flatter spot stood the building elsewhere: its
        # distance from the street and its share of the frontage are measured
        # again where it stands.
        won = moved_checked(won, placed, policy=policy, relief=relief)
        # And what else the first placement answered for the plan kept.
        won = kept_checked(won, lot, policy=policy, relief=relief)
        # Every side wall against a maximum side setback, on the drawing the
        # plan now stands in (FOLLOWUPS 170).
        won = side_max_checked(won, policy=policy, relief=relief)
        # The drawn lane against the street setbacks the code bars access
        # through (Portland 33.130.215.B.1.b; holds-pdx 2026-12-05).
        won = drive_setback_checked(won, policy=policy, relief=relief)
        if _coarse_blocked(won, lot):
            # Eliminated on the coarse map's steep ground alone: screened
            # again, the whole way, as though it were not there, and flagged
            # (FOLLOWUPS 49(h), Steph 2026-10-07).
            (won,) = _screen_lot_once(
                unconfirmed_steep(lot), [design], rules=rules, policy=policy, relief=relief,
                step_deg=step_deg, roads=roads, bound=bound, terrain=terrain, room=room,
            )
            out.append(won)
            continue
        if bound:
            won = _bounded(
                won, lot, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
                roads=roads, pool=pool, fitter=fitter, terrain=terrain,
            )
        if room and won.signed.colour is not flag_plan.Colour.red:
            # Before the strip's second reading: a plan that reading replaces
            # was red, and the reading measures its own.
            won = dataclasses.replace(won, room=_room(won, fitter))
        # The designed-in planted strip against the kept plan's court, lane
        # and drive, first try or not (drive-strip-firsttry): a miss is a
        # bind the strip's readings below may still clear.
        won = strip_drive_checked(won, lot, policy)
        won = strip_waived(
            won, lot, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, bound=bound, terrain=terrain,
        )
        # Hillsboro 12.50.360.A.2: each stall beside its own unit owes no
        # strip and no islands (Steph 2026-12-06).
        won = stalls_assigned(
            won, lot, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, bound=bound, terrain=terrain,
        )
        won = rear_court_checked(won, policy=policy, relief=relief)
        won = court_yard_checked(won, policy=policy, relief=relief)
        won = alley_court_checked(won, policy=policy, relief=relief)
        won = drive_throat_checked(won, policy=policy, relief=relief)
        # A moved side-street court's drive, proven again on the plan kept.
        won = side_drive.settled(won)
        won = sight_driveway_checked(won, lot, roads, policy=policy, relief=relief)
        won = sight_corner_court_checked(won, lot, policy=policy, relief=relief)
        won = entrance_drawn_checked(won, policy=policy, relief=relief)
        won = doors_vehicle_checked(won, policy=policy, relief=relief)
        won = split_zone_checked(won, lot)
        won = drawn_edge_checked(won, lot)
        won = plan_on_lot_checked(won, lot)
        won = plan_on_carve_checked(won, lot)
        # Somebody else's road or driveway on the lot (FOLLOWUPS 336).
        won = others_way.checked(
            won, lot.others_way, lambda: _front_drives(won, lot, won.drawing or {})
        )
        # The corner a curb return dedicates (Milwaukie 19.708.1.D.3).
        won = corner_radius_checked(won, lot)
        won = springwater_checked(won, lot)
        # Gateway and East Corridor vehicle areas (33.526.340.C, 33.521.290.C).
        won = plan_parking_checked(won, lot)
        # Hollywood Subdistrict A: the pod read as a fourplex (Steph 2026-12-07).
        won = hollywood_fourplex_flagged(won, lot)
        # The drainage districts' levee review area (Steph 2026-11-28).
        won = levee_review_checked(won, lot)
        # A back lot, no frontage on a public street (Milwaukie 19.504.6.C).
        won = back_lot_checked(won, lot)
        # Homes on a private street (West Linn 48.030(D), fg6 leftovers).
        won = private_street_homes_checked(won, lot)
        # Annexed land that keeps the county's zoning (pockets-measure).
        won = pocket_city_code_checked(won, lot)
        won = lot_line_buffer.checked(won, lot)
        # Hillsboro's alley fire corridor and Beaverton's entrance walkway
        # (cards-live-wash 2026-12-10).
        won = plan_clearances.alley_centreline_checked(won, lot)
        won = plan_clearances.entrance_walkway_checked(won, lot)
        # A street drawn through the lot, near the plan (rel11 G2).
        won = street_through_checked(won, lot, _WORKER.get("through_streets"))
        won = drive_touch_checked(won)
        # A court fed across a side yard whose drawn aisle meets no street
        # (or side alley) line along a drive's width (FOLLOWUPS 4(e)(iii)).
        won = court_end_checked(won)
        # Parking no drive reaches from any street line (drive-to-side-line).
        won = drive_street_checked(won, lot)
        # A spacing cleared on a stretch of a frontage holds only for a drive
        # drawn on it (rel24 read, finding 1).
        won = drive_spot_checked(won, lot)
        # A court held only as an L must stand drawn as one (FOLLOWUPS 4(a)).
        won = l_court_checked(won)
        # A lane through a street setback the code bars access through
        # (Portland 33.130.215.B.1.b; FOLLOWUPS 222).
        won = access_setback.checked(won)
        won = driveway_lot_line_checked(won, policy)
        won = road_standin_checked(won, lot)
        # A dedication to widths no stored text prints (Wilsonville, lane pws-gw).
        won = row_width_unread_checked(won, lot)
        # The run's law day (fixed once in _init_worker), so a run that crosses
        # midnight on a dated provision's day screens every lot alike.
        won = pdx.checked(won, lot.pdx_overlays, on=_WORKER.get("law_on"))
        won = historic_lists.checked(won, lot.tlid)
        # Outside public sewer is RED; no data for the place is a flag only
        # (Steph 2026-11-10, rulings.yaml 2026-11-10-no-public-sewer-red).
        won = sewer.checked(won, lot.sewer)
        # Troutdale's single-house setbacks, a second screen of a GREEN plan
        # (TDC 8.120.B.1.a.ii; Steph 2026-11-30).
        won = single_house_checked(
            won, lot, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, bound=bound, terrain=terrain,
        )
        # No GREEN without a drawn building and court (undrawn-greens).
        won = plan_drawn_checked(won)
        # Records for the bound, last, on the colour that stands (rel11 G1).
        won = marks_checked(won, lot)
        # The reading this pass was handed, for the six-step cap, which is
        # not worked here: this pass is the inner step of every search that
        # chooses between readings (the side doors, the narrow lane, the
        # forms, the drive and easement readings, the bound), and the cap
        # is worked once, on the answer they keep (:func:`foundation_checked`).
        won = dataclasses.replace(won, screened_on=lot)
        # The drive on the plan as it finally stands: off the busier end of a
        # both-fronts through lot, or an end whose class is unread, is held.
        if drive_read and through_drive_held(lot.edges, both_rule, lowest, won.drawing):
            ask_back = True
        # A moved drive onto "the lowest class street" of a lot with a street
        # of no class is yellow, then measured (Steph 2026-10-09).
        if won.facts is not None and won.facts.side_court_moved and side_drive.rank_unread(won):
            ask_rank = True
        won = _rank_unknown(won) if ask_rank else won
        out.append(_back_street(won) if ask_back else won)
    return out


#: Whether a stair at a door on a street-facing facade may use its own rows
#: (a step row's ``leads_to``; Portland, Steph 2026-12-14): read by
#: :func:`stair_yards_of`. Off only inside :func:`foundation_checked`'s
#: second search, the one the rows had before.
_STREET_ENTRANCE_ON: contextvars.ContextVar[bool] = contextvars.ContextVar("street_entrance_on", default=True)
#: Set by :func:`_capped` where a placement's steps stood in a street setback
#: only as a street-facing entrance's stair; read by :func:`foundation_checked`.
_STREET_ENTRANCE_USED: contextvars.ContextVar[list[bool] | None] = contextvars.ContextVar(
    "street_entrance_used", default=None
)


def _capped(s: Screened, terrain: Any) -> Screened:
    """``s`` with the six-step cap worked at the doors of its drawing
    (:func:`flats.ingest.foundation_cap.checked`), framed against the street
    lines of the reading it was screened on."""
    got = foundation_cap.checked(s, terrain=terrain, **cap_inputs(s))
    used = _STREET_ENTRANCE_USED.get()
    room = (got.foundation or {}).get("stair_room") if isinstance(got.foundation, Mapping) else None
    if used is not None and room and room.get(foundation_cap.STREET_ENTRANCE):
        used.append(True)
    return _steps_route_shown(got)


def _steps_route_shown(s: Screened) -> Screened:
    """``s`` drawing the drive its steps were read clear of, where the one it
    drew runs over them (:func:`steps_drive_of`; FOLLOWUPS 319), and that
    drive held to the driveway spacing like any other shown
    (:func:`drive_spot_checked`: only ever down). The ring is taken out of the
    ``foundation`` facts: the drawing holds it."""
    room = (s.foundation or {}).get("stair_room") if isinstance(s.foundation, Mapping) else None
    ring = (room or {}).get(foundation_cap.DRIVE_RING)
    if not room or not ring or not s.drawing:
        return s
    room = {k: v for k, v in room.items() if k != foundation_cap.DRIVE_RING}
    route = {"building": s.drawing.get("building"), "drive": [list(p) for p in ring]}
    return drive_spot_checked(
        dataclasses.replace(
            s, foundation={**s.foundation, "stair_room": room}, drawing={**s.drawing, STRIP_ROUTE_KEY: route}
        ),
        s.screened_on or s.lot,
    )


def _street_lot_lines(lot: QuadfitLot) -> tuple[tuple[float, float, float, float], ...]:
    """The lot's street lot lines -- its front and street-side edges, never
    an alley nor a private road the yards do not count -- that a wall is
    read against for a street-facing facade
    (:func:`flats.rules.step_projections.faces_a_street`)."""
    if lot.edges is None:
        return ()
    return tuple(
        (e.x1, e.y1, e.x2, e.y2)
        for e in lot.edges.edges
        if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley
    )


def cap_inputs(s: Screened) -> dict[str, Any]:
    """What :func:`flats.ingest.foundation_cap.checked` reads off ``s``
    besides its drawing: the lot, its ground classes, the street lines of
    the reading it was screened on, and the ground the steps may use."""
    here = s.screened_on or s.lot
    yards = stair_yards_of(s, here)
    return dict(
        lot_geom=here.lot_geom, classes=here.foundation_classes, tlid=here.tlid,
        streets=lambda: (*_street_lines(here), *_side_street_lines(here)),
        yards=None if yards is None else yards.ground, yards_key=None if yards is None else yards.key,
        yard_rule=None if yards is None else yards.rule, strict_yards=None if yards is None else yards.strict,
        street_yards=None if yards is None else yards.street, street_lines=_street_lot_lines(here),
        **drive_inputs(s),
    )


def drive_inputs(s: Screened) -> dict[str, Any]:
    """:func:`cap_inputs`'s drive to the street for the steps' room
    (drive-strip-firsttry), read off ``s``'s own drawing, and what it reads
    (the cache's key). Asked by itself where a plan is read at another spot
    (:func:`flats.ingest.passing_plan.spot_checked`)."""
    here = s.screened_on or s.lot
    drive = steps_drive_of(s, here) if s.fit is not None else None
    drive_key = None
    if drive is not None:
        how = _drive_lines(s, here)
        drive_key = (
            how["lines"], how["streets"], how["width_ft"], s.fit.angle_deg, lot_line_buffer_ft(s.rules),
            s.rules.get("parking_lot_line_buffer_binds") is True, strip_reaches_lane(s.rules),
            tuple(map(tuple, (s.drawing or {}).get("drive") or ())),
            # The route the drawing shows, which the answer may replace.
            tuple(map(tuple, ((s.drawing or {}).get(STRIP_ROUTE_KEY) or {}).get("drive") or ())),
            # What the planted strip's lines are read off (:func:`_strip_lines`).
            here.edges, tuple(getattr(here, "strip_free", ()) or ()), getattr(s, "street_edges", None),
            tuple(map(tuple, here.access or ())),
        )
    return dict(drive=drive, drive_key=drive_key)


def foundation_checked(
    lot: QuadfitLot,
    designs: Sequence[Design],
    got: list[Screened],
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float = DEFAULT_STEP_DEG,
    roads: Any = None,
    terrain: Any = None,
) -> list[Screened]:
    """``got`` -- :func:`screen_lot`'s answers before the foundation -- with
    the six-step cap at the doors and the room for their steps
    (FOLLOWUPS 213; Steph 2026-11-20, rulings.yaml
    2026-11-20-foundation-six-step-cap-red, -near-cap-yellow,
    2026-11-20-stair-room-reserved and 2026-11-20-stair-no-room-red-flag).

    Worked once, on the answer every search kept (fd8 bound: worked inside
    :func:`_screen_lot_once`, the cap turned a side-door or narrow-lane
    reading red, the search then kept the street-facing miss, and the lot
    went red on ``fit_ft`` with no foundation reason), so the cap never
    chooses which plan the screen keeps.

    The cap first (:func:`_capped`). Where a drawn unit lands on the
    court's stalls, the lane or past the lot line
    (:func:`flats.ingest.foundation_cap.stair_room_of`), the lot is
    screened again, the whole way (:func:`_screen_lot_plain`), with the plan
    keeping that much room (:meth:`flats.designs.model.Design.reserving`:
    the standoff off the rear wall raised, a strip beside the building
    before its lane, the long faces kept that far inside the lot), and the
    cap worked on the new placement; where its steps still land, the room is
    widened, up to :data:`flats.ingest.foundation_cap.STAIR_PASSES`
    placements. No room at the end: RED with the flag naming the door
    (:func:`flats.ingest.foundation_cap.no_room`). A lot already red is left
    alone. A plan whose steps pass only on their half foot, and that is not
    GREEN there or draws them past the lot line, is stood again the same way
    and the new placement kept where it reads better
    (:func:`flats.ingest.foundation_cap.moved_reads_better`). A placement that reads another colour than the first carries
    FOUNDATION-STAIR-MOVED either way: a better one held at the first's
    colour, a worse one as it reads (:func:`flats.ingest.foundation_cap.
    reconciled`).

    Last, an answer YELLOW only on its doors' spot is screened once more
    with the passing-plan search on, and the plan at another spot taken
    where it passes every check outright (:func:`flats.ingest.passing_plan.
    passing_spot`; FOLLOWUPS 267). A plan still RED for want of room for its
    steps carries the YELLOW the last tries found (:attr:`Screened.spare`).

    A plan :func:`strip_drive_placed` stood elsewhere for its planted strip
    (:attr:`Screened.strip_moved`) that is not GREEN after all of that is
    read again as first drawn: screened whole with no strip move and put
    through all of the above, and that answer kept where its colour is the
    better (rel21b move read, finding 2); so is one slid to draw its drive's
    gap, here or at a placement tried above (:attr:`Screened.slid`). A plan :mod:`flats.ingest.door_spot`
    stood elsewhere (:attr:`Screened.door_moved`), itself or at a placement
    tried above, is read again as first drawn the same way. Where neither reading is the better, the YELLOW one of
    them carries is not lost with it (:func:`flats.ingest.held_plan.better_of`).
    An answer RED only here, where the plan kept may have been chosen over one
    held YELLOW for its drive's gap, is read again with that hold left for the
    end (:func:`gap_hold_waits`). A plan RED after all of that whose hose search
    passed over a spot a silent code's front yard only holds is read once more
    with that spot allowed (:mod:`flats.ingest.hose_yard`; FOLLOWUPS 329). A
    plan the search for flatter ground moved (:attr:`Screened.flat_moved`),
    itself or at a placement tried above, that is not GREEN after all of that
    is read once more with that search off (:func:`flats.ingest.flatter.
    first_spot`; FOLLOWUPS 370). Each answer is one plan's own.
    """
    if terrain is None:
        return got

    slid: list[bool] = []
    doors: list[bool] = []
    flattened: list[bool] = []

    def answered(design: Design, s: Screened, lot: QuadfitLot = lot) -> Screened:
        used: list[bool] = []
        stood: dict[Any, Screened] = {}
        spare: tuple[Screened, str, bool] | None = None

        @contextlib.contextmanager
        def reading(rows: str, street: bool) -> Iterator[None]:
            tokens = (_STEP_ROWS.set(rows), _STREET_ENTRANCE_ON.set(street), _STREET_ENTRANCE_USED.set(used))
            try:
                yield
            finally:
                _STEP_ROWS.reset(tokens[0])
                _STREET_ENTRANCE_ON.reset(tokens[1])
                _STREET_ENTRANCE_USED.reset(tokens[2])

        def run(rows: str, street: bool = True) -> Screened:
            nonlocal spare
            with reading(rows, street):
                one = _foundation_one(lot, design, s, rules=rules, policy=policy, relief=relief,
                                      step_deg=step_deg, roads=roads, terrain=terrain, stood=stood)
            if one.spare is not None and spare is None:
                spare = (one.spare, rows, street)
            return one

        # The objective rows first. Where the answer is worse than green and
        # the steps landed somewhere, the same search with every setback
        # whole (what a place with no row reads), the better colour kept: a
        # row added never loses a placement the whole yards find. A row that
        # turns on a judgement only where the steps still have no room.
        rows, street = "objective", True
        answer = run(rows)
        # A street-facing entrance's stair (Portland, Steph 2026-12-14) only
        # loosens where steps may stand, but a first placement it clears is
        # kept where the room search would have moved the building to a
        # better one. Where it was used and the answer is worse than green,
        # the search as it ran without it, the better colour kept.
        if used and _colour_rank(answer) < _GREEN_RANK:
            before = run(rows, street=False)
            if _colour_rank(before) > _colour_rank(answer):
                answer, street = before, False
        if (
            _colour_rank(answer) < _GREEN_RANK
            and _steps_landed(answer)
            # Red on a check the first placement already read red (no stair
            # reason): the same at every placement, whatever the rows.
            and (answer.signed.colour is not flag_plan.Colour.red or _stair_red(answer))
            and step_projections.rows_for(s.rules.jurisdiction, s.rules.zone, (s.screened_on or s.lot).observed)
        ):
            whole = run("none")
            if _colour_rank(whole) > _colour_rank(answer):
                answer, rows, street = whole, "none", True
        if _stair_red(answer) and stair_judged(s):
            judged = run("judged")
            # Better, not merely not RED: an answer held YELLOW on the half
            # foot the fit and the steps share (foundation_cap.shared_only)
            # is not traded for a YELLOW resting on a judgement too.
            if _colour_rank(judged) > _colour_rank(answer):
                answer, rows, street = judged, "judged", True

        def one(here: QuadfitLot, d: Design) -> Screened:
            (got,) = _screen_lot_plain(
                here, [d], rules=rules, policy=policy, relief=relief, step_deg=step_deg,
                roads=roads, terrain=terrain,
            )
            return got

        def again(d: Design) -> Screened | tuple[Screened, ...]:
            # A lot screened with a doubtful private drive and without it,
            # the worse kept (drive_reading): the whole screen as always AND
            # each reading on its own, so each meets the six-step cap before
            # the worse of all three is kept (passing_plan.passing_spot; rel23
            # move read, 32E04DC01100). The whole screen stays in: a reading
            # screened alone may take another form or door than the two
            # screened together, and the search is never made greener by it
            # (1N128CD08400 read YELLOW to GREEN without it). An applicant's
            # choice between the readings (second_better) keeps the better,
            # which the cap on the kept one already answers.
            if lot.second is not None and not lot.second_better:
                return one(lot, d), one(dataclasses.replace(lot, second=None), d), one(lot.second, d)
            return one(lot, d)

        # A plan YELLOW only on its doors' spot: another spot that passes
        # every check wins (FOLLOWUPS 267; Steph 2026-11-03, rulings.yaml
        # 2026-11-03-green-plan-beats-yellow-preferred), its steps read by
        # the rows the answer was read by.
        def passed(x: Screened, rows: str, street: bool) -> Screened:
            with reading(rows, street):
                return passing_plan.passing_spot(
                    x, again=again, cap=lambda y: _capped(y, terrain), worse=_worse, bare=design,
                )

        slid.extend(True for x in (s, *stood.values()) if getattr(x, "slid", False))
        doors.extend(True for x in stood.values() if getattr(x, "door_moved", False))
        flattened.extend(True for x in (s, *stood.values()) if getattr(x, "flat_moved", False))
        answer = passed(answer, rows, street)
        if spare is not None and _colour_rank(answer) < _GREEN_RANK:
            kept = passed(*spare)
            answer = kept if _colour_rank(kept) == _GREEN_RANK else dataclasses.replace(answer, spare=kept)
        # Gateway and East Corridor: the court behind the building from every
        # street (FOLLOWUPS 312; :mod:`flats.ingest.pdx_behind`).
        with reading(rows, street):
            return pdx_behind.placed(answer, again=again, cap=lambda y: _capped(y, terrain), worse=_worse)

    out: list[Screened] = []
    for design, s in zip(designs, got):
        slid.clear()
        doors.clear()
        flattened.clear()
        answer = answered(design, s)
        flat_moved = bool(flattened)
        if (getattr(s, "strip_moved", False) or slid) and _colour_rank(answer) < _GREEN_RANK:
            # The plan stood elsewhere for its planted strip and not GREEN
            # there: the plan as first drawn is read too, whole -- screened
            # again with no strip move, every check and the doors' searches
            # its own -- and kept where its colour is the better (rel21b move
            # read, finding 2: 1S101AC01300, the first plan's steps search
            # found a GREEN spot keeping the strip; Steph 2026-11-03,
            # rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred).
            # Nothing of one plan is mixed into the other.
            with strip_placing_off():
                (first,) = _screen_lot_plain(
                    lot, [design], rules=rules, policy=policy, relief=relief, step_deg=step_deg,
                    roads=roads, terrain=terrain,
                )
                other = answered(design, first)
            answer = held_plan.better_of(answer, other)
        if (
            answer.signed.colour is flag_plan.Colour.red
            and s.signed.colour is not flag_plan.Colour.red
            and _driveway_measured(s, s.drawing) is not None
        ):
            # A drive's gap no plan draws is YELLOW, never RED (coordinator
            # 2026-12-22, FOLLOWUPS 319). Held YELLOW while the plans are
            # compared, it lost to one with no room for its steps
            # (32E07CD05500, YELLOW to RED): the lot is read once more with
            # that hold left for the end.
            with gap_hold_waits():
                (first,) = _screen_lot_plain(
                    lot, [design], rules=rules, policy=policy, relief=relief, step_deg=step_deg,
                    roads=roads, terrain=terrain,
                )
                other = answered(design, first) if first.gap_undrawn else None
            if other is not None:
                other = driveway_lot_line_checked(other, policy)
                # As good is enough: both RED, the plan the hold never chose
                # against is the one the turned pass may still answer
                # (32E07CD05500, whose other form may not turn).
                answer = held_plan.better_of(other, answer)
        for due, short_of, read in (
            # The plan stood elsewhere for its doors or its court's end
            # (flats.ingest.door_spot) and not GREEN there: the plan as first
            # drawn is read too, the same way, and kept where its colour is
            # the better (doors-court-end trial: 1S122CD08900's door spot
            # went RED on the six-step cap, its first plan YELLOW on the
            # doors alone; rulings.yaml 2026-11-10-side-door-fit-yellow). So
            # is one a placement kept for its steps' room was stood elsewhere
            # for (32E07CC00100: 52.2 in at its back door there, 26.9 before).
            (getattr(s, "door_moved", False) or bool(doors), _GREEN_RANK, lambda: lot),
            # RED, with a spot the hose reaches passed over for a court a
            # silent code only holds (hose_yard: 1N134C001600).
            (getattr(s, "hose_passed_over", False), _YELLOW_RANK, lambda: hose_yard.allowed(lot)),
        ):
            if not due or _colour_rank(answer) >= short_of:
                continue
            with door_spot.placing_off():
                here = read()
                (first,) = _screen_lot_plain(
                    here, [design], rules=rules, policy=policy, relief=relief, step_deg=step_deg,
                    roads=roads, terrain=terrain,
                )
                other = answered(design, first, here)
            answer = held_plan.better_of(answer, other)
        if flat_moved and _colour_rank(answer) < _GREEN_RANK:
            # Stood on flatter ground before the steps at its doors were read,
            # and not GREEN there: the plan the screen finds with that search
            # off is read too, whole, and kept where its colour is the better
            # (FOLLOWUPS 370: 1S124AC00800, a back door 55.2 in up at the
            # flatter spot, 35.9 in without the move): a GREEN here, a YELLOW
            # once no later search has better.
            here = first_spot(lot)
            (first,) = _screen_lot_plain(
                here, [design], rules=rules, policy=policy, relief=relief, step_deg=step_deg,
                roads=roads, terrain=terrain,
            )
            answer = held_plan.beside(answer, answered(design, first, here))
        if getattr(s, "drive_held", False) and not answer.drive_held:
            answer = dataclasses.replace(answer, drive_held=True)
        out.append(answer)
    return out


_GREEN_RANK = 2
_YELLOW_RANK = 1


def _colour_rank(x: Screened) -> int:
    """GREEN 2, YELLOW 1, RED 0, on the colour the lot shows."""
    return {flag_plan.Colour.green: 2, flag_plan.Colour.yellow: 1}.get(x.signed.colour, 0)


def _steps_landed(x: Screened) -> bool:
    """Whether any placement of ``x``'s steps landed on something (the
    room search ran)."""
    room = (getattr(x, "foundation", None) or {}).get("stair_room") or {}
    return bool(room.get("hits") or room.get("first_hits"))


def _foundation_one(
    lot: QuadfitLot,
    design: Design,
    s: Screened,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
    terrain: Any,
    stood: dict[Any, Screened] | None = None,
) -> Screened:
    """One design's answer in :func:`foundation_checked`. ``stood`` keeps each
    placement screened with room kept, so the step rows read one after the
    other (:data:`_STEP_ROWS`) never screen the same placement twice; only
    strips standing on the required yards turn on the rows."""
    first = _capped(s, terrain)
    stood = {} if stood is None else stood

    def stand(kept: StairRoom) -> Screened:
        on_yards = kept.yard_risers > 0 and kept.lot_ft > 0 and not kept.spot
        key = (kept, (_STEP_ROWS.get(), _STREET_ENTRANCE_ON.get()) if on_yards else None)
        if key not in stood:
            (stood[key],) = _screen_lot_plain(
                lot, [design.reserving(kept)], rules=rules, policy=policy, relief=relief,
                step_deg=step_deg, roads=roads, terrain=terrain,
            )
        return stood[key]

    def placed(cur: Screened, kept: StairRoom | None) -> Screened:
        while kept is not None or (foundation_cap.stair_hits(cur) and not (
            cur.signed.colour is flag_plan.Colour.red and cur.screening.colour is flag_plan.Colour.red
        )):
            if kept is None:
                kept = foundation_cap.next_room(cur)
                if kept is None:
                    return foundation_cap.no_room(cur)
            cur = _capped(stand(kept), terrain)
            kept = None
            # Red only where the first placement was already red, on the
            # same checks (a porch the pod lacks at every spot): not the
            # room's doing, so the room is still widened where the steps
            # land (foundation_cap.red_anew).
            if (cur.signed.colour is flag_plan.Colour.red or cur.screening.colour is flag_plan.Colour.red) and (
                foundation_cap.red_anew(cur, first)
            ):
                break
        return cur

    cur = placed(first, None)
    if cur is first and foundation_cap.worth_moving(first):
        # The steps pass where they stand only on their half foot: the plan
        # with room for them is kept where it reads better there.
        strict = foundation_cap.unforgiven(first)
        if strict is not None:
            moved = foundation_cap.reconciled(strict, placed(strict, None))
            if foundation_cap.moved_reads_better(first, moved):
                return moved
    answer = first if cur is first else foundation_cap.reconciled(first, cur)
    answer = _other_stair_fixes(first, cur, answer, placed)
    if _stair_red(answer) and _red(answer):
        # The last tries: a GREEN stands; a YELLOW is kept beside the RED, for
        # the searches still to come (:attr:`Screened.spare`).
        def better(kept: StairRoom | None) -> Screened | None:
            if kept is None:
                return None
            got = foundation_cap.reconciled(first, placed(first, kept))
            return got if _colour_rank(got) > _colour_rank(answer) else None

        got = better(foundation_cap.near_room(cur)) or better(stair_slide.slid_room(
            (cur, first), lambda x: foundation_cap.facts_of(x, terrain=terrain, **cap_inputs(x))
        ))
        if got is not None:
            return got if _colour_rank(got) == _GREEN_RANK else dataclasses.replace(answer, spare=got)
    return answer


#: Stair-room passes re-run on another court fix, at most, per lot: the
#: ledger offers a few fixes per court (FOLLOWUPS 225).
STAIR_FIX_TRIES = 6


def _stair_red(x: Screened) -> bool:
    """Whether ``x`` ends on its steps' room: RED, or held YELLOW where they
    miss only by what the fit does (:func:`flats.ingest.foundation_cap.
    shared_only`), which another court fix may still clear."""
    return any(
        r in v.reasons
        for v in (x.signed, x.screening)
        for r in (foundation_cap.STAIR_ROOM, foundation_cap.STAIR_SHARED)
    )


def _fix_taken(s: Screened) -> Fix | None:
    """The court turn fix ``s``'s re-placement took, where the ledger offers
    its court another one after it; None where it took none (a court beside
    the building, a column, a court that needs no fix) or none is left
    (FOLLOWUPS 225)."""
    if s.fit is None or s.fit.court_fix is None or s.fit.beside or s.fit.column or s.facts is None:
        return None
    taken = Fix(*s.fit.court_fix)
    left = court_across(s.design, s.rules, s.facts.alley, corner=s.facts.corner).fixes
    return taken if any(f != taken for f in left) else None


def _other_stair_fixes(
    first: Screened,
    cur: Screened,
    answer: Screened,
    placed: Callable[[Screened, StairRoom | None], Screened],
) -> Screened:
    """``answer`` -- RED on its steps' room after the stair-room passes --
    with the court's other turn fixes tried first (FOLLOWUPS 225).

    The screen takes the first fix the lot holds, least paving first, and the
    dead end near the last (Steph 2026-10-03, rulings.yaml
    ``2026-10-03-dead-end-last-resort``: "the 13 foot dead end should be
    almost a last-resort"). A last resort is still tried before the lot is
    called RED: where the re-placement's court took a fix and the ledger
    offers another, the stair-room passes run again from the first room
    kept with that fix withheld (:attr:`flats.designs.model.StairRoom.
    fixes_tried`), so the fit takes the next in the ledger's order. The
    first answer not RED on its steps' room stands, through
    :func:`flats.ingest.foundation_cap.reconciled` (a better colour held at
    the first placement's, FOUNDATION-STAIR-MOVED); none, the first RED
    stands. Every fix tried is one the ledger measured the car using on that
    court, so nothing passes on a court nobody drove. A YELLOW plan
    :func:`cap_layout_placed` drew waits for the fixes left: before it, that
    fix was RED on its parking cap and the next was tried (FOLLOWUPS 345)."""
    capped = not _stair_red(answer) and answer.cap_court is not None and held_plan.rank(answer) == 1
    if cur is first or not (_stair_red(answer) or capped):
        return answer
    tried: list[tuple[float, float, float]] = []
    last = cur
    held = answer if capped else None
    for _ in range(STAIR_FIX_TRIES):
        taken = _fix_taken(last)
        if taken is None:
            break
        tried.append(tuple(taken))
        start = foundation_cap.next_room(first)
        if start is None:
            break
        last = placed(first, start.model_copy(update={"fixes_tried": tuple(tried)}))
        got = foundation_cap.reconciled(first, last)
        if not _stair_red(got):
            if got.cap_court is None or held_plan.rank(got) == 2:
                return _fixes_noted(got, tried)
            held = held or _fixes_noted(got, tried)
        elif _red(answer) and not _red(got):
            answer = got  # held YELLOW (foundation_cap.shared_only), not RED
    return held or _fixes_noted(answer, tried)


def _fixes_noted(s: Screened, tried: Sequence[tuple[float, float, float]]) -> Screened:
    """``s`` with the court fixes the stair-room passes withheld kept in its
    ``foundation`` row (FOLLOWUPS 225), where any were."""
    room = (s.foundation or {}).get("stair_room")
    if not tried or room is None:
        return s
    room = {**room, "fixes_tried": [list(f) for f in tried]}
    return dataclasses.replace(s, foundation={**s.foundation, "stair_room": room})


class _Eased:
    """``rules`` with every street setback measured from a sidewalk
    easement line ``depth_ft`` inside the lot
    (:func:`flats.geom.sidewalk.easement_shifted`), for one lot's screen."""

    def __init__(self, rules: RuleSet, depth_ft: float) -> None:
        self._rules = rules
        self._depth_ft = depth_ft

    def resolve(self, *args: Any, **kwargs: Any) -> ZoneResolution:
        return easement_shifted(self._rules.resolve(*args, **kwargs), self._depth_ft)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


class _Waived:
    """``rules`` with the named standards read as unstated, for
    :func:`strip_waived`'s second reading: every resolution the screen asks
    for on the way -- the yards, the worst-bound readings, the slope's
    re-screen -- comes back without them."""

    def __init__(self, rules: RuleSet, fields: Sequence[str]) -> None:
        self._rules = rules
        self._fields = frozenset(fields)

    def resolve(self, *args: Any, **kwargs: Any) -> ZoneResolution:
        got = self._rules.resolve(*args, **kwargs)
        if not self._fields & set(got.values):
            return got
        return dataclasses.replace(
            got,
            values={k: v for k, v in got.values.items() if k not in self._fields},
            untrusted=tuple(n for n in got.untrusted if n not in self._fields),
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


#: The checks a planted strip can move: the ground the building and its court
#: stand on, and what is measured on the plan drawn there. A bind on any other
#: check (a height, a lot size, the use) stays whatever the strip does.
STRIP_MOVES: frozenset[str] = COURT_SHAPED | {"fire_access_ft", STEEP_GROUND, DRIVE_STRIP_CHECK}


def _strip_moves(s: Screened) -> frozenset[str]:
    """:data:`STRIP_MOVES`, and a parking-frontage cap on a lot with one
    street: the court the strip does not cut stands elsewhere and is another
    size, so its share of the street is its own. Such a lot was answered 0
    unmeasured until its drawing was read (:func:`cap_deferred`), and the cap
    never kept these readings from it (1N231AA00200: a 40 ft L over the cap
    and past the hose; its 36 ft one, drawn clear of the strip, is
    neither). A lot on two streets had its other courts tried on the cap
    before (:func:`_screen_aisle`)."""
    streets = getattr(s, "street_edges", None) or s.lot.edges
    if streets is None or len(street_chains(streets)) > 1:
        return STRIP_MOVES
    return STRIP_MOVES | FRONTAGE_CAPS


#: A fit short by more than this many strip widths is not read again: the
#: strip gives the envelope back at most its own width off each line it
#: stands on, and a shortfall past a few of those is a miss either way. A
#: lot cut here stays RED where a reading might have made it a question --
#: a false red, never a false green.
STRIP_REACH = 3.0

#: How many strip widths a fit may miss by and still be read again by
#: :func:`strip_held_checked`: the same reach :func:`strip_waived` takes. In
#: the rel19 bound the 6 ft strip made some Beaverton fits miss by up to
#: 32.5 ft (1S127BD04600, 5.4 strip widths); 6 widths read them all but cost a
#: whole re-screen of 6,916 more REDs (roughly 50-100 CPU hours a full run), so
#: those 11 lots stay RED, a Someday wrong red (coordinator 2026-12-14: moves
#: only between YELLOW and RED).
STRIP_HELD_REACH = STRIP_REACH

#: The checks a plan's PLACEMENT decides -- where the building, its court,
#: its drive and its steps stand -- which a planted strip held off the lot
#: lines can push into failing: :data:`STRIP_MOVES` and the checks measured
#: on the drawn plan after the fit (the steps at the doors, the drive's gap
#: to a lot line and its way to a street, the frontage shares, the wall
#: openings and the maximum front setback). A RED on any other check (a
#: height, a lot size, the use) is the strip's whatever it does.
STRIP_PLACED: frozenset[str] = STRIP_MOVES | {
    foundation_cap.CHECK,
    foundation_cap.STAIR_CHECK,
    screen_mod.DRIVEWAY_LOT_LINE,
    screen_mod.DRIVE_NO_STREET_CHECK,
    "parking_frontage_share",
    "parking_frontage_width",
    "driveway_frontage_share",
    "building_frontage_min_pct",
    "wall_opening_gap_ft",
    "front_setback_max_ft",
}


def strip_waived(
    s: Screened,
    lot: QuadfitLot,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
    bound: bool,
    terrain: Any = None,
) -> Screened:
    """``s``, or the same design screened without the planted strip the code
    keeps between parking and the lot lines where the strip alone is what
    the plan misses by (Steph 2026-10-04: "Let's have strips be a flag for
    yellow at this time").

    Whether a townhome project owes the strip is open -- OAR
    660-046-0220(2)(e)(E) may hold middle housing to the single-family
    parking standards, which ask none (FOLLOWUPS 36) -- so a plan that
    misses with it and clears without it is a question: the second reading,
    screened the whole way (yards, fit, court, fire, slope, worst bound) on
    rules that state no strip, and carrying
    :data:`~flats.score.screen.PARKING_STRIP_UNCONFIRMED` and its flag, which
    hold it out of GREEN. Kept only where that reading binds nothing; a
    plan that misses either way keeps the strip's answer. Only a plan with a
    miss the strip could move is read again (:data:`STRIP_MOVES`,
    :data:`STRIP_REACH`). Before it is held as a question, the same reading
    is measured as drawn: where its court (and lane, where the strip reaches
    it) stands the strip's width off every line the strip is owed along
    (:func:`strip_drawn_clear`; per line in Portland, :func:`strip_free_edges`)
    it keeps the strip whether or not the strip is owed, and carries
    PARKING-STRIP-DRAWN, a note, instead (holds-batch-6, 2026-12-19).

    Where the zone states ``parking_lot_line_buffer_binds`` the strip
    stands: the OAR cannot reach (no new detached house, or zoned primarily
    commercial), or Steph ruled the strip designed into the plan (Washington
    County unincorporated, Hillsboro, Tualatin, Gladstone, 2026-12-05). There
    the second reading is no question: it is kept only where its DRAWN plan
    keeps the strip -- court, and lane where the strip reaches it, at least
    the strip's width off every lot line that is not a street
    (:func:`strip_drawn_clear`) -- and carries PARKING-STRIP-DRAWN, a note
    below the yellow line. The fit's own sums charge the strip coarsely (the
    envelope's sides held the strip off for the building too, the court's
    side-yard credit cut by it), so a plan they miss can still stand clear
    of it as drawn (lane rulings-1205-strip, 2026-12-06: 22E17BA02700,
    1S107BB01700); a drawn plan inside the strip keeps the miss.
    """
    strip = lot_line_buffer_ft(s.rules)
    binds = s.signed.binds
    if strip <= 0 or not binds or lot.facts.strip_waived or lot.facts.strip_drawn:
        return s
    if lot.facts.stalls_assigned:
        return s
    designed_in = s.rules.get("parking_lot_line_buffer_binds") is True
    if designed_in and not _STRIP_ALTERNATES.get():
        return s
    moves = _strip_moves(s)
    for b in binds:
        if b.check not in moves:
            return s
        if b.check in ("fit_ft", "fit_across_ft", STEEP_GROUND) and (b.shortfall or 0.0) > STRIP_REACH * strip:
            return s
    def again(marked: dict[str, bool]) -> Screened:
        waived = dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, **marked))
        (got,) = _screen_lot_once(
            waived, [s.design], rules=_Waived(rules, (STRIP_FIELD,)),  # type: ignore[arg-type]
            policy=policy, relief=relief, step_deg=step_deg, roads=roads, bound=bound,
            terrain=terrain,
        )
        return got

    # The plan drawn without the strip, kept where its DRAWN paving stands
    # the strip's width off every line the strip is owed along: whether the
    # strip is owed or not, that plan keeps it, so it is no question
    # (holds-batch-6, 2026-12-19; until then a zone that holds the strip as
    # a question re-read the plan only as waived, and never measured it).
    alt = again({"strip_drawn": True})
    if alt.signed.binds:
        return s
    if strip_drawn_clear(alt, lot, s.rules):
        return alt
    if designed_in:
        return s
    alt = again({"strip_waived": True})
    if alt.signed.binds:
        return s
    return alt


def strip_drawn_clear(s: Screened, lot: QuadfitLot, rules: ZoneResolution) -> bool:
    """Whether ``s``'s drawn plan keeps the planted strip ``rules`` state
    (:func:`lot_line_buffer_ft`): the court, and where the strip reaches it
    (:func:`flats.score.paper.strip_reaches_lane`) the lane and the drive
    run to the street (:func:`_front_drives`), each at least the strip's
    width off every lot line that is not a street -- rear and side lines,
    alleys included. The drive is not measured against the line it enters
    by (a street, an alley or a private road, as :func:`_front_drives`
    takes them): the strip runs along its sides, and every code reaches the
    lot through it at the entrance (Washington County 407-6.6 gives the
    entryway the same 5 ft along it). False wherever the drawing or the
    lot's lines are not there to measure: never a pass on a guess."""
    strip = lot_line_buffer_ft(rules)
    plan = s.drawing
    if strip <= 0:
        return True
    if not plan or not plan.get("fits") or lot.edges is None:
        return False
    court = _ring_poly(plan.get("court"))
    if court is None and s.design.parking.parks:
        return False
    paved = [court] if court is not None else []
    drives: tuple[Any, ...] = ()
    if strip_reaches_lane(rules):
        lane = _ring_poly(plan.get("lane"))
        if lane is not None:
            paved.append(lane)
        drives = _front_drives(s, lot, plan)
    lines, sides = _strip_lines(s, lot)
    if not all(g.distance(line) + 1e-6 >= strip for g in paved for line in lines):
        return False
    if not drives:
        return True
    return all(g.distance(line) + 1e-6 >= strip for g in drives for line in sides)


def _ring_poly(ring: Any) -> Any:
    """A stored drawing's ring as a valid polygon; None where none is drawn."""
    import shapely

    if not ring or len(ring) < 4:
        return None
    got = shapely.Polygon(ring)
    return got if got.is_valid else got.buffer(0)


def _strip_lines(s: Screened, lot: QuadfitLot) -> tuple[list[Any], list[Any]]:
    """``(lines, sides)``: the lot lines a planted strip runs along (every
    line that is not a street; rear and side lines, alleys included), and
    the same less what lies within a foot of a line a drive comes in from
    (a street, an alley or a private road, as :func:`_front_drives` finds
    them), so a drive's mouth is not read as hugging a boundary. The rest of
    every line still counts. Both empty where the lot's lines are not held."""
    import shapely

    if lot.edges is None:
        return [], []
    free = getattr(lot, "strip_free", ())
    free = free if len(free) == len(lot.edges.edges) else ()
    lines = [
        shapely.LineString(((e.x1, e.y1), (e.x2, e.y2)))
        for i, e in enumerate(lot.edges.edges)
        if e.cls not in (EdgeClass.front, EdgeClass.street_side) and e.street_rank is None
        and not (free and free[i])
    ]
    edges = getattr(s, "street_edges", None) or lot.edges
    entry = [
        shapely.LineString(((e.x1, e.y1), (e.x2, e.y2)))
        for e in edges.edges
        if e.alley or e.cls in (EdgeClass.front, EdgeClass.street_side)
    ] + [shapely.LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in lot.access]
    mouth = shapely.unary_union(entry).buffer(1.0) if entry else None
    sides = [line.difference(mouth) if mouth is not None else line for line in lines]
    return lines, [line for line in sides if not line.is_empty]


def _least_ft(shapes: Sequence[Any], lines: Sequence[Any]) -> float:
    """The least distance from any of ``shapes`` to any of ``lines``
    (infinite where either is empty)."""
    got = [float(g.distance(line)) for g in shapes if g is not None for line in lines]
    return min(got) if got else math.inf


@dataclasses.dataclass(frozen=True)
class StripDrawn:
    """How far a kept plan's paving stands off the lot lines a designed-in
    planted strip runs along (:func:`strip_drawn_reading`). Each figure is
    the least distance in feet, None where that part is not drawn or the
    strip does not reach it (Gladstone names the spaces only)."""

    strip_ft: float
    court_ft: float | None
    lane_ft: float | None
    #: The drive to the street: the lane run on straight or the route
    #: :func:`_front_drives` draws, else, where that hugs a line, the best
    #: route over the lot held the strip's width off the lines
    #: (:func:`flats.fit.front_drive.routed`).
    drive_ft: float | None
    #: Whether :attr:`drive_ft` is a route found here, not the drive the
    #: rest of the screen draws.
    drive_routed: bool = False
    #: That route's outline, as the drawing stores a ring, where it is one
    #: (:func:`shown_drawing` stores it in the row's drawing).
    drive_ring: tuple[tuple[float, float], ...] | None = dataclasses.field(default=None, compare=False)

    @property
    def least_ft(self) -> float:
        got = [v for v in (self.court_ft, self.lane_ft, self.drive_ft) if v is not None]
        return min(got) if got else math.inf

    @property
    def short_ft(self) -> float:
        return max(0.0, self.strip_ft - self.least_ft)

    def words(self) -> str:
        parts = [
            f"{name} {v:.1f} ft"
            for name, v in (("court", self.court_ft), ("lane", self.lane_ft), ("drive to the street", self.drive_ft))
            if v is not None and v < 1e6
        ]
        said = ", ".join(parts) if parts else "nothing measured"
        routed = " (the drive re-routed over the lot to keep the strip)" if self.drive_routed else ""
        return (
            f"the drawn paving's least distance to a lot line that is not a street: {said}{routed}; "
            f"the planted strip is {self.strip_ft:g} ft"
        )


def strip_drawn_reading(
    s: Screened, lot: QuadfitLot, rules: ZoneResolution, *, tol_ft: float = 0.0, routes: bool = True
) -> StripDrawn | None:
    """How far ``s``'s kept plan stands off the lot lines the planted strip
    ``rules`` state runs along (:class:`StripDrawn`; drive-strip-firsttry,
    2026-12-12). The court is measured to every line that is not a street;
    where the strip reaches the lane (:func:`flats.score.paper.
    strip_reaches_lane`) the lane is too, and the drive to the street to the
    same lines less its mouth (:func:`_strip_lines`).

    The lane (or the court's band) run on straight to a street, where the
    screen keeps one (:func:`flats.fit.front_drive.straight`), is measured
    first: it is drawn exactly. Where there is none, or it stands inside the
    strip, a route over the lot held the strip's width off the lines and
    clear of the building with no raster slack (:func:`flats.fit.
    front_drive.routed`) is sought and measured as drawn (the raster is a
    foot a cell or coarser: a foot or two more is asked where the first
    route comes out short); where none keeps the strip, one held ``tol_ft``
    less, then one held no strip at all, is measured, so a miss reads as
    its size. The screen's own route (:func:`_front_drives`) is not
    measured: it may graze the building by the raster's slack, which would
    read the gap beside it wider than it is (fg6 lot 27: a 15.9 ft gap read
    as 4.5 ft of strip beside a 12 ft drive, not 3.9). Where no route clear
    of the building reaches a street at all, the drive keeps no strip (0).
    The drive need not run straight: the plan paves whichever route keeps
    the strip.

    With ``routes`` off no route is sought (each is a search over the lot's
    raster, a second or more; the screen's own drives are not drawn either):
    only what is drawn exactly is measured, and a drive with no straight run
    reads as keeping no strip (0) -- the quick reading
    :func:`strip_drive_placed` sorts placements by; never the one a colour
    rests on. Where the strip does not reach the lane no drive is measured,
    either way.

    None where nothing can be measured: no strip, no fitting drawing, the
    lot's lines not held, or no court drawn on a plan that parks."""
    from flats.fit.front_drive import routed, straight

    strip = lot_line_buffer_ft(rules)
    plan = s.drawing
    if strip <= 0 or not plan or not plan.get("fits") or lot.edges is None:
        return None
    court = _ring_poly(plan.get("court"))
    if court is None and s.design.parking.parks:
        return None
    lines, sides = _strip_lines(s, lot)
    reaches = strip_reaches_lane(rules)
    lane = _ring_poly(plan.get("lane")) if reaches else None
    court_ft = _least_ft([court], lines) if court is not None else None
    lane_ft = _least_ft([lane], lines) if lane is not None else None
    drive_ft: float | None = None
    was_routed = False
    route: Any = None
    if reaches and not routes:
        # The quick reading: the straight run alone (one the screen's own
        # drives keep, :func:`flats.fit.front_drive.straight`), no route.
        runs = straight(plan, lot.lot_geom, angle_deg=s.fit.angle_deg, **_drive_lines(s, lot))
        return StripDrawn(strip, court_ft, lane_ft, _least_ft(runs, sides) if runs else 0.0)
    if reaches and _front_drives(s, lot, plan):
        how = _drive_lines(s, lot)
        runs = straight(plan, lot.lot_geom, angle_deg=s.fit.angle_deg, **how)
        drive_ft = _least_ft(runs, sides) if runs else None
        if drive_ft is None or drive_ft + 1e-6 < strip:

            def best(keep: float) -> bool:
                """The best route held ``keep`` off the lines, on the raster
                as it falls and shifted half a cell (a band narrower than a
                cell one steps over, the other lands in); whether any was
                found."""
                nonlocal drive_ft, was_routed, route
                found = False
                for shift in (0.0, 0.5):
                    got = routed(plan, lot.lot_geom, keep_ft=keep, shift=shift, **how)
                    if got is None:
                        continue
                    found = True
                    there = _least_ft([got], sides)
                    if drive_ft is None or there > drive_ft:
                        drive_ft, was_routed, route = there, True, got
                return found

            # The strip, then a foot or two more where the raster's route
            # comes out short of it (a harder hold never finds what the
            # strip's own did not).
            for keep in (strip, strip + 1.0, strip + 2.0):
                if not best(keep) or drive_ft + 1e-6 >= strip:
                    break
            if drive_ft is None or drive_ft + 1e-6 < strip:
                for keep in ((strip - tol_ft,) if tol_ft > 0 else ()) + (0.0,):
                    if best(keep):
                        break
            if drive_ft is None:
                drive_ft = 0.0
    return StripDrawn(strip, court_ft, lane_ft, drive_ft, was_routed, _ring_of_shape(route) if was_routed else None)


def _ring_of_shape(shape: Any) -> tuple[tuple[float, float], ...] | None:
    """``shape``'s outline as the drawing stores a ring (a tenth of a foot);
    of a shape in parts, the largest part's. None where there is none."""
    if shape is None or shape.is_empty:
        return None
    parts = list(getattr(shape, "geoms", None) or [shape])
    part = max((g for g in parts if g.geom_type == "Polygon"), key=lambda g: g.area, default=None)
    if part is None:
        return None
    return tuple((round(x, 1), round(y, 1)) for x, y in part.exterior.coords)


#: The drawing's key for the drive :func:`strip_drawn_reading` routed over the
#: lot to keep the planted strip, with the building it was routed past; the
#: row stores it as the drive (:func:`shown_drawing`), and the drive's spot is
#: read there too (:func:`drive_spot_missed`).
STRIP_ROUTE_KEY = "strip_route"


def _with_route(s: Screened, lot: QuadfitLot, got: StripDrawn | None, tol: float) -> Screened:
    """``s`` whose drawing carries the route ``got`` measured, where the
    strip's drive was routed (rel21b move read, finding 4: 1N127AC04100's
    colour rests on the routed drive, the row drew the one inside the strip)."""
    if got is None or not got.drive_routed or not got.drive_ring or not s.drawing:
        return s
    plan = s.drawing
    route = {"building": plan.get("building"), "drive": [list(p) for p in got.drive_ring]}
    if plan.get(STRIP_ROUTE_KEY) == route:
        return s
    out = dataclasses.replace(s, drawing={**plan, STRIP_ROUTE_KEY: route})
    # The same plan's reading, kept for the next ask of the new drawing.
    held = (out.drawing, lot, out.rules, out.design, getattr(out, "street_edges", None))
    _STRIP_READ[:] = [(held, (None if out.fit is None else out.fit.angle_deg, tol), got)]
    return out


def shown_drawing(drawing: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """``drawing`` as the row stores it: where the strip's drive was routed
    over the lot past this building (:data:`STRIP_ROUTE_KEY`), that route is
    the drive drawn, not the one the rest of the screen drew. For the row, and
    for :func:`drive_spot_missed`, which reads the drive shown too."""
    if not drawing or STRIP_ROUTE_KEY not in drawing:
        return drawing
    route = drawing[STRIP_ROUTE_KEY] or {}
    out = {k: v for k, v in drawing.items() if k != STRIP_ROUTE_KEY}
    if route.get("drive") and route.get("building") == drawing.get("building"):
        out["drive"] = route["drive"]
    return out


#: Steph's rulings the drawn strip rests on, by place (rulings.yaml).
STRIP_DESIGNED_IN_RULINGS = (
    "2026-12-05-planted-strip-designed-in-unincorporated",
    "2026-12-05-planted-strip-designed-in-hillsboro",
    "2026-12-05-planted-strip-designed-in-tualatin",
    "2026-12-05-planted-strip-designed-in-gladstone",
)
#: The flag :data:`CLOSER_LOOK_DRIVE_STRIP` rides with.
DRIVE_STRIP_FLAG = "PARKING-STRIP-DRIVE"
#: The note a GREEN plan carries where its paving stands inside the planted
#: strip by no more than the fit's half foot (lost-green-fix, 2026-12-17,
#: after the rel20 move read's F1: 24 greens held YELLOW on a miss of half a
#: foot or less, 12 of them printed "short by 0.0 ft"). Steph's rulings.yaml
#: ``2026-09-25-tight-fit-green`` (within 6 in either way is GREEN with a
#: flag) and ``2026-12-14-steps-inch-not-a-failure``; the strip is part of
#: the fit (``2026-12-05-planted-strip-designed-in-*``). That the 6-inch
#: tolerance, ruled for the building's fit, covers the planted strip is a
#: coordinator call (2026-12-17, rulings.yaml
#: ``2026-12-17-tight-fit-covers-planted-strip``), not a ruling of Steph's;
#: Steph can overrule it. Below the yellow line, as FIT-TIGHT is: the colour
#: does not move.
DRIVE_STRIP_TIGHT_FLAG = "PARKING-STRIP-TIGHT"
#: Paving that prints at the strip's width meets it: the figures are printed
#: to a tenth of a foot, and a plan drawn at 5.0 ft off the line meets a 5 ft
#: strip (the same read: "short by 0.0 ft" is no miss).
STRIP_PRINT_FT = 0.05
#: The drawing's key for what the kept plan's paving misses the strip by,
#: inside the half foot (:data:`DRIVE_STRIP_TIGHT_FLAG`): the steps' room
#: reads it, for a landing on that paving shares the same half foot
#: (:func:`flats.ingest.foundation_cap.paved_miss_of`).
STRIP_SHORT_KEY = foundation_cap.STRIP_SHORT_KEY
#: Placements whose drive :func:`strip_drive_placed` routes over the lot to
#: measure (:func:`strip_drawn_reading`, a second or more each), at most,
#: per lot; placements whose paving is drawn exactly are all measured.
STRIP_ROUTED_MAX = 4
#: The lot :func:`strip_drive_placed` last searched (its ground and lines,
#: and the figures the reading takes from the plan), and what each
#: placement's drawn paving read: without its routes, and with them. One
#: lot at a time.
_STRIP_PLACED: list[tuple[tuple[Any, ...], tuple[Any, ...], dict[Any, Any], dict[Any, Any]]] = []
#: The last plan :func:`_strip_read` measured, and its reading.
_STRIP_READ: list[tuple[tuple[Any, ...], tuple[Any, ...], StripDrawn | None]] = []


def _strip_read(s: Screened, lot: QuadfitLot, tol: float) -> StripDrawn | None:
    """:func:`strip_drawn_reading` of ``s``'s kept plan, read once where
    :func:`strip_drive_placed` and :func:`strip_drive_checked` ask it of the
    same drawing on the same lot (the same objects, not merely equal ones)."""
    held = (s.drawing, lot, s.rules, s.design, getattr(s, "street_edges", None))
    figures = (None if s.fit is None else s.fit.angle_deg, tol)
    if _STRIP_READ:
        was, at, got = _STRIP_READ[0]
        if at == figures and len(was) == len(held) and all(a is b for a, b in zip(was, held)):
            return got
    got = strip_drawn_reading(s, lot, s.rules, tol_ft=tol)
    _STRIP_READ[:] = [(held, figures, got)]
    return got


def _fit_misses_ft(s: Screened) -> float:
    """Feet ``s``'s fit already misses by, depth or width, on either
    reading: what else leans on the fit's half foot."""
    return max(
        (0.0, *(
            -float(c.slack)
            for x in (s.screening, s.signed)
            for c in x.checks
            if c.check in ("fit_ft", "fit_across_ft") and c.slack is not None
        )),
    )


def _steps_lean_ft(s: Screened) -> float:
    """Feet a door's steps already stand on ``s``'s paving (court, lane or
    drive to the street) inside their own half foot (the steps' room's
    ``tight`` landings, :data:`flats.ingest.foundation_cap.PAVED`): that
    paving has no more than the rest of the half foot to give the strip on
    its other side. The steps are read before the strip is, so the strip's
    check counts them here; a reading of the steps taken on a drawing that
    already carries the strip's miss counts it the other way round
    (:func:`flats.ingest.foundation_cap.paved_miss_of`)."""
    room = (s.foundation or {}).get("stair_room") or {}
    return max(
        (0.0, *(
            float(h.get("by_ft") or 0.0)
            for h in room.get("tight") or ()
            if h.get("hits") in foundation_cap.PAVED
        )),
    )


def _green_once_bounded(s: Screened) -> bool:
    """Whether ``s`` is GREEN on either reading (its triage or the map's
    colour), or would be on the map once the fact flags :func:`_bounded` may
    lower are lowered: a corner or flag lot's assumed fact is the only thing
    holding it. :func:`_bounded` runs after the plan is placed, so a check
    asked only of a GREEN at the end of the chain has to place for these
    too."""
    if Triage.green in (s.screening.triage, s.signed.triage) or _map_green(s):
        return True
    x = s.signed
    if x.binds:
        return False
    lowered = tuple(dataclasses.replace(f, severity=0) if f.source in _BOUNDABLE else f for f in x.flags)
    return flag_plan.colour(x.binds, lowered, reg=flag_plan.registry()) is flag_plan.Colour.green


def strip_drive_placed(
    s: Screened,
    lot: QuadfitLot,
    fitter: Fitter | None,
    terrain: Any,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
) -> Screened:
    """``s``, or the same plan stood where its court, lane and drive to the
    street keep the planted strip its zone designs in (lost-green-fix,
    2026-12-17, after the rel20 move read's F2: 7 lots RED on the strip where
    the drawn plan stood, with tens to hundreds of other placements keeping
    it; the drive-strip-firsttry hand-off left this open, "revisit if the
    move-reader finds such lots").

    A coordinator call, not a ruling of Steph's (2026-12-17, rulings.yaml
    ``2026-12-17-judged-at-a-legal-position``; Steph may overrule): the
    screen asks whether the
    fixed building CAN be placed legally on the lot, so any legal position
    counts, and moving the building to keep the strip is as legitimate as
    the moves the fire route, the flatter spot and the drive's gap already
    make.

    Asked where :func:`strip_drive_checked` would read the drawn plan RED:
    a GREEN (either reading, on its triage or the map's colour, or one only
    its boundable fact flags hold: :func:`_green_once_bounded`) whose paving
    stands inside the strip by more than the fit's tolerance. Every
    placement the fit lists is then tried
    (:func:`flats.ingest.wall_openings.stood_elsewhere`: each angle the
    flatter-spot search lists, the lane on either flank, nearest the street
    first; a plan with no lane drawn is not moved), and the first whose
    DRAWN paving keeps the whole strip (:func:`strip_drawn_reading`, as
    printed: first the placements whose drive runs straight to the street,
    drawn exactly, then up to :data:`STRIP_ROUTED_MAX` a lot whose drive is
    routed over it) -- else the first of those that keeps it within the
    tolerance -- and that keeps every other check, through the whole chain
    again and no worse than ``s`` in anything, replaces it. The drawing kept
    is the one measured, and the one the row shows. Colours nothing:
    :func:`strip_drive_checked`, at the end of the chain, measures whatever
    plan stands then, so a plan no placement rescues is RED as before."""
    if fitter is None or s.facts is None or s.fit is None or not _STRIP_PLACING.get():
        return s
    if s.rules.get("parking_lot_line_buffer_binds") is not True or lot_line_buffer_ft(s.rules) <= 0:
        return s
    if not _green_once_bounded(s):
        return s
    plan = s.drawing
    if not plan or not plan.get("fits"):
        return s
    tol = policy.tolerance_for("fit_ft", getattr(s.lot, "layer_id", None))
    got = _strip_read(s, lot, tol)
    if got is None or got.short_ft <= tol + 1e-6:
        return s
    from flats.ingest.wall_openings import stood_elsewhere

    def elsewhere(keep: Callable[[Screened, dict[str, Any]], bool]) -> Screened | None:
        return stood_elsewhere(
            s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )

    def stood(at: Screened, drawn: dict[str, Any]) -> Screened:
        # As the plan kept there will be measured at the end of the chain:
        # on ``s``'s own fit (the shared search keeps it), drawn there.
        return dataclasses.replace(at, fit=s.fit, drawing=drawn)

    # Each placement is measured once, whichever pass asks and whichever of
    # the lot's plans asks it (:data:`_STRIP_PLACED`): the reading is of the
    # drawn paving against the lot's lines and the zone's strip, nothing else.
    # The lot's own ground and lines (the same objects), and every figure
    # the reading takes from the plan's rules, design and fit.
    held = (lot.lot_geom, lot.edges, getattr(s, "street_edges", None), lot.access)
    figures = (
        tol, lot_line_buffer_ft(s.rules), strip_reaches_lane(s.rules), s.fit.angle_deg, s.design.parking.parks,
        drive_width(s.rules, s.design.parking.lane_width_ft),
    )
    if not (
        _STRIP_PLACED
        and _STRIP_PLACED[0][1] == figures
        and all(a is b for a, b in zip(_STRIP_PLACED[0][0], held))
    ):
        _STRIP_PLACED[:] = [(held, figures, {}, {})]
    quicks: dict[Any, StripDrawn | None] = _STRIP_PLACED[0][2]
    wholes: dict[Any, float | None] = _STRIP_PLACED[0][3]

    def key_of(drawn: dict[str, Any]) -> tuple[str, ...]:
        return tuple(json.dumps(drawn.get(k)) for k in ("building", "court", "lane", "drive"))

    def quick(at: Screened, drawn: dict[str, Any]) -> StripDrawn | None:
        key = key_of(drawn)
        if key not in quicks:
            quicks[key] = strip_drawn_reading(stood(at, drawn), lot, at.rules, tol_ft=tol, routes=False)
        return quicks[key]

    # First the placements whose court, lane and drive are drawn exactly and
    # keep the strip: every one the fit lists is asked, for nothing is routed.
    def exact(at: Screened, drawn: dict[str, Any]) -> bool:
        there = quick(at, drawn)
        return there is not None and there.short_ft < STRIP_PRINT_FT

    moved = elsewhere(exact)
    if moved is not None:
        return dataclasses.replace(moved, strip_moved=True)

    # Then the ones whose drive has to be routed over the lot (the exact run
    # stands inside the strip, or there is none); a court or lane inside the
    # strip is refused before any route is sought.
    def short_at(at: Screened, drawn: dict[str, Any]) -> float | None:
        key = key_of(drawn)
        if key in wholes:
            return wholes[key]
        there = quick(at, drawn)
        paved = [v for v in (() if there is None else (there.court_ft, there.lane_ft)) if v is not None]
        if there is None or (paved and there.strip_ft - min(paved) > tol + 1e-6):
            return None
        if len(wholes) >= STRIP_ROUTED_MAX:
            return None
        whole = strip_drawn_reading(stood(at, drawn), lot, at.rules, tol_ft=tol)
        wholes[key] = None if whole is None else whole.short_ft
        return wholes[key]

    for most in (STRIP_PRINT_FT, tol + 1e-6):
        if not any(v is not None and v < most for v in wholes.values()) and len(wholes) >= STRIP_ROUTED_MAX:
            # Every routed reading the lot is allowed has been taken and none
            # keeps the strip this closely: nothing left to ask.
            continue

        def keep(at: Screened, drawn: dict[str, Any], most: float = most) -> bool:
            there = short_at(at, drawn)
            return there is not None and there < most

        moved = elsewhere(keep)
        if moved is not None:
            return dataclasses.replace(moved, strip_moved=True)
    return s


def strip_drive_checked(s: Screened, lot: QuadfitLot, policy: SlackPolicy | None = None) -> Screened:
    """``s`` measured against the planted strip its zone designs into the
    plan (``parking_lot_line_buffer_binds``; Steph 2026-12-05, rulings.yaml
    ``2026-12-05-planted-strip-designed-in-*``: "where the strip stops the
    plan fitting, the rule fails"), on the plan as kept, whether its first
    try passed or not (drive-strip-firsttry, 2026-12-12; fg6 round 6 lot 27,
    1S201CD07900: a first-try GREEN whose only drive passes the building in
    15.9 ft, 12 ft of drive and a 5 ft strip short by 1.1 ft, was never
    measured against the strip, because :func:`strip_drawn_clear` ran only on
    the reading :func:`strip_waived` asks of a plan that missed).

    The kept plan's court, lane and drive to the street
    (:func:`strip_drawn_reading`):

    * all clear of the strip as printed (:data:`STRIP_PRINT_FT`), ``s``
      unchanged;
    * short by no more than the fit's tolerance (``policy``'s ``fit_ft``:
      the plan is drawn on the fit's raster), ``s`` keeps its colour and
      carries the note :data:`DRIVE_STRIP_TIGHT_FLAG` (Steph, rulings.yaml
      ``2026-09-25-tight-fit-green``: within half a foot either way is GREEN
      with a flag; lost-green-fix 2026-12-17) -- unless the fit itself
      already misses by part of that half foot, or a door's steps already
      stand on that paving inside theirs (:func:`_steps_lean_ft`), and
      together they pass it
      (coordinator 2026-12-15, ``2026-12-15-steps-and-fit-share-the-half-
      foot``, read the same way here): then YELLOW with
      :data:`CLOSER_LOOK_DRIVE_STRIP`, as before;
    * not measurable (the lot's lines not held, no court drawn), YELLOW with
      :data:`CLOSER_LOOK_DRIVE_STRIP`;
    * short by more, the bind :data:`DRIVE_STRIP_CHECK` and RED
      (:func:`strip_drive_placed` has by then tried the fit's other
      placements).

    The bind is one the strip can move (:data:`STRIP_MOVES`), so
    :func:`strip_waived` and :func:`stalls_assigned`, called after this,
    still try their readings.

    Asked only of a GREEN on either reading: on its triage, or on the map's
    colour (:func:`_map_green`; lost-green-fix 2026-12-17: a lot whose only
    reason rides a flag this lot clears at its worst reading -- a corner or a
    flag lot's assumed fact, severity 0 -- shows GREEN on the map with a
    triage that is not green, and was never measured: a 20 ft neck with 12 ft
    of drive and 4 ft a side stood GREEN). A plan whose own rules state no
    strip (the waived readings) is not asked: :func:`strip_drawn_clear`
    measured those. Never moves a lot toward GREEN."""
    if s.rules.get("parking_lot_line_buffer_binds") is not True:
        return s
    strip = lot_line_buffer_ft(s.rules)
    if strip <= 0:
        return s
    if not _shown_green(s):
        return s
    plan = s.drawing
    if not plan or not plan.get("fits"):
        return s
    layer = getattr(s.lot, "layer_id", None)
    tol = 0.0 if policy is None else policy.tolerance_for("fit_ft", layer)
    got = _strip_read(s, lot, tol)
    s = _with_route(s, lot, got, tol)
    plan = s.drawing
    if got is not None and got.short_ft < STRIP_PRINT_FT:
        return s
    ruled = ", ".join(STRIP_DESIGNED_IN_RULINGS)
    fit_miss, steps_lean = (0.0, 0.0) if got is None else (_fit_misses_ft(s), _steps_lean_ft(s))
    shared = fit_miss + steps_lean
    if got is not None and got.short_ft + shared <= tol + 1e-6:
        # Inside the half foot, with nothing else leaning on it: a note, the
        # colour unmoved. The miss rides on the drawing for the steps' room.
        note = flag_plan.Flag(
            DRIVE_STRIP_TIGHT_FLAG,
            flag_plan.LOT,
            DRIVE_STRIP_TIGHT,
            source=(
                f"{got.words()}: short by {got.short_ft:.1f} ft, inside the fit's {tol:g} ft tolerance "
                "(coordinator call, rulings.yaml 2026-12-17-tight-fit-covers-planted-strip, on Steph's "
                f"2026-09-25-tight-fit-green and 2026-12-14-steps-inch-not-a-failure; {ruled})"
            ),
        )

        def noted(x: Screening) -> Screening:
            if any(f.code == note.code for f in x.flags):
                return x
            return dataclasses.replace(x, flags=(*x.flags, note))

        return dataclasses.replace(
            s,
            screening=noted(s.screening),
            signed=noted(s.signed),
            drawing={**plan, STRIP_SHORT_KEY: round(got.short_ft, 2)},
        )
    if got is None or got.short_ft <= tol + 1e-6:
        said = (
            "the planted strip the plan draws in could not be measured against the drawn plan "
            "(the lot's lines or the court are not held)"
            if got is None
            else (
                f"{got.words()}: short by {got.short_ft:.1f} ft, and the fit already misses by {fit_miss:.1f} ft "
                f"and the steps already stand {steps_lean:.1f} ft on that paving: "
                f"together past the fit's {tol:g} ft tolerance, which they share "
                "(coordinator 2026-12-15, rulings.yaml 2026-12-15-steps-and-fit-share-the-half-foot); a survey decides"
            )
        ) + f" (Steph, rulings.yaml {ruled})"
        flag = flag_plan.Flag(DRIVE_STRIP_FLAG, flag_plan.LOT, CLOSER_LOOK_DRIVE_STRIP, source=said)

        def ask(x: Screening) -> Screening:
            reasons = x.reasons if CLOSER_LOOK_DRIVE_STRIP in x.reasons else (*x.reasons, CLOSER_LOOK_DRIVE_STRIP)
            triage = Triage.yellow if x.triage is Triage.green else x.triage
            flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
            return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

        return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))
    least = round(got.least_ft, 1)
    bind = flag_plan.Bind(
        DRIVE_STRIP_CHECK,
        least,
        strip,
        round(least - strip, 1),
        source=(
            f"{got.words()}: no drive, court and lane as placed keep it, short by {got.short_ft:.1f} ft; "
            f"where the strip stops the plan fitting, the rule fails (Steph, rulings.yaml {ruled})"
        ),
    )

    def red(x: Screening) -> Screening:
        if any(b.check == DRIVE_STRIP_CHECK for b in x.binds):
            return x
        reasons = x.reasons if DRIVE_STRIP_CHECK in x.reasons else (*x.reasons, DRIVE_STRIP_CHECK)
        return dataclasses.replace(x, triage=Triage.red, binds=(*x.binds, bind), reasons=reasons)

    return dataclasses.replace(s, screening=red(s.screening), signed=red(s.signed))


def _proven_drive(s: Screened, plan: dict[str, Any]) -> tuple[Any, float]:
    """The plan's proven side-street drive outside its court, and its width."""
    from flats.score.paper import drive_width

    ring, court = _ring_poly(plan["drive"]), _ring_poly(plan.get("court"))
    return (
        ring if court is None else ring.difference(court),
        float(drive_width(s.rules, s.design.parking.lane_width_ft)),
    )


def steps_drive_of(s: Screened, lot: QuadfitLot) -> Callable[[Any], Any] | None:
    """For :func:`flats.ingest.foundation_cap.stair_room_of`: given the
    precast steps at the doors (one shape), the drive the plan must pave to
    the street outside its parking, as one shape and its width
    (drive-strip-firsttry, 2026-12-12; fg6 round 6 latent L1, 1S3E06BA
    -05000: the drive routed past the door face was kept clear of the
    building but never of the steps).

    The drive the screen draws (:func:`_front_drives`) where it misses the
    steps (and, where a planted strip is designed in, keeps the strip:
    :func:`strip_drawn_reading`'s measure); else a route over the lot held
    off both (:func:`flats.fit.front_drive.routed`, the steps grown a foot
    for the raster). Where none misses them, the drive that keeps the strip
    (the one the strip check passed), else the screen's: the steps land on
    it, and the stair-room pass reads that. None where no drive is drawn.

    Where the drawing shows a route of its own (:data:`STRIP_ROUTE_KEY`, held
    off the planted strip and the building, never the steps) and that route
    runs over the steps while the drive answered here misses them, the
    answer's third part is the ring to show instead
    (:func:`_steps_route_shown`; FOLLOWUPS 319: ten GREENs drew the drive over
    an end home's steps that another drive passes clear of)."""
    plan = s.drawing
    if not plan or not plan.get("fits"):
        return None
    if not plan.get("lane") and _ring_poly(plan.get("drive")) is not None:
        # A corner's drive proven off the side street and drawn
        # (:mod:`flats.ingest.side_drive`): the drive, with no other sought.
        return lambda avoid: _proven_drive(s, plan)

    def drive(avoid: Any) -> Any:
        import shapely

        from flats.fit.front_drive import DRIVE_FT, _poly, _width, routed

        drives = _front_drives(s, lot, plan)
        if not drives:
            return None
        parking = [g for g in (_ring_poly(plan.get("court")), _ring_poly(plan.get("lane"))) if g is not None]
        paved = shapely.union_all(parking) if parking else None
        building = _poly(plan.get("building"))
        how = _drive_lines(s, lot)
        wide = (_width(_poly(plan.get("lane")), building) if building is not None else None) or (
            how["width_ft"] or DRIVE_FT
        )
        strip = (
            lot_line_buffer_ft(s.rules)
            if s.rules.get("parking_lot_line_buffer_binds") is True and strip_reaches_lane(s.rules)
            else 0.0
        )
        _, sides = _strip_lines(s, lot) if strip > 0 else ([], [])

        def outside(shapes: Sequence[Any]) -> Any:
            got = shapely.union_all(list(shapes))
            return got.difference(paved) if paved is not None else got

        def kept(shapes: Sequence[Any]) -> bool:
            return strip <= 0 or _least_ft(shapes, sides) + 1e-6 >= strip

        def misses(shapes: Sequence[Any]) -> bool:
            return outside(shapes).intersection(avoid).area <= 1e-3

        def shown(shape: Any) -> tuple[Any, ...]:
            route = plan.get(STRIP_ROUTE_KEY) or {}
            ring = _ring_poly(route.get("drive")) if route.get("building") == plan.get("building") else None
            return () if ring is None or misses((ring,)) else (_ring_of_shape(shape),)

        if kept(drives) and misses(drives):
            return outside(drives), wide, *shown(drives[0])
        clear = routed(plan, lot.lot_geom, keep_ft=strip, avoid=avoid.buffer(1.0), **how)
        if clear is not None and kept((clear,)) and misses((clear,)):
            return outside((clear,)), wide, *shown(clear)
        if kept(drives):
            return outside(drives), wide
        if strip > 0:
            for keep in (strip, strip + 1.0):
                alone = routed(plan, lot.lot_geom, keep_ft=keep, **how)
                if alone is not None and kept((alone,)):
                    return outside((alone,)), wide
        return outside(drives), wide

    return drive


#: The standards a layout of stalls each beside its own unit and assigned to
#: it does not owe where the zone states ``parking_assigned_stalls_exempt``
#: (Hillsboro 12.50.360.A.2): the planted perimeter strip and the planting
#: islands at the row's ends.
ASSIGNED_WAIVES: tuple[str, ...] = (STRIP_FIELD, "parking_row_end_island_ft")


def stalls_assigned(
    s: Screened,
    lot: QuadfitLot,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
    bound: bool,
    terrain: Any = None,
) -> Screened:
    """``s``, or the same design screened as four stalls each beside its own
    unit and assigned to it, where the zone states that such parking owes
    only the stall dimensions (``parking_assigned_stalls_exempt``: Hillsboro
    12.50.360.A.2, ``12.50/12.50.360.txt#L9``; Steph 2026-12-06, rulings.yaml
    ``2026-12-06-hillsboro-assigned-stalls``: "Yes, try assigned stalls").

    The drawn-strip court (:func:`strip_waived`'s designed-in answer) is the
    first option and stands wherever it is GREEN on the map (the signed
    reading's colour, the one a lot's row carries). Where it misses
    only on what the strip and the row's planting islands could move
    (:data:`STRIP_MOVES`, at any shortfall), the design is screened again
    the whole way on rules without
    either (:data:`ASSIGNED_WAIVES`), and that answer is kept only where it
    binds nothing AND its drawn plan really places every stall beside its
    own unit (:func:`flats.geom.assigned_stalls.stalls_adjacent`: within the
    unit's stretch of wall, across no more than the walk -- a coordinator
    call, the code states no distance). The kept answer carries
    PARKING-STALLS-ASSIGNED, a note below the yellow line. Anything else
    keeps the strip's answer: never a pass the drawing does not show.

    Where the first option binds nothing and is still not GREEN -- held
    YELLOW on something its own drawing raises -- the assigned plan is tried
    as well and kept only where it is GREEN (:func:`_assigned_beats`; Steph
    2026-11-03, rulings.yaml ``2026-11-03-green-plan-beats-yellow-preferred``:
    a yellow preferred plan never hides a fully passing one; coordinator
    2026-12-17, rel20 lost-green U3: 1S203BD03100 and 1S205CB03000 stood
    GREEN on assigned stalls until the strip plan stopped binding and was
    merely YELLOW on its drawn entrance, and the GREEN plan was never asked).
    A YELLOW assigned plan does not replace a YELLOW first option.
    """
    if s.rules.get("parking_assigned_stalls_exempt") is not True or not _STRIP_ALTERNATES.get():
        return s
    binds = s.signed.binds
    if lot.facts.strip_waived or lot.facts.strip_drawn or lot.facts.stalls_assigned:
        return s
    if not binds and s.signed.colour is flag_plan.Colour.green:
        return s
    strip = lot_line_buffer_ft(s.rules)
    island = _number(s.rules, "parking_row_end_island_ft") or 0.0
    if strip <= 0 and island <= 0:
        return s
    # No shortfall cap (unlike :data:`STRIP_REACH`): the miss reported can be
    # another orientation's, far larger than the near plan's the strip held
    # (lane rulings-1205-strip, 2026-12-06: 1N231DB03100 reports end-on
    # short 40.5 ft where across it missed by the strip), and a cap there is
    # a wrong red.
    moves = _strip_moves(s)
    if any(b.check not in moves for b in binds):
        return s
    assigned = dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, stalls_assigned=True))
    waived = _Waived(rules, ASSIGNED_WAIVES)
    (alt,) = _screen_lot_once(
        assigned, [s.design], rules=waived,  # type: ignore[arg-type]
        policy=policy, relief=relief, step_deg=step_deg, roads=roads, bound=bound,
        terrain=terrain,
    )
    if alt.signed.binds or not assigned_adjacent(alt):
        return s
    if not binds and not _assigned_beats(alt, s):
        return s
    return alt


def _assigned_beats(alt: Screened, first: Screened) -> bool:
    """Whether the assigned-stalls plan ``alt`` is kept over a first option
    that binds nothing and is not GREEN: ``alt`` binds nothing on either
    reading, is GREEN on the map (its signed reading's colour, the one the
    lot's row carries), and neither reading is a worse colour than
    ``first``'s. A YELLOW for a YELLOW is not a better answer, and the first
    option is the code's ordinary plan."""
    if alt.screening.binds or alt.signed.binds or alt.signed.colour is not flag_plan.Colour.green:
        return False
    return all(
        foundation_cap._rank(a) <= foundation_cap._rank(b)
        for a, b in ((alt.signed, first.signed), (alt.screening, first.screening))
    )


def assigned_adjacent(s: Screened) -> bool:
    """Whether ``s``'s drawn plan parks every stall beside its own unit
    (:func:`flats.geom.assigned_stalls.stalls_adjacent`), at the stall, walk
    and aisle figures the court was charged at.

    The aisle is the code's (else the design's) without the turning room a
    packed row's end stalls need (:attr:`flats.score.paper.Across.fix`):
    spread one to a unit's stretch, every stall has open paving beside it
    (a 20 ft stretch less a 9 ft stall). The drawn court keeps whatever fix
    the fit took; the band is only asked to stand on ground the drawing
    holds. Where the stair-room pass keeps room for the steps
    (:meth:`flats.designs.model.Design.reserving` raises the walk to it), the
    walk may be as deep as those steps run out: the unit's own steps stand
    between it and its stall, no building does. Never for two facing rows
    (FOLLOWUPS 282): the near row stands between the far row and the
    units, so the band is not asked of them -- a no, never a pass on a guess."""
    design = s.design
    parking = design.parking
    if parking.rows != 1:
        return False
    across = court_across(design, s.rules)
    gap = parking.building_gap_ft
    if (stated := _number(s.rules, "parking_building_buffer_ft")) is not None:
        gap = max(gap, stated)
    depth = parking.stall_depth_ft
    if (stated := _number(s.rules, "parking_stall_depth_ft")) is not None:
        depth = max(depth, stated)
    aisle = parking.aisle_ft
    if (stated := _number(s.rules, "parking_aisle_two_way_ft")) is not None:
        aisle = stated
    return assigned_stalls.stalls_adjacent(
        s.drawing,
        units=design.units,
        stalls=across.stalls,
        stall_ft=across.stall_ft,
        stall_depth_ft=depth,
        aisle_ft=aisle,
        gap_ft=gap,
        steps_ft=design.stairs.court_ft if design.stairs is not None else 0.0,
    )


class _Raised:
    """``rules`` with the named setbacks raised to the stricter figures in
    ``yards`` wherever a resolution holds less, for
    :func:`single_house_checked`'s second screen: every resolution the
    screen asks for on the way -- the yards, the worst-bound readings, the
    slope's re-screen -- comes back with them."""

    def __init__(self, rules: RuleSet, yards: Mapping[str, float]) -> None:
        self._rules = rules
        self._yards = dict(yards)

    def resolve(self, *args: Any, **kwargs: Any) -> ZoneResolution:
        got = self._rules.resolve(*args, **kwargs)
        values = dict(got.values)
        changed = False
        for yard, doubt in self._yards.items():
            r = values.get(yard)
            if r is None:
                continue
            held = r.value if isinstance(r.value, (int, float)) and not isinstance(r.value, bool) else 0.0
            if doubt > float(held):
                values[yard] = dataclasses.replace(r, value=doubt)
                changed = True
        return dataclasses.replace(got, values=values) if changed else got

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def single_house_checked(
    s: Screened,
    lot: QuadfitLot,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
    bound: bool,
    terrain: Any = None,
) -> Screened:
    """``s`` held YELLOW where it is GREEN at the encoded setbacks and not at
    the stricter single-house figures the code may also owe (Steph
    2026-11-30, rulings.yaml
    ``2026-11-30-troutdale-single-house-setbacks-yellow``, the 2026-11-05
    Troutdale parking precedent).

    Troutdale TDC 8.120.B.1.a.ii holds a quadplex to "All other clear and
    objective development standards that apply to detached single-family
    dwellings in the same zone (including ... minimum and maximum setbacks
    ...)", and the single-house table (3.130.A) prints a deeper front and
    rear yard than the quadplex table (3.130.B) the screen reads. Where the
    resolution carries a doubt figure above the yard it holds
    (:func:`flats.score.screen.setback_doubts`), the design is screened
    again the whole way with those yards raised (:class:`_Raised`); a
    second screen that is not GREEN, or that could not be fitted on FLATS'
    own envelope, holds the lot YELLOW with SINGLE-HOUSE-SETBACKS -- never
    RED and never moved toward GREEN. A lot not GREEN is not read again; a
    configuration the doubt does not reach (the townhouse plat, 8.130.B.1.b)
    resolves no doubt and is not read again either. Troutdale MDR (TC)'s
    single-house frontage (20 ft against the quadplex 16, 3.130.A/B) rides
    the same second screen (coordinator 2026-11-30)."""
    if flag_plan.Colour.green not in (s.screening.colour, s.signed.colour):
        return s
    yards = setback_doubts(s.rules)
    if not yards:
        return s
    (alt,) = _screen_lot_once(
        lot, [s.design], rules=_Raised(rules, yards),  # type: ignore[arg-type]
        policy=policy, relief=relief, step_deg=step_deg, roads=roads, bound=bound,
        terrain=terrain,
    )
    measured = alt.envelope is not None and alt.envelope.source == "flats"
    if (
        measured
        and alt.screening.colour is flag_plan.Colour.green
        and alt.signed.colour is flag_plan.Colour.green
    ):
        return s
    return _single_house_held(s, alt)


def _single_house_held(s: Screened, alt: Screened) -> Screened:
    """``s`` held YELLOW for ``alt``, the design on the single-house yards
    (:func:`single_house_checked`)."""
    yards = setback_doubts(s.rules)
    measured = alt.envelope is not None and alt.envelope.source == "flats"
    named = {"setback_front_ft": "front", "setback_rear_ft": "rear", "min_frontage_ft": "frontage"}
    raised = ", ".join(f"{named.get(k, k)} {v:g} ft" for k, v in sorted(yards.items()))
    where = (
        f"the plan is {alt.signed.colour.value.upper()} with the single-house yards ({raised})"
        if measured
        else f"the single-house yards ({raised}) could not be fitted on the lot's own envelope"
    )
    flag = flag_plan.Flag(
        SINGLE_HOUSE_SETBACKS,
        flag_plan.LOT,
        CLOSER_LOOK_SINGLE_HOUSE_SETBACKS,
        source=f"TDC 8.120.B.1.a.ii, 3.130.A: {where}",
    )

    def ask(x: Screening) -> Screening:
        reasons = (
            x.reasons
            if CLOSER_LOOK_SINGLE_HOUSE_SETBACKS in x.reasons
            else (*x.reasons, CLOSER_LOOK_SINGLE_HOUSE_SETBACKS)
        )
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags
        if not any(f.code == flag.code for f in flags):
            flags = (*flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


class _StatedSideYard:
    """``rules`` with the drive's and the parking's reach into a side yard cut
    to what the code states (:func:`flats.score.paper.side_yard_stated_mode`),
    for :mod:`flats.ingest.each_reading`'s second screen: every resolution the
    screen asks for on the way comes back with it."""

    def __init__(self, rules: RuleSet) -> None:
        self._rules = rules

    def resolve(self, *args: Any, **kwargs: Any) -> ZoneResolution:
        got = self._rules.resolve(*args, **kwargs)
        mode = side_yard_stated_mode(got)
        return got if side_yard_mode(got) == mode else screen_mod._with_side_yard_mode(got, mode)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def _in_silent_side_yard(s: Screened) -> bool:
    """Whether the plan ``s`` shows may stand its drive or its parking in a
    side yard past what the code states: True unless the code states all it
    was let use, or the lane, the court and every way the drive could run out
    to the street (:func:`_run_out`) are drawn the whole side setback off each
    side line. Such a plan passed every check where it stands and owes the
    side yard nothing. Anything not drawn or not stated is asked."""
    from shapely.geometry import LineString

    stated = side_yard_stated_mode(s.rules)
    if side_yard_mode(s.rules) == stated:
        return False
    plan, edges = s.drawing or {}, s.lot.edges
    side = _number(s.rules, "setback_side_ft")
    court = _ring_poly(plan.get("court"))
    if not plan.get("fits") or court is None or edges is None or side is None:
        return True
    if s.rules.get("setback_side_total_ft") is not None:
        return True  # which of the two yards is the wide one is not drawn
    parts = [court]
    if stated == "none":
        lane, runs = _ring_poly(plan.get("lane")), _run_out(s, plan, route=True)
        if not runs:
            return True
        parts += [*runs, *([lane] if lane is not None else [])]
    lines = [LineString(((e.x1, e.y1), (e.x2, e.y2))) for e in edges.edges if e.cls is EdgeClass.side]
    return any(p.distance(line) + DRIVEWAY_GAP_TOL_FT < side for p in parts for line in lines)


def _side_yard_held(s: Screened, alt: Screened) -> Screened:
    """``s`` held YELLOW: ``alt``, the design kept out of the side yard its
    code is silent on, finds no plan that passes (Steph 2026-11-05, rulings.yaml
    ``2026-11-05-side-yard-parking-silent-codes``; FOLLOWUPS 362)."""
    missed = sorted({b.check for b in alt.signed.binds}) or sorted(
        {f.code for f in alt.signed.flags if flag_plan.severity_of(f) >= flag_plan.colour_rules().yellow_at_severity}
    )
    where = f"kept out of the side yard the plan is {alt.signed.colour.value.upper()}: {', '.join(missed)}"
    (flag,) = screen_mod._flagged(
        s.rules, s.design, [("SIDE-YARD-PARKING-SILENT", SIDE_YARD_PARKING_SILENT, {"source": where})]
    )

    def ask(x: Screening) -> Screening:
        reasons = x.reasons if SIDE_YARD_PARKING_SILENT in x.reasons else (*x.reasons, SIDE_YARD_PARKING_SILENT)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


#: Angles :func:`front_max_checked` draws the building at, the fit's own
#: first, then nearest square to a street (:func:`flats.ingest.flatter.
#: _angles`), and the windows within the maximum it puts through the screen
#: at each. A placement missed between them leaves a red or a question
#: standing, never a false green.
FRONT_MAX_ANGLES = 4
FRONT_MAX_TRIES = 24
#: Places at the owed street whose doors' steps are read, at most, per street
#: (:func:`front_max_placed`).
FRONT_MAX_PLACES = 40
#: The biggest lot :func:`front_max_placed` searches, acres. On 25 lots past
#: it the search took a half hour each and turned none GREEN; there the miss is
#: left as it was, a question where nothing proves it.
FRONT_MAX_PLACED_ACRES = 2.0


def _facade_far(building: Any, lines: Any) -> float:
    """How far from ``lines`` the far end of the building's wall facing
    them stands: the wall whose middle is nearest them, at its farther
    corner. A wall square to the street stands at one distance."""
    from shapely.geometry import Point

    pts = list(building.exterior.coords)[:-1]
    best: tuple[float, float] | None = None
    for i, a in enumerate(pts):
        c = pts[(i + 1) % len(pts)]
        mid = Point((a[0] + c[0]) / 2, (a[1] + c[1]) / 2).distance(lines)
        far = max(Point(a).distance(lines), Point(c).distance(lines))
        if best is None or mid < best[0]:
            best = (mid, far)
    return 0.0 if best is None else best[1]


def front_max_streets(
    s: Screened,
) -> tuple[tuple[bool, float, float, float], ...] | None:
    """The drawn building's distance from each of the lot's streets
    (:attr:`LotFacts.front_max_streets`, FOLLOWUPS 147), or None where no
    fitting building is drawn or the lot has no street line.

    Measured from the street line less the right-of-way strip the envelope
    gave up there (:func:`dedicated`): the yards were cut from the line the
    lot keeps once the strip is given, so the maximum is measured from it
    too. Only an envelope FLATS cut gave a strip up; on quadfit's own the
    line is the lot's. A sidewalk easement the lot may carry
    (:attr:`QuadfitLot.sidewalk_easement_ft`) is the lenient reading's
    alone: nothing says the maximum is measured from it."""
    from shapely.geometry import LineString, MultiLineString, Polygon

    drawing = s.drawing or {}
    ring = drawing.get("building")
    lot = s.lot
    edges = _front_max_edges(s)
    if not (drawing.get("fits") and ring and len(ring) >= 4) or edges is None:
        return None
    edges = _named_front_edges(s, edges)
    cut = s.envelope is not None and s.envelope.source == "flats"
    if cut:
        edges = dedicated(edges, s.rules, lot.zone)
    chains = _front_max_chains(edges)
    if not chains:
        return None
    building = Polygon(ring)
    slack = float(lot.sidewalk_easement_ft or 0.0)
    named_lot = any(e.street_name is not None for chain in chains for e in chain)
    # Quadfit's envelope kept a front yard the code exempts (Washington County
    # TO:R24-40, TO:R40-80, note E's "None"): the building stands behind a line
    # the code does not draw, so where it stands past the maximum says nothing
    # about whether it could stand within it.
    yard_unasked = (
        s.envelope is not None and not cut and "setback_front_ft" in s.rules.exempted
    )

    def strip(e: Edge) -> float:
        return e.dedication_ft if cut else 0.0

    out = []
    for chain in chains:
        near = min(
            building.distance(LineString([(e.x1, e.y1), (e.x2, e.y2)])) - strip(e) for e in chain
        )
        lines = MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in chain])
        far = _facade_far(building, lines) - min(strip(e) for e in chain)
        front = any(e.cls is EdgeClass.front for e in chain)
        far = max(far, near)
        # A stub of a street, or a line within reach of one on a lot whose
        # other streets read a name and this no centreline runs beside: a miss
        # on it is a question, never a failure.
        stub = len(chains) > 1 and sum(e.length_ft for e in chain) < FRONT_MAX_STUB_FT
        unread = named_lot and all(e.street_name is None for e in chain)
        question = stub or unread or yard_unasked
        out.append((front, round(near, 2), round(far, 2), round(max(far, slack) if question else slack, 2)))
    return tuple(out)


#: A lot line this short, off a street's direction, at the end where the street
#: meets another, is the corner's chord and not a stretch of the street.
#: Shorter than this with no name read, it is passed over by the name test too.
FRONT_MAX_LEG_FT = 30.0
#: Two long legs of unread name turning this far apart are taken as two streets:
#: unread is the conservative answer, and only the name makes a bend of a turn.
FRONT_MAX_TURN_DEG = 30.0
#: A street the lot touches for less than this holds the lot out of GREEN where
#: the building misses it, and never fails it: too little to say the code would
#: hold a building to it, too much to ignore (:func:`front_max_streets`).
FRONT_MAX_STUB_FT = 15.0


def _ft(ring: Sequence[Edge], lines: Sequence[int]) -> float:
    return sum(ring[i].length_ft for i in lines)


def _named_stretches(ring: Sequence[Edge], run: list[int]) -> tuple[list[list[int]], bool]:
    """One run of street lines cut where the street's name changes, and
    whether two named streets met in it.

    One name on an unbroken run is one street, however it bends (Steph
    2026-10-09). A line with no name read decides nothing when short: it joins
    the street on both its sides, or, between two different streets, is the
    corner's chord and belongs to neither, so neither street's nearest point is
    read off it. A long leg with no name read is told by its turn from the leg
    before (:data:`FRONT_MAX_TURN_DEG`)."""
    stretches: list[list[int]] = []
    last: Edge | None = None
    name: str | None = None
    waiting: list[int] = []
    met = False
    for i in run:
        e = ring[i]
        if e.street_name is None and e.length_ft < FRONT_MAX_LEG_FT:
            waiting.append(i)
            continue
        if last is None:
            # Unread line ahead of the first named street, long enough to be
            # a stub of another, is measured on its own: its miss is a question.
            if waiting and e.street_name is not None and _ft(ring, waiting) >= FRONT_MAX_STUB_FT:
                stretches.append(waiting)
                stretches.append([i])
            else:
                stretches.append([*waiting, i])
            name = e.street_name
        else:
            both = e.street_name is not None and name is not None
            same = (
                e.street_name == name
                if both
                else bearing_delta(e.bearing_deg, last.bearing_deg) < FRONT_MAX_TURN_DEG
            )
            if same:
                stretches[-1].extend([*waiting, i])
                name = name or e.street_name
            else:
                stretches.append([i])
                met = met or both
                name = e.street_name
        waiting = []
        last = e
    if last is None:
        return [list(run)], False
    if waiting and name is not None and _ft(ring, waiting) >= FRONT_MAX_STUB_FT:
        stretches.append(waiting)
    else:
        stretches[-1].extend(waiting)
    if len(stretches) > 1 and len(run) == len(ring):
        # A run round the whole lot closes on itself.
        first, end = ring[stretches[0][0]], ring[stretches[-1][-1]]
        if first.street_name is not None and first.street_name == end.street_name:
            stretches[0] = stretches.pop() + stretches[0]
    return stretches, met


def _without_chords(ring: Sequence[Edge], pieces: list[list[int]]) -> list[list[int]]:
    """Each street of one run less the corner chords at its ends: where it
    meets the next street, a short line off its direction is the turn between
    them, and a street's nearest point read off it understates the reach."""

    def trimmed(piece: list[int], start: bool, end: bool) -> list[int]:
        main = max((ring[i] for i in piece), key=lambda e: e.length_ft).bearing_deg

        def chord(i: int) -> bool:
            e = ring[i]
            return e.length_ft < FRONT_MAX_LEG_FT and bearing_delta(e.bearing_deg, main) > BEARING_CLUSTER_TOL_DEG

        kept = list(piece)
        while start and len(kept) > 1 and chord(kept[0]):
            kept.pop(0)
        while end and len(kept) > 1 and chord(kept[-1]):
            kept.pop()
        return kept

    return [trimmed(p, j > 0, j < len(pieces) - 1) for j, p in enumerate(pieces)]


def _front_max_reading(edges: LotEdges) -> tuple[tuple[tuple[Edge, ...], ...], bool]:
    """The streets the maximum front setback is measured from, and whether
    the lot's streets are exactly two names meeting in one run
    (:func:`front_max_corner`).

    Each run of street line is cut where its name changes
    (:func:`_named_stretches`), then at the street's turn on a two-direction
    lot (:func:`flats.fit.frontage._streets_of_run`), and a close jog apart
    along one street is put back. Unlike :func:`flats.fit.frontage.street_chains`,
    which answers how much line a street has, this answers how far the building
    stands from each street, so a corner's chord counts for neither."""
    ring = edges.edges
    bearings = [float(b) for b in edges.front_bearings[:2]]
    if not two_streets(bearings):
        bearings = bearings[:1]
    on = [e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley for e in ring]
    met = False
    pieces: list[list[Edge]] = []
    for run in _runs(on):
        stretches, named = _named_stretches(ring, run)
        met = met or named
        cut = [indices for part in stretches for indices in _streets_of_run(ring, part, bearings)]
        pieces.extend([ring[i] for i in piece] for piece in _without_chords(ring, cut))
    if len(pieces) < 2:
        return tuple(tuple(piece) for piece in pieces), False

    corners = [pt for e in ring for pt in ((e.x1, e.y1), (e.x2, e.y2))]
    parent = list(range(len(pieces)))

    def find(i: int) -> int:
        if parent[i] != i:
            parent[i] = find(parent[i])
        return parent[i]

    def same_frontage(a: Sequence[Edge], b: Sequence[Edge]) -> bool:
        a_names = {e.street_name for e in a} - {None}
        b_names = {e.street_name for e in b} - {None}
        if a_names and b_names and not a_names & b_names:
            return False
        ah = (sum(e.x2 - e.x1 for e in a), sum(e.y2 - e.y1 for e in a))
        bh = (sum(e.x2 - e.x1 for e in b), sum(e.y2 - e.y1 for e in b))
        if ah[0] * bh[0] + ah[1] * bh[1] <= 0.0:
            return False
        bearing = a[0].bearing_deg
        if any(bearing_delta(e.bearing_deg, bearing) > BEARING_CLUSTER_TOL_DEG for e in b):
            return False
        segments = [(e.x1, e.y1, e.x2, e.y2) for e in (*a, *b)]
        if _split_ends(segments, corners, bearing) is not None:
            return False
        angle = math.radians(bearing)
        nx, ny = -math.sin(angle), math.cos(angle)

        def span(run: Sequence[Edge]) -> tuple[float, float]:
            values = [
                x * nx + y * ny
                for e in run
                for x, y in ((e.x1, e.y1), (e.x2, e.y2))
            ]
            return min(values), max(values)

        a_span, b_span = span(a), span(b)
        gap = max(a_span[0] - b_span[1], b_span[0] - a_span[1], 0.0)
        return gap < THROUGH_MIN_FT

    for i, a in enumerate(pieces):
        for j in range(i + 1, len(pieces)):
            if same_frontage(a, pieces[j]):
                parent[find(j)] = find(i)

    grouped: dict[int, list[Edge]] = {}
    for i, piece in enumerate(pieces):
        grouped.setdefault(find(i), []).extend(piece)
    chains = tuple(tuple(group) for group in grouped.values())
    return chains, met and len({e.street_name for c in chains for e in c} - {None}) == 2


def _front_max_chains(edges: LotEdges) -> tuple[tuple[Edge, ...], ...]:
    """The lot's streets as the maximum front setback reads them."""
    return _front_max_reading(edges)[0]


def _named_front_edges(s: Screened, edges: LotEdges) -> LotEdges:
    """``edges`` with the plan's named front named (:func:`name_front`) where
    the zone holds its maximum on the front the code names
    (``setback_front_max_streets: named_front``,
    :data:`flats.score.screen.NAMED_FRONT`) and the plan named one
    (:attr:`Screened.front_deg`): the second street's lines become street
    sides, so only the front's street is flagged a front. Renaming changes
    no line's place, so the streets measured are the same; a chord that runs
    with neither street stays a front, and a street that carries it is read
    as a second front (unheld), never as the side. Unchanged otherwise."""
    front = getattr(s, "front_deg", None)
    if front is None or s.rules.get("setback_front_max_streets") != NAMED_FRONT:
        return edges
    return name_front(edges, float(front))


def _front_max_owed_rows(
    s: Screened, measured: tuple[tuple[bool, float, float, float], ...]
) -> tuple[int, ...]:
    """Which of ``measured`` the maximum is owed on, for the slide toward
    the worst of them (:func:`_front_max_flush`): the one front under
    :data:`~flats.score.screen.NAMED_FRONT`, every street otherwise (the
    slide toward a street side the maximum does not reach buys nothing).
    ``front`` keeps its every-street slide: its lots were bounded on it."""
    if s.rules.get("setback_front_max_streets") == NAMED_FRONT:
        fronts = tuple(i for i, row in enumerate(measured) if row[0])
        if len(fronts) == 1:
            return fronts
    return tuple(range(len(measured)))


def _front_max_edges(s: Screened) -> LotEdges | None:
    """The street lines the maximum is measured on: as s4 cut them, before a
    plan renames one."""
    return getattr(s, "street_edges", None) or s.lot.edges


def front_max_corner(s: Screened) -> bool:
    """Whether the lot's named streets are two, meeting in one unbroken run
    of lot line (:attr:`LotFacts.front_max_corner`)."""
    edges = _front_max_edges(s)
    return edges is not None and _front_max_reading(edges)[1]


def front_max_reach(s: Screened) -> tuple[tuple[bool, ...] | None, bool]:
    """Which of the streets :func:`front_max_streets` measures a maximum held
    only on a transit street or in a Pedestrian District reaches (or, for
    ``transit_else_one``, Portland CE, may be a transit street), and
    whether a lot line nothing calls a street line may be such a street
    (also read, with no reach, for :data:`flats.score.screen.FRONT_MAX_HIDDEN_HELD`)
    (:attr:`LotFacts.front_max_reach`, FOLLOWUPS 205;
    :func:`flats.geom.pdx_transit.front_max_reach`). ``(None, False)`` where
    the zone does not read it that way or the city's maps do not reach the
    lot: every street is then held."""
    from flats.geom import pdx_transit
    from flats.score.screen import FRONT_MAX_HIDDEN_HELD, TRANSIT_ELSE_ONE, TRANSIT_READINGS

    which = s.rules.get("setback_front_max_streets")
    if which not in (*TRANSIT_READINGS, TRANSIT_ELSE_ONE) and which not in FRONT_MAX_HIDDEN_HELD:
        return None, False
    maps = pdx_transit.front_max_map(getattr(s.lot, "jurisdiction", None))
    edges = _front_max_edges(s)
    if maps is None or edges is None:
        return None, False
    tm, districts = maps
    if s.envelope is not None and s.envelope.source == "flats":
        edges = dedicated(edges, s.rules, s.lot.zone)
    lot_geom = getattr(s.lot, "lot_geom", None)
    chains = _front_max_chains(edges)
    reach, hidden = pdx_transit.front_max_reach(tm, districts, lot_geom, chains, edges)
    if which not in (*TRANSIT_READINGS, TRANSIT_ELSE_ONE):
        # ``corner_every`` and ``conditional`` read their streets their own
        # way; only the hidden line is theirs (:data:`FRONT_MAX_HIDDEN_HELD`).
        return None, hidden
    if reach is not None and not hidden and lot_geom is not None and districts.touching(lot_geom):
        # In a Pedestrian District a through lot owes only its street of the
        # highest transit classification, and a site on three or more
        # streets only its two highest (PCC 33.120.220.C.1.c(1)-(2),
        # ``portland/33.120/33.120.220.txt#L109-L117``; for CE, 33.130.215.C.2.c,
        # ``33.130/33.130.215.txt#L84-L87``): where the map settles which
        # (:func:`_highest_settled`), only those are reached
        # (pdx-measure-leftovers 2026-12-09).
        owed = _highest_settled(tm, lot_geom, chains)
        if owed is not None and any(owed):
            return owed, hidden
    return reach, hidden


def front_max_settled(s: Screened) -> bool:
    """Whether the streets :func:`front_max_reach` marks are the ones PCC
    33.120.220.C.1 owes with no choice of street left to the applicant
    (``setback_front_max_streets: transit_or_district_settled``,
    :attr:`LotFacts.front_max_settled`), so that a building beyond the
    maximum on one of them fails (``portland/33.120/33.120.220.txt``):

    * in a Pedestrian District (the lot inside one,
      :meth:`flats.geom.pdx_transit.Districts.inside`; touching is not
      enough), "all street frontages" (#L109-L110): a lot on one street, or
      on two meeting at a corner; a through lot or a site on three or more
      streets only where the map settles its highest-classed streets
      (C.1.c(1)-(2), #L111-L117; :func:`_highest_settled`);
    * outside every district, on a lot every street of which the map reads
      TRANSIT or CLEAR (no MAYBE): one transit street, "the standard must be
      met on the transit street frontage" (C.1.b(1), #L99-L100); two
      meeting at a corner, "the two streets with the highest transit
      classifications" (C.1.b(3), #L106-L107) -- both. Two that do not meet
      leave the highest class or the applicant's choice (C.1.b(2)), never
      settled here.

    Each owed street must be a transit street on every reading
    (:func:`flats.geom.pdx_transit.certain_transit`: not a Regional
    Transitway alone, which may also be a Regional Trafficway). Never
    settled beside a lot line nothing calls a street line that may be a
    transit street (``hidden``), off the maps, or where the lot is not read
    an ordinary lot: flag lots are exempt (C.2.a, #L138-L139), and the
    ``pdx_flag_lot`` fact must be False, not unknown.

    Portland CE (``transit_else_one``, 33.130.215.C.2.c-d,
    ``portland/33.130/33.130.215.txt#L84-L92``) is settled the same way: in
    a district C.2.c, every street of a one-street or corner lot, the
    highest-classed streets of a through or three-street lot where the map
    settles them; outside every district C.2.d, "only ... transit streets"
    (#L88): every one of one or two certain transit streets, the rest read
    CLEAR. No flag-lot exemption is written there."""
    from flats.geom import pdx_transit
    from flats.score.screen import TRANSIT_ELSE_ONE, TRANSIT_OR_DISTRICT_SETTLED

    which = s.rules.get("setback_front_max_streets")
    if which not in (TRANSIT_OR_DISTRICT_SETTLED, TRANSIT_ELSE_ONE):
        return False
    flag = (getattr(s.lot, "observed", None) or {}).get("pdx_flag_lot")
    if which == TRANSIT_OR_DISTRICT_SETTLED and flag is not False:
        return False
    maps = pdx_transit.front_max_map(getattr(s.lot, "jurisdiction", None))
    edges = _front_max_edges(s)
    lot_geom = getattr(s.lot, "lot_geom", None)
    if maps is None or edges is None or lot_geom is None or lot_geom.is_empty:
        return False
    tm, districts = maps
    if s.envelope is not None and s.envelope.source == "flats":
        edges = dedicated(edges, s.rules, s.lot.zone)
    chains, corner = _front_max_reading(edges)
    if not chains:
        return False
    reach, hidden = front_max_reach(s)
    if reach is None or hidden or len(reach) != len(chains) or not any(reach):
        return False
    corner = corner and len(chains) == 2
    if districts.touching(lot_geom):
        if not districts.inside(lot_geom):
            return False
        if len(chains) == 1 or corner:
            return all(reach)
        owed = _highest_settled(tm, lot_geom, chains)
        return (
            owed is not None
            and tuple(owed) == tuple(reach)
            and all(pdx_transit.certain_transit(tm, c) for c, o in zip(chains, owed, strict=True) if o)
        )
    classes = pdx_transit.front_max_classes(tm, lot_geom, chains)
    if classes is None or len(classes) != len(chains) or pdx_transit.MAYBE in classes:
        return False
    owed_at = [i for i, c in enumerate(classes) if c == pdx_transit.TRANSIT]
    if [bool(r) for r in reach] != [c == pdx_transit.TRANSIT for c in classes]:
        return False
    if which == TRANSIT_ELSE_ONE:
        # C.2.d: every transit street, short of three (#L88, #L90).
        if len(owed_at) not in (1, 2):
            return False
    elif not (len(owed_at) == 1 or (len(owed_at) == 2 and corner)):
        return False
    return all(pdx_transit.certain_transit(tm, chains[i]) for i in owed_at)


def front_max_classes(s: Screened) -> tuple[str, ...] | None:
    """How the city's transit map reads each of the streets
    :func:`front_max_streets` measures (``transit``, ``clear``, ``maybe``;
    :func:`flats.geom.pdx_transit.front_max_classes`), where the zone holds
    its maximum front setback only on a transit street
    (``transit_or_district``) and asks a porch only beside one
    (``front_porch_streets: transit``, Sandy SDC 17.82.10 with 17.82.20 C;
    :attr:`LotFacts.front_max_classes`). None elsewhere, off the map, or with
    nothing to measure: the porch is then held, never passed."""
    from flats.geom import pdx_transit
    from flats.score.screen import FRONT_PORCH_TRANSIT, TRANSIT_OR_DISTRICT

    if s.rules.get("setback_front_max_streets") != TRANSIT_OR_DISTRICT:
        return None
    if s.rules.get("front_porch_streets") != FRONT_PORCH_TRANSIT:
        return None
    maps = pdx_transit.front_max_map(getattr(s.lot, "jurisdiction", None))
    edges = _front_max_edges(s)
    if maps is None or edges is None:
        return None
    tm, _districts = maps
    if s.envelope is not None and s.envelope.source == "flats":
        edges = dedicated(edges, s.rules, s.lot.zone)
    return pdx_transit.front_max_classes(
        tm, getattr(s.lot, "lot_geom", None), _front_max_chains(edges)
    )


#: Two streets of a lot this nearly parallel, and at least this far apart, are
#: the two ends of a through lot and not a corner (:func:`front_max_highest`).
FRONT_MAX_THROUGH_DEG = 30.0
FRONT_MAX_THROUGH_FT = 30.0


def front_max_highest(s: Screened) -> tuple[bool, ...] | None:
    """Which of the streets :func:`front_max_streets` measures a commercial
    maximum is held on where the code takes the highest transit street
    classification (``setback_front_max_streets: corner_every``, PCC
    33.130.215.C.2.c, ``portland/33.130/33.130.215.txt#L84-L87``): "if the
    site has street lot lines on three or more streets, the maximum setback
    standard only applies to two of the streets ... the streets with the
    highest transit street classifications. If the site is a through lot, the
    maximum setback standard only applies to the street with the highest".

    Answered only where the city's transit map settles it without a tie or a
    doubt (:func:`flats.geom.pdx_transit.front_max_classes`): a through lot --
    two streets, within :data:`FRONT_MAX_THROUGH_DEG` of parallel and at least
    :data:`FRONT_MAX_THROUGH_FT` apart, so never two streets meeting at a
    corner -- with one street the map reads TRANSIT and the other CLEAR; or a
    site on three or more streets with exactly two TRANSIT and the rest CLEAR.
    A TRANSIT street outranks a CLEAR one; two TRANSIT streets or two CLEAR
    ones may tie or rank either way, and a MAYBE street may be either, so
    every other lot is None (``unheld``, as before). None too off the map,
    beside a lot line nothing calls a street line that may be a transit
    street, and for every other reading of the field (holds-pdx 2026-12-05)."""
    from flats.geom import pdx_transit

    if s.rules.get("setback_front_max_streets") != "corner_every":
        return None
    maps = pdx_transit.front_max_map(getattr(s.lot, "jurisdiction", None))
    edges = _front_max_edges(s)
    if maps is None or edges is None:
        return None
    tm, districts = maps
    if s.envelope is not None and s.envelope.source == "flats":
        edges = dedicated(edges, s.rules, s.lot.zone)
    chains = _front_max_chains(edges)
    lot_geom = getattr(s.lot, "lot_geom", None)
    _, hidden = pdx_transit.front_max_reach(tm, districts, lot_geom, chains, edges)
    if hidden:
        return None
    return _highest_settled(tm, lot_geom, chains)


def _highest_settled(tm: Any, lot_geom: Any, chains: Sequence[Sequence[Edge]]) -> tuple[bool, ...] | None:
    """Which of ``chains`` the code's "highest transit street
    classification" choice owes, where the transit map settles it
    (:func:`front_max_highest`'s rule, shared with the multi-dwelling
    maximum in a Pedestrian District, :func:`front_max_reach`): a through
    lot with one TRANSIT and one CLEAR street, or three or more streets with
    exactly two TRANSIT and the rest CLEAR. None otherwise."""
    from shapely.geometry import MultiLineString

    from flats.geom import pdx_transit

    classes = pdx_transit.front_max_classes(tm, lot_geom, chains)
    if classes is None or len(classes) != len(chains) or len(chains) < 2:
        return None
    transit = [c == pdx_transit.TRANSIT for c in classes]
    rest_clear = all(c == pdx_transit.CLEAR for c, t in zip(classes, transit, strict=True) if not t)
    if not rest_clear:
        return None
    if len(chains) == 2:
        if sum(transit) != 1:
            return None
        lines = [MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in c]) for c in chains]
        heads = [max(c, key=lambda e: e.length_ft).bearing_deg for c in chains]
        if bearing_delta(float(heads[0]), float(heads[1])) > FRONT_MAX_THROUGH_DEG:
            return None
        if lines[0].distance(lines[1]) < FRONT_MAX_THROUGH_FT:
            return None
        return tuple(transit)
    return tuple(transit) if sum(transit) == 2 else None


def _front_max_screened(s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s`` re-screened on its drawing's distance from the street."""
    assert s.facts is not None
    reach, hidden = front_max_reach(s)
    facts = dataclasses.replace(
        s.facts,
        front_max_streets=front_max_streets(s),
        front_max_tried=True,
        front_max_corner=front_max_corner(s),
        front_max_reach=reach,
        front_max_reach_hidden=hidden,
        front_max_settled=front_max_settled(s),
        front_max_highest=front_max_highest(s),
        front_max_classes=front_max_classes(s),
    )
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def _front_max_clear(s: Screened) -> bool:
    """Whether ``s`` clears the maximum front setback under both readings: a
    miss inside the fit's tolerance (``tolerated``, :func:`flats.score.screen._front_max`)
    is no clear, so a slide or another window that clears it outright is
    still looked for (rel11 move read N1)."""
    return all(
        FRONT_MAX not in r.unchecked
        and all(c.check != FRONT_MAX for c in r.binds)
        and not _front_max_tolerated(r)
        for r in (s.screening, s.signed)
    )


def _front_max_tolerated(r: Screening) -> bool:
    """Whether ``r`` reads the maximum front setback missed inside the fit's
    tolerance: held out of GREEN, not failed."""
    return any(c.check == FRONT_MAX and c.verdict is CheckVerdict.tolerated for c in r.checks)


#: How far a drawing past the maximum may be slid toward its street: the
#: raster stands a window up to two half-foot cells behind the envelope's edge,
#: and the screen's allowance is half of this.
FRONT_MAX_SLIDE_FT = 2.0
FRONT_MAX_SLIDE_STEP_FT = 0.1
#: The rings are rounded to a tenth of a foot, so this much off the envelope is
#: no more than the rounding.
FRONT_MAX_SLIDE_ROUND_FT = 0.05
#: The most :func:`_front_max_turned` turns a drawing to stand its street wall
#: square to the street before the slide: three of the fit's one-degree sweep
#: steps (:data:`flats.fit.angles.DEFAULT_STEP_DEG`). A building turned further
#: from its street is a different plan, the window search's to find.
FRONT_MAX_SNAP_DEG = 3.0


def _front_max_turned(drawing: Mapping[str, Any], chain: Sequence[Edge]) -> dict[str, Any] | None:
    """``drawing`` turned about the near corner of its wall facing ``chain`` so
    that wall runs with the street line it faces, or None where it already does
    or would turn more than :data:`FRONT_MAX_SNAP_DEG` (FOLLOWUPS 147, rel3
    read finding 1).

    A building the fit stood a degree or two off its street reaches the
    maximum at its near corner but not along its wall: Tigard 2S103BA00137
    stood 21.15 ft off the street at one end of its wall and 22.52 ft at the
    other, behind a minimum and a maximum both 20 ft, so the slide alone left
    the far end past the line. Turned about the near corner, the whole wall
    stands at the near corner's distance; the slide then brings it to the
    envelope's front edge. Whether the turned plan still stands on the
    envelope and its ground is the slide's to check."""
    from shapely.geometry import LineString, MultiLineString, Point

    ring = drawing.get("building")
    if not ring or len(ring) < 4 or not chain:
        return None
    lines = MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in chain])
    pts = [tuple(p) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    walls = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    a, c = min(
        walls, key=lambda w: Point((w[0][0] + w[1][0]) / 2, (w[0][1] + w[1][1]) / 2).distance(lines)
    )
    mid = Point((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
    edge = min(chain, key=lambda e: LineString([(e.x1, e.y1), (e.x2, e.y2)]).distance(mid))
    wall_deg = math.degrees(math.atan2(c[1] - a[1], c[0] - a[0]))
    edge_deg = math.degrees(math.atan2(edge.y2 - edge.y1, edge.x2 - edge.x1))
    turn = (edge_deg - wall_deg + 90.0) % 180.0 - 90.0
    if abs(turn) < 1e-3 or abs(turn) > FRONT_MAX_SNAP_DEG:
        return None
    px, py = a if Point(a).distance(lines) <= Point(c).distance(lines) else c
    cos_t, sin_t = math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def turned(points: Sequence[Sequence[float]]) -> list[list[float]]:
        return [
            [
                px + (x - px) * cos_t - (y - py) * sin_t,
                py + (x - px) * sin_t + (y - py) * cos_t,
            ]
            for x, y in points
        ]

    out = dict(drawing)
    for name in ("room", "building", "lane", "court"):
        if out.get(name):
            out[name] = turned(out[name])
    return out


def _front_max_flush(
    s: Screened, fitter: Fitter, *, snap: bool = False, pull: bool = False
) -> dict[str, Any] | None:
    """``s``'s drawing slid whole toward the street whose maximum the raster
    left it just past, or None where nothing is so left (FOLLOWUPS 147).

    The search stands a window on a half-foot raster, so a building the
    envelope lets stand on the line is drawn up to a foot or so behind it. That
    is the raster, not the lot. The slide is along one of the building's own
    sides, no further than :data:`FRONT_MAX_SLIDE_FT` and than the room stays on
    the envelope and the court on the ground it may use, so the minimum still
    holds; it stops at the maximum itself, not at the allowance.

    ``snap`` first turns the drawing square to that street
    (:func:`_front_max_turned`), so the slide brings the whole wall, not one
    corner, to the envelope's front edge.

    ``pull`` lifts the raster's two-foot bound: the drawing is pulled the whole
    way to the maximum, on the same terms, where the plan has no lane
    (FOLLOWUPS 194 item 1). Such a plan's court is reached across the strip
    between it and its nearest street lot line, which the drawing does not
    place (:func:`flats.ingest.flatter._lane_in_from_street`), so the pull
    stops where that strip would grow longer than drawn: the court keeps its
    way in from the same street at the same length, only further along it.
    Portland 1S2E15BB15500 (CM1) stood its building 14.04 ft from a street
    against PCC 33.130.215.C.1's 10 ft, on an envelope with room to stand it
    at 10."""
    import shapely
    from shapely import affinity
    from shapely.geometry import LineString, MultiLineString, Polygon
    from shapely.ops import nearest_points

    drawing = s.drawing or {}
    cap = s.rules.get("setback_front_max_ft")
    measured = front_max_streets(s)
    edges = _front_max_edges(s)
    room = drawing.get("room")
    if (
        measured is None
        or edges is None
        or s.envelope is None
        or isinstance(cap, bool)
        or not isinstance(cap, (int, float))
        or not room
    ):
        return None
    cut = s.envelope.source == "flats"
    chains = _front_max_chains(dedicated(edges, s.rules, s.lot.zone) if cut else edges)
    owed = _front_max_owed_rows(s, measured)
    over, chain = max(
        (
            (row[1] - float(cap), c)
            for i, (row, c) in enumerate(zip(measured, chains, strict=True))
            if i in owed
        ),
        key=lambda t: t[0],
    )
    if pull:
        if over <= 0.0 or drawing.get("lane"):
            return None
    elif not 0.0 < over <= FRONT_MAX_SLIDE_FT:
        return None
    if snap:
        turned = _front_max_turned(drawing, chain)
        if turned is None:
            return None
        drawing = turned
    room, building = drawing.get("room"), drawing.get("building")
    body = Polygon(building)
    lines = MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in chain])
    here, there = nearest_points(body, lines)
    run = LineString([here, there]).length
    if run == 0.0:
        return None
    to = ((there.x - here.x) / run, (there.y - here.y) / run)
    sides = [
        (b[0] - a[0], b[1] - a[1])
        for a, b in zip(building[:2], building[1:3], strict=True)
    ]
    side = max(sides, key=lambda v: abs(v[0] * to[0] + v[1] * to[1]) / math.hypot(*v))
    size = math.hypot(*side)
    way = (side[0] / size, side[1] / size)
    toward = way[0] * to[0] + way[1] * to[1]
    if toward < 0.0:
        way, toward = (-way[0], -way[1]), -toward
    if toward < math.cos(math.radians(30.0)):
        return None
    envelope = s.envelope.geom.buffer(FRONT_MAX_SLIDE_ROUND_FT)
    ground = (fitter.ground or s.envelope.geom).buffer(FRONT_MAX_SLIDE_ROUND_FT)
    court = drawing.get("court")
    # The court as drawn may already stand partly off this ground: the fit
    # asks only its run past the window to land on it, and the drawn court
    # spans the lane beside the building too, into the side yard. The slide
    # may stand it on the ground, or where the plan's own court and lane
    # already stood, and nowhere else (rel3 read finding 1: asking the whole
    # court on the ground stopped every such slide at its first step).
    # Against the drawing as the fit drew it, so a snap's turn counts too.
    if court:
        drawn = s.drawing or {}
        ground = shapely.union_all(
            [
                ground,
                *(
                    Polygon(drawn[name]).buffer(FRONT_MAX_SLIDE_ROUND_FT)
                    for name in ("court", "lane")
                    if drawn.get(name)
                ),
            ]
        )
    best = 0.0
    need = over / toward
    # The pulled court's way in: the street lot line it stands nearest as
    # drawn, and how far off it; the pull may not lengthen it by more than a
    # drive's own tolerance (a wall a degree or two off its street drifts).
    access: tuple[Any, float] | None = None
    if pull and court:
        street = _street_lines(s.lot)
        if not street:
            return None
        body_court = Polygon(court)
        access = min(
            (
                (line, body_court.distance(line))
                for line in (LineString([(x1, y1), (x2, y2)]) for x1, y1, x2, y2 in street)
            ),
            key=lambda t: t[1],
        )
    steps = int((need if pull else min(need, FRONT_MAX_SLIDE_FT)) / FRONT_MAX_SLIDE_STEP_FT) + 1
    for i in range(1, steps + 1):
        t = min(i * FRONT_MAX_SLIDE_STEP_FT, need)
        dx, dy = way[0] * t, way[1] * t
        if not envelope.covers(affinity.translate(Polygon(room), dx, dy)):
            break
        if access is not None and (
            affinity.translate(Polygon(court), dx, dy).distance(access[0])
            > access[1] + DRIVE_TOL_FT
        ):
            # Further along, the court leaves its street: the way in the
            # drawing did not place grows, so the pull ends here.
            break
        if court and not ground.covers(affinity.translate(Polygon(court), dx, dy)):
            # Not a place to stop; a turned court may land on its ground
            # further along. Only the room leaving the envelope ends the slide.
            continue
        best = t
    if best == 0.0:
        return None
    dx, dy = way[0] * best, way[1] * best
    moved = dict(drawing)
    for name in ("room", "building", "lane", "court"):
        if moved.get(name):
            moved[name] = [[round(x + dx, 1), round(y + dy, 1)] for x, y in moved[name]]
    return moved


def front_max_checked(
    s: Screened,
    fitter: Fitter | None,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
) -> Screened:
    """``s`` re-screened with its drawn building measured against the
    zone's maximum front setback (FOLLOWUPS 147,
    :func:`flats.score.screen._front_max`).

    The drawing stands the building nearest the front lot lines, which a
    deep envelope, a court the code puts in front, or a corner's second
    street can leave beyond the maximum. Where the maximum is all that holds
    the plan -- it misses, or is a question, and nothing else fails -- the
    same fit is drawn at other windows within the maximum
    (:func:`flats.fit.draw.draw` ``listing``, ``max_front_ft``) at the fit's
    angle and the angles nearest square to a street, and the first window
    whose building fits, whose drive in from the street is clear
    (:func:`flats.ingest.flatter._drive_clear`) and that clears the maximum
    with nothing worse (:func:`flats.ingest.flatter._no_worse`) is kept.
    Only a court reached down a lane from the street moves this way
    (:func:`flats.ingest.flatter._lane_in_from_street`); any other plan
    stands where it was drawn, but for the raster's own slack
    (:func:`_front_max_flush`), taken back first on any plan the maximum
    fails, and, a plan with no lane, pulled whole toward that street as far
    as its court keeps its way in (``pull``, FOLLOWUPS 194 item 1). ``fitter`` None measures and searches
    nothing further. Where nothing is drawn the plan is held out of GREEN
    (``front_max_drawn``), never passed. A settled miss that is proven is
    marked (:attr:`Screened.front_max_proven`); any other is held at the end
    of the whole screen (:func:`front_max_held`, FOLLOWUPS 323)."""
    tried = front_max_place.Tried()
    out = _front_max_searched(s, fitter, tried, policy=policy, relief=relief)
    return dataclasses.replace(out, front_max_proven=_front_max_proven(out, fitter, tried))


def _front_max_proven(s: Screened, fitter: Fitter | None, tried: front_max_place.Tried) -> bool:
    """Whether ``s``'s miss of a settled maximum front setback is more than
    one drawing's: the places tried, here or before, or the lot's own shape
    proves it (:mod:`flats.ingest.front_max_place`)."""
    if not front_max_place.settled(s.rules, s.facts) or not _front_max_failed(s):
        return False
    if tried.proven or s.front_max_proven:
        return True
    edges = _front_max_edges(s)
    if edges is None:
        return False
    cut = s.envelope is not None and s.envelope.source == "flats"
    chains = _front_max_chains(dedicated(edges, s.rules, s.lot.zone) if cut else edges)
    owed = front_max_place.owed_streets(s.rules, s.facts, chains, strips=cut)
    return front_max_place.no_place(s, owed, None if fitter is None else fitter.ground)


def front_max_held(s: Screened) -> Screened:
    """``s``, or, where it is RED on a miss of a settled maximum front setback
    nothing proves (:attr:`Screened.front_max_proven`), held YELLOW
    (:func:`flats.ingest.front_max_place.held`). Asked last of all: every
    second try of the screen (the building turned, the court in two rows)
    asks a RED plan alone, and one held sooner would never be given it."""
    if s.front_max_proven or not front_max_place.settled(s.rules, s.facts):
        return s
    return front_max_place.held(s, FRONT_MAX)


def front_max_placed(
    s: Screened,
    lot: QuadfitLot,
    fitter: Fitter | None,
    terrain: Any,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
) -> Screened:
    """``s``, or the same plan stood within the maximum front setback of the
    street the code holds it to (FOLLOWUPS 323 part B), where
    :func:`front_max_checked` left it beyond.

    That search lists only windows whose building stands nearer EVERY street
    than its court does: on a corner it never sees the plan with its building
    on the transit street and its drive off the other one. Here each street
    the miss was read on is named by itself
    (:func:`flats.ingest.wall_openings.stood_elsewhere`, ``toward``). A place
    is taken only on its own drawing: within the maximum, nothing failed, its
    drive proven to a street the code lets it cross, its doors' steps clear
    (:func:`flats.ingest.foundation_cap.clear_of`), the hose and the ground
    read there: first one no worse than ``s`` in anything, else one that
    fails nothing and only asks something more. Where no place's steps read
    clear, one whose steps are only a question is taken, and the lot stays
    held on them. Where every place tried failed a check outright the miss is
    proven and stays a fail."""
    if fitter is None or s.facts is None or not s.drawing or s.fit is None:
        return s
    if (s.facts.lot_sqft or 0.0) > FRONT_MAX_PLACED_ACRES * 43_560 or not front_max_place.settled(s.rules, s.facts):
        return s
    if not _front_max_failed(s):
        return s
    if {c.check for r in (s.screening, s.signed) for c in r.binds} - {FRONT_MAX, "fire_access_ft"}:
        return s
    edges = _front_max_edges(s)
    cap = s.rules.get("setback_front_max_ft")
    if edges is None or isinstance(cap, bool) or not isinstance(cap, (int, float)):
        return s
    cut = s.envelope is not None and s.envelope.source == "flats"
    chains = _front_max_chains(dedicated(edges, s.rules, s.lot.zone) if cut else edges)
    owed = front_max_place.owed_streets(s.rules, s.facts, chains, strips=cut)
    if owed is None:
        return s
    inputs = cap_inputs(dataclasses.replace(s, screened_on=lot))
    tried = front_max_place.Tried()

    def stands(at: Screened, drawn: dict[str, Any]) -> Screened | None:
        there = dataclasses.replace(at, fit=s.fit, drawing=drawn, screened_on=lot)
        there = _front_max_screened(there, policy=policy, relief=relief)
        return there if _front_max_clear(there) else None

    def steps_of(there: Screened) -> dict[str, Any] | None:
        use = {**inputs, **drive_inputs(there)}
        if not there.drawing.get("lane") and there.drawing.get(side_drive.KEY):
            use |= {
                "drive": steps_drive_of(there, lot),
                "drive_key": (side_drive.KEY, tuple(map(tuple, there.drawing[side_drive.KEY])), use["drive_key"]),
            }
        return foundation_cap.facts_of(there, terrain=terrain, **use)

    def clear(at: Screened, drawn: dict[str, Any]) -> bool:
        there = stands(at, drawn)
        if there is None:
            return False
        if {c.check for r in (there.screening, there.signed) for c in r.binds} - {"fire_access_ft"}:
            tried.failed += 1
            return False
        steps = steps_of(there)
        if foundation_cap.clear_of(steps):
            return True
        if foundation_cap.fails_of(steps):
            tried.failed += 1
        else:
            tried.stood += 1
        return False

    def open_steps(at: Screened, drawn: dict[str, Any]) -> bool:
        there = stands(at, drawn)
        return there is not None and not foundation_cap.fails_of(steps_of(there))

    def at_street(there: Screened) -> Screened:
        there = side_drive.marked(there) if side_drive.KEY in (there.drawing or {}) else there
        return dataclasses.replace(there, front_moved=True)

    held: Screened | None = None
    for keep in (clear, open_steps):
        if keep is open_steps and not tried.stood:
            break
        for lines, near_ft in owed.each(float(cap)):
            seen: list[Screened | None] = []
            moved = stood_elsewhere(
                s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
                step_deg=step_deg, roads=roads, keep_max=FRONT_MAX_PLACES, side_fed=True, court_anywhere=True,
                toward=(lines, near_ft), seen=seen,
            )
            if moved is not None:
                return at_street(moved)
            if keep is clear:
                # A listing left with places unasked proves nothing.
                tried.short |= None in seen
                for x in filter(None, seen):
                    if any(r.binds or r.colour is flag_plan.Colour.red for r in (x.screening, x.signed)):
                        tried.failed += 1
                    else:
                        tried.stood += 1
                        held = held or x
        if held is not None:
            # Nothing failed there; what it asks that ``s`` does not holds it.
            return at_street(held)
    if tried.proven:
        return dataclasses.replace(s, front_max_proven=True)
    return s if tried.stood or not tried.failed else dataclasses.replace(s, front_max_failed=tried.failed)


def _front_max_searched(
    s: Screened,
    fitter: Fitter | None,
    tried: front_max_place.Tried,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
) -> Screened:
    """:func:`front_max_checked`'s measure, slide and window search;
    ``tried`` counts the places it stood the building at the owed streets."""
    if s.facts is None or s.rules.get("setback_front_max_ft") is None:
        return s
    if (
        front_max_streets(s) is None
        and s.screening.colour is flag_plan.Colour.red
        and s.signed.colour is flag_plan.Colour.red
    ):
        # Nothing drawn on a plan RED both ways: nothing to hold it out of.
        return s
    out = _front_max_screened(s, policy=policy, relief=relief)
    if fitter is None or _front_max_clear(out) or s.fit.angle_deg is None:
        return out
    binds = {c.check for r in (out.screening, out.signed) for c in r.binds}
    if binds - {FRONT_MAX}:
        return out
    drawing = s.drawing or {}
    if not (drawing.get("fits") and not drawing.get("tight")):
        return out
    # A slide that brings the near corner within the maximum but leaves the
    # wall's far end past it turns the fail into a question: kept, held out of
    # GREEN, where no window below clears it (rel3 read finding 1).
    fallback = out
    if any(
        any(c.check == FRONT_MAX for c in r.binds) or _front_max_tolerated(r)
        for r in (out.screening, out.signed)
    ):
        # The raster's own slack first, then, for a plan with no lane, the
        # whole drawing pulled to the maximum (FOLLOWUPS 194 item 1).
        for snap, pull in ((False, False), (True, False), (False, True), (True, True)):
            slid = _front_max_flush(s, fitter, snap=snap, pull=pull)
            if slid is None or (slid.get("lane") and not _drive_clear(slid, s, _street_lines(s.lot))):
                continue
            if any(
                held(s, slid) and not held(s)
                for held in (court_in_front_yard, court_off_stretch, drawn_door_turned)
            ):
                # The slide or its turn stands the court in a front yard, off
                # the alley stretch that is its aisle, or the doors off the
                # street, where the drawing did not (rel4: FOLLOWUPS 142,
                # 3(c), 153 hold with 147).
                continue
            # Measured where it now stands on every drawn-plan check, the
            # building's share of the frontage too (FOLLOWUPS 160).
            cand = _redrawn(s, slid, policy=policy, relief=relief)
            if _front_max_clear(cand) and _no_worse_but_front(out, cand):
                return cand
            if (
                fallback is out
                and not _front_max_failed(cand)
                and flag_plan.Colour.green not in (cand.screening.colour, cand.signed.colour)
                and _no_worse_but_front(out, cand, question=True)
            ):
                fallback = cand
    # A court off a corner's side street too, where the plan fails the maximum
    # as it stands: each spot on a drive proven to the street the code names
    # (:mod:`flats.ingest.side_drive`).
    if not drawing.get("lane") and not _front_max_failed(out):
        return fallback
    if not side_drive.moves(s):
        return fallback
    street = _street_lines(s.lot)
    cap = s.rules.get("setback_front_max_ft")
    if not street or isinstance(cap, bool) or not isinstance(cap, (int, float)):
        return fallback
    # The listing measures to points two feet apart on the front lines, from
    # the lot's own line: the strip and the allowance are added, and every
    # window kept is measured exactly below.
    strip = 0.0
    if s.envelope is not None and s.envelope.source == "flats" and s.lot.edges is not None:
        strip = max(
            (e.dedication_ft for e in dedicated(s.lot.edges, s.rules, s.lot.zone).edges),
            default=0.0,
        )
    reach = float(cap) + strip + FRONT_MAX_DRAWN_TOL_FT + 2.0
    site = side_drive.Site(s)
    for angle in _flatter_angles(s, fitter)[:FRONT_MAX_ANGLES]:
        at = dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=angle))
        listing: list[Any] = []
        drawing_for(
            at, fitter, listing=listing, max_front_ft=reach, include_frontmost=True
        )
        if len(listing) > FRONT_MAX_TRIES:
            step = (len(listing) - 1) / (FRONT_MAX_TRIES - 1)
            listing = [listing[round(i * step)] for i in range(FRONT_MAX_TRIES)]
        for where in listing:
            drawn = drawing_for(at, fitter, where=where)
            if not drawn or not drawn.get("fits") or drawn.get("tight"):
                continue
            sound = side_drive.with_way_in(drawn, at, street, site)
            if sound is None:
                continue
            cand = _redrawn(s, sound, policy=policy, relief=relief)
            if _front_max_clear(cand) and _no_worse_but_front(out, cand):
                return side_drive.marked(cand) if side_drive.KEY in sound else cand
            if _front_max_clear(cand):
                if any(r.binds for r in (cand.screening, cand.signed)):
                    tried.failed += 1
                else:
                    tried.stood += 1
    return fallback


def _front_max_failed(s: Screened) -> bool:
    """Whether ``s`` fails the maximum front setback under either reading."""
    return any(c.check == FRONT_MAX for r in (s.screening, s.signed) for c in r.binds)


def _no_worse_but_front(base: Screened, cand: Screened, *, question: bool = False) -> bool:
    """:func:`flats.ingest.flatter._no_worse` with the maximum front
    setback's own bind and flags set aside: the candidate is drawn to
    clear them. ``question`` sets the candidate's own front-max flags aside
    too: one left a question on the maximum, held out of GREEN by them, is
    measured against the base on everything else."""

    def strip(s: Screened) -> Screened:
        def one(r: Screening) -> Screening:
            return dataclasses.replace(
                r,
                binds=tuple(c for c in r.binds if c.check != FRONT_MAX),
                flags=tuple(
                    f for f in r.flags
                    if f.code not in ("MEASURE-FRONT-MAX-STREET", "MEASURE-FRONT-MAX-DRAWN")
                    and not (f.code == "MEASURE-TOLERANCE" and f.key.endswith(flag_plan.SEP + FRONT_MAX))
                ),
            )

        return dataclasses.replace(s, screening=one(s.screening), signed=one(s.signed))

    return _no_worse(strip(base), strip(cand) if question else cand)


#: The checks measured on the drawn plan itself: a building moved after the
#: first drawing is measured again on them (:func:`_redrawn`).
DRAWN_CHECKS: frozenset[str] = frozenset({FRONT_MAX, BUILDING_SHARE, STREET_SIDE_MAX})

#: The checks where an L court stands decides (:func:`l_next_worth`): what
#: the strip's ground moves (:data:`STRIP_MOVES`: the court's ground and
#: shape, the hose, steep ground), the street frontage the court takes
#: (:data:`FRONTAGE_CAPS`) and what is measured on the plan drawn there
#: (:data:`DRAWN_CHECKS`) -- never the fit itself: the search already
#: reported the deepest L, so an L short on its court has no deeper one.
L_NEXT_CHECKS: frozenset[str] = (STRIP_MOVES | FRONTAGE_CAPS | DRAWN_CHECKS) - {
    "fit_ft",
    "fit_across_ft",
}


def _drawn_share(s: Screened) -> tuple[float, ...] | None:
    """The building's share of each street frontage measured on ``s``'s own
    drawing (:func:`flats.fit.frontage.building_runs`, as
    :func:`building_frontage` measures it), never more on a street than the
    share already held (:attr:`LotFacts.building_frontage_pct`, measured on
    the fit's first placement): a building moved back from the street can
    only lose frontage, and a move is not a reason to read more. None where
    no share is held, or it cannot be measured here -- held out of GREEN
    (FOLLOWUPS 160)."""
    from shapely.geometry import Polygon

    held = s.facts.building_frontage_pct if s.facts is not None else None
    if held is None:
        return None
    drawing = s.drawing or {}
    ring = drawing.get("building")
    streets = getattr(s, "street_edges", None) or s.lot.edges
    band = share_band(s.rules, streets)
    if (
        s.lot.lot_geom is None
        or streets is None
        or band is None
        or not (drawing.get("fits") and ring and len(ring) >= 4)
    ):
        return None
    lane_ring = drawing.get("lane")
    lane = (
        Polygon(lane_ring)
        if s.rules.get("building_frontage_less_drive") is True and lane_ring and len(lane_ring) >= 4
        else None
    )
    streets = _share_streets(streets, s.lot, s.rules, s.envelope)
    runs = building_runs_bounded(s.lot.lot_geom, streets, Polygon(ring), band, lane=lane)
    if not runs or len(runs) != len(held):
        return None
    return tuple(min(was, pct) for was, (pct, _, _) in zip(held, runs))


def _drawn_least(s: Screened) -> tuple[float, ...] | None:
    """:func:`_drawn_share`'s shares at the least the looks allow
    (FOLLOWUPS 195), never more than the least already held. None where the
    drawing cannot be measured or no least was held."""
    from shapely.geometry import Polygon

    held = s.facts.building_frontage_least_pct if s.facts is not None else None
    drawing = s.drawing or {}
    ring = drawing.get("building")
    streets = getattr(s, "street_edges", None) or s.lot.edges
    band = share_band(s.rules, streets)
    if (
        held is None
        or s.lot.lot_geom is None
        or streets is None
        or band is None
        or not (drawing.get("fits") and ring and len(ring) >= 4)
    ):
        return None
    lane_ring = drawing.get("lane")
    lane = (
        Polygon(lane_ring)
        if s.rules.get("building_frontage_less_drive") is True and lane_ring and len(lane_ring) >= 4
        else None
    )
    streets = _share_streets(streets, s.lot, s.rules, s.envelope)
    runs = building_runs_bounded(s.lot.lot_geom, streets, Polygon(ring), band, lane=lane)
    if not runs or len(runs) != len(held):
        return None
    return tuple(min(was, least) for was, (_, _, least) in zip(held, runs))


def _share_redrawn(s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s`` re-screened on the building share measured on its own drawing
    (:func:`_drawn_share`), where it holds one."""
    if s.facts is None or s.facts.building_frontage_pct is None:
        return s
    share = _drawn_share(s)
    least = _drawn_least(s) if share is not None else None
    if share == s.facts.building_frontage_pct and (
        least is None or least == s.facts.building_frontage_least_pct
    ):
        return s
    facts = dataclasses.replace(s.facts, building_frontage_pct=share, building_frontage_least_pct=least)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def _redrawn(
    s: Screened, drawing: dict[str, Any] | None, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` with ``drawing`` as its plan, re-screened on every fact measured
    on the drawn plan (:data:`DRAWN_CHECKS`): its distance from each street
    against a stated maximum front setback, by the measure the first drawing
    took (:func:`_front_max_screened`), and the building's share of the
    frontage (:func:`_drawn_share`). A placement the fire route moves to is
    held to both (FOLLOWUPS 160): the retry had kept the first drawing's
    answers for a building standing elsewhere."""
    moved = dataclasses.replace(s, drawing=drawing)
    if moved.facts is None:
        return moved
    if s.rules.get("setback_front_max_ft") is not None:
        moved = _front_max_screened(moved, policy=policy, relief=relief)
    return _share_redrawn(moved, policy=policy, relief=relief)


def _kept_checks(screening: Screening, cleared: frozenset[str] = frozenset()) -> tuple[Any, ...]:
    """``screening``'s checks bar the hose's, as the fire retry compares a
    moved plan with the plan it moves (:func:`fire_checked`): every check as
    it was, but a drawn-plan check (:data:`DRAWN_CHECKS`) by its verdict
    alone -- a building moved stands at another distance, and is held only
    to standing within the same answer. ``cleared`` names the drawn-plan
    checks the move turned from unchecked to passed (:func:`_cleared_drawn`),
    left out of the comparison."""
    return tuple(
        (c.check, c.verdict) if c.check in DRAWN_CHECKS else c
        for c in screening.checks
        if c.check != "fire_access_ft" and c.check not in cleared
    )


def _cleared_drawn(moved: Screening, was: Screening) -> frozenset[str]:
    """The drawn-plan checks (:data:`DRAWN_CHECKS`) ``was`` left unchecked
    and ``moved`` passes: a building moved nearer the street measured within
    a maximum the first drawing stood beyond on one reading and within on
    another (FOLLOWUPS 68: Portland RM1/RM2's 20 ft maximum, held only on a
    transit street, :data:`flats.score.screen.FRONT_MAX_STREET`). The pass is
    measured where the building now stands (:func:`_redrawn`), so the move
    answers a question the first drawing raised and trades nothing; refusing
    it left the drawing deepest on the lot, RED on the hose (1S2E20DB
    -04000, 1S2E10DA  -03400). A check the first drawing passed or failed,
    or never raised, is still held to its answer."""
    checked = {c.check for c in was.checks}
    return frozenset(
        c.check
        for c in moved.checks
        if c.check in DRAWN_CHECKS
        and c.verdict is CheckVerdict.passes
        and c.check in was.unchecked
        and c.check not in checked
    )


def _no_new_drawn_fail(base: Screened, cand: Screened) -> bool:
    """Whether ``cand`` fails no drawn-plan check (:data:`DRAWN_CHECKS`) that
    ``base`` does not, under either reading. A question it raises instead
    holds it out of GREEN by its own flags, so is not refused here."""
    for b, c in ((base.screening, cand.screening), (base.signed, cand.signed)):
        if {x.check for x in c.binds if x.check in DRAWN_CHECKS} - {x.check for x in b.binds}:
            return False
    return True


def moved_checked(
    s: Screened, placed: dict[str, Any] | None, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` measured again where a step after the first drawing (the fire
    route, a flatter spot) stood its building elsewhere than ``placed``: its
    distance from the street (:func:`front_max_checked`) and its share of the
    frontage (:func:`_share_redrawn`, FOLLOWUPS 160). The share is read on the
    drawing whether or not a step moved it: the drawing of the lot's own
    screen can stand off the one the share was first measured on, by 12 ft on
    12E30BD12100 (FOLLOWUPS 337)."""
    if s.drawing is placed:
        return _share_redrawn(s, policy=policy, relief=relief)
    s = front_max_checked(s, None, policy=policy, relief=relief)
    return _share_redrawn(s, policy=policy, relief=relief)


def side_max_gaps(s: Screened) -> tuple[float, ...] | None:
    """The drawn building's nearest distance from each side lot line
    (:attr:`LotFacts.side_max_gaps`, FOLLOWUPS 170), or None where no fitting
    building is drawn or the lot has no classified lines.

    A side lot line is an unbroken run of side-class edges around the lot's
    ring (:attr:`flats.geom.edges.EdgeClass.side`), so a side line drawn in
    several pieces is one line and the two sides of an ordinary lot are two.
    An alley along a side is still a side lot line: the tables exempt only the
    "Rear (including alley)"."""
    from shapely.geometry import MultiLineString, Polygon

    drawing = s.drawing or {}
    ring = drawing.get("building")
    edges = getattr(s.lot, "edges", None)
    if not (drawing.get("fits") and ring and len(ring) >= 4) or edges is None:
        return None
    lines = tuple(edges.edges)
    side = [e.cls is EdgeClass.side for e in lines]
    if not any(side):
        return ()
    runs: list[list[Edge]] = []
    if all(side):
        runs = [list(lines)]
    else:
        # Start just after a non-side edge, so a run that wraps the ring's
        # start is read as one.
        start = next(i for i, x in enumerate(side) if not x) + 1
        current: list[Edge] = []
        for k in range(len(lines)):
            i = (start + k) % len(lines)
            if side[i]:
                current.append(lines[i])
            elif current:
                runs.append(current)
                current = []
        if current:
            runs.append(current)
    building = Polygon(ring)
    return tuple(
        round(building.distance(MultiLineString([[(e.x1, e.y1), (e.x2, e.y2)] for e in run])), 2)
        for run in runs
    )


def side_max_checked(s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s`` re-screened with its drawn building measured from each side lot
    line, where the zone states a maximum side setback (FOLLOWUPS 170,
    :func:`flats.score.screen._side_max`). Measured on the plan's final
    drawing, after the fire route and the flatter spot have stood it where it
    stays; nothing after this step moves the building. Where nothing is drawn
    the plan is held out of GREEN, never passed."""
    if s.facts is None or s.rules.get("setback_side_max_ft") is None:
        return s
    facts = dataclasses.replace(s.facts, side_max_gaps=side_max_gaps(s), side_max_tried=True)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def drive_setback_checked(s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s`` re-screened with its drawn drive lane measured against the street
    lines the code bars vehicle access through (Portland 33.130.215.B.1.b,
    ``portland/33.130/33.130.215.txt#L23,L28``; FOLLOWUPS 222), where the
    screen held it only because it could not say which street the drive
    crosses (:func:`flats.score.screen.drive_setback_held`).

    The lane is the drive the plan uses: where it comes within the barred
    setback of no street line not read clear across the street
    (:func:`flats.geom.access_setback.barred_lines`, the test the drawn check
    :func:`flats.geom.access_setback.checked` makes), the bar does not reach
    the plan and the hold is lifted (:attr:`LotFacts.drive_setback_lane_clear`).
    The drawn court is held to the same test, so a vehicle area that itself
    meets a barred street line keeps the hold (the tight side: the lane is
    not then the only way a car crosses that setback).
    Where either does, the hold stays and the drawn check flags it.

    No lane drawn (pdx-measure-leftovers 2026-12-09: a court beside the
    building, whose aisle is the drive in from the street, or a court behind
    it fed across a side yard): the drive is the run
    :func:`flats.fit.front_drive.corridors` draws from the street to the
    court (:func:`_front_drives`, every run it could take where the code does
    not say which). Each run reaches its street line, so it is held to the
    same test with no entry rule: within the barred setback of no street line
    not read clear across, the line it enters by included; the court too.
    Where no drive reaches a street (:func:`flats.fit.front_drive.reaches_street`
    not True), or any run or the court meets a barred line, the hold stays.

    Nothing drawn, no lane and no court, no street lines, or a zone the place
    does not list: unchanged. The final drawing is measured again by the
    drawn check, so a plan a later step moves into a barred setback is
    flagged there."""
    from flats.score.screen import DRIVE_SETBACK_CHECK

    if s.facts is None or s.facts.drive_setback_lane_clear:
        return s
    if DRIVE_SETBACK_CHECK not in (*s.screening.unchecked, *s.signed.unchecked):
        return s
    plan = s.drawing
    if not plan or not plan.get("fits"):
        return s
    place = access_setback.place_for(s.lot.layer_id, s.lot.zone)
    edges = getattr(s, "street_edges", None) or s.lot.edges
    if place is None or edges is None or not edges.edges:
        return s
    ring = plan.get("lane")
    if not ring or len(ring) < 4:
        if not _drive_runs_clear(s, plan, edges, place.depth_ft, place):
            return s
        return _drive_setback_lifted(s, policy=policy, relief=relief)
    from shapely.geometry import Polygon

    for key in ("lane", "court"):
        part = plan.get(key)
        if key == "court" and (not part or len(part) < 4):
            continue
        shape = Polygon(part)
        if not shape.is_valid:
            shape = shape.buffer(0)
        if key == "lane":
            # The drive crosses the setback of the street the lane is fed
            # from, wherever the drawn lane stops short of it: that line must
            # be an alley or carry no barred setback where the drive crosses
            # it (rel17 second pack 2026-12-05; pdx-corner-reads 2026-12-19,
            # :func:`flats.geom.access_setback.entry_clear`).
            entry = access_setback.entry_line(edges, shape)
            if entry is None or not access_setback.entry_clear(edges, shape, entry, place):
                return s
        if access_setback.barred_lines(edges, shape, place.depth_ft, place):
            return s
    return _drive_setback_lifted(s, policy=policy, relief=relief)


def _drive_setback_lifted(s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s`` re-screened with :attr:`LotFacts.drive_setback_lane_clear` set."""
    assert s.facts is not None
    facts = dataclasses.replace(s.facts, drive_setback_lane_clear=True)
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def _drive_runs_clear(
    s: Screened,
    plan: Mapping[str, Any],
    edges: LotEdges,
    depth_ft: float,
    place: access_setback.Place | None = None,
) -> bool:
    """Whether a plan with no lane drawn reaches its court by a drive that,
    with the court, comes within ``depth_ft`` of no barred street line
    (:func:`drive_setback_checked`). False wherever it cannot say: no court,
    no lot shape, no drive that reaches a street, no run drawn."""
    from shapely.geometry import Polygon

    from flats.fit.front_drive import reaches_street

    court = plan.get("court")
    lot = s.lot
    if not court or len(court) < 4 or getattr(lot, "lot_geom", None) is None or s.fit is None:
        return False
    lines = _drive_lines(s, lot)
    if reaches_street(plan, lot.lot_geom, angle_deg=s.fit.angle_deg, **lines) is not True:
        return False
    runs = _front_drives(s, lot, plan)
    if not runs:
        return False
    shape = Polygon(court)
    if not shape.is_valid:
        shape = shape.buffer(0)
    for part in (*runs, shape):
        if part is None or part.is_empty:
            return False
        if access_setback.barred_lines(edges, part, depth_ft, place):
            return False
    # Each run must meet a street or alley line (the line it enters by),
    # which the test above has then read clear across or an alley.
    from shapely.geometry import LineString

    ways = [
        LineString(((e.x1, e.y1), (e.x2, e.y2)))
        for e in edges.edges
        if e.alley or e.cls in (EdgeClass.front, EdgeClass.street_side)
    ] + [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in lot.access]
    return all(any(run.distance(w) <= access_setback.TOL_FT for w in ways) for run in runs)


FIRE_RETRY_MAX_PLACEMENTS = 24
# Drawing every listed placement at once can exhaust a worker on a large lot.
FIRE_RETRY_MAX_ACRES = 3.0
#: Feet the court must come nearer a street line than the building before it
#: is read as standing between them (:data:`flats.fit.draw.COURT_BETWEEN_TOL_FT`).
COURT_STREET_SIDE_TOL_FT = COURT_BETWEEN_TOL_FT


def _court_street_side(
    drawing: Mapping[str, Any], streets: Sequence[tuple[float, float, float, float]]
) -> bool:
    """Whether ``drawing``'s parking court stands between its building and
    one of ``streets`` (:func:`flats.fit.draw.court_between`; Steph
    2026-11-08, rulings.yaml ``2026-11-08-no-front-yard-parking-silent-codes``).
    Which lines count is :func:`court_yard_lines`'s. A drawing with no court
    stands nothing between.
    """
    from shapely.geometry import Polygon

    from flats.fit.draw import court_between

    ring, court_ring = drawing.get("building"), drawing.get("court")
    if not (ring and len(ring) >= 4 and court_ring and len(court_ring) >= 4):
        return False
    return court_between(Polygon(ring), Polygon(court_ring), streets, COURT_STREET_SIDE_TOL_FT)


def fire_checked(
    s: Screened,
    lot: QuadfitLot,
    roads: Any,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    fitter: Fitter | None = None,
    green: bool = False,
) -> Screened:
    """``s`` re-screened with the fire hose's route measured on its drawing
    (FOLLOWUPS 28, OFC 503.1.1).

    The route runs from the street to the farthest point of the building
    the drawing stands nearest the street (:func:`flats.fit.fire.route_ft`),
    entering over any of the lot's street lines -- every street, whichever
    one the plan was laid out fronting, and a private road the yards do not
    count (:attr:`QuadfitLot.access`): the truck may use any of them. A
    plan already RED both ways cannot be moved by it and is not measured.
    Where no route is found -- nothing drawn, a fit that fell short (its
    drawing shows the shortfall, not a building that could stand there),
    no polygon or street line, no truck road near -- a plan that would otherwise be GREEN either way,
    or green on the map (:func:`_map_green`), is
    tried and unobserved, which holds it out of GREEN; any other plan is
    left unchecked, its colour already short of GREEN for another reason.
    Where the drawing stands the building at a front no truck road serves
    -- the freeway end of a through lot, a front on an unnamed drive --
    and the route misses, the plan is drawn once more at the fronts a truck
    can reach (``fitter``), and kept where the building fits there and the
    hose reaches it sooner: the same fit, the end the developer would
    build at. Where the selected placement misses only on fire reach (a
    minimum density missed aside, never a wall: FOLLOWUPS 68), the bounded
    fitting placements are listed at the angle the drawing stands at, where a
    step before this one turned it off the fit's (:func:`_drawn_angle`,
    FOLLOWUPS 163; held there to what kept the drawing at that angle,
    :func:`_retry_kept`), then at the fit's own angle; each listing is ranked by the
    building's distance from the front and at most
    ``FIRE_RETRY_MAX_PLACEMENTS`` are drawn, only on lots no larger than
    ``FIRE_RETRY_MAX_ACRES``. The stated maximum front setback and the
    measured-parking-share guard still apply, and each placement is measured
    again where it stands on every drawn-plan check (:func:`_redrawn`,
    FOLLOWUPS 160); the first that reaches and keeps
    every other check unchanged is kept, never one that stands its court
    in a yard :func:`court_yard_lines` names (:func:`_court_street_side`)
    where the drawing it moves kept the court out of every such yard.
    If none passes, the existing other-angle
    retry follows unchanged: the plan is drawn at the fit's other angles
    (:func:`_turned_for_fire`) and kept at one the hose reaches.
    ``green`` says the plan
    is GREEN whatever its triage reads -- its open facts were bounded
    (:func:`_bounded`) -- and holds it to the same rule.
    """
    from shapely.geometry import MultiLineString, Polygon

    from flats.fit import fire

    if s.rules.get("fire_access_max_ft") is None or s.facts is None:
        return s
    if s.screening.triage is Triage.red and s.signed.triage is Triage.red and not _map_green(s):
        return s
    streets: tuple[tuple[float, float, float, float], ...] = ()
    if lot.edges is not None:
        streets = tuple(
            (e.x1, e.y1, e.x2, e.y2)
            for e in lot.edges.edges
            if e.cls in (EdgeClass.front, EdgeClass.street_side)
        )
    # A private road the yards do not count is still a road the truck may
    # stand on (where it is one: the offset keeps only truck roads).
    streets += tuple(a for a in lot.access if a not in streets)
    # The truck roads at the length the lot's place states for a dead end
    # with no turnaround (FOLLOWUPS 168), and the same roads with the long
    # dead ends driven -- a reading only the fire marshal can grant (Steph
    # 2026-11-10: "Yellow.").
    freed_offset = None
    row_offset = None
    # Which of the truck roads are state highways (`_wide_road_read`).
    state = getattr(roads, "state_roads", None)
    # Round a street's end that is a full turning circle the hose starts from
    # the circle's own curb (FOLLOWUPS 358, :mod:`flats.fit.turning_circle`).
    circle = turning_circle.OnLot()
    if roads is not None and hasattr(roads, "at"):
        net = roads.at(lot.layer_id)
        circle = turning_circle.OnLot.of(roads.circles, streets, _public_street_lines(lot), lot.lot_geom)
        freed_offset = circle.round(
            fire.point_offset(net.tree, net.geoms, roads.edges, net.freed), net.tree, net.geoms, net.freed
        )
        # The same with the streets too narrow for the road and its curbs
        # driven as well (rulings.yaml 2026-11-10-narrow-street-fire-yellow).
        if net.row is not None and net.row is not net.freed:
            row_offset = circle.round(
                fire.point_offset(net.tree, net.geoms, roads.edges, net.row), net.tree, net.geoms, net.row
            )
        roads = (net.tree, net.geoms, roads.edges, net.walks)
    offset = fire.point_offset(*roads) if roads is not None else None
    # The hose measured from the curb itself (FOLLOWUPS 29): only to flag a
    # red the stricter reading alone makes.
    from_curb = fire.point_offset(*roads, reading="curb") if roads is not None else None
    if circle.circles:
        tree, geoms, _, walks = roads
        offset = circle.round(offset, tree, geoms, walks)
        from_curb = circle.round(from_curb, tree, geoms, walks, 0.0)

    def measure(drawing: dict[str, Any] | None, offset: Any = offset) -> float | None:
        # Only a drawing whose room holds the building and its court stands
        # the building anywhere: where the fit fell short it shows the
        # shortfall, and a route to that would turn a lot RED off a
        # building that cannot be built there (run 54: 14,419 answers). A
        # fit passed tight is drawn fitting (``tight``, :func:`_tight_ft`).
        ring = (drawing or {}).get("building")
        if not ((drawing or {}).get("fits") and ring and len(ring) >= 4 and lot.lot_geom is not None and streets):
            return None
        return fire.route_ft(
            Polygon(ring), lot.lot_geom, streets, offset, lot.searches.hose(lot.lot_geom, streets)
        )

    route = measure(s.drawing)
    # The code's 150 ft plus the 5 ft allowed for the cautious hose start
    # (rulings.yaml 2026-11-21-fire-hose-five-ft; the screen's own reach,
    # :func:`flats.score.screen.fire_reach_ft`): every keep, drop and retry
    # below is made against the line the fire check passes to.
    limit = fire_reach_ft(s.rules)
    yard = hose_yard.Yard(
        court_in_front_yard, lot.hose_full_width, s.rules.get(PARKING_BEHIND_STREET) == BEHIND_FRONT,
        reached=lambda drawn: measure(drawn) is not None,
    )
    at = None
    if (route is None or route > limit) and fitter is not None:
        fronts = _street_lines(s.lot)
        # A front whose hose would start past the limit serves nothing: a
        # street the truck cannot stand on, walked (FOLLOWUPS 168).
        served = fire.reachable(fronts, offset, within=limit)
        if served and len(served) < len(fronts):
            at = served
            drawn = drawing_for(s, fitter, street=served)
            again = measure(drawn) if drawn and drawn.get("fits") else None
            # Standing the building at the served end must not stand its
            # court in a front yard the plan's own drawing kept it out of
            # (Steph 2026-11-08): on a through lot whose ends are both
            # fronts, the court behind faces the other street.
            if again is not None and yard.refuses(s, drawn):
                again = None
            if again is not None and (route is None or again < route):
                # Measured again where it now stands (FOLLOWUPS 160), and
                # kept only where that fails nothing the plan did not.
                cand = _redrawn(s, drawn, policy=policy, relief=relief)
                if _no_new_drawn_fail(s, cand):
                    s, route = cand, again
    green = green or Triage.green in (s.screening.triage, s.signed.triage) or _map_green(s)
    if route is None and not green:
        return s

    def screened(s: Screened, route: float | None) -> Screened:
        curb = measure(s.drawing, from_curb) if from_curb is not None and route is not None and route > limit else None
        facts = dataclasses.replace(s.facts, fire_route_ft=route, fire_route_tried=True, fire_route_curb_ft=curb)
        s = dataclasses.replace(s, fire_why=_fire_why(s, lot, streets, offset) if route is None else None)
        result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
        shadow = _if_signed(
            s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
        )
        return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)

    def freed(out: Screened) -> Screened:
        # A plan the hose misses on the code's reading but reaches with the
        # long dead ends driven to their ends (FOLLOWUPS 168): held YELLOW
        # with a flag, never GREEN (rulings.yaml
        # 2026-11-10-fire-long-dead-end-yellow).
        if freed_offset is None or out.facts is None or not out.facts.fire_route_tried:
            return out
        if out.facts.fire_route_ft is not None and out.facts.fire_route_ft <= limit:
            return out
        loose = measure(out.drawing, freed_offset)
        if loose is None or loose > limit:
            # Reached only with a street too narrow for the road and its
            # curbs driven too, its pavement unmeasured: YELLOW with
            # FIRE-NARROW-STREET (rulings.yaml
            # 2026-11-10-narrow-street-fire-yellow), never GREEN.
            wide = measure(out.drawing, row_offset) if row_offset is not None else None
            if wide is None or wide > limit:
                return out
            facts = dataclasses.replace(out.facts, fire_route_row_ft=wide)
            result = screen(out.rules, facts, out.design, out.fit, policy=policy, relief=relief, config=out.config)
            shadow = _if_signed(
                out.rules, facts, out.design, out.fit, result, policy=policy, relief=relief, config=out.config
            )
            return dataclasses.replace(out, screening=result, signed=shadow, facts=facts)
        facts = dataclasses.replace(out.facts, fire_route_freed_ft=loose)
        result = screen(out.rules, facts, out.design, out.fit, policy=policy, relief=relief, config=out.config)
        shadow = _if_signed(
            out.rules, facts, out.design, out.fit, result, policy=policy, relief=relief, config=out.config
        )
        return dataclasses.replace(out, screening=result, signed=shadow, facts=facts)

    out = screened(s, route)

    def others_pass(screening: Screening) -> bool:
        # Every check bar the hose's passes -- a minimum density missed
        # aside: it is never a wall (Steph 2026-10-02, :func:`_soft_floor`),
        # only the big-lot flag, and a building stood elsewhere on the lot
        # misses it the same. Held to it, the retry never ran on exactly the
        # big lots whose drawing stands deepest (FOLLOWUPS 68: Portland
        # 1S2E20DB  -04000, 1S2E10DA  -03400, 1S2E11CB  -06900 RED on the
        # hose alone). :func:`_retry_kept` still holds a moved plan to every
        # other check as it was.
        return all(
            c.verdict is CheckVerdict.passes
            or (
                c.verdict is CheckVerdict.fails
                and c.check in MIN_DENSITY_CHECKS
                and _soft_floor(c.check, s.rules, False)
            )
            for c in screening.checks
            if c.check != "fire_access_ft"
        )

    def fire_only(screening: Screening) -> bool:
        fire_checks = [c for c in screening.checks if c.check == "fire_access_ft"]
        return (
            len(fire_checks) == 1
            and fire_checks[0].verdict is CheckVerdict.fails
            and others_pass(screening)
        )

    def fire_passed(screening: Screening) -> bool:
        fire_checks = [c for c in screening.checks if c.check == "fire_access_ft"]
        return (
            len(fire_checks) == 1
            and fire_checks[0].verdict is CheckVerdict.passes
            and others_pass(screening)
        )

    if (
        fitter is not None
        and fire_only(out.screening)
        and fire_only(out.signed)
        and s.facts.parking_frontage_share_pct is None
        and s.facts.parking_frontage_run_ft is None
        and s.facts.lot_sqft <= FIRE_RETRY_MAX_ACRES * 43_560
    ):
        from flats.ingest import flatter
        from shapely import affinity

        max_front_ft = flatter._max_front_ft(out, _street_lines(lot))
        front_lines = MultiLineString(
            [[(x1, y1), (x2, y2)] for x1, y1, x2, y2 in streets]
        )
        current = out.drawing or {}
        current_building = current.get("building")

        def placement_rank(where: Any, index: int) -> tuple[float, float, int]:
            grid = getattr(where, "grid", None)
            if grid is None:
                return math.inf, 0.0, index

            if s.fit.orientation is Orientation.depth_facing:
                across_b, deep_b = s.design.footprint.depth_ft, s.design.footprint.width_ft
            else:
                across_b, deep_b = s.design.footprint.width_ft, s.design.footprint.depth_ft
            across = s.fit.across_ft
            res = grid.res
            x0 = grid.minx + where.col * res
            y0 = grid.miny + where.row * res
            face, sign = (y0, 1.0) if where.low else (y0 + where.d_cells * res, -1.0)
            bx0 = x0 if where.left else x0 + across - across_b

            def band(left: float, right: float, start: float, end: float):
                return Polygon(
                    (
                        (left, start),
                        (right, start),
                        (right, end),
                        (left, end),
                    )
                )

            def rounded(polygon: Any) -> Any:
                return Polygon(
                    [(round(x, 1), round(y, 1)) for x, y, *_ in polygon.exterior.coords]
                )

            building = rounded(
                affinity.rotate(
                    band(bx0, bx0 + across_b, face, face + sign * deep_b),
                    grid.angle_deg,
                    origin=grid.origin,
                )
            )
            building_distance = building.distance(front_lines)

            alley, corner = s.lot.facts.alley, s.lot.facts.corner
            if s.fit.beside:
                beside = side_court(
                    s.design,
                    s.rules,
                    alley,
                    corner=corner,
                    frontage_ft=s.lot.facts.cap_frontage_ft,
                )
                if beside is None:
                    return building_distance, 0.0, index
                flank = beside.band_ft
                lx0 = bx0 + across_b if where.left else bx0 - flank
                court_local = band(
                    lx0,
                    lx0 + flank,
                    face,
                    face + sign * beside.length_ft,
                )
            else:
                column = side_column(s.design, s.rules, alley) if s.fit.column else None
                court_depth_ft = (
                    column[0]
                    if column is not None
                    else court_depth(s.design, s.rules, alley, corner=corner, fix=_fix(s.fit))[0]
                )
                if court_depth_ft <= 0:
                    return building_distance, 0.0, index
                # An L court (FOLLOWUPS 4(a)) stands against the lane's outer
                # edge, as :func:`flats.fit.draw.draw` draws it.
                l_ft = s.fit.court_across_ft
                cx0, cx1 = (
                    (x0, x0 + across)
                    if l_ft is None
                    else ((x0 + across - l_ft, x0 + across) if where.left else (x0, x0 + l_ft))
                )
                court_local = band(
                    cx0,
                    cx1,
                    face + sign * deep_b,
                    face + sign * (deep_b + court_depth_ft),
                )
            court = rounded(affinity.rotate(court_local, grid.angle_deg, origin=grid.origin))
            return building_distance, -court.distance(front_lines), index

        # The drawing's own angle first, where a step before this one (the
        # court's turn, the maximum front setback's search) stood the
        # building at an angle other than the fit's (FOLLOWUPS 163): the
        # placements nearest it are listed where it stands. Then the fit's
        # own angle, as before.
        turned_to = _drawn_angle(out, fitter)
        for angle in (() if turned_to is None else (turned_to,)) + (None,):
            here = out if angle is None else dataclasses.replace(
                out, fit=dataclasses.replace(out.fit, angle_deg=angle)
            )
            placements: list[Any] = []
            drawing_for(
                here, fitter, street=at, listing=placements, max_front_ft=max_front_ft
            )
            ranked = sorted(
                range(len(placements)), key=lambda i: placement_rank(placements[i], i)
            )
            for index in ranked[:FIRE_RETRY_MAX_PLACEMENTS]:
                drawn = drawing_for(here, fitter, street=at, where=placements[index])
                kept = _retry_kept(
                    out, here, drawn, current_building, measure, limit, screened,
                    fire_passed, yard, turned=angle is not None, policy=policy, relief=relief,
                )
                if kept is not None:
                    return yard.marked(kept)

    binds = out.signed.binds
    alone = route is not None and bool(binds) and all(b.check == "fire_access_ft" for b in binds)
    # Other angles are drawn only where the hose is all that stands in the
    # way: a plan missing something else stays short of GREEN whatever the
    # route, and the search is the dearest step on a big lot. A route that was
    # never found is not turned for: the fit's own angle has the most room,
    # and where its drawing holds no building the others seldom do -- every
    # angle drawn for nothing (run on a 7-acre lot: 13 s to 233 s). The plan
    # stays out of GREEN, unobserved.
    if fitter is not None and alone:
        turned, again = _turned_for_fire(
            s, fitter, measure, route, limit, yard, street=at,
            keep=lambda drawn: _no_new_drawn_fail(
                s, _redrawn(s, drawn, policy=policy, relief=relief)
            ),
        )
        if turned is not s:
            out = screened(turned, again)
    return yard.marked(
        _wide_road_read(freed(out), lot, roads, state, streets, limit, offset, policy=policy, relief=relief)
    )


#: How far from a public street line the road it faces may run for the
#: wide-road reading of the fire route: quadfit s4's reach across a wide
#: right-of-way (``_open_way``, 150 ft; :data:`flats.geom.corridor.CORRIDOR_REACH_FT`).
FIRE_WIDE_ROAD_REACH_FT = 150.0
#: Feet within which a point is on a lot line, and a state highway's centre
#: line is the truck road nearest it (the fire roads are that centre line cut
#: in pieces: the two distances are one).
STATE_ROAD_SAME_FT = 0.5
#: The road a wide-road line faces lies square out of it: the way from a
#: point of the line to the nearest truck road keeps within 45 degrees of
#: the line's outward normal (this is the cosine). A cross street off the
#: end of the line is not the road it faces, and no engine is stood on it
#: past the 50 ft of the code's reading.
FIRE_FACED_COS = math.cos(math.radians(45.0))
#: A second truck-road centre line this little beyond the one the engine
#: would stand on reads as the other carriageway of a divided highway, or a
#: road with a frontage road beside it: the centre lines cannot tell it from
#: a freeway, and the lot is kept YELLOW (FIRE-ROAD-UNCLEAR). Across a road
#: with lots on its far side the next street is a lot's depth and two half
#: streets away, well past this.
FIRE_DIVIDED_FT = 100.0
#: ... and nearer than this beyond it is the same road drawn twice (two
#: pieces of one centre line meeting under the ray).
FIRE_SAME_ROAD_FT = 10.0
#: Where along a wide-road line the rays that look for that second line are
#: cast, and how many must find it (quadfit s4's ``ALLEY_SAMPLES``, three of
#: five: one ray down a cross street is not a second carriageway).
FIRE_RAY_SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)
FIRE_RAY_MIN_HIT = 3


def _public_street_lines(lot: QuadfitLot) -> list[tuple[float, float, float, float]]:
    """The lot's street lines on a public road (:attr:`flats.geom.edges.Edge.public_road`)."""
    return [
        (e.x1, e.y1, e.x2, e.y2)
        for e in (lot.edges.edges if lot.edges is not None else ())
        if e.public_road and not e.alley and e.cls in (EdgeClass.front, EdgeClass.street_side)
    ]


def _wide_road_read(
    out: Screened,
    lot: QuadfitLot,
    roads: Any,
    state: Any,
    streets: tuple[tuple[float, float, float, float], ...],
    limit: float,
    strict: Any,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
) -> Screened:
    """``out`` with its fire route read from the wide main road the lot is
    on (Steph 2026-11-19: "wide main road, I'm good with green"; rulings.yaml
    2026-11-19-fire-engine-on-a-wide-main-road).

    quadfit s4 calls a lot line a street's across a right-of-way up to 150
    ft wide since 2026-11-18 -- five rays square out of it, three reaching a
    public street's centre line before any private lot, freeway, ramp,
    railroad, river or water -- and the plan is laid out fronting it. The
    code's reading of the fire route stands an engine only within
    :data:`flats.fit.fire.MAX_GAP_FT` (50 ft) of a centre line, so on such a
    line the hose came on from nowhere (Beaverton 1S126BC01501 on Scholls
    Ferry Rd, its centre line 54 ft out: 135 ft became 208; 74 lots YELLOW
    to RED in the rel10d move read). OFC 503.1.1 names no kind of road and
    no width, and Steph ruled an engine on a wide main road counts.

    A WIDE-ROAD LINE is a public street line
    (:attr:`flats.geom.edges.Edge.public_road` -- never a line on a freeway,
    a ramp, a railroad or a drive) whose midpoint lies more than 50 ft from
    every truck road. On its points the engine is stood on the nearest truck
    road within :data:`FIRE_WIDE_ROAD_REACH_FT` that the line faces
    (:data:`FIRE_FACED_COS`), the hose started as the code's reading starts
    it (:func:`flats.fit.fire.point_offset`, :mod:`flats.geom.curbs`: 10 ft
    out from the near curb where a curb or a published width is measured,
    the road's middle where none is -- Steph 2026-10-05). Nothing else is
    added: every other street point keeps the code's reading.

    * The code's reading reaches without an engine on a state highway (RLIS
      TYPE 1200, ``state``) on a wide-road line: nothing is set -- the lot's
      reading is what it was.
    * It reaches only with one: it stands, as on any road (Steph 2026-11-19
      of Highway 213 beside Oregon City 32E16BB06000: "The fire chief makes
      the call, but I'd say it's green"). ``fire_on_state_road`` is set so
      FIRE-WIDE-ROAD names the highway.
    * It misses, the long dead end's and the narrow street's readings do not
      reach (their questions come first), and the wide-road reading does:
      ``fire_route_wide_ft`` is set and the screen makes the fire check on
      it; FIRE-WIDE-ROAD says how far out the road runs.
    * A wide-road line with a second truck-road centre line close beyond the
      first (:data:`FIRE_DIVIDED_FT`) is not told from a freeway -- a
      divided highway's two carriageways, a frontage road. No engine is
      stood across it, and none on a state highway along it; where the route
      reaches only with those, ``fire_road_unclear`` is set and the lot is
      held YELLOW with FIRE-ROAD-UNCLEAR.
    * It reaches on none of these: the miss stands (RED).

    ``state`` None (the road types unread, or no state highway in the file)
    names none and drops none. ``strict`` is the code's reading the route in
    ``out`` was measured with."""
    import numpy as np
    import shapely
    from shapely.geometry import LineString, Point, Polygon

    from flats.fit import fire

    facts = out.facts
    if facts is None or not facts.fire_route_tried:
        return out

    def read(
        across: float | None = None,
        gap: float | None = None,
        on: bool = False,
        unclear: bool = False,
        unclear_ft: float | None = None,
    ) -> Screened:
        was = (
            facts.fire_route_wide_ft, facts.fire_wide_gap_ft, facts.fire_on_state_road,
            facts.fire_road_unclear, facts.fire_route_unclear_ft,
        )
        if (across, gap, on, unclear, unclear_ft) == was:
            return out
        new = dataclasses.replace(
            facts,
            fire_route_wide_ft=across,
            fire_wide_gap_ft=gap,
            fire_on_state_road=on,
            fire_road_unclear=unclear,
            fire_route_unclear_ft=unclear_ft,
        )
        result = screen(out.rules, new, out.design, out.fit, policy=policy, relief=relief, config=out.config)
        shadow = _if_signed(
            out.rules, new, out.design, out.fit, result, policy=policy, relief=relief, config=out.config
        )
        return dataclasses.replace(out, screening=result, signed=shadow, facts=new)

    def within(route: float | None) -> bool:
        return route is not None and route <= limit

    reaches = within(facts.fire_route_ft)
    if not reaches and (within(facts.fire_route_freed_ft) or within(facts.fire_route_row_ft)):
        return read()
    drawing = out.drawing or {}
    ring = drawing.get("building")
    if not (
        roads is not None
        and lot.edges is not None
        and drawing.get("fits")
        and ring
        and len(ring) >= 4
        and lot.lot_geom is not None
    ):
        return read()
    tree, geoms = roads[0], np.asarray(roads[1], dtype=object)
    if tree is None or not len(geoms):
        return read()
    public = _public_street_lines(lot)
    if not public:
        return read()
    mids = shapely.points([((x1 + x2) / 2.0, (y1 + y2) / 2.0) for x1, y1, x2, y2 in public])
    gaps = shapely.distance(mids, geoms[tree.nearest(mids)])
    wide = [(line, float(gap), mid) for line, gap, mid in zip(public, gaps, mids) if gap > fire.MAX_GAP_FT]
    if not wide:
        return read()
    state_tree, state_geoms = (None, None) if state is None else (state[0], np.asarray(state[1], dtype=object))

    def on_highway(pts: np.ndarray, truck: np.ndarray) -> np.ndarray:
        if state_tree is None or not len(state_geoms):
            return np.zeros(len(pts), dtype=bool)
        return shapely.distance(pts, state_geoms[state_tree.nearest(pts)]) <= truck + STATE_ROAD_SAME_FT

    def outward(line: tuple[float, float, float, float]) -> tuple[float, float] | None:
        """The unit normal of the line on the side off the lot; None where
        the lot lies on both sides of it or neither."""
        x1, y1, x2, y2 = line
        length = math.hypot(x2 - x1, y2 - y1)
        if not length:
            return None
        nx, ny = (y2 - y1) / length, -(x2 - x1) / length
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        one = lot.lot_geom.contains(Point(mx + nx, my + ny))
        other = lot.lot_geom.contains(Point(mx - nx, my - ny))
        if one == other:
            return None
        return (-nx, -ny) if one else (nx, ny)

    def divided(line: tuple[float, float, float, float], normal: tuple[float, float]) -> bool:
        """Whether a second truck-road centre line runs close beyond the
        first one square out of the line."""
        x1, y1, x2, y2 = line
        far = FIRE_WIDE_ROAD_REACH_FT + FIRE_DIVIDED_FT
        found = 0
        for at in FIRE_RAY_SAMPLES:
            px, py = x1 + at * (x2 - x1), y1 + at * (y2 - y1)
            start = Point(px, py)
            ray = LineString([(px, py), (px + far * normal[0], py + far * normal[1])])
            hits = sorted(
                x.distance(start) for x in (ray.intersection(geoms[j]) for j in tree.query(ray)) if not x.is_empty
            )
            if hits and hits[0] <= FIRE_WIDE_ROAD_REACH_FT:
                found += any(FIRE_SAME_ROAD_FT < d - hits[0] <= FIRE_DIVIDED_FT for d in hits[1:])
        return found >= FIRE_RAY_MIN_HIT

    # Each wide-road line: itself, the way it faces, and whether the road it
    # faces is told from a freeway. A line whose outward side cannot be
    # told is given no engine past 50 ft.
    every = [LineString([(x1, y1), (x2, y2)]) for (x1, y1, x2, y2), _, _ in wide]
    faced = [(geom, outward(line)) for geom, (line, _, _) in zip(every, wide)]
    marked = [(geom, normal, divided(line, normal)) for (geom, normal), (line, _, _) in zip(faced, wide) if normal]
    clear = [(geom, normal) for geom, normal, split in marked if not split]
    murky = [(geom, normal) for geom, normal, _ in marked]
    split_lines = [geom for geom, _, split in marked if split]
    beyond = fire.point_offset(*roads, max_gap_ft=FIRE_WIDE_ROAD_REACH_FT)

    def reading(across: list, without: list, note: dict | None = None) -> Any:
        """The code's reading, with the engine also stood past 50 ft on the
        road each line of ``across`` faces, and never on a state highway
        along a line of ``without``."""

        def offset(points: np.ndarray) -> np.ndarray:
            base = np.asarray(strict(points), dtype=float)
            if not len(points):
                return base
            pts = shapely.points(points)
            ends = shapely.get_coordinates(shapely.shortest_line(pts, geoms[tree.nearest(pts)])).reshape(-1, 2, 2)
            way = ends[:, 1] - ends[:, 0]
            truck = np.hypot(way[:, 0], way[:, 1])
            highway = on_highway(pts, truck)
            got = base.copy()
            if across:
                far = np.asarray(beyond(points), dtype=float)
                for geom, (nx, ny) in across:
                    add = (
                        (shapely.distance(pts, geom) <= STATE_ROAD_SAME_FT)
                        & ~np.isfinite(base)
                        & np.isfinite(far)
                        & (way[:, 0] * nx + way[:, 1] * ny >= FIRE_FACED_COS * truck)
                    )
                    if not add.any():
                        continue
                    got = np.where(add, np.minimum(got, far), got)
                    if note is not None:
                        i = int(np.flatnonzero(add)[np.argmin(truck[add])])
                        if note.get("gap") is None or truck[i] < note["gap"]:
                            note.update(gap=float(truck[i]), state=bool(highway[i]))
            for geom in without:
                drop = (shapely.distance(pts, geom) <= STATE_ROAD_SAME_FT) & highway & np.isfinite(base)
                got = np.where(drop, math.inf, got)
            return got

        return offset

    building = Polygon(ring)

    def route(offset: Any) -> float | None:
        return fire.route_ft(building, lot.lot_geom, streets, offset, lot.searches.hose(lot.lot_geom, streets))

    if reaches:
        # Does the code's reading rest on a state highway along a wide-road
        # line? Without those standing places it still reaches: nothing to
        # say.
        if state_tree is None or within(route(reading([], every))):
            return read()
        if split_lines and not within(route(reading(clear, split_lines))):
            return read(unclear=True)
        named = [gap for (_, gap, mid) in wide if on_highway(np.asarray([mid]), np.asarray([gap]))[0]]
        return read(gap=min(named or [gap for _, gap, _ in wide]), on=True)
    if not marked:
        return read()
    note: dict[str, Any] = {}
    across = route(reading(clear, split_lines, note)) if clear else None
    if within(across):
        return read(across=across, gap=note.get("gap"), on=bool(note.get("state")))
    if split_lines:
        murky_ft = route(reading(murky, []))
        if within(murky_ft):
            return read(unclear=True, unclear_ft=murky_ft)
    return read()


#: Degrees within which a drawn building's wall is read as standing at one
#: of the fitter's angles (:func:`_drawn_angle`): the rings are rounded to a
#: tenth of a foot, a few hundredths of a degree on the pod's walls.
DRAWN_ANGLE_TOL_DEG = 0.5


def _drawn_angle(s: Screened, fitter: Fitter) -> float | None:
    """The fitter's angle ``s``'s drawing stands its building at, where that
    is not the fit's own (FOLLOWUPS 163); None where it is the fit's, or
    cannot be read.

    The court's turn (:func:`court_turned`) and the maximum front setback's
    search and slide (:func:`front_max_checked`) keep the fit and replace
    only the drawing, so the building shown can stand at another of the
    fitter's angles. The fire retry lists placements at the angle the
    building stands at. The drawn wall as long as the building is across
    (the design's width, or its depth where the fit faces it depth-on) runs
    along the grid's angle (:func:`flats.fit.draw.draw`); the fitter's angle
    nearest it within :data:`DRAWN_ANGLE_TOL_DEG` is the drawing's. A wall
    of neither length -- a tight fit drawn short -- reads nothing, and the
    retry lists at the fit's angle alone, as before."""

    drawing = s.drawing or {}
    ring = drawing.get("building")
    if s.fit.angle_deg is None or not (drawing.get("fits") and ring and len(ring) >= 4):
        return None
    pts = [tuple(p) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    if s.fit.orientation is Orientation.depth_facing:
        across = s.design.footprint.depth_ft
    else:
        across = s.design.footprint.width_ft
    walls = [
        bearing_deg(a[0], a[1], b[0], b[1])
        for a, b in zip(pts, pts[1:] + pts[:1])
        if abs(math.hypot(b[0] - a[0], b[1] - a[1]) - across) <= 1.0
    ]
    if not walls or any(
        bearing_delta(w, s.fit.angle_deg) <= DRAWN_ANGLE_TOL_DEG for w in walls
    ):
        return None
    near = [
        (min(bearing_delta(g.angle_deg, w) for w in walls), g.angle_deg)
        for g in fitter.grids
    ]
    near = [(d, a) for d, a in near if d <= DRAWN_ANGLE_TOL_DEG]
    return min(near)[1] if near else None


def _retry_kept(
    out: Screened,
    here: Screened,
    drawn: dict[str, Any] | None,
    current_building: Any,
    measure: Any,
    limit: float,
    screened: Callable[[Screened, float | None], Screened],
    fire_passed: Callable[[Screening], bool],
    yard: hose_yard.Yard,
    *,
    turned: bool,
    policy: SlackPolicy,
    relief: ReliefPolicy,
) -> Screened | None:
    """``out`` stood at ``drawn``, one placement the fire retry listed
    (:func:`fire_checked`), where the hose reaches it and it keeps every
    other check; None where it is refused.

    ``here`` is ``out`` at the angle the placement was listed at; ``turned``
    says that is the drawing's own angle, not the fit's (FOLLOWUPS 163). A
    placement at the drawing's angle is held to what kept the drawing there
    as well: a court reached down a lane from the street keeps its drive in
    clear (:func:`flats.ingest.flatter._drive_clear`, as the court's turn and
    the maximum front setback's search require), and the move stands the
    court off the alley stretch that is its aisle, or the doors off the
    street, only where the drawing already did."""
    if not drawn or not drawn.get("fits") or drawn.get("building") == current_building:
        return None
    # A move that stands the court in a yard it may not use is
    # refused (Steph 2026-11-08; Milwaukie 12E30CD04700, fire_rp5):
    # the listing already holds none, and this reads the drawing
    # itself on the plan's own yards (:func:`court_yard_lines`) --
    # where the drawing it moves kept the court out. A drawing that
    # already stands its court there (a through lot whose every
    # placement faces one end's yard) trades nothing by the move: the
    # hold (:func:`court_yard_checked`, COURT_FRONT_YARD) reads the
    # drawing kept, as the served-end redraw and the turn for the hose
    # already allow (FOLLOWUPS 68, Portland 1S2E20DB  -04000).
    if yard.refuses(out, drawn):
        return None
    if turned:
        if (
            drawn.get("lane")
            and _lane_in_from_street(out)
            and not _drive_clear(drawn, here, _street_lines(out.lot))
        ):
            return None
        if any(
            held(out, drawn) and not held(out)
            for held in (court_off_stretch, drawn_door_turned)
        ):
            return None
    candidate_route = measure(drawn)
    if candidate_route is None or candidate_route > limit:
        return None
    # Measured where it now stands, as the first drawing was: its
    # distance from each street against the maximum and its share of
    # the frontage (FOLLOWUPS 160). The listing bounds the building's
    # distance from the nearest street only, and the screen holds it
    # to every street the code names.
    candidate = _redrawn(out, drawn, policy=policy, relief=relief)
    candidate = screened(candidate, candidate_route)
    if not fire_passed(candidate.screening) or not fire_passed(candidate.signed):
        return None
    for moved, was in ((candidate.screening, out.screening), (candidate.signed, out.signed)):
        if _kept_checks(moved, _cleared_drawn(moved, was)) != _kept_checks(was):
            return None
    return candidate


def _fire_why(
    s: Screened, lot: QuadfitLot, streets: Sequence[tuple[float, float, float, float]], offset: Any
) -> str:
    """Which input :func:`flats.fit.fire.route_ft` was missing when it
    found no route for ``s``'s drawing."""
    from flats.fit import fire

    drawing = s.drawing or {}
    ring = drawing.get("building")
    if not (drawing.get("fits") and ring and len(ring) >= 4):
        return "no_building_drawn"
    if lot.lot_geom is None:
        return "no_lot_polygon"
    if not streets:
        return "no_street_lines"
    if offset is not None and not fire.reachable(streets, offset):
        return "no_truck_road_within_50ft"
    return "no_path_to_walls"


#: The angles :func:`_turned_for_fire` draws: every one the fit searched
#: within this many degrees of square to a street, and one in this many
#: beyond. Each angle is a window search, dear on a big lot; a reach missed
#: between them leaves a red standing, never a false green.
TURN_NEAR_DEG = 15.0
TURN_STEP_DEG = 5.0
#: At most this many angles are drawn, nearest square first: on a 7-acre lot
#: each drawing and its route cost half a second, and every reading of the
#: lot (the strip's, the slope's) turns again.
TURN_MAX = 24

def _turned_for_fire(
    s: Screened,
    fitter: Fitter,
    measure: Any,
    route: float | None,
    limit: float,
    yard: hose_yard.Yard,
    *,
    street: tuple[tuple[float, float, float, float], ...] | None = None,
    keep: Callable[[dict[str, Any]], bool] | None = None,
) -> tuple[Screened, float | None]:
    """``s`` drawn at the angle the hose reaches soonest, and that route
    (FOLLOWUPS 39, Steph 2026-10-04).

    The drawing stands the building at the fit's angle -- the one with the
    most room -- and the route is measured from there. Where it misses, the
    same building, orientation and court are drawn at the other angles the
    fit searched (the fitter's grids: only the angles the code allows), each
    nearest the street -- nearest square to a street first; every angle
    within :data:`TURN_NEAR_DEG` of square, one in :data:`TURN_STEP_DEG`
    beyond, at most :data:`TURN_MAX` of them -- and the first route within ``limit`` is kept, else the
    shortest that beats ``route``. Only a drawing whose room holds the building and its court on
    ground counts (``measure``), so the placement kept is one the fit would
    have passed: a red lifted, never a green invented. ``street`` is the
    fronts a truck can reach where the caller narrowed them. ``keep`` refuses
    a drawing the caller will not take (:func:`fire_checked`: one that fails
    a drawn-plan check the plan did not, FOLLOWUPS 160).
    """
    if s.fit.angle_deg is None:
        return s, route
    square = [normalize(b + turn) for b in s.lot.front_bearings for turn in (0.0, 90.0)]

    def off(angle: float) -> float:
        d = min((abs(angle - a) % 180.0 for a in square), default=0.0)
        return min(d, 180.0 - d)

    def tried(angle: float) -> bool:
        # Every angle near square to a street; every TURN_STEP_DEG beyond.
        step = angle / TURN_STEP_DEG
        return off(angle) <= TURN_NEAR_DEG or math.isclose(step, round(step), abs_tol=1e-6)

    angles = sorted(
        (a for a in {g.angle_deg for g in fitter.grids}
         if tried(a) and not math.isclose(a, s.fit.angle_deg, abs_tol=1e-6)),
        key=lambda a: (off(a), a),
    )[:TURN_MAX]
    best: tuple[float, dict[str, Any]] | None = None
    # A turn may not stand the court in a yard the drawing kept it out of
    # (Steph 2026-11-08): on a through lot the court behind faces the far
    # street at some angles.
    for angle in angles:
        turned = dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=angle))
        drawn = drawing_for(turned, fitter, street=street)
        if yard.refuses(s, drawn):
            continue
        got = measure(drawn) if drawn and drawn.get("fits") else None
        if got is not None and keep is not None and not keep(drawn):
            # Fails a check measured on the drawn plan that the plan did
            # not: past the maximum front setback (FOLLOWUPS 160).
            continue
        if got is not None and (best is None or got < best[0]):
            best = (got, drawn)
            if got <= limit:
                break
    if best is None or (route is not None and best[0] >= route):
        return s, route
    return dataclasses.replace(s, drawing=best[1]), best[0]


def with_steep(lot: QuadfitLot, terrain: Any) -> QuadfitLot:
    """``lot`` with its ground too steep to build or park on measured and
    taken off (FOLLOWUPS 38; Steph 2026-10-04: "slope-based lot
    elimination should happen before pod placement").

    The part of the taxlot steeper than ``steep_over_pct``
    (``flats/config/slope.yaml``), read by :meth:`flats.fit.slope.Terrain.
    steep`, rides on the lot as :attr:`QuadfitLot.steep` and comes off the
    envelope and the court's ground (:func:`envelope_for`), so the fit is
    searched on the flat ground alone; its area and the model that read it
    ride in the facts. The second reading of the lot (:func:`drive_reading`)
    is the same ground and takes the same cut. A lot no model covers, or no
    ``terrain``, is returned as it came.

    The same reading counts the ground over each grade a city's net acre
    deducts (:data:`flats.rules.net_area.SLOPES`) into the lot's measured
    deductions -- on the 1 m model only, and only beside the overlays s5o
    measured, so a lot with no measured deductions stays without.
    """
    if terrain is None or lot.lot_geom is None:
        return lot
    ruled = slope_rules()
    got = terrain.steep(
        lot.lot_geom,
        ruled.steep_over_pct,
        min_bank_ft=ruled.min_bank_ft,
        areas_over=tuple(NET_SLOPES.values()),
    )
    if got is None:
        return lot
    steep = got.geom if got.sqft > 0 else None
    over = {key: round(got.areas[at], 1) for key, at in NET_SLOPES.items() if at in got.areas}

    def cut(one: QuadfitLot) -> QuadfitLot:
        net = one.facts.net_deductions
        if net is not None and got.source == ONE_M and over:
            net = {**net, **over}
        facts = dataclasses.replace(
            one.facts, steep_sqft=round(got.sqft, 1), steep_source=got.source,
            net_deductions=net,
        )
        return dataclasses.replace(one, steep=steep, facts=facts)

    second = None if lot.second is None else cut(lot.second)
    return dataclasses.replace(cut(lot), second=second)


def _coarse_blocked(s: Screened, lot: QuadfitLot) -> bool:
    """Whether steep ground read on the coarse 10 m model alone is what
    eliminated this plan (:attr:`LotFacts.steep_blocks`), where the coarse
    model may not make a lot RED (``coarse_red_is_closer_look``)."""
    return (
        slope_rules().coarse_red_is_closer_look
        and s.facts is not None
        and s.facts.steep_blocks
        and lot.steep is not None
        and lot.facts.steep_source == TEN_M
    )


def unconfirmed_steep(lot: QuadfitLot) -> QuadfitLot:
    """``lot`` with the steep ground the coarse 10 m model read left on it,
    and that said in its facts (:attr:`LotFacts.steep_unconfirmed`).

    Steph 2026-10-07: a lot the coarse map's steep ground eliminates is
    "yellow with flag. 7 severity" -- a 10 m cell is wider than the ground
    it would take off, and the coarse map never makes a lot RED alone
    (``coarse_red_is_closer_look``). So the lot is screened without the
    cut: RED only on what else it misses, and flagged SLOPE-STEEP-COARSE
    for the 1 m lidar or a survey to settle. Its second reading
    (:func:`drive_reading`) is screened on its own.
    """
    facts = dataclasses.replace(lot.facts, steep_unconfirmed=True)
    return dataclasses.replace(lot, steep=None, facts=facts, second=None)


def _fit_short(s: Screened) -> float | None:
    """How far the plan's fit fell short, in feet; None where it was met."""
    for c in s.screening.checks:
        if c.check in ("fit_ft", STEEP_GROUND) and c.verdict is CheckVerdict.fails:
            return c.shortfall
    return None


#: The steep ground takes the blame for a fit the lot misses without it too
#: once it is most of the miss: the shortfall on the flat ground more than
#: this many times the shortfall on the whole lot (FOLLOWUPS 49(e)).
STEEP_SHARE = 2.0


def _fit_missed(s: Screened) -> bool:
    """Whether the plan missed its fit -- :data:`STEEP_GROUND` is the same
    miss, named for the slope that caused it (:func:`slope_checked`)."""
    return any(
        c.check in ("fit_ft", STEEP_GROUND) and c.verdict is CheckVerdict.fails
        for c in s.screening.checks
    )


def _drive_ground(lane: Any, court: Any, lot: QuadfitLot, terrain: Any, *, side: bool = False) -> dict[str, Any]:
    """What the ground along the drawn drive says (screen._drive_grade; lane
    drive-grade 2026-12-10, after oldcards-hbt 2026-12-04, which graded the
    lane alone): the drive's centreline from the lot's street line to the
    court (:func:`flats.fit.drive_grade.drive_line` -- the lane runs on
    straight across the front yard to the street), its profile off the 1 m
    model, and its steepest run as ``drive_grade_pct``. Where the 1 m model
    misses the drive, the plane under it off the 10 m model alone
    (rulings.yaml 2026-09-03-coarse-elevation-may-grade-green); a plane the
    1 m model answered while its profile could not be read, or a drive whose
    line cannot be drawn, is tried and unread (held). ``side``: ``lane`` is a
    moved side-street drive, which says its own line
    (:func:`flats.ingest.side_drive.centreline`)."""
    from shapely.geometry import Polygon

    from flats.fit import drive_grade as dg
    from flats.fit.slope import FT_PER_M, TEN_M
    from flats.fit.slope import load_rules as slope_rules

    out: dict[str, Any] = {
        "drive_grade_pct": None, "drive_grade_tried": True, "drive_profile": None, "drive_cross_pct": None,
    }
    if side:
        got = side_drive.centreline(lane)
    else:
        court_poly = Polygon(court) if court and len(court) >= 4 else None
        got = dg.drive_line(Polygon(lane), court_poly, lot.lot_geom)
    if got is None:
        return out
    line, width = got
    prof = terrain.profile(line, width)
    plane = terrain.grade([line.buffer(width / 2.0, cap_style="flat")])
    if prof is not None:
        out["drive_profile"] = prof
        out["drive_grade_pct"] = dg.steepest(prof, slope_rules().run_m * FT_PER_M)
        along = dg.average(prof)
        if plane is not None and along is not None:
            # The plane's fall less its fall along the drive: the fall across
            # it (a note, DRIVE-CROSS-SLOPE; coordinator call 2026-12-10).
            out["drive_cross_pct"] = math.sqrt(max(plane.pct**2 - along**2, 0.0))
        return out
    if plane is not None and plane.source == TEN_M:
        out["drive_grade_pct"] = float(plane.pct)
    return out


def slope_checked(
    s: Screened,
    lot: QuadfitLot,
    terrain: Any,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
) -> Screened:
    """``s`` re-screened with what the slope did to it (FOLLOWUPS 38).

    First, whether the steep ground is what eliminated the lot
    (:attr:`LotFacts.steep_blocks`): the plan missed its fit on the flat
    ground (:func:`with_steep` took the rest off), and either that ground
    cannot hold even the building's footprint where the lot without the
    cut could -- Steph's test, "see if there's even enough land for the
    pod. If no, don't check pod placement" -- or the same lot screened with
    the steep ground left on does not miss, or misses by less than half as
    much (:data:`STEEP_SHARE`; FOLLOWUPS 49(e): 2.5 ft short on the whole
    lot and 63 ft on its flat ground is a hillside, not a variance). Then
    the miss is the slope's and is named so
    (:data:`flats.score.screen.STEEP_GROUND`); otherwise the lot was too
    tight anyway and the fit keeps the blame.

    Second, the fall across the ground the drawn plan's building and court
    stand on (:meth:`flats.fit.slope.Terrain.grade`), only where the drawing
    holds both -- a drawing that fell short shows the shortfall, not a pad;
    one the fit passed tight holds both (FOLLOWUPS 45, :func:`_tight_ft`).
    No model under the pad: tried, unobserved. Without ``terrain`` nothing
    is measured and ``s`` comes back as it came.
    """
    from shapely.geometry import Polygon

    if terrain is None or s.facts is None:
        return s
    facts = s.facts
    if lot.steep is not None and not lot.steep.is_empty and _fit_missed(s):
        flat = s.envelope.sqft if s.envelope is not None else 0.0
        need = s.design.ground_sqft
        bare = dataclasses.replace(lot, steep=None, second=None)
        whole = envelope_for(bare, s.rules).sqft
        if flat < need <= whole:
            facts = dataclasses.replace(facts, steep_blocks=True)
        elif whole >= need:
            (alt,) = _screen_lot_once(
                bare, [s.design], rules=rules, policy=policy, relief=relief,
                step_deg=step_deg, roads=roads, bound=False, fit_only=True,
            )
            whole_short, flat_short = _fit_short(alt), _fit_short(s)
            if whole_short is None or (
                flat_short is not None and flat_short > STEEP_SHARE * whole_short
            ):
                facts = dataclasses.replace(facts, steep_blocks=True)
    drawing = s.drawing or {}
    ring = drawing.get("building")
    if drawing.get("fits") and ring and len(ring) >= 4:
        pads = [Polygon(ring)]
        court = drawing.get("court")
        if court and len(court) >= 4:
            pads.append(Polygon(court))
        got = terrain.grade(pads)
        facts = dataclasses.replace(
            facts,
            # Unrounded: the band is read off this figure, and 5.004 rounded
            # to 5.0 would pass a green line it is over.
            site_grade_pct=None if got is None else float(got.pct),
            site_grade_source=None if got is None else got.source,
            site_grade_tried=True,
        )
        lane = drawing.get("lane") or drawing.get("drive")
        if lane and len(lane) >= 4:
            facts = dataclasses.replace(facts, **_drive_ground(lane, court, lot, terrain, side=not drawing.get("lane")))
    if facts is s.facts:
        return s
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


#: How far past the envelope's street edge the court beside the building may
#: start and still be the drive in from the street: a few grid cells and the
#: sampling step along the street line (:data:`flats.fit.draw.STREET_STEP_FT`).
BESIDE_REACH_TOL_FT = 3.0


def _beside_drawn(
    here: QuadfitLot,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
) -> Any:
    """The plan with its court beside the building, drawn where the lot page
    draws it (nearest the street), or None where it cannot be drawn."""
    if here.edges is None:
        return None
    facts = here.facts
    beside = side_court(
        design, got, facts.alley, corner=facts.corner, frontage_ft=facts.cap_frontage_ft
    )
    beyond = None if beside is None else _beside_beyond(
        beside, fit.required_ft, got, env.rear_cut_ft, lot_width_ft=facts.lot_width_ft
    )
    if beside is None or beyond is None or math.isinf(beyond):
        return None
    return draw(
        fitter,
        fit,
        width_ft=design.footprint.width_ft,
        depth_ft=design.footprint.depth_ft,
        lane_ft=0.0,
        court_depth_ft=0.0,
        court_beyond_ft=beyond,
        street=_street_lines(here),
        side_streets=_side_street_lines(here),
        beside_band_ft=beside.band_ft,
        beside_len_ft=beside.length_ft,
        flank_gap_ft=design.flank_reserve_ft,
    )


def beside_reaches_street(
    here: QuadfitLot,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
) -> bool:
    """Whether the court beside the building (FOLLOWUPS 4(a)) starts at the
    envelope's street edge, so that its aisle is the drive in from the street.

    The search that found the fit asks only for a rectangle at the street's
    directions, anywhere on the envelope; on an L-shaped lot, or behind a flag
    lot's pole, the only such room can stand far back from the street with
    nothing to reach it. The plan is drawn nearest the street (the drawing
    tries every window that fits); where even that court starts further from
    the front lines than the envelope does, plus :data:`BESIDE_REACH_TOL_FT`,
    no window reaches the street. No lot polygon, no front lines, or no
    drawing: not shown to reach, so not taken.
    """
    import shapely

    if here.edges is None or env.geom is None:
        return False
    fronts = [shapely.LineString([(x1, y1), (x2, y2)]) for x1, y1, x2, y2 in _street_lines(here)]
    if not fronts:
        return False
    drawn = _beside_drawn(here, design, got, fit, fitter, env)
    if drawn is None or drawn.court is None:
        return False
    edge = max(env.geom.distance(f) for f in fronts)
    return min(drawn.court.distance(f) for f in fronts) <= edge + BESIDE_REACH_TOL_FT


def outdoor_square(
    here: QuadfitLot,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
) -> float | None:
    """The largest outdoor square this plan leaves on the lot, in feet
    (FOLLOWUPS 7(b); :mod:`flats.fit.outdoor`), or None where it cannot be
    measured.

    The plan is drawn the way the lot page draws it -- building at the street
    end, lane beside it, the court's stalls and aisle behind the standoff --
    and the ground left is the lot less the front setback, those shapes and
    every overlay carve. A court reached across a side yard (a side street or
    a side alley) has a drive the drawing does not place, so its whole depth
    band is taken, lot line to lot line. None, leaving the shape unobserved,
    where there is no lot polygon or front line, the front setback is
    unstated, the drawing finds no room for the plan, or a side-fed court
    stands as a column.
    """
    side = got.get("open_space_min_dimension_ft")
    if side is None or here.lot_geom is None or here.edges is None:
        return None
    front_ft = _yard(got, "setback_front_ft")
    street = tuple((e.x1, e.y1, e.x2, e.y2) for e in here.edges.of_class(EdgeClass.front))
    if front_ft is None or not street:
        return None
    facts = here.facts
    alley, corner = facts.alley, facts.corner
    fix = _fix(fit)
    across = court_across(design, got, alley, corner=corner, fix=fix)
    # A court reached across a side yard (a side street or a side alley):
    # the drive's line is not drawn, so the court's whole depth band is
    # paved from lot line to lot line. A column along a side alley is its
    # own drive and stays unmeasured.
    side_drive = bool(
        design.parking.parks and across.stalls and not across.lane_ft and not facts.alley_at_rear
    )
    if fit.beside:
        # A court BESIDE the building (FOLLOWUPS 4(a)): its aisle is the
        # drive in from the street, so the building and that band are all
        # the plan paves -- drawn where the lot page draws them, never as a
        # court behind the building the plan does not have.
        drawn = _beside_drawn(here, design, got, fit, fitter, env)
        if drawn is None or drawn.court is None:
            return None
        return _largest_left(here, got, side, street, front_ft, fit, [(drawn.building, drawn.court)])
    if side_drive and fit.column:
        return None
    drawn = _court_drawn(here, design, got, fit, fitter, env, street)
    if drawn is None:
        return None
    # A plan the fit passed only on the tolerance draws a room a cell or so
    # short (``drawn.fits`` False): its shapes still stand where the plan
    # does, and whatever they overhang is taken off the ground all the same.
    # The column's side of the room is not drawn: the whole court band goes.
    plans = [(drawn.building, p) for p in drawn.paved] or [
        (drawn.building, drawn.lane, drawn.court, _column_way(here, fit, drawn.court))
    ]
    if fit.court_across_ft is not None and alley_stretch(here, design, got, env, fit) is not None:
        # An L court backing into the rear alley (FOLLOWUPS 281) may stand
        # well off it: the ground its cars cross is paved like the stalls.
        way = _swept_out(drawn.court, [line for run in _aisle_runs(here) for line in run])
        plans = [(*p, way) for p in plans]
    return _largest_left(here, got, side, street, front_ft, fit, plans)


def _column_way(here: QuadfitLot, fit: Fit, court: Any) -> Any:
    """The ground the cars of a column along the REAR alley cross from their
    stalls to it: the drawn column swept straight out to the alley, past the
    lot line (the lot clips it). Vehicle area like the stalls, so no outdoor
    square stands on it. None for any other plan."""
    if not (fit.column and here.facts.alley_endwise):
        return None
    return _swept_out(court, _column_lines(here))


def _swept_out(court: Any, alley: Sequence[tuple[float, float, float, float]]) -> Any:
    """``court`` and the ground straight out from it to the ``alley`` lines,
    past the lot line: what its cars drive over. None for no court."""
    if court is None or court.is_empty:
        return None
    import shapely
    from shapely import affinity

    lines = shapely.MultiLineString([((x1, y1), (x2, y2)) for x1, y1, x2, y2 in alley])
    ring = list(court.exterior.coords)
    mid = court.centroid
    best = None
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        # Straight out of each side in turn: the side whose own middle lies
        # nearest the alley is the one the cars leave by.
        side = shapely.Point((ax + bx) / 2, (ay + by) / 2)
        out = math.hypot(side.x - mid.x, side.y - mid.y)
        if out <= 1e-6 or math.hypot(bx - ax, by - ay) <= 1e-6:
            continue
        dx, dy = (side.x - mid.x) / out, (side.y - mid.y) / out
        hits = shapely.LineString(
            [(side.x, side.y), (side.x + dx * COLUMN_WAY_FT, side.y + dy * COLUMN_WAY_FT)]
        ).intersection(lines)
        far = side.distance(hits) if not hits.is_empty else math.inf
        if best is None or far < best[0]:
            best = (far, dx, dy)
    if best is None:
        return None
    if math.isinf(best[0]):
        # No side of it faces the alley: the way out is anyone's guess, so
        # nothing within reach of the column is called garden.
        return court.buffer(COLUMN_WAY_FT)
    _, dx, dy = best
    reach = affinity.translate(court, dx * COLUMN_WAY_FT, dy * COLUMN_WAY_FT)
    return shapely.unary_union([court, reach]).convex_hull


#: How far a column's way out is swept toward its alley: past any lot line.
COLUMN_WAY_FT = 400.0


def _court_drawn(
    here: QuadfitLot,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
    street: tuple[tuple[float, float, float, float], ...],
) -> Any:
    """The plan drawn with its pavement (:attr:`flats.fit.draw.Drawing.paved`
    and ``rows``): building at the street end, lane beside it, the court's
    stalls and aisle behind the standoff, for :func:`outdoor_square` and
    :func:`parking_frontage`. A court reached across a side yard (a side
    street or a side alley, no lane) is a side drive. None where the
    drawing finds no room."""
    facts = here.facts
    alley, corner = facts.alley, facts.corner
    fix = _fix(fit)
    across = court_across(design, got, alley, corner=corner, fix=fix)
    side_drive = bool(
        design.parking.parks and across.stalls and not across.lane_ft and not facts.alley_at_rear
    )
    if fit.column:
        column = side_column(design, got, alley)
        court = column[0] if column is not None else 0.0
    else:
        court = court_depth(design, got, alley, corner=corner, fix=fix)[0]
    gap = design.parking.building_gap_ft
    if (stated := got.get("parking_building_buffer_ft")) is not None:
        gap = max(gap, float(stated))
    return here.searches.drawn(
        draw,
        fitter,
        fit,
        width_ft=design.footprint.width_ft,
        depth_ft=design.footprint.depth_ft,
        lane_ft=across.lane_ft,
        court_depth_ft=court,
        court_beyond_ft=_court_beyond_rear(
            design,
            got,
            env.rear_cut_ft,
            alley,
            column=fit.column and court > 0,
            corner=corner,
            fix=fix,
            lot_width_ft=facts.lot_width_ft,
        ),
        street=street,
        side_streets=_side_street_lines(here),
        paved_across_ft=None if fit.column else max(across.width_ft, across.lane_ft),
        gap_ft=gap,
        side_drive=side_drive,
        flank_gap_ft=design.flank_reserve_ft,
        # An L with no lane stands where its rear alley is (FOLLOWUPS 281).
        stretch=(
            alley_stretch(here, design, got, env, fit) if fit.court_across_ft is not None else None
        ),
        **_column_draw(design, got, alley, fit, here),
    )


def street_line_min_ft(edges: LotEdges | None) -> float | None:
    """The shortest of the lot's streets, in feet: each street's run of
    street lot line, corner to corner (:func:`flats.fit.frontage.street_chains`,
    alleys excluded). None where the lot has no edges or no street line.
    :attr:`flats.score.screen.LotFacts.street_line_min_ft`."""
    if edges is None:
        return None
    chains = street_chains(edges)
    if not chains:
        return None
    return min(sum(e.length_ft for e in chain) for chain in chains)


def street_lines_ft(edges: LotEdges | None) -> tuple[float, ...]:
    """Every one of the lot's streets, in feet, as :func:`street_line_min_ft`
    measures them, in :func:`flats.fit.frontage.street_chains` order.
    Empty where the lot has no edges or no street line.
    :attr:`flats.score.screen.LotFacts.street_lines_ft`."""
    if edges is None:
        return ()
    return tuple(sum(e.length_ft for e in chain) for chain in street_chains(edges))


def stub_frontage_of(
    row: Mapping[str, Any], edges: LotEdges | None
) -> tuple[tuple[float, float], ...] | None:
    """The lot's streets less their lines that abut a street end, as
    :func:`flats.geom.stub_end.street_lines_off_end_ft` reads them from the
    row's ``stub_ends_json`` (:func:`iter_rows`) and s4's ``fronts_cul_de_sac``.
    None where the lot has no edges or the ends were not measured.
    :attr:`flats.score.screen.LotFacts.street_lines_off_end_ft`."""
    if edges is None:
        return None
    return street_lines_off_end_ft(
        edges.edges,
        street_chains(edges),
        decode_rays(row.get(STUB_ENDS_KEY)),
        cul_de_sac=_is_true(row.get("fronts_cul_de_sac")),
    )


def streets_across_clear(
    edges: LotEdges | None, layer_id: str | None = None, zone: str | None = None
) -> bool:
    """True where the lot has a street and every edge of every street chain
    carries no barred setback: ``across_clear`` (:func:`_across_clear`, no
    street line faces a zone the layer names for its across-the-street
    setback), or, where the lot's place reads it, on a street the TSP ranks
    above Local Service (:func:`flats.geom.access_setback.unbarred`;
    pdx-corner-reads 2026-12-19). False where nothing measured the edges,
    there is no street, or any line is not surely clear -- the side that
    keeps Portland's bar on a drive through that setback.
    :attr:`flats.score.screen.LotFacts.streets_across_clear`."""
    if edges is None:
        return False
    chains = street_chains(edges)
    place = access_setback.place_for(layer_id, zone) if layer_id else None
    return bool(chains) and all(
        access_setback.unbarred(edge, place) for chain in chains for edge in chain
    )


def private_drive_lines_ft(edges: LotEdges | None) -> tuple[float, ...]:
    """Lengths of contiguous lot-line runs quadfit measured on private roads.

    ``Edge.road_private`` is populated from quadfit's road-width reading; it
    is distinct from a city street-class rank, which may not exist for a
    private drive.
    """
    if edges is None or not edges.edges:
        return ()
    ring = edges.edges
    marked = [edge.road_private for edge in ring]
    if not any(marked):
        return ()

    start = next(
        (index for index in range(len(ring)) if marked[index] and not marked[index - 1]),
        0,
    )
    runs: list[float] = []
    length = 0.0
    for offset in range(len(ring)):
        edge = ring[(start + offset) % len(ring)]
        if edge.road_private:
            length += edge.length_ft
        elif length:
            runs.append(length)
            length = 0.0
    if length:
        runs.append(length)
    return tuple(runs)


#: The share of one street's line whose class must be read for the street to
#: carry a class (:func:`street_line_ranks`). A rounded corner is drawn as
#: short chords no centreline runs parallel to, so they read no class; the
#: rest of the street must, and all of it the same.
RANKED_SHARE = 0.8


def street_line_ranks(edges: LotEdges | None) -> tuple[int | None, ...]:
    """Each of the lot's streets' class rank, in the order and on the chains
    :func:`street_lines_ft` measures (:func:`flats.fit.frontage.street_chains`),
    from the street lines' own ranks (:attr:`flats.geom.edges.Edge.street_rank`,
    the city's TSP map). None on a street whose lines read two classes, or
    whose read lines cover less than :data:`RANKED_SHARE` of it: unranked,
    never the quieter reading. :attr:`flats.score.screen.LotFacts.street_line_ranks`."""
    if edges is None:
        return ()
    out: list[int | None] = []
    for chain in street_chains(edges):
        total = sum(e.length_ft for e in chain)
        read = [e for e in chain if e.street_rank is not None]
        ranks = {e.street_rank for e in read}
        covered = sum(e.length_ft for e in read)
        if total > 0 and len(ranks) == 1 and covered >= RANKED_SHARE * total:
            out.append(next(iter(ranks)))
        else:
            out.append(None)
    return tuple(out)


#: A street lot line shorter than this is a chord of a rounded corner or a
#: jog: :func:`street_line_transit` does not let it unread a street the rest
#: of whose lines read no transit.
TRANSIT_CHORD_FT = 15.0


def street_line_transit(edges: LotEdges | None) -> tuple[str | None, ...]:
    """Each of the lot's streets' transit, on the chains and in the order
    :func:`street_lines_ft` measures, from the street lines' own readings
    (:attr:`flats.geom.edges.Edge.street_transit`):

    * ``N`` (no route) only where every line of the street at least
      :data:`TRANSIT_CHORD_FT` long read none -- a route along one stretch of
      the street is a route on it;
    * ``F`` or ``T`` (Beaverton), or ``M`` (a Clackamas major transit street,
      :mod:`flats.geom.major_transit`), where the lines that read one read the
      same and cover :data:`RANKED_SHARE` of the street, and no line read none;
    * None otherwise: unread, which leaves the primary frontage unheld.

    :attr:`flats.score.screen.LotFacts.street_line_transit`."""
    if edges is None:
        return ()
    out: list[str | None] = []
    for chain in street_chains(edges):
        total = sum(e.length_ft for e in chain)
        long = [e for e in chain if e.length_ft >= TRANSIT_CHORD_FT] or list(chain)
        if total > 0 and long and all(e.street_transit == transit_streets.NO_TRANSIT for e in long):
            out.append(transit_streets.NO_TRANSIT)
            continue
        read = [
            e
            for e in chain
            if e.street_transit in (transit_streets.FREQUENT, transit_streets.TRANSIT, major_transit.MAJOR)
        ]
        states = {e.street_transit for e in read}
        covered = sum(e.length_ft for e in read)
        if (
            total > 0
            and len(states) == 1
            and covered >= RANKED_SHARE * total
            and not any(e.street_transit == transit_streets.NO_TRANSIT for e in chain)
        ):
            out.append(next(iter(states)))
        else:
            out.append(None)
    return tuple(out)


def _same_streets(streets: LotEdges | None, lines_ft: Sequence[float]) -> bool:
    """Whether ``streets`` are the street chains ``lines_ft`` measured, one
    for one and in order (to a tenth of a foot): the drawn building shares
    (:func:`building_frontage`) are then read index for index against the
    lot's streets and their ranks (:attr:`flats.score.screen.LotFacts.street_line_ranks`)."""
    got = street_lines_ft(streets)
    return len(got) == len(lines_ft) and all(abs(a - b) <= 0.1 for a, b in zip(got, lines_ft))


def street_line_max_ft(edges: LotEdges | None) -> float | None:
    """The longest of the lot's streets, in feet, as :func:`street_line_min_ft`
    measures them. :attr:`flats.score.screen.LotFacts.street_line_max_ft`."""
    if edges is None:
        return None
    chains = street_chains(edges)
    if not chains:
        return None
    return max(sum(e.length_ft for e in chain) for chain in chains)


def _code_front(streets: LotEdges, got: ZoneResolution) -> float | None:
    """The street a corner lot fronts by the code's own words where the
    screen named none (a lot s4 did not tier a corner, or one on an alley):
    the narrowest frontage under ``front_lot_line_corner: shortest``
    (Oregon City 17.04.490), as :func:`flats.geom.corner.front_bearings`
    picks it. None -- every street read -- where the lot has one street
    direction, the code leaves the front to a choice, or nobody can say
    which street is the narrower (FOLLOWUPS 361)."""
    if not two_streets(streets.front_bearings) or front_lot_line_rule(got) != "shortest":
        return None
    named = front_line.shortest(streets)
    return None if named.doubt else min(named.bearings, key=lambda b: line_length(streets, b))


def parking_frontage(
    here: QuadfitLot,
    streets: LotEdges | None,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
    *,
    front: float | None = None,
) -> tuple[float, float, float, float] | None:
    """The parking's share of the worst street frontage this plan has, in
    percent, and the longest run of one street it faces, in feet
    (FOLLOWUPS 80(a), 84; :func:`flats.fit.frontage.parking_share`), then
    both at the most the measuring looks allow
    (:func:`flats.fit.frontage.parking_share_bounded`), or None where it
    cannot be measured.

    ``streets`` is the lot's edges as the streets lie, before a reading of
    a through lot renamed its far end the rear: the far street is still a
    street. The plan is drawn as :func:`outdoor_square` draws it. A court
    behind the building faces no street of a one-street lot and reads 0; a
    plan turned along that street stands its court beside the building, facing
    it, and reads what it faces (FOLLOWUPS 319: before it one street was
    answered 0 unmeasured, and 32E08BC00602, 32E06CD00700, 32E07BC06800 and
    32E06DC04400 stood GREEN on 46 to 48 ft of parking in the front yard).
    Where the cap is the front yard's, that is what stands in front of the
    building line (:func:`_frontage_share`), and all it faces at the most: a
    later step may stand the plan on, court first, so a plan whose court is
    behind its building is taken before it. The drawing kept is read by the
    building line alone (:func:`kept_facts`).
    A court beside the building is held to the cap on the way in
    (:func:`flats.score.paper.side_court`); a column along a side alley is
    not measured. None where there is no lot polygon or no drawing.

    Where the zone caps parking "in the front yard" and names one front
    (``parking_area_frontage_front_yard``; Oregon City 17.16.060.D), only the
    streets along the named ``front`` are read: a corner lot's side street
    is the corner side yard (17.04.1530), not the front yard. A through lot
    with no named front keeps both ends, each a front yard (17.08.045.B).
    """
    if here.lot_geom is None or streets is None or fit.beside or fit.column:
        return None
    street: tuple[tuple[float, float, float, float], ...] = ()
    if here.edges is not None:
        street = tuple((e.x1, e.y1, e.x2, e.y2) for e in here.edges.of_class(EdgeClass.front))
    if not street:
        return None
    drawn = _court_drawn(here, design, got, fit, fitter, env, street)
    if drawn is None or not drawn.rows:
        return None
    share = _frontage_share(here.lot_geom, streets, drawn.rows, drawn.building, got, front)
    faced = parking_share_bounded(
        here.lot_geom, streets, drawn.rows, drawn.building, front_deg=_cap_front(streets, got, front)
    )
    if share is None or faced is None:
        return faced
    return share[0], share[1], max(share[2], faced[2]), max(share[3], faced[3])


#: Parking no deeper than this in front of the building line, feet, is level
#: with it: the stored rings and the fit's half-foot tolerance.
FRONT_SLIVER_FT = 0.5


def _frontage_share(
    lot_geom: Any, streets: LotEdges, rows: Sequence[Any], building: Any, got: ZoneResolution, front: float | None
) -> tuple[float, float, float, float] | None:
    """:func:`flats.fit.frontage.parking_share_bounded` of the streets the
    zone's cap reads (:func:`_cap_front`). On a lot with one street, a cap on
    parking "in the front yard" reads the parking nearer the street than the
    building is, and no other: the yard ends at the main building
    (:func:`flats.fit.kept_plan.in_street_yards`). That lot was answered 0
    unmeasured until FOLLOWUPS 319, and a court beside the building and no
    nearer the street than it stays 0 (31E12AD03600)."""
    front_deg = _cap_front(streets, got, front)
    if _one_front_yard(streets, got):
        lines = [(e.x1, e.y1, e.x2, e.y2) for chain in street_chains(streets) for e in chain]
        rows = [kept_plan.in_street_yards(row, lines, building) for row in rows]
        # A sliver as deep as the rings' rounding is a court level with the
        # building, not one in front of it.
        if any(row.buffer(-FRONT_SLIVER_FT / 2).is_empty for row in rows):
            return 0.0, 0.0, 0.0, 0.0
    return parking_share_bounded(lot_geom, streets, rows, building, front_deg=front_deg)


def _front_yard_cap(got: ZoneResolution) -> bool:
    """Whether the zone caps parking "in the front yard" alone, not along
    every street (:func:`parking_frontage`)."""
    return (
        got.get("parking_area_frontage_front_yard") is True
        and got.get("parking_area_frontage_any_street") is not True
    )


def _one_front_yard(streets: LotEdges | None, got: ZoneResolution) -> bool:
    """A front yard's cap (:func:`_front_yard_cap`) on a lot with one street."""
    return streets is not None and _front_yard_cap(got) and len(street_chains(streets)) < 2


def _cap_front(streets: LotEdges, got: ZoneResolution, front: float | None) -> float | None:
    """The one front a cap on parking "in the front yard" reads
    (:func:`parking_frontage`); None where every street is read."""
    if _front_yard_cap(got):
        return front if front is not None else _code_front(streets, got)
    return None


def _rescreened(s: Screened, facts: LotFacts, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s`` screened again on ``facts``, both readings."""
    result = screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = _if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def cap_deferred(s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s``, a plan on a one-street lot over a parking-frontage cap where the
    fit first puts it, with that check left for the drawing kept
    (:func:`cap_settled`).

    Such a lot was answered 0 unmeasured until its first placement was read
    (:func:`parking_frontage`). Read RED there, no other spot was ever tried:
    the steps after it (the hose's, :func:`fire_checked`) stand only a plan
    that passes everything else, and an L or a parallel court was dropped for
    the rectangle's miss (Troutdale 1N3E36DA  -04200: the L turned court first
    takes 74 percent of its 42 ft of street; stood court behind, where the
    hose reaches it too, it is under the half). A cap miss is RED only where
    no placement passes (FOLLOWUPS 189 F4, 319)."""
    streets = getattr(s, "street_edges", None) or s.lot.edges
    if (
        streets is None
        or len(street_chains(streets)) > 1
        or s.facts is None
        or s.facts.parking_frontage_share_pct is None
        or not _frontage_missed(s.signed)
    ):
        return s
    first = tuple(getattr(s.facts, name) for name in _CAP_FACTS)
    waiting = dataclasses.replace(s.facts, **dict.fromkeys(_CAP_FACTS, 0.0))
    return dataclasses.replace(_rescreened(s, waiting, policy=policy, relief=relief), cap_first=first)


#: The facts of :func:`parking_frontage`, in its order.
_CAP_FACTS = (
    "parking_frontage_share_pct",
    "parking_frontage_run_ft",
    "parking_frontage_share_most_pct",
    "parking_frontage_run_most_ft",
)


def cap_settled(s: Screened, *, policy: SlackPolicy, relief: ReliefPolicy) -> Screened:
    """``s`` with the check :func:`cap_deferred` left waiting read on the
    drawing it now has; on its first placement's own figures where the drawing
    gives none. Never left at the 0 it waited on."""
    if s.cap_first is None or s.facts is None:
        return s
    first = dataclasses.replace(s.facts, **dict(zip(_CAP_FACTS, s.cap_first)))
    facts = first if _kept_rows(s) is None else kept_facts(s)
    if facts.parking_frontage_share_pct is None:
        facts = first
    return dataclasses.replace(_rescreened(s, facts, policy=policy, relief=relief), cap_first=None)


def _kept_rows(s: Screened) -> tuple[kept_plan.KeptPlan, tuple[Any, ...], bool] | None:
    """``s``'s drawing read back as its shapes (:mod:`flats.fit.kept_plan`),
    the ways its row of stalls may stand in the court drawn, and whether that
    row may stand anywhere across it (a court fed across a side yard), as
    :func:`_court_drawn` lays the first placement out. None for a court beside
    the building, a column along an alley, or no fitting drawing."""
    if s.fit.beside or s.fit.column or s.facts is None or not s.design.parking.parks:
        return None
    plan = kept_plan.read(s.drawing)
    if plan is None:
        return None
    alley, corner = s.lot.facts.alley, s.lot.facts.corner
    across = court_across(s.design, s.rules, alley, corner=corner, fix=_fix(s.fit))
    band = bool(across.stalls and not across.lane_ft and not s.lot.facts.alley_at_rear)
    gap = s.design.parking.building_gap_ft
    if (stated := s.rules.get("parking_building_buffer_ft")) is not None:
        gap = max(gap, float(stated))
    rows = kept_plan.parking_rows(
        plan, paved_ft=max(across.width_ft, across.lane_ft), gap_ft=gap, whole_band=band
    )
    return (plan, rows, band) if rows else None


def kept_facts(s: Screened) -> LotFacts:
    """``s``'s facts with the ones measured on where the parking and the
    drive stand read again on ``s``'s own drawing (FOLLOWUPS 319): the
    parking's share and run of a street frontage (:func:`parking_frontage`)
    and the street the drive crosses (:func:`drive_street_of`). Only what was
    measured is measured again, by the same measure. ``s.facts`` unchanged
    where neither was, or the drawing holds no court behind its building."""
    facts = s.facts
    if facts is None or (facts.parking_frontage_share_pct is None and facts.drive_street_index is None):
        return facts
    streets = getattr(s, "street_edges", None) or s.lot.edges
    got = _kept_rows(s)
    if got is None or streets is None or s.lot.lot_geom is None:
        return facts
    plan, rows, _ = got
    if facts.parking_frontage_share_pct is not None:
        share = _frontage_share(s.lot.lot_geom, streets, rows, plan.building, s.rules, s.front_deg)
        facts = dataclasses.replace(
            facts,
            parking_frontage_share_pct=None if share is None else share[0],
            parking_frontage_run_ft=None if share is None else share[1],
            parking_frontage_share_most_pct=None if share is None else share[2],
            parking_frontage_run_most_ft=None if share is None else share[3],
        )
    if facts.drive_street_index is not None:
        facts = dataclasses.replace(
            facts,
            drive_street_index=drive_street_crossed(
                s.lot.lot_geom, streets, kept_plan.approach(plan), plan.lane
            ),
        )
    return facts


def _kept_ground(s: Screened, lot: QuadfitLot) -> LotFacts:
    """``s``'s facts with the outdoor square its plan leaves (where the zone
    asks one, :func:`outdoor_square`'s measure) and the share of its street
    yards its plan paves (where the zone caps it, PCC 33.266.120.C.1.b,
    ``portland/33.266/33.266.120.txt#L20-L22``) measured on ``s``'s own
    drawing (FOLLOWUPS 319)."""
    facts = s.facts
    side = s.rules.get("open_space_min_dimension_ft")
    front_cap = s.rules.get("parking_front_yard_max_pct")
    side_cap = s.rules.get("parking_side_street_yard_max_pct") if s.lot.facts.corner else None
    if facts is None or (side is None and front_cap is None and side_cap is None):
        return facts
    here = s.lot
    street = _street_lines(here)
    got = _kept_rows(s)
    if got is None or not street or here.lot_geom is None:
        return facts
    plan, rows, band = got
    plans = kept_plan.paved(plan, rows, whole_band=band, ends=_fed_ends(s, plan, rows) if band else ())
    front_ft = _yard(s.rules, "setback_front_ft")
    if side is not None and front_ft is not None:
        taken: list[tuple[Any, ...]] = list(plans)
        if s.fit.court_across_ft is not None and alley_stretch(
            here, s.design, s.rules, s.envelope, s.fit
        ) is not None:
            way = _swept_out(plan.court, [line for run in _aisle_runs(here) for line in run])
            taken = [(*p, way) for p in plans]
        facts = dataclasses.replace(
            facts,
            outdoor_square_drawn_ft=_largest_left(
                here, s.rules, side, street, front_ft,
                dataclasses.replace(s.fit, angle_deg=plan.angle_deg), taken,
            ),
        )
    if front_cap is not None or side_cap is not None:
        facts = _paved_facts(dataclasses.replace(s, facts=facts), lot, got)
    return facts


def _drawn_row_ft(s: Screened) -> float:
    """The width across the court ``s``'s row of stalls paves."""
    across = court_across(s.design, s.rules, s.lot.facts.alley, corner=s.lot.facts.corner, fix=_fix(s.fit))
    return max(across.width_ft, across.lane_ft)


def _fed_ends(s: Screened, plan: kept_plan.KeptPlan, rows: Sequence[Any]) -> list[Any]:
    """The ground ``s``'s row takes standing at an end of a court fed across a
    side yard, the way out to its side street or alley with it, for each end
    that meets one (:func:`flats.fit.kept_plan.fed_ends`); where the plan
    draws its drive, the row at each end of the places that drive reaches."""
    if s.lot.edges is None:
        return []
    if plan.drive is not None:
        met = [r for r in kept_plan.row_spots(plan, rows, _drawn_row_ft(s)) if r.distance(plan.drive) <= 1.0]
        return [met[0], met[-1]] if met else []
    fed_from = [
        (e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.edges
        if e.alley or e.cls in (EdgeClass.front, EdgeClass.street_side)
    ]
    return kept_plan.fed_ends(plan, rows, s.lot.lot_geom, fed_from, _drawn_row_ft(s))


def _paved_facts(
    s: Screened, lot: QuadfitLot, got: tuple[kept_plan.KeptPlan, tuple[Any, ...], bool]
) -> LotFacts:
    """``s``'s facts with the shares of its front yard and of a corner's
    street-side yard its own drawing paves (:func:`flats.fit.kept_plan.
    yard_paved_pct`): the row of stalls, the lane and the drive drawn, and at
    the most the drive on to the street too. A plan drawn with no lane is
    read on its row alone: its drive is no wider than the one the check
    counts already. Of the ways to stand the row the least paving serves,
    anywhere across a court fed over a side yard, whose drawn width is only
    the room it may stand in."""
    import shapely

    assert s.facts is not None
    plan, rows, band = got
    if band and plan.lane is None:
        rows = tuple(kept_plan.row_spots(plan, rows, _drawn_row_ft(s)))
    edges = s.lot.edges
    run = plan.drive
    if run is None and plan.lane is not None:
        run = shapely.union_all(list(_front_drives(s, lot, s.drawing or {})) or [plan.lane])

    def share(cls: EdgeClass) -> tuple[float | None, float | None]:
        lines = [] if edges is None else [
            (e.x1, e.y1, e.x2, e.y2) for e in edges.of_class(cls) if not e.alley
        ]
        read = [
            v for row in rows
            if (v := kept_plan.yard_paved_pct(s.lot.lot_geom, lines, plan.building, (row, plan.lane, plan.drive), run))
        ]
        return min(read, key=lambda v: v[1]) if read else (None, None)

    front, side = share(EdgeClass.front), share(EdgeClass.street_side)
    return dataclasses.replace(
        s.facts, front_yard_paved_pct=front[0], front_yard_paved_most_pct=front[1],
        side_yard_paved_pct=side[0], side_yard_paved_most_pct=side[1],
    )


def _paving_clear(s: Screened, lot: QuadfitLot, drawn: Mapping[str, Any] | None) -> bool | None:
    """Whether ``s``'s plan drawn as ``drawn`` paves no more of its front yard
    and its street-side yard than the zone lets it, at the most
    (:func:`_paved_facts`); None where nothing measures it."""
    at = dataclasses.replace(s, drawing=drawn)
    got = _kept_rows(at)
    if got is None or s.lot.lot_geom is None:
        return None
    facts = _paved_facts(at, lot, got)
    return all(
        cap is None or most is None or most <= float(cap)
        for cap, most in (
            (s.rules.get("parking_front_yard_max_pct"), facts.front_yard_paved_most_pct),
            (s.rules.get("parking_side_street_yard_max_pct") if s.lot.facts.corner else None,
             facts.side_yard_paved_most_pct),
        )
    )


def paving_placed(
    s: Screened,
    lot: QuadfitLot,
    fitter: Fitter | None,
    terrain: Any,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
) -> Screened:
    """``s`` stood elsewhere where its drawing paves more of a street yard
    than the zone lets vehicle area take (Portland 33.266.120.C.1.b, 40
    percent of the front and 20 of a corner's side; Milwaukie 19.607.1.D) and
    another placement the fit lists does not, as :func:`frontage_placed` does
    for the parking's width. Asked only of a plan GREEN but for that, which
    the cap read on the driveway's width alone (FOLLOWUPS 319). Colours
    nothing itself: :func:`kept_checked` reads the plan that stands."""
    if (
        fitter is None
        or (
            s.rules.get("parking_front_yard_max_pct") is None
            and s.rules.get("parking_side_street_yard_max_pct") is None
        )
        or not _STRIP_PLACING.get()
        or not _green_once_bounded(s)
        or _paving_clear(s, lot, s.drawing) is not False
    ):
        return s
    from flats.ingest.passing_plan import KEEP_MAX
    from flats.ingest.wall_openings import stood_elsewhere

    moved = stood_elsewhere(
        s, lot, fitter, terrain, lambda at, drawn: _paving_clear(at, lot, drawn), rules=rules, policy=policy,
        relief=relief, step_deg=step_deg, roads=roads, keep_max=KEEP_MAX,
    )
    if moved is None:
        return cap_layout_placed(
            s, lot, fitter, terrain, rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
        )
    return dataclasses.replace(moved, slid=True)


def _hose_reaches(
    s: Screened,
    drawn: dict[str, Any],
    lot: QuadfitLot,
    roads: Any,
    *,
    policy: SlackPolicy,
    relief: ReliefPolicy,
) -> bool:
    """Whether the fire hose reaches all round ``s``'s building drawn as
    ``drawn``, by the route :func:`fire_checked` measures. Read with the
    parking-frontage cap left aside: a plan red on it is not measured."""
    facts = dataclasses.replace(
        s.facts,
        **dict.fromkeys(_CAP_FACTS, 0.0),
        fire_route_ft=None,
        fire_route_tried=False,
        fire_route_curb_ft=None,
        fire_route_freed_ft=None,
        fire_route_row_ft=None,
        fire_route_wide_ft=None,
        fire_wide_gap_ft=None,
        fire_on_state_road=False,
        fire_road_unclear=False,
        fire_route_unclear_ft=None,
    )
    at = _rescreened(dataclasses.replace(s, drawing=drawn), facts, policy=policy, relief=relief)
    at = fire_checked(at, lot, roads, policy=policy, relief=relief, fitter=None)
    route = at.facts.fire_route_ft if at.facts is not None else None
    return route is not None and all(b.check != "fire_access_ft" for b in at.signed.binds)


def _frontage_unsaid(s: Screened, drawn: dict[str, Any]) -> bool:
    """:func:`_frontage_clear` at the figure measured, whatever the most it
    allows: the check reads such a plan as a question
    (:attr:`flats.score.screen.CheckVerdict.tolerated`)."""
    return _frontage_clear(s, drawn, most=False)


def _frontage_clear(s: Screened, drawn: dict[str, Any], *, most: bool = True) -> bool:
    """Whether ``s``'s plan drawn as ``drawn`` keeps its parking inside the
    zone's caps on a street frontage (:data:`FRONTAGE_CAPS`), at the most the
    measuring looks allow (``most``) or at the figure measured."""
    facts = kept_facts(dataclasses.replace(s, drawing=drawn))
    share, run = facts.parking_frontage_share_pct, facts.parking_frontage_run_ft
    if most:
        share, run = facts.parking_frontage_share_most_pct, facts.parking_frontage_run_most_ft
    cap, wide = s.rules.get("parking_area_max_frontage_pct"), s.rules.get("parking_area_max_width_ft")
    return (
        share is not None
        and run is not None
        and (cap is None or share <= float(cap))
        and (wide is None or run <= float(wide))
    )


def frontage_placed(
    s: Screened,
    lot: QuadfitLot,
    fitter: Fitter | None,
    terrain: Any,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
) -> Screened:
    """``s`` with the parking a street frontage faces measured on its own
    drawing (:func:`kept_facts`), stood elsewhere first where the drawing
    takes more of a frontage than the code allows, a later step having moved
    it there, and another placement the fit lists does not
    (:func:`flats.ingest.wall_openings.stood_elsewhere`,
    nearest the street first, no worse in anything; rulings.yaml
    ``2026-12-17-judged-at-a-legal-position``; FOLLOWUPS 319).

    The cap was read on the fit's first placement alone. 32E08BC00602 (Oregon
    City R-8) was then turned along its one street, 46 ft of parking in the
    front yard against the 40 ft of 17.16.060.D.1, and stood GREEN on the 0
    its first placement read; 1S126BB04401 (Beaverton RMC) on 33 percent of a
    frontage its shown court takes over half of. Where no placement clears
    it the plan reads the colour the cap gives."""
    if s.facts is None or s.facts.parking_frontage_share_pct is None:
        return s
    waited = s.cap_first is not None
    s = cap_settled(s, policy=policy, relief=relief)
    facts = kept_facts(s)
    missed = not waited and _frontage_missed(s.signed)
    if facts != s.facts:
        s = _rescreened(s, facts, policy=policy, relief=relief)
    # A plan already over the cap where the fit first put it had its tries
    # (:func:`_screen_aisle`): no search is run for it again. One the
    # measuring could not settle there had none and is looked for here
    # (FOLLOWUPS 346), as is one that waited for its drawing
    # (:func:`cap_deferred`).
    if fitter is None or missed or _frontage_clear(s, s.drawing or {}):
        if fitter is not None and _frontage_missed(s.signed):
            # Every spot the fit lists has been tried, never another layout.
            return cap_layout_placed(
                s, lot, fitter, terrain, rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
            )
        return s
    # Only a plan the cap alone holds: another spot opens nothing else. One
    # that waited had its hose read with the cap left aside, so both may hold
    # it where it stands and neither at another spot.
    binds = {b.check for b in s.signed.binds} - set(FRONTAGE_CAPS)
    if binds - ({"fire_access_ft"} if waited else set()):
        return s
    from flats.ingest.wall_openings import stood_elsewhere

    def stands(within: Callable[[Screened, dict[str, Any]], bool]) -> Screened | None:
        def keep(at: Screened, drawn: dict[str, Any]) -> bool:
            return within(at, drawn) and (
                not binds or _hose_reaches(at, drawn, lot, roads, policy=policy, relief=relief)
            )

        return stood_elsewhere(
            s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads, side_fed=True,
        )

    moved = stands(_frontage_clear)
    if moved is None and waited and _frontage_missed(s.signed):
        # None is clear of the cap at the most the measuring allows. One the
        # measuring cannot say misses it is a question, not a miss.
        moved = stands(_frontage_unsaid)
    if moved is None and _frontage_missed(s.signed):
        return cap_layout_placed(
            s, lot, fitter, terrain, rules=rules, policy=policy, relief=relief, step_deg=step_deg, roads=roads,
        )
    return s if moved is None else moved


#: Layouts :func:`cap_layout_placed` reads the doors of, and puts through the
#: whole chain, at most.
CAP_DOORS_MAX = 60
CAP_SCREENED_MAX = 8


def _cap_streets(s: Screened) -> tuple[cap_layouts.Street, ...]:
    """The lot's streets, each with what the zone binds parking to along it
    (:class:`flats.ingest.cap_layouts.Street`)."""
    edges = getattr(s, "street_edges", None) or s.lot.edges
    if edges is None:
        return ()
    kept_behind = {*court_behind_lines(s), *court_yard_lines(s)}
    share, run = (
        None if s.rules.get(name) is None else float(s.rules.get(name))
        for name in ("parking_area_max_frontage_pct", "parking_area_max_width_ft")
    )
    one_yard = _one_front_yard(edges, s.rules) and share is not None
    front = _cap_front(edges, s.rules, s.front_deg)
    out = []
    for chain in street_chains(edges):
        lines = tuple((e.x1, e.y1, e.x2, e.y2) for e in chain if not e.alley)
        if not lines:
            continue
        far = max(lines, key=lambda ln: math.hypot(ln[2] - ln[0], ln[3] - ln[1]))
        capped = not one_yard and (
            front is None or bearing_delta(bearing_deg(*far), front) <= BEARING_CLUSTER_TOL_DEG
        )
        out.append(cap_layouts.Street(
            lines, behind=one_yard or any(ln in kept_behind for ln in lines),
            share_pct=share if capped else None, run_ft=run if capped else None,
        ))
    return tuple(out)


def cap_layout_placed(
    s: Screened,
    lot: QuadfitLot,
    fitter: Fitter | None,
    terrain: Any,
    *,
    rules: RuleSet,
    policy: SlackPolicy,
    relief: ReliefPolicy,
    step_deg: float,
    roads: Any,
) -> Screened:
    """``s``, a plan a parking cap alone fails -- its share or run of a street
    frontage, or of a street yard's paving -- in another layout that keeps
    every such cap (:mod:`flats.ingest.cap_layouts`: the court against another
    wall, its drive straight off its end), put through the whole chain. A lot
    misses a cap only where every layout does (FOLLOWUPS 345).

    The first GREEN layout is taken, or the first that asks nothing ``s`` did
    not, else the first that fails nothing: it stands on a question of its
    own, not on the cap. Where there is none ``s`` stays over its cap: a miss
    where every layout listed was tried, else a question
    (:attr:`flats.score.screen.LotFacts.cap_layout_untried`)."""
    if (
        s.facts is None
        or not _STRIP_PLACING.get()
        or s.fit.beside
        or s.fit.column
        or not (s.drawing or {}).get("fits")
        or {b.check for b in s.signed.binds} - FRONTAGE_CAPS
    ):
        return s
    from flats.ingest.flatter import FRONT_TOL_FT, _max_front_ft
    from flats.ingest.wall_openings import restood

    most = _max_front_ft(s, _street_lines(s.lot))
    doors_ok = not drawn_door_turned(s)
    frontage = s.facts.parking_frontage_share_pct is not None
    paving = s.rules.get("parking_front_yard_max_pct") is not None or (
        s.lot.facts.corner and s.rules.get("parking_side_street_yard_max_pct") is not None
    )

    def keep(at: Screened, drawn: dict[str, Any]) -> bool:
        return (
            not (doors_ok and drawn_door_turned(at, drawn))
            and not court_in_front_yard(at, drawn)
            and (not frontage or _frontage_clear(at, drawn))
            and (not paving or _paving_clear(at, lot, drawn) is True)
        )

    def stands(first: Screened, cand: Screened) -> bool:
        return not cand.signed.binds and {b.check for b in cand.screening.binds} <= {
            b.check for b in first.screening.binds
        }

    def asks(x: Screening) -> set[str]:
        return {f.code for f in x.flags}

    held: Screened | None = None
    asked = tried = 0
    front_max = None if most is None else most + FRONT_TOL_FT
    ground = getattr(fitter, "ground", None)
    found = cap_layouts.candidates(s, _cap_streets(s), front_max, ground)
    whole = found.whole
    if whole and s.lot.facts.corner and side_drive.rank_unread(s):
        # The drive may owe another street than the one tried here.
        every = tuple(line for street in _cap_streets(s) for line in street.lines)
        whole = not cap_layouts.candidates(s, _cap_streets(s), front_max, ground, named=every).spots
    for at, drawn in cap_layouts.plans(s, found.spots, keep):
        if asked >= CAP_DOORS_MAX or tried >= CAP_SCREENED_MAX:
            whole = False
            break
        asked += 1
        clear = terrain is None or foundation_cap.clear_of(
            foundation_cap.facts_of(at, terrain=terrain, **cap_inputs(at))
        )
        if not clear and (held is not None or asked % 10):
            continue
        tried += 1
        # Marked, so the end of the chain proves the way in again.
        got = restood(
            side_drive.marked(dataclasses.replace(s, fit=at.fit)), at, drawn, lot, terrain, rules=rules, policy=policy,
            relief=relief, step_deg=step_deg, roads=roads, accept=stands,
        )
        if got is None:
            continue
        got = dataclasses.replace(got, fit=at.fit, cap_court=got.drawing.get("court"))
        if clear and (got.signed.triage is Triage.green or asks(got.signed) <= asks(s.signed)):
            return got
        held = held or got
    # A layout on a question of its own is better than a miss, not than the
    # question ``s`` stands on.
    over = bool(s.signed.binds) or (paving and _paving_clear(s, lot, s.drawing) is False)
    if not over:
        return s
    if held is not None:
        return held
    return s if whole else _rescreened(
        s, dataclasses.replace(s.facts, cap_layout_untried=True), policy=policy, relief=relief
    )


def kept_checked(
    s: Screened, lot: QuadfitLot, *, policy: SlackPolicy, relief: ReliefPolicy
) -> Screened:
    """``s`` screened on the facts its kept drawing gives, after every step
    that may stand the plan elsewhere (FOLLOWUPS 319): the parking on a street
    frontage and the street the drive crosses (:func:`kept_facts`), the
    outdoor square and the front yard's paving (:func:`_kept_ground`). Each
    was measured, or worked out of the fit's window, on the first placement.

    The two on the ground are asked only of a plan GREEN here or once its fact
    flags are lowered (:func:`_green_once_bounded`): they can only lower it.
    Called before the fact flags are bounded, since it screens the plan
    whole."""
    if s.facts is None:
        return s
    facts = kept_facts(s)
    if facts != s.facts:
        s = _rescreened(s, facts, policy=policy, relief=relief)
    if not _green_once_bounded(s):
        return s
    facts = _kept_ground(s, lot)
    return s if facts == s.facts else _rescreened(s, facts, policy=policy, relief=relief)


def drive_street_of(
    here: QuadfitLot,
    streets: LotEdges | None,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
) -> int | None:
    """The street the drawn driveway crosses, as an index in
    :func:`flats.fit.frontage.street_chains` order of ``streets``
    (:func:`flats.fit.frontage.drive_street_crossed`, FOLLOWUPS 100(a)), or
    None where it cannot be measured: no lot polygon, a court beside the
    building or a column along an alley (no lane is drawn to a street), no
    drawing, or a drive that does not meet one street line alone.

    The plan is drawn as :func:`parking_frontage` draws it, so the drive
    measured is the one on the plan the screen answered.
    """
    if here.lot_geom is None or streets is None or here.edges is None:
        return None
    if not fit.fits or fit.beside or fit.column:
        return None
    street = tuple((e.x1, e.y1, e.x2, e.y2) for e in here.edges.of_class(EdgeClass.front))
    if not street:
        return None
    drawn = _court_drawn(here, design, got, fit, fitter, env, street)
    if drawn is None or drawn.lane is None:
        return None
    return drive_street_crossed(here.lot_geom, streets, drawn.approach, drawn.lane)


def share_band(got: ZoneResolution, streets: LotEdges | None = None) -> float | None:
    """How far from the street line the building counts toward its share of
    the frontage: the maximum front setback, or nearer where the code counts
    only the building "built at the minimum setback" (Canby DCO 16.41.050
    A.1.b, ``building_frontage_band_ft``). None without a maximum: the band
    is unbounded and the share is not measured -- unless the code states the
    band as a number of its own (South Hillsboro's Table 12.65.850-1, 10 or
    15 feet, in zones that state no maximum; FOLLOWUPS 147).

    A band stated as feet past a required setback line (MMC 19.505.3.D.5.c,
    "no further than 10 ft from the required setback line";
    :attr:`flats.rules.model.Value.offset_from`) is measured from each
    street's own required setback. One band is drawn for every street, so a
    lot with more than one street line (``streets``) takes the nearest of
    the setback it is stated past and the street side yard, plus the feet:
    a side street whose yard is shallower than the front's never counts
    building the code would not (clack-gaps-1204). Where that yard is not a
    number here, the share is not measured."""
    band = _yard(got, "setback_front_max_ft")
    if band is None:
        own = got.get("building_frontage_band_ft")
        if isinstance(own, bool) or not isinstance(own, (int, float)) or own <= 0:
            return None
        return _band_past_setback(got, float(own), streets)
    nearer = _yard(got, "building_frontage_band_ft")
    if nearer is not None:
        nearer = _band_past_setback(got, nearer, streets)
        if nearer is None:
            return None
    return band if nearer is None else min(band, nearer)


def _share_streets(
    streets: LotEdges, here: QuadfitLot, got: ZoneResolution, env: Envelope | None
) -> LotEdges:
    """``streets`` with each line carrying the strip its yard gave up to the
    street's widening (:func:`dedicated`), so the building's share of the
    frontage is measured from the line the widened street leaves
    (:func:`flats.fit.frontage.building_runs_bounded`), as
    :func:`front_max_streets` measures the maximum setback (FOLLOWUPS 337).
    Only an envelope FLATS cut gave a strip up; on quadfit's own the line is
    the lot's."""
    if env is None or env.source != "flats" or here.edges is None:
        return streets
    return with_strips(streets, dedicated(here.edges, got, here.zone))


def _band_past_setback(
    got: ZoneResolution, band: float, streets: LotEdges | None
) -> float | None:
    """``band`` as :func:`share_band` draws it on a lot with ``streets``:
    unchanged unless it is stated past a setback line and the lot has more
    than one street line, then nearest the shallowest street yard."""
    held = got.values.get("building_frontage_band_ft")
    plus = getattr(held, "plus_ft", None)
    if getattr(held, "offset_from", None) is None or plus is None:
        return band
    if streets is None or len(street_chains(streets)) <= 1:
        return band
    side = _yard(got, "setback_street_side_ft")
    if side is None:
        return None
    return min(band, side + float(plus))


def building_frontage(
    here: QuadfitLot,
    streets: LotEdges | None,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
) -> tuple[float, ...] | None:
    """The shares of :func:`building_frontage_bounded`, without the bound."""
    measured = building_frontage_bounded(here, streets, design, got, fit, fitter, env)
    return None if measured is None else measured[0]


def building_frontage_bounded(
    here: QuadfitLot,
    streets: LotEdges | None,
    design: Design,
    got: ZoneResolution,
    fit: Fit,
    fitter: Fitter,
    env: Envelope,
) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
    """``(shares, shares at least)`` (FOLLOWUPS 195). The building's share of each street frontage on this plan, percent,
    in :func:`flats.fit.frontage.street_chains` order (FOLLOWUPS 109;
    :func:`flats.fit.frontage.building_runs`), or None where it cannot be
    measured: no lot polygon, no maximum front setback to bound the band,
    or no drawing. The plan is drawn as :func:`outdoor_square` draws it;
    ``streets`` as :func:`parking_frontage` reads them. Where the code takes
    the driveway off the frontage (``building_frontage_less_drive``) the
    drawn lane is what comes off; a court beside the building is drawn with
    no lane, so nothing comes off -- the stricter share.
    """
    if here.lot_geom is None or streets is None or here.edges is None:
        return None
    band = share_band(got, streets)
    if band is None:
        return None
    street = tuple((e.x1, e.y1, e.x2, e.y2) for e in here.edges.of_class(EdgeClass.front))
    if not street:
        return None
    if fit.beside:
        drawn = _beside_drawn(here, design, got, fit, fitter, env)
    else:
        drawn = _court_drawn(here, design, got, fit, fitter, env, street)
    if drawn is None or drawn.building is None or drawn.building.is_empty:
        return None
    lane = drawn.lane if got.get("building_frontage_less_drive") is True else None
    runs = building_runs_bounded(
        here.lot_geom, _share_streets(streets, here, got, env), drawn.building, band, lane=lane
    )
    if not runs:
        return None
    return tuple(pct for pct, _, _ in runs), tuple(least for _, _, least in runs)


def _largest_left(
    here: QuadfitLot,
    got: ZoneResolution,
    side: Any,
    street: tuple[tuple[float, float, float, float], ...],
    front_ft: float,
    fit: Fit,
    plans: list[tuple[Any, ...]],
) -> float:
    """The largest square left by the best-placed of ``plans`` (each
    the shapes one placement of the plan takes off the lot)."""
    need = got.get("open_space_min_sqft")
    need = float(need) if need is not None else float(side) ** 2
    angles = tuple(a for a in (fit.angle_deg, *map(normalize, here.front_bearings)) if a is not None)
    return max(
        largest_square(
            open_ground(
                here.lot_geom, front_lines=street, front_ft=front_ft, taken=taken, carve=here.carve
            ),
            angles,
            min_area_sqft=need,
        )
        for taken in plans
    )


def _tight_ft(s: Screened) -> float:
    """How far short of the plan the drawing's room may be: the fit's
    tolerance where the screen passed the fit tight (Steph 2026-09-25), else
    nothing -- a plan that missed by more is drawn short, as it is."""
    if not (s.screening.tight_fit or s.signed.tight_fit):
        return 0.0
    return max(
        (c.tolerance for r in (s.screening, s.signed) for c in r.checks if c.check == "fit_ft"),
        default=0.0,
    )


def _map_green(s: Screened) -> bool:
    """Whether either reading of the plan is GREEN on the flag plan's map
    (:attr:`flats.score.screen.Screening.colour`) -- a lot the Lots pages
    show green whatever its triage reads (a minimum density missed is a
    flag below the line, not a wall: FOLLOWUPS 49(a))."""
    return flag_plan.Colour.green in (s.screening.colour, s.signed.colour)


def _shown_green(s: Screened) -> bool:
    """Whether the lot could be shown GREEN: GREEN on either reading's triage
    or on the map's colour (:func:`_map_green`). The gate of every
    end-of-chain check that holds a GREEN (court-setback lane, 2026-12-17,
    after the lost-green-fix read): a lot GREEN on the map whose triage is
    not (a corner or flag lot's assumed fact lowered below the line, a
    minimum density missed) was skipped by checks that read the triage
    only, and so was never measured -- 1,302 such lots in run 146. Asked
    of those too, a check can only lower a colour. Shared with the checks
    outside this module (:func:`flats.score.flags.shown_green`)."""
    return flag_plan.shown_green(s)


def drawing_for(
    s: Screened,
    fitter: Fitter,
    *,
    street: tuple[tuple[float, float, float, float], ...] | None = None,
    where: Any = None,
    listing: list[Any] | None = None,
    max_front_ft: float | None = None,
    include_frontmost: bool = False,
    court_anywhere: bool = False,
    across_sweep: bool = False,
) -> dict[str, Any] | None:
    """Where the fit stood this design, for the lot page (FOLLOWUPS 5).

    The same search the verdict read, asked once more for a window: the
    building at the street end, its lane beside it, the court behind it at
    the depth :func:`flats.score.paper.court_depth` charges (or the column
    along a side alley, :func:`flats.score.paper.side_column`; or the court
    BESIDE the building, :func:`flats.score.paper.side_court`), and the room
    the search found around them. Changes no verdict. The building stands
    as near the lot's front lines as named for this screen as the room
    allows -- on a corner lot, the street it was laid out fronting; or at
    ``street``, some of those lines, where the caller names them
    (:func:`fire_checked`). ``where``, ``listing`` and ``max_front_ft`` are
    :func:`flats.fit.draw.draw`'s: a chosen window, or the windows listed
    (:mod:`flats.ingest.flatter`). The court is kept out of the yards
    :func:`court_yard_lines` names wherever a window allows (Steph
    2026-11-08): the nearest window whose court stands clear is drawn, and a
    listing holds only those; where none is clear the nearest is drawn and
    :func:`court_in_front_yard` reads it. ``court_anywhere`` lists the
    windows whose court stands in a yard too (FOLLOWUPS 254): the wall
    openings' search asks for them where no window with a clear court keeps
    the walls off the side lines, and :func:`court_yard_checked` still reads
    the court finally drawn. ``across_sweep`` is :func:`flats.fit.draw.
    draw`'s: the listing holds the window nearest the street at every cell
    across the lot too.
    """
    alley, corner = s.lot.facts.alley, s.lot.facts.corner
    yard = () if court_anywhere else court_yard_lines(s)
    # A silent code's front yard (FOLLOWUPS 322) is left to the checks on the
    # drawing: it holds a plan and never picks another window for one.
    front_yard = s.rules.get(PARKING_BEHIND_STREET) == BEHIND_FRONT
    behind = () if court_anywhere or front_yard else court_behind_lines(s)
    setback = () if court_anywhere else court_setback_lines(s)
    rear = s.envelope.rear_cut_ft if s.envelope else None
    # A partial rear alley as the aisle: the court against its stretch
    # wherever a window allows (FOLLOWUPS 3(c); :func:`court_off_stretch`).
    stretch = alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit)
    if street is None:
        street = _street_lines(s.lot)
    short = _tight_ft(s)
    if s.fit.beside:
        beside = side_court(
            s.design, s.rules, alley, corner=corner, frontage_ft=s.lot.facts.cap_frontage_ft
        )
        beyond = None if beside is None else _beside_beyond(
            beside, s.fit.required_ft, s.rules, rear, lot_width_ft=s.lot.facts.lot_width_ft
        )
        if beside is None or beyond is None or math.isinf(beyond):
            return None
        got = s.lot.searches.drawn(
            draw,
            fitter,
            s.fit,
            width_ft=s.design.footprint.width_ft,
            depth_ft=s.design.footprint.depth_ft,
            lane_ft=0.0,
            court_depth_ft=0.0,
            court_beyond_ft=beyond,
            street=street,
            side_streets=_side_street_lines(s.lot),
            beside_band_ft=beside.band_ft,
            beside_len_ft=beside.length_ft,
            court_overlap_ft=side_yard_court_overlap_ft(
                s.rules, beside.band_ft, corner=corner
            ),
            short_ft=short,
            where=where,
            listing=listing,
            max_front_ft=max_front_ft,
            include_frontmost=include_frontmost,
            yard=yard,
            behind=behind,
            setback=setback,
            yard_moves=False,
            flank_gap_ft=s.design.flank_reserve_ft,
            stair_lot=stair_lot_of(s),
            across_sweep=across_sweep,
        )
        return None if got is None else got.to_json(s.envelope.geom if s.envelope else None, s.lot.searches.outline)
    if s.fit.column:
        got = side_column(s.design, s.rules, alley)
        court = got[0] if got is not None else 0.0
        across = court_across(s.design, s.rules, alley, corner=corner)
        lane_overlap = side_yard_lane_overlap_ft(
            s.rules, across.lane_ft, corner=corner
        )
        court_overlap = 0.0
    else:
        court = court_depth(s.design, s.rules, alley, corner=corner, fix=_fix(s.fit))[0]
        across = court_across(s.design, s.rules, alley, corner=corner)
        lane_overlap = side_yard_lane_overlap_ft(
            s.rules, across.lane_ft, corner=corner
        )
        court_overlap = side_yard_court_overlap_ft(
            s.rules, across.width_ft, lane_ft=across.lane_ft, corner=corner
        )
    beyond = _court_beyond_rear(
        s.design,
        s.rules,
        rear,
        alley,
        column=s.fit.column and court > 0,
        corner=corner,
        fix=_fix(s.fit),
        # The charge the fit was found on: a code that caps the share of the
        # rear yard cars may use (parking_rear_yard_max_pct) charges by how
        # wide the lot is, and without it a court the fit passed was drawn
        # up to half that yard too deep and found no spot (1S1E29BB12300).
        lot_width_ft=s.lot.facts.lot_width_ft,
    )
    got = s.lot.searches.drawn(
        draw,
        fitter,
        s.fit,
        width_ft=s.design.footprint.width_ft,
        depth_ft=s.design.footprint.depth_ft,
        lane_ft=across.lane_ft,
        court_depth_ft=court,
        court_beyond_ft=beyond,
        street=street,
        side_streets=_side_street_lines(s.lot),
        lane_overlap_ft=lane_overlap,
        court_overlap_ft=court_overlap,
        short_ft=short,
        where=where,
        listing=listing,
        max_front_ft=max_front_ft,
        include_frontmost=include_frontmost,
        yard=yard,
        behind=behind,
        setback=setback,
        yard_moves=_lane_in_from_street(s),
        stretch=stretch,
        flank_gap_ft=s.design.flank_reserve_ft,
        stair_lot=stair_lot_of(s),
        across_sweep=across_sweep,
        **_column_draw(s.design, s.rules, alley, s.fit, s.lot),
    )
    if got is None:
        return None
    return got.to_json(s.envelope.geom if s.envelope else None, s.lot.searches.outline)


#: The most risers a unit is read at for the yards it keeps: above it a
#: count falls back to the ground with no projection (key 0, the cautious side).
STAIR_YARD_RISERS = 12


@dataclasses.dataclass(frozen=True, slots=True)
class StairYards:
    """The ground a precast unit of each riser count may stand on
    (:func:`stair_yards_of`): key 0 the lot cut by every setback whole."""

    ground: Mapping[int, Any]
    key: Any
    rule: str
    #: The ground with no row that turns on a judgement (Sherwood 16.60.030.A),
    #: where such a row was read: a unit on ``ground`` but off this one has
    #: room only by the judgement and carries CLEAR-OBJECTIVE
    #: (:func:`flats.ingest.foundation_cap.stair_room_of`). None where no
    #: judgement row was read: ``ground`` is already the strict reading.
    strict: Mapping[int, Any] | None = None
    #: The ground for a unit leading to one entrance on a street-facing
    #: facade (a step row's ``leads_to``; Portland 33.110.220.C.3.e, Steph
    #: 2026-12-14), by riser count, no judgement row read; None where no such
    #: row reaches the lot.
    street: Mapping[int, Any] | None = None


#: Which step rows the placement reads (:func:`foundation_checked`):
#: ``judged`` every row, a row that turns on a judgement where
#: :func:`stair_judged` says so; ``objective`` no judgement row; ``none`` no
#: row at all, every setback whole (the steps outside every required yard,
#: which no code needs an allowance for). A looser row never costs a lot its
#: colour: the objective rows are read first, the whole yards where those end
#: worse on a lot whose steps landed, the judgement last and only where both
#: leave the steps no room (steps-allowance-271 scan: 2S131BB05500 GREEN ->
#: YELLOW with the judgement read first; 1N436DB02300 YELLOW -> RED once
#: Forest Grove's row opened the rear, the three-pass room search widening in
#: another order).
_STEP_ROWS: contextvars.ContextVar[str] = contextvars.ContextVar("flats_step_rows", default="judged")


def stair_judged(s: Screened, here: QuadfitLot | None = None) -> bool:
    """Whether a step row that turns on a judgement may be read on ``s``:
    only where ORS 197A.400 holds the city to clear and objective standards
    for housing on the lot (:func:`flats.score.screen.clear_objective_reaches`;
    coordinator call 2026-12-13-steps-judgement-clear-objective, by analogy to
    Steph's 2026-10-15-clear-objective-green-flag). Elsewhere the yard the
    row would open stays whole. False where no such row reaches the place."""
    if _STEP_ROWS.get() != "judged":
        return False
    here = here or s.screened_on or s.lot
    if not step_projections.judged_rows(s.rules.jurisdiction, s.rules.zone, here.observed):
        return False
    facts = getattr(s, "facts", None) or getattr(here, "facts", None)
    return facts is not None and screen_mod.clear_objective_reaches(s.rules, facts)


def _stair_setbacks(
    s: Screened, here: QuadfitLot, risers: Iterable[int], *, judged: bool | None = None,
    street_facing: bool = False,
) -> tuple[Setbacks, tuple[str, ...]] | None:
    """The setbacks a unit of every count in ``risers`` keeps
    (:func:`flats.rules.step_projections.setbacks_kept`), and the rows read;
    None where the envelope was not cut from the resolved setbacks.
    ``judged`` reads the rows that turn on a judgement (None: where
    :func:`stair_judged` says so); ``street_facing``: the unit leads to one
    entrance on a street-facing facade (the rows' ``leads_to``)."""
    env = s.envelope
    if env is None or env.setbacks is None:
        return None
    fs = foundation_settings.load()
    if _STEP_ROWS.get() == "none":
        k = step_projections.Kept({}, ())
    else:
        k = step_projections.kept(
            s.rules.jurisdiction, s.rules.zone, risers, riser_in=fs.riser_in, handrail_risers=fs.handrail_risers,
            observed=here.observed, judged=stair_judged(s, here) if judged is None else judged,
            street_facing=street_facing,
        )
    got = step_projections.setbacks_kept(
        env.setbacks, k, sidewalk_ft=here.sidewalk_easement_ft, easement_ft=here.facts.easement_street_ft,
    )
    strip = lot_line_buffer_ft(s.rules)
    if strip > 0:
        # The planted strip the envelope's sides stand off stays whole.
        got = dataclasses.replace(
            got,
            side_ft=max(got.side_ft, strip),
            alley_side_ft=None if got.alley_side_ft is None else max(got.alley_side_ft, strip),
        )
    return got, k.rows


def _stair_ground(s: Screened, here: QuadfitLot, setbacks: Setbacks) -> Any:
    edges = sidewalk_in_strip(
        dedicated(here.edges, s.rules, here.zone), setbacks, s.rules, here.sidewalk_easement_ft
    )
    return here.searches.ground(here.lot_geom, edges, setbacks, min_part_sqft=0.0)


def stair_yards_of(s: Screened, here: QuadfitLot | None = None) -> StairYards | None:
    """Where in the required yards ``s``'s precast steps may stand
    (FOLLOWUPS 214): for each riser count, the lot cut by the setbacks the
    city lets steps that tall keep (:mod:`flats.rules.step_projections`). A
    city with no row keeps every setback whole: the steps stand off every
    lot line as far as the building must. Where the envelope is quadfit's
    (no resolved setbacks) every count stands on that envelope. None where
    nothing was cut."""
    here = here or s.screened_on or s.lot
    env = s.envelope
    if env is None:
        return None
    if env.setbacks is None or here.lot_geom is None or here.edges is None:
        if env.geom is None:
            return None
        return StairYards({0: env.geom}, ("quadfit", env.geom.wkb), "none (quadfit envelope)")
    judged = stair_judged(s, here)
    cut: dict[str, Any] = {}

    def grounds(read_judged: bool, street_facing: bool = False) -> tuple[dict[int, Any], list[str], tuple] | None:
        ground: dict[int, Any] = {}
        names: list[str] = []
        read: list[str] = []
        for n in range(STAIR_YARD_RISERS + 1):
            got = _stair_setbacks(s, here, [n] if n else [], judged=read_judged, street_facing=street_facing)
            if got is None:
                return None
            sb, rows = got
            names.extend(rows)
            key = repr(sb)
            if key not in cut:
                cut[key] = _stair_ground(s, here, sb)
            ground[n] = cut[key]
            read.append(key)
        return ground, names, tuple(read)

    wide = grounds(judged)
    if wide is None:
        return None
    ground, names, wide_key = wide
    strict = street = None
    strict_key = street_key = None
    if judged:
        narrow = grounds(False)
        if narrow is None:
            return None
        strict, _, strict_key = narrow
    if (
        _STREET_ENTRANCE_ON.get() and _STEP_ROWS.get() != "none"
        and step_projections.street_facing_rows(s.rules.jurisdiction, s.rules.zone, here.observed)
    ):
        facing = grounds(False, street_facing=True)
        if facing is None:
            return None
        street, more, street_key = facing
        names = [*names, *more]
    rule = ", ".join(dict.fromkeys(names)) or "none"
    # Which setbacks each count keeps in each reading: two readings cutting
    # the same set of grounds for different counts are two keys. And the
    # grounds themselves: the same setbacks cut a corner lot otherwise with
    # each street a front than under a named one (FOLLOWUPS 310).
    key = (s.rules.jurisdiction, s.rules.zone, wide_key, strict_key, street_key,
           tuple((k, g.wkb) for k, g in cut.items()))
    return StairYards(ground, key, rule, strict, street)


def stair_lot_of(s: Screened) -> StairLot | None:
    """The room kept on the lot for the precast steps at ``s``'s doors
    (:attr:`flats.designs.model.StairRoom.lot_ft`), or None where none is
    kept -- every first placement (FOLLOWUPS 213). Where a unit landed in a
    required yard (:attr:`flats.designs.model.StairRoom.yard_risers`), the
    strips stand on the ground the setbacks leave steps of every count up to
    that one (FOLLOWUPS 214; :func:`stair_yards_of`), not the lot line."""
    room = s.design.stairs
    lot = s.lot.lot_geom
    if room is not None and room.spot:
        return stair_slide.stand_at(room.spot)
    if room is None or room.lot_ft <= 0 or lot is None or lot.is_empty:
        return None
    if room.yard_risers > 0:
        here = s.screened_on or s.lot
        env = s.envelope
        if env is not None and env.setbacks is not None and here.lot_geom is not None and here.edges is not None:
            got = _stair_setbacks(s, here, range(1, room.yard_risers + 1))
            if got is not None:
                return StairLot(_stair_ground(s, here, got[0]), room.lot_ft)
        elif env is not None and env.geom is not None:
            return StairLot(env.geom, room.lot_ft)
    return StairLot(lot, room.lot_ft)


#: A stall band's standing in the choice of front: Steph's ruling of
#: 2026-09-19 (HUMAN_TODO 21) prefers the ``preferred`` band.
_BAND_RANK: dict[str | None, int] = {"preferred": 0, "target": 1, "minimum": 2}


def _env_sqft(s: Screened) -> float:
    return s.envelope.sqft if s.envelope is not None else 0.0


def _is_rear_reading(plan_key: Any) -> bool:
    """Whether ``plan_key`` is a corner lot's second rear-line reading
    (:func:`flats.geom.corner.corner_rear_plans`)."""
    return isinstance(plan_key, tuple) and len(plan_key) == 2 and plan_key[0] == "rear"


def _worst_rear(
    plans: Sequence[tuple[Any, Any, float | None]],
    tried: list[tuple[Screened, Fitter]],
    unranked: list[bool],
    access_log: list[dict[str, Any]],
) -> tuple[list[tuple[Screened, Fitter]], list[bool], list[dict[str, Any]]]:
    """One plan per named front: the WORSE of its rear-line readings.

    Where an official picks a corner lot's rear line (``rear_lot_line_corner:
    director``, Oregon City 17.04.1000) each front is screened with each
    interior line the rear; a green must stand whichever the official picks,
    so a front keeps its worse reading -- the lower colour, the tighter fit,
    on a tie the smaller envelope, as a through lot's unnamed end
    (FOLLOWUPS 222). The fronts are then chosen between as before. The three
    lists stay aligned, ``access_log`` only where it was (one record a plan).
    """
    groups: dict[Any, list[int]] = {}
    for i, (_, _, front) in enumerate(plans):
        groups.setdefault(front, []).append(i)
    keep = [
        max(idx, key=lambda i: (*_front_rank(tried[i][0]), -_env_sqft(tried[i][0])))
        for idx in groups.values()
    ]
    log = [access_log[i] for i in keep] if len(access_log) == len(tried) else access_log
    return [tried[i] for i in keep], [unranked[i] for i in keep], log


def _access_won(
    log: list[dict[str, Any]], tried: list[tuple[Screened, Fitter]], won: Screened
) -> tuple[dict[str, Any], ...]:
    """``log`` with each plan's colour and the plan ``won`` stood on marked."""
    return tuple(
        {**rec, "colour": s.signed.colour.value, "won": s is won}
        for rec, (s, _) in zip(log, tried)
    )


#: The court's street exposure is compared to the nearest this many feet:
#: less than a stall's width apart is the raster's corner cells, not a
#: preference (quadfit s6s ``_plan_rank``, the same five feet).
EXPOSURE_STEP_FT = 5.0
#: How far past the street setback a court's edge still stands on the
#: street: a raster cell and the drawing's rounding.
EXPOSURE_TOL_FT = 2.0


def court_street_ft(
    s: Screened, drawing: Mapping[str, Any] | None, lot: QuadfitLot
) -> float | None:
    """Feet of the drawn court's edge that stand on a street: its exposure,
    step 3 of Steph's ruling of 2026-09-19 (HUMAN_TODO 21, rulings.yaml
    ``2026-09-19-orientation-choice-order``): "the side that has the least
    exposure to street".

    Measured as quadfit's s6s measures it (``_street_exposure``): the court's
    edge inside the strip along every street lot line of ``lot`` (front and
    street side alike, never an alley) as deep as the street setback the
    plan's envelope was cut with, plus :data:`EXPOSURE_TOL_FT`. A court
    behind the building on an interior lot scores zero; on a corner, the side
    along the side street scores its run. 0.0 where the plan draws no court;
    None where nothing fitting is drawn, which ranks last."""
    import shapely

    if not drawing or not drawing.get("fits"):
        return None
    ring = drawing.get("court")
    if not ring or len(ring) < 4:
        return 0.0
    if lot.edges is None:
        return 0.0
    lines = [
        shapely.LineString([(e.x1, e.y1), (e.x2, e.y2)])
        for e in lot.edges.edges
        if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley
    ]
    if not lines:
        return 0.0
    sb = s.envelope.setbacks if s.envelope is not None else None
    deep = 0.0
    if sb is not None:
        deep = max(sb.front_ft, sb.street_side_ft if sb.street_side_ft is not None else 0.0)
    strip = shapely.union_all(
        [ln.buffer(deep + EXPOSURE_TOL_FT, cap_style="flat") for ln in lines]
    )
    court = shapely.Polygon(ring)
    return float(court.boundary.intersection(strip).length)


def least_exposed(
    tried: Sequence[tuple[Screened, Fitter]], lot: QuadfitLot
) -> tuple[Screened, Fitter, dict[str, Any] | None]:
    """The plan the applicant would choose where the code leaves the front
    to them, and its drawing.

    :func:`_front_rank` first -- the colour, then the stall band (Steph
    2026-09-19 steps 1 and 2). Among the plans level on those, the one whose
    drawn court is least exposed to a street (step 3, :func:`court_street_ft`,
    to :data:`EXPOSURE_STEP_FT`), then the rest of :func:`_front_rank`. Only
    a tie is drawn: one window search per tied plan. The drawing comes back
    so the winner's is not searched twice; None where only one plan led."""
    ranked = [(_front_rank(t[0]), i) for i, t in enumerate(tried)]
    head = min(ranked)[0][:4]
    level = [i for r, i in ranked if r[:4] == head]
    if len(level) < 2:
        i = min(ranked)[1]
        return tried[i][0], tried[i][1], None
    scored = []
    for i in level:
        s, fitter = tried[i]
        drawing = drawing_for(s, fitter)
        ft = court_street_ft(s, drawing, lot)
        step = math.inf if ft is None else round(ft / EXPOSURE_STEP_FT)
        scored.append(((step, _front_rank(s), i), drawing))
    (_, _, i), drawing = min(scored, key=lambda t: t[0])
    return tried[i][0], tried[i][1], drawing


def _front_rank(s: Screened) -> tuple[int, int, int, int, float]:
    """Which of a corner lot's fronts the applicant would choose.

    Steph's ruling of 2026-09-19 (HUMAN_TODO 21): the front that turns the
    lot green, then the one reaching the preferred stall band, then the one
    with more room to spare -- the court's exposure to the streets, the
    ruling's third step, comes between the band and the room where the
    plans are drawn (:func:`least_exposed`). The colour once signed
    first, as the Lots pages show it (the flag plan's, where a miss is red
    -- FOLLOWUPS 44: on the triage a miss with a variance path read yellow
    and outranked a front that fits but waits on an open fact), then its
    triage; the colour today breaks a tie.
    """
    slack = s.screening.fit_slack_ft
    return (
        _COLOUR[s.signed.colour],
        _RANK[s.signed.triage.value],
        _RANK[s.screening.triage.value],
        _BAND_RANK.get(s.screening.parking_band, 3),
        -(slack if slack is not None else -math.inf),
    )


def row_for(s: Screened) -> dict[str, Any]:
    """One flat record per lot x design, what the batch writes."""
    leaning = s.config.leans_on(s.rules.levers)
    failing = tuple(c.check for c in s.screening.checks if c.verdict is CheckVerdict.fails)
    # The flag plan's record, on the colour the map shows (as if signed --
    # Steph 2026-10-02). The write gate: an incomplete flag stops here.
    flag_plan.validate(s.signed.flags)
    forms = finished_forms(s)
    return {
        "TLID": s.lot.tlid,
        "jurisdiction": s.lot.jurisdiction,
        "zone": s.lot.zone,
        "layer_id": s.lot.layer_id,
        "tier": s.lot.facts.geometry.value,
        "design": s.design.key,
        "rule_verdict": s.rules.verdict.value,
        "triage": s.screening.triage.value,
        "if_signed": s.signed.triage.value,
        "reasons": ",".join(s.screening.reasons),
        "if_signed_reasons": ",".join(s.signed.reasons),
        "head": s.screening.head,
        "dominant": s.screening.dominant,
        "failing": ",".join(failing),
        "unchecked": ",".join(s.screening.unchecked),
        "ask": s.screening.ask.value,
        "fits": bool(s.fit.fits),
        "fit_slack_ft": s.screening.fit_slack_ft,
        "stalls_charged": s.screening.stalls_charged,
        "stalls_seated": s.screening.stalls_seated,
        "parking_band": s.screening.parking_band,
        "tight_fit": s.screening.tight_fit,
        "warnings": ",".join(s.screening.warnings),
        "fit_column": s.fit.column,
        "front_deg": s.front_deg,
        "side_street_lane": side_street_fed(s.rules, s.lot.facts.alley, s.lot.facts.corner),
        "access_json": json.dumps(s.access, separators=(",", ":")) if s.access else None,
        "fire_why": s.fire_why,
        "fit_best_depth_ft": s.fit.best_depth_ft,
        "fit_required_ft": s.fit.required_ft,
        "fit_across_ft": s.fit.across_ft,
        # FOLLOWUPS 4(a): "L" where the court fits only as an L, for the move reader.
        "fit_court_shape": s.fit.court_shape,
        "fit_court_across_ft": s.fit.court_across_ft,
        "fit_angle_deg": s.fit.angle_deg,
        "fit_orientation": s.fit.orientation.value if s.fit.orientation else None,
        "lot_sqft": s.lot.facts.lot_sqft,
        "frontage_ft": s.lot.facts.frontage_ft,
        "lot_width_ft": s.lot.facts.lot_width_ft,
        "lot_depth_ft": s.lot.facts.lot_depth_ft,
        "observed": json.dumps(dict(sorted(s.lot.observed.items()))),
        "assumed_leaning": ",".join(n for n in leaning if n in s.config.assumed),
        "unknown_leaning": ",".join(n for n in leaning if n in s.config.unknown),
        "angles": s.angles,
        "step_deg": s.step_deg,
        "envelope_sqft": s.envelope.sqft if s.envelope else None,
        "envelope_source": s.envelope.source if s.envelope else None,
        "drawing": json.dumps(shown_drawing(s.drawing), separators=(",", ":")) if s.drawing else None,
        "fire_route_ft": s.facts.fire_route_ft if s.facts is not None else None,
        "steep_sqft": s.facts.steep_sqft if s.facts is not None else None,
        "steep_source": s.facts.steep_source if s.facts is not None else None,
        "steep_blocks": bool(s.facts.steep_blocks) if s.facts is not None else False,
        "steep_unconfirmed": bool(s.facts.steep_unconfirmed) if s.facts is not None else False,
        "site_grade_pct": s.facts.site_grade_pct if s.facts is not None else None,
        "site_grade_source": s.facts.site_grade_source if s.facts is not None else None,
        "colour": s.signed.colour.value,
        # Each reason with what it rests on (Steph 2026-12-05): attached
        # here, after the colour above was set, and never read by it.
        "flags": flag_plan.dumps(reason_cites.cited(s.signed.flags, s.rules, jurisdiction=s.lot.jurisdiction), lot=s.lot.tlid),
        "binds": flag_plan.dumps(reason_cites.cited(s.signed.binds, s.rules, jurisdiction=s.lot.jurisdiction)),
        # The room each passing standard had to spare (FOLLOWUPS 37(ii)):
        # for the pod design report, never read by the colour.
        "margins": margin_record.dumps(s.signed.margins),
        # And how much bigger the pod could be, each way, on the lot's own
        # shape (FOLLOWUPS 37(ii)); None where it was not measured.
        "room_width_ft": round(s.room.width_ft, 3) if s.room is not None else None,
        "room_depth_ft": round(s.room.depth_ft, 3) if s.room is not None else None,
        "room_both_ft": round(s.room.both_ft, 3) if s.room is not None else None,
        # The sidewalk easement the street setbacks were measured from, at
        # its worst (FOLLOWUPS 41(iii)); None where no code asks.
        "sidewalk_easement_ft": s.lot.sidewalk_easement_ft,
        # Both forms' answers and which works (Steph 2026-10-15); None for
        # a design with one form.
        "forms": json.dumps(forms, separators=(",", ":")) if forms is not None else None,
        # The six-step cap at the doors (FD8): the colour's own facts.
        "foundation_cap": json.dumps(s.foundation, separators=(",", ":")) if s.foundation is not None else None,
        # The flag-lot shape reading the fact's answer rests on (FOLLOWUPS 247).
        "flag_shape": json.dumps(s.lot.flag_shape, separators=(",", ":")) if s.lot.flag_shape else None,
        # The screen's own public sewer reading (flats.geom.sewer), so the lot
        # page shows what the colour rests on rather than quadfit's pooled
        # city-main distance, which holds no Clean Water Services or WES
        # mains (fg6 leftovers, 2026-12-12). None where nothing read it.
        sewer.ROW_STATE: s.lot.sewer.state if s.lot.sewer is not None else None,
        sewer.ROW_MAIN_FT: s.lot.sewer.main_ft if s.lot.sewer is not None else None,
        sewer.ROW_WHY: s.lot.sewer.why if s.lot.sewer is not None else None,
    }


# --- the batch ---------------------------------------------------------------

_WORKER: dict[str, Any] = {}


def _init_worker(
    step_deg: float,
    sources: Path | None = None,
    roads: Path | None = None,
    dem: Path | None = None,
    curbs: Path | None = None,
    law_on: str | None = None,
    fire_roads: Path | None = None,
) -> None:
    """Load the corpus, catalog, policies, corridor maps, the street
    centrelines the fire route is measured to (with the curbs and widths
    of ``curbs``, a snapshot directory) and the elevation models the slope
    is read off, once per process.

    ``law_on`` is the ISO date whose law the run applies, fixed once when
    the run starts (:func:`run`) so a run that crosses midnight on the day
    an amendment takes effect does not screen half its lots under each.

    ``fire_roads`` is the file :func:`build_fire_roads` wrote for the run:
    the truck roads in pieces, each standing or walked (FOLLOWUPS 168).
    Given, it is the index the fire route is measured to in place of the
    bare centrelines of ``roads``."""
    from datetime import date

    from flats.designs.model import load_catalog
    from flats.encode.load import load_trusted
    from flats.fit.fire import TruckRoads, load_truck_roads, state_roads
    from flats.ingest import inputs_held, trace

    # With FLATS_TRACE=1: what runs from here to the first lot is what every lot leans on.
    if (recorder := trace.recorder()) is not None:
        recorder.init_begins()
    from flats.geom.curbs import load as load_street_edges
    from flats.rules.loader import law_on as today_law
    from flats.score import relief as relief_mod, slack as slack_mod

    on = date.fromisoformat(law_on) if law_on else today_law()
    inputs_held.refuse_short_snapshot((sources, curbs))
    _WORKER["law_on"] = on
    _WORKER["rules"] = load_trusted(strict=False, on=on).rules
    # Active designs only: an archived entry stays loadable so old results
    # read, but a new run never screens it. Since 2026-11-12 that is one
    # design, pod80x25@3 (rulings.yaml 2026-11-12-single-design-80x25-20ft;
    # pod80x30 from 2026-11-08).
    _WORKER["designs"] = load_catalog().active()
    _WORKER["policy"] = slack_mod.load_policy()
    _WORKER["relief"] = relief_mod.load_policy()
    _WORKER["step_deg"] = step_deg
    _WORKER["corridors"] = load_corridor_maps(sources) if sources is not None else ()
    street_edges = load_street_edges(curbs) if curbs is not None and roads is not None else None
    if fire_roads is not None and roads is not None:
        from flats.fit import fire_roads as fire_roads_mod

        _WORKER["roads"] = fire_roads_mod.Network(
            fire_roads_mod.load_all(fire_roads), fire_roads_mod.rules(), street_edges,
            state_roads=state_roads(roads), circles=turning_circle.load(roads, street_edges),
        )
    elif roads is not None:
        plain = TruckRoads((*load_truck_roads(roads, street_edges), street_edges))
        plain.state_roads = state_roads(roads)
        _WORKER["roads"] = plain
    else:
        _WORKER["roads"] = None
    # Every street centreline (not the truck roads alone) for the street
    # drawn through a lot (:func:`street_through_checked`).
    if roads is not None:
        from flats.geom import street_through

        _WORKER["through_streets"] = street_through.load(roads)
    else:
        _WORKER["through_streets"] = None
    _WORKER["terrain"] = terrain_at(dem) if dem is not None else None


def _pool_runner(
    address: str, slots: Mapping[str, int], parts_dir: Path, log: Any, *,
    initargs: tuple[Any, ...], inputs: Mapping[str, Path | None], hogs: Sequence[str] | None = None,
) -> Callable[..., Any]:
    """The ``pool`` hook :func:`batch.screen_rows` calls: the run's chunks
    screened on the Ray cluster at ``address`` (:mod:`flats.ingest.pool`).
    The fire roads (``initargs[6]``) are built for the run, so they are sent
    with the work; every other input is mirrored ahead of it.

    The hook's ``slots()`` is what the pool's machines offer, for cutting the
    chunks. ``hogs`` names the machines the memory hogs go to (FOLLOWUPS
    292); None is the driver's own machine, and empty lets any take one."""
    import os

    import flats
    from flats.ingest import pool as pool_mod
    from flats.ingest.trace import ENV as trace_env

    code_root = Path(flats.__file__).resolve().parents[1]
    ours = pool_mod.stamp(inputs)
    takers = (ours["machine"],) if hogs is None else tuple(hogs)
    joined: list[Any] = []

    def backend() -> Any:
        if not joined:
            joined.append(pool_mod.RayBackend(
                address, "flats.ingest.quadfit:_init_worker", initargs, inputs,
                shipped=(6,) if initargs[6] is not None else (), slots_per_node=slots,
                # Every slot imports the flats package this driver runs, mirrored
                # to the same path on each machine (scripts/pool/sync.py --code);
                # the stamp refuses a machine whose copy differs.
                # FLATS_TRACE travels with it, so the other machines record what their lots ran too.
                ray_init={"runtime_env": {"env_vars": {
                    "PYTHONPATH": str(code_root),
                    **({trace_env: os.environ[trace_env]} if os.environ.get(trace_env) else {}),
                }}},
            ))
        return joined[0]

    def run_on_pool(chunks: Any, rows: Any, keep: Any, chunk_of: Any, numbers: Any, done: Any, book: Any) -> Any:
        log(f"bridge: screening {len(chunks)} chunks on the pool at {address} (driver {ours['machine']}; "
            f"memory hogs on {', '.join(takers) or 'any machine'})")
        report = pool_mod.run_pool(chunks, rows, backend(), ours, keep, chunk_of, numbers, done,
                                   where=parts_dir, book=book, log=log, hogs=takers)
        log(f"bridge: pool lots by machine: {report.machines}")
        return report

    run_on_pool.slots = lambda: backend().offered()  # type: ignore[attr-defined]
    return run_on_pool


def build_fire_roads(
    roads: Path, fabric: Path, curbs: Path | None, out: Path, *, keep: Path | None = None,
    log: Any = print,
) -> Path:
    """Write the truck roads of ``roads`` in pieces, each standing or walked
    (:func:`flats.fit.fire_roads.build`), measured against the taxlot
    ``fabric``; the same roads :func:`_init_worker` would index, with the
    paved unimproved streets of ``curbs``' widths.

    Some four minutes for the three counties, so ``keep`` (the answer
    cache's directory) holds each one built, under the inputs and the code
    that built it, and a run on the same inputs copies it instead."""
    import hashlib
    import shutil

    import pandas as pd
    import shapely

    from flats.fit import fire, fire_roads
    from flats.ingest.batch import _input_digest

    kept = None
    if keep is not None:
        code = b"".join(Path(m.__file__).read_bytes() for m in (fire, fire_roads))
        code += fire_roads.CONFIG.read_bytes()
        digest = hashlib.sha256(
            code + "|".join(str(_input_digest(p)) for p in (roads, fabric, curbs)).encode("utf-8")
        ).hexdigest()
        kept = keep / "fire_roads" / f"{digest}.parquet"
        if kept.is_file():
            shutil.copyfile(kept, out)
            log(f"bridge: fire roads read from {kept}")
            return out
    from flats.geom.curbs import load as load_street_edges
    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    edges = load_street_edges(curbs) if curbs is not None else None
    lines, kinds = fire.truck_lines(roads, edges)
    links = fire.link_lines(roads)
    frame = pd.read_parquet(fabric, columns=["TLID", "wkb"])
    polys = shapely.from_wkb(frame["wkb"].to_numpy())
    private = ~frame["TLID"].astype(str).str.contains(NOT_A_TAXLOT_RE.pattern, regex=True).to_numpy()
    # One cut of the network per dead-end length a place states (the
    # state's 150 ft, Portland's 300 ft: flats/config/fire_roads.yaml).
    ruled = fire_roads.rules()
    # And the streets too narrow for the road and its curbs, where no
    # pavement width is recorded (rulings.yaml
    # 2026-11-10-narrow-street-fire-yellow; fire_roads.yaml narrow_row).
    by_ft: dict[Any, Any] = dict(fire_roads.build_all(
        lines, kinds, links, polys, private, lengths=ruled.lengths, release=ruled.release,
        row_ft=ruled.row_ft, edges=edges,
    ))
    # A place whose fire authority prints a wider road reads a cut of its own
    # at that width (fire_roads.yaml narrow_row.clear_ft_by_layer: Canby's
    # 26 ft, rulings.yaml 2026-11-30-canby-fire-road-26).
    for (row_ft, clear_ft), fts in ruled.cuts.items():
        for ft, pieces in fire_roads.build_all(
            lines, kinds, links, polys, private, lengths=fts, release=ruled.release,
            row_ft=row_ft, edges=edges, paved_ft=clear_ft,
        ).items():
            by_ft[(ft, row_ft)] = pieces
    for ft, pieces in by_ft.items():
        walked: dict[str, int] = {}
        for piece in pieces:
            if not piece.stand:
                walked[piece.why] = walked.get(piece.why, 0) + 1
        log(
            f"bridge: fire roads at {_cut_words(ft)} -- {len(lines):,} truck centrelines in "
            f"{len(pieces):,} pieces; walked: {', '.join(f'{k} {v:,}' for k, v in sorted(walked.items())) or 'none'}"
        )
    fire_roads.write(by_ft, out)
    if kept is not None:
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out, kept)
    return out


def _cut_words(key: Any) -> str:
    """A fire-road cut's key (:data:`flats.fit.fire_roads.CutKey`) in words."""
    if isinstance(key, tuple):
        return f"{key[0]:g} ft dead ends, {key[1]:g} ft narrow right-of-way"
    return f"{key:g} ft dead ends"


def terrain_at(raw: Path) -> Any:
    """The elevation models under quadfit's raw directory: s0's 1 m tiles
    (``dem``) and the ~10 m model warped beside them (``dem10_utm``)."""
    from flats.fit.slope import Terrain
    from flats.ingest import inputs_held

    # A tile the copy lacks stands in as one that cannot be read, so its lots
    # are refused, not read off the 10 m model (FOLLOWUPS 339).
    return inputs_held.stand_in(Terrain(raw / "dem", raw / "dem10_utm"), raw / "dem", raw / "dem10_utm")


def _work_chunk(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        foundation_cap.forget()
        lot = lot_from_row(row, _WORKER["rules"].layers, _WORKER["corridors"])
        lot = with_steep(lot, _WORKER.get("terrain"))
        for s in screen_lot(
            lot,
            _WORKER["designs"],
            rules=_WORKER["rules"],
            policy=_WORKER["policy"],
            relief=_WORKER["relief"],
            step_deg=_WORKER["step_deg"],
            roads=_WORKER.get("roads"),
            terrain=_WORKER.get("terrain"),
        ):
            out.append(row_for(s))
    return out


#: Best colour a lot's designs reached, for the one-line-per-lot view.
_RANK: dict[str, int] = {"green": 0, "yellow": 1, "unknown": 2, "red": 3}


def per_lot(frame: Any) -> Any:
    """Collapse lot x design rows to one per lot: the best design's colour.

    A lot is as good as the best pod that stands on it, so GREEN beats
    YELLOW beats UNKNOWN beats RED, and the head and reasons carried are the
    winning design's.
    """
    ranked = frame.assign(_rank=frame["if_signed"].map(_RANK))
    ranked = ranked.sort_values(["TLID", "_rank"], kind="stable")
    return ranked.drop_duplicates("TLID", keep="first").drop(columns="_rank")


def compare(frame: Any, results: Path = LOTS_RESULTS) -> str:
    """FLATS's ``if_signed`` beside quadfit's triage, as a markdown report.

    quadfit's colours are ``green`` / ``review`` / ``red``; FLATS's are
    GREEN / YELLOW / UNKNOWN / RED. The crosstab is per lot (the best
    design), then per jurisdiction, then the checks and reasons behind the
    two disagreements that matter: FLATS RED where quadfit is green (a
    standard one product enforces and the other does not, or a measurement
    that differs), and FLATS GREEN where quadfit is red (the same, the other
    way). Everything else is bookkeeping.
    """
    import pandas as pd

    lots = per_lot(frame)
    # The stall columns arrived in quadfit's s6s on 2026-07-28; a results
    # file from before them still compares on the colour, with the band
    # table reading "(none)" throughout rather than refusing the report.
    wanted = [
        "TLID",
        "triage",
        "binding_constraint",
        "policy_exclusion",
        "parking_tier",
        "stalls_provided",
        "layout_method",
    ]
    header = pd.read_csv(results, nrows=0).columns
    q = pd.read_csv(results, usecols=[c for c in wanted if c in header], dtype=str)
    for name in wanted:
        if name not in q.columns:
            q[name] = pd.Series(pd.NA, index=q.index, dtype="string")
    m = lots.merge(q, on="TLID", how="left", suffixes=("", "_quadfit"))
    m["quadfit"] = m["triage_quadfit"].fillna("absent")
    lines: list[str] = []
    lines.append("# FLATS screen from the county map -- against quadfit\n")
    lines.append(
        f"{len(frame):,} lot x design rows, {len(lots):,} lots, "
        f"{frame['design'].nunique()} designs; sweep step "
        f"{frame['step_deg'].iloc[0] if len(frame) else '?'} deg.\n"
    )
    lines.append("## The verdict as it stands\n")
    lines.append(_counts(frame["triage"]) + "\n")
    lines.append("Reasons on the verdict, lot x design rows:\n")
    lines.append(_counts(frame["reasons"].str.split(",").explode().replace("", "(none)")) + "\n")
    lines.append("## If signed -- per lot (best design) against quadfit's triage\n")
    ct = pd.crosstab(m["if_signed"], m["quadfit"], margins=True)
    lines.append(_table(ct) + "\n")
    lines.append("### By jurisdiction: FLATS if-signed GREEN / quadfit green\n")
    by = (
        m.assign(fg=m["if_signed"] == "green", qg=m["quadfit"] == "green")
        .groupby("jurisdiction")
        .agg(lots=("TLID", "size"), flats_green=("fg", "sum"), quadfit_green=("qg", "sum"))
        .sort_values("lots", ascending=False)
    )
    lines.append(_table(by) + "\n")
    red_where_green = m[(m["if_signed"] == "red") & (m["quadfit"] == "green")]
    lines.append(f"### FLATS RED where quadfit is green: {len(red_where_green):,} lots\n")
    lines.append("Tightest failing check (head):\n")
    lines.append(_counts(red_where_green["head"].fillna("(none)")) + "\n")
    # The head is what is nearly solved, not why the lot is red: a lot a
    # hair over its coverage and half a lot short on flat ground reads
    # "coverage" (FOLLOWUPS 49(g), run 65). The check missed by the largest
    # share of its limit says why.
    if "dominant" in red_where_green:
        lines.append("Missed by most (dominant) -- why it is red:\n")
        lines.append(_counts(red_where_green["dominant"].fillna("(none)")) + "\n")
    green_where_red = m[(m["if_signed"] == "green") & (m["quadfit"] == "red")]
    lines.append(f"### FLATS GREEN where quadfit is red: {len(green_where_red):,} lots\n")
    lines.append("quadfit's binding constraint:\n")
    lines.append(_counts(green_where_red["binding_constraint"].fillna("(none)")) + "\n")
    lines.append("quadfit's policy exclusion:\n")
    lines.append(_counts(green_where_red["policy_exclusion"].fillna("(none)")) + "\n")
    # The stall count beside the colour, against the county map's own. Both
    # products charge the floor and report the band since 2026-09-18, so on
    # the lots both call green the bands should mostly agree; where the
    # screen seats fewer, the difference is the court's shape (one row
    # across here, the largest rectangle either way round there) or the
    # alley the county map parks on and the screen does not yet draw.
    both = m[(m["if_signed"] == "green") & (m["quadfit"] == "green")]
    lines.append(f"### Stalls seated, where both are green: {len(both):,} lots\n")
    lines.append("FLATS band (rows) against quadfit's parking_tier (columns):\n")
    lines.append(
        _table(
            pd.crosstab(
                both["parking_band"].fillna("(none)"),
                both["parking_tier"].fillna("(none)"),
                margins=True,
            )
        )
        + "\n"
    )
    seated = pd.to_numeric(both["stalls_seated"], errors="coerce")
    provided = pd.to_numeric(both["stalls_provided"], errors="coerce")
    diff = seated - provided
    lines.append("FLATS stalls seated less quadfit's stalls provided:\n")
    lines.append(_counts(diff.dropna().astype(int).astype(str)) + "\n")
    alley = both["layout_method"].fillna("").str.contains("alley")
    lines.append(
        f"Of those seating fewer, {int((alley & (diff < 0)).sum()):,} park on the "
        f"alley in quadfit.\n"
    )
    lines.append("FLATS band on every lot the screen calls green once signed:\n")
    green = m[m["if_signed"] == "green"]
    lines.append(_counts(green["parking_band"].fillna("(none)")) + "\n")
    unknown = m[m["if_signed"] == "unknown"]
    lines.append(f"### Still UNKNOWN once signed: {len(unknown):,} lots\n")
    lines.append(
        _counts(unknown["if_signed_reasons"].str.split(",").explode().replace("", "(none)"))
        + "\n"
    )
    lines.append("Assumed facts a standard turns on (lot x design rows):\n")
    lines.append(
        _counts(frame["assumed_leaning"].str.split(",").explode().replace("", "(none)")) + "\n"
    )
    lines.append("Unobserved facts a standard turns on (lot x design rows):\n")
    lines.append(
        _counts(frame["unknown_leaning"].str.split(",").explode().replace("", "(none)")) + "\n"
    )
    return "\n".join(lines)


def _table(frame: Any) -> str:
    """A DataFrame as a markdown table, index first, without tabulate."""
    cols = [str(c) for c in frame.columns]
    head = "| " + " | ".join([str(frame.index.name or ""), *cols]) + " |"
    rule = "|---|" + "---:|" * len(cols)
    body = [
        "| " + " | ".join([str(idx), *(_cell(v) for v in row)]) + " |"
        for idx, row in zip(frame.index, frame.itertuples(index=False))
    ]
    return "\n".join([head, rule, *body])


def _cell(value: Any) -> str:
    try:
        return f"{int(value):,}" if float(value) == int(value) else f"{float(value):,.1f}"
    except (TypeError, ValueError):
        return str(value)


def _counts(series: Any, top: int = 25) -> str:
    vc = series.value_counts()
    rows = [f"| {k} | {v:,} |" for k, v in vc.head(top).items()]
    if len(vc) > top:
        rows.append(f"| ... {len(vc) - top} more | |")
    return "\n".join(["| value | rows |", "|---|---:|", *rows])


def _default_dem(s4: Path) -> Path:
    """The elevation models for a stage tree: its own ``raw`` when it holds
    1 m tiles, else the July ``quadfit/raw`` beside it.

    The July tree stops short of Washington County (no 1 m tile, and the
    10 m model ends at about -122.95), so a Washington lot screened off it
    is never graded; the stage tree is staged with every county's tiles
    (``--dem-from``) and is preferred.
    """
    own = s4.parent / "raw"
    return own if any((own / "dem").glob("*.tif")) else s4.parents[1] / "quadfit" / "raw"


def _is_reading(path: Path) -> bool:
    from flats.ingest.institutional import INSTITUTIONAL

    return path.is_file() or (path / INSTITUTIONAL).is_file()


def _institutional_source(institutional: Path | None, sources: Path | None) -> Path:
    """The institutional reading, or the snapshot to read it from; refused
    when there is neither -- Steph ruled those lots out of EVERY scan."""
    from flats.geom.institutional import missing

    path = institutional if institutional is not None else sources
    if path is not None and (_is_reading(path) or not missing(path)):
        return path
    lacking = ", ".join(missing(path))
    raise FileNotFoundError(
        f"no institutional land for this scan ({lacking} not in {path}): schools, parks and the "
        "rest are left out of every scan (FOLLOWUPS 47) -- pass --institutional a reading from "
        "flats.ingest.institutional or a snapshot holding osm_land_use and rlis_orca "
        "(acquire --keys osm_land_use rlis_orca)"
    )


def _read_institutional(rows: list[dict[str, Any]], snapshot: Path, out: Path) -> Path:
    """Read the lots this run screens against ``snapshot`` and write the
    reading beside the run, where assign finds it through ``meta.json``."""
    import pandas as pd

    from flats.geom.institutional import load
    from flats.ingest.institutional import INSTITUTIONAL, measure

    land = load(snapshot)
    assert land is not None
    lots = pd.DataFrame(
        {
            # "or/washington/hillsboro" -> "washington", as the lot table names it.
            "county": [(str(r.get("jurisdiction") or "").split("/") + ["", ""])[1] for r in rows],
            "tlid": [str(r["TLID"]) for r in rows],
            "wkb": [r.get("lot_wkb") for r in rows],
        }
    )
    path = out / INSTITUTIONAL
    measure(lots, land).to_parquet(path, index=False)
    return path


def run(
    out: Path,
    *,
    s4: Path = S4_LOTS,
    s5o: Path = S5O_LOTS,
    results: Path | None = LOTS_RESULTS,
    processes: int = 1,
    limit: int | None = None,
    sample: int | None = None,
    seed: int = 0,
    jurisdictions: Iterable[str] = (),
    zones: Iterable[str] = (),
    tlids: Iterable[str] = (),
    step_deg: float = DEFAULT_STEP_DEG,
    chunk_size: int = 500,
    sources: Path | None = None,
    transit: Path | None = None,
    roads: Path | None = None,
    dem: Path | None = None,
    curbs: Path | None = None,
    institutional: Path | None = None,
    cache: Path | None = None,
    plats: Path | None = None,
    fabric: Path | None = None,
    foundation_classes: Path | None = None,
    log: Any = print,
    pool: str | None = None,
    pool_slots: Mapping[str, int] | None = None,
    lot_times: Path | None = None,
    rows_only: bool = False,
    asleep: Path | None = None,
    pool_hogs: Sequence[str] | None = None,
) -> Path:
    """Screen every lot and write ``lots.parquet``, ``meta.json``, ``summary.md``.

    ``rows.parquet`` is written before any lot is screened: a mark of every
    field of every row as the workers will receive it
    (:func:`flats.ingest.batch.write_row_marks`), which
    :mod:`flats.ingest.reach` compares between two runs to say which lots'
    inputs moved. With ``rows_only`` the run stops there, screening nothing.

    ``foundation_classes`` is each lot's ground classes for the six-step cap
    (:func:`flats.ingest.foundation_cap.with_classes`; the foundation measure
    run's ``status.parquet`` serves); a lot it does not hold is unread.

    Parts are written as they finish (``parts/NNNNN.parquet``) and
    concatenated at the end, so a run that dies at hour three keeps its
    first three hours. Re-running with the same ``out`` starts over, but
    for the lots ``cache`` holds -- and the command keeps one by default,
    so a re-launch resumes (FOLLOWUPS 48).
    ``sources`` is a snapshot directory (``data/flats/sources/<date>``) whose
    corridor maps answer the corridor facts; without it they stay unasked.
    ``transit`` is the distance file :mod:`flats.ingest.transit` wrote for
    the transit release in use; without it no lot has a distance to transit.
    ``plats`` is the Washington County plat reading :mod:`flats.ingest.plats`
    wrote (default: the committed pull, :data:`flats.ingest.plats.CURRENT`);
    without one every lot's standard-plat gate stays unmeasured.
    ``roads`` is quadfit s1's street centrelines (``s1_streets.parquet``),
    which the fire route is measured to; it defaults to the file beside
    ``s4`` and a run without one is refused -- measured from the lot line,
    the route would come out SHORTER than the hose's (FOLLOWUPS 28).
    ``dem`` is quadfit's raw directory holding the elevation models
    (:func:`terrain_at`); it defaults to the stage directory's own ``raw``
    (staged with the county's tiles), else ``quadfit/raw`` beside it, and a
    run without 1 m tiles there is refused -- without them
    no lot is graded and Steph's slope ruling silently goes unchecked
    (FOLLOWUPS 38). ``curbs`` is a snapshot directory holding the published
    curb lines and pavement widths (:mod:`flats.geom.curbs`); it defaults to
    ``sources``, and a run whose snapshot lacks one of them is refused -- a
    street none measures is taken as the narrowest, so without them every
    Portland street would be (FOLLOWUPS 29). ``institutional`` is the
    reading :mod:`flats.ingest.institutional` wrote for the snapshot, or a
    snapshot directory holding ``osm_land_use`` and ``rlis_orca`` (the run
    then reads the lots it screens itself and writes the reading beside its
    output); it defaults to ``sources``. Its lots -- schools, parks,
    hospitals, utilities -- are left out of the scan and assign answers them
    RED (Steph 2026-10-06, FOLLOWUPS 47: "flagged out of scans for any
    reason" -- every scan, a test scan included), and a run with neither is
    refused. ``fabric`` is the whole taxlot file (quadfit s1's
    ``s1_lots.parquet``, the default beside ``s4``): the right-of-way
    between its private lots says which streets are too narrow for a fire
    truck and which dead ends have no room to turn one (FOLLOWUPS 168,
    :func:`build_fire_roads`), and a run without it is refused -- every
    mapped street would be taken as one a truck can drive.

    The lots run costliest first and ``timings.parquet`` says what each
    cost (:mod:`flats.ingest.batch`). ``cache`` is a directory of answers
    kept by earlier runs: a lot whose row, code, packages, step and input
    files are all unchanged is read from it instead of screened, and every
    lot screened is kept there -- the BEFORE side of a bound is computed
    once, not on every retry (FOLLOWUPS 46).
    """
    import time

    from flats.geom.curbs import missing as curbs_missing
    from flats.ingest import batch, inputs_held

    # A tree whose historic lists were never matched screens every listed
    # building as unlisted: refused before anything is read (rel4 finding 1).
    historic_lists.require_matched()
    roads = roads if roads is not None else s4.parent / "s1_streets.parquet"
    curbs = curbs if curbs is not None else sources
    if not roads.exists():
        raise FileNotFoundError(f"no street centrelines for the fire route: {roads}")
    dem = dem if dem is not None else _default_dem(s4)
    if not any((dem / "dem").glob("*.tif")):
        raise FileNotFoundError(f"no 1 m elevation tiles for the slope: {dem / 'dem'}")
    if lacking := curbs_missing(curbs):
        raise FileNotFoundError(
            f"no {', '.join(lacking)} for where the fire truck stands in {curbs}: "
            "run acquire, or pass --curbs a snapshot that holds them"
        )
    # Like the corridor maps, read off --sources; a snapshot that lacks them
    # is an old one, refused (FOLLOWUPS 78). No snapshot at all reads none.
    if sources is not None and (lacking := pdx.missing(sources)):
        raise FileNotFoundError(
            f"no {', '.join(lacking)} for Portland's main street overlay and historic resources in "
            f"{sources}: run acquire (FOLLOWUPS 78)"
        )
    if sources is not None and (lacking := driveway_spacing.missing(sources)):
        raise FileNotFoundError(
            f"no {', '.join(lacking)} for driveway spacing in {sources}: run acquire (FOLLOWUPS 169)"
        )
    # A snapshot without the sewer layers would pass every lot outside public
    # sewer GREEN unread (Steph 2026-11-10: "red with no public sewer.").
    if sources is not None and (lacking := sewer.missing(sources)):
        raise FileNotFoundError(
            f"no {', '.join(lacking)} for public sewer service in {sources}: run acquire --keys "
            f"{' '.join(lacking)} (rulings.yaml 2026-11-10-no-public-sewer-red)"
        )
    # A copy that lost a layer its own manifest names would answer as if the
    # city mapped nothing there (FOLLOWUPS 339).
    inputs_held.refuse_short_snapshot((sources, curbs))
    institutional = _institutional_source(institutional, sources)
    fabric = fabric if fabric is not None else s4.parent / "s1_lots.parquet"
    if not fabric.exists():
        raise FileNotFoundError(
            f"no taxlot fabric for the fire road widths and dead ends: {fabric} (FOLLOWUPS 168)"
        )
    if plats is None:
        from flats.ingest.plats import CURRENT

        # Without the reading every Washington County lot keeps its
        # standard-plat gate unmeasured: the conservative answer.
        plats = CURRENT if CURRENT.is_file() else None
    out.mkdir(parents=True, exist_ok=True)
    parts_dir = out / "parts"
    parts_dir.mkdir(exist_ok=True)
    for old in parts_dir.glob("*.parquet"):
        old.unlink()
    from flats.ingest import trace

    # With FLATS_TRACE=1: what runs while the rows are built is noted too (flats.ingest.reach
    # then knows which code reaches a lot only through its row).
    recorder = trace.recorder()
    if recorder is not None:
        recorder.rows_begin()

    zones, tlids = sorted(zones), sorted(tlids)
    rows = list(
        iter_rows(
            s4, s5o, transit=transit, limit=limit, sample=sample, seed=seed,
            jurisdictions=jurisdictions, zones=zones, tlids=tlids, streets=roads,
            plats=plats,
        )
    )
    # How many lots the plat reading answered: a bound reads this beside the
    # Washington County lot count -- near zero means the TLIDs did not join.
    plats_read = sum(1 for r in rows if plat_origin_of(r) is not None)
    if not _is_reading(institutional):
        institutional = _read_institutional(rows, institutional, out)
    from flats.ingest.institutional import skip_tlids

    skip = skip_tlids(institutional)
    kept = [r for r in rows if str(r["TLID"]).rstrip() not in skip]
    skipped = len(rows) - len(kept)
    rows = kept
    log(f"bridge: {skipped:,} institutional lots left out of the scan ({institutional})")
    # Sleeping reds and big built lots on hold (FOLLOWUPS 293, flats.ingest.sleep):
    # left out of this scan; the splice keeps their last answers.
    from flats.ingest.sleep import read_list as asleep_list

    sleepers = asleep_list(asleep)
    left_asleep = 0
    if sleepers:
        kept = [r for r in rows if str(r["TLID"]).rstrip() not in sleepers]
        left_asleep = len(rows) - len(kept)
        rows = kept
        log(f"bridge: {left_asleep:,} sleeping or on-hold lots left out of the scan ({asleep})")
    inputs_held.refuse_short_dem(dem, ((str(r["TLID"]), r.get("lot_wkb") or r.get("wkb")) for r in rows), log)
    classed = with_local_street(rows, sources, log)
    if classed:
        log(f"bridge: street class read on {classed:,} lots")
    if any(_layer_id(row) == "or/washington/durham" for row in rows):
        clearances = _durham_apron_clearance_column(rows, roads)
        for row, clearance in zip(rows, clearances, strict=True):
            row["durham_apron_clearance_ft"] = clearance
    spaced = with_driveway_spacing(rows, sources, roads, fabric, log)
    if spaced:
        log(f"bridge: driveway spacing read on {spaced:,} lots")
    fronted = state_highway.mark(rows, load_street_network(roads))
    log(f"bridge: a street line on a state highway on {fronted:,} lots")
    owned = with_owner_hold(rows)
    beside = with_public_beside(rows, fabric, skip)
    log(f"bridge: lot-line buffers: a public or institutional neighbour beside {beside:,} lots")
    gapped = with_row_gaps(rows, fabric)
    if gapped:
        log(f"bridge: right-of-way gap across the street read on {gapped:,} lots")
    tracted = with_private_street(rows, fabric)
    if tracted:
        log(f"bridge: a street line on a private lot (a tract) read on {tracted:,} lots")
    courts = with_ruled_out(rows, _layer_id)
    if any(courts.values()):
        log(f"bridge: a private way ruled out as a shared court on the front: {courts}")
    if owned:
        log(f"bridge: {owned:,} housing-authority lots held yellow")
    named = with_street_names(rows, sources, log)
    if named:
        log(f"bridge: street names read on {named:,} lots")
    carried = with_street_transit(rows, sources)
    if carried:
        log(f"bridge: transit per street line read on {carried:,} lots")
    majored = with_major_transit(rows)
    if majored:
        log(f"bridge: major transit street per street line read on {majored:,} lots")
    eased = with_sidewalk_easement(rows, sources)
    if eased:
        log(f"bridge: worst-case sidewalk easement taken on {eased:,} lots")
    marked = pdx.with_overlays(rows, sources)
    log(f"bridge: Portland's main street overlay or a protected historic resource on {marked:,} lots")
    sewered = sewer.with_sewer(rows, sources, _layer_id, log)
    log(
        f"bridge: public sewer: {sewered[sewer.OUTSIDE]:,} lots outside it (red), "
        f"{sewered[sewer.STREET_MAIN]:,} with another provider's main in the street (yellow), "
        f"{sewered[sewer.UNMEASURED]:,} unmeasured (flag), {sewered[sewer.SERVED]:,} served"
    )
    classed_ground = foundation_cap.with_classes(rows, foundation_classes)
    log(f"bridge: six-step cap: ground classes read on {classed_ground:,} of {len(rows):,} lots"
        + ("" if foundation_classes is not None else " (no --foundation-classes: every class unread)"))
    placed = historic_lists.write_report(rows, out)
    log(
        f"bridge: historic lists: {placed['on_lot']:,} listings on a lot of this run, "
        f"{placed['not_in_run']:,} name a lot it does not hold, {placed['unmatched']:,} name no lot "
        f"({historic_lists.REPORT_NAME})"
    )
    from flats.encode.load import load_trusted
    from flats.rules.loader import amendments_in_force, law_on

    # The law in force on the day the run starts, for every lot it screens:
    # an adopted amendment applies from its effective date with no edit
    # (Amendment), and the answers a cache kept under other law are not
    # replayed under this one (batch.run_key).
    on = law_on()
    corpus = load_trusted(strict=False, on=on).rules.layers
    # With the dated provisions code applies (pdx.dated_in_force: Portland's
    # 33.415.200 residential exemption ends 2029-01-01), which no rule file
    # carries but which screen a lot differently either side of their day.
    law = [*amendments_in_force(corpus), *pdx.dated_in_force(on)]
    log(f"bridge: the law in force on {on.isoformat()}" + (f", with {', '.join(law)}" if law else ""))
    split = with_split_zones(rows, s4.parent, corpus)
    if split:
        log(f"bridge: the other districts of {split:,} split-zoned lots read off the zoning maps")
    # Last, on the row every reading above took from the line the map draws.
    ways = others_way.with_ways(rows, _layer_id)
    log(
        f"bridge: somebody else's road or driveway: taken off {ways[others_way.MEASURED]:,} lots, "
        f"unmeasured on {ways[others_way.LIKELY]:,} (never green)"
    )
    # The street maps are read for the last time above.
    forget_maps()
    batch.write_row_marks(rows, out / "rows.parquet")
    if recorder is not None:
        (out / trace.ROWS_FILE).write_text(json.dumps(recorder.rows_end()), encoding="utf-8")
    if rows_only:
        log(f"bridge: wrote the marks of {len(rows):,} rows to {out / 'rows.parquet'}; nothing screened (--rows-only)")
        return out / "rows.parquet"
    # Which streets a fire truck can stand on, read once for the run
    # (FOLLOWUPS 168): too narrow between its lots, or a dead end past 150 ft
    # with no room to turn, and the hose walks from where it can.
    fire_roads = build_fire_roads(roads, fabric, curbs, out / "fire_roads.parquet", keep=cache, log=log)
    # Costliest lots first, started as free memory allows, and the answers a
    # cache already holds not screened again (FOLLOWUPS 46): the same
    # records in the same order as lot by lot in file order.
    answers = None
    if cache is not None:
        batch.prune(cache)
        answers = batch.AnswerCache(
            cache,
            batch.run_key(
                step_deg=step_deg,
                inputs={"sources": sources, "roads": roads, "dem": dem, "curbs": curbs, "fabric": fabric,
                        "foundation_classes": foundation_classes},
                law=law,
            ),
        )
    # The workers screen with flats.ingest.quadfit's _work_chunk, so they are
    # set up by that module's _init_worker -- under `python -m` this file is
    # __main__, a second copy whose _WORKER the screen never reads.
    from flats.ingest import quadfit as screened

    pooled = None
    if pool is not None:
        # Chunks screened on the machine pool (FOLLOWUPS 65): every machine
        # set up with the same worker inputs, mirrored to the same paths, and
        # refused if its code, packages or inputs differ from this run's.
        pooled = _pool_runner(
            pool, pool_slots or {}, parts_dir, log,
            initargs=(step_deg, sources, roads, dem, curbs, on.isoformat(), fire_roads),
            inputs={"sources": sources, "roads": roads, "dem": dem, "curbs": curbs},
            hogs=pool_hogs,
        )
    t0 = time.time()
    frame, timings, done = batch.screen_rows(
        rows,
        parts_dir,
        processes=processes,
        chunk_size=chunk_size,
        init=screened._init_worker,
        initargs=(step_deg, sources, roads, dem, curbs, on.isoformat(), fire_roads),
        cache=answers,
        step_deg=step_deg,
        log=log,
        # What each lot cost in any earlier run (FOLLOWUPS 286, 287): the order lots
        # are dealt in and the memory a chunk is admitted on; every lot timed
        # here is folded back in at the end.
        lot_times=lot_times,
        # The run lets go of each row once its lot is answered: on a 160k-lot
        # bound the rows were 10 GB the parent held to the end (FOLLOWUPS
        # 244). Nothing below reads them but their count.
        release_rows=True,
        # A worker spawned mid-run (FOLLOWUPS 244 retires idle ones and
        # spawns again) loads what _init_worker reads then: the run stops
        # if any of it moved since the run began, so no answer is kept
        # under a key made from other inputs.
        guard=batch.RunGuard({
            "sources": sources, "roads": roads, "curbs": curbs, "fire_roads": fire_roads,
            "dem": Path(dem) / "dem" if dem is not None else None,
            "dem10_utm": Path(dem) / "dem10_utm" if dem is not None else None,
        }) if processes > 1 else None,
        pool=pooled,
    )
    timings.to_parquet(out / "timings.parquet", index=False)
    frame.to_parquet(out / "lots.parquet", index=False)
    meta = {
        "lots": len(rows),
        "rows": len(frame),
        "step_deg": step_deg,
        "processes": processes,
        "seconds": round(time.time() - t0, 1),
        "s4": str(s4),
        "s5o": str(s5o),
        "sample": sample,
        "limit": limit,
        "jurisdictions": sorted(jurisdictions),
        "zones": zones,
        "tlids": tlids,
        "sources": str(sources) if sources is not None else None,
        "transit": str(transit) if transit is not None else None,
        "plats": str(plats) if plats is not None else None,
        "plats_read": plats_read,
        "roads": str(roads),
        "dem": str(dem),
        "curbs": str(curbs) if curbs is not None else None,
        "fabric": str(fabric),
        "foundation_classes": str(foundation_classes) if foundation_classes is not None else None,
        "institutional": str(institutional),
        "institutional_skipped": skipped,
        **({"asleep": str(asleep), "asleep_left_out": left_asleep} if asleep is not None else {}),
        "law_on": on.isoformat(),
        "law_in_force": law,
        "batch": done.meta(),
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    if results is not None and results.exists() and len(frame):
        (out / "summary.md").write_text(compare(frame, results), encoding="utf-8")
    log(f"bridge: wrote {len(frame):,} rows to {out / 'lots.parquet'} in {meta['seconds']}s")
    return out / "lots.parquet"


def mixed_scope(jurisdictions: Iterable[str], zones: Iterable[str], tlids: Iterable[str]) -> str | None:
    """Why a scope names lots AND a whole city or zone; None when it does not.

    :func:`scope_mask` ORs its selectors, so ``--tlid-file lots.txt
    --jurisdiction Gresham`` screens every lot of Gresham plus the list, not
    the list's lots in Gresham -- one run lost an hour to it (2026-10-14).
    The command refuses the mix rather than guess which was meant; a list of
    lots in one city is just the list.
    """
    if list(tlids) and (list(jurisdictions) or list(zones)):
        return (
            "--tlid/--tlid-file cannot be combined with --jurisdiction/--zone: the selectors are OR-ed, "
            "so the run would screen those whole cities or zones as well as the listed lots. "
            "Pass the TLID list alone (filter it to the city first), or the city/zone alone."
        )
    return None


def _read_tlids(path: Path) -> list[str]:
    return [t.strip() for t in path.read_text(encoding="utf-8").splitlines() if t.strip()]


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=S4_LOTS.parents[1] / "flats" / "bridge")
    ap.add_argument("--s4", type=Path, default=S4_LOTS)
    ap.add_argument("--s5o", type=Path, default=S5O_LOTS)
    ap.add_argument("--results", type=Path, default=LOTS_RESULTS)
    ap.add_argument("--processes", type=int, default=1)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--sample", type=int)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jurisdiction", action="append", default=[])
    ap.add_argument("--zone", action="append", default=[], help="<jurisdiction>:<zone>, repeatable")
    ap.add_argument("--tlid", action="append", default=[])
    ap.add_argument("--tlid-file", type=Path, help="one TLID per line")
    ap.add_argument("--step-deg", type=float, default=DEFAULT_STEP_DEG)
    ap.add_argument("--chunk-size", type=int, default=500)
    ap.add_argument("--sources", type=Path, help="snapshot dir holding the corridor maps")
    ap.add_argument("--transit", type=Path, help="distances.parquet from flats.ingest.transit")
    ap.add_argument(
        "--plats",
        type=Path,
        help="plats.parquet from flats.ingest.plats (default: the committed Washington County pull)",
    )
    ap.add_argument(
        "--roads",
        type=Path,
        help="street centrelines for the fire route (default: s1_streets beside --s4)",
    )
    ap.add_argument(
        "--dem",
        type=Path,
        help="quadfit raw dir holding dem/ and dem10_utm/ (default: ../quadfit/raw from --s4)",
    )
    ap.add_argument(
        "--curbs",
        type=Path,
        help="snapshot dir holding the curb lines and pavement widths (default: --sources)",
    )
    ap.add_argument(
        "--fabric",
        type=Path,
        help="the whole taxlot file, for the fire road widths and dead ends (default: s1_lots beside --s4)",
    )
    ap.add_argument(
        "--institutional",
        type=Path,
        help="institutional.parquet (or its directory) from flats.ingest.institutional, or a snapshot "
        "holding osm_land_use and rlis_orca: lots left out of the scan (default: --sources; refused without)",
    )
    ap.add_argument(
        "--cache",
        type=Path,
        help="answer cache dir: unchanged lots are read from it, screened lots kept in it, so a "
        "re-launch resumes (default: bridge_cache beside --out)",
    )
    ap.add_argument("--no-cache", action="store_true", help="screen every lot afresh and keep no answers")
    ap.add_argument(
        "--foundation-classes",
        type=Path,
        help="ground classes per lot for the six-step cap (parquet/CSV: tlid, ground_class, alt_ground_class; "
        "the foundation measure run's status.parquet); without it every class is unread (FD8)",
    )
    ap.add_argument(
        "--pool",
        help="screen the chunks on the machine pool: the Ray address to join ('auto' on a pool node; "
        "FOLLOWUPS 65, docs/ops/compute-pool.md). --processes is then ignored: each machine offers the "
        "CPUs it joined the pool with",
    )
    ap.add_argument(
        "--pool-slots", action="append", default=[],
        help="HOST=N: at most N workers on that machine (repeatable)",
    )
    ap.add_argument(
        "--pool-hogs", action="append", default=None, metavar="HOST",
        help="a machine the memory hogs go to: chunks that may grow past ~3.5 GB, lots that last peaked "
        "near 3 GB (repeatable; FOLLOWUPS 292). Default: this machine, the driver. 'any' lets every "
        "machine take them",
    )
    ap.add_argument(
        "--lot-times",
        type=Path,
        help="the standing table of what each lot cost in any earlier run (FOLLOWUPS 286, 287): where this "
        "run's book holds nothing, lots are dealt costliest first by its seconds and chunks admitted on its "
        "peaks, and every lot timed is folded back in as the run ends (default: $FLATS_LOT_TIMES; neither, none)",
    )
    ap.add_argument(
        "--asleep", type=Path,
        help="a reach asleep.txt (FOLLOWUPS 293): the sleeping and on-hold lots this scan leaves out; splice the "
        "run onto the last one, which keeps their answers",
    )
    ap.add_argument(
        "--rows-only", action="store_true",
        help="load the rows, write rows.parquet (what flats.ingest.reach compares) and screen nothing",
    )
    args = ap.parse_args(argv)
    # A log sent to a file is written a line at a time, not when its buffer
    # fills: the 2026-12-16 run's file showed nothing for two hours.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(line_buffering=True)
    args.tlid = [*args.tlid, *(_read_tlids(args.tlid_file) if args.tlid_file else [])]
    args.tlid_file = None
    if why := mixed_scope(args.jurisdiction, args.zone, args.tlid):
        ap.error(why)
    # A run that dies resumes when it is launched again, by default: every
    # chunk it finished is in the cache (FOLLOWUPS 48, Steph 2026-10-07:
    # "Don't want to lose time to avoidable problems"). Beside --out, runs
    # in one directory share it -- on 137 that is /root/bridge_cache.
    cache = None if args.no_cache else args.cache or args.out.resolve().parent / "bridge_cache"
    run(
        args.out,
        s4=args.s4,
        s5o=args.s5o,
        results=args.results,
        processes=args.processes,
        limit=args.limit,
        sample=args.sample,
        seed=args.seed,
        jurisdictions=args.jurisdiction,
        zones=args.zone,
        tlids=args.tlid,
        step_deg=args.step_deg,
        chunk_size=args.chunk_size,
        sources=args.sources,
        transit=args.transit,
        plats=args.plats,
        roads=args.roads,
        dem=args.dem,
        curbs=args.curbs,
        institutional=args.institutional,
        cache=cache,
        fabric=args.fabric,
        foundation_classes=args.foundation_classes,
        pool=args.pool,
        pool_slots=dict(_slot_cap(s) for s in args.pool_slots),
        lot_times=args.lot_times,
        rows_only=args.rows_only,
        asleep=args.asleep,
        pool_hogs=None if args.pool_hogs is None else [h for h in args.pool_hogs if h != "any"],
    )
    return 0


def _slot_cap(text: str) -> tuple[str, int]:
    host, _, count = text.partition("=")
    if not host or not count.isdigit():
        raise SystemExit(f"--pool-slots wants HOST=N, not {text!r}")
    return host, int(count)


__all__ = [
    "CLACKAMAS",
    "LOTS_RESULTS",
    "OBSERVABLE",
    "DOUBTFUL_STREET_KINDS",
    "DRIVE_STREET_KINDS",
    "LIMITED_KEY",
    "LIMITED_STREET_KINDS",
    "S4_COLUMNS",
    "S5O_COLUMNS",
    "S5O_LOTS",
    "SEWER_MAIN_REACH_FT",
    "SHARED_COURT_FACT",
    "SHARED_COURT_ZONES",
    "TIER",
    "Envelope",
    "QuadfitLot",
    "Screened",
    "carved_rear_ft",
    "envelope_for",
    "compare",
    "iter_rows",
    "mixed_scope",
    "scope_mask",
    "lot_edges",
    "limited_reading",
    "limited_way_side",
    "lot_from_row",
    "observed_facts",
    "observed_shared_court_front",
    "per_lot",
    "rear_off_alley",
    "row_for",
    "run",
    "screen_lot",
    "setbacks_for",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
