"""Field registry — the single place FLATS names a zoning standard.

Every encodable standard is declared here once, with its value kind, its
National Zoning Atlas checklist counterpart (gap-finding), and a slot for its
OZFS name once that spec publishes. Renaming a field for OZFS alignment is an
edit to this module plus ``ozfs_map.yaml`` — never a refactor of the rule files.

Kinds drive validation and slack arithmetic:

``bool``        allowed / prohibited
``length_ft``   setbacks, heights, widths — slack in feet
``area_sqft``   minimum lot area — slack in square feet
``ratio``       FAR, stalls per unit — slack as a ratio
``percent``     coverage, open space — slack in percentage points
``count``       max units
``curve``       lot-size-tiered table (Portland building coverage, Table 110-5)
``enum``        constrained vocabulary (orientation policy)

A field with ``higher_is_slack=True`` passes when the observed value is at or
below the encoded standard (a maximum). ``False`` means the standard is a floor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Kind = Literal["bool", "length_ft", "area_sqft", "ratio", "percent", "count", "curve", "enum", "street_table"]


@dataclass(frozen=True, slots=True)
class FieldDef:
    name: str
    kind: Kind
    describe: str
    #: True when the encoded number is a ceiling the lot must stay under
    #: (coverage, height, FAR). False when it is a floor the lot must meet
    #: (minimum lot area, minimum frontage). None for non-numeric fields.
    is_maximum: bool | None = None
    #: National Zoning Atlas field this corresponds to, for the gap audit.
    nza: str | None = None
    #: OZFS field name. Populated once the spec publishes; see ozfs_map.yaml.
    ozfs: str | None = None
    #: Permitted values for ``enum`` fields.
    choices: tuple[str, ...] = ()
    #: What to call this standard in front of a person. Field names are built
    #: for sorting and for the loader -- ``setback_front_ft`` puts the noun
    #: first so every setback files together -- and a reviewer reading a queue
    #: should not have to translate. Left blank where the derived form is
    #: already right.
    label: str = ""

    @property
    def shown(self) -> str:
        """The label, or a readable form derived from the name."""
        if self.label:
            return self.label
        if self.name in _LABELS:
            return _LABELS[self.name]
        words = self.name.split("_")
        words = [w for w in words if w not in _UNITS]
        if words and words[0] == "setback" and len(words) > 1:
            words = words[1:] + ["setback"]
        return " ".join(words).replace("min ", "min. ").replace("max ", "max. ")

    @property
    def has_slack(self) -> bool:
        """Whether being wrong about this can change whether a building fits.

        A boolean is settled or it is not: reading a chapter cannot make a
        prohibited use slightly more prohibited. Every other kind carries a
        distance between the standard and the building, and that distance is
        what a missed cross-reference eats into.
        """
        return self.kind not in ("bool", "enum")


#: Unit suffixes carried by field names for the loader's benefit, not a
#: reader's. ``du`` and ``per`` go too: "max density du per acre" reads worse
#: than "max. density".
_UNITS = frozenset({"ft", "sqft", "pct", "du", "per", "acre"})

#: Where the derived form is wrong rather than merely plain. Everything a
#: reviewer sees comes through here, so the unit belongs in the label when the
#: number is meaningless without it -- "min. lot 5,000" is a different claim
#: from "min. lot area 5,000 sq ft".
_LABELS: dict[str, str] = {
    "coverage_curve": "building coverage (by lot size)",
    "driveway_approach_max_width_ft": "max. driveway approach width",
    "driveway_approach_min_width_ft": "min. driveway approach width",
    "driveway_min_width_one_way_ft": "min. driveway width (one-way)",
    "driveway_min_width_two_way_ft": "min. driveway width (two-way)",
    "driveway_one_lane_ft": "one-lane drive to the court, cars taking turns",
    "driveway_lane_narrow_ft": "narrowest drive lane to the court the screen may try",
    "driveway_max_frontage_pct": "max. driveway share of frontage",
    "driveway_units_per_approach": "dwellings served by one driveway approach",
    "driveway_walkway_ft": "walkway beside the driveway",
    "parking_parallel_stall_length_ft": "min. parallel stall length (along the aisle)",
    "parking_parallel_stall_width_ft": "min. parallel stall width",
    "parking_parallel_aisle_two_way_ft": "min. two-way aisle beside parallel stalls",
    "land_division_parent_standards": "parent-lot standards apply",
    "max_building_width_ft": "max. building width",
    "roof_design_elements_min": "roof design elements on the front face, at least",
    "roof_style_book_unread": "roof form set by a style book not yet read",
    "front_porch_within_ft": "front porch required on a home this near the street",
    "front_porch_min_sqft": "front porch on every home, at least (sq ft)",
    "front_porch_min_depth_ft": "covered porch at every entrance, at least this deep",
    "front_porch_streets": "streets beside which the porch is owed",
    "townhouse_offset_every_units": "townhouses offset at least every so many homes",
    "alley_read_as_street": "the code's \"street\" includes an alley",
    "vehicle_access_to_entrance_max_ft": "vehicle access within this far of the entrances",
    "alley_driveway_intersection_min_ft": "alley driveway at least this far from an intersection",
    "townhouse_density_plan_unread": "townhouse density capped by an approved plan not held",
    "setback_front_doubt_ft": "possible stricter front setback (single-house figure)",
    "setback_rear_doubt_ft": "possible stricter rear setback (single-house figure)",
    "min_frontage_doubt_ft": "possible wider minimum frontage (single-house figure)",
    "front_yard_averaging": "front setback set by the neighbours' front yards",
    "open_space_set_aside_overridden": "open space set-aside held off by state law",
    "planned_development_required": "planned development permit required",
    "max_mass_footprint_sqft": "max. footprint under one roof",
    "min_roof_pitch_in_12": "min. roof pitch (rise in 12)",
    "flat_roof_cornice_min_in": "flat roof allowed with a cornice at least (inches)",
    "flat_roof_parapet_required": "flat roof allowed only with a parapet (no height printed)",
    "flat_roof_outdoor_use_max_stories": "flat roof only as roof garden / outdoor space, buildings up to (stories)",
    "max_coverage_pct": "max. lot coverage %",
    "max_impervious_pct": "max. coverage of buildings and paving %",
    "max_density_du_per_acre": "max. density (units/acre)",
    "max_far": "max. floor area ratio",
    "min_far": "min. floor area ratio",
    "max_height_ft": "max. height",
    "max_height_stories": "max. height (storeys)",
    "max_lot_depth_ratio": "max. lot depth ratio",
    "max_units": "max. units",
    "min_building_height_ft": "min. height",
    "min_building_height_stories": "min. height (storeys)",
    "min_ground_story_ft": "min. ground storey height",
    "min_building_separation_ft": "min. building separation",
    "min_density_du_per_acre": "min. density (units/acre)",
    "min_density_trigger_lot_sqft": "lot size that triggers min. density",
    "min_frontage_ft": "min. frontage",
    "min_frontage_one_street": "min. frontage is on one street",
    "min_frontage_line": "which line the min. frontage is on",
    "min_frontage_street_end": "no frontage on a street end",
    "min_landscaped_pct": "min. landscaping %",
    "min_lot_depth_ft": "min. lot depth",
    "min_average_lot_width_ft": "min. average lot width",
    "min_lot_sqft": "min. lot area",
    "detached_min_lot_sqft": "detached-house min. lot area",
    "min_lot_width_ft": "min. lot width",
    "min_units_at_trigger": "min. units once triggered",
    "open_space_min_pct": "min. open space %",
    "open_space_min_sqft": "min. open space area",
    "orientation_constraint": "building orientation rule",
    "entrance_faces_street": "front-door orientation rule",
    "parking_area_max_frontage_pct": "max. parking share of frontage",
    "parking_area_max_width_ft": "max. parking area width",
    "parking_area_frontage_any_street": "parking share capped on every street frontage",
    "parking_area_frontage_front_yard": "parking share capped in the front yard(s)",
    "building_frontage_min_pct": "min. building share of street frontage",
    "building_frontage_min_pct_least": "min. building share of frontage (lowest street type)",
    "building_frontage_min_pct_by_street_type": "min. building share of frontage, by street type",
    "building_frontage_other_pct": "min. building share of other street frontages",
    "building_frontage_through_one": "through lot owes the building share on one street",
    "building_frontage_less_drive": "driveway width comes off the frontage",
    "building_frontage_plaza_pct": "plaza that may come off the frontage (share of it)",
    "building_frontage_basis": "what the building share is measured on (site or each lot)",
    "building_frontage_corner": "which street of a corner lot owes the building share",
    "parking_building_buffer_ft": "min. parking-to-building buffer",
    "parking_lot_line_buffer_ft": "min. parking setback from other lot lines",
    "parking_lot_line_buffer_doubt_ft": "possible stricter parking setback from other lot lines",
    "parking_lot_line_buffer_binds": "parking strip from other lot lines stands for middle housing",
    "parking_lot_line_buffer_lane": "parking strip from other lot lines keeps the drive lane off too",
    "parking_assigned_stalls_exempt": "stalls beside and assigned to their own units skip the parking-area strip and islands",
    "parking_side_yard_allowed": "parking allowed in one side yard",
    "parking_side_yard_stated": "parking side-yard reach stated by the code",
    "parking_island_sqft_per_space": "min. landscape island per parking space",
    "parking_row_end_island_ft": "min. width of the landscape island at each end of a parking row",
    "driveway_max_grade_pct": "max. driveway grade",
    "driveway_avg_grade_pct": "max. average driveway grade",
    "driveway_end_grade_pct": "max. grade of the driveway's last stretch before the parking",
    "driveway_end_run_ft": "length of the driveway's last stretch the end grade caps",
    "fire_access_max_ft": "max. fire hose route to the farthest wall",
    "facade_glass_other_pct": "min. glass on a facade other than the street facade",
    "window_spacing_ft": "one window at least every so many feet of each floor of each elevation",
    "wall_opening_min_ft": "min. distance from a side or rear lot line for a wall with windows",
    "parking_front_prohibited": "parking banned in front of building",
    "parking_behind_building_lines": "parking kept behind every street's building line",
    "parking_front_share_allowed": "parking allowed in front of building within the frontage share",
    "parking_alley_access_required": "vehicle access must be from the alley",
    "parking_alley_backout_ft": "room to back out into the alley",
    "parking_side_prohibited": "parking banned beside the building",
    "parking_required_yard_prohibited": "parking banned in required yards",
    "parking_court_prohibited": "parking court allowed only through a PUD",
    "parking_lot_street_required": "a new parking lot owes an on-site street connection",
    "parking_covered_required": "covered parking required",
    "solar_shade_limit": "height capped by shade on the lot to the north",
    "alley_improved_required": "alley access only from an improved alley",
    "min_density_conditions_use": "use allowed only at the minimum density",
    "ground_floor_commercial_min_pct": "ground floor near the street in commercial use",
    "front_lot_line_corner": "which street is the front on a corner lot",
    "front_lot_line_through": "which street is the front on a through lot",
    "rear_lot_line_corner": "who picks the rear line on a corner lot",
    "corner_access_street": "which street a corner lot's driveway uses",
    "parking_front_yard_max_pct": "max. vehicle share of front yard",
    "driveway_street_setback_barred": "no driveway through the setback facing a residential zone",
    "parking_rear_yard_max_pct": "max. vehicle share of rear setback",
    "parking_side_street_yard_max_pct": "max. vehicle share of a corner's street-side yard",
    "parking_maneuvering_max_width_ft": "max. maneuvering-area width",
    "parking_max_per_unit": "max. parking per unit",
    "parking_min_per_unit": "min. parking per unit",
    "parking_street_setback_ft": "min. parking setback from street",
    "parking_street_setback_front_only": "parking setback from the front lot line only",
    "quadplex_allowed": "fourplex allowed",
    "type_i_max_buildable_sqft": "largest buildable area on the quick (Type I) review",
    "type_i_density_escape_du_per_acre": "density that keeps a bigger lot on the quick (Type I) review",
    "type_i_standard_plat_required": "quick (Type I) review only on a lot from a standard plat",
    "review_discretion": "discretion left to the review",
    "clear_objective_housing": "state law allows only clear and objective standards for housing",
    "setback_front_ft": "front setback",
    "setback_front_max_ft": "max. front setback",
    "setback_front_max_streets": "which streets the max. front setback reaches",
    "setback_front_max_facade_pct": "facade share within the max. front setback",
    "setback_front_max_measure": "what the max. front setback is measured to",
    "setback_garage_entrance_ft": "garage entrance setback",
    "setback_rear_ft": "rear setback",
    "setback_side_ft": "interior side setback",
    "setback_side_total_ft": "combined side setbacks",
    "setback_side_larger_ft": "larger of two unequal side setbacks",
    "setback_side_max_ft": "max. side setback",
    "setback_street_side_max_ft": "max. corner side yard (street side) setback",
    "setback_street_side_ft": "corner side yard (street side) setback",
    "setback_alley_side_ft": "alley-side setback",
    "setback_street_off_corridor_ft": "street setback off a mapped corridor",
    "setback_street_across_nonresidential_ft": "street setback facing no residential zone",
    "setback_street_side_no_drive_ft": "corner side yard (street side) setback where the drive uses another street",
    "setback_scenic_corridor_ft": "scenic corridor setback",
    "row_to_centerline_local_ft": "right-of-way to centerline, local street",
    "row_to_centerline_neighborhood_route_ft": "right-of-way to centerline, neighborhood route",
    "row_to_centerline_collector_ft": "right-of-way to centerline, collector",
    "row_to_centerline_neighborhood_collector_ft": "right-of-way to centerline, neighborhood collector",
    "row_to_centerline_major_collector_ft": "right-of-way to centerline, major collector",
    "row_to_centerline_arterial_ft": "right-of-way to centerline, arterial",
    "row_to_centerline_minor_arterial_ft": "right-of-way to centerline, minor arterial",
    "row_to_centerline_major_arterial_ft": "right-of-way to centerline, major arterial",
    "row_to_centerline_principal_arterial_ft": "right-of-way to centerline, principal arterial",
    "row_to_centerline_named_ft": "right-of-way to centerline, by street",
    "row_to_centerline_named_width_ft": "right-of-way width, by street",
    "row_to_centerline_other_ft": "right-of-way to centerline, other streets",
    "row_to_centerline_every_street_width_ft": "right-of-way width every street takes",
    "row_to_centerline_every_street_width_by_class": "right-of-way width every street takes, by class",
    "row_to_centerline_county_facility_width_ft": "right-of-way width of a county road in the city",
    "row_to_centerline_every_street_widened_ft": "right-of-way added where the street is on the bicycle map",
    "row_to_centerline_every_street_widened_curb_ft": "right-of-way added there for a lane between curbs",
    "row_to_centerline_class_by": "street classes for right-of-way, whose plan",
    "row_to_centerline_stated_as_width": "right-of-way stated as whole width",
    "row_to_centerline_by_designation": "right-of-way by class and plan designation",
    "min_lot_sqft_before_dedication": "min. lot area measured before the road strip",
    "arterial_setback_from_centerline_ft": "arterial special setback, from the centre line",
    "arterial_setback_from_row_ft": "arterial special setback, behind the planned right-of-way",
    "setback_north_ft": "setback from a lot line to the north (by bearing)",
    "setback_east_west_ft": "setback from a lot line to the east or west (by bearing)",
    "setback_north_street_credit_ft": "street credit toward the north setback",
}


#: What every row_to_centerline_* field means, said once.
_ROW_TO_CENTERLINE = (
    "the zone's own yards are measured. Two forms come to the same line: a "
    "DEDICATION (Washington County CDC 302-2.14 C(1) and 303 to 307, 375, 390: "
    "25 / 30 / 37 / 45 ft for local street, neighborhood route, collector, "
    "arterial, recorded before the first building permit; Oregon City "
    "16.12.011.B to the right-of-way of Table 16.12.016) moves the lot line, and "
    "an ADDED SETBACK (Sherwood 16.106.030 D, 26 / 32 / 32 / 37 / 61 ft; King "
    "City 16.80.060 A; Milwaukie 19.501.2.A) keeps the strip unbuilt. Either "
    "way the lot loses the stated distance less the street's existing "
    "half-width, never below zero, on that street line only. Held per class "
    "(or per street name) because the distance turns on the street, a fact "
    "about ONE lot line; flats/geom/dedication.py measures the half-width and "
    "reads the class or name per line. An unmeasured line gives up the whole "
    "distance; an unread class or name takes the deepest the zone states."
)


_F: tuple[FieldDef, ...] = (
    # --- use permission -------------------------------------------------
    FieldDef(
        "quadplex_allowed",
        "bool",
        "Fourplex permitted by right in this zone.",
        nza="4_family_treatment",
    ),
    # --- setbacks -------------------------------------------------------
    FieldDef("setback_front_ft", "length_ft", "Minimum front setback.", False, "front_setback"),
    FieldDef("setback_side_ft", "length_ft", "Minimum interior side setback.", False, "side_setback"),
    FieldDef(
        "setback_side_total_ft",
        "length_ft",
        "Minimum COMBINED side setback, where the code regulates the pair "
        "rather than either yard: Lake Oswego's R-7.5 cell reads \"Total 15, "
        "5 min.\" Held apart from setback_side_ft because halving it invents "
        "a number the document does not print, and because the pair and the "
        "per-side floor bind differently -- the pair takes width off the lot, "
        "the floor says where the building may sit on what is left.",
        False,
        "side_setback",
    ),
    FieldDef(
        "setback_side_larger_ft",
        "length_ft",
        "The LARGER of two unequal side setbacks, where the code names both: "
        "Milwaukie 19.301.5.A, \"one side yard shall be at least 5 ft and one "
        "side yard shall be at least 10 ft\" (Steph 2026-11-18, rulings.yaml "
        "2026-11-18-milwaukie-side-yards-5-and-10). setback_side_ft holds the "
        "smaller, on every side lot line; this one is owed on ONE side lot "
        "line, and the envelope lays it on whichever of the lot's two lets "
        "the building fit -- on every side line where they do not fall in "
        "two. Held as printed, not as a sum: the pair's total is printed "
        "nowhere.",
        False,
        "side_setback",
    ),
    FieldDef(
        "setback_side_max_ft",
        "length_ft",
        "MAXIMUM side setback, read as holding EVERY side wall to the side "
        "lot line it faces: Hillsboro Tables 12.22.460-1 and 12.22.560-1, "
        "\"Side Yard (all structures) 5 feet\" (SCR-MD, SCR-HD; Steph "
        "2026-11-09, rulings.yaml 2026-11-09-hillsboro-scr-side-max-both), "
        "and Table 12.21.850-1's 15 ft (SCR-DNC; Steph 2026-11-10). "
        "The screen measures the drawn building's distance from each side lot "
        "line: within it on every one passes; beyond it on any is held out "
        "of GREEN (MEASURE-SIDE-MAX-BOTH), never failed, because the code may "
        "yet be read as one wall (FOLLOWUPS 170). Absent, no side maximum.",
        True,
    ),
    FieldDef("setback_rear_ft", "length_ft", "Minimum rear setback.", False, "rear_setback"),
    FieldDef(
        "setback_street_side_ft",
        "length_ft",
        "Minimum street-side setback on a corner lot.",
        False,
        "corner_side_setback",
    ),
    FieldDef(
        "setback_alley_side_ft",
        "length_ft",
        "Minimum side setback on the ONE side lot line that abuts an alley. "
        "Held apart from setback_side_ft, which is one number for both side "
        "lines, because Portland 33.110.220.D.9 / 33.120.220.B.3.g waive the "
        "side setback \"from a lot line abutting an alley\" and a waiver on "
        "the shared number would open the far side yard too. The envelope "
        "applies it to the side edge on the alley and to no other; absent, "
        "that line takes setback_side_ft.",
        False,
    ),
    FieldDef(
        "setback_scenic_corridor_ft",
        "length_ft",
        "Minimum setback from a street lot line that abuts a mapped scenic "
        "corridor (Portland 33.480.040.B.2.a and Table 480-1: 20 ft in most "
        "base zones, 3 ft in RM2). A fact about ONE street line, so it is "
        "held apart from setback_front_ft and read per line: the envelope "
        "gives a street edge flagged on_scenic the larger of this and its "
        "class's number, and no other edge; absent, no line takes it.",
        False,
    ),
    FieldDef(
        "setback_street_off_corridor_ft",
        "length_ft",
        "Minimum setback from a street lot line that is NOT on a mapped "
        "corridor stretch, in a zone whose street setback turns on one "
        "(Portland Map 130-1: 10 ft on the stretch, none elsewhere, "
        "33.130.215.B.1.a). Held apart from setback_front_ft, which carries "
        "the 10 behind the lot-level civic_corridor_setback -- true when ANY "
        "street line is on a stretch -- because a variant on the shared "
        "number would give the side street of a corner lot on Division the "
        "corridor's number, or the corridor line the side street's. The "
        "envelope applies it to a street edge read surely off every stretch "
        "and to no other; absent, or where the zone also states a "
        "street-side setback, every street line takes its class's number.",
        False,
    ),
    FieldDef(
        "setback_street_across_nonresidential_ft",
        "length_ft",
        "Minimum setback from a street lot line that is off every mapped "
        "corridor stretch AND read with no zone across the street that the "
        "code's across-the-street setback names (Portland 33.130.215.B.1.b: "
        "5 ft from a street lot line facing an RF through RM2 or RMP zone "
        "across a local service street, none otherwise). Held apart from "
        "setback_front_ft and setback_street_off_corridor_ft, which carry the "
        "5 on every street line -- the tight reading, since the street's class "
        "is not held -- because the zone across is a fact about ONE street "
        "line. The envelope applies it to a street edge flagged both "
        "off_corridor and across_clear and to no other; absent, every street "
        "line keeps the across-the-street number.",
        False,
    ),
    FieldDef(
        "setback_street_side_no_drive_ft",
        "length_ft",
        "Minimum street-side yard on a corner lot where the driveway uses "
        "another street (Canby 16.18.030.D.1: \"twenty feet on side with "
        "driveway; fifteen feet for all other street sides\"). Held apart "
        "from setback_street_side_ft, which keeps the driveway side's larger "
        "number because which street the drive uses is a fact of the drawn "
        "plan, not the lot. The screen tries a lot that is not GREEN once "
        "more with this number on the street side and keeps that answer only "
        "where the drawn drive reaches its parking from another street "
        "(flats.ingest.quadfit.street_side_drive_checked; Steph 2026-12-07); "
        "absent, the street side keeps setback_street_side_ft.",
        False,
    ),
    FieldDef(
        "row_to_centerline_local_ft",
        "length_ft",
        "How far from the centre line of a local street a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_neighborhood_route_ft",
        "length_ft",
        "How far from the centre line of a neighborhood route a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_collector_ft",
        "length_ft",
        "How far from the centre line of a collector a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    # Multnomah County's Design and Construction Manual splits the collector
    # in two (Table 2.2.2: Major Collector, Neighborhood Collector), each with
    # its own right-of-way; held apart rather than folded into the collector
    # row, so each class keeps the width its own row prints.
    FieldDef(
        "row_to_centerline_neighborhood_collector_ft",
        "length_ft",
        "How far from the centre line of a neighborhood collector a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_major_collector_ft",
        "length_ft",
        "How far from the centre line of a major collector a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_arterial_ft",
        "length_ft",
        "How far from the centre line of an arterial a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_minor_arterial_ft",
        "length_ft",
        "How far from the centre line of a minor arterial a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_major_arterial_ft",
        "length_ft",
        "How far from the centre line of a major arterial a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_principal_arterial_ft",
        "length_ft",
        "How far from the centre line of a principal arterial a lot's building line must sit before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_named_ft",
        "street_table",
        "The same distance from the centre line, listed by STREET NAME rather than "
        "by class: King City 16.80.060 A (Beef Bend Road, 131st Avenue and Fischer "
        "Road 33 ft; 116th Avenue and Royalty Parkway 30 ft), Milwaukie Table "
        "19.501.2.A (29 major streets at 25, 30 or 40 ft). Held as a list of "
        "[street as the code prints it, feet]; a stretch the code names in brackets "
        "is not read, so the distance holds along the whole street, and a street "
        "listed twice takes the deeper. A street listed with no figure (null) is "
        "one the code names and leaves to someone else -- King City's Pacific "
        "Highway, \"as determined by the Oregon Department of Transportation\" -- "
        "and is read like an unread name, the deepest the zone states. A street "
        "the list leaves out takes "
        "row_to_centerline_other_ft where the code states one, else none. "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_named_width_ft",
        "street_table",
        "The WHOLE right-of-way width, both sides of the centre line together, "
        "listed by STREET NAME where the zone's other distances are distances to "
        "the centre line: Washington County's Cedar Hills - Cedar Mill Area of "
        "Special Concern 12, \"ROW shall be 98 feet\" on Murray, Barnes and "
        "Cornell Roads between named cross streets. Held as printed, a list of "
        "[street with its stretch in brackets, width]; half of each row is read "
        "as a row_to_centerline_named_ft row, stretch and all. "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_other_ft",
        "length_ft",
        "The distance from the centre line for every street a "
        "row_to_centerline_named_ft list leaves out, where the code states one "
        "(King City 16.80.060 A.2.g, \"All other city streets -- Twenty-five feet\"). "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_every_street_width_ft",
        "length_ft",
        "The WHOLE right-of-way width, both sides of the centre line together, "
        "that the code requires every street to be dedicated to by default, "
        "whatever its class or name: Milwaukie MMC 19.708.1.D.3 and 19.708.2 "
        "take the \"Full-Width Cross-Section\" of the Public Works Standards, "
        "whose table 5.0030 prints right-of-way up to 89 feet. Held as printed; "
        "half of it is a distance every street line reaches at the least, a "
        "street a row_to_centerline_named_ft list holds included (the deeper of "
        "the two governs). "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_every_street_width_by_class",
        "street_table",
        "The row_to_centerline_every_street_width_ft width BY STREET CLASS, "
        "where the code prints it so: Milwaukie PWS 5.0030's full-width "
        "right-of-way column (Arterial 89, Collector 74, Neighborhood 68, Local "
        "68, Truck Route 89, Transit Route 89 ft, the top of each printed "
        "range). Held as a list of [class as printed, whole width]; the class "
        "is read off the row_to_centerline_class_by map and the route rows off "
        "the city's modal maps (flats/geom/dedication.py WIDTH_ROWS). A line "
        "whose class is unread, or that the code sends elsewhere (a downtown "
        "zone), keeps row_to_centerline_every_street_width_ft. "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_county_facility_width_ft",
        "length_ft",
        "The WHOLE right-of-way width a county road inside the city is "
        "dedicated to, where the code sends the county's streets to the "
        "county's standards: Milwaukie MMC 19.708.1.D.1, \"County facilities "
        "must be designed consistent with County standards\" -- the county's "
        "widest class row, Comprehensive Plan Figure 5-1b's minor arterial "
        "122 ft. Held as printed; half of it is a distance a street line the "
        "city's county-roads map puts on a county road (or cannot read) "
        "reaches at the least (flats/geom/dedication.py "
        "COUNTY_FACILITY_MAPS). "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_every_street_widened_ft",
        "length_ft",
        "The most right-of-way, both sides together, the code adds to a "
        "street's row_to_centerline_every_street_width_by_class width where "
        "a map of the city's draws the street and no row prints a full width "
        "for it: Milwaukie PWS 5.0030 item 3, \"Where shared lanes or bicycle "
        "boulevards are planned, up to an additional 6 ft of travel lane "
        "width\". Half of it, and of "
        "row_to_centerline_every_street_widened_curb_ft, is added to a line "
        "the bicycle map draws (flats/geom/dedication.py WIDENED_BY). "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_every_street_widened_curb_ft",
        "length_ft",
        "What the code adds, both sides together, on top of "
        "row_to_centerline_every_street_widened_ft for a travel lane between "
        "curbs: Milwaukie PWS 5.0030 item 2, \"Where a travel lane is located "
        "between curbs, an additional 2 ft of travel lane width will be "
        "provided\". Read only with that field (flats/geom/dedication.py "
        "WIDENED_CURB_FIELD). "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_stated_as_width",
        "bool",
        "True where the code states the WHOLE right-of-way width for each class, "
        "both sides of the centre line together, rather than the distance from "
        "it: Oregon City Table 16.12.016 prints 54 to 126 feet of right-of-way. "
        "The row_to_centerline_*_ft values then hold the printed width and half "
        "of it is the distance (flats/geom/dedication.py), so the number on file "
        "is the number on the page.",
        None,
    ),
    FieldDef(
        "row_to_centerline_by_designation",
        "street_table",
        "The right-of-way by street class AND by the comprehensive plan "
        "designation of the land beside the street, where the code keys it to "
        "both: Oregon City Table 16.12.016 (local 62 / 60 / 54 ft for mixed use "
        "or commercial / industrial / residential). Held as a list of [class / "
        "designation, feet], the class as the code prints it; the "
        "row_to_centerline_*_ft class fields keep each class's WIDEST row, "
        "which a line takes unless the zones on both sides of it stand in for "
        "the designations (Steph 2026-10-14, FOLLOWUPS 82; flats/geom/"
        "dedication.py DESIGNATIONS). Halved like the class fields where "
        "row_to_centerline_stated_as_width. The distance is reached before "
        + _ROW_TO_CENTERLINE,
        False,
    ),
    FieldDef(
        "row_to_centerline_class_by",
        "enum",
        "Whose Transportation System Plan classifies the streets the "
        "row_to_centerline_*_ft classes are read against: the county's for "
        "Washington County's districts (and its pockets inside cities), the "
        "city's own for Sherwood, Oregon City, Tigard, Milwaukie, Gresham and Wilsonville (whose "
        "class picks a row_to_centerline_every_street_width_by_class row), "
        "Clackamas County's road inventory for its unincorporated districts, and "
        "Multnomah County's Road Functional Classification for its urban "
        "MR-4 and LR districts, and for Gladstone and Sandy (no class map "
        "held) the quiet streets Metro and OpenStreetMap both call local, and for "
        "Forest Grove the streets its traced TSP Figure 8-1 leaves out that both call "
        "local. Picks the map "
        "(flats/geom/dedication.py CLASS_BY_MAP); a class no map reads is the "
        "deepest distance the zone states.",
        None,
        choices=(
            "washington_county", "sherwood", "oregon_city", "tigard", "milwaukie",
            "clackamas_county", "multnomah_county", "gresham", "wilsonville",
            "gladstone", "sandy", "forest_grove", "molalla",
        ),
    ),
    FieldDef(
        "arterial_setback_from_centerline_ft",
        "length_ft",
        "A special setback on every ARTERIAL street line, the centre-line half: "
        "the building stands at least this far from the street's centre line, or "
        "arterial_setback_from_row_ft behind the planned right-of-way, whichever "
        "is greater (Wilsonville 4.177(.02)C.3: \"55 feet from the centerline or "
        "25 feet from the right-of-way designated on the Master Plan\"). Read per "
        "line as the least yard behind the line the dedication leaves, never "
        "added to the zone's own yard; a line whose class the "
        "row_to_centerline_class_by map leaves unread takes it "
        "(flats/geom/dedication.py Rule.yard_floor).",
        False,
    ),
    FieldDef(
        "arterial_setback_from_row_ft",
        "length_ft",
        "The other half of arterial_setback_from_centerline_ft: how far behind the "
        "planned right-of-way line the building stands on every ARTERIAL street "
        "line, whichever of the two is greater (Wilsonville 4.177(.02)C.3, 25 ft).",
        False,
    ),
    FieldDef(
        "min_lot_sqft_before_dedication",
        "bool",
        "True where the code measures the minimum lot area of the one-lot plan "
        "on the lot BEFORE the right-of-way strip of the row_to_centerline_* "
        "fields is handed over: Washington County 302-7.1 A to 307-7.1 A, "
        "\"based on lot size prior to any right-of-way dedications\", and 375's "
        "Table B footnote; Milwaukie 19.504.2, no lot area reduced below the "
        "minimum \"except by dedication or conveyance for a public use\". "
        "Absent, the strip comes off the lot area the minimum lot area and the "
        "coverage cap are measured on (flats/geom/dedication.py strip_sqft), "
        "the conservative side. Never read for the unit lots a plat makes: "
        "those are measured as drawn, after the dedication (375's footnote: "
        "\"based on actual proposed lot sizes regardless of any right-of-way "
        "dedication\").",
        None,
    ),
    FieldDef(
        "setback_north_ft",
        "length_ft",
        "Minimum distance from the building to a site line NORTH of it, "
        "measured on a north-south axis rather than square to the line: "
        "Clackamas ZDO 1005.02(L)(1), \"The minimum distance on a "
        "north-south axis between any building and a site area line north "
        "of said building\", drawn as a 60-degree line from the top of the "
        "structure (`from_top_degrees`). A rule about which way a line "
        "FACES, so no setback class holds it: the envelope sweeps every "
        "segment of the taxlot ring this far south and takes the swept "
        "ground off (:mod:`flats.geom.bearing`) -- the full distance "
        "behind a line facing due north, none behind one facing south, "
        "the north-facing component between, a curve one segment at a "
        "time. A line on a public road owes it less "
        "`setback_north_street_credit_ft`. Absent, no line owes it.",
        False,
    ),
    FieldDef(
        "setback_north_street_credit_ft",
        "length_ft",
        "What a public road on the north line counts toward "
        "`setback_north_ft`, besides the road itself: ZDO 1005.02(L)(1)(a), "
        "\"The separation distance may include intervening streets plus 15 "
        "feet into the property north of the street\". The road's own "
        "width is not measured and counts as nothing. Absent, a road "
        "counts for nothing at all.",
        False,
    ),
    FieldDef(
        "setback_east_west_ft",
        "length_ft",
        "Minimum distance from the building to a site line east or west of "
        "it, measured on an east-west axis: Clackamas ZDO 1005.02(L)(3), "
        "a 15-degree line from the top of the structure, \"except when "
        "abutting a public, County or state road\". Swept per segment like "
        "`setback_north_ft`, east and west: the full distance behind a "
        "line facing due east or west, none behind one facing north or "
        "south, the east-west component between; a segment on a public "
        "road owes none. Absent, no line owes it.",
        False,
    ),
    FieldDef(
        "setback_front_max_ft",
        "length_ft",
        "MAXIMUM front setback — forces the building toward the street. "
        "Gresham DRL and Fairview base zones impose these.",
        True,
        "max_front_setback",
    ),
    FieldDef(
        "setback_street_side_max_ft",
        "length_ft",
        "MAXIMUM corner side yard: the farthest the building may stand from "
        "the side lot line abutting a street on a corner lot. Oregon City "
        "17.29.060.G.3, MUC-2, \"Corner side yard abutting street: Twenty "
        "feet\" (17.zoning.txt#L7162); a corner side yard's width is \"the "
        "minimum distance from the side lot line abutting the street to the "
        "main building\" (17.04.1530, #L3871-L3875), so the drawn building's "
        "NEAREST point is measured. Read on the streets the maximum front "
        "setback measures (`LotFacts.front_max_streets`): with one front "
        "named, every other street; with none or several, every street. "
        "Within it passes; beyond it, a corner with one street measured, or "
        "nothing drawn, is held out of GREEN (MEASURE-STREET-SIDE-MAX), never "
        "failed. Absent, no street-side maximum.",
        True,
    ),
    FieldDef(
        "setback_front_max_streets",
        "enum",
        "Which of a lot's streets the maximum front setback "
        "(`setback_front_max_ft`) holds the building to, where a corner or "
        "through lot has more than one (FOLLOWUPS 147). `every`: each street "
        "line (Tigard Table 18.280.1, a maximum for both the front and the "
        "street side). `front`: the front lot line alone, as the street "
        "lines were cut: on a corner every street line is a front there, so "
        "a corner is read as absent. `named_front`: the front lot line the "
        "code names on a corner (`front_lot_line_corner`, the narrowest "
        "frontage or the entrance's street) alone, the second street a "
        "street side the maximum does not reach (Oregon City 17.04.490; "
        "front-max-l8); a corner no plan names a front on, a through lot and "
        "a lot on three streets are read as `front`. `one`: any one "
        "street, the applicant's pick. `corner_every`: both streets of a "
        "corner lot, and on a through lot or a lot on three streets the ones "
        "the code picks by a class FLATS does not hold (Portland "
        "33.130.215.C.2.c, the highest transit street classification). "
        "`conditional`: only on a street or in a district FLATS does not hold, "
        "so the maximum may not reach the lot at all: a building within it "
        "passes, and one beyond it is held out of GREEN, never failed "
        "(Portland Table 150-2, transit streets and "
        "Pedestrian Districts). "
        "`transit_or_district`: the same condition read off the city's own "
        "maps (Portland Table 120-4 and 33.120.220.C.1, FOLLOWUPS 205): the "
        "streets on the Transportation System Plan's transit map, or every "
        "street of a lot in or touching a Pedestrian District; a lot whose "
        "every street the map reads clear, outside every district, owes no "
        "maximum. A building beyond it on a street it reaches is held out of "
        "GREEN, never failed, and a lot off the maps is read as `conditional`. "
        "Sandy reads it off its traced TSP Figure 13 and its bus routes, with "
        "no district (SDC 17.82.10; flats/geom/pdx_transit.py front_max_map). "
        "`transit_or_district_settled`: `transit_or_district`, where the code "
        "leaves no relief once its owed streets are settled (Portland RM1-RM4 "
        "and RX, 33.120.220.C.1.b-c; the open porch it counts is one the pod "
        "lacks): a building beyond the maximum on a street owed with no "
        "choice left -- one transit street outside a district, two meeting "
        "at a corner, every street of a corner or one-street lot in one -- "
        "fails; every other lot reads as `transit_or_district`. "
        "`transit_else_one`: the lot's transit streets on the same map, or "
        "where it fronts none, one street of the applicant's choosing "
        "(Portland CE outside a Pedestrian District, 33.130.215.C.2.d): a "
        "building within the maximum on every street the map does not read "
        "clear (any one where it reads them all clear) passes, one beyond it "
        "on every street fails, and a lot off the maps is read as absent. "
        "Absent, nothing says which: the screen passes a building within the "
        "maximum of every street, fails one beyond it on every street, and "
        "holds the rest out of GREEN.",
        choices=(
            "every",
            "front",
            "named_front",
            "one",
            "corner_every",
            "conditional",
            "transit_or_district",
            "transit_or_district_settled",
            "transit_else_one",
        ),
    ),
    FieldDef(
        "setback_front_max_facade_pct",
        "percent",
        "Share of the street-facing facade that must stand within the "
        "maximum front setback (`setback_front_max_ft`): Portland "
        "33.130.215.C.1, \"At least 50 percent of the length of the ground "
        "level street-facing facade of the building must meet the maximum "
        "setback standard\". Absent, the screen passes a building whose whole "
        "facing wall is within the maximum and fails one whose nearest point "
        "is beyond it, and holds a wall turned between the two out of GREEN.",
        False,
    ),
    FieldDef(
        "setback_front_max_measure",
        "enum",
        "What the code measures the maximum front setback "
        "(`setback_front_max_ft`) to, where it is not the building's facade "
        "(FOLLOWUPS 323). `primary_entrance`: a main door (Molalla Table "
        "17-2.2.040.D, \"At least one primary building entrance shall be built "
        "no farther from the street right-of-way than the build-to line\"). "
        "`structure_share`: a share of the building's own ground within the "
        "yard (Estacada 16.26.040 (C)(1), \"fifty (50) percent of a primary "
        "structure is placed within the required yard area\"). The screen "
        "still reads the facade there; a miss is not one it proves or moves "
        "the building for (flats/ingest/front_max_place.py). Absent, the facade.",
        False,
        choices=("primary_entrance", "structure_share"),
    ),
    FieldDef(
        "setback_garage_entrance_ft",
        "length_ft",
        "Minimum setback to a garage entrance / vehicle door.",
        False,
    ),
    FieldDef(
        "min_building_separation_ft",
        "length_ft",
        "Minimum distance between two primary buildings on the SAME lot -- "
        "Fairview 19.30 calls it a special yard and asks ten feet. It is not a "
        "setback: no lot line is involved, and it binds only where the pod is "
        "going onto a lot that already holds a house, or where a site plan "
        "puts two pods on one parcel. Both are ordinary, and neither is "
        "visible to any of the lot-line fields.",
        False,
    ),
    # --- lot dimensions -------------------------------------------------
    FieldDef("min_lot_sqft", "area_sqft", "Minimum lot area for a fourplex.", False, "min_lot_size"),
    FieldDef(
        "detached_min_lot_sqft",
        "area_sqft",
        "Minimum lot area the zone sets for a detached single-unit dwelling. "
        "Not a standard the pod meets: it is the ceiling OAR 660-046-0220(2)(a)(B) "
        "(2027) puts on a Large City's quadplex minimum lot, read from the same "
        "zone's own row and applied by the state layer's `parity` rule. Encoded "
        "only where the zone's code prints the figure; where it is absent the "
        "city's quadplex minimum stands, the cautious answer.",
        False,
    ),
    FieldDef("min_lot_width_ft", "length_ft", "Minimum lot width.", False, "min_lot_width"),
    FieldDef(
        "min_average_lot_width_ft",
        "length_ft",
        "Minimum average lot width, where a code states one beside the width "
        "at the front lot line. A second standard on the same axis, not a "
        "refinement of the first: West Linn CDC 02.030 defines lot width as "
        "the distance between the side lot lines at right angles to the lot "
        "depth and then says \"Average lot width is measured at the midpoints "
        "of opposite lot lines\", so a lot forty-five feet wide at the street "
        "and ninety feet wide behind satisfies a 45 ft front-line row and an "
        "80 ft average row, and fails a single field set to either number "
        "alone. Two rows, two measurements, two fields.",
        False,
    ),
    FieldDef("min_frontage_ft", "length_ft", "Minimum street frontage.", False, "min_frontage"),
    FieldDef(
        "min_frontage_one_street",
        "bool",
        "True where the frontage minimum is owed on ONE street, not summed "
        "over every street the lot touches. PCC 33.120.206.C.1: \"unless the "
        "site has at least 90 feet of frontage on a street\" -- a through lot "
        "50 ft wide on each of two streets has 100 ft of frontage and 50 on "
        "any street. The screen then reads `min_frontage_ft` against the "
        "longest of the lot's streets (`LotFacts.street_lines_ft`), and "
        "leaves it unchecked where the streets were not measured.",
    ),
    FieldDef(
        "min_frontage_line",
        "enum",
        "Which line a minimum street frontage is owed on, where the code "
        "says (FOLLOWUPS 175). On a lot with one street it changes nothing. "
        "On a corner or through lot, unstated, the screen passes the lot "
        "only on its SHORTEST street and holds it as a question where only "
        "its streets added together clear the number. `front`: the front "
        "lot line (MCC 39.4245 \"Minimum Front Lot Line Length\"; Hillsboro "
        "12.01.500 \"the length of the front lot line\"), so never the sum: "
        "the shortest street passes, the longest is a question, both short "
        "fails -- and where `front_lot_line_corner` is `shortest` the "
        "shortest is the answer. `radius_end`: one street, and on a corner "
        "lot measured \"from the corner radius end point to the property "
        "corner\" (Gresham Table 4.0130 G.2, 4.0430 notes 8 and 11, 4.1130) "
        "-- each street without its share of the rounded corner "
        "(`LotFacts.street_lines_curve_end_ft`).",
        None,
        choices=("front", "radius_end"),
    ),
    FieldDef(
        "min_frontage_street_end",
        "enum",
        "Whether a lot line abutting the end of a street counts as frontage. "
        "`excluded`: it does not (Hillsboro 12.50.110 D.4, \"Property "
        "abutting the end of a public or private street not ending in a "
        "cul-de-sac ... shall not be considered as having lot frontage\"), so "
        "the screen reads the frontage minimum over the lot's streets less "
        "their end lines (`LotFacts.street_lines_off_end_ft`, "
        "`flats.geom.stub_end`): a lot left with none has no frontage. "
        "Unstated: every street line counts.",
        None,
        choices=("excluded",),
    ),
    FieldDef(
        "min_lot_depth_ft",
        "length_ft",
        "Minimum lot depth, front line to rear line. Distinct from lot area: a "
        "lot can hold the required square footage and still be too shallow to "
        "fit the pod between its front and rear setbacks, which is the exact "
        "shape a townhome on a wide-shallow lot fails in.",
        False,
    ),
    FieldDef(
        "max_lot_depth_ratio",
        "ratio",
        "Maximum lot depth as a multiple of lot width — Fairview 19.30 caps it "
        "at three. A ceiling on depth rather than a floor, and it is written "
        "against the width rather than in feet, so it cannot be folded into "
        "`min_lot_depth_ft` without losing what it says.",
        True,
    ),
    FieldDef(
        "lot_of_record_relief",
        "enum",
        "What an existing lot of record is let off on the single-lot path, "
        "where the code says a lot of record that misses a lot standard may "
        "be developed anyway. `lot_area`: the minimum lot area (Gresham Table "
        "4.0130 note 2). `lot_dimensions`: minimum lot area, minimum frontage "
        "and the depth ratio, and a lot that misses any of them is then "
        "exempt from the minimum density (Gresham 4.0431.C). `lot_standards`: "
        "lot area, width, average width, depth, frontage and the depth ratio "
        "(Milwaukie 19.501.1). `lot_shape`: the same without the area, where "
        "an undersized lot of record may hold only a house (Troutdale 5.350). "
        "`lot_area_frontage`: area and frontage (MCC 39.3140). "
        "`lot_area_width_depth`: area, width and depth (Happy Valley "
        "16.72.040). `lot_width`: width alone (Beaverton 30.15, Canby "
        "16.08.080 C). None of these lifts a minimum density except "
        "`lot_dimensions`. Every existing taxlot is taken as a lot of record "
        "(Steph 2026-10-21, rulings.yaml "
        "2026-10-21-existing-taxlots-are-lots-of-record). Never reaches the "
        "unit-lots path, which makes new lots.",
        None,
        choices=(
            "none",
            "lot_area",
            "lot_dimensions",
            "lot_standards",
            "lot_shape",
            "lot_area_frontage",
            "lot_area_width_depth",
            "lot_width",
        ),
        label="lot-of-record relief",
    ),
    FieldDef(
        "lot_of_record_floor_sqft",
        "area_sqft",
        "The smallest lot `lot_of_record_relief` lets off the minimum lot "
        "area, where the code prints one: Hillsboro 12.30.300 A and Estacada "
        "16.84.040 hold a lot under the zone's single-dwelling minimum to a "
        "house, a duplex or a townhouse, and MCC 39.3140 (B) stops at 3,000 "
        "sq ft. Below it the area row stands. Touches nothing but the area.",
        False,
        label="lot-of-record relief floor",
    ),
    FieldDef(
        "lot_of_record_relief_base_only",
        "bool",
        "True where the code's lot-of-record relief reaches only the zone's "
        "own lot-size table, and a number a variant of the same field brings "
        "in from another section still binds. PCC 33.120.205 C.3 lets a lot "
        "of record off Table 120-3, and in RX that table's row is the 10 ft "
        "front lot line (`min_frontage_ft`'s base); 33.120.206's 90 ft on "
        "Map 120-2 sites is a variant of the same field and a separate "
        "section C.3 does not reach. The screen then lets a lot off a "
        "standard only where the base number was the one it was held to.",
        label="lot-of-record relief reaches the table only",
    ),
    FieldDef(
        "lot_of_record_condition",
        "enum",
        "What the code's lot-of-record relief depends on that the data does "
        "not hold, where it does. `creation_date`: the lot's date or history "
        "of creation. `adjoining_ownership`: who has owned the land beside "
        "it. `per_dwelling_area`: whether a relief from the area requirement "
        "reaches an area stated per dwelling, which also sets how many homes "
        "a lot holds. A lot let off under such a relief is held at YELLOW "
        "with MEASURE-LOT-OF-RECORD, never GREEN: Steph's 2026-10-21 ruling "
        "says the lot is legal, not when it was made or who owned next door.",
        None,
        choices=("none", "creation_date", "adjoining_ownership", "per_dwelling_area"),
        label="lot-of-record relief condition",
    ),
    FieldDef(
        "land_division_parent_standards",
        "bool",
        "True where splitting the building onto one lot per unit is judged "
        "against the standards for the ORIGINAL lot, not against a fresh set "
        "for each resulting lot. Oregon states this for every middle housing "
        "land division (ORS 92.031(2)(b)), which is why the split-plat path "
        "does not multiply a zone's minimum lot area by four.",
    ),
    # --- bulk -----------------------------------------------------------
    FieldDef("max_height_ft", "length_ft", "Maximum building height.", True, "max_height"),
    FieldDef(
        "max_height_stories",
        "count",
        "MAXIMUM building height where the code counts storeys instead of "
        "feet. Gresham's SC and SC-RJ read \"10 stories\" in Table 4.0430 and "
        "the chapter prints no figure in feet for them anywhere; GDC 3.0100 "
        "defines a story by which floor surfaces bound it and never says how "
        "tall one is, so every conversion to feet is an invention. Held as "
        "its own field rather than converted because a storey count is a "
        "different measurement, not a different spelling: a pod with one tall "
        "ground floor can clear the count and fail the feet, and the two are "
        "checked against different things about the design. A zone that "
        "states this has answered the height question, so it stands in for "
        "`max_height_ft` in the required-field check rather than beside it.",
        True,
        "max_height",
    ),
    FieldDef(
        "max_building_width_ft",
        "length_ft",
        "MAXIMUM width of the building itself, measured across it rather than "
        "from any lot line. West Linn CDC 25.070(C)(8) is the one instance in "
        "this corpus -- \"No building shall exceed 35 feet in overall width\" "
        "in the Willamette Historic District -- and it is the only standard "
        "read so far that the catalog pod fails on its own dimensions rather "
        "than on how it sits: 56 ft by 36 ft is over the cap whichever way it "
        "is turned. Not a setback, and not foldable into one: a setback says "
        "where a building may stand and this says how big it may be, so a lot "
        "with room to spare on every yard still fails it.",
        True,
    ),
    FieldDef(
        "roof_style_book_unread",
        "bool",
        "True where the code binds new housing to the architectural styles of "
        "a design book the corpus does not hold, so the roof form the styles "
        "allow is unread: Wilsonville WC 4.125(.23)(C) holds middle housing "
        "in the Village zone to the Villebois Architectural Pattern Book's "
        "Architectural Styles (the Village Center Architectural Standards "
        "inside the Village Center). The pod's roof is flat, and a style "
        "that refuses a flat roof makes it RED (rulings.yaml "
        "2026-10-21-pod-roof-flat); unread, it is YELLOW with "
        "ROOF-STYLE-BOOK-UNREAD, never GREEN. A design that states a pitched "
        "roof owes nothing. Optional: absent means no such book binds.",
        False,
    ),
    FieldDef(
        "front_porch_within_ft",
        "length_ft",
        "A home within this distance of the public sidewalk or the front "
        "property line, whichever is closer, must have a front porch: Oregon "
        "City OCMC 17.22.050.A in the South End Concept Plan area, \"within "
        "twenty feet\", a porch of at least eighty square feet, no dimension "
        "under six feet, covered. The pod has no porch (rulings.yaml "
        "2026-11-08-no-porch-end-door), so the drawn building must stand "
        "farther from every street line than this (flats.ingest.porch); "
        "within it is RED (Steph 2026-11-28, rulings.yaml "
        "2026-11-28-oregon-city-south-end-porch-red). Milwaukie MMC "
        "19.505.5.C with C.5, townhouses only (on their own lots, the "
        "`unit_lots` plan): the design standards apply \"when the closest "
        "wall of the street-facing facade is within 50 ft of a front or "
        "street side lot line\", and a townhouse must have a covered porch "
        "at least 5 ft deep or front steps rising 3 to 8 ft; the same RED "
        "(Steph 2026-12-05, 2026-12-05-milwaukie-townhouse-porch-red). "
        "Stored as printed; the screen asks the building to stand past it. "
        "Optional: absent means no such rule was read.",
        False,
    ),
    FieldDef(
        "front_porch_min_sqft",
        "area_sqft",
        "The least area of the front porch every home must have, at any "
        "distance from the street: Oregon City OCMC 17.21.050.A in the Park "
        "Place Concept Plan area, \"Each residence shall contain a front "
        "porch ... at least eighty square feet\". The pod has no porch "
        "(rulings.yaml 2026-11-08-no-porch-end-door), so wherever it reaches "
        "the check fails, RED (extended by the coordinator from Steph's "
        "South End ruling, 2026-11-28-oregon-city-south-end-porch-red). "
        "Tigard TDC 18.280.040.I, \"Each rowhouse in a grouping must include "
        "a porch that is a minimum of 48 square feet\", the same RED (Steph "
        "2026-11-30, rulings.yaml 2026-11-30-tigard-rowhouse-porch-red). "
        "Optional: absent means no such rule was read.",
        False,
    ),
    FieldDef(
        "front_porch_min_depth_ft",
        "length_ft",
        "The least depth of the covered porch every primary entrance must "
        "have: Sandy SDC 17.82.20, the second C, \"Primary dwelling entrances "
        "... shall include a covered porch at least five feet in depth\", on "
        "all residential development adjacent to a transit street (17.82.10; "
        "`front_porch_streets: transit`). The pod has no porch (rulings.yaml "
        "2026-11-08-no-porch-end-door), so wherever it reaches the check "
        "fails, RED (Steph 2026-12-05, rulings.yaml "
        "2026-12-05-sandy-townhouse-porch-red). Stored as printed. Optional: "
        "absent means no such rule was read.",
        False,
    ),
    FieldDef(
        "front_porch_streets",
        "enum",
        "Which lots `front_porch_min_depth_ft` reaches. `transit`: only a lot "
        "adjacent to a transit street, read off the map the maximum front "
        "setback reads (`setback_front_max_streets: transit_or_district`; "
        "Sandy SDC 17.82.10): a street the map reads transit and the porch is "
        "owed; every street clear and it is not; anything else (a street "
        "read maybe, off the map, unmeasured) is held out of GREEN, never "
        "passed. Absent, every lot the field reaches.",
        choices=("transit",),
    ),
    FieldDef(
        "townhouse_offset_every_units",
        "count",
        "The most townhouses that may stand in one unbroken front before the "
        "wall must step by a stated offset: Gresham GDC 4.1252(B)(1)(S9), "
        "4.1152(B)(1)(S10) and 7.0512(B)(7)(S10), \"offset every two dwelling "
        "units from the next dwelling unit by a minimum 2 feet in exterior "
        "wall offset ... for the full height of the building\". Stored as "
        "printed (2). The pod's four homes share one straight front and "
        "cannot jog, so wherever it reaches the check fails, RED (Steph "
        "2026-11-30, rulings.yaml 2026-11-30-gresham-townhouse-offset-red). "
        "Optional: absent means no such rule was read.",
        True,
    ),
    FieldDef(
        "vehicle_access_to_entrance_max_ft",
        "length_ft",
        "How near the ground-floor entrances the code wants vehicle access "
        "brought: Canby CMC 16.10.070(B)(4), \"Vehicular access for "
        "residential uses shall be brought to within fifty (50) feet of the "
        "ground floor entrances\". Measured on the drawn plan "
        "(:func:`flats.ingest.quadfit.doors_far_from_vehicle`): every point "
        "of the building's door faces within this distance, in a straight "
        "line, of the drawn lane or court. The street is not counted, since "
        "no curb is mapped. Short of that, or with nothing drawn, the lot is "
        "held YELLOW (VEHICLE_FAR_FROM_DOORS), never RED: where the doors go "
        "is the design's. Optional: absent means no such rule was read.",
        True,
    ),
    FieldDef(
        "alley_driveway_intersection_min_ft",
        "length_ft",
        "How far a driveway on a public alley must stand from an "
        "intersection: Canby CMC 16.10.070(B)(9)(g), Minimum Driveway "
        "Spacing, \"Public Alley 50' (1)(3)\". Stated only on a lot that "
        "abuts an alley (`only_when: [abuts_alley]`), where the plan may take "
        "its parking off the alley (the alley is the aisle). No map holds "
        "where an alley meets a street, so the lot is held YELLOW "
        "(CLOSER_LOOK_ALLEY_DRIVEWAY), never RED. Optional: absent means no "
        "such rule was read.",
        False,
    ),
    FieldDef(
        "townhouse_density_plan_unread",
        "bool",
        "True where the code caps new townhouses by the density an approved "
        "planned development set for the lot, which this corpus does not "
        "hold: Wilsonville WC 4.140(.10)E, \"For new townhouses in existing "
        "residential planned developments in residential zones, the allowed "
        "density shall be the lesser of: (1) Four times the maximum net "
        "density for the lot(s) or parcel(s) established in the approved "
        "plan, or (2) 25 units per acre.\" Stated only on the townhouse plan "
        "(`only_when: [unit_lots]`; a quadplex on one lot is exempt, "
        "(.10)D.4). No map holds which lots lie in an approved planned "
        "development, nor any plan's density, so the plan is held YELLOW "
        "(CLOSER_LOOK_PLAN_DENSITY), never RED. Optional: absent means no "
        "such rule was read.",
        True,
    ),
    FieldDef(
        "alley_read_as_street",
        "bool",
        "True where the code's own word \"street\" includes an alley, so the "
        "rules that turn on \"street\" (through lot, street side yard, "
        "parking kept from between the facade and an abutting street) may "
        "reach the lot's alley line: Milwaukie MMC 19.201, Street, "
        "\"includes the terms ... 'alley'\", read literally (Steph "
        "2026-11-28, rulings.yaml 2026-11-28-milwaukie-street-includes-alley); "
        "Happy Valley, Wood Village and King City, whose definitions may "
        "count an alley as a street (Steph 2026-11-30, rulings.yaml "
        "2026-11-30-alley-as-street-yellow-happy-valley, -wood-village and -king-city). "
        "West Linn CDC 02.030 counts an alley as a street, so 38.030 C's 25 ft from "
        "the centre line reaches it (FOLLOWUPS 222, a conservative hold). "
        "The screen reads an alley as an alley, so a lot on one is held "
        "YELLOW with ALLEY-AS-STREET, never GREEN and never RED on this "
        "alone. Optional: absent means the code's streets are streets.",
    ),
    FieldDef(
        "setback_front_doubt_ft",
        "length_ft",
        "A stricter front setback the code may also owe, read beside the "
        "one encoded and never in place of it: Troutdale TDC 8.120.B.1.a.ii "
        "holds a quadplex to \"All other clear and objective development "
        "standards that apply to detached single-family dwellings in the "
        "same zone (including ... minimum and maximum setbacks ...)\", and "
        "the single-house table (3.130.A) prints a deeper front yard than "
        "the quadplex table (3.130.B). The bridge screens a GREEN plan again "
        "with the front yard at this figure; one that misses there is held "
        "YELLOW with SINGLE-HOUSE-SETBACKS (Steph 2026-11-30, rulings.yaml "
        "2026-11-30-troutdale-single-house-setbacks-yellow). Stored as the "
        "larger limb of what is printed. Optional: absent means no stricter "
        "reading is held.",
        False,
    ),
    FieldDef(
        "setback_rear_doubt_ft",
        "length_ft",
        "The rear-yard twin of ``setback_front_doubt_ft``: Troutdale's "
        "single-house rear yard, \"15 or 20\" (TDC 3.130.A), against the "
        "quadplex table's 10 (3.130.B), read only as a second screen that "
        "can hold a GREEN YELLOW (Steph 2026-11-30). Optional: absent means "
        "no stricter reading is held.",
        False,
    ),
    FieldDef(
        "min_frontage_doubt_ft",
        "length_ft",
        "The frontage twin of ``setback_front_doubt_ft``: Troutdale's "
        "single-house minimum frontage (TDC 3.130.A), read through "
        "8.120.B.1.a.ii beside the quadplex table's (3.130.B). Only MDR (TC) "
        "prints a narrower quadplex figure (16 against 20); a lot that meets "
        "16 and not 20 is held YELLOW with SINGLE-HOUSE-SETBACKS by the "
        "bridge's second screen (coordinator 2026-11-30, in the spirit of "
        "Steph's 2026-11-30 Troutdale ruling). Optional: absent means no "
        "stricter reading is held.",
        False,
    ),
    FieldDef(
        "front_yard_averaging",
        "bool",
        "True where the code sets the required front yard from the existing "
        "front yards of the neighbouring lots on the same block front: "
        "Wilsonville WC 4.182, in any residential zone, \"the front yard depth "
        "shall not be less than the average depth, nor more than the greater "
        "depth, of existing front yards on at least two adjoining lots "
        "within 150 feet\". The neighbours' front yards are not measured, so "
        "the lot keeps its colour and carries FRONT-YARD-AVERAGING, below the "
        "yellow line (Steph 2026-11-30, rulings.yaml "
        "2026-11-30-wilsonville-front-yard-averaging-flag). Optional: absent "
        "means no averaging rule was read.",
    ),
    FieldDef(
        "open_space_set_aside_overridden",
        "bool",
        "True where the city's open space set-aside reaches the split plat "
        "and a state middle housing override holds it off: Wilsonville WC "
        "4.113(.01)C asks 25 percent of the Gross Development Area, which a "
        "Middle Housing Land Division's Tentative Plat brings, and 4.232(.04)"
        "(2) with OAR 660-046 keeps the unit lots one lot (coordinator call "
        "2026-12-11-wilsonville-split-plat-open-space-override, pending "
        "Steph). Stated on the townhouse plan only (`only_when: [unit_lots]`). "
        "The lot keeps its colour and carries OPEN-SPACE-SET-ASIDE, below the "
        "yellow line. Optional: absent means no such set-aside was read.",
    ),
    FieldDef(
        "planned_development_required",
        "bool",
        "True where the code requires a planned development permit before any "
        "building permit on the lot: Wilsonville WC 4.140(.05)A, all parcels "
        "exceeding two acres used for residential development (a band on "
        "`lot_sqft`, more than 87,120). The permit brings a Stage II review "
        "and 4.113's open space, neither measured here, so the lot is held "
        "YELLOW (CLOSER_LOOK_PLANNED_DEVELOPMENT), never RED. Optional: absent "
        "means no such rule was read.",
    ),
    FieldDef(
        "roof_design_elements_min",
        "count",
        "A MINIMUM count of roof design elements the street face must show, "
        "picked from the code's own menu, as printed: Tualatin TDC "
        "73A.030(1)(b) \"At least three Residential Roof Design Elements\" "
        "from 73A.040's six. Half the menu needs a pitched roof (a dormer, "
        "the pitched roof itself, decoration in a gable end); a flat roof "
        "reaches the count only with add-ons -- a 12 in eave, a 6 in "
        "overhang, roof planes at different heights -- and the pod's catalog "
        "shows none of them. A flat roof allowed with a design add-on is "
        "YELLOW with a flag (the Tigard cornice and Clackamas roof-garden "
        "rulings, 2026-11-10 and 2026-11-11): YELLOW with ROOF-ELEMENTS, "
        "never RED on it and never GREEN. A design that states a pitched "
        "roof owes nothing. Optional: absent means no such menu was read.",
        False,
    ),
    FieldDef(
        "max_mass_footprint_sqft",
        "area_sqft",
        "MAXIMUM footprint of one building mass under one roofline. Oregon "
        "City's two concept plan areas print it as a massing rule: "
        "\"Residences with footprints over one thousand two hundred square "
        "feet ... shall provide for secondary massing ... under separate "
        "roof-lines. Each secondary mass shall not have a footprint larger "
        "than six hundred square feet\" (OCMC 17.21.040.A Park Place, "
        "17.22.040.A South End). The pod is one box under one roof, so its "
        "whole footprint is the mass -- 2,016 sq ft (56 x 36) or 2,000 "
        "(80 x 25) against 1,200 -- and it misses on every lot the rule "
        "reaches (`mass_footprint`). The director's exemption is a finding "
        "on judgement words, which the no-variances ruling does not count. "
        "Optional: absent means no such rule was read.",
        True,
    ),
    FieldDef(
        "min_roof_pitch_in_12",
        "ratio",
        "MINIMUM pitch of the building's primary roof, as rise in twelve of "
        "run: Fairview 19.145.040 \"The pitch of the roof shall be no less "
        "than 4:12\", Oregon City 17.21.030.A \"five-twelfths\", West Linn "
        "25.070(C)(9) \"at least 6:12\". A code that only requires hipped, "
        "gambrel or gabled roofs and prohibits flat ones (Clackamas ZDO "
        "Table 315-3, 1005.11) states no number; it is held as the least "
        "pitch that is not flat, 1. The pod's roof is flat (Steph "
        "2026-10-21, rulings.yaml `2026-10-21-pod-roof-flat`: \"the intent "
        "is to. So this would be a red flag\"), pitch 0, so it misses "
        "every instance (`roof_pitch`). A design that states no roof is not "
        "measured. Optional: absent means no roof rule was read.",
        False,
    ),
    FieldDef(
        "flat_roof_cornice_min_in",
        "count",
        "A pitched roof is the rule and a FLAT roof is allowed only with a "
        "cornice at least this many INCHES tall, as printed: Tigard 18.280.040.J "
        "\"a roof may be flat if ... The roof line includes a cornice that "
        "extends at least six inches from the facade and is a minimum of 12 "
        "inches in height\". The pod's roof is flat and its catalog states no "
        "cornice, so a lot this reaches is YELLOW with ROOF-CORNICE (Steph "
        "2026-11-10, rulings.yaml `2026-11-10-tigard-cornice-yellow`: "
        "\"tigard, yellow with flag\"), never RED on it and never GREEN. Not "
        "a pitch floor: a zone holding one is RED on `min_roof_pitch_in_12` "
        "first. Optional: absent means no such rule was read.",
        False,
    ),
    FieldDef(
        "flat_roof_parapet_required",
        "bool",
        "True where a FLAT roof is allowed only with a parapet and the code "
        "prints no height for it (a parapet with a figure is "
        "`flat_roof_cornice_min_in`): Washington County CDC 431-5.3 B(11)(e) "
        "\"Flat roofs with a parapet and cornice are allowed in all transit "
        "oriented residential districts except the TO:R 9-12 District\"; "
        "Wilsonville 4.125(.14) Table V-3 \"Flat roofs shall be enclosed by "
        "parapets\". The pod's roof is flat with no parapet (rulings.yaml "
        "`2026-11-12-pod-height-19ft-1in-no-parapet`), so a lot this reaches "
        "is YELLOW with ROOF-PARAPET, never RED on it and never GREEN "
        "(coordinator calls 2026-12-12-washco-transit-parapet-yellow and "
        "2026-12-12-villebois-parapet-yellow, by analogy with "
        "`2026-12-09-beaverton-parapet-yellow`). Optional: absent means no "
        "such rule was read.",
        False,
    ),
    FieldDef(
        "flat_roof_outdoor_use_max_stories",
        "count",
        "A pitched roof is the rule for a building of up to this many STORIES, "
        "and a FLAT roof is allowed only where it carries mechanical equipment "
        "or is used as a roof garden or other outdoor space, as printed: "
        "Clackamas ZDO 1005.03(F)(4) \"For buildings that are one or two "
        "stories in height, roofs shall be hipped, gambrel, or gabled ... Flat "
        "roofs shall be allowed in areas of these buildings where mechanical "
        "equipment is mounted or where they are used for roof gardens or other "
        "outdoor activities\" (2). The pod's roof is flat and its catalog shows "
        "no roof garden, so a lot this reaches with a pod of no more stories is "
        "YELLOW with ROOF-GARDEN (Steph 2026-11-11, rulings.yaml "
        "`2026-11-11-clackamas-pitched-roof-yellow`: \"Yellow + flag\"), never "
        "RED on it and never GREEN. Not a pitch floor: a zone holding one is "
        "RED on `min_roof_pitch_in_12` first. Optional: absent means no such "
        "rule was read.",
        False,
    ),
    FieldDef(
        "min_building_height_ft",
        "length_ft",
        "MINIMUM building height. A floor, not a ceiling, and the only field "
        "in the bulk group that is. Mixed-use and downtown districts write one "
        "to keep a single-storey box off a main street -- Troutdale TDC 8.230 "
        "requires twenty-five feet of any middle housing in MU-3, and Oregon "
        "City states one in three of its mixed-use districts and not in "
        "MUC-1, which states no height floor at all. Held apart from "
        "`max_height_ft` rather than as a second bound on it because the two "
        "are different standards a building has to clear separately, and "
        "because a screen that only ever tested ceilings would read a zone "
        "stating both as though it stated one. Both catalogued pods are 26 ft "
        "over two storeys and clear every instance found, so this encodes "
        "nothing that binds today -- and it is exactly what a one-storey "
        "design would run into, which is the design the accessible-stall "
        "reading points at.",
        False,
    ),
    FieldDef(
        "min_building_height_stories",
        "count",
        "MINIMUM building height where the code counts storeys instead of "
        "feet. The same argument as `max_height_stories` made on the floor "
        "rather than the ceiling: a storey count is a different measurement "
        "and every conversion to feet is an invention. Oregon City's "
        "Willamette Falls Downtown district requires \"two entire stories AND "
        "twenty-five feet\", which is a conjunction and needs both fields to "
        "say it; its other mixed-use chapters write \"or\", which the value "
        "model has no form for and which is recorded in the zone note as the "
        "relaxation this encoding does not take.",
        False,
    ),
    FieldDef(
        "min_ground_story_ft",
        "length_ft",
        "MINIMUM height of the ground storey alone, not of the building. "
        "Tigard's Triangle (TMU) writes \"First story 12 feet (min.)\" in "
        "Table 18.660.7, beside a whole-building height in storeys, so it is "
        "neither `min_building_height_ft` nor a storey count: a 26 ft "
        "two-storey building can clear every building height and still have "
        "a ground floor too low. Compared against the design's own "
        "`ground_story_ft`, which is a stated product fact (Steph, "
        "2026-10-01: the pod's ground floor is 12 ft or more), not a drawn "
        "one; a design that states none leaves the check unrun.",
        False,
    ),
    FieldDef("max_far", "ratio", "Maximum floor area ratio.", True, "max_far"),
    FieldDef(
        "min_far",
        "ratio",
        "MINIMUM floor area ratio: the least building, as gross floor area "
        "over lot area, a lot must carry. Canby's Downtown Overlay, 16.41.050 "
        "Table 3 (0.8 Core Commercial in C-1, 0.4 Transitional Commercial, "
        "0.15 Outer Highway). The pod's floor area is known (ground floor "
        "times storeys), so it is measured, not assumed; a lot it falls short "
        "on is held at YELLOW (FAR-MIN) -- a bigger building could meet it -- "
        "and never failed on it. A net denominator the code names travels as "
        "`measured_on`, as a density's does.",
        False,
    ),
    FieldDef(
        "min_density_conditions_use",
        "bool",
        "True where the code writes the minimum density into the use "
        "permission itself, not into the standards: Estacada EMC 16.26.020 "
        "(D)(4) allows a fourplex in the Downtown zone \"provided that ... the "
        "residential density of the development is not less than sixteen (16) "
        "dwelling units per acre\". A lot one pod leaves under the density is "
        "then not a big lot flagged for more homes (DENSITY-MIN, below the "
        "yellow line) but a use that depends on more homes: held YELLOW with "
        "DENSITY-USE, never GREEN (FOLLOWUPS 203). Steph may rule it RED: "
        "`flats.score.screen.USE_DENSITY_MISS_IS_WALL`. Optional: absent "
        "means the density is an ordinary standard.",
        None,
    ),
    FieldDef(
        "ground_floor_commercial_min_pct",
        "percent",
        "The least share of the building's ground floor, near the street, "
        "the code requires in commercial (or customer-heavy civic) use: "
        "Gresham GDC 4.1121(A), \"a minimum of 75 percent of a building's "
        "ground-floor floor area within 40 feet of the right-of-way\" on named "
        "stretches of E Powell, N Main and NE 3rd. The pod is four homes and "
        "has none, but whether any of it stands within the code's distance of "
        "that street is not measured, so a lot it reaches is held YELLOW with "
        "GROUND-FLOOR-USE, never GREEN and not RED on this alone "
        "(FOLLOWUPS 203). Optional: absent means no such rule was read.",
        False,
    ),
    FieldDef("max_coverage_pct", "percent", "Maximum building coverage, flat percentage.", True, "max_lot_coverage"),
    FieldDef(
        "max_impervious_pct",
        "percent",
        "Most of the lot that buildings AND paved surfaces may cover together. "
        "King City Table 16.114-4 (Kingston Terrace): \"Maximum coverage of "
        "buildings and impervious surfaces\", 90 percent (80 in Rural "
        "Character), impervious meaning \"buildings, driveways, sidewalks and "
        "parking areas\". Read against the building's footprint plus the "
        "pavement its parking takes (`flats.score.paper.paved`); walks the "
        "screen does not draw are not in it. Not `max_coverage_pct`, which is "
        "the building alone.",
        True,
        "max_lot_coverage",
    ),
    FieldDef(
        "coverage_curve",
        "curve",
        "Lot-size-tiered coverage table: [[lot_sqft_floor, base_sqft, pct_over_floor], ...]. "
        "Portland Table 110-5 is tiered, not flat — encode the tiers.",
        True,
        "max_lot_coverage",
    ),
    FieldDef("max_units", "count", "Maximum dwelling units.", True, "max_units"),
    # --- density --------------------------------------------------------
    FieldDef(
        "min_density_trigger_lot_sqft",
        "area_sqft",
        "Lot area at or above which a MINIMUM density applies.",
        False,
        "min_density",
    ),
    FieldDef("min_units_at_trigger", "count", "Units required once the density trigger is met.", False),
    FieldDef(
        "min_density_du_per_acre",
        "ratio",
        "MINIMUM dwelling units per acre. The shape most Oregon codes state a "
        "density floor in, and one the trigger/units pair cannot hold: it is "
        "continuous, so what it requires depends on how big the lot is. "
        "Fairview asks 3.5 units per acre in R-10, which a four-unit pod meets "
        "on a 10,000 sq ft lot and fails on two acres -- where the code wants "
        "seven. Unencoded, that lot screens GREEN on every other standard, "
        "which is the false GREEN this field exists to close.",
        False,
        "min_density",
    ),
    FieldDef(
        "max_density_du_per_acre",
        "ratio",
        "MAXIMUM dwelling units per acre. A ceiling on units is a floor under "
        "lot area said in other units -- Milwaukie caps R-MD at 6.2 du/acre on "
        "a large lot, which asks 28,000 sq ft for four units where the lot "
        "size row asks 7,000. Held apart from min_lot_sqft because a code can "
        "state either without the other, and because the two disagree often "
        "enough that folding one into the other would lose which one bound.",
        True,
        "max_density",
    ),
    # --- the review a fourplex goes through --------------------------------
    #
    # Steph 2026-10-14, replacing the 2026-10-08 "a review is not by-right"
    # ruling: "if it's a clear and measurable standard, green. If it's
    # otherwise clear and measurable, but there is a 'may add conditions',
    # yellow. If it's clear that everything is a one-off arbitrary decision,
    # red." A review on measurable standards alone is no field at all (the
    # standards are encoded and checked; a design checklist nothing checks
    # -- glazing, eaves, roof pitch -- does not block green, Steph the same
    # day). An all-judgement review is `quadplex_allowed: false`. The yellow
    # middle is `review_discretion`, and Washington County's split between
    # its Type I and Type II reviews is the three `type_i_*` fields: past
    # them the path is the Type II review, which may add conditions
    # (CDC 207-5). Both raise one flag, REVIEW-CONDITIONS
    # (:func:`flats.score.screen.review_with_conditions`).
    FieldDef(
        "review_discretion",
        "enum",
        "The review the pod must pass here is not one of measurable "
        "standards alone. `conditions`: its standards are clear and "
        "measurable but the decider \"may add conditions\" (or impose them) "
        "-- Washington County's Type II review (207-5). `judgement`: a mixed "
        "review whose criteria include words no measurement settles "
        "(\"compatible\", \"character\", \"visual interest\"), which Steph "
        "treats the same way; the citation names the words. Either is "
        "YELLOW with REVIEW-CONDITIONS (Steph 2026-10-14) -- except where "
        "`clear_objective_housing` reaches the lot, which since Steph "
        "2026-10-15 is GREEN with CLEAR-OBJECTIVE instead. Silent: no "
        "review, or one on measurable standards only. A review that is all "
        "judgement is not this field: `quadplex_allowed` is false and opens "
        "through the `conditional_use` or `judgement_review` relief.",
        None,
        choices=("conditions", "judgement"),
    ),
    # Steph 2026-10-15 (FOLLOWUPS 85): ORS 197A.400 lets a city apply only
    # clear and objective standards to housing inside a UGB; a judgement path
    # is lawful only beside a clear one (East Park v. Salem, LUBA 2022). So
    # where the statute reaches, a review's judgement test and its "may add
    # conditions" do not decide the lot: the lot is judged on its measured
    # standards and carries CLEAR-OBJECTIVE, below the yellow line
    # (:func:`flats.score.screen.clear_objective_reaches`).
    FieldDef(
        "clear_objective_housing",
        "bool",
        "ORS 197A.400(1) reaches housing here: the city or county may apply "
        "only clear and objective standards, conditions and procedures to it. "
        "True on the state layer for every jurisdiction; a layer the "
        "statute's own exceptions cover (197A.400(2): Portland's central city "
        "plan and Metro regional center, designated historic areas) holds "
        "false. Where true and the lot is inside an urban growth boundary, a "
        "use whose only path is a conditional use or a review on judgement "
        "criteria (the `conditional_use` and `judgement_review` reliefs) is "
        "screened on its clear standards, and a review that may add "
        "conditions (`review_discretion`) holds no lot yellow: either way "
        "the lot carries CLEAR-OBJECTIVE, severity 2 (Steph 2026-10-15).",
        None,
    ),
    FieldDef(
        "type_i_max_buildable_sqft",
        "area_sqft",
        "Largest BUILDABLE area on which middle housing still goes through "
        "the Type I review. Past it the path is a Type II review, unless the "
        "four homes meet `type_i_density_escape_du_per_acre`. Washington "
        "County R-5 16,500, R-6 13,100, R-9 and denser and the transit "
        "districts 10,000 (302-2.14 .. 307-2.13, 375-7 30.c). Buildable area "
        "is the lot less the county's unbuildable land (300-3.1), never more "
        "than the lot: the lot's own area is the bound read, so a lot over "
        "the limit is flagged even where its mapped flood or resource land "
        "might bring it under.",
        True,
    ),
    FieldDef(
        "type_i_density_escape_du_per_acre",
        "ratio",
        "The density the homes must meet or exceed for a lot past "
        "`type_i_max_buildable_sqft` to stay on the Type I path -- \"the "
        "minimum density required for other housing types in the district\" "
        "(Washington County R-5 four units per acre, R-6 five, R-9 seven, "
        "R-15 twelve, R-24 nineteen, R-25+ twenty). Where a zone states no "
        "size limit it is the whole Type I test (North Bethany R-9 NB, R-15 "
        "NB). Four homes on the lot's own area: the most buildable area can "
        "be, so the lowest density it can score.",
        False,
    ),
    FieldDef(
        "type_i_standard_plat_required",
        "bool",
        "True where the Type I path is open only on a lot \"approved for the "
        "construction of a Single Detached Dwelling Unit through a Standard "
        "Subdivision or Standard Partition\" (Washington County R-9, R-15, "
        "R-24, R-25+, R-9 NB and the transit districts). How a lot was made "
        "is read off the county's legal description (flats.ingest.plats, "
        "FOLLOWUPS 83): a lot a plat older than middle housing land "
        "divisions made passes; any other carries REVIEW-CONDITIONS "
        "(Steph 2026-10-14: unmeasured or missed, the same yellow flag, "
        "not red).",
    ),
    # --- parking and open space ----------------------------------------
    FieldDef("parking_min_per_unit", "ratio", "Required off-street stalls per unit.", False, "parking_min"),
    FieldDef(
        "parking_max_per_unit",
        "ratio",
        "MAXIMUM off-street stalls per unit the code permits. A ceiling on "
        "parking, which reads like the opposite of a constraint and is not: "
        "the design catalog carries a stalls-per-unit target, and a site plan "
        "that seats more stalls than the zone allows is not a legal placement "
        "however well it fits. Portland caps a fourplex at 1.35 per unit in "
        "its multi-dwelling and commercial zones and at one per two units in "
        "EX, against a catalog target of 1.5 -- so the pod as specified is "
        "over the cap in thirteen of Portland's twenty-eight zones. Held "
        "apart from `parking_min_per_unit` because the two bind opposite "
        "ways and a city can state either without the other: Portland states "
        "no minimum anywhere and a maximum in half its zones. No National "
        "Zoning Atlas counterpart -- the checklist records what a code "
        "requires, not what it forbids.",
        True,
    ),
    # --- how big a stall is, which decides how many fit ------------------
    #
    # A stall count is a rule about arithmetic; these are rules about a
    # rectangle. The site plan has to seat real stalls on a real lot, and it
    # was doing that against one jurisdiction's numbers typed into a constant:
    # Gresham's 8.5 x 18 applied everywhere, and a one-way aisle of 20 feet
    # that is not Gresham's parking aisle at all -- Table 9.0825A asks 23 at
    # 90 degrees, and the 20 is note 1's emergency-vehicle access figure. A
    # narrow aisle and a narrow stall both err the same way: they seat stalls
    # a court could not really hold, which is a GREEN nobody can build.
    FieldDef(
        "parking_stall_width_ft",
        "length_ft",
        "Minimum width of one off-street parking stall. Cities differ by half "
        "a foot and half a foot per stall is a stall every eighteen: Gresham "
        "asks 8.5 for townhouses (7.0431(B)(5)(b)), Portland 9 for anything "
        "up to a fourplex (33.266.120.D.1). Read off the standard that governs "
        "THIS product -- Portland's 33.266.130 prints an 8 ft 6 in stall in "
        "Table 266-4 and hands residential vehicle areas straight back to "
        ".120, so reading .130 is how the half-foot error gets made.",
        False,
    ),
    FieldDef(
        "parking_stall_depth_ft",
        "length_ft",
        "Minimum depth of one off-street parking stall, measured from the "
        "aisle. Held apart from the width because a code can state either "
        "without the other and because a bumper overhang is subtracted from "
        "the depth alone -- Gresham's Table 9.0825A allows 3 feet of it at 90 "
        "degrees, which is only available where an extruded curb is built. "
        "Encode the figure with no overhang; the allowance is a design choice "
        "the screen has no way to know was taken.",
        False,
    ),
    FieldDef(
        "parking_aisle_one_way_ft",
        "length_ft",
        "Minimum drive-aisle width where traffic runs one way, at 90 degrees "
        "to the stalls. The aisle is usually the largest single piece of a "
        "rear court after the stalls themselves, so three feet of it is most "
        "of a stall. Beware the emergency-access figure printed beside it: "
        "Gresham's Table 9.0825A note 1 gives 20 feet for one-way emergency "
        "vehicle access, which is a different standard from the 23 the table "
        "itself asks, and the smaller number is the one that reads like the "
        "answer.",
        False,
    ),
    FieldDef(
        "parking_aisle_two_way_ft",
        "length_ft",
        "Minimum drive-aisle width where traffic runs both ways, at 90 "
        "degrees to the stalls. Stated separately because a court reached by "
        "a single side driveway may be laid out either way, and the two "
        "figures are far enough apart to decide whether a row of stalls fits.",
        False,
    ),
    # --- the parallel row (Steph 2026-12-13, FOLLOWUPS 92) ----------------
    #
    # The court with its four cars parked along the back wall like street
    # parking (rulings.yaml 2026-12-13-parallel-stalls-along-back-wall,
    # flats/score/parallel_court.py). A code prints the 0-degree stall in
    # its own row of the stall table, or as a sentence ("parallel spaces
    # shall be 9 by 22 feet"); a code that prints one stall size for every
    # angle (Portland 33.266.120.D.1, "at least 9 feet by 18 feet") is read
    # as that size laid along the aisle. Unread in a place, its parallel
    # court is held out of GREEN (PARKING-PARALLEL-UNREAD).
    FieldDef(
        "parking_parallel_stall_length_ft",
        "length_ft",
        "Minimum length of a parallel (0-degree) stall along the aisle -- "
        "the table's 'curb length'. Read off the standard that governs this "
        "building, as the 90-degree stall is: Portland's Table 266-4 prints "
        "22 ft 6 in for 33.266.130's parking lots, while 33.266.120's one "
        "stall size reaches the fourplex on its own lot.",
        False,
    ),
    FieldDef(
        "parking_parallel_stall_width_ft",
        "length_ft",
        "Minimum width of a parallel (0-degree) stall, measured away from the "
        "aisle: how deep the row of parallel stalls stands.",
        False,
    ),
    FieldDef(
        "parking_parallel_aisle_two_way_ft",
        "length_ft",
        "Minimum aisle beside a row of parallel stalls where traffic runs "
        "both ways. The court is a dead end entered and left by the same "
        "aisle, so the two-way figure is the one read; where the code prints "
        "only a one-way figure for parallel stalls this field is left unread.",
        False,
    ),
    # --- how the car gets in, and where it may sit once it is in --------
    #
    # Six jurisdictions were transcribed rather than encoded against this gap
    # -- Fairview, Wilsonville, Milwaukie, Oregon City, Happy Valley and
    # unincorporated Clackamas all print the state middle-housing model code
    # in local words, and none of it had anywhere to go. What they regulate is
    # not the stall, which the fields above hold; it is the curb cut, the
    # travel lane behind it, and the ground between the building and the
    # street. A site plan that seats four stalls in a rear court and then
    # crosses the front yard to reach them is answering all three, and until
    # now it answered them with Gresham's numbers everywhere.
    #
    # These are city-wide sentences out of a parking or access chapter, not
    # rows of a zone table, so they are optional: a layer that states none of
    # them is not thereby incomplete.
    FieldDef(
        "driveway_approach_min_width_ft",
        "length_ft",
        "Narrowest driveway approach -- the curb cut at the property line -- "
        "the code will accept. Held apart from the driveway itself because "
        "the approach is a public-works dimension and the driveway is a "
        "private one, and a city can state either without the other: Oregon "
        "City's Table 16.12.035.D asks 10 feet of approach and lets the drive "
        "widen behind the property line, which is the shape most of them "
        "take.",
        False,
    ),
    FieldDef(
        "driveway_approach_max_width_ft",
        "length_ft",
        "Widest driveway approach the code allows, counting every approach on "
        "one frontage together where the code counts them together. This is "
        "the field that decides whether a rear court is reachable at all: "
        "Gresham allows a fourplex with no garage 10 feet of it "
        "(7.0420(B)(2)(b)(ii)) and a townhouse project 18 (7.0431(B)(2)(b)), "
        "Oregon City allows a quadplex 36 and a townhouse 24, and the same "
        "building gets a different number depending on how the land is "
        "divided.",
        True,
    ),
    FieldDef(
        "driveway_min_width_one_way_ft",
        "length_ft",
        "Narrowest one-way driveway on private property. Stated separately "
        "from the two-way figure because the gap between them is most of a "
        "stall and decides the layout: Happy Valley asks 12 one-way and 20 "
        "two-way in the same sentence (16.41.030.B.1), and a court reached by "
        "a single drive is two-way unless a loop is drawn.",
        False,
    ),
    FieldDef(
        "driveway_min_width_two_way_ft",
        "length_ft",
        "Narrowest two-way driveway on private property -- the figure that "
        "binds a rear court served by one entrance. Portland states one "
        "number for both directions (33.266.120.D.2, 9 feet); Happy Valley "
        "states 20, which is wider than the pod's whole side yard on a narrow "
        "lot and is the difference between a plan and no plan.",
        False,
    ),
    FieldDef(
        "driveway_one_lane_ft",
        "length_ft",
        "The width of the drive to the rear court where ONE lane serves it, "
        "cars taking turns, in place of the two-way lane. Not a code figure "
        "by itself: the code caps the driveway below the lane the pod draws "
        "and states no two-way minimum, and a ruling settles that a single "
        "lane at the cap serves four homes. Tigard TMU: 18.660.070.G.2 "
        "holds rowhouse driveways to \"10 feet or less in width\", and Steph "
        "ruled 2026-10-01 that a 10 ft one-lane drive works. Where stated it "
        "governs the lane beside the building outright, narrower than the "
        "design's or not, and the two-way minimum is not read. Encode it "
        "only on such a ruling; never infer it from a cap.",
        False,
    ),
    FieldDef(
        "driveway_lane_narrow_ft",
        "length_ft",
        "The narrowest the drive to the rear court may be drawn, where the "
        "code prints a driveway minimum below the pod's lane and a ruling "
        "lets the pod use it. Not the lane: the pod's own lane (raised to "
        "any two-way minimum) is screened first, and only a lot it misses "
        "is screened again with the lane at this width, or at the narrowest "
        "whole foot above it the screen's car can drive into every stall "
        "from (flats.ingest.quadfit.narrow_lane_checked). Never on the "
        "unit-lot form. Portland (and the pockets it administers): "
        "33.266.120.D.2, \"The minimum driveway width on private property "
        "is 9 feet\", ruled 2026-11-10 (\"9ft in Portland\").",
        False,
    ),
    FieldDef(
        "driveway_walkway_ft",
        "length_ft",
        "A pedestrian way the code puts BESIDE the driveway, in addition to "
        "its width. Durham 3.7.1.6: a vehicle access way for anything but a "
        "detached house \"shall include a pedestrian access on one side at "
        "least an additional 5 feet wide\". The lane beside the building is "
        "that much wider; beside a court whose aisle is the way in, the "
        "standoff off the wall already is a walk of its own width, so the "
        "wider of the two is charged, not both.",
        False,
    ),
    FieldDef(
        "driveway_max_frontage_pct",
        "percent",
        "Most of the street frontage the driveways together may take, measured "
        "as their width at the street. Sherwood 16.14.030 A.2: \"Total width "
        "of all driveways shall not exceed 50 percent of the street "
        "frontage.\" Not `parking_area_max_frontage_pct`, which counts "
        "garages, parking and manoeuvring together along the street; a rear "
        "court's lane passes that one untouched and can still fail this on a "
        "narrow lot.",
        True,
    ),
    FieldDef(
        "driveway_units_per_approach",
        "count",
        "How many dwelling units one driveway approach may serve: the code "
        "requires one approach for every this-many units, rounded up. Oregon "
        "City 16.12.035.F: \"Townhouses shall have one driveway approach for "
        "every two dwelling units (round up for townhouse structures with an "
        "odd number of dwellings)\" -- two approaches for the four-unit pod "
        "(Steph 2026-09-30: a requirement, not a cap). Stated by one city in "
        "the corpus; the others print only caps (Sherwood's share of frontage) "
        "or per-lot limits that this pod never reaches. A divisor, so MORE units "
        "per approach means FEWER approaches: the loose direction runs up, which "
        "is why it is declared like a ceiling -- state law (OAR 660-046-0225(1)(c)) "
        "clips a city asking fewer units per approach and leaves one asking more.",
        True,
    ),
    FieldDef(
        "parking_maneuvering_max_width_ft",
        "length_ft",
        "Widest strip of outdoor parking and maneuvering area a townhouse lot "
        "may carry IF the project puts a garage on the front facade, parking "
        "in the front yard or a driveway in front of a townhouse. That is the "
        "state model code's shape and every city here keeps it: the figure is "
        "one of the conditions of the front-parking option (Gresham, Fairview, "
        "Wilsonville, Oregon City and Clackamas 12 feet, Milwaukie 10), and a "
        "project that parks behind off one consolidated driveway is on the "
        "other branch, which states no width. It reaches a design that parks "
        "in front and no other; it is not a ceiling on a rear court's lane. "
        "Normally stated on unit lots only -- the one-lot rule is usually a "
        "50-percent-of-frontage allowance instead.",
        True,
    ),
    FieldDef(
        "parking_area_max_frontage_pct",
        "percent",
        "Most of the street frontage that garages, parking and maneuvering "
        "area together may occupy. Fifty percent is the model-code figure and "
        "four cities in this corpus print it. Distinct from "
        "`parking_front_yard_max_pct`: this is measured along the lot line, "
        "that one across the ground behind it, and a plan can pass either "
        "while failing the other.",
        True,
    ),
    FieldDef(
        "parking_area_max_width_ft",
        "length_ft",
        "A flat ceiling in feet on the width of outdoor parking and "
        "maneuvering area, stated alongside a share-of-frontage cap and "
        "binding whichever is less. Oregon City is the only city here that "
        "states one (17.16.060.D.1, forty feet), and on a wide lot it is the "
        "limb that binds.",
        True,
    ),
    FieldDef(
        "parking_area_frontage_any_street",
        "bool",
        "True where `parking_area_max_frontage_pct` caps the parking along "
        "EVERY street frontage the lot has -- front, side street and rear "
        "street -- not only the court beside the building at the front. "
        "Steph 2026-10-14 on Wilsonville 4.113(.14)D.3, Hillsboro 12.50.715 "
        "C.1, Clackamas ZDO 845.02(D) and Beaverton 60.05.60.2 S11: \"I "
        "read this as 'any' street frontage. So front, back, side streets "
        "if they exist.\" Measured on the drawn plan "
        "(:mod:`flats.fit.frontage`): the stalls and aisle standing between "
        "the building and a street, as wide as they run along it, against "
        "the share of that street's frontage. A rear court on a lot with no "
        "street behind it is not reached; on a through lot it faces the far "
        "street. The driveway is not counted, as for the court beside the "
        "building (`driveway_max_frontage_pct` holds a driveway cap).",
    ),
    FieldDef(
        "parking_area_frontage_front_yard",
        "bool",
        "True where `parking_area_max_frontage_pct` (and "
        "`parking_area_max_width_ft` beside it) caps the parking IN THE FRONT "
        "YARD, and the code's front yard is the yard off its front lot line "
        "alone: held on each line the code names a front -- both ends of a "
        "through lot where it asks a front yard on each street -- and NOT on "
        "a corner lot's side street, whose yard the code names otherwise. "
        "Oregon City 17.16.060.D caps \"off-street parking areas in the "
        "front yard\"; 17.04.1515 runs the front yard off the front lot "
        "line, 17.04.490 makes a corner lot's front lot line the one with the "
        "narrowest frontage, and 17.04.1530 names the corner side yard apart "
        "(FOLLOWUPS 84 phase 3). Steph's any-street ruling of 2026-10-14 "
        "answered caps on a share of \"street frontage\"; the stated words "
        "govern where a code says front yard. Measured on the drawn plan as "
        "`parking_area_frontage_any_street` is, on the front lines only.",
    ),
    FieldDef(
        "parking_front_yard_max_pct",
        "percent",
        "Most of the ground between the front lot line and the front building "
        "line that may be paved or used as vehicle area. Portland asks 40 "
        "percent (33.266.120.C.1.b) and Milwaukie 50 of the front yard area "
        "(19.607.1.D). An area share, not a frontage share -- a 12-foot drive "
        "down one side of a deep front yard passes this and can still fail "
        "`parking_area_max_frontage_pct` on a narrow lot.",
        True,
    ),
    FieldDef(
        "parking_rear_yard_max_pct",
        "percent",
        "Most of the required rear setback that may be vehicle area. PCC "
        "33.120.220.B.2.a, in the Eastern Pattern Area: \"No more than 50 "
        "percent of the Eastern Pattern Area rear setback can be vehicle "
        "area.\" Everywhere else the rear court shares the rear yard whole "
        "(`paper.behind_wall_ft`); here only this share of the yard's depth "
        "may carry it, the rest standing behind the court. Read on depth, "
        "not area, which is conservative: the court is taken to run the "
        "yard's whole width.",
        True,
    ),
    FieldDef(
        "parking_side_street_yard_max_pct",
        "percent",
        "Most of the ground between a corner lot's side street lot line and "
        "the side street building line that may be paved or used as vehicle "
        "area: Portland 20 percent (33.266.120.C.1.b, the sentence after the "
        "front yard's 40). Measured as the drive the court takes off the side "
        "street against the lot's shortest street line (FOLLOWUPS 6(b)).",
        True,
    ),
    FieldDef(
        "driveway_street_setback_barred",
        "bool",
        "True where the code bars vehicle access through the street setback "
        "that faces a residential zone across the street, unless that street "
        "is the site's only frontage: Portland 33.130.215.B.1.b in CM2, CM3, "
        "CE and CX (\"Vehicle access is not allowed through the setback "
        "unless the local service street facing the residential zone is the "
        "only frontage for the site\"). Which street the drive crosses is not "
        "drawn, so a lot with two or more streets, not every one read clear "
        "across, is held (FOLLOWUPS 222).",
    ),
    FieldDef(
        "parking_front_prohibited",
        "bool",
        "True where the code bans PARKING between the primary building and "
        "the street outright rather than capping it. Portland "
        "(33.266.120.C.1.a) and Milwaukie (19.505.3.D.4.a) both do. Read the "
        "applicability first: unincorporated Clackamas states the same ban "
        "in ZDO 845.04 and it is a COTTAGE CLUSTER rule -- what 845.02 "
        "gives a quadplex is the 50-percent cap instead. Both carve the "
        "driveway out -- Portland in the same sentence, allowing drives to "
        "parking behind the building line -- so this bans a front-yard "
        "court and not the drive that reaches a rear one. A ban and a "
        "50-percent cap are not the same rule and cannot share a field: "
        "one of them a front-yard court can satisfy.",
        None,
    ),
    FieldDef(
        "parking_behind_building_lines",
        "bool",
        "True where the code keeps parking \"entirely behind the front and "
        "side street building lines\" (Portland 33.266.120.C.1.a(1)), a "
        "building line running parallel to the lot line at the distance of "
        "the building's closest portion (33.910). Read against every street "
        "line whole, not only over the stretch the building faces: a court "
        "behind the building that reaches past its flank toward a corner's "
        "side street breaks it (FOLLOWUPS 223). Milwaukie's \"directly "
        "between the facade ... and an abutting street\" is not this rule.",
        None,
    ),
    FieldDef(
        "parking_behind_building_lines_street",
        "enum",
        "Which street lines `parking_behind_building_lines` holds the court "
        "behind, where the code names one street. `every` (and absent): every "
        "front and street-side line. A street name (as "
        ":func:`flats.geom.street_class.street_key` spells it): only the "
        "street lines read as lying on that street "
        "(:attr:`flats.geom.edges.Edge.street_name`), and every line whose "
        "name is unread, so an unread line is held as if it were the named "
        "street. Estacada NCR 16.25.050 (6)(2) names Eagle Creek Rd only "
        "(Steph 2026-12-08: the Eagle Creek side only; a building between the "
        "road and the parking is enough; the other streets are unrestricted). "
        "`front`: the front lot lines only, for a code that says nothing on "
        "front-yard parking (Steph 2026-11-08: none) and draws the front yard "
        "across the lot's full width back to the building's nearest point "
        "(FOLLOWUPS 322); not read where the zone states a parking ban of its "
        "own (`parking_front_prohibited`).",
        choices=("every", "front", "EAGLE CREEK RD"),
    ),
    FieldDef(
        "parking_drive_clear_ft",
        "length_ft",
        "How far from the street line the drive to the parking court must "
        "run with no parking space opening off it: Wilsonville PWS "
        "201.2.23(m)1, a clear drive aisle \"containing no parking spaces\" "
        "within 50 feet of the back of sidewalk or right-of-way boundary "
        "for an access driveway under 100 trips a day. Read as Steph ruled "
        "2026-12-08: no stall along the driveway for its first 50 ft; a "
        "court at the driveway's end is clear however near the street "
        "(flats.ingest.quadfit.court_in_drive_throat). Absent: no such rule.",
        False,
    ),
    FieldDef(
        "parking_front_share_allowed",
        "bool",
        "True where the code PERMITS a parking court between the building "
        "and a public street on conditions of its own, so the 2026-11-08 "
        "ruling for silent codes (no court in the front yard) does not reach "
        "it. Unincorporated Clackamas ZDO 845.02(D): allowed where a home "
        "screens it from the street, or where its combined width stays "
        "within `parking_area_max_frontage_pct` (50) of the frontage (Steph "
        "2026-11-09, rulings.yaml "
        "`2026-11-09-clackamas-front-parking-follow-zdo`). Only the width "
        "limb is measured, on the final drawing, on every street; a line "
        "not read as a public road keeps the hold. False on the townhouse "
        "path (845.03(E)(2)(a)).",
        None,
    ),
    FieldDef(
        "parking_alley_access_required",
        "bool",
        "True where the code sends the driveway to the alley on a lot that "
        "has one: parking and vehicle access must come from the alley, and "
        "a curb cut on the street is not allowed. Portland 33.266.120.C.3 "
        "(\"If the lot abuts an alley, all parking and vehicle access to "
        "the site must be from the alley\"), Gresham 7.0420(B)(1), "
        "Wilsonville 4.113(.14)(D)(4)(c)(i) and West Linn 48.025(B)(3)(a) "
        "all do; Milwaukie only lets a stall sit near one and is NOT this. "
        "A bool and not a placement rule because the sentence routes the "
        "drive, it does not size or place the court -- the court's own "
        "standards still apply once the car is off the alley. Read on a lot "
        "only under `abuts_alley`, which quadfit measures; on a lot with "
        "no alley it is inert. The screen's site plan holds the same switch "
        "as `DrivewayRules.alley_access_required` in "
        "`Lot Analysis/quadfit/config/footprints.yaml`, and "
        "test_parking_geometry pins the two to each other.",
        None,
    ),
    FieldDef(
        "parking_alley_backout_ft",
        "length_ft",
        "The room a car backing out of a stall along the alley must have, "
        "from the end of the stall to the far side of the alley, where the "
        "code lets the alley serve as the court's aisle. The alley's own "
        "width counts toward it and only the rest is paved on the lot, so "
        "on an alley-fed lot the court is a stall depth plus that shortfall "
        "instead of a stall and a two-way aisle. Gresham states it, Figure "
        "9.0825A's note (\"Public alley width may be included as part of "
        "aisle width (A1 or A2) dimension, but all stalls must be on "
        "private property\"), which makes the room its one-way aisle, 23 "
        "ft. Portland states 20 ft for every OTHER building at "
        "33.266.130.F.1.b(2) and nothing for this one; the value on its "
        "file is Steph's ruling of 2026-09-13 applying that sentence. Read "
        "only on a lot with an alley at the rear where "
        "`parking_alley_access_required` sends the driveway there, against "
        "the alley's MEASURED width (quadfit s4's gap in the taxlot "
        "fabric); an alley with no width on record counts for nothing. "
        "Absent means the court keeps its own aisle, the conservative "
        "reading. Mirrors `alley_is_aisle` / `alley_backout_ft` on the "
        "footprints.yaml row, pinned by test_parking_geometry.",
        False,
    ),
    FieldDef(
        "parking_side_prohibited",
        "bool",
        "True where the code keeps a townhouse project's parking out of the "
        "SIDE yard as well as the front: the model-code sentence \"Off-street "
        "parking areas shall be accessed on the back facade or located in "
        "the rear yard. No off-street parking shall be allowed in the front "
        "yard or side yard of a townhouse\" -- Gresham 7.0431(B)(3)(b)(i), "
        "Oregon City 17.16.040.B.1, Fairview 19.30(D)(2)(a), Troutdale "
        "8.130.C.4.b.i, Wilsonville 4.113 shared-access (c)(i); Milwaukie "
        "19.505.5.F.2.a states the rear-yard half without the side-yard "
        "words and is read the same way, because a court that must be in "
        "the rear yard is not in the side yard. In every one of them the "
        "sentence sits on the branch a project reaches by NOT meeting the "
        "front-garage conditions (a driveway and parking no more than 12 ft "
        "wide per lot), which a shared rear court fails by construction -- "
        "so it is this design's branch, whatever `parking_front_prohibited` "
        "says of the per-unit one. Held apart from that field because the "
        "two bans have different reach: a front ban leaves a court beside "
        "the building on a wide lot, a side ban does not. Every other city "
        "in the corpus is `exempt` on a whole-document read (Portland "
        "33.266.120.C.1.a(1) allows stalls behind the front AND side-street "
        "building lines; unincorporated Clackamas 845.03 keeps them 10 ft "
        "off a side line, a setback and not a ban). Read by no screen yet: "
        "the site plan draws one arrangement, the rear court, and this "
        "field is what will let it try a side court where the code allows "
        "one.",
        None,
    ),
    FieldDef(
        "parking_court_prohibited",
        "bool",
        "True where the code lets a parking court in only through an "
        "application this screen does not credit, so a plan that parks its "
        "cars in a court -- behind the building, beside it, or as a column "
        "along a side alley -- is refused. Hillsboro's South Hillsboro "
        "12.65.520.G and Witch Hazel Village South 12.68.520.E: \"court "
        "yards and parking courts, may be approved as part of a PUD "
        "application\"; Steph ruled 2026-11-28 that a quadplex on an "
        "ordinary lot there may not use one: \"Red\" (rulings.yaml "
        "`2026-11-28-hillsboro-pud-parking-court-red`). The check is "
        "`parking_court` and no adjustment or variance carries it "
        "(`flats.score.relief.NO_ZONING_RELIEF`). A design that parks "
        "nothing on the lot, or parks under the building, is untouched. "
        "Absent means a court is allowed on the code's other terms.",
        None,
    ),
    FieldDef(
        "parking_lot_street_required",
        "bool",
        "True where building the pod's court, a \"parking lot\" in the "
        "code's own words, brings review standards that require on-site "
        "streets the lot cannot carry. Washington County CDC 408-2.1 C "
        "applies 408-4 to 408-9 \"To construction of new parking lots\" "
        "excepting only the uses of 408-2.1 B(4) and (5), not Middle "
        "Housing, and on a community plan's Local Street Connectivity "
        "Lands 408-6.2 says \"on-site streets shall be provided\". The "
        "CDC defines no \"parking lot\" (106), and uses the words for "
        "every off-street parking area of stalls and aisles (413-3), "
        "including one serving four or fewer homes (390, 431). Steph "
        "2026-12-05: \"If we have to build a street connection, the lots "
        "won't work anyways\" (rulings.yaml "
        "`2026-12-05-washco-parking-lot-definition`). The check is "
        "`parking_lot_street` and no adjustment or variance carries it. A "
        "design that parks nothing on the lot is untouched. Absent means "
        "no such standard reaches the court.",
        None,
    ),
    FieldDef(
        "parking_required_yard_prohibited",
        "bool",
        "True where the code keeps required parking out of every REQUIRED "
        "yard -- the setback strips, not the ground beside or behind the "
        "building past them. Cornelius 18.145.010 (B): \"Unless otherwise "
        "provided, required parking and loading spaces shall not be located "
        "in a required yard\", where 18.195 defines a parking space as the "
        "stall \"together with maneuvering and access space\", so the "
        "aisle is kept out too. What it changes is the REAR court: everywhere "
        "else the court shares the rear yard (the ground behind the wall is "
        "the deeper of the court and the yard); here the two stack, the court "
        "standing in front of the yard (`paper.behind_wall_ft`). The side "
        "yards need nothing new -- the court and the lane are searched inside "
        "the envelope, which the side setbacks already cut -- and the front "
        "is `parking_street_setback_ft`. An alley cannot be the aisle under "
        "it either: the car would back across the yard strip. Not the "
        "townhouse model-code ban on parking in the side yard of a townhouse "
        "(`parking_side_prohibited`), which keeps a court from standing "
        "beside the building at all. Steph, 2026-10-01: \"Yes, charge "
        "them.\" Optional: absent means the court shares the yard, as it "
        "always has.",
        None,
    ),
    FieldDef(
        "parking_covered_required",
        "bool",
        "True where the code requires the required parking to be COVERED -- "
        "a garage or a carport over the stall. Cornelius prints it in every "
        "residential zone: \"One covered parking space shall be provided for "
        "each dwelling unit either on the individual lot or in an off-street "
        "parking bay within 100 feet\" (R-7, R-10, A-2, CR, GMU). The pod "
        "parks in an open court and builds no cover, so where this is True "
        "the screen fails the lot on it (`covered_parking`): one covered "
        "stall a unit asked, none provided, unless the design parks under "
        "the building (`tuck_under`). False where state law forbids the "
        "requirement for this building: OAR 660-046-0220(2)(e)(D), \"A Large "
        "City may allow, but may not require, off-street parking to be "
        "provided as a garage or carport\", for a triplex or quadplex. The "
        "townhouse rules in (3)(e) let a city require covered parking, at "
        "the price of a three-storey height, so on the unit-lot path the "
        "city's sentence stands. Steph, 2026-10-01: the pod has no covered "
        "parking. Optional: absent means no such requirement was read.",
        None,
    ),
    FieldDef(
        "solar_shade_limit",
        "bool",
        "True where the code caps a building's height by the shade it casts "
        "on the lot to the north. Cornelius 18.160 applies \"to an "
        "application for a building permit for all structures in all "
        "single-family zones\" (R-7 and R-10) and caps the shade point -- "
        "the peak of a roof pitched 5 in 12 or steeper, the eave of a flatter "
        "one -- at H = (2 x SRL - N + 150) / 5, SRL its distance from the "
        "northern lot line and N the north-south lot dimension, counted at "
        "most 90. Nothing here knows which lot line faces north or where the "
        "peak lands, so nothing checks it. It never moves a verdict: where "
        "True the screening carries a `solar_shade` warning, which the lot "
        "page shows beside the colour. Steph, 2026-10-01: \"Green with a "
        "warning.\" Optional: absent means no such rule was read.",
        None,
    ),
    FieldDef(
        "alley_improved_required",
        "bool",
        "True where the code lets vehicle access come from an alley only "
        "once the alley is improved -- built to the jurisdiction's alley "
        "width and pavement standards. Washington County CDC 430-84 "
        "(\"For lots or parcels abutting an improved alley (defined as "
        "meeting alley width and pavement standards under Section 409-3.3 "
        "A), access may be taken from the alley\"). The alley's width is "
        "measured (quadfit s4) and its paving is not, so it never moves a "
        "verdict: where True and the court is reached from the alley "
        "(`parking_alley_access_required` on a lot with one), the screening "
        "carries the ALLEY-IMPROVEMENT-UNCONFIRMED flag, below the yellow "
        "line (coordinator 2026-11-08, FOLLOWUPS 105). Optional: absent "
        "means no such rule was read.",
        None,
    ),
    FieldDef(
        "corner_access_street",
        "enum",
        "Which street a lot with frontage on more than one takes its "
        "driveway from. `side`: the model-code sentence \"A townhouse "
        "project that includes a corner lot shall take access from a single "
        "driveway approach on the side of the corner lot\" (Gresham "
        "7.0431(B)(3)(b)(ii), Oregon City 17.16.040.B.2, Milwaukie "
        "19.505.5.F.2.b, Fairview 19.30(D)(2)(b), Troutdale 8.130.C.4.b.ii, "
        "Wilsonville 4.113 (c)(ii)) -- the curb cut goes on the street the "
        "building does not face, so the court behind the building is reached "
        "straight off the side street rather than down a lane beside the "
        "building. `lowest_class`: access from the street with the lowest "
        "functional classification first (Clackamas ZDO 845.03(A)(3), West "
        "Linn 48.030(B)(5), Fairview 19.162.020(5) for double-frontage lots, "
        "Happy Valley 16.44.120.B.4.b.iv since Ord. 603 of 2026) "
        "-- needs the street class per edge, which nothing measures; read as "
        "the side street on a corner lot (Steph 2026-10-02: the building "
        "faces the busier street, so the parking entrance goes on another "
        "side), a through lot keeping its own ruling. `any`: the code names no "
        "street (Portland, which routes to the alley first and is otherwise "
        "silent; Gladstone; Wood Village; unincorporated Multnomah). Tualatin "
        "is `lowest_class` since 2026-11-30: 75.020(1) (Ord. 1451-25) sends "
        "every lot that fronts more than one street to the lower class, and "
        "its through lots read it too (`front_lot_line_through: shortest`). "
        "Happy Valley and Milwaukie through lots (`owner`) read it per "
        "reading since 2026-11-30: a front on the busier, or an unclassed, "
        "end is held (THROUGH_ACCESS_BACK_STREET). Through lots whose code "
        "leaves both ends a front (`both`, `both_unless_no_access`: Oregon "
        "City, West Linn, Wilsonville, Portland, Fairview, unincorporated "
        "Clackamas) read it on the drawn plan: a drive off the busier, or an "
        "unclassed, end is held; ends of one class hold neither. Not read on "
        "a lot with one street.",
        None,
        choices=("any", "side", "lowest_class"),
    ),
    FieldDef(
        "parking_street_setback_ft",
        "length_ft",
        "How far a parking area must sit back from a street lot line. "
        "Portland keeps stalls out of the first ten feet and prints the ten "
        "(33.266.120.C.2.a). Happy Valley prints a ten too and does not mean "
        "it: 16.43.030.E.4 sets the standard to \"the same distance as the "
        "required building setbacks\" and floors it at ten, which comes to "
        "twenty-two feet in six of its districts and removes front-yard "
        "parking rather than trimming it. That is the field carried with "
        "`same_as` rather than a typed number -- see Value.same_as. The "
        "driveway reaching a rear court is not a parking area and is not "
        "caught by this. The drawn court is held to it off every front lot "
        "line and, unless `parking_street_setback_front_only` says otherwise "
        "or the value is `same_as` a building setback, off a corner's side "
        "street too (`flats.ingest.quadfit.court_setback_lines`).",
        False,
    ),
    FieldDef(
        "parking_street_setback_front_only",
        "bool",
        "True where the code states `parking_street_setback_ft` of the FRONT "
        "lot line only: Portland 33.266.120.C.2 (\"within the first 10 feet "
        "from a front lot line, and on corner lots ... within the side street "
        "setback\"), Canby 16.41.050 (A)(4)(b)(1) (\"from the front lot "
        "line\"). A corner's side street is then held to its own building "
        "setback on that line (the envelope's cut, else "
        "`setback_street_side_ft`, else `setback_front_ft`), as Portland's "
        "sentence asks. Absent: the number reaches every street lot line, as "
        "the field says.",
        None,
    ),
    FieldDef(
        "parking_building_buffer_ft",
        "length_ft",
        "Width of the pathway, plaza or landscape strip a code requires "
        "between a parking or maneuvering area and the wall of the building "
        "it serves. Fairview asks four feet and makes it a landscape buffer "
        "where the wall is ground-floor living space (19.163.030(E)(3)(b)). "
        "Real ground, subtracted from the court before any stall is seated.",
        False,
    ),
    FieldDef(
        "parking_lot_line_buffer_ft",
        "length_ft",
        "Width of the strip -- landscaped, as most codes word it -- a code "
        "keeps between a parking or maneuvering area and every lot line that "
        "is NOT a street: the rear line and the interior sides. The street "
        "lines are `parking_street_setback_ft`. It matters at the REAR: the "
        "court shares the rear yard everywhere a code lets it "
        "(`paper.behind_wall_ft`), so without this the court may run to the "
        "rear line, and a planted strip there takes the court's last feet. "
        "Charged as ground behind the wall past the court "
        "(`paper.behind_wall_ft`) and cut off the court's ground "
        "(`flats.ingest.quadfit.envelope_for`). An alley line is a lot line "
        "too, so a code stating it sends no stall backing into the alley "
        "across the strip (`paper._backout_shortfall`, conservative). At the "
        "sides the court is searched inside the envelope; a side setback "
        "narrower than the strip is widened to it there (Hillsboro's 0 ft "
        "SCC and UC sides). Optional: absent means the court may reach the "
        "rear line, as it always has.",
        False,
    ),
    FieldDef(
        "parking_lot_line_buffer_doubt_ft",
        "length_ft",
        "A stricter, unresolved keep-off distance for parking from non-street "
        "lot lines. It is tested as a second fit and never replaces the "
        "encoded setback or parking buffer. Optional: absent means no "
        "additional doubt is held.",
        False,
    ),
    FieldDef(
        "parking_lot_line_buffer_binds",
        "bool",
        "True where `parking_lot_line_buffer_ft` is read to stand for this "
        "building, so a plan that misses only by the strip is a miss and not "
        "a question. The question is OAR 660-046-0220(2)(e)(E) (and (3)(f)(C) "
        "for townhouses): a Large City must hold middle housing to the "
        "parking landscaping standards a detached house meets in the same "
        "zone. Stated True only where that rule cannot reach the zone -- the "
        "zone allows no new detached house or is zoned primarily commercial, "
        "so it is not land 'zoned for residential use' (ORS 197A.420(1)(j), "
        "the post-2027 world, Steph 2026-09-29) -- or where Steph ruled the "
        "strip designed into the plan (2026-12-05: Washington County "
        "unincorporated, Hillsboro, Tualatin, Gladstone). Optional: absent means the "
        "strip's reach is unconfirmed and `flats.ingest.quadfit.strip_waived` "
        "re-screens without it (PARKING-STRIP-UNCONFIRMED, Steph 2026-10-04).",
        None,
    ),
    FieldDef(
        "parking_lot_line_buffer_lane",
        "bool",
        "False where the code's `parking_lot_line_buffer_ft` sentence names "
        "the parking spaces only, so the drive lane leading to the court may "
        "use the side setback up to the lot line (Gladstone 17.48.040(2)(e): "
        "\"Parking spaces along the outer boundaries of a parking lot\"); the "
        "court stays the strip off. Optional: absent means the strip keeps "
        "the lane off the line too (Washington County 407-6.4 \"including "
        "access roads\", Tualatin 73C.210(3) \"vehicular circulation "
        "areas\") -- the conservative reading.",
        None,
    ),
    FieldDef(
        "parking_assigned_stalls_exempt",
        "bool",
        "True where the code exempts parking in spaces adjacent to and "
        "assigned to individual units from its parking-area design standards "
        "but the space dimensions (Hillsboro 12.50.360.A.2), so a plan whose "
        "stalls each stand beside their own unit owes no planted strip and "
        "no planting islands (`flats.ingest.quadfit.stalls_assigned`, Steph "
        "2026-12-06). Optional: absent means every court owes them -- the "
        "conservative reading.",
        None,
    ),
    FieldDef(
        "parking_side_yard_allowed",
        "enum",
        "Where parking and vehicle access areas may use one required side "
        "yard: `none` keeps today's full setbacks; `lane` lets only the drive "
        "lane overlap one side setback; `lane_and_court` also lets the "
        "parking court and stalls overlap that same side setback. The building "
        "keeps both full side setbacks, and `parking_lot_line_buffer_ft` "
        "remains between the parking and the lot line. "
        "`parking_side_prohibited` and `parking_required_yard_prohibited` "
        "always override this permission. Optional: absent means `none`.",
        None,
        choices=("none", "lane", "lane_and_court"),
    ),
    FieldDef(
        "parking_side_yard_stated",
        "enum",
        "The part of `parking_side_yard_allowed` the code actually states. "
        "`none` records silence; `lane` records only the drive lane; "
        "`lane_and_court` records both the lane and parking court. Optional: "
        "absent means `none`.",
        None,
        choices=("none", "lane", "lane_and_court"),
    ),
    FieldDef(
        "parking_island_sqft_per_space",
        "area_sqft",
        "Planted island a code asks INSIDE a parking area, in square feet per "
        "space. Tualatin 73C.210(4): \"Minimum 25 square feet per parking "
        "space\", placed \"at aisle ends\" -- a hundred square feet for "
        "the pod's four, on the ground the court needs. Charged as width "
        "along the row (`paper.court_across`): each stall's share, spread one "
        "stall deep. Optional: absent means no island is asked.",
        False,
    ),
    FieldDef(
        "parking_row_end_island_ft",
        "length_ft",
        "Least width of the planted island a code asks at EACH END of a "
        "parking row, and one more for every 10 contiguous spaces past the "
        "first ten. Beaverton Downtown Table 70.20.05.8.A S10: \"Landscape "
        "islands shall be provided at a rate of one for every 10 contiguous "
        "parking spaces and at the end of each parking row\", each \"a "
        "minimum area of 70 square feet ... and a minimum width of 6 "
        "feet\". Charged as length along the row (`paper.court_across`): "
        "both ends, read as two islands (the stricter reading of \"the "
        "end\"), at this width; standing one stall deep, an island of 6 ft "
        "already passes 70 square feet. Optional: absent means no island is "
        "asked.",
        False,
    ),
    FieldDef(
        "driveway_max_grade_pct",
        "percent",
        "Steepest longitudinal grade a code allows the private driveway at any "
        "point along it, as a percent. Beaverton EDM 210.21.G.1 sends driveway "
        "grades to the Standard Drawings, and Drawing 211 prints the private "
        "driveway at \"MAX 15%\" rising and \"MAX 12%\" falling from the right "
        "of way: held at the stricter 12 whichever way the lot falls. West Linn "
        "46.150(A)(15)/48.030(B)(3), Oregon City 16.12.035(K)(3) and Sandy "
        "17.98.100(D) print 15; Happy Valley 16.41.030(B)(6) 12. The screen "
        "reads the ground along the whole drawn drive, from the lot's street "
        "line to the court (``LotFacts.drive_profile``, flats/fit/drive_grade.py), "
        "steepest over the slope ruling's run (flats/config/slope.yaml run_m); "
        "ground over this is held out of GREEN (MEASURE-DRIVE-GRADE), never "
        "failed -- a finished grade can be cut or filled. Optional: absent "
        "means no grade is asked.",
        False,
    ),
    FieldDef(
        "driveway_avg_grade_pct",
        "percent",
        "Greatest average grade a code allows the private driveway, end to end, "
        "as a percent (West Linn 48.030(E)(5): \"The grade shall not exceed 10 "
        "percent on average, with a maximum of 15 percent\"). Read as the "
        "ground's fall from the lot's street line to the court over the drive's "
        "length; over it is held out of GREEN (MEASURE-DRIVE-GRADE), never "
        "failed. Optional: absent means no average is asked.",
        False,
    ),
    FieldDef(
        "driveway_end_grade_pct",
        "percent",
        "Steepest grade a code allows over the last stretch of the driveway "
        "before the parking (``driveway_end_run_ft`` long), as a percent (West "
        "Linn 46.150(A)(15) and 48.030(B)(3): \"the last 18 feet in front of the "
        "garage\" at 12). The pod has no garage; the stretch is read in front of "
        "the court its cars park in. Over it is held out of GREEN "
        "(MEASURE-DRIVE-GRADE), never failed. Optional: absent, or no run "
        "beside it, means no end grade is asked.",
        False,
    ),
    FieldDef(
        "driveway_end_run_ft",
        "length_ft",
        "How long the last stretch of the driveway ``driveway_end_grade_pct`` "
        "caps is, feet (West Linn: 18). Optional: only beside that cap.",
        False,
    ),
    FieldDef(
        "fire_access_max_ft",
        "length_ft",
        "How far a fire apparatus road may stand from the farthest part of "
        "the building's first-storey walls, measured by an approved route "
        "around the outside of the building (OFC 2025 503.1.1, 150 ft). A "
        "fire code number, not a zoning one: no zoning adjustment relieves "
        "it (:data:`flats.score.relief.NO_ZONING_RELIEF`), and sprinklers "
        "relax it only at the fire code official's discretion, which the "
        "screen does not assume (Steph 2026-10-01: red). The exception for "
        "one or two dwellings does not reach a fourplex. Stated once in the "
        "state layer for every zone; measured per plan by "
        ":func:`flats.fit.fire.route_ft` (FOLLOWUPS 28).",
        True,
    ),
    FieldDef(
        "facade_glass_other_pct",
        "percent",
        "Glass a facade that does not face a street must carry, as a share of "
        "that facade, held as each code prints it: Gresham 7.0420(I)(2), "
        "4.1152 S9(b) and 4.1252 S13(b), 5 percent of each non-street facade "
        "(Steph 2026-11-12, rulings.yaml 2026-11-12-gresham-glass-each-facade); "
        "Beaverton 60.05.15.8.A, 30 percent of the ground floor of every "
        "elevation visible within 200 ft of a street; South Hillsboro "
        "12.65.710.D.2.b, 8 percent of each side elevation; Gladstone "
        "17.21.070(3)(a), 40 percent of the ground floor of facades facing "
        "parking. The pod's end walls and back wall are such facades; the walls "
        "between its homes are not. The screen does not size the glass, which "
        "any wall can carry: it holds that every such wall can have windows at "
        "all, i.e. stands at least `wall_opening_min_ft` from every side and "
        "rear lot line (:func:`flats.ingest.wall_openings.wall_opening_gap`, "
        "FOLLOWUPS 186/187).",
        False,
    ),
    FieldDef(
        "window_spacing_ft",
        "length_ft",
        "Windows counted along a wall rather than measured as a share: Oregon "
        "City South End 17.22.080.A, \"an average of one window every fifteen "
        "feet of linear elevation on each floor of each elevation\". Every "
        "elevation, the pod's end walls and back wall with it, must then carry "
        "windows, so the screen holds what it holds for "
        "`facade_glass_other_pct`: each such wall stands at least "
        "`wall_opening_min_ft` from every side and rear lot line (FOLLOWUPS 187).",
        False,
    ),
    FieldDef(
        "wall_opening_min_ft",
        "length_ft",
        "Fire separation distance under which an exterior wall may have no "
        "openings: Oregon ORSC Table R302.1, \"Openings in walls  Not "
        "allowed ... < 3 feet\". Measured from the wall at right angles to "
        "a side or rear lot line; a wall facing a street or alley is measured "
        "to its centre line (ORSC R302.2) and so is never this close. A "
        "building code number, stated once in the state layer for every "
        "zone, and read only where a zone asks for glass on every non-street "
        "facade (`facade_glass_other_pct`).",
        False,
    ),
    FieldDef("open_space_min_pct", "percent", "Minimum private open space as a share of lot area.", False),
    FieldDef(
        "open_space_min_sqft",
        "area_sqft",
        "Minimum private open space stated as an area rather than a share. "
        "Held apart from `open_space_min_pct` because the two behave "
        "differently as the lot grows: Portland's Table 110-4 asks 250 square "
        "feet whatever the lot is, Milwaukie 96 per ground-floor dwelling "
        "(Table 19.505.3.D.1), and Gresham 15 percent -- which on a big lot "
        "is an order of magnitude more. A city that states both means both. "
        "The minimum DIMENSION some of them state alongside it is its own "
        "field, `open_space_min_dimension_ft` (one contiguous area) or "
        "`private_open_space_min_dimension_ft` (each dwelling's own).",
        False,
    ),
    FieldDef(
        "open_space_pct_in_addition",
        "bool",
        "True where the code asks the `open_space_min_pct` share ON TOP OF "
        "the `open_space_min_sqft` area rather than beside it: Beaverton "
        "Table 60.05.60.2 S8, 15 percent of the gross site in the Cooper "
        "Mountain Community Plan area, \"met in addition to the standards of "
        "Section 60.05.60.2.S4 through S6\" (S4 being the square-foot "
        "bands). The area check then asks for the two summed. Silent: the "
        "two are separate floors and each is checked alone.",
        None,
        label="open space share added to the area",
    ),
    FieldDef(
        "open_space_min_dimension_ft",
        "length_ft",
        "The side of a square that must fit entirely inside the required "
        "outdoor area, which is ONE contiguous piece holding the whole of "
        "`open_space_min_sqft`: Portland 33.110.240.B, 12 by 12 feet in R20 "
        "through R5 and 10 by 10 in R2.5, not in the front building setback "
        "and not on vehicle area (33.110.240.C). A shape test on the ground "
        "the building and its pavement leave, never an amount: a lot with "
        "thousands of square feet left over can still hold no 12-foot square "
        "once a turned pod, its lane and its court stand on it.",
        False,
        label="min. outdoor area dimension",
    ),
    FieldDef(
        "private_open_space_min_dimension_ft",
        "length_ft",
        "The least width and depth of EACH dwelling's own private open space, "
        "whose area is `open_space_min_sqft` shared out per dwelling: "
        "Milwaukie Table 19.505.3.D.1.a, 96 square feet per ground-floor "
        "unit with a minimum dimension of 5 feet, directly accessible from "
        "the unit. Held apart from `open_space_min_dimension_ft` because it "
        "is four pieces off four walls, not one piece anywhere on the lot.",
        False,
        label="min. private open space dimension",
    ),
    FieldDef(
        "min_landscaped_pct",
        "percent",
        "Minimum share of the site kept in landscaping. Distinct from private "
        "open space: nobody has to be able to sit in it, and it is written "
        "against the whole site rather than per unit. Portland Table 120-4 "
        "asks 30 percent in RM1 and 15 in RM4, and it binds the same way a "
        "coverage cap does -- it is lot area the pod and its parking may not "
        "have.",
        False,
    ),
    # --- building frontage ----------------------------------------------
    FieldDef(
        "building_frontage_min_pct",
        "percent",
        "Least share of a street frontage the building must occupy, counted "
        "between the minimum and the maximum front setback "
        "(`setback_front_max_ft`): Beaverton 60.05.15.6.A, \"At least 60 "
        "percent of the site's Primary Frontage ... shall be occupied by a "
        "building\"; Washington County 392-8, 50 percent; Beaverton Downtown "
        "70.20.05.4 S1, 50 to 90 by street type. Measured on the drawn plan "
        "(:func:`flats.fit.frontage.building_runs`): the feet of street line "
        "from which the first thing seen straight into the lot is the "
        "building, within the band, over that street's length. One pod fills "
        "at most its own width, so on a wide lot it fails -- RED where no "
        "more pods could stand side by side along the street to fill it, "
        "held out of GREEN where they could (Steph 2026-10-21). Where the share "
        "turns on a street type FLATS does not hold, this is the HIGHEST any "
        "type asks (GREEN only above it) and `building_frontage_min_pct_least` "
        "the lowest (RED only below it). On a lot with more than one street "
        "the code picks the primary frontage (transit, classification), which "
        "is not held: GREEN needs every street to clear this share. On a "
        "street the code widens, both are measured from the line the widened "
        "street leaves (:func:`flats.fit.frontage.with_strips`, FOLLOWUPS 337).",
        False,
    ),
    FieldDef(
        "building_frontage_min_pct_least",
        "percent",
        "The LOWEST share `building_frontage_min_pct` can be where the code "
        "sets it by a street type nothing here holds (Beaverton Downtown "
        "70.20.05.4 S1: Local 75, Major 50, Commercial 90). A pod that cannot "
        "reach it on any street fails; one between this and "
        "`building_frontage_min_pct` is held out of GREEN on the unheld "
        "street type, never failed on it. Absent, the two are one number.",
        False,
    ),
    FieldDef(
        "building_frontage_min_pct_by_street_type",
        "street_table",
        "The share `building_frontage_min_pct` asks of each street TYPE, where "
        "the code prints it by type and stretch and a traced map types the "
        "lot's streets: Beaverton Downtown Table 70.20.05.4.A S1 by Figure "
        "70.15.15.1 (Hall and Watson between Canyon and Fourth 90, Commercial "
        "90, Local 75, Canyon between Rose Biggi and East 70, other Major 50, "
        "...). Held as a list of [row as the code prints it, percent]; each of "
        "the lot's streets names its row "
        "(`LotFacts.street_line_typology`, flats/geom/street_typology.py), and "
        "the primary frontage is the street of the highest type (70.15.15.1.B). "
        "Read only where every street of the lot was typed and its row is "
        "listed: the primary owes its own row's share (RED where no pod and no "
        "row of pods could fill it), every other street its own row's share "
        "for GREEN (never RED). Anything unread keeps `building_frontage_min_pct` "
        "and `_least` as the band.",
        False,
    ),
    FieldDef(
        "building_frontage_other_pct",
        "percent",
        "Least share of each OTHER street frontage -- a corner lot's side "
        "street, a through lot's far street -- the building must occupy: "
        "Beaverton 60.05.15.6.A.2, 35 percent of the secondary frontage; "
        "Washington County 392-9.5 A, the 50 percent on every frontage of a "
        "corner lot. Read with the primary on whichever street serves the "
        "pod best when deciding a failure. Where the zone sets "
        "`building_frontage_min_pct_least` (a share by street type) this is "
        "the most the other street may ask and never fails a lot: it holds "
        "it out of GREEN only. Absent, the other streets ask nothing.",
        False,
    ),
    FieldDef(
        "building_frontage_through_one",
        "bool",
        "True where a THROUGH lot (streets at both ends, not a corner) owes "
        "the building frontage share on one of its streets only: Washington "
        "County 392-9.5 B(1), \"At least one frontage must meet the maximum "
        "setback and street frontage occupancy requirements\". The other "
        "street then asks nothing.",
    ),
    FieldDef(
        "building_frontage_less_drive",
        "bool",
        "True where the code takes the driveway's width off the street "
        "frontage before the building's share is figured: Beaverton "
        "60.05.15.6.A.4.a (\"The width of the widest part of the driveway's "
        "public element for a maximum of one driveway\") and Downtown "
        "70.20.05.4 S1.g.I. The pod's one drive comes off the street it "
        "crosses.",
    ),
    FieldDef(
        "building_frontage_plaza_pct",
        "percent",
        "Share of the total public street frontage a plaza may take off the "
        "frontage before the building's share is figured, at the applicant's "
        "choice: Beaverton 60.05.15.6.A.4.c (\"Plazas up to 20 percent of the "
        "total public street frontage per site\") and B.3.d. The pod's plan "
        "draws no plaza, so it is taken only where it could save a lot from "
        "RED, never toward GREEN.",
        False,
    ),
    FieldDef(
        "building_frontage_band_ft",
        "length_ft",
        "How far from the street line the building's share of the frontage "
        "counts, where the code counts it nearer than the maximum front "
        "setback: Canby DCO 16.41.050.A.1.b, \"At least x% of the length of "
        "each lot frontage shall be developed with a building(s) built at the "
        "minimum setback from the street lot line\" -- the minimum setback, "
        "0 ft in Table 1, while the rest of the frontage may stand back to "
        "the 15 ft maximum. Absent, the band is `setback_front_max_ft`. "
        "Where the zone states no maximum, a band stated here as a number "
        "bounds the share on its own: Hillsboro Table 12.65.850-1 counts the "
        "Active Use property line coverage within 10 or 15 ft, while "
        "12.65.130.A leaves the base zone's maximum (none in the South "
        "Hillsboro multi-dwelling zones) as the setback test (FOLLOWUPS 147).",
        True,
    ),
    FieldDef(
        "building_frontage_basis",
        "enum",
        "What the code measures the building's share of the frontage on "
        "(Steph 2026-10-21, rulings.yaml 2026-10-21-frontage-share-measured-"
        "as-coded). `site`: the site or the development -- the original lot, "
        "for both forms of the pod, the four townhouse lots together being "
        "the site (Beaverton 60.05.15.6 and 70.20.05.4, \"site frontage\"; "
        "Washington County 392-8, \"a site's street frontage(s)\"; Gresham "
        "7.0420(J)(1)(a) and 7.0512(A)(2) S2). `lot`: each lot on its own, so "
        "the townhouse form owes the share on every one of its unit lots. "
        "Absent is `site`. No code in the corpus says `lot` yet, and the "
        "screen does not measure one: the townhouse form is held out of "
        "GREEN on it, never passed on the original lot's share.",
        choices=("site", "lot"),
    ),
    FieldDef(
        "building_frontage_corner",
        "enum",
        "Which street of a CORNER lot owes the building share "
        "(`building_frontage_min_pct`) where the code names the primary "
        "frontage by its class. `highest_class`: the street with the highest "
        "classification on the city's TSP map, alone (GDC 3.0100, Primary "
        "Street: \"the primary street shall be the street with the highest "
        "classification ... When two streets have the same classification, "
        "the applicant shall identify the primary street frontage\"; Steph "
        "2026-10-22, rulings.yaml "
        "2026-10-22-gresham-corner-frontage-main-street). Read off "
        "`LotFacts.street_line_ranks`: two streets of the same measured class "
        "are the applicant's pick, either one filled passes; a street whose "
        "class nobody read leaves the primary unheld and the lot out of "
        "GREEN unless every street is filled. `street_type`: the code ranks "
        "its own street types on a map FLATS does not hold (Gresham Downtown, "
        "Map 4.1140), so the primary is unheld. `transit_then_class`: the "
        "code orders the primary by transit, then class (Beaverton "
        "60.05.15.6.A.1: a street with Frequent Transit Service, then one with "
        "other transit, then the highest class but a freeway or principal "
        "arterial), read off `LotFacts.street_line_transit` and "
        "`street_line_ranks` on any lot with two or more streets; held only "
        "where the order picks one street on what was read. "
        "`major_transit_then_class`: the code names one frontage by a major "
        "transit street, then the higher functional classification, then the "
        "longest frontage (Clackamas ZDO 1005.02(E)(3)), read off "
        "`LotFacts.street_line_transit` (the county's Comprehensive Plan Maps "
        "5-8a/5-8c, traced) and `street_line_ranks` on any lot with two or "
        "more streets; held only where the order picks one street on what was "
        "read. Absent is the same as unheld: every "
        "street for GREEN, the best street alone for RED.",
        choices=("highest_class", "street_type", "transit_then_class", "major_transit_then_class"),
    ),
    # --- orientation ----------------------------------------------------
    FieldDef(
        "orientation_constraint",
        "enum",
        "How the code constrains building orientation. `entrance_only` binds the main entrance without fixing the long axis; `axis_required` forces the building to face the street, which halves the orientations the fit stage may try.",
        None,
        "building_orientation",
        choices=("none", "entrance_only", "axis_required"),
    ),
    FieldDef(
        "entrance_faces_street",
        "enum",
        "Whether the code's main-entrance standard lets the pod stand turned, "
        "its 30 ft end to the street and every front door facing a side yard "
        "(FOLLOWUPS 153; Steph 2026-11-08: \"Each muni will have a standard "
        "typically\"). `required`: the entrance must face the street (or "
        "within the angle it prints, `entrance_angle_max_deg`) and nothing "
        "the turned building can do meets it, so a design whose doors are on "
        "its long face is searched only with that face toward a street the "
        "lot abuts -- the front, or a corner's side street -- and drawn "
        "with it toward that street (flats.score.paper.door_limit; rel4 "
        "move-read finding 2). `alternative`: required, "
        "but the code offers a way the turned building meets with a design "
        "detail -- a porch of a stated size, the end home's door within a "
        "stated distance of the street wall -- which the pod can be adapted "
        "to (rulings.yaml 2026-10-14-unchecked-design-details), so the turned "
        "fit stands. Steph 2026-11-08 (rulings.yaml 2026-11-08-no-porch-end-door): "
        "the pod takes no end-home porch door or street-end windows, so a code "
        "whose only alternatives are those (or an angle a 90-degree turn cannot "
        "meet) is `required`. `not_required`: no entrance standard reaches the pod. "
        "`unclear`: one reaches it and whether a turned building meets it is "
        "a reading nobody has settled. `unclear`, or absent, holds a turned "
        "fit out of GREEN on ENTRANCE-TURNED and never fails it; a building "
        "that also fits facing the street is read that way. Corner lots: "
        "facing either street counts. `required_named`: `required`, and on "
        "a lot with more than one street the code names which one the "
        "entrance faces (the official address, the street with the most "
        "foot traffic, a mapped access street) -- which nothing the screen "
        "reads tells, so a corner or through lot, or one whose streets were "
        "never measured, is held out of GREEN on ENTRANCE-STREET. "
        "`required_transit`: `required`, and on a lot with more than one "
        "street the entrance faces the transit street of the highest class "
        "(PCC 33.120.231.B.3), which the city's transit map names "
        "(flats.ingest.door_transit); where the map does not settle it the "
        "lot is held out of GREEN on the same flag.",
        None,
        "building_orientation",
        choices=("required", "required_named", "required_transit", "alternative", "not_required", "unclear"),
        label="front-door orientation rule",
    ),
    FieldDef(
        "entrance_angle_max_deg",
        "count",
        "The angle, in degrees, the main-entrance standard lets the entrance "
        "stand off the street, where `entrance_faces_street` is `required` "
        "or `required_named`: the Large Cities Model Code's \"be at an angle "
        "of up to 45 degrees from the street\" and the codes copied from it "
        "(OAR 660-046 Exhibit B C.2.b.ii; Portland 33.110.230.C, Milwaukie "
        "19.508.4's \"'facing' means within 45 degrees of the street property "
        "line\"). The fit may stand the door face up to this far off a street "
        "the lot abuts (flats.score.paper.door_limit). Absent: nought, the "
        "door face parallel to a street line -- the conservative reading of "
        "a code that prints no angle. rel4 move-read finding 2, 2026-11-08.",
        True,
        "building_orientation",
        label="max. entrance angle from the street",
    ),
    FieldDef(
        "front_lot_line_corner",
        "enum",
        "Which of a corner lot's street lines is the front. `shortest`: the "
        "code fixes it as the shortest (or narrowest) street lot line -- "
        "Portland 33.910, Oregon City 17.04.490, Wilsonville 4.001(161), West "
        "Linn 02 (Lot line, front), Wood Village 720.030, unincorporated "
        "Multnomah 39.2000 -- with the owner choosing only when two are of "
        "equal length. `owner`: the owner or applicant designates it (Gladstone "
        "17.06, Happy Valley 16.12, Troutdale 1.020 \"may face either "
        "street\" unless the corner is one continuous curve, Lake Oswego 50.04 "
        "with the Manager deciding a dispute). `depth`: the street line from "
        "which the lot makes the zone's minimum lot depth is the front, the "
        "applicant choosing where it is made both ways (Gresham 3.0100; "
        "Steph's page check of 2026-10-20, id 295) -- a lot that makes it "
        "neither way is offered both, its depth check answering it. "
        "`entrance`: the street the building faces -- where the main "
        "entrance is (Fairview 19.13 front yard orientation), \"the street on "
        "which the ... development will face\" (Milwaukie 19.200), the street "
        "\"which the principal use or structure is facing\" (Canby 16.04.320): "
        "each street is tried as the front with the doors bound to face it, "
        "the better kept (FOLLOWUPS 233). "
        "`both`: every street line is a front line and gets the front "
        "setback (unincorporated Clackamas ZDO 202) -- for placing the "
        "building, again the owner's choice. `worse`: the code names the "
        "front by something the screen does not hold, or two sentences part (Tualatin "
        "31.060's shortest line against Table 40.300's front door): both "
        "streets are tried and the WORSE answer kept (FOLLOWUPS 232). A site "
        "plan reads this to "
        "decide whether it may try each street as the front: only `shortest` "
        "and `depth` take the choice away. Steph's ruling of 2026-09-19 "
        "(HUMAN_TODO 21) says how to choose where the code leaves it to us.",
        None,
        choices=("shortest", "owner", "entrance", "both", "depth", "worse"),
    ),
    FieldDef(
        "front_lot_line_through",
        "enum",
        "Which of a THROUGH lot's street lines (streets on two opposite "
        "sides) is a front line, and so which setback the far street line "
        "takes. `both`: every street line is a front line and takes the front "
        "setback -- Portland 33.910 (\"a through lot has two front lot lines "
        "regardless\"), Wood Village 720.030 (the same sentence), Oregon City "
        "17.54.030(A) (\"the required front yard on each street\"), "
        "Wilsonville 4.169(.01), West Linn 02 (\"there is no rear lot "
        "line\"), and by definition Gladstone 17.06.290, Troutdale 1.020 (a "
        "rear lot line does not abut a street) and unincorporated Multnomah "
        "39.2000. `both_unless_no_access`: both, except that a street line "
        "vehicle access is barred from is the REAR line -- Clackamas ZDO 202 "
        "(\"abuts a collector, arterial, expressway ... that precludes motor "
        "vehicle access\"). Nothing measures street class or an "
        "access strip, so the screen takes whichever end is the worse to lose "
        "to a rear setback. `owner`: the applicant names one street line the "
        "front and the far one is the rear line, with the rear setback -- "
        "Happy Valley 16.12 (\"which lot line is to be the front lot line and "
        "which lot line is to be the rear\"), Milwaukie 19.201 (\"the street "
        "on which the contemplated development will face\"). `manager`: the "
        "planning manager names the front (Gresham 3.0100, double frontage "
        "lots); screened as `both`, the reading the city's own Rear Lot Line "
        "definition and Table 4.0131 note 2 give, with the guess flagged "
        "THROUGH-FRONT-GUESSED below the yellow line (Steph's page check of "
        "2026-10-20, id 297: \"This would be a green flag\"). `shortest`: the "
        "code's Front Lot Line definition names it -- the shorter street line, "
        "on equal lines the street of the lower functional class, on equal "
        "classes the applicant's choice -- and the far line is the rear "
        "(Tualatin 31.060); equal lines with an end unclassed read as unread, "
        "and where the code sends the driveway to the lowest-class street a "
        "reading whose rear street is the quieter, or unclassed, is held "
        "(THROUGH_ACCESS_BACK_STREET, FOLLOWUPS 41); under `owner` the same "
        "reading is held and the reading fronting the quieter street, where "
        "one exists, is the one kept (Happy Valley, Milwaukie). Unread (Fairview's "
        "residential districts) is screened like "
        "`both_unless_no_access`: the worst of both fronts and either end "
        "rear, since a rear setback larger than the front makes \"both "
        "fronts\" the lenient reading. Read by :mod:`flats.geom.corner`.",
        None,
        choices=("both", "both_unless_no_access", "owner", "manager", "shortest"),
    ),
    FieldDef(
        "rear_lot_line_corner",
        "enum",
        "Which interior line of a corner lot is the REAR line, once the "
        "front is named. Unread: the line opposite the front, the rear lot "
        "line definition's own words in most codes. `director`: the code "
        "hands the corner lot's rear to an official -- Oregon City 17.04.1000 "
        "(\"In the case of a corner lot, the community development director "
        "shall determine the rear lot line\"). Nothing says which line the "
        "official picks, so each interior line is tried as the rear (the one "
        "opposite the front, and the one opposite the street side) and the "
        "WORSE answer kept (FOLLOWUPS 222). Read by :mod:`flats.geom.corner`.",
        None,
        choices=("director",),
    ),
)

FIELDS: dict[str, FieldDef] = {f.name: f for f in _F}

#: How many dwellings the standards in this registry are read for.
#:
#: Not a design parameter -- the design catalog carries its own unit count.
#: This is a property of the FIELD: `min_lot_sqft` is defined as the minimum
#: lot area *for a fourplex*, so a code that states its lot area per dwelling
#: unit has stated this field four times over. Written down because the
#: multiplication has to happen somewhere, and the two honest places are here
#: or nowhere -- a rule file that typed the product would be citing a sentence
#: for a number the sentence does not print.
DWELLINGS = 4

#: Fields a rule file may state as an area per dwelling unit rather than as a
#: density. Portland prints its multi-dwelling floor as "1 unit per 2,500 sq.
#: ft. of site area" and prints 17.424 units per acre nowhere; the two are the
#: same standard, and only one of them is in the document. The conversion runs
#: through :data:`SQFT_PER_ACRE`, and what a citation is checked against is the
#: figure the table prints.
PER_UNIT_AREA_FIELDS: frozenset[str] = frozenset(
    {"min_density_du_per_acre", "max_density_du_per_acre"}
)

#: Square feet in an acre. The one conversion this registry performs, and it
#: is here rather than in a rule file because a file that typed the quotient
#: would be citing a sentence for a number the sentence does not contain.
SQFT_PER_ACRE = 43_560

#: Fields whose number is a rate, so the quantity underneath it decides what
#: the number means. Portland's multi-dwelling floor is stated per square foot
#: of *site area*, which is the lot; nearly every other Oregon city states its
#: density per *net acre*, which is the lot less rights-of-way, floodplain,
#: steep slopes, wetlands and Goal 5 resources. Those are different
#: denominators and they are not close: Tualatin's own code offers 15 to 20
#: percent as the deduction to assume when nobody has surveyed it.
#:
#: A screen holding only the parcel's square footage can run the first
#: outright. For the second the lot's own area is still a bound -- net is
#: never more than gross -- which settles a floor that clears and a ceiling
#: that is exceeded, and leaves the other outcome to a survey nobody ran.
#: `measured_on` is how a rule file says which one it is.
#:
#: A floor area ratio is the same shape of number and takes the same
#: subtraction. West Linn prints one sentence in all nine zone chapters —
#: "Type I and II lands shall not be counted toward lot area when determining
#: allowable floor area ratio" — so the ratio that governs there is the
#: building's floor area over something smaller than the lot, and the bound
#: argument above carries over unchanged: a FAR already over the ceiling on
#: the whole lot is over it on any part of the lot. A minimum ratio turns the
#: same way as a minimum density: Canby's 0.4 (CMC 16.41.050 Table 3) is over
#: "the lot area net of any publicly dedicated right-of-way or land", so a
#: building that clears it on the whole lot clears it on any part of it.
MEASURED_ON_FIELDS: frozenset[str] = frozenset(
    {"min_density_du_per_acre", "max_density_du_per_acre", "max_far", "min_far"}
)

#: Fields a rule file may state per dwelling unit rather than outright.
#: An area scales with the number of dwellings; a width, a depth or a setback
#: does not. MCC 39.4862(C) asks "5,000 square feet for each dwelling unit"
#: and a fourplex needs four of them; four times a minimum lot WIDTH would be
#: a requirement no code anywhere states.
PER_DWELLING_FIELDS: frozenset[str] = frozenset(
    {"min_lot_sqft", "open_space_min_sqft"}
)

#: Fields a rule file may state in ACRES rather than in square feet. Rural
#: Oregon is written this way and only this way -- MCC 39.4245(A) asks 80 acres
#: of a new EFU parcel, 39.4325 asks 20 of MUA-20, 39.4705(E) asks 38 of a
#: dwelling in MUF -- and none of those articles prints a square footage
#: anywhere. Typing the product into the file would cite a sentence for a
#: number the sentence does not contain, which is the failure this registry
#: exists to make impossible; the multiplication runs through
#: :data:`SQFT_PER_ACRE` at load and the citation is checked against the
#: acreage a reader will actually find.
#:
#: Restricted to areas for the same reason as `per_dwelling`: an acre is a
#: unit of area, and a lot WIDTH stated in acres is not a rule any code
#: writes.
ACRE_STATED_FIELDS: frozenset[str] = frozenset({"min_lot_sqft"})

#: Fields a rule file may state as ACRES PER DWELLING UNIT -- the two
#: conversions above, composed, and the composition is the whole reason it
#: exists. Multnomah County's Planned Development overlay is the case: MCC
#: 39.5340(A) sets the number of dwellings a PD may hold by "dividing the total
#: site area by the minimum lot area per dwelling unit required by the
#: underlying district", and the underlying districts state that minimum in
#: acres -- one acre in the Orient Rural Center Residential zone, five in Rural
#: Residential. So a four-unit PD needs four acres in the first and twenty in
#: the second, and neither article prints either figure.
#:
#: Written as its own form rather than by letting a value carry `acres` and
#: `per_dwelling` together, because the citation check has to know which single
#: figure a reader will find in the text. Here that figure is the acreage, and
#: the file states the acreage.
ACRE_PER_DWELLING_FIELDS: frozenset[str] = frozenset({"min_lot_sqft"})

#: Fields a rule file may state as a count of spaces FOR THE WHOLE BUILDING
#: rather than as a rate per unit. Oregon's middle-housing rule is written this
#: way and the cities that adopted its model code copied the wording: OAR
#: 660-046-0220(2)(e)(B) caps what a large city may require of a quadplex at
#: "one space in total" under 3,000 square feet, rising a space a band to "four
#: spaces in total" at 7,000 -- and prints 0.25, 0.5 and 0.75 nowhere. The word
#: doing the dividing is "Quadplexes" in the stem of the sentence, which is
#: :data:`DWELLINGS` by another name.
#:
#: Restricted to the two parking fields because a total is only a total where
#: the standard counts things the building has. A lot WIDTH stated as a total
#: for four dwellings is not a rule any code writes.
PARKING_TOTAL_FIELDS: frozenset[str] = frozenset(
    {"parking_min_per_unit", "parking_max_per_unit"}
)

#: The height, in feet, of the building this screen answers for. A design
#: constant in the rules registry for the same reason :data:`DWELLINGS` is one:
#: some codes state a standard as a function of the building rather than of the
#: lot, and the multiplication has to happen somewhere. The two honest places
#: are here or nowhere, and nowhere means a rule file typing a product that
#: appears in no ordinance.
#:
#: Portland's Table 150-2 is the case that forced it. The IR column of all
#: three minimum-setback rows is one merged cell: "1 ft. for every 2 ft. of
#: building height but not less than 10 ft." For a 26 ft pod that was 13 ft, and
#: 13 is printed nowhere.
#:
#: It is the TALLEST design new runs screen (the active catalog entries), not
#: an average, because a taller building owes a larger setback and the
#: conservative answer is the strict one. `flats/tests/test_height_ratio.py`
#: fails the moment an active entry and this constant part company, which is
#: the revisit this constant is owed rather than a number that silently goes
#: stale.
#:
#: 20 since 2026-11-12 (rulings.yaml 2026-11-12-single-design-80x25-20ft:
#: pod80x25@3, "20 ft tall"); 26 before. Archived designs are never screened,
#: so they do not hold it up.
#:
#: Left at 20 on 2026-11-12 (rulings.yaml
#: 2026-11-12-pod-height-19ft-1in-no-parapet) although the pod measures
#: 19 ft 1 in on flat ground (8 in slab, 18 ft 4 in structure, 1 in roofing,
#: no parapet): everything that grows with height reads this constant, and
#: 20 is the cautious side, covering a city that measures from the low side
#: of a sloped lot. Only a code MINIMUM height is tested on the measured
#: figure (``Design.measured_height_ft``).
DESIGN_HEIGHT_FT = 20

#: The number of stories of the building this screen answers for, read the
#: same way as :data:`DESIGN_HEIGHT_FT` and for the same reason. Cornelius
#: 18.35.050 (D) states A-2's rear yard as "10 feet in depth for a
#: single-story structure, plus five feet per additional story", and a
#: two-story pod owes 15 -- printed nowhere. The tallest design in the
#: catalog, because more stories owe more yard; `flats/tests/test_per_story.py`
#: fails the moment the catalog and this constant part company.
DESIGN_STORIES = 2

#: Fields a rule file may state as a ratio of building height. Restricted to
#: the yards and the separation between buildings, because those are the
#: standards codes actually write this way -- a step-back against a smaller
#: neighbour, a light-and-air rule, a fire-separation rule. A minimum lot AREA
#: stated per foot of height is not a rule any code writes, and a maximum
#: height stated as a fraction of itself is not one either.
HEIGHT_RATIO_FIELDS: frozenset[str] = frozenset(
    {
        "setback_front_ft",
        "setback_side_ft",
        "setback_street_side_ft",
        "setback_rear_ft",
        "min_building_separation_ft",
    }
)

#: Fields set by the BEARING of a lot line rather than by its class, and the
#: only fields a rule file may state as an angle drawn from the top of the
#: building (`from_top_degrees`). Clackamas ZDO 1005.02(L) is the case: "a
#: 60-degree angle line from the top of the structure to the natural ground
#: elevation north of the structure", and a 15-degree one east and west,
#: "Separation = b x .267 (tan 15 degrees)". The formula fixes how the angle
#: is measured -- b x tan 15 is a distance, so the 15 is off the VERTICAL --
#: and the 60 is read the same way: 26 ft x tan 60 is 45 ft, printed nowhere.
#: The envelope cuts them from each lot line by the way it faces
#: (:mod:`flats.geom.bearing`); a reader that knows no facing must take the
#: north figure on every line, which is what a zone's side and rear say when
#: they point here (`same_as: setback_north_ft`).
BEARING_FIELDS: frozenset[str] = frozenset({"setback_north_ft", "setback_east_west_ft"})

#: Fields a rule file may state with a STEP-BACK behind them -- a second rule,
#: usually in a different chapter, that limits how tall a building may be near
#: the line and so decides how far back a building of a given height has to
#: stand. Gresham 7.0420(G)(1) is the case: in six of its residential districts
#: "the maximum roof height at the rear setback line is 21 feet and increases
#: at a rate of one foot in height for every one foot of distance further from
#: the rear property line", which for a 26 ft box is five feet further back
#: than the district table prints.
#:
#: Restricted to the yards, because a step-back is a rule about a lot line. It
#: is the second form here that reads :data:`DESIGN_HEIGHT_FT`, and unlike
#: `per_height_ft` it does not replace the district's own number -- it adds to
#: it, which is why a value carrying one states both figures and cites both
#: sentences.
STEP_BACK_FIELDS: frozenset[str] = frozenset(
    {
        "setback_front_ft",
        "setback_side_ft",
        "setback_street_side_ft",
        "setback_rear_ft",
    }
)

#: Fields whose absence should not by itself block a zone from `verified`.
#: Everything else, if the code speaks to it, must be encoded or explicitly
#: recorded as not-applicable via the clause ledger.
OPTIONAL_FIELDS: frozenset[str] = frozenset(
    {
        # Stated for every zone at once by the state layer (OFC 503.1.1);
        # never a city's to state or omit, so never a city's gap. A guard
        # test holds that every zone resolves it (test_fire.py).
        "fire_access_max_ft",
        # The building code's no-openings distance (ORSC Table R302.1), stated
        # once in the state layer like the fire route; and the one city that
        # asks for glass on every non-street facade (Gresham 7.0420(I)(2)).
        "wall_opening_min_ft",
        "facade_glass_other_pct",
        "window_spacing_ft",
        # Answers the height question in the other unit. Required-ness is
        # handled by ALTERNATIVES in the resolver, which reads one as
        # standing in for the other; listed as required here it would be
        # demanded of every zone whose code states feet.
        "max_height_stories",
        # The floor under the same question, in either unit. Four districts in
        # the corpus state one and every one of them is mixed-use: a minimum
        # height is a main-street standard, not a residential one, so silence
        # is the ordinary case and says nothing about whether a zone is fully
        # read. Both are optional for the same reason `max_height_stories` is:
        # a code that states feet is not incomplete for omitting storeys.
        "min_building_height_ft",
        "min_building_height_stories",
        # The ground storey's own floor, written by one district in the
        # corpus (Tigard TMU, Table 18.660.7). The same main-street standard
        # as the two above, and silent everywhere else.
        "min_ground_story_ft",
        "setback_street_side_ft",
        # A side setback stated for the side line on an alley, the way the
        # street-side one is stated for the side line on a street: two codes
        # in the corpus distinguish that line (Portland and the county's copy
        # of its chapter, both by waiving it), and a zone silent about it is
        # a zone whose alley-side line takes the ordinary side setback.
        "setback_alley_side_ft",
        # The street setback on a line off a mapped corridor, the way the
        # alley-side one is stated for the side line on an alley: one code in
        # the corpus distinguishes that line (Portland's commercial zones,
        # Map 130-1), and a zone silent about it is a zone whose street lines
        # all take the front and street-side numbers.
        "setback_street_off_corridor_ft",
        # The street setback on a line facing no residential zone across the
        # street, the way the off-corridor one is stated for a line off the
        # map: one code distinguishes that line (Portland's CM2, CM3, CE and
        # CX, 33.130.215.B.1.b), and a zone silent about it keeps the
        # across-the-street number on every street line.
        "setback_street_across_nonresidential_ft",
        # The street side yard where the drive uses another street: one code
        # states it (Canby 16.16-16.20 D.1), and a zone silent about it keeps
        # its one street-side number whichever street the drive uses.
        "setback_street_side_no_drive_ft",
        # The setback on a street line that abuts a mapped scenic corridor:
        # one code in the corpus states it (Portland 33.480.040.B.2.a), and a
        # code silent about it has no scenic corridor setback.
        "setback_scenic_corridor_ft",
        # The right-of-way a lot gives up to reach a distance from the street's
        # centre line: one county's Middle Housing sections state it (Washington
        # County CDC 302-2.14 C(1) to 306), so silence is the ordinary case.
        "row_to_centerline_local_ft",
        "row_to_centerline_neighborhood_route_ft",
        "row_to_centerline_collector_ft",
        "row_to_centerline_neighborhood_collector_ft",
        "row_to_centerline_major_collector_ft",
        "row_to_centerline_arterial_ft",
        "row_to_centerline_minor_arterial_ft",
        "row_to_centerline_major_arterial_ft",
        "row_to_centerline_principal_arterial_ft",
        "row_to_centerline_named_ft",
        "row_to_centerline_named_width_ft",
        "row_to_centerline_other_ft",
        "row_to_centerline_every_street_width_ft",
        "row_to_centerline_every_street_width_by_class",
        "row_to_centerline_county_facility_width_ft",
        "row_to_centerline_every_street_widened_ft",
        "row_to_centerline_every_street_widened_curb_ft",
        "row_to_centerline_class_by",
        "row_to_centerline_stated_as_width",
        "row_to_centerline_by_designation",
        # The arterial special setback behind the dedication line: one code
        # states it (Wilsonville 4.177(.02)C.3, 55 ft from the centre line or
        # 25 ft behind the planned right-of-way). A code silent about it owes
        # only its zone yards behind the dedicated line. Added 2026-11-29 by
        # the rel15 pack: pws-gw (5cc5b314) declared the two fields required,
        # which counted every other zone in the corpus short of them.
        "arterial_setback_from_centerline_ft",
        "arterial_setback_from_row_ft",
        # Said only by a code that measures lot area before the road strip;
        # silence keeps the conservative reading (the strip off the lot).
        "min_lot_sqft_before_dedication",
        # Distances set by which way a lot line faces rather than by its
        # class. One code in the corpus writes them (Clackamas ZDO
        # 1005.02(L), in HDR, SHD and RCHDR), and a zone silent about them
        # is a zone whose lines owe only their class's setback.
        "setback_north_ft",
        "setback_east_west_ft",
        "setback_north_street_credit_ft",
        # Only a handful of codes regulate the pair rather than either yard,
        # and a zone that states one side yard is not an incomplete zone.
        "setback_side_total_ft",
        # One zone names two unequal side yards (Milwaukie R-MD, 19.301.5.A).
        "setback_side_larger_ft",
        # One city states a maximum side setback (Hillsboro SCR-MD, SCR-HD, SCR-DNC).
        "setback_side_max_ft",
        # One zone states a maximum corner side yard (Oregon City MUC-2).
        "setback_street_side_max_ft",
        "setback_front_max_ft",
        "setback_front_max_streets",
        "setback_front_max_facade_pct",
        "setback_front_max_measure",
        "setback_garage_entrance_ft",
        "min_building_separation_ft",
        "min_lot_width_ft",
        # One jurisdiction in the corpus states an average lot width beside the
        # width at the front lot line, and it does not state it everywhere:
        # West Linn prints the average row in eight of its nine residential
        # chapters and R-3 prints only the front-line row. So silence is the
        # ordinary case, a zone that states one width is not an incomplete
        # zone, and R-3 is the standing proof rather than an argument about
        # what some future code might do.
        "min_average_lot_width_ft",
        "min_frontage_ft",
        # Most Oregon codes state neither, and a zone that is silent about depth
        # is not an incomplete zone. Where one does state it, the gap ledger
        # still surfaces the omission through the clause ledger.
        "min_lot_depth_ft",
        "max_lot_depth_ratio",
        # A relief, not a standard: a code that states none relieves nothing.
        "lot_of_record_relief",
        "lot_of_record_floor_sqft",
        "lot_of_record_condition",
        "lot_of_record_relief_base_only",
        # One jurisdiction in the corpus caps building width, and only inside
        # a historic district. A zone that is silent about it is not an
        # incomplete zone.
        "max_building_width_ft",
        # A roof-element menu a flat roof meets only with add-ons (Tualatin).
        "roof_design_elements_min",
        # A roof form set by a style book not held (Villebois).
        "roof_style_book_unread",
        # The South End's porch distance (Oregon City 17.22.050.A) alone.
        "front_porch_within_ft",
        # Park Place's porch on every home (Oregon City 17.21.050.A) alone.
        "front_porch_min_sqft",
        # Sandy's covered porch beside a transit street (17.82.20 C) alone.
        "front_porch_min_depth_ft",
        "front_porch_streets",
        # Gresham's full-height townhouse offset (4.1252 S9, 4.1152 S10,
        # 7.0512 S10), stated in three design districts and nowhere else.
        "townhouse_offset_every_units",
        # A code whose "street" takes in an alley (Milwaukie 19.201; Happy
        # Valley, Wood Village, King City, Steph 2026-11-30) alone.
        "alley_read_as_street",
        # Canby's access rules (16.10.070(B)(4) and (B)(9)(g)), clack-gaps-1204.
        "vehicle_access_to_entrance_max_ft",
        "alley_driveway_intersection_min_ft",
        # Wilsonville's approved-plan townhouse density (4.140(.10)E), clack-gaps-1204.
        "townhouse_density_plan_unread",
        # Troutdale's single-house setbacks, a second screen only (8.120.B.1.a.ii).
        "setback_front_doubt_ft",
        "setback_rear_doubt_ft",
        "min_frontage_doubt_ft",
        # Wilsonville's front-yard averaging (4.182), a flag only.
        "front_yard_averaging",
        # Wilsonville's split-plat open space (4.113) and two-acre planned
        # development (4.140(.05)A), FOLLOWUPS 260.
        "open_space_set_aside_overridden",
        "planned_development_required",
        # Design-district rules on the building itself (FOLLOWUPS 109 chunk
        # 3): a handful of districts state them and most zones state none.
        "max_mass_footprint_sqft",
        "min_roof_pitch_in_12",
        "flat_roof_cornice_min_in",
        "flat_roof_parapet_required",
        "flat_roof_outdoor_use_max_stories",
        "land_division_parent_standards",
        "max_far",
        # A floor on the amount of building: Canby's Downtown Overlay alone.
        "min_far",
        # Estacada D alone writes its density into the use (FOLLOWUPS 203).
        "min_density_conditions_use",
        # Gresham 4.1121's named streets alone (FOLLOWUPS 203).
        "ground_floor_commercial_min_pct",
        "max_coverage_pct",
        "max_impervious_pct",
        "coverage_curve",
        "max_units",
        "min_density_trigger_lot_sqft",
        "min_units_at_trigger",
        "min_density_du_per_acre",
        # Most Oregon codes cap density in the multi-family zones only, and a
        # zone that states no ceiling is not an incomplete zone.
        "max_density_du_per_acre",
        # A ceiling on parking, which most Oregon codes do not state at all --
        # Portland states one in thirteen zones and no other jurisdiction in
        # the corpus states one anywhere. Unlike the minimum beside it, which
        # every code answers even when the answer is zero, silence here is the
        # ordinary case and is not an incomplete zone.
        "parking_max_per_unit",
        # Stall and aisle geometry. Every code in the corpus states a stall
        # size somewhere, but not in the zone's own table -- it is a citywide
        # sentence in the parking chapter, so it belongs to `defaults` and a
        # zone that does not repeat it is not an incomplete zone. The aisle
        # figures are rarer still: a code can state a stall and leave the
        # aisle to a figure or a public-works standard.
        "parking_stall_width_ft",
        "parking_stall_depth_ft",
        "parking_aisle_one_way_ft",
        "parking_aisle_two_way_ft",
        # The parallel row (2026-12-13): read in a place only where its
        # parallel court is drawn; a zone that does not repeat it is not
        # an incomplete zone (the court is held out of GREEN instead).
        "parking_parallel_stall_length_ft",
        "parking_parallel_stall_width_ft",
        "parking_parallel_aisle_two_way_ft",
        # Driveway, approach and parking placement. Same argument one step
        # further out: these are sentences in an access or parking chapter
        # that name a housing type, not rows of a zone table, so a zone that
        # does not repeat them is not an incomplete zone. They are also the
        # newest family here, and listing them as required would put every
        # zone in nineteen jurisdictions into the gap ledger overnight for a
        # question no reader has been asked yet.
        "driveway_approach_min_width_ft",
        "driveway_approach_max_width_ft",
        "driveway_min_width_one_way_ft",
        "driveway_min_width_two_way_ft",
        # A ruling, not a row of a table: stated only where one was given.
        "driveway_one_lane_ft",
        "driveway_lane_narrow_ft",
        "driveway_walkway_ft",
        "driveway_max_frontage_pct",
        # A requirement one city states (Oregon City 16.12.035.F); a zone or
        # city that prints none is not thereby incomplete.
        "driveway_units_per_approach",
        "parking_maneuvering_max_width_ft",
        "parking_area_max_frontage_pct",
        "parking_area_max_width_ft",
        "parking_area_frontage_any_street",
        "parking_area_frontage_front_yard",
        # A handful of mixed-use and downtown codes ask a building share of
        # the street frontage; most zones ask none.
        "building_frontage_min_pct",
        "building_frontage_min_pct_least",
        "building_frontage_min_pct_by_street_type",
        "building_frontage_other_pct",
        "building_frontage_through_one",
        "building_frontage_less_drive",
        "building_frontage_plaza_pct",
        "building_frontage_basis",
        "building_frontage_corner",
        "building_frontage_band_ft",
        "parking_front_yard_max_pct",
        "parking_side_street_yard_max_pct",
        "driveway_street_setback_barred",
        "parking_front_prohibited",
        "parking_behind_building_lines",
        "parking_behind_building_lines_street",
        "parking_drive_clear_ft",
        "parking_front_share_allowed",
        "parking_alley_access_required",
        "parking_alley_backout_ft",
        "parking_side_prohibited",
        "parking_required_yard_prohibited",
        # Absent is the court allowed on the code's other terms: a plan
        # district's PUD-only court is a sentence a code prints, not a row
        # every zone owes (flats/score/court_ban.py).
        "parking_court_prohibited",
        # Washington County's 408-2.1 C on a parking lot (Steph 2026-12-05).
        "parking_lot_street_required",
        "parking_rear_yard_max_pct",
        "min_frontage_one_street",
        "min_frontage_line",
        "min_frontage_street_end",
        "parking_covered_required",
        "solar_shade_limit",
        "alley_improved_required",
        "corner_access_street",
        "front_lot_line_corner",
        # Same argument as the corner line above it: a definition, not a row
        # of a zone table. Unread is screened as the worst reading
        # (`flats.geom.corner.THROUGH_WORST`), never as a gap.
        "front_lot_line_through",
        # A definition too: unread is the line opposite the front.
        "rear_lot_line_corner",
        "parking_street_setback_ft",
        "parking_street_setback_front_only",
        "parking_building_buffer_ft",
        "parking_lot_line_buffer_ft",
        "parking_lot_line_buffer_doubt_ft",
        "parking_lot_line_buffer_binds",
        "parking_lot_line_buffer_lane",
        "parking_assigned_stalls_exempt",
        "parking_side_yard_allowed",
        "parking_side_yard_stated",
        "parking_island_sqft_per_space",
        "parking_row_end_island_ft",
        "driveway_max_grade_pct",
        "driveway_avg_grade_pct",
        "driveway_end_grade_pct",
        "driveway_end_run_ft",
        "open_space_min_pct",
        "open_space_min_sqft",
        # Stated only where a code stacks the share on the area (Beaverton
        # S8); silence means the two are separate floors.
        "open_space_pct_in_addition",
        # The shape beside the amount. Stated only where the amount is, and
        # only by the codes that state one (Portland's single-dwelling table,
        # Milwaukie's private open space); a zone silent on it is silent.
        "open_space_min_dimension_ft",
        "private_open_space_min_dimension_ft",
        "min_landscaped_pct",
        "orientation_constraint",
        # Silence is not incomplete: an unread entrance standard holds a
        # turned fit out of GREEN in the screen (ENTRANCE-TURNED) rather
        # than counting the zone short of a required field.
        "entrance_faces_street",
        # Absent, the fit reads nought -- the door face parallel to a street
        # line, the conservative reading of a code that prints no angle
        # (flats.score.paper.door_limit; rel4 move-read finding 2).
        "entrance_angle_max_deg",
        # The review path, not a dimension (Steph 2026-10-14, FOLLOWUPS 79).
        # A zone silent on it has a review on measurable standards, or none,
        # and is not incomplete.
        "review_discretion",
        "type_i_max_buildable_sqft",
        "type_i_density_escape_du_per_acre",
        "type_i_standard_plat_required",
        # A statute's reach, stated once on the state layer (Steph
        # 2026-10-15), not a dimension a zone owes.
        "clear_objective_housing",
        # Not a standard the building is held to: the ceiling the state's
        # parity rule clips the quadplex minimum to (OAR 660-046-0220(2)(a)(B),
        # 2027). Unread, nothing is clipped and the city's own figure stands.
        "detached_min_lot_sqft",
    }
)

#: Required before a zone can reach `verified`.
REQUIRED_FIELDS: frozenset[str] = frozenset(FIELDS) - OPTIONAL_FIELDS


def field(name: str) -> FieldDef:
    """Look up a field definition, failing loudly on an unknown name.

    Explicit failure over silent default: an unrecognised key in a rule file is
    a typo or an un-registered standard, and either way must not be ignored.
    """
    try:
        return FIELDS[name]
    except KeyError:
        raise KeyError(
            f"unknown rule field {name!r} — register it in flats/rules/fields.py "
            f"before using it in a jurisdiction file"
        ) from None
