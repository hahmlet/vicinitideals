"""
Quadfit — shared plumbing for the quadplex-buildability pipeline.

Standalone statistical analysis: for every Multnomah County tax lot whose zone
allows a quadplex by-right (HB 2001 / OAR 660-046), test whether candidate
footprint rectangles fit inside the lot's setback envelope. No app imports, no
DB — file-based stages under data/quadfit/. See README.md for the stage graph.

This module holds paths, CRS constants, config schemas/loaders, and Parquet+WKB
IO helpers shared by the s* stage scripts. Config-only consumers (tests, the
rules compiler) must be able to import it without the `gis` extra installed, so
shapely/pyproj/pyarrow imports are deferred into the functions that need them.
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

TOOL_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOL_DIR.parents[1]
CONFIG_DIR = TOOL_DIR / "config"
if str(REPO_ROOT) not in sys.path:  # the pipeline runs these as scripts
    sys.path.insert(0, str(REPO_ROOT))

#: How tall the thing we are trying to place is. Lives in the FLATS field
#: registry, which documents it as the tallest design in the catalog rather
#: than an average, and guards it with `flats/tests/test_height_ratio.py`.
#: Imported instead of copied because a step-back setback is DERIVED from it,
#: and the whole point of deriving is that the number moves when the product
#: does. `flats.rules.fields` imports nothing but dataclasses and typing, so
#: this costs the rules compiler nothing and needs no extra installed.
from flats.rules.fields import DESIGN_HEIGHT_FT  # noqa: E402

GIS_CACHE_DIR = REPO_ROOT / "data" / "gis_cache" / "oregon"
#: Every stage reads and writes under here. ``QUADFIT_DATA_DIR`` points a run at
#: another tree -- one per county-map snapshot, staged by
#: ``scripts/flats_stage_quadfit_raw.py`` -- so a re-measurement from a newer
#: copy of the county never overwrites the stage files the live run was read
#: from. Unset, the tree is the one it has always been.
DATA_DIR = Path(os.environ["QUADFIT_DATA_DIR"]).resolve() if os.environ.get("QUADFIT_DATA_DIR") else REPO_ROOT / "data" / "quadfit"

# RLIS native CRS: NAD83(HARN) / Oregon North, international feet. All pipeline
# geometry works in this CRS so setbacks/footprints are in feet with no
# reprojection of the 400K+ taxlot polygons. Only WGS84 zoning layers from
# cache_layers.py get reprojected on load.
CRS_WORKING = "EPSG:2913"
CRS_WGS84 = "EPSG:4326"


# ---------------------------------------------------------------------------
# Config schemas
# ---------------------------------------------------------------------------

Confidence = Literal["verified", "needs_verification"]

OrientationConstraint = Literal["none", "entrance_only", "axis_required"]


class StepBack(BaseModel):
    """A yard that grows with the building, because the roof is capped at the line.

    Gresham 7.0420(G)(1): "The maximum roof height at the rear setback line is
    21 feet and increases at a rate of one foot in height for every one foot of
    distance further from the rear property line." Milwaukie prints the same
    rule as geometry rather than as a rate -- Table 19.302.4 allows 25 ft at the
    minimum side yard and slopes the plane up at 45 degrees -- and MMC 19.200
    fixes where the plane starts: "horizontally offset from the side lot line by
    the required side yard depth", not at the lot line, which is the difference
    between 11 ft and 6.

    Both spellings are kept because both are what a reader finds on the page.
    `rise_per_ft` is computed from `slope_degrees` when only the angle is
    printed, so no rule file ever types a figure the code does not state.

    The setback this produces is DERIVED from the pod's height, and that is the
    reason this is a model and not five edited numbers: rules.yaml keeps the
    figure the district table prints, the envelope gets the figure a 26 ft
    building actually owes, and if the product ever gets taller every one of
    these moves on its own.
    """

    #: Roof height allowed AT the setback line the district prints.
    height_ft: float
    #: Feet of height bought per foot of additional setback. 1.0 is a 45-degree
    #: plane; a 1:2 plane and a 1:1 plane are different rules and both are
    #: written, so this is stated rather than assumed.
    rise_per_ft: float | None = None
    #: The angle, where the code prints one instead of a rate.
    slope_degrees: float | None = None
    cite: str = ""

    @model_validator(mode="after")
    def _validate(self) -> StepBack:
        if (self.rise_per_ft is None) == (self.slope_degrees is None):
            raise ValueError("step-back needs exactly one of rise_per_ft, slope_degrees")
        if self.rise_per_ft is not None and self.rise_per_ft <= 0:
            raise ValueError("step-back rise_per_ft must be positive")
        if self.slope_degrees is not None and not 0 < self.slope_degrees < 90:
            raise ValueError("step-back slope_degrees must be between 0 and 90")
        return self

    @property
    def rise(self) -> float:
        """Feet of height per foot of distance, however the code spelled it."""
        if self.rise_per_ft is not None:
            return self.rise_per_ft
        return math.tan(math.radians(float(self.slope_degrees)))

    def extra_ft(self, height_ft: float = DESIGN_HEIGHT_FT) -> float:
        """Feet of setback a building of this height owes beyond the printed one."""
        over = height_ft - self.height_ft
        return 0.0 if over <= 0 else over / self.rise


class ZoneRule(BaseModel):
    zone: str
    quadplex_allowed: bool
    setback_front_ft: float | None = None
    setback_side_ft: float | None = None
    setback_rear_ft: float | None = None
    # Corner-lot street-side setback when it exceeds the interior side setback
    # (e.g. Gresham MDR 20 ft vs 10 ft interior). Applied to ALL street edges of
    # tier-B lots via max(front, street_side) — conservative, since the true
    # front edge legally takes only the front setback.
    setback_street_side_ft: float | None = None
    #: Setback from a lot line abutting an ALLEY, where the code states one
    #: of its own. Unset, the alley line takes the rear setback: an alley
    #: edge is a rear lot line (Gresham 3.0100, Oregon City 17.04.1000,
    #: Wilsonville 4.113 measure it so) and s5 sets it back as one. Portland
    #: states zero, and states it twice -- 33.110.220.D.9 "No side, rear, or
    #: garage entrance setback is required from a lot line abutting an alley"
    #: for the single-dwelling zones, 33.120.220.B.3.g "No side or rear
    #: building setback is required from a lot line abutting an alley" and
    #: 33.120.220.E.1.b for the garage entrance in the multi-dwelling zones.
    #: The commercial chapter (33.130) has no such sentence, so CM/CE/CX lots
    #: keep the rear setback on their alley. The county's Portland-administered
    #: pockets run the same 33.110 and carry the same zero; no county lot has
    #: an alley edge, so there it is a matter of record.
    #:
    #: Gresham states a NUMBER, not a waiver: every residential setback table
    #: prints a "Rear No Alley" column beside a "Rear With Alley" one, and on
    #: the quadplex row the alley column reads 8 ft where the plain rear is
    #: 15 (LDR-5, LDR-7, TLDR, TR -- Table 4.0131; LDR-SW, and VLDR-SW from
    #: 20 -- Table 4.1508), 8 where it is 10 (LDR-PV, MDR-PV -- Table 4.1415B),
    #: 5 where it is 15 (HDR-PV) and 6 where it is 10 (DRL-1, DRL-2 -- Table
    #: 4.1130). The corridor and MDR-12/MDR-24/OFR tables print the alley
    #: relief on the TOWNHOUSE row only (Table 4.0430 note 1.c; the quadplex
    #: row of 4.0131 reads "NA"), which is the unit-lot plat and not the one
    #: drawn here, so CMF/CMU/SC/SC-RJ/MDR-12/MDR-24/OFR keep the plain rear.
    #:
    #: Read through `effective_setback_alley_ft`, which is what s5 cuts the
    #: envelope to along a class-``A`` edge and what s6s is told the alley
    #: strip is. A stated value takes the rear roof plane on top of it where
    #: the zone has one: Gresham 7.0420(G)(1) puts the 21 ft roof "at the rear
    #: setback line", and with an alley that line is the alley column's, so a
    #: 26 ft pod in LDR-5 stands 8 + 5 = 13 ft from the alley and 15 + 5 = 20
    #: from a rear lot line with no alley. Portland's zones state no plane, so
    #: its zero stays zero.
    setback_alley_ft: float | None = None
    # Rear/side roof-height planes. See StepBack: the printed setback above
    # stays what the district table prints, and the ENVELOPE uses the effective
    # figure these produce for a DESIGN_HEIGHT_FT building. Every one of them
    # pushes the building further from the line, so leaving them out is the
    # direction that manufactures a green.
    #: Units per acre a residential site must reach, not a ceiling. Four units
    #: clear it on an ordinary lot and stop clearing it on a large one, so this
    #: is the one standard in the corpus where a lot can be too BIG.
    #:
    #: Not preempted. OAR 660-046-0220(2)(b) forbids a Large City applying a
    #: density MAXIMUM to a quadplex and says nothing about a floor, and Oregon
    #: City states the point twice: Table 17.08.050 note B.2 counts all four
    #: units toward it, and 17.65.070.D.4 says the minimum "may not be reduced".
    #:
    #: Every city that states one divides by NET developable area -- gross area
    #: less rights-of-way, floodplain, steep slopes and resource land -- and
    #: nothing here surveys that. The lot's own area is an upper bound on the
    #: net, so a lot that clears the floor on gross area clears it outright,
    #: and a lot that fails on gross area MIGHT still pass. That asymmetry is
    #: why s7 sends the failures to review rather than red.
    min_density_du_per_acre: float | None = None
    step_back_rear: StepBack | None = None
    step_back_side: StepBack | None = None
    # Minimum lot area for a quadplex where the code sets one (e.g. Portland
    # Table 110-7). Lots below this drop in the s3 funnel.
    min_lot_sqft: float | None = None
    #: Minimum STREET FRONTAGE where the code states one -- the run of
    #: boundary that touches a street, which is the line s4's `frontage_ft`
    #: measures. Gresham's CMF asks 100 ft of it; West Linn heads its row
    #: "Minimum lot width AT FRONT LOT LINE", which is the same edge under
    #: another name. Compared against `frontage_ft` in s7 and nothing else.
    #:
    #: Until 2026-09-11 this column also carried Oregon City's and Tualatin's
    #: lot WIDTH, flagged by a jurisdiction-level `frontage_is_lot_width`
    #: because there was nowhere else to put a number the code measures across
    #: the middle of the lot. That number now has its own column below, the
    #: flag is gone, and this one means one thing everywhere.
    min_frontage_ft: float | None = None
    #: The code's own street-frontage row for a lot on a cul-de-sac bulb,
    #: where it prints one beside the interior row: Happy Valley's district
    #: tables ("Lots fronting on cul-de-sac" 35 against "All other lots" 50
    #: in R-5 to R-10, 50 to 70 against 60 to 100 in R-15 to R-40) and
    #: Wilsonville's PDR-3, PDR-4 and RN (24 "when the lot fronts a
    #: cul-de-sac"). Applied by s7 in place of `min_frontage_ft` ONLY where
    #: s4 measured the bulb -- `fronts_cul_de_sac`: the front lot line's
    #: chords on a circle of a turnaround's radius, turning toward the street,
    #: with a street centreline ending inside it. Never where the fact is
    #: unknown: the row is looser, so a lot not proven on a bulb keeps the
    #: interior number, and the reading can only loosen. Until 2026-09-15 the
    #: row was read and not carried, and a bulb lot reading under the interior
    #: number was a false red this file produced on purpose.
    min_frontage_cul_de_sac_ft: float | None = None
    #: Minimum LOT WIDTH where the code states one, measured the way this
    #: city's glossary says to (`JurisdictionRules.lot_width_measure`) and
    #: compared against s4's `lot_width_ft`. Sixty-seven zones in eleven
    #: cities state one; until this column existed only Oregon City's and
    #: Tualatin's were applied, and those through the frontage column above.
    #:
    #: Not the same line as the frontage, and the difference is the whole
    #: reason for two columns: a cul-de-sac wedge is 30 ft at the street and
    #: 70 across the middle, a flag lot is 15 at the street and 60 behind the
    #: pole, and a lot with generous frontage can be pinched behind it. The
    #: measurement rules both ways. Where the shape declines to be measured
    #: the lot is held for review, on the same terms as `min_lot_depth_ft`.
    #:
    #: Banded in Milwaukie's R-MD through `lot_size_bands`, where the width a
    #: lot owes depends on its area; read it with `banded("min_lot_width_ft",
    #: area)`. Corner-lot variants (Gresham asks 40 on a corner where it asks
    #: 35 inside the block) are not carried, on the same convention as every
    #: other corner-lot row in this file: the interior figure is the base and
    #: the corner one is a site fact this file has no slot for.
    min_lot_width_ft: float | None = None
    #: The code's own lot-WIDTH row for a lot on a cul-de-sac bulb, where it
    #: prints one beside the interior row. Tualatin's Table 40.220 (RL) says
    #: of the quadplex row's 50 ft: "May be reduced to 30 feet if on a
    #: cul-de-sac." The same shape as `min_frontage_cul_de_sac_ft` on the
    #: row above it, and the same discipline: applied by s7 in place of
    #: `min_lot_width_ft` ONLY where s4 measured the bulb (`fronts_cul_de_sac`),
    #: never where the fact is unknown, because the row is looser and a lot
    #: not proven on a bulb keeps the interior number. It is a WIDTH, so it
    #: is compared against `lot_width_ft` and not the street edge; a bulb lot
    #: whose width the shape declined to measure is held for review on the
    #: bulb row exactly as it was on the interior one. Until 2026-09-15 the
    #: row was read into the FLATS corpus and refused there in a comment.
    min_lot_width_cul_de_sac_ft: float | None = None
    #: Front lot line to rear lot line, where a code states a floor on it.
    #: Thirty-five zones in eight cities state one and until this column
    #: existed not one of them was ever applied: the standard was encoded in
    #: the FLATS corpus, cited, mirrored by `audit_zone_mirror`, and silently
    #: skipped, because there was nowhere here to put it and no measurement to
    #: put against it. `s4` now takes the depth each city's own glossary
    #: defines (`lot_depth_measure`), so both halves exist.
    #:
    #: It is NOT said again by area or frontage. A lot can hold the square
    #: footage and still be too shallow to fit the pod between its front and
    #: rear setbacks, and `area / frontage_ft` cannot stand in for it because
    #: `frontage_ft` is the SUM of every street-facing edge -- a corner lot
    #: carries two of them and one Milwaukie parcel carried seven.
    #:
    #: Purely additive: a depth floor can only take a lot off the board, never
    #: rescue one, so this cannot manufacture a green. Where the city lets the
    #: applicant choose the front lot line, the depth s4 stored is the most
    #: generous orientation available -- Gresham 3.0100 says the front "is
    #: determined by the orientation necessary to achieve minimum required lot
    #: depth" -- so a lot that fails here fails facing every street it touches.
    min_lot_depth_ft: float | None = None
    max_coverage_pct: float | None = None  # building coverage cap, % of lot area
    # Piecewise coverage formula rows [lot_area_break_sqft, base_sqft,
    # marginal_pct_over_break] — e.g. Portland Table 110-5. Overrides
    # max_coverage_pct when present.
    coverage_curve: list[list[float]] | None = None
    #: Standards a code states per LOT SIZE rather than per zone. Wilsonville
    #: writes its whole residential setback table twice -- 4.113(.14)A "for
    #: lots exceeding 10,000 square feet" and 4.113(.14)B "for lots not
    #: exceeding" it -- and Milwaukie's R-MD is one zone in four columns of
    #: lot area. Neither number is "the zone's setback", and carrying one of
    #: them alone applies it to the lots it was not written for.
    #:
    #: Maps a scalar field on this rule to ascending [at_least_sqft, value]
    #: rows. The last row whose threshold the lot reaches wins; below the
    #: first row the field's own scalar applies. Unlike `corner_lot` or
    #: `abuts_alley` this can actually be honoured: it is arithmetic on a lot
    #: we have already measured, not a site fact nobody has surveyed.
    #:
    #: A code's exclusive "more than 10,000" is entered as `at_least: 10000`
    #: on purpose, so a lot of exactly 10,000 sq ft takes the LARGER-lot
    #: column. That is the conservative side in every band encoded so far --
    #: Wilsonville's big-lot setbacks are bigger and its big-lot coverage is
    #: smaller. Where a future band runs the other way the row has to be
    #: written as the next whole foot instead, and the comment must say so.
    lot_size_bands: dict[str, list[list[float]]] = Field(default_factory=dict)
    accessory_allowance_sqft: float = 0  # reserved coverage for garage/shed assumption
    # Per-zone override of the jurisdiction orientation_constraint (e.g.
    # Gresham design districts force the long axis parallel to the street).
    orientation_constraint: OrientationConstraint | None = None
    source: str = ""
    source_url: str = ""
    confidence: Confidence = "needs_verification"
    notes: str = ""
    #: The id of the adopted amendment (the corpus zone's ``amended:`` entry)
    #: whose text this row mirrors, when it is not the codified block.
    #: Gladstone R7.2/R10/C1 on Ord. 1545 (``ord1545``, in force 2026-08-13);
    #: Portland CI1 on RICAP 11 was the first, until the 11/1/26 Title 33
    #: reprint codified it (FOLLOWUPS 165). The
    #: pipeline does not read it; ``audit_zone_mirror`` compares the row against
    #: that amendment's block instead of the codified one, and fails loudly if
    #: the corpus zone carries no amendment by that id.
    corpus_amendment: str | None = None

    @model_validator(mode="after")
    def _validate(self) -> ZoneRule:
        if self.quadplex_allowed:
            missing = [
                n
                for n in ("setback_front_ft", "setback_side_ft", "setback_rear_ft")
                if getattr(self, n) is None
            ]
            if missing:
                raise ValueError(
                    f"zone {self.zone}: quadplex_allowed=true requires {missing}"
                )
        if self.coverage_curve:
            breaks = [row[0] for row in self.coverage_curve]
            if any(len(row) != 3 for row in self.coverage_curve):
                raise ValueError(f"zone {self.zone}: coverage_curve rows need 3 values")
            if breaks != sorted(breaks):
                raise ValueError(f"zone {self.zone}: coverage_curve breaks must ascend")
        if self.min_frontage_cul_de_sac_ft is not None and (
            self.min_frontage_ft is None
            or self.min_frontage_cul_de_sac_ft > self.min_frontage_ft
        ):
            # The bulb row stands beside an interior row and under it. A
            # tighter bulb row would make every bulb the measurement misses
            # an amnesty, which is the direction the fact cannot be trusted in.
            raise ValueError(
                f"zone {self.zone}: min_frontage_cul_de_sac_ft needs a "
                "min_frontage_ft at or above it"
            )
        if self.min_lot_width_cul_de_sac_ft is not None and (
            self.min_lot_width_ft is None
            or self.min_lot_width_cul_de_sac_ft > self.min_lot_width_ft
        ):
            # Same lock on the width row: a bulb row with no interior row
            # beside it has nothing to be looser than, and one above it would
            # make every bulb the measurement misses an amnesty.
            raise ValueError(
                f"zone {self.zone}: min_lot_width_cul_de_sac_ft needs a "
                "min_lot_width_ft at or above it"
            )
        for name, rows in self.lot_size_bands.items():
            if not hasattr(self, name):
                raise ValueError(f"zone {self.zone}: lot_size_bands has no field {name}")
            if any(len(row) != 2 for row in rows):
                raise ValueError(
                    f"zone {self.zone}: lot_size_bands[{name}] rows need 2 values"
                )
            breaks = [row[0] for row in rows]
            if breaks != sorted(breaks):
                raise ValueError(
                    f"zone {self.zone}: lot_size_bands[{name}] breaks must ascend"
                )
        return self

    def density_floor_lot_sqft(
        self, units: int = 4, lot_area_sqft: float | None = None
    ) -> float | None:
        """Largest lot `units` homes can satisfy the density floor on.

        None when the zone states no floor -- which Gresham's MDR-24 states
        only above 10,999 sq ft, so the rate itself comes through the band.

        Compared against the lot's GROSS area by the caller, which is the
        conservative direction: the code divides by a smaller number, so a lot
        this says is too big may not be.
        """
        rate = self.banded("min_density_du_per_acre", lot_area_sqft)
        if not rate:
            return None
        return units / float(rate) * 43_560.0

    def banded(self, name: str, lot_area_sqft: float | None = None) -> float | None:
        """`name` as it applies to a lot of this size.

        Falls back to the plain scalar when the zone states no band or the
        caller has no area to hand, so every existing call site keeps its
        current answer until it passes one.
        """
        value = getattr(self, name, None)
        rows = self.lot_size_bands.get(name)
        if not rows or lot_area_sqft is None:
            return value
        for at_least, banded in rows:
            if lot_area_sqft >= at_least:
                value = banded
        return value

    def effective_setback_front_ft(
        self, lot_area_sqft: float | None = None
    ) -> float | None:
        """The front setback this lot owes. Banded in every Wilsonville zone."""
        return self.banded("setback_front_ft", lot_area_sqft)

    def effective_setback_rear_ft(
        self, height_ft: float = DESIGN_HEIGHT_FT, lot_area_sqft: float | None = None
    ) -> float | None:
        """The rear setback a building of this height actually stands at."""
        base = self.banded("setback_rear_ft", lot_area_sqft)
        if base is None or self.step_back_rear is None:
            return base
        return base + self.step_back_rear.extra_ft(height_ft)

    def effective_setback_side_ft(
        self, height_ft: float = DESIGN_HEIGHT_FT, lot_area_sqft: float | None = None
    ) -> float | None:
        """The side setback a building of this height actually stands at."""
        base = self.banded("setback_side_ft", lot_area_sqft)
        if base is None or self.step_back_side is None:
            return base
        return base + self.step_back_side.extra_ft(height_ft)

    def effective_setback_alley_ft(
        self, height_ft: float = DESIGN_HEIGHT_FT, lot_area_sqft: float | None = None
    ) -> float | None:
        """The setback from a lot line abutting an alley: the code's own where
        it states one (`setback_alley_ft`), with the rear roof plane on top of
        it where the zone has one, else the rear a building of this height
        stands at, because an alley edge is a rear lot line."""
        own = self.banded("setback_alley_ft", lot_area_sqft)
        if own is None:
            return self.effective_setback_rear_ft(height_ft, lot_area_sqft)
        if self.step_back_rear is None:
            return own
        return own + self.step_back_rear.extra_ft(height_ft)

    def coverage_cap_sqft(self, lot_area_sqft: float) -> float | None:
        """Max combined building coverage for a lot, or None if uncapped."""
        if self.coverage_curve:
            cap: float | None = None
            for brk, base, marginal in self.coverage_curve:
                if lot_area_sqft >= brk:
                    cap = base + marginal / 100.0 * (lot_area_sqft - brk)
            return cap
        pct = self.banded("max_coverage_pct", lot_area_sqft)
        if pct is not None:
            return pct / 100.0 * lot_area_sqft
        return None


class JurisdictionRules(BaseModel):
    eligible: bool
    reason: str = ""
    # Literal values of the RLIS JURIS_CITY field that map to this jurisdiction.
    juris_city_codes: list[str] = Field(default_factory=list)
    # RLIS COUNTY codes (M=Multnomah, C=Clackamas) this block applies to. Empty
    # = any county (incorporated city names are unique). Set it to disambiguate
    # the unincorporated blocks that share a blank JURIS_CITY across counties.
    county_codes: list[str] = Field(default_factory=list)
    # Slug of the cached zoning layer (data/gis_cache/oregon/<slug>.geojson).
    zoning_layer: str | None = None
    zone_field: str | None = None
    zone_aliases: dict[str, str] = Field(default_factory=dict)
    # Portland writes overlay letters into the zone code (R5a, R2.5h...):
    # strip trailing lowercase letters before rule lookup.
    strip_lowercase_suffix: bool = False
    require_inside_ugb: bool = False
    # Middle-housing orientation rules bind the entrance/facade, not the long
    # axis, everywhere verified so far; axis_required restricts fit testing to
    # width-facing placements only.
    orientation_constraint: OrientationConstraint = "entrance_only"
    #: How this city's code says to measure a lot's WIDTH, when it says. Six
    #: forms across eleven cities -- `side_midpoints` (Oregon City, Happy
    #: Valley, Portland, West Linn's average row), `midway_front_rear`
    #: (Troutdale, Fairview, Wood Village, unincorporated Multnomah),
    #: `center_parallel` (Tualatin), `building_line` (Milwaukie, Gresham),
    #: `mean_width` (Wilsonville) and `setback_rectangle` (Portland's
    #: single-dwelling zones, which state no width yet). `lotdims.py` carries
    #: the definitions, the citations and the refusals.
    #:
    #: s4 takes the measurement on every tier A/B lot in the city; s7 compares
    #: it against each zone's `min_lot_width_ft`. A lot the shape declines --
    #: tier C/D, a body detached from its frontage, a Tualatin corner lot --
    #: is held for REVIEW where its zone states a width, because a standard
    #: nobody could apply is not a standard the lot passed. That is the same
    #: bargain the depth strikes, and until 2026-09-11 it was NOT the bargain
    #: the width struck: an unmeasured Oregon City lot fell back to its street
    #: frontage as a proxy, passing on it if it cleared the number. The proxy
    #: is retired; what it was holding up is counted in the commit that
    #: retired it.
    lot_width_measure: str | None = None

    #: Further width measures, for a city whose tables print a SECOND width
    #: row taken on another line (FOLLOWUPS 234): West Linn's "at front lot
    #: line" (`front_line`) beside the average its own column carries,
    #: Wilsonville's 4.001 mean (`mean_width`) beside the building line. s4
    #: takes each facing the same front into `lot_widths_json`; s7 does not
    #: judge them (FLATS's screen does, on the row each one answers).
    extra_width_measures: list[str] = []

    #: How this city's code says to measure a lot's DEPTH, when it says. Ten
    #: of the thirteen cities that state a width or a depth define this, in
    #: three distinct forms -- `midpoints` (front lot line's midpoint to the
    #: rear lot line's), `average` (the mean distance across the frontage) and
    #: `mid_width` (one line up the middle). `lotdims.py` carries the
    #: definitions and the refusals. Compared against `min_lot_depth_ft`.
    lot_depth_measure: str | None = None

    #: Which street-facing edge is the FRONT lot line, where a lot faces more
    #: than one. This is a separate axis from the two measures above and the
    #: cities answer it separately: `narrowest` is the shortest street-facing
    #: run, `applicant_choice` is every candidate with the lot conforming if
    #: any one of them satisfies the standards.
    #:
    #: It is not a detail. Every measurement above is taken from the front lot
    #: line, so on a corner lot the choice of front is the difference between
    #: a depth of 40 ft and a depth of 100 ft on the same parcel. Gresham
    #: 3.0100 is explicit that it works the way `applicant_choice` does --
    #: "the front lot line is determined by the orientation necessary to
    #: achieve minimum required lot depth" -- and Milwaukie, Happy Valley and
    #: Troutdale hand the same choice to the applicant in their own words.
    #: Under `applicant_choice` the width and the depth must be satisfied by
    #: ONE front, which is why s4 takes both in a single call with the zone's
    #: standards to hand rather than the best of each separately.
    #:
    #: `every` (holds-lotdims, 2026-12-05) is for a city whose corner lot has
    #: no one front (Sherwood's "as many front lines as there are street
    #: frontages", Tualatin's corner width taken to "a side lot line"): s4
    #: measures facing each street into `every_width` / `every_depth` bounds,
    #: and FLATS decides only where every reading agrees.
    #:
    #: Left unset the measurement is taken only where the answer cannot matter,
    #: which is a lot with one street-facing direction. A city that does not
    #: say must not be given a rule.
    front_lot_line_rule: str | None = None

    #: Whether a lot line along an ALLEY is a street lot line in this city.
    #:
    #: RLIS's streets file carries alleys (TYPE 1600, named alleys added by
    #: Metro in 2025) beside every other public way, and until 2026-09-11 s4
    #: classified against the whole file, so a lot with an alley behind it
    #: had that line marked ``F``: the alley's length went into the street
    #: frontage sum, the alley took the front (or street-side) setback, and
    #: on a corner lot the rear lot line vanished -- 8,505 lots lost their
    #: depth to it the day the front rule went live.
    #:
    #: Eleven of the thirteen cities that define the term say the opposite,
    #: in their own words: Portland 33.910 ("Street lot line does not include
    #: lot lines that abut an alley"), Gresham 3.0100 and Oregon City 17.04
    #: ("a lot line abutting an alley is a rear lot line"), Wood Village
    #: 720.030, Milwaukie 19.300 ("abut a public street other than an alley"),
    #: Happy Valley 16.12, Gladstone 17.06, West Linn 02, Wilsonville 4,
    #: Troutdale 1.020 and Multnomah County 39.2000 (an alley is a "service"
    #: way to "the back or side of properties otherwise abutting on a
    #: street"), and Tualatin 31 ("abutting two intersecting streets other
    #: than an alley"). That is the default, ``False``: s4 classes the line
    #: ``A``, it is neither front nor frontage, s5 sets it back as a rear
    #: lot line, and the site plan faces the street. (Portland 33.266 and
    #: Fairview 19.145 require the driveway to come FROM the alley where
    #: there is one; that is not modelled in either direction, before or
    #: after this flag.)
    #:
    #: Two say an alley IS a street and are set ``True`` beside the citation:
    #: Clackamas County (ZDO 202 "STREET: See ROAD", any public way giving
    #: ingress to a lot, and ZDO 845.03 speaks of "a front lot line that
    #: separates the lot from an improved alley") and Fairview (FMC 19.13
    #: "Alley means a narrow street", 19.140 "all alleys shall constitute
    #: public streets"). There the file is read whole, as before.
    #:
    #: A lot whose ONLY street-facing line is an alley keeps it as frontage
    #: in every city. Demoting it would turn a lot with a public way on it
    #: into a landlocked one, and Portland 33.910 allows that "where primary
    #: access is not possible, the alley may provide primary vehicle access".
    alley_is_street: bool = False

    zones: list[ZoneRule] = Field(default_factory=list)

    def normalize_zone(self, raw: str | None) -> str | None:
        if raw is None:
            return None
        code = str(raw).strip()
        if not code:
            return None
        if code in self.zone_aliases:
            return self.zone_aliases[code]
        if self.strip_lowercase_suffix:
            stripped = code.rstrip("abcdefghijklmnopqrstuvwxyz")
            if stripped and stripped in {z.zone for z in self.zones}:
                return stripped
            if stripped in self.zone_aliases:
                return self.zone_aliases[stripped]
            if stripped:
                return stripped
        return code

    def rule_for(self, raw_zone: str | None) -> ZoneRule | None:
        code = self.normalize_zone(raw_zone)
        if code is None:
            return None
        for rule in self.zones:
            if rule.zone == code:
                return rule
        return None


class Defaults(BaseModel):
    # Max distance from a lot edge midpoint to a street centerline for the edge
    # to count as frontage (~ROW half-width + margin).
    street_threshold_ft: float = 50.0
    sliver_min_lot_sqft: float = 1000.0
    grid_resolution_ft: float = 0.5
    simplify_tolerance_ft: float = 1.5


class RulesConfig(BaseModel):
    meta: dict[str, Any] = Field(default_factory=dict)
    defaults: Defaults = Field(default_factory=Defaults)
    jurisdictions: dict[str, JurisdictionRules]

    def jurisdiction_for_juris_city(
        self, juris_city: str | None, county: str | None = None
    ) -> str | None:
        """Map an RLIS JURIS_CITY literal (+ optional COUNTY code) to a
        jurisdiction key. `county` disambiguates the unincorporated blocks that
        share a blank JURIS_CITY across counties (COUNTY field: M=Multnomah,
        C=Clackamas); it is ignored for blocks with no county_codes."""
        code = (juris_city or "").strip().upper()
        cc = (county or "").strip().upper()
        for key, j in self.jurisdictions.items():
            if code not in {c.upper() for c in j.juris_city_codes}:
                continue
            if j.county_codes and cc and cc not in {c.upper() for c in j.county_codes}:
                continue
            return key
        return None


class Footprint(BaseModel):
    name: str
    width_ft: float  # dimension parallel to the front lot line (before flip)
    depth_ft: float

    @model_validator(mode="after")
    def _positive(self) -> Footprint:
        if self.width_ft <= 0 or self.depth_ft <= 0:
            raise ValueError(f"footprint {self.name}: dimensions must be positive")
        return self


class ConstantAreaSweep(BaseModel):
    """Sweep aspect ratios at fixed footprint area (identical floor plates)."""

    area_sqft: float
    width_min_ft: float
    width_max_ft: float
    step_ft: float = 0.5

    def widths(self) -> list[float]:
        out: list[float] = []
        w = self.width_min_ft
        # Float-safe inclusive range in step_ft increments.
        n = 0
        while True:
            w = self.width_min_ft + n * self.step_ft
            if w > self.width_max_ft + 1e-9:
                break
            out.append(round(w, 4))
            n += 1
        return out


class FrontierSpec(BaseModel):
    """Width grid for the per-lot max-depth frontier."""

    width_min_ft: float = 12.0
    width_max_ft: float = 60.0
    step_ft: float = 0.5

    def widths(self) -> list[float]:
        out: list[float] = []
        n = 0
        while True:
            w = self.width_min_ft + n * self.step_ft
            if w > self.width_max_ft + 1e-9:
                break
            out.append(round(w, 4))
            n += 1
        return out


class SplitSpec(BaseModel):
    """Large-lot subdivision screen — pure attribute math applied in s7, so
    every knob here is adjustable with a report-only re-run."""

    quad_ground_sqft: float = 2000.0
    parking_slots_per_unit: float = 1.5
    parking_sqft_per_slot: float = 162.0  # 9x18 stall, no travel lanes
    units_per_quad: int = 4
    min_quads: int = 2

    def per_quad_lot_sqft(self) -> float:
        """Buildable sqft one carved quadplex lot must supply."""
        return (
            self.quad_ground_sqft
            + self.units_per_quad * self.parking_slots_per_unit * self.parking_sqft_per_slot
        )


class ScreenSpec(BaseModel):
    """Current-use + value + acquisition-economics screen (s7-only knobs).

    Current use is tagged from the assessor property class (STATECLASS first
    digit; RLIS LANDUSE as fallback): lots whose category is listed in
    exclude_current_use become a counted policy-funnel step — the team won't
    replace existing multifamily or valuable commercial. TOTALVAL is the county
    Real Market Value (RMV = LANDVAL + BLDGVAL, the assessor's annual market
    estimate — NOT the Measure-50 capped ASSESSVAL, which is ~45% of it and is
    unused here). RMV is reasonable in aggregate but wrong on any single lot, so
    the value side is a reported slice, never a silent kill:
      vacant             — improvement value <= vacant_max_improvement_value
                           (a ~$5k shed is virtually vacant)
      teardown_candidate — building <= teardown_max_improvement_share of
                           total value (mostly-land lots)
      improved           — building dominates value; costly to replace

    Acquisition economics turns that into a land-cost-per-door slice. The
    acquisition estimate is a post-cutoff arm's-length sale where recorded
    (SALEPRICE >= recent_sale_min_price AND sale year >= recent_sale_min_year —
    post-COVID prices are trusted; anything older or nominal falls back to RMV).
    land_cost_per_unit = acquisition / doors, where doors = units_per_quad for a
    1-lot conversion and units_per_quad x carved pods for a split. Tiers:
    preferred (<= preferred_land_cost_per_unit) / viable (<= max) / over_budget.
    """

    exclude_current_use: list[str] = Field(
        default_factory=lambda: ["multifamily", "commercial"])
    teardown_max_improvement_share: float = 0.5
    vacant_max_improvement_value: float = 5000.0
    # Acquisition economics (land cost per door). See docstring.
    recent_sale_min_year: int = 2020       # sales this year+ trusted; older -> RMV
    recent_sale_min_price: float = 10000.0  # below = nominal/family transfer, ignore
    preferred_land_cost_per_unit: float = 30000.0
    max_land_cost_per_unit: float = 45000.0


class StallGeometry(BaseModel):
    """One jurisdiction's parking dimensions, as that jurisdiction states them.

    Per jurisdiction rather than one constant because the numbers differ and the
    difference decides lots: Gresham's townhouse stall is 8.5 ft wide
    (§7.0431(B)(5)(b)), Portland's fourplex stall is 9 (PCC 33.266.120.D.1).
    Half a foot is one stall in every eighteen across a court, and a court that
    seats a stall it could not really hold is a GREEN nobody can build.

    The aisle widths are optional, and None is a fact rather than a missing
    value: it means the code states a stall and no aisle. Portland's 33.266.120
    does exactly that — the aisle table one section over belongs to 33.266.130,
    whose own applicability sentence hands residential vehicle areas back to
    .120. A cell with no aisle standard is a cell s6s declines to lay out, not
    one that quietly borrows a neighbour's number.
    """

    stall_width_ft: float
    stall_depth_ft: float
    aisle_one_way_ft: float | None = None
    aisle_two_way_ft: float | None = None
    parallel_stall_ft: list[float] | None = None

    #: Spaces per unit the city will not let this building exceed, or None
    #: where it states no ceiling. Mirrors the corpus `parking_max_per_unit`,
    #: and None is what an `exempt: true` there means: read, and no maximum.
    #:
    #: A ceiling is not a detail. Milwaukie caps a quadplex at one space per
    #: unit, which is four for this pod — the same number as the marketability
    #: floor, so every Milwaukie plan is a minimum-tier plan by law and the
    #: 1.5 and 2.0 tiers are not offers that city will accept. A generator
    #: that seats eight stalls there is drawing an illegal site plan and
    #: calling it preferred.
    max_per_unit: float | None = None

    #: Plat paths on which these dimensions stand down entirely, mirroring the
    #: corpus `unless:`. Oregon City is the case: OCMC 17.52.010 excludes
    #: townhouses from the whole parking chapter and leaves quadplexes in it,
    #: so 9 x 19 off a 24 ft aisle is what governs four units on ONE lot and
    #: nothing governs the same building on four. Which is a fact about how
    #: the product is brought to market, not about the parcel.
    stands_down_on: list[str] = Field(default_factory=list)

    cite: str = ""

    #: True where the aisle above is ASSUMED rather than published by this
    #: city. It is the one dimension in this file that is not a reading, and
    #: it exists because two cities in the corpus state a stall, regulate the
    #: parking completely, and never once say how wide the lane between two
    #: rows of it has to be -- Milwaukie and Wilsonville, 6,091 lots between
    #: them that could not be drawn at all.
    #:
    #: OAR 660-046-0220(2)(e)(E) is the reason an assumption is legitimate here
    #: rather than a shrug: state law tells a Large City to apply to middle
    #: housing "the same off-street parking ... dimensional ... standards that
    #: apply to single-family detached dwellings in the same zone". Both cities
    #: were read down that path and both come back empty -- Milwaukie's
    #: 19.607.1 names single detached dwellings and quadplexes in ONE sentence,
    #: so the redirect lands back on the section already read, and Wilsonville
    #: files its residential standards by structure type with no aisle in any
    #: of them. The number does not exist to be found, in either direction.
    #:
    #: An assumed dimension DOES reach GREEN, decided 2026-08-31 on the statute
    #: the screen already rests on. ORS 197A.400 (renumbered from ORS
    #: 197.307(4)) lets a local government apply only CLEAR AND OBJECTIVE
    #: standards to housing, and a standard that does not exist cannot be clear
    #: and objective -- so a city that never wrote an aisle width down has no
    #: lawful basis to refuse a court drawn to the national minimum. Silence is
    #: a better position than a published number, not a worse one: Troutdale's
    #: 25 ft binds and nothing binds here.
    #:
    #: `geometry_assumed` still rides onto every lot drawn this way and into
    #: lots_results.csv, so a reviewer can filter for the rows whose aisle came
    #: from ULI/NPA rather than from a code. It is a provenance column, not a
    #: verdict.
    aisle_assumed: bool = False

    #: Where an assumed aisle comes from. Required when `aisle_assumed` is set,
    #: because an assumption with no source is indistinguishable from a guess
    #: and this file's whole discipline is that every number names its origin.
    aisle_cite: str = ""

    @model_validator(mode="after")
    def _an_assumption_names_its_source(self) -> "StallGeometry":
        if self.aisle_assumed and not self.aisle_cite.strip():
            raise ValueError(
                "aisle_assumed is set with no aisle_cite; an assumed dimension "
                "must say where it came from"
            )
        if self.aisle_cite.strip() and not self.aisle_assumed:
            raise ValueError(
                "aisle_cite is set without aisle_assumed; a published aisle "
                "cites itself through `cite`"
            )
        return self

    def lays_out(self) -> bool:
        """Whether a rear court can be dimensioned from what this code states."""
        return self.aisle_one_way_ft is not None and self.aisle_two_way_ft is not None

    def stall_ceiling(self, units: int) -> int | None:
        """Most stalls this city permits the pod, or None where it caps none."""
        if self.max_per_unit is None:
            return None
        return int(math.floor(self.max_per_unit * units))


# Gresham, the pilot cell. The one-way aisle is 23 ft, not 20: Table 9.0825A
# gives 23 at 90° with a standard stall, and the 20 that used to sit here is
# note 1's emergency-vehicle access figure — a different standard answering a
# different question. Table 9.0861's 8'6" is the parking STRUCTURE matrix and
# does not reach a surface rear court either. Both readings err the same way,
# seating stalls the court cannot hold.
_GRESHAM_GEOMETRY = {
    "stall_width_ft": 8.5,
    "stall_depth_ft": 18.5,
    "aisle_one_way_ft": 23.0,
    "aisle_two_way_ft": 24.0,
    "parallel_stall_ft": [8.0, 24.0],
    "cite": "GDC Table 9.0825A, 90 degrees standard, reached via 9.0802(F)",
}


class DrivewayRules(BaseModel):
    """One jurisdiction's driveway, parking-placement and open-space rules.

    The sibling of StallGeometry, and it exists for the same reason. Until this
    block landed, s6s drew every city's driveway to five numbers lifted from
    Gresham GDC 7.0431 and applied nationwide -- an 18 ft approach, a 12 ft
    side lane, a 5 ft gap, and a 15 percent open-space reserve taken off every
    lot in every city. Two of those were wrong even in Gresham (7.0431 is the
    TOWNHOUSE chapter; on the one-lot plat this stage actually draws, 7.0420
    caps the approach at TEN feet) and the other three were nobody's law
    outside it.

    Every value here mirrors a FLATS corpus field, which is where it carries a
    citation. `None` is a fact, not a blank: the drift test reads an omitted
    field as "this city was read and its code states no such rule" and a city
    missing from the map entirely as "nobody has read this city". Where the
    corpus holds `exempt: true` -- read, and no such standard -- the mirror
    holds None, because for a rule about where pavement may sit an exemption
    and a silence constrain the drawing identically.

    THESE ARE THE ONE-LOT VALUES. Four units on one lot is a quadplex and four
    units on four lots is townhouses, and every city in this corpus states a
    different approach width, a different maneuvering cap and sometimes a
    different open-space rule for the two. SiteplanSpec refuses to load the
    unit-lot plat while this map is populated, rather than draw a townhouse to
    a quadplex's numbers.
    """

    #: `driveway_approach_min_width_ft` -- the narrowest curb cut the city will
    #: accept. Oregon City and Fairview both say ten feet; most say nothing.
    approach_min_ft: float | None = None
    #: `driveway_approach_max_width_ft` -- the widest curb cut, measured at the
    #: property line. This is the number the old global had backwards: it is a
    #: CEILING, and Gresham's is 10 ft on this plat, not the 18 that was
    #: shipped. A lane wider than the cut is legal (the drive may widen behind
    #: the property line) so this narrows the opening, it does not fail a lot.
    approach_max_ft: float | None = None
    #: `driveway_min_width_one_way_ft` / `driveway_min_width_two_way_ft`. The
    #: side lane carries cars in and out, so the two-way figure is the one that
    #: binds. Happy Valley's 20 ft is the hardest number in this family and the
    #: only one that takes lots away: a minimum cannot be traded down.
    drive_min_one_way_ft: float | None = None
    drive_min_two_way_ft: float | None = None
    #: `parking_maneuvering_max_width_ft` -- NOT a ceiling on the same lane,
    #: though until 2026-09-17 this comment said it was. In every code that
    #: states it (Milwaukie 10, five cities 12) the sentence is one of the
    #: conditions a townhouse project meets to be allowed a front-facade
    #: garage, front-yard parking or a driveway in front of a townhouse; a
    #: project that parks in a rear court off one consolidated side driveway
    #: is on the other branch, which states no width. None on every one-lot
    #: row because the model code states it of townhouse lots only; carried so
    #: the unit-lot branch has somewhere to land, and read by nothing that
    #: draws this typology.
    maneuvering_max_ft: float | None = None
    #: `parking_area_max_frontage_pct` / `parking_area_max_width_ft` -- how much
    #: of the street frontage garages and parking may occupy. Satisfied by
    #: construction in this typology (every stall is behind the building) and
    #: mirrored so the day a front-court typology is added it is already here.
    parking_max_frontage_pct: float | None = None
    parking_max_width_ft: float | None = None
    #: `parking_front_yard_max_pct` -- Portland's and Milwaukie's shape, a share
    #: of the front yard AREA rather than of the frontage. The side lane
    #: crossing the front setback is the only pavement this typology puts
    #: there.
    parking_front_yard_max_pct: float | None = None
    #: `parking_front_prohibited` -- True where the city bans parking between
    #: the building and the street outright. It is the reason the rear court is
    #: the only typology in this stage, and every city that states it is
    #: satisfied by that arrangement. Both Portland and Milwaukie carve the
    #: driveway out of the ban in the same sentence.
    parking_front_prohibited: bool | None = None
    #: `parking_street_setback_ft` -- how far a stall must stand off a street
    #: lot line. A rear court clears it everywhere it is stated.
    parking_street_setback_ft: float | None = None
    #: Per-zone override of the same, for the city that states the standard by
    #: reference rather than by number. Happy Valley LDC 16.43.030.E.4 sets it
    #: to "the same distance as the required building setbacks" with a ten-foot
    #: floor, which is 22 ft in six districts, 20 in two and 10 in three -- one
    #: sentence, three answers, and no citywide number to mirror. The corpus
    #: resolves it per zone through `same_as`; this carries what it resolved to.
    parking_street_setback_by_zone: dict[str, float | None] = Field(default_factory=dict)
    #: `parking_building_buffer_ft` -- the city's own minimum between the
    #: building and the parking area. Raises the design gap where it exceeds
    #: it; Fairview's 4 ft does not.
    building_buffer_ft: float | None = None
    #: True where the city sends every driveway to the ALLEY when the lot has
    #: one. Portland says it of this building in one sentence, PCC
    #: 33.266.120.C.3: "If the lot abuts an alley, all parking and vehicle
    #: access to the site must be from the alley." Gresham says it in the
    #: quadplex design chapter, GDC 7.0420(B)(1): "Lots, including middle
    #: housing without existing access, that abut an alley, shall take access
    #: from the alley" (7.0431(B)(1) and 7.0440(G)(1) repeat it for townhouses
    #: and cottage clusters). On such a lot s6s draws no lane from the street:
    #: the pod still faces the street, the court still sits behind it, and the
    #: court is reached from the alley lot line (s4 class ``A``) across the
    #: alley setback, straight up from the court or straight out of its side.
    #: A lot the alley cannot reach that way fails `no_alley_lane` rather than
    #: being handed the street lane the city forbids.
    #:
    #: Mirrored in FLATS as `parking_alley_access_required` since 2026-09-13
    #: (portland.yaml beside `parking_street_setback_ft`, gresham.yaml in the
    #: driveway block, wilsonville.yaml and west-linn.yaml likewise), read on
    #: a lot under `abuts_alley`, which `flats.geom.alley` fills from this
    #: pipeline's s4 class ``A`` edges. `BOOL_MIRRORED` in
    #: test_parking_geometry pins the two: a city whose row says True has to
    #: have the sentence in the corpus, and a city whose corpus has the
    #: sentence has to say True here. From 2026-09-12 to 2026-09-13 this was
    #: the one field on the model with no FLATS counterpart, and the mirror
    #: ran ahead of the corpus.
    #:
    #: Fairview FMC 19.145.090 says the same of its VTH and VA zones ("access
    #: to garages shall be exclusively from the alley. No driveway access
    #: onto the street") and is NOT set here: Fairview reads an alley as a
    #: street (`alley_is_street`), so its alley edges class ``F`` and there
    #: is no ``A`` edge to lay out from -- and it would make no difference,
    #: because the inventory holds no VTH lot and no Fairview lot within 50
    #: ft of an alley in the streets file (measured 2026-09-12). Moot on the
    #: data, not refused; revisit when either changes.
    alley_access_required: bool | None = None
    #: True where, on an alley-fed lot, the row of stalls along the alley may
    #: back straight out into it -- the alley is the aisle, and the court is
    #: asked for a stall depth instead of a stall and an aisle. Two grounds,
    #: one per city that carries it. Gresham states it, Figure 9.0825A's
    #: note: "Public alley width may be included as part of aisle width (A1
    #: or A2) dimension, but all stalls must be on private property, off the
    #: public right-of-way." Portland does not state it of this building --
    #: 33.266.120 gives the fourplex a 9 x 18 stall and neither an aisle nor a
    #: forward-motion rule, and 33.266.130.F.1.b(2) says of all OTHER
    #: development that parking "may be designed so that vehicles back out
    #: into an alley" with 20 ft of manoeuvring to its far side -- so on
    #: Portland's row this is Steph's ruling of 2026-09-13 on the screen's
    #: own assumption (the 24 ft aisle is SUDAS, not the code; see
    #: `StallGeometry.aisle_assumed`), recorded in docs/HUMAN_TODO.md. The
    #: alley's width is MEASURED, since 2026-09-13, by s4 as the gap in the
    #: taxlot fabric from the lot to the first private lot across the alley
    #: (`alley_width_ft`; 14 ft is the typical Portland alley), and the
    #: court is asked for the stall depth
    #: plus whatever that width leaves short of `alley_backout_ft` -- so
    #: the plan trusts nothing. A lot whose alley has no width on record is
    #: laid out as if it were zero, the strict way. s6s names such plans
    #: `townhome_rear_court_alley_aisle` so the number is always countable.
    #: Meaningless without `alley_access_required`. Mirrored in FLATS since
    #: 2026-09-25 as `parking_alley_backout_ft` (this row's
    #: `alley_backout_ft`, or the one-way aisle where it is empty), pinned by
    #: test_the_alley_as_the_aisle_is_the_back_out_room_the_corpus_holds.
    alley_is_aisle: bool | None = None
    #: The clear room a car backing out of its stall must have, from the end
    #: of the stall to the far side of the alley, in feet; the alley's own
    #: width counts toward it and the rest is paved on the lot between the
    #: stalls and the alley line. Portland states 20 (33.266.130.F.1.b(2):
    #: "there must be a maneuvering area of at least 20 feet between the end
    #: of each parking space and the opposite side of the alley. If the
    #: alley is less than 20 feet wide, some of this maneuvering area will
    #: be on-site"). Left empty on a row that carries `alley_is_aisle`, the
    #: city's own one-way aisle is the room, which is what Gresham's Figure
    #: 9.0825A says in its own words ("Public alley width may be included
    #: as part of aisle width (A1 or A2) dimension"): 23 ft there. Read
    #: only where `alley_is_aisle` is set.
    alley_backout_ft: float | None = None

    #: `parking_side_prohibited` -- True where the city keeps parking out of
    #: the SIDE yard as well as the front: the townhouse-branch sentence "No
    #: off-street parking shall be allowed in the front yard or side yard of a
    #: townhouse" (Gresham 7.0431(B)(3)(b)(i), Oregon City 17.16.040.B.1,
    #: Milwaukie 19.505.5.F.2.a, Troutdale 8.130.C.4.b.i, Wilsonville 4.113
    #: E.5.c.i). None on every one-lot row because every quadplex chapter
    #: either allows parking beside the building or is silent on it, and the
    #: corpus holds `exempt: true` with the sentence that places parking in
    #: that city as the evidence; the ban is a `unit_lots` variant there, on
    #: the branch this stage does not draw. Read by nothing yet: this stage
    #: draws one arrangement, the rear court, and this is what will let it try
    #: a side court where the code allows one (FOLLOWUPS 5 (iii)). Pinned to
    #: the corpus by `BOOL_MIRRORED`.
    parking_side_prohibited: bool | None = None
    #: `corner_access_street` -- which street a lot with more than one takes
    #: its driveway from. `side`: the curb cut goes on the street the building
    #: does not face (the six model-code townhouse chapters, on unit lots
    #: only, so never on a one-lot row). `lowest_class`: the street with the
    #: lowest functional classification first (unincorporated Clackamas ZDO
    #: 845.02(C)(3), Oregon City 16.12.035.H, Milwaukie 12.16.040(B)(2),
    #: Fairview 19.162.020(5), West Linn 48.030(B)(5), Wilsonville PWS
    #: 201.2.23(f)) -- s4 classes an edge F/A/R/S and does not carry the
    #: street's class, so a drawing treats this as `any` and says so. `any`:
    #: the code names no street. Read only on a lot with two front bearings.
    #: Pinned to the corpus by `ENUM_MIRRORED`.
    corner_access_street: str | None = None
    #: `front_lot_line_corner` -- which street is the front on a corner lot.
    #: `shortest`: fixed by the code as the shortest street lot line
    #: (Portland 33.910, Oregon City 17.04.490, Wilsonville 4.001(161), West
    #: Linn Ch. 2, Wood Village 720.030, unincorporated Multnomah 39.2000).
    #: `owner`: the applicant designates it (Gladstone, Happy Valley,
    #: Milwaukie "the street the development will face", Troutdale "may face
    #: either street", Gresham where lot depth is met both ways). `entrance`:
    #: set by the main entrance (Fairview) -- the owner's choice by another
    #: name. `worse`: named by something no stage holds (Canby, the street
    #: the building faces; Tualatin, a shortest-line definition against a
    #: front-door table), so both are tried and FLATS keeps the worse
    #: (FOLLOWUPS 232). `both`: every street line is a front line (Clackamas
    #: ZDO 202). s4 takes the LONGEST street cluster as the front today
    #: (`cluster_bearings` sorts by total length); only `shortest` takes the
    #: choice away from the drawing, and where the code leaves it Steph's
    #: ruling of 2026-09-19 (HUMAN_TODO 21) picks: green, then the preferred
    #: stall band, then the court least exposed to a street -- never most
    #: stalls. Pinned to the corpus by `ENUM_MIRRORED`.
    front_lot_line_corner: str | None = None

    #: `open_space_min_pct` -- private open space as a share of the gross lot.
    #: Gresham states 15 percent and is now the only city that gets it, where
    #: it used to be charged to all seven.
    open_space_pct: float | None = None
    #: `open_space_min_sqft` -- the same claim as a flat area for the whole pod.
    #: Milwaukie's 384 is four ground-floor units at 96 sq ft each; the corpus
    #: resolves the per-dwelling carrier against the four-unit design, so this
    #: mirror holds the POD total and not the per-unit figure.
    open_space_sqft: float | None = None
    #: Per-zone override of `open_space_sqft`, for the one city that states it
    #: by zone rather than citywide: Portland's Table 110-4 asks 250 sq ft of
    #: outdoor area in most residential zones and 200 in R2.5. A zone present
    #: with a null reserves nothing (the corpus says exempt); a zone absent
    #: falls through to the citywide figures above.
    open_space_sqft_by_zone: dict[str, float | None] = Field(default_factory=dict)

    cite: str = ""


class SiteplanSpec(BaseModel):
    """Procedural site-plan generator knobs (s6s stage).

    Unlike SplitSpec (parking as a flat area allowance), this drives an actual
    per-lot geometric layout: building placed at the front, a driveway to a
    parking court, 90° stalls counted by real geometry, and a mandatory private
    open-space reservation. All lengths in feet (CRS EPSG:2913). Every knob is
    an s6s+s7 re-run; drawings alone are an s7 re-run.

    The three parking counts are Steph's marketability target and not a legal
    floor — Gresham requires ZERO parking (CFEC citywide elimination,
    §9.0802(A)) and Fairview and Portland require none either. What the law
    contributes is the other end: a city may state a MAXIMUM, and where it does
    the higher tiers are not on offer there however much room a lot has. That
    ceiling lives on StallGeometry beside the stall it belongs to, because it
    is the same reading of the same table.

    The ARRANGEMENT travels: off-street parking in the REAR yard, reached by a
    single consolidated driveway down one SIDE, cars entering and leaving
    forward so nothing backs onto the street. Every city in this corpus asks
    for it in its own words — Gresham §7.0431(B)(3)(b)(iii), Milwaukie
    19.607.1.E.2, Happy Valley 16.43.030.F.5 — which is why there is one
    typology: `townhome_rear_court`.

    What does NOT travel is any DIMENSION. The stall is StallGeometry; the
    driveway, the curb cut, the building-to-parking gap and the open-space
    reserve are DrivewayRules. Both are per-city and neither has a default,
    because the alternative is what this stage used to do: draw Gresham's
    townhouse chapter in seven cities, including the two figures that were not
    even Gresham's on the plat being drawn.
    """

    enabled: bool = True

    # WHICH LOTS GET LAID OUT.
    #
    # This began as one cell — Gresham LDR-5 — because Gresham was the only
    # city whose stall and aisle had been read. That is no longer the reason
    # it is one cell; it is now just the shape the code was left in, and a
    # stage scoped to a city nobody chose is a stage answering a question
    # nobody asked. `every_city_it_can_dimension` lays out every lot in every
    # city whose own code states a stall AND an aisle. A city that states a
    # stall and no aisle is still declined — the point of per-city geometry is
    # that a borrowed dimension is a made-up one — and a city nobody has read
    # is still passed through as `not_evaluated`.
    #
    # `pilot_cell` is kept because it is the cheap way to re-run one city
    # after a layout change, and because the drawings in siteplans.geojson
    # were sampled from it.
    scope: Literal["every_city_it_can_dimension", "pilot_cell"] = (
        "every_city_it_can_dimension"
    )
    pilot_jurisdiction: str = "gresham"
    pilot_zone: str = "LDR-5"

    # WHICH BUILDING IS BEING LAID OUT, on paper.
    #
    # Four units on one lot is a quadplex; four units on four lots is
    # townhouses, and cities state different standards for the two. The
    # pipeline's verdict is the ONE-LOT conversion (s7 `conversion_*`), and
    # the FLATS design catalog defaults to the same path, so that is what this
    # stage draws. It is stated here rather than assumed because it decides
    # whether a city's parking chapter reaches this building at all: Oregon
    # City's does on one lot and does not on four.
    plat: Literal["one_lot", "unit_lots"] = "one_lot"

    # Marketability tiers — spaces per townhome unit.
    parking_per_unit_min: float = 1.0        # 4 / pod (tight-lot floor)
    parking_per_unit_target: float = 1.5     # 6 / pod (design target)
    parking_per_unit_preferred: float = 2.0  # 8 / pod (where the city caps none)
    units_per_pod: int = 4

    # One typology, three ways in (see class docstring). `townhome_rear_court`
    # is the pod across the front, a lane down one side from the street and a
    # court behind; `townhome_rear_court_alley` is the same pod and the same
    # court reached from the alley instead, drawn only in a city that sets
    # `alley_access_required` and only on a lot with an alley edge;
    # `townhome_rear_court_alley_aisle` is that court with its stalls against
    # the alley and backing out into it, drawn only where the city's row adds
    # `alley_is_aisle` and only where it reaches a higher stall band than the
    # court's own aisle would; `townhome_rear_court_side_street` is the same
    # court on a corner lot with its lane coming in from the SIDE street
    # across its setback strip, drawn only where the city's
    # `corner_access_street` allows it (FOLLOWUPS 5);
    # `townhome_rear_court_rear_street` is the same lane from the street at
    # the far end of a through lot; `townhome_side_court` is a court BESIDE
    # the building, its stalls against the side lot line and its aisle
    # along the wall, the lane from the front street -- the one court a
    # through lot may hold where the city bans a vehicle area between the
    # building and a street (`parking_front_prohibited`), and elsewhere the
    # plan where the rear court is too shallow or stands on more street;
    # `townhome_side_court_alley` is that court reached from the alley.
    # Kept as a list so a future cell can add typologies without a schema
    # change.
    layout_methods: list[Literal["townhome_rear_court",
                                 "townhome_rear_court_side_street",
                                 "townhome_rear_court_rear_street",
                                 "townhome_rear_court_alley",
                                 "townhome_rear_court_alley_aisle",
                                 "townhome_side_court",
                                 "townhome_side_court_alley"]] = Field(
        default_factory=lambda: ["townhome_rear_court",
                                 "townhome_rear_court_side_street",
                                 "townhome_rear_court_rear_street",
                                 "townhome_rear_court_alley",
                                 "townhome_rear_court_alley_aisle",
                                 "townhome_side_court",
                                 "townhome_side_court_alley"]
    )

    # Stall + drive geometry, per jurisdiction — never one global number. See
    # StallGeometry. A city with no entry here is a city s6s passes through.
    geometry: dict[str, StallGeometry] = Field(
        default_factory=lambda: {"gresham": StallGeometry(**_GRESHAM_GEOMETRY)}
    )

    # Driveway, parking placement and open space, per jurisdiction — never one
    # global number. See DrivewayRules. A city with no entry here is a city
    # whose access chapter nobody has read; it is laid out to the design
    # constants below and constrained by nothing, which the report says out
    # loud rather than passing off as compliance.
    driveway: dict[str, DrivewayRules] = Field(default_factory=dict)

    # THE THREE ENGINEERING CONSTANTS. What is left after the law was taken
    # out of this block: not one of them is a citation, and none may grow one.
    #
    # A car needs about twelve feet of lane and a wall needs about five feet of
    # standoff whatever the code says, so these are the floor the drawing works
    # to when a city asks for less or asks for nothing. Where a city asks for
    # MORE — Happy Valley's twenty-foot two-way drive — the city's number wins,
    # because a minimum is not a preference. The old 12 and 5 sat here wearing
    # Gresham's section numbers; they are the same figures, saying what they
    # actually are.
    driveway_lane_design_ft: float = 12.0
    driveway_cut_min_design_ft: float = 9.0   # one car through the curb cut
    building_parking_gap_ft: float = 5.0

    @model_validator(mode="after")
    def _the_mirror_is_the_one_lot_branch(self) -> SiteplanSpec:
        if self.plat != "one_lot" and self.driveway:
            raise ValueError(
                "siteplan.driveway mirrors the ONE-LOT branch of each city's "
                "code; every city here states a different approach width and "
                "maneuvering cap for townhouses on their own lots. Mirror the "
                "unit-lot branch before flipping `plat`, rather than drawing "
                "a townhouse to a quadplex's numbers."
            )
        return self

    def driveway_for(self, jurisdiction: str) -> DrivewayRules | None:
        """The driveway rules a jurisdiction publishes, or None if unread."""
        return self.driveway.get(jurisdiction)

    def lane_ft_for(self, jurisdiction: str) -> float:
        """Width of the side lane in this city.

        The design lane, widened to any minimum the city states. Until
        2026-09-17 this returned None where `maneuvering_max_ft` sat under the
        lane, on the reading that Milwaukie's ten feet on the townhouse path
        was a ceiling a car could not get under. It is not: that ten is a
        condition of the front-parking option, and the rear-court drawing this
        stage makes is on the branch that states no width (see the field's
        note above). No one-lot row ever carried the cap, so nothing was ever
        refused by it; the return type says so now.
        """
        lane = self.driveway_lane_design_ft
        dw = self.driveway_for(jurisdiction)
        if dw is None:
            return lane
        if dw.drive_min_two_way_ft is not None:
            lane = max(lane, dw.drive_min_two_way_ft)
        return lane

    def curb_cut_ft_for(self, jurisdiction: str) -> float | None:
        """Width of the opening at the property line, or None if it cannot be.

        The lane, narrowed to the city's approach ceiling and then widened to
        its floor. Gresham is the case the old constants got backwards: a 12 ft
        lane meets the street through a 10 ft cut and widens behind the
        property line, which GDC 7.0420 permits and 7.0431's 18 ft never
        described. None only where the city contradicts itself -- a ceiling
        below its own floor.

        THE OPENING MAY BE WIDER THAN THE LANE. That used to return None, on
        the reading that a cut wider than the drive behind it is not a drawing.
        It is: it is a flare, and Milwaukie describes it in code. MMC
        12.16.040.E.3 asks a four-unit building for a 16 ft apron on a
        collector or arterial, MMC 19.607.1.E.1 holds the driveway to "the
        width of the approved approach" for the first 5 ft inside the
        right-of-way and lets it taper 1:1 from there, and the lane behind
        that taper is the 12 ft design lane. Nulling that lost a whole city to
        a rule it complies with, so the arithmetic changed rather than the
        reading -- and this is the only jurisdiction it moves: everywhere else
        the lane already clears the floor.
        """
        lane = self.lane_ft_for(jurisdiction)
        dw = self.driveway_for(jurisdiction)
        cut = lane if dw is None or dw.approach_max_ft is None else min(
            lane, dw.approach_max_ft
        )
        floor = self.driveway_cut_min_design_ft
        if dw is not None and dw.approach_min_ft is not None:
            floor = max(floor, dw.approach_min_ft)
        if dw is not None and dw.approach_max_ft is not None and floor > dw.approach_max_ft:
            return None
        return max(cut, floor)

    def gap_ft_for(self, jurisdiction: str) -> float:
        """Clear distance between the building and the parking court."""
        dw = self.driveway_for(jurisdiction)
        if dw is None or dw.building_buffer_ft is None:
            return self.building_parking_gap_ft
        return max(self.building_parking_gap_ft, dw.building_buffer_ft)

    def open_space_required_sqft(
        self, jurisdiction: str, zone: str, lot_area_sqft: float
    ) -> float:
        """Private open space this lot must reserve, in square feet.

        Zero for four of the seven cities that can be dimensioned. Fairview,
        Wilsonville, Oregon City and Happy Valley state no private open space
        standard for this building at all — read, and absent, each for its own
        reason recorded in its layer — so the 15 percent they were being
        charged was Gresham's rule collected in cities that never wrote it.

        Where a city states more than one form, the largest binds: they are
        concurrent claims on the same lot, not alternatives.
        """
        dw = self.driveway_for(jurisdiction)
        if dw is None:
            return 0.0
        need = 0.0
        if dw.open_space_pct is not None:
            need = max(need, dw.open_space_pct / 100.0 * lot_area_sqft)
        by_zone = dw.open_space_sqft_by_zone
        if zone and zone in by_zone:
            flat = by_zone[zone]
        else:
            flat = dw.open_space_sqft
        if flat is not None:
            need = max(need, float(flat))
        return need

    def parking_street_setback_for(self, jurisdiction: str, zone: str) -> float | None:
        """How far this cell's code makes a stall stand off a street lot line.

        None where the city states no such standard — which is most of them,
        and is not the same as zero. A zone named in the per-zone map wins over
        the citywide figure; a zone absent from it falls through.
        """
        dw = self.driveway_for(jurisdiction)
        if dw is None:
            return None
        if zone and zone in dw.parking_street_setback_by_zone:
            return dw.parking_street_setback_by_zone[zone]
        return dw.parking_street_setback_ft

    def geometry_for(self, jurisdiction: str) -> StallGeometry | None:
        """The stall geometry a jurisdiction publishes, or None if it has none.

        None is the answer for a jurisdiction nobody has read yet. It is not an
        invitation to substitute the pilot's numbers: a court laid out to
        Gresham's stall in a city that writes a wider one is a stall count that
        no reviewer could defend.

        It is also the answer where a city states dimensions that do not reach
        the building on the plat path being drawn — Oregon City on unit lots —
        which is the same refusal for the same reason.
        """
        geom = self.geometry.get(jurisdiction)
        if geom is None or self.plat in geom.stands_down_on:
            return None
        return geom

    def cities_it_can_dimension(self) -> list[str]:
        """Every jurisdiction this stage will lay out, in scope order.

        Sorted so a run's console output and the report read the same way twice
        running; `pilot_cell` scope narrows to the pilot city alone, and even
        then only if that city can actually be dimensioned.
        """
        if self.scope == "pilot_cell":
            names = [self.pilot_jurisdiction]
        else:
            names = sorted(self.geometry)
        return [n for n in names
                if (g := self.geometry_for(n)) is not None and g.lays_out()
                and self.curb_cut_ft_for(n) is not None]

    def cities_on_an_assumed_aisle(self) -> list[str]:
        """Those of them whose aisle is assumed rather than published.

        Always a subset of `cities_it_can_dimension`, and the reason s7 can
        keep an assumption out of GREEN without re-reading this file per lot.
        """
        return [n for n in self.cities_it_can_dimension()
                if (g := self.geometry_for(n)) is not None and g.aisle_assumed]

    def stall_cap_for(self, jurisdiction: str) -> int:
        """Most stalls s6s will seat here: the marketability ceiling or the law.

        A four-plex has no use for more than 2/unit, so the preferred tier is
        the standing cap. Where a city states a maximum below that, the city's
        number is the one that binds, and the pod simply cannot reach the
        higher tiers there — which is a fact about the market in that city and
        belongs in the output rather than in a footnote.
        """
        cap = self.preferred_stalls()
        geom = self.geometry_for(jurisdiction)
        legal = geom.stall_ceiling(self.units_per_pod) if geom else None
        return cap if legal is None else min(cap, legal)

    def min_stalls(self) -> int:
        return math.ceil(self.units_per_pod * self.parking_per_unit_min)

    def target_stalls(self) -> int:
        return math.ceil(self.units_per_pod * self.parking_per_unit_target)

    def preferred_stalls(self) -> int:
        return math.ceil(self.units_per_pod * self.parking_per_unit_preferred)

    def tier_for(self, stalls: int) -> str:
        """Best marketability tier a stall count achieves."""
        if stalls >= self.preferred_stalls():
            return "preferred"
        if stalls >= self.target_stalls():
            return "target"
        if stalls >= self.min_stalls():
            return "minimum"
        return "fail"


class FootprintsConfig(BaseModel):
    orientations: list[Literal["width_facing", "depth_facing"]] = Field(
        default_factory=lambda: ["width_facing", "depth_facing"]
    )
    footprints: list[Footprint]
    constant_area_sweeps: list[ConstantAreaSweep] = Field(default_factory=list)
    frontier: FrontierSpec = Field(default_factory=FrontierSpec)
    split: SplitSpec | None = None
    screen: ScreenSpec = Field(default_factory=ScreenSpec)
    siteplan: SiteplanSpec | None = None


# --- Phase 2: overlay policy (environmental/hazard/slope/utility) -----------
#
# Each overlay layer gets exactly one legal action for by-right middle housing:
#   kill  — any overlap voids the by-right allowance (or forces discretionary
#           review, same thing for this analysis): lot excluded, like the
#           Portland z overlay
#   carve — development stays by-right but overlay area + buffer_ft is
#           unbuildable: subtracted from the setback envelope, pod re-fit on
#           the remainder
#   flag  — no by-right or geometry effect, adds cost/process (e.g. flood
#           elevation): reported as a per-lot column, never blocks
#
# `coverage` records per-jurisdiction DATA quality so the report can caveat
# what each number is standing on:
#   A — city-maintained, parcel-grade    B — regional/federal fallback, adequate
#   C — coarse or partial                X — nothing usable (theme unmodeled)

OverlayAction = Literal["kill", "carve", "flag"]
CoverageGrade = Literal["A", "B", "C", "X"]


class OverlayCoverage(BaseModel):
    grade: CoverageGrade
    note: str = ""


class DropMatching(BaseModel):
    """A second raw layer naming the features an overlay leaves out."""

    layer: str  # raw layer key, without the overlay_ prefix
    field: str  # the property both layers carry


class OverlaySpec(BaseModel):
    key: str  # matches data/quadfit/raw/overlay_<key>.geojson
    name: str
    # Read a layer fetched under a DIFFERENT key. One regional map is often
    # adopted by several jurisdictions that give it different legal weight:
    # Metro's Title 13 habitat inventory is a carve in Wood Village, which
    # takes it by reference in WVDC 430, and a flag in unincorporated
    # Clackamas, whose ZDO 706.05 prohibits exactly two things in an HCA and a
    # house is neither. Same geometry, two actions, and no reason to download
    # it twice.
    source: str | None = None
    action: OverlayAction
    buffer_ft: float = 0.0  # carve only: unbuildable halo around the feature
    # Some cities publish only the *buffer ring* around a resource, not the
    # resource. Wilsonville's SROZ_ImpactArea is the worked example: 22 donut
    # polygons, each an exterior boundary with exactly one hole, the hole being
    # the Significant Resource Overlay Zone itself. Screening the ring alone
    # would flag lots BESIDE a wetland and miss a lot sitting INSIDE it, which
    # is backwards. Discarding interior rings recovers resource + buffer, which
    # is precisely the extent WDC 4.139.02 applies its regulations to ("the
    # portion of any lot ... within a Significant Resource Overlay Zone and its
    # associated Impact Areas").
    #
    # Only set this where the hole is known to BE the resource. A genuine
    # doughnut -- a lake with an island, a floodplain around high ground -- gets
    # bigger and wronger. The published geometry has to be checked, not guessed.
    fill_holes: bool = False
    # The other half of the same doughnut: keep ONLY the interior rings. The
    # SROZ is the hole in Wilsonville's ring, and 4.139.06 forbids nearly all
    # building in it while the 25 ft Impact Area around it is a report, so the
    # carve reads the hole and the flag reads the whole.
    holes_only: bool = False
    # Keep a feature only when one of these properties takes one of the listed
    # values (any field, any value). Metro's Title 3 layer is one polygon set
    # with four tags -- RIPARIAN, WETBUF, FEMA, FLOOD96 -- and 5,474 of its
    # 21,184 polygons are flood ground and nothing else; a carve standing in
    # for a stream corridor must not take them. Title 13 likewise publishes
    # "NO HCA" polygons beside HIGH, MODERATE and LOW.
    keep_where: dict[str, list[str | int | float]] = Field(default_factory=dict)
    # Drop a feature whose `field` value is held by any feature of a second
    # raw layer. Milwaukie, Troutdale and Wood Village protect an intermittent
    # stream only where 50 acres or more drain to it (lakes-drainage,
    # 2026-12-07); the federal stream map's lines carry no drainage area, so
    # the small ones are fetched from NHDPlus HR, which does, and taken out by
    # their shared permanent identifier. A line the second layer does not
    # name stays, so a missing or stale second layer only ever flags more.
    drop_matching: DropMatching | None = None
    # Keep only the part of each feature inside a second raw layer. West Linn
    # draws its streams and, separately, which of them are riparian corridors;
    # Table 32-2 gives a corridor stream 100 ft and any other stream 65, so the
    # 100 ft carve reads the stream lines clipped to the corridor polygons.
    # Several layers are read as one area: their union.
    within: str | list[str] | None = None
    # Keep only the part MORE than this far inside the `within` area. Portland
    # publishes its environmental zones, not their two halves: the first 25 ft
    # inward from the zones' combined outer edge is the transition area and
    # the rest is the resource area (PCC 33.430.050), so the resource area is
    # the p and c zones together, shrunk by 25 ft.
    within_inset_ft: float = 0.0
    jurisdictions: list[str] | Literal["all"] = "all"  # where the RULE applies
    citation: str = ""
    confidence: Literal["verified", "needs_verification"] = "needs_verification"
    coverage: dict[str, OverlayCoverage] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _one_ring_reading(self):
        if self.fill_holes and self.holes_only:
            raise ValueError(f"{self.key}: fill_holes and holes_only read opposite halves of one ring")
        if self.within_inset_ft < 0 or (self.within_inset_ft and self.within is None):
            raise ValueError(f"{self.key}: within_inset_ft shrinks a `within` area, inward only")
        return self

    @property
    def layer(self) -> str:
        """The raw layer this overlay reads — its own key unless it borrows."""
        return self.source or self.key

    @property
    def within_layers(self) -> tuple[str, ...]:
        """The layers `within` names, as a tuple (empty when it names none)."""
        if self.within is None:
            return ()
        return (self.within,) if isinstance(self.within, str) else tuple(self.within)

    def applies_to(self, jurisdiction: str) -> bool:
        return self.jurisdictions == "all" or jurisdiction in self.jurisdictions


class SlopeTiers(BaseModel):
    """Cutlines applied to a per-lot slope statistic at REPORT time (s7).

    `fallback_10m_*` govern the coarse DEM that stands in where 3DEP has no
    1 m lidar at all. USGS's metro lidar projects stop at roughly easting
    540,000 (UTM 10N, about longitude -122.48), which puts every lot in
    Gresham, Troutdale, Fairview and Wood Village -- and Portland's eastern
    third -- outside 1 m coverage. The 1/3 arc-second (~10 m) national DEM is
    seamless and does cover them; it is a different instrument and is labelled
    as one in `slope_source`.
    """

    stat: Literal["mean", "p85", "max"] = "p85"
    ideal_max_pct: float = 10.0
    tolerable_max_pct: float = 20.0  # above this: cost_prohibitive

    # --- coarse fallback -----------------------------------------------
    fallback_10m: bool = True
    # Statistic taken over a window of 10 m cells centred on the lot. `max`
    # over 5 cells (a 50 m box) is the calibrated choice: measured against the
    # 1 m answer on the 184,101 lots where both DEMs exist, `max5 <= 10%`
    # wrongly clears 1.50% of genuinely steep lots while keeping 91.8% of the
    # genuinely flat ones. Smaller windows keep more flat lots and clear more
    # steep ones; larger windows the reverse.
    fallback_10m_stat: Literal["max", "p95", "p85", "mean"] = "max"
    fallback_10m_window: int = 5
    # Whether a lot whose slope came from the coarse DEM may grade GREEN.
    # False = it is reported with a number and a source but still goes to the
    # human queue. This is a business call, not a technical one: see
    # docs/HUMAN_TODO.md.
    fallback_10m_may_green: bool = False

    def tier(self, slope_pct: float) -> str:
        if slope_pct <= self.ideal_max_pct:
            return "ideal"
        if slope_pct <= self.tolerable_max_pct:
            return "tolerable"
        return "cost_prohibitive"


class OverlaysConfig(BaseModel):
    slope: SlopeTiers = Field(default_factory=SlopeTiers)
    overlays: list[OverlaySpec] = Field(default_factory=list)
    # Per-jurisdiction DATA grades for the two non-overlay themes, so the
    # report's coverage matrix covers every phase 2 input.
    slope_coverage: dict[str, OverlayCoverage] = Field(default_factory=dict)
    sewer_coverage: dict[str, OverlayCoverage] = Field(default_factory=dict)

    def by_key(self, key: str) -> OverlaySpec | None:
        return next((o for o in self.overlays if o.key == key), None)


def load_overlays(path: Path | None = None) -> OverlaysConfig:
    import yaml

    p = path or CONFIG_DIR / "overlays.yaml"
    if not p.exists():
        return OverlaysConfig()
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    return OverlaysConfig.model_validate(raw)


def load_rules(path: Path | None = None) -> RulesConfig:
    import yaml

    raw = yaml.safe_load((path or CONFIG_DIR / "rules.yaml").read_text(encoding="utf-8"))
    return RulesConfig.model_validate(raw)


def load_footprints(path: Path | None = None) -> FootprintsConfig:
    import yaml

    raw = yaml.safe_load(
        (path or CONFIG_DIR / "footprints.yaml").read_text(encoding="utf-8")
    )
    return FootprintsConfig.model_validate(raw)


# ---------------------------------------------------------------------------
# Geometry + IO helpers (require the `gis` extra)
# ---------------------------------------------------------------------------


def load_geojson_features(path: Path) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if doc.get("type") == "FeatureCollection":
        return doc.get("features", [])
    raise ValueError(f"{path}: not a FeatureCollection")


def features_to_geoms(features: list[dict[str, Any]]) -> list[Any]:
    """GeoJSON features → shapely geometries (None-safe)."""
    from shapely.geometry import shape

    geoms: list[Any] = []
    for feat in features:
        geom = feat.get("geometry")
        geoms.append(shape(geom) if geom else None)
    return geoms


def reproject_4326_to_2913(geoms: list[Any]) -> list[Any]:
    import shapely
    from pyproj import Transformer

    tr = Transformer.from_crs(CRS_WGS84, CRS_WORKING, always_xy=True)

    def _fn(coords):
        x, y = tr.transform(coords[:, 0], coords[:, 1])
        import numpy as np

        return np.column_stack([x, y])

    return [None if g is None else shapely.transform(g, _fn) for g in geoms]


#: The taxlot IDs that are not taxlots. Multnomah draws every quarter-
#: section's streets as one lot `1N2E26AC  -STR` (two spaces, then the
#: suffix), its rivers `-RIV`, its railways `-RR`; Clackamas ends the same
#: shapes `ROADS` and `WATER`; Washington ends its right-of-way `ROW` (one
#: per quarter-section, `1N117DB ROW`; 2,467 of them, read 2026-10-02 --
#: until then screened as lots and seen as private neighbours by s4's
#: alley ray). No owner, no address, no zone anyone builds
#: in. s3 drops them from the universe; s4 looks through them when it
#: measures an alley. Tracts (Multnomah `-TR`) are NOT here: some are
#: buildable, and one across an alley is private land.
NOT_A_TAXLOT_RE = r"(?:-STR|-RIV|-RR|ROADS|WATER|ROW)$"


def stage_path(name: str) -> Path:
    return DATA_DIR / f"{name}.parquet"


def write_stage(df: Any, name: str) -> Path:
    """Write a stage DataFrame (with optional shapely 'geom' column) to Parquet.

    A 'geom' column of shapely geometries is serialized to WKB bytes as 'wkb';
    all other columns pass through.
    """
    import shapely

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    if "geom" in out.columns:
        out["wkb"] = [None if g is None else shapely.to_wkb(g) for g in out["geom"]]
        out = out.drop(columns=["geom"])
    path = stage_path(name)
    out.to_parquet(path, index=False)
    return path


def read_stage(name: str, columns: list[str] | None = None) -> Any:
    """Read a stage Parquet; a 'wkb' column is rehydrated to shapely 'geom'.

    ``columns`` reads only those (name ``wkb`` to get ``geom``): the whole
    s2 fabric is 450k rows of assessor columns nobody downstream of s4 needs.
    """
    import pandas as pd
    import shapely

    df = pd.read_parquet(stage_path(name), columns=columns)
    if "wkb" in df.columns:
        df["geom"] = [None if b is None else shapely.from_wkb(b) for b in df["wkb"]]
        df = df.drop(columns=["wkb"])
    return df
