"""Condition registry — the single place FLATS names something a result depends on.

A screening result is never a bare verdict. It is a verdict *under a
configuration*: a building variant, plus whatever the developer elects, plus
whatever we believe about the lot. This module is the vocabulary for the second
and third of those, and it exists for the same reason
:mod:`flats.rules.fields` does — so that nothing invents a condition inline.
An unregistered condition is a typo waiting to split one concept into two.

Four kinds, and the difference is *who can change the answer*:

``elective``    the developer decides. Affordable units, ground-floor
                commercial, a bonus program. Electing one is a business
                decision with a cost, not a fact about the parcel.

``site_fact``   true or false about the parcel, whoever wants it otherwise. A
                corner, an alley, sewer in the street, a slope. We observe
                these, and on a single lot the user may override us, because
                they have stood on it and we have not.

``design_fact`` true of the building we are trying to place, and read off the
                catalog entry rather than the lot. Codes routinely state a
                deeper setback for the second storey — Wilsonville 4.113(.02)
                asks seven feet where one storey asks five. Nobody elects that
                and no survey settles it: the pod either has two storeys or it
                does not, and the same lot answers differently for two designs.
                Separate from ``elective`` because choosing a different pod is
                choosing a different screen, not taking an incentive within
                this one.

``relief``      an approval the developer applies for. An adjustment to a
                setback is elective in exactly the way affordability is — a
                choice with a cost and a risk — so it belongs here rather than
                in a special case inside the scoring stage.

Registering relief as a condition is what keeps the traffic light honest. A pod
one foot over a setback is not an uncertain lot; it is a certain lot with an
application attached, and the colour it earns is YELLOW, not RED. See
FLATS_PLAN section 14.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Iterable, Literal, Mapping

Kind = Literal["elective", "site_fact", "design_fact", "relief"]


class Tier(str, enum.Enum):
    """How hard the ask is. Ordered from "no ask" to "nobody may waive this"."""

    #: Permitted outright. No application, no discretion.
    as_of_right = "as_of_right"
    #: A staff-level decision. No hearing, no notice, routinely granted.
    administrative = "administrative"
    #: Public review with a hearing and an appeal window. Slow and uncertain,
    #: but a real path — plenty of built projects went through one.
    discretionary = "discretionary"
    #: No procedure exists. State building code, fire apparatus access,
    #: federal floodplain rules. This is the only tier that earns a RED.
    unavailable = "unavailable"

    @property
    def rank(self) -> int:
        return _RANK[self]

    @property
    def needs_ask(self) -> bool:
        """True when clearing this way requires an application."""
        return self in (Tier.administrative, Tier.discretionary)

    @property
    def available(self) -> bool:
        """True when some path exists, however painful."""
        return self is not Tier.unavailable


_RANK: dict[Tier, int] = {
    Tier.as_of_right: 0,
    Tier.administrative: 1,
    Tier.discretionary: 2,
    Tier.unavailable: 3,
}

#: What to assume about a dimensional standard whose relief path nobody has
#: encoded yet. Assuming `unavailable` would turn every unencoded jurisdiction's
#: near-misses red, and a false red silently deletes an acquisition target. A
#: false yellow costs one review, so the default runs that way and the result
#: carries a reason code saying the claim is unconfirmed.
ASSUMED_TIER = Tier.discretionary

#: The exception. Codes enumerate conditional uses explicitly, so a zone that
#: does not list one has no conditional-use path — silence there is evidence of
#: absence in a way that silence about adjustments is not.
ASSUMED_USE_TIER = Tier.unavailable


@dataclass(frozen=True, slots=True)
class ConditionDef:
    """One named condition a screening result may depend on."""

    name: str
    kind: Kind
    describe: str
    #: What establishes this. For a site fact, the data layer that answers it;
    #: for an elective, what the developer commits to; for relief, the kind of
    #: code procedure. Empty means we have no source yet — which is a gap, and
    #: the screen reports it rather than guessing.
    evidence: str = ""
    #: What to assume for a site fact across a batch, where there is nobody to
    #: ask. ``None`` means do not assume: the lot is UNKNOWN if it matters.
    #: A relied-upon assumption never produces a GREEN — see FLATS_PLAN 13.
    assume: bool | None = None
    #: Procedure depth. Required for ``relief``, meaningless otherwise.
    tier: Tier | None = None

    def __post_init__(self) -> None:
        if self.kind == "relief" and self.tier is None:
            raise ValueError(f"{self.name}: a relief condition must state its tier")
        if self.kind != "relief" and self.tier is not None:
            raise ValueError(f"{self.name}: only relief conditions carry a tier")
        if self.kind != "site_fact" and self.assume is not None:
            raise ValueError(f"{self.name}: only a site fact can be assumed")


_C: tuple[ConditionDef, ...] = (
    # --- elective: the developer decides -------------------------------
    ConditionDef(
        "affordable",
        "elective",
        "Regulated affordable units, at the AMI level the incentive names. "
        "Footnotes routinely loosen a standard in exchange for this.",
        evidence="developer commitment, recorded as a covenant",
    ),
    ConditionDef(
        "mixed_use",
        "elective",
        "Ground-floor non-residential space, where a zone rewards or requires it.",
        evidence="developer commitment",
    ),
    ConditionDef(
        "bonus_program",
        "elective",
        "A named height/FAR bonus the code offers in exchange for something. "
        "Portland Table 110-4 footnote 3 points at one; the terms are unread.",
        evidence="developer commitment plus the bonus chapter own criteria",
    ),
    ConditionDef(
        "farm_labor_housing",
        "elective",
        "The four units are being built as registered farm labor housing "
        "rather than as market housing. Multnomah County's Exclusive Farm Use "
        "zone is the one resource district in this corpus that names this "
        "building's form: an accessory farm dwelling may be \"attached "
        "multi-unit residential structures allowed by the applicable state "
        "building code or similar types of farm labor housing\" registered "
        "with Oregon OSHA under ORS 658.750. The price is the whole "
        "proposition -- an existing primary farm dwelling on the tract, "
        "occupancy limited to people principally engaged in the farm use, and "
        "removal or conversion when the housing is no longer required -- "
        "which is why it is an elective and not a permission. Nobody takes it "
        "by accident.",
        evidence="registration with Oregon OSHA under ORS 658.750, plus the county's accessory-farm-dwelling findings",
    ),
    # --- site facts: true of the parcel, whoever wants otherwise -------
    ConditionDef(
        "corner_lot",
        "site_fact",
        "Abuts a street on two or more sides, which swaps an interior side "
        "setback for a larger street-side one.",
        evidence="street centreline intersection with the parcel boundary",
        assume=False,
    ),
    ConditionDef(
        "abuts_alley",
        "site_fact",
        "Has alley access, which in most codes moves parking off the street "
        "frontage and relaxes the garage entrance setback. Answered by "
        "quadfit's s4 since 2026-09-13: a lot line within 50 ft of an alley "
        "centreline with an alley of 8 to 40 ft measured across it in the "
        "taxlot fabric (edge class `A`; `flats.geom.alley` reads it). Held "
        "whenever either per-line fact below is, and nowhere else -- see "
        "ENTAILS.",
        evidence="quadfit s4 class A edge (RLIS alley centreline, width measured across the taxlot fabric)",
        assume=False,
    ),
    ConditionDef(
        "alley_at_rear",
        "site_fact",
        "The lot line abutting the alley is the REAR line -- the one opposite "
        "the frontage, within 30 degrees of parallel to it. Portland "
        "33.110.220.D.9 and 33.120.220.B.3.g waive the rear setback from "
        "such a line, Gresham Table 4.0130 prints a \"Rear With Alley\" "
        "column for it, Troutdale note 4 zeroes the rear yard \"for lots "
        "with rear alley access\". Split from `abuts_alley` because a lot "
        "whose alley runs down its SIDE abuts an alley too, and an exemption "
        "on the rear setback switched by the lot-level fact would open the "
        "rear yard of a lot whose alley is nowhere near it -- the "
        "false-GREEN direction.",
        evidence="quadfit s4 class A edge whose bearing is within 30 degrees of a frontage bearing",
        assume=False,
    ),
    ConditionDef(
        "alley_at_side",
        "site_fact",
        "The lot line abutting the alley is a SIDE line -- more than 30 "
        "degrees off the frontage. The same sentences waive the side setback "
        "from such a line, and since 2026-09-15 the corpus holds that half "
        "on `setback_alley_side_ft` -- the side setback on that ONE line -- "
        "as an exemption, rather than on `setback_side_ft`, which is one "
        "number for both side lines and would have waived the far side yard "
        "too. The envelope reads the per-line field for the side edge on the "
        "alley and nothing else, so this fact does not switch a variant: the "
        "bridge reports it beside `alley_at_rear` so a caller can see which "
        "line was found, and `flats.geom.edges.LotEdges.alley_facts` reports "
        "the same three facts off a FLATS-native classification.",
        evidence="quadfit s4 class A edge whose bearing is more than 30 degrees off every frontage bearing",
        assume=False,
    ),
    ConditionDef(
        "fronts_cul_de_sac",
        "site_fact",
        "The front lot line lies on the outer radius of a cul-de-sac "
        "turnaround: two or more street-facing chords turning toward the "
        "street on one circle of 30 to 80 ft, with a street centreline "
        "ending inside that circle. Happy Valley 16.12 defines the lot (\"a "
        "front lot line contiguous with the outer radius of a curve\") and "
        "the street (\"one end open to traffic and the other end permanently "
        "terminated and provided with a vehicular turnaround\"), and its "
        "district tables ask such a lot 35 ft of street frontage where any "
        "other lot owes 50 (R-5 to R-10), 50 to 70 against 60 to 100 (R-15 "
        "to R-40); Wilsonville Table 2 note F and Table 8A note J reduce "
        "PDR-3, PDR-4 and RN to 24; Tualatin's Tables 40.220 and 41.220 "
        "let the quadplex row's 50 ft of lot WIDTH fall to 30 -- a different "
        "line, held on min_lot_width_ft. Answered by quadfit's s4 since "
        "2026-09-15 (`flats.geom.culdesac` reads it). False where nothing "
        "is known, which is the safe side: every row this switches is "
        "looser than the one it replaces, so a lot not proven on a bulb "
        "keeps the interior number.",
        evidence="quadfit s4 `fronts_cul_de_sac` (a circle of a turnaround's radius fitted to the frontage chords, with a dead-end street node inside it)",
        assume=False,
    ),
    ConditionDef(
        "local_street",
        "site_fact",
        "The frontage is a local street rather than an arterial or collector. "
        "Street-side setbacks are routinely written per street class — Lake "
        "Oswego R-7.5 asks 20 ft on an arterial and 15 on a local — so a "
        "screen that picks one without knowing which is guessing. Assumed "
        "unknown, which makes the arterial number bind, because that is the "
        "half that cannot turn a RED lot green by mistake. Answered since "
        "2026-10-04 where a city publishes its TSP map (Milwaukie, "
        "Wilsonville; `flats.geom.street_class`): True only where every "
        "street line is local on the city's map and a minor residential "
        "street in Metro's file, False where every one is a collector or "
        "an arterial, unknown everywhere else. Wilsonville answers False "
        "only: Villebois's Collector Avenues are the master plan's, which "
        "names more collectors than the TSP map.",
        evidence="the jurisdiction functional classification layer (street_class_* in flats/config/pipeline.yaml), read per street lot line",
        assume=None,
    ),
    ConditionDef(
        "at_street_end",
        "site_fact",
        "A public street ends at the lot: its centreline stops short of "
        "meeting another street, and the lot lies at that end. Gresham's "
        "Table 4.0131 note 5 gives a townhouse \"the end of a Minor Access "
        "Street\" a 5 ft minimum and a 25 ft maximum setback; the maximum "
        "is held on the True answer (every street line), the minimum never "
        "being the stricter figure. A Minor Access Street end is a street "
        "end, so a lot no public street ends near is answered False and the "
        "note does not reach it. Never answered True: a street ending near "
        "the lot does not say the lot is at that end, nor that the street is "
        "a Minor Access Street. In Gresham it is also answered False where "
        "every street end within reach closes a dead-end run measured longer "
        "than A5.501(F)'s 250 ft (cut at any touching line or name change, "
        "less 54 ft of right-of-way): such a street is not a Minor Access "
        "Street (coordinator call 2026-12-05-gresham-minor-access-by-measure). "
        "Unknown everywhere else, where the lot is "
        "GREEN only if it clears at both answers. Hillsboro 12.50.110 D.4 "
        "reads the line-by-line fact street_end_frontage_unread instead.",
        evidence="quadfit s1 public street centrelines (RLIS TYPE not alley, private road, unnamed drive or unimproved): no end point within flats.geom.street_end.REACH_FT of the taxlot; in Gresham, or every such end closing a run longer than 250 ft (flats.geom.minor_access)",
        assume=None,
    ),
    ConditionDef(
        "street_end_frontage_unread",
        "site_fact",
        "Some street line of the lot may abut the end of a street, and the "
        "ends were not read line by line. Hillsboro 12.50.110 D.4: property "
        "abutting the end of a street not ending in a cul-de-sac has no lot "
        "frontage there, so each Hillsboro frontage minimum is qualified by "
        "this fact and read over the streets less their end lines "
        "(min_frontage_street_end: excluded). Answered False where no street "
        "ends within flats.geom.street_end.REACH_FT, on a cul-de-sac bulb, "
        "or where every street line was read against the ends "
        "(flats.geom.stub_end); never True, so a lot near an end that was "
        "not read is held out of GREEN.",
        evidence="quadfit s1 street centrelines' end points and the direction each street runs into them, read against s4's street lot lines (flats.geom.stub_end.street_lines_off_end_ft)",
        assume=None,
    ),
    ConditionDef(
        "cooper_mountain_open_space_tract",
        "site_fact",
        "The site's Cooper Mountain open space can be set aside as the "
        "TRACTS the code asks for. Beaverton Table 60.05.60.2 S8 asks 15 "
        "percent of the gross site as open space through one or more of "
        "three methods, each an open space tract (in the Parks Overlay, a "
        "separate tract in the Resource Overlay, or tracts with 50 percent "
        "tree canopy; 60.05/60.05.60.txt#L298,L302-L305), and Chapter 90 "
        "defines a Tract as \"a non-buildable unit of land created by a "
        "partition, subdivision, deed, or other instrument recorded with the "
        "appropriate county recorder\" (bdc.90.definitions.txt#L2645-L2646). "
        "A quadplex on one existing lot would have to record such a tract; "
        "whether it can, and what the city accepts, is not read. Nothing "
        "answers it, so every CM-RM lot is held out of GREEN on its open "
        "space, named (coordinator 2026-11-28, rel12: cautious).",
        evidence="none held: the site's recorded tracts and the city's acceptance of an open space tract on a single-lot quadplex (Beaverton planning)",
        assume=None,
    ),
    ConditionDef(
        "cooper_mountain_parks_overlay",
        "site_fact",
        "The lot includes Beaverton's Cooper Mountain Parks Overlay. BDC "
        "20.22.45.4 puts a property's required open space inside the overlay "
        "first, contiguous with the overlay open space mapped next door, and "
        "\"set aside in a tract\" (20.22/20.22.45.txt#L28-L29,L36,L42) -- a "
        "recorded non-buildable unit of land (bdc.90.definitions.txt"
        "#L2645-L2646) a quadplex on one existing lot would have to create. "
        "Answered by the city's own overlay layer (drawn_areas "
        "cooper_mountain_parks_overlay, within 1 ft): a CM-MR, CM-HDR or "
        "CM-CS lot that includes or touches it is held out of GREEN on its "
        "open space, named; a lot clear of it is released (cov-wash "
        "2026-12-05; mapped wash-gaps-2 2026-12-05).",
        evidence="Beaverton pubCooperMtnPlanArea MapServer/29, Cooper Mountain Parks Overlay (flats/config/areas/or/washington/beaverton/cooper-mountain-parks-overlay.geojson)",
        assume=None,
    ),
    ConditionDef(
        "abuts_cooper_mountain_nature_park",
        "site_fact",
        "The lot shares a property line with Cooper Mountain Nature Park. "
        "Beaverton Table 20.22.15 G.6 asks a 25 foot side or rear yard in "
        "every CM zone, and note 25 limits it to \"property lines shared "
        "with Cooper Mountain Nature Park\" (20.22/20.22.15.txt#L58-L61,"
        "L195). Answered by the park as Metro ORCA and THPRD draw it "
        "(drawn_areas cooper_mountain_nature_park, 21 ft reach with the "
        "file's edge): True holds the CM yards out of GREEN without charging "
        "the 25 feet; False releases them (wash-gaps-2 2026-12-05).",
        evidence="Metro ORCA units 'Cooper Mountain Nature Park' (CMCP FeatureServer/3) and THPRD parks FeatureServer/0 OBJECTID_1 284 (flats/config/areas/or/washington/beaverton/cooper-mountain-nature-park.geojson)",
        assume=None,
    ),
    ConditionDef(
        "cooper_mountain_resource_overlay",
        "site_fact",
        "The lot lies within 25 feet of Beaverton's Cooper Mountain "
        "Resource Overlay. BDC 60.37 binds properties containing the overlay "
        "(Figure 60.37.10.1, its line on each property fixed by the 60.37.15 "
        "mapping protocol), bars new structures in it unless exempt or "
        "approved on a Resource Overlay application, and exempts only work "
        "more than 25 feet from it (bdc.60.37.resource-overlay.txt#L30-L32,"
        "L246-L247,L260-L261). Answered by the city's overlay layer "
        "(drawn_areas cooper_mountain_resource_overlay): True holds the CM "
        "lot out of GREEN on quadplex_allowed, False releases it "
        "(wash-gaps-2 2026-12-05: cautious).",
        evidence="Beaverton pubCooperMtnPlanArea MapServer/8, Cooper Mountain Resource Overlay (flats/config/areas/or/washington/beaverton/cooper-mountain-resource-overlay.geojson)",
        assume=None,
    ),
    ConditionDef(
        "king_city_regulating_plan_reserved",
        "site_fact",
        "The lot lies on ground King City's Kingston Terrace Regulating Plan "
        "(Figure 16.114-9) reserves within the Town Center for the Municipal "
        "Zone (a future City Hall, library and public facilities, or the "
        "Clean Water Services pump station site) or for public parks and open "
        "space (16.114/16.114.100.txt#L22-L26,L30-L31). The figure is a "
        "picture in the code (16.114/16.114.070.txt#L10); since wash-gaps-2 "
        "(2026-12-05) its two Municipal Zone sites and three Park Zone strips "
        "are traced, placed by three registrations of the plan boundary and "
        "grown 150 ft for their disagreement. A lot touching that area is "
        "held YELLOW, named; a lot clear of it is answered False and released. "
        "The figure only 'illustrates' the parks (B.4), so the trace holds and "
        "never refuses.",
        evidence="traced: King City Figure 16.114-9, the Kingston Terrace Regulating Plan (KCMC 16.114.070), drawn_areas king-city/kingston-terrace-reserved.geojson",
        assume=None,
    ),
    ConditionDef(
        "near_named_street_200ft",
        "site_fact",
        "The taxlot lies within 200 feet of a street the code names. "
        "Estacada's North City Residential zone allows a triplex, fourplex "
        "or commonwall row outright only \"within 200 feet of Eagle Creek "
        "Rd, Hinman Rd, or a street with a major collector classification "
        "or higher\". Measured to the centrelines of the two named streets "
        "and, on Estacada's lots, of every street the 2024 TSP Figure 12 "
        "(traced) classes Major Collector or Arterial, planned lines left out "
        "(flats.geom.named_street). A Minor Collector (Currin Creek Dr) is not "
        "an origin. The code tests the dwelling, so the placement area is also cut to the band.",
        evidence="quadfit s1 street centrelines named Eagle Creek Rd or Hinman Rd, plus the Major Collector and Arterial lines of flats/config/areas/or/clackamas/estacada/street-class.geojson (Estacada lots): the taxlot's distance to the nearest, at most flats.geom.named_street.REACH_FT",
        assume=None,
    ),
    ConditionDef(
        "along_portland_avenue",
        "site_fact",
        "The taxlot touches Portland Avenue in Gladstone, a corner lot on a "
        "side street included. GMC 17.18.050(3) puts limits on "
        "\"developments along Portland Avenue\" in the C-2 zone: a primary "
        "entrance facing the avenue and ground-floor windows over 25 percent "
        "of the residential ground-floor wall, and 17.18.040(4) makes an "
        "outright use that misses them a conditional use. Whether the "
        "building has them is not a fact the catalog holds, so a lot answered "
        "True is held open, never certified (Steph 2026-10-09: yellow until "
        "known). Measured to the avenue's centreline (flats.geom.named_street).",
        evidence="quadfit s1 street centrelines named Portland Ave: the taxlot's distance to the nearest, at most flats.geom.named_street.AVENUE_REACH_FT, on Gladstone's lots only",
        assume=None,
    ),
    ConditionDef(
        "driveway_near_intersection_100ft",
        "site_fact",
        "No stretch of the lot's street frontage wide enough for the "
        "driveway apron lies 100 feet or more from every street "
        "intersection. Durham 3.7.1.7, in all zoning districts: the part of "
        "a vehicle access way within public right of way, \"e.g., the "
        "driveway apron\", \"no portion of same shall be less than 100 feet "
        "from any street intersection as measured from the curb return\". "
        "measured by the maximum clearance available to a minimum-width "
        "apron. A pass subtracts the cross street's measured half right-of-way "
        "(40 feet if unknown) and a conservative 35-foot curb-return allowance "
        "that is not a code figure. A fail requires the unadjusted centerline "
        "distance to be under 100 feet for every placement. The interval "
        "between those bounds, and missing geometry, remains unanswered "
        "(FOLLOWUPS 118).",
        evidence="RLIS street-centerline intersections projected along each Durham street lot line, with cross-street half-widths from the parcel street-width readings or a 40-foot fallback",
        assume=None,
    ),
    ConditionDef(
        "beyond_ugb_mile",
        "site_fact",
        "The parcel is more than one mile from the Metro Urban Growth "
        "Boundary. Multnomah County's Rural Residential zone states two "
        "minimum lot sizes in one sentence -- five acres, and \"for "
        "properties within one mile of the Urban Growth Boundary ... as "
        "currently required in the Oregon Administrative Rules Chapter 660, "
        "Division 004 (20 acre minimum as of October 4, 2000)\" -- so which "
        "figure binds is a distance nobody has measured. Assumed unknown, "
        "which leaves the twenty-acre number in force, because that is the "
        "half that cannot turn a RED lot green by mistake. Being outside the "
        "UGB is not the same as being a mile from it, which is why the zone "
        "note saying RR is overwhelmingly rural does not settle this.",
        evidence="Metro UGB polygon, buffered one mile",
        assume=None,
    ),
    ConditionDef(
        "public_sewer",
        "site_fact",
        "A public sanitary main is close enough to connect to.",
        evidence="jurisdiction sanitary main layer; district polygon as fallback",
        assume=None,
    ),
    ConditionDef(
        "in_sewer_district",
        "site_fact",
        "Inside a sanitary district service boundary, where the mains "
        "themselves are not published.",
        evidence="district service-area polygons",
        assume=None,
    ),
    ConditionDef(
        "steep_slope",
        "site_fact",
        "Grade steep enough to trigger a hillside or geologic-hazard overlay.",
        evidence="DEM, 3 ft resolution — noisy to about 2 percentage points",
        assume=False,
    ),
    ConditionDef(
        "in_floodplain",
        "site_fact",
        "Inside a mapped special flood hazard area.",
        evidence="FEMA NFHL",
        assume=False,
    ),
    ConditionDef(
        "historic_resource",
        "site_fact",
        "Listed, or inside a historic district, which adds design review and "
        "can bar demolition outright.",
        evidence="jurisdiction historic inventory",
        assume=False,
    ),
    ConditionDef(
        "willamette_historic_district",
        "site_fact",
        "The parcel is inside West Linn's Willamette Historic District. Held "
        "apart from `historic_resource`, which is the general question of "
        "whether a property is listed or inside any district: this is one "
        "mapped boundary in one city, and CDC 25.070(C) turns on that "
        "boundary rather than on a listing. A house individually landmarked "
        "in R-7 answers the general question yes and this one no, and the "
        "two would take different standards. Assumed unknown, because the "
        "district changes the answer in both directions -- it loosens three "
        "of the four yards and caps building width at 35 feet, which this "
        "pod cannot meet at all -- so neither default is the safe one.",
        evidence=(
            "the city's adopted Willamette Historic District boundary -- held as "
            "West Linn's drawn_areas, from the city's own RegulatoryZones layer"
        ),
        assume=None,
    ),
    ConditionDef(
        "civic_corridor",
        "site_fact",
        "The site abuts a corridor the jurisdiction has mapped for more "
        "intensity. Portland raises RM2 building coverage from 60 percent to "
        "70 for sites on a Civic or Neighborhood Corridor shown on Map 120-1, "
        "so the same zone screens two ways depending on a line on a map "
        "rather than on anything visible in the parcel record. Measured for "
        "Portland lots from the city's corridor layer (flats/geom/corridor.py: "
        "any street lot line running along a corridor). Measured for Gresham "
        "CMF lots since 2026-10-20 (Steph: \"Yes, map it\"): Gresham draws no "
        "map of \"the areas of CMF along the NE Glisan Street and NE 162nd "
        "Avenue corridors\" (Table 4.0420 note 2, Table 4.0430 note 14), so the "
        "corridor is read off the street network by name "
        "(flats/config/corridors.yaml) -- true for a street lot line on NE "
        "Glisan or NE 162nd, false for a lot in no CMF block that reaches "
        "either, and unanswered for a lot in a block that reaches them with no "
        "line on them until that is ruled. Elsewhere, and wherever the data "
        "is short, assumed unknown, which leaves the tighter number binding.",
        evidence=(
            "the jurisdiction corridor map -- Portland Map 120-1; for Gresham "
            "CMF, the RLIS centrelines of NE Glisan St and NE 162nd Ave and "
            "Gresham's CMF zoning blocks"
        ),
        assume=None,
    ),
    ConditionDef(
        "rockwood_stark_frontage",
        "site_fact",
        "A Gresham RTC lot touches SE Stark Street. Table 4.0420 note 3 limits "
        "the townhouse permission in the Rockwood Town Center: inside the "
        "Rockwood Town Center Mixed-Use Area, buildings on parcels with at "
        "least 100 ft of frontage on Stark within 500 ft of the 181st or "
        "187th intersections must put non-residential uses on the ground "
        "floor, which a row of four townhouses cannot. Read off the street "
        "network by name (flats/config/corridors.yaml, rockwood_stark) the "
        "way Gresham's CMF corridor is: true for a street lot line on SE "
        "Stark or land within reach of it, false for a lot in an RTC block "
        "that does or does not reach Stark whose own land does not touch it. "
        "Wider than the note -- no 100 ft or 500 ft test -- so it can close a "
        "lot the note leaves open, never open one it closes. Unanswered where "
        "the data is short, which leaves the lot out of GREEN.",
        evidence="the RLIS centreline of SE Stark St and Gresham's RTC zoning blocks",
        assume=None,
    ),
    ConditionDef(
        "gresham_downtown_barred_street",
        "site_fact",
        "The Gresham Downtown lot's townhouses could take access only from a "
        "street type that bars it: Table 4.1130 prints \"Not allowed on this "
        "street type\" for townhouses on Main Avenue, and 4.1142 prohibits "
        "townhouse access from an Urban Boulevard or Beech and any parking "
        "access from Main or Stanley. The street types are drawn on Map "
        "4.1140, traced 2026-10-28 onto the RLIS centrelines "
        "(flats/config/areas/or/multnomah/gresham/downtown-street-types.geojson, "
        "flats.geom.street_types). Answered per DMU, DEM and DCL lot from its "
        "street lines: True when every one is of a barring type (or, with "
        "Main, when Main is the only street), False when a Downtown Local or "
        "Cleveland line or a rear alley gives a way in, unanswered -- out of "
        "GREEN -- on a Main corner or a street line no traced centreline "
        "explains.",
        evidence="GDC Map 4.1140 (PDF page 23), traced onto RLIS centrelines, against the lot's s4 street lines",
        assume=None,
    ),
    ConditionDef(
        "gresham_first_floor_uses_street",
        "site_fact",
        "A street line of the Gresham Downtown lot abuts, at any point, a "
        "stretch where GDC 4.1121(A) requires 75 percent of a building's "
        "ground floor within 40 feet of the right-of-way in Commercial or "
        "Civic uses: the north side of E Powell between NW Miller and NE "
        "Roberts, N Main between E Powell and NE 4th, NE 3rd between N Main "
        "and NE Hood, and the north side of NE 3rd between NE Hood and NE "
        "Kelly. The code names the stretches in words; the RLIS centrelines "
        "are typed by them "
        "(flats/config/areas/or/multnomah/gresham/downtown-first-floor-uses.geojson, "
        "flats.geom.first_floor_uses). Answered per Downtown lot from its "
        "street lines: True at any point on a named stretch (from the north "
        "side where only that side is named), False when every street line "
        "reads another traced centreline, unanswered -- out of GREEN -- where "
        "a street line no traced centreline explains lies near a named stretch.",
        evidence="GDC 4.1121(A) named stretches, typed onto RLIS centrelines, against the lot's s4 street lines",
        assume=None,
    ),
    ConditionDef(
        "hillsboro_active_use_street",
        "site_fact",
        "A street line of the Hillsboro lot abuts, at any point, a South "
        "Hillsboro Active Use Street as Figure 12.65.930-A draws it, traced "
        "2026-11-04 onto the RLIS centrelines "
        "(flats/config/areas/or/washington/hillsboro/active-use-streets.geojson, "
        "flats.geom.active_use). The figure illustrates the street type and "
        "location (12.65.030.B.2); the final street is set at the PUD. Steph "
        "2026-11-04: green with a flag -- the fact moves no colour; it only "
        "carries the flag (HILLSBORO-ACTIVE-USE-MAP-ILLUSTRATIVE), below the "
        "yellow line.",
        evidence="Hillsboro CDC Figure 12.65.930-A (PDF page 889), traced onto RLIS centrelines, against the lot's s4 street lines",
        assume=None,
    ),
    ConditionDef(
        "hillsboro_active_use_1",
        "site_fact",
        "Every street line of the Hillsboro lot is on an Active Use 1 Street "
        "of Figure 12.65.930-A, so 12.65.850 holds the lot to Table "
        "12.65.850-1's Active Use 1 row (a 75% minimum property line "
        "coverage within 10 feet) on every street. False where no street line "
        "touches a traced Active Use Street; unanswered -- out of GREEN -- "
        "where the lot touches one but not on every street line alike (an "
        "Active Use corner with an ordinary street or the other Active Use "
        "type), since the coverage is owed on the Active Use frontage alone "
        "(flats.geom.active_use).",
        evidence="Hillsboro CDC Figure 12.65.930-A (PDF page 889), traced onto RLIS centrelines, against the lot's s4 street lines",
        assume=None,
    ),
    ConditionDef(
        "hillsboro_active_use_2",
        "site_fact",
        "Every street line of the Hillsboro lot is on an Active Use 2 Street "
        "of Figure 12.65.930-A (the figure's Active Use 2A traced as Active "
        "Use 2), so 12.65.850 holds the lot to Table 12.65.850-1's Active Use "
        "2 row (a 70% minimum property line coverage within 15 feet) on every "
        "street. False where no street line touches a traced Active Use "
        "Street; unanswered -- out of GREEN -- where the lot touches one but "
        "not on every street line alike (flats.geom.active_use).",
        evidence="Hillsboro CDC Figure 12.65.930-A (PDF page 889), traced onto RLIS centrelines, against the lot's s4 street lines",
        assume=None,
    ),
    ConditionDef(
        "beaverton_active_frontage",
        "site_fact",
        "Every street line of the Beaverton Downtown lot is on a street of "
        "Figure 70.20.10.6.2 (Active Frontage Design Map), Type A or Type B, "
        "or the lot is an Area C tax lot (70.20.10.6.D.4.a), so its street "
        "facade must meet the Active Ground Floor Design: at least the "
        "Residential design's 12 feet floor to floor (S2.c, "
        "70.20.10.txt#L415, D.3 L491). Traced 2026-11-13 onto the RLIS "
        "centrelines (flats/config/areas/or/washington/beaverton/"
        "active-frontage-design.geojson, flats.geom.active_frontage). False "
        "where every street line and the lot's outline stand clear of every "
        "mapped line by 60 ft; unanswered -- out of GREEN -- on a mapped and "
        "an unmapped street, near a traced line's end, or on an Area D tax "
        "lot (D.4.b: Type A only once the SW Millikan Way extension is "
        "dedicated).",
        evidence="Beaverton BDC Figure 70.20.10.6.2 (PDF page 612), traced onto RLIS centrelines, against the lot's s4 street lines and outline",
        assume=None,
    ),
    ConditionDef(
        "beaverton_type_a_frontage",
        "site_fact",
        "Every street line of the Beaverton Downtown lot is on a street of "
        "Figure 70.20.10.6.2 and at least one is a Type A frontage, or the "
        "lot is an Area C tax lot (70.20.10.6.D.4.a), so the building facade "
        "must meet the Non-residential Active Ground Floor Design, whose "
        "S1.a asks a ground floor at least 16 feet floor to floor "
        "(70.20.10.txt#L377-L378, L486-L496). Read with "
        "beaverton_active_frontage from the trace of 2026-11-13 "
        "(flats.geom.active_frontage): False wherever that is False or the "
        "lot's mapped lines are all Type B; unanswered where it is.",
        evidence="Beaverton BDC Figure 70.20.10.6.2 (PDF page 612), traced onto RLIS centrelines, against the lot's s4 street lines and outline",
        assume=None,
    ),
    ConditionDef(
        "washington_county_411_buffer",
        "site_fact",
        "Washington County's Section 411 screening and buffering adds a "
        "setback to the side and rear yards of a North Bethany R-9 NB or "
        "R-24 NB lot. 304-7.2 B(8) and 306-7.2 B(5) (by 390-9.6 and "
        "390-11.6) say additional setbacks may be required under 411, and "
        "411 reaches every development permit that is not Middle Housing "
        "(411-1.2, 411-1.3); the pod there is Attached Dwelling Units, not "
        "Middle Housing. The 411-5 matrix names no North Bethany district, "
        "so the lot falls to its Other row, \"to be determined by review "
        "authority\" (cdc.411.screening-buffering.txt#L129-L130), and the "
        "width is a number nobody has printed. Held out of GREEN until it "
        "is known (FOLLOWUPS 105 round 4).",
        evidence="the Review Authority's buffer for the North Bethany districts -- not printed in CDC 411-5",
        assume=None,
    ),
    # washington_to_parking_landscape_unmeasured (CDC 431-6.2 B(4)(b), 10% of the
    # parking area landscaped) held every TO lot 2026-12-09 to 2026-12-10; Steph
    # 2026-12-10 ruled it designed into the plan, like the planted strip
    # (rulings.yaml 2026-12-10-washco-to-parking-landscaping-designed-in), so it
    # holds nothing and is retired.
    ConditionDef(
        "washington_to_parking_street_corner_unmeasured",
        "site_fact",
        "Washington County CDC 431-6.1 B(3), in every transit oriented "
        "district: \"Parking lots, garages, including garages serving "
        "residential uses, and parking structures shall not be located within "
        "40 feet of a street corner\" (cdc.431.transit-design.txt#L764-L767). "
        "The pod's court is a parking lot in the county's words (rulings.yaml "
        "2026-12-05-washco-parking-lot-definition), and the street corner is "
        "where the extended road-surface edges of two streets meet (418-3). "
        "Nothing measures the drawn court from the nearest street corner -- "
        "on a corner lot, or beside a narrow one -- so the lot is held out of "
        "GREEN until something does.",
        evidence="the drawn court against the street corners of the RLIS centrelines -- not measured",
        assume=None,
    ),
    ConditionDef(
        "hillsboro_center_core",
        "site_fact",
        "The MU-VTC lot lies inside South Hillsboro's Town Center or Village "
        "Center Core Area (12.65.030.A), where Table 12.24.360-1 asks a "
        "residential building of 3 stories and a minimum FAR of 0.5, against 2 "
        "stories and 0.4 outside. The cores are placed only by Figure "
        "12.65.930-A, which 'illustrate[s] the size, location and orientation "
        "of these areas'; the final boundary is set at the PUD. Traced from the "
        "figure (Steph 2026-11-04, rulings.yaml "
        "2026-11-04-south-hillsboro-centre-cores-traced); a lot the traced "
        "line cuts is unanswered.",
        evidence=(
            "Hillsboro CDC Figure 12.65.930-A (PDF page 889), the stippled core "
            "areas traced and snapped to RLIS centrelines -- held as Hillsboro's "
            "drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "hillsboro_far_residential_uncounted",
        "site_fact",
        "The pod's floor area does NOT count toward the MU-VTC zone's minimum "
        "floor area ratio, so the stated minimum is not the standard the lot "
        "is held to (True is the qualifier reaching the lot; False lets the "
        "stated 0.4 / 0.5 stand). 12.65.150.A: 'Mixed use buildings and free standing "
        "residential buildings within an approved PUD in the MU-VTC zone may "
        "be included in the FAR calculation', in a code whose minimum FAR is "
        "'intended to achieve an increased intensity of non-residential "
        "development' (12.50.150.A). Whether a free-standing four-unit building "
        "counts outside an approved PUD -- and whether the lot lies in one -- "
        "is not held: a doubt, so the minimum FAR is never certified unanswered.",
        evidence="an approved South Hillsboro PUD covering the lot, or a reading of 12.65.150.A from Steph or Hillsboro Planning",
        assume=None,
    ),
    ConditionDef(
        "no_alley_at_rear",
        "site_fact",
        "No alley runs the lot's whole rear line: the measured negation of "
        "`alley_at_rear`, answered wherever that is. Its own fact rather "
        "than `alley_at_rear` False because it is the trigger of a rule no "
        "number states, which a qualifier may only name on a fact the "
        "registry refuses to assume. Gresham's Springwater THR-SW is the "
        "reader: Table 4.1508 prints the townhouse rear yard only \"With "
        "Alley\" (8 in.; Rear No Alley N/A), and Steph ruled 2026-10-28 that "
        "the code is silent there, not prohibiting (rulings.yaml "
        "2026-10-28-gresham-springwater-no-alley-yellow): True holds such a "
        "lot open by name, YELLOW at best, never GREEN; False lets the "
        "stated rear yard answer it. A lot with an alley along only part of "
        "its rear reads True, the conservative way to be wrong.",
        evidence="quadfit s4 edges: alley_at_rear answered (flats.geom.alley.registry_alley), negated",
        assume=None,
    ),
    ConditionDef(
        "civic_corridor_setback",
        "site_fact",
        "A street lot line of the site is adjacent to a Civic Corridor shown "
        "on Portland Map 130-1, where 33.130.215.B.1.a requires a 10 ft "
        "setback in the commercial zones that otherwise require none. Map "
        "130-1 is not Map 120-1: it draws five stretches (Barbur, Division, "
        "122nd twice, Stark), and a lot on a Civic Corridor that is not one "
        "of them keeps a zero setback. Measured from the city's Civic "
        "Corridor Setbacks layer; answered per lot, true when ANY street line "
        "is on one, which applies 10 ft to every street line -- the tighter "
        "reading of a per-line rule. The envelope then gives back, line by "
        "line, the street lines read surely off every stretch: those take "
        "setback_street_off_corridor_ft (flats/geom/corridor.py off_corridor).",
        evidence="Portland Map 130-1, Civic Corridors with Required Setbacks",
        assume=None,
    ),
    ConditionDef(
        "civic_corridor_setback_all_streets",
        "site_fact",
        "EVERY street lot line of the site is on a Civic Corridor shown on "
        "Portland Map 130-1. The same map that adds a 10 ft minimum also "
        "raises the commercial zones' maximum front setback from 10 ft to 20 "
        "(33.130.215.C.1), and a raised maximum is a loosened standard, so it "
        "cannot hang on `civic_corridor_setback`: that fact is true when ANY "
        "street line is on a stretch, read the liberal way, and would give "
        "the 20 to the side street of a corner lot on Division. True here "
        "needs every street line on a stretch by the street it abuts, at "
        "every point sampled, with the street network in hand "
        "(flats/geom/corridor.py). A corner lot with one line off the "
        "corridor answers False and keeps 10 on every street line -- the "
        "per-line field that would give each line its own maximum is not "
        "built. Unasked, it is unknown, and the 10 binds.",
        evidence="Portland Map 130-1 against every street lot line of the lot, by the street each abuts",
        assume=None,
    ),
    ConditionDef(
        "hillside_or_resource_overlay",
        "site_fact",
        "Some part of the lot lies inside a mapped hillside-risk or resource "
        "overlay. Gresham 7.0420(G)(1)(b) switches its rear roof height limit "
        "OFF where it does -- 'this rear roof height limit standard does not "
        "apply if any portion of the lot is located within the Hillside "
        "Geological Risk Area (HGRO) or Resource Area (RA)' -- which is a "
        "relief running the opposite way from every other overlay in this "
        "registry, where a mapped constraint tightens rather than releases. "
        "Nothing here cuts either boundary against a parcel, so it is assumed "
        "unknown and the step-back binds.",
        evidence="the jurisdiction's hillside and resource overlay boundaries, cut against the lot — neither held",
        assume=None,
    ),
    ConditionDef(
        "on_transit_street",
        "site_fact",
        "The frontage is on a transit street, or is a street lot line inside a "
        "Pedestrian District. Portland's maximum building setbacks apply there "
        "and nowhere else, and note [5] of Table 150-2 turns that into a "
        "relief: 'for frontages where the maximum building setback applies, "
        "there is no minimum setback'. So the frontage that must be built up "
        "to the street is the one released from standing back from it. "
        "Distinct from `civic_corridor`, which is a corridor the code maps to "
        "allow more intensity; this is a street classification carried in the "
        "Transportation System Plan, and nothing here reads either. Assumed "
        "unknown, which leaves the minimum binding.",
        evidence=(
            "Portland's transit street classification and Pedestrian District "
            "map, cut against the frontage — neither held"
        ),
        assume=None,
    ),
    ConditionDef(
        "adjacent_single_story_building",
        "site_fact",
        "An existing single-storey building 20 ft or less in height stands "
        "within 20 ft, measured horizontally, of where this one would. "
        "Fairview 19.30.030(E) makes a taller building step down to it, and "
        "the pod is 26 ft, so on an established street the standard can refuse "
        "the building outright rather than move it. Two things nothing here "
        "holds: the neighbouring structure's height and storey count, and the "
        "horizontal distance between two buildings rather than between a "
        "building and a line. Assumed unknown, which caps the verdict.",
        evidence=(
            "building footprints with heights or storey counts, cut against "
            "the pod's own footprint — no layer held records either"
        ),
        assume=None,
    ),
    ConditionDef(
        "airport_imaginary_surface_unmeasured",
        "site_fact",
        "The pod's roof would rise into an airport's imaginary surfaces, which "
        "a city airport overlay forbids outright. Wood Village 410.070(A): "
        "\"no structure shall penetrate into the Airport Imaginary Surfaces\" "
        "of Troutdale Airport, the lowest of which over the city is the "
        "horizontal plane 150 ft above the airport elevation (410.030(F)). "
        "Ground in the Town Center stands within a few tens of feet of that "
        "plane on the 10 m elevation model, so a two-storey roof can reach it. "
        "Three things nothing here holds: the Port of Portland's Master Height "
        "Restriction Map the overlay is drawn from (410.010), the runway's "
        "class (which sets 5,000 or 10,000 ft arcs), and the airport elevation "
        "the code names but does not print. Assumed unknown, which caps the "
        "verdict.",
        evidence=(
            "the Port of Portland Master Height Restriction Map for Troutdale "
            "Airport, or the runway ends, class and airport elevation, cut "
            "against ground elevation plus the pod's height"
        ),
        assume=None,
    ),
    ConditionDef(
        "established_residential_area",
        "site_fact",
        "The lot sits in an area platted before a stated date, and an existing "
        "single-unit dwelling stands close enough to set this building's front "
        "setback from its own. Fairview 19.30.030(D) is the case and it is the "
        "sharpest one in the corpus: in areas platted before 17 November 2001 "
        "the front setback must come within five feet of the nearest "
        "single-unit dwelling's on the same street, floored at 10 feet and "
        "capped at 40. The zone table's 10 is therefore the loosest end of a "
        "range four times as deep, and which end applies is decided by a "
        "neighbour's building. Two facts nothing here holds: the plat date of "
        "the subdivision, and the front setback of the nearest existing "
        "dwelling. Assumed unknown, which caps the verdict rather than letting "
        "the table's minimum certify a depth the street may not allow.",
        evidence=(
            "recorded plat dates by subdivision, and building footprints "
            "measured to the front lot line — neither held"
        ),
        assume=None,
    ),
    ConditionDef(
        "inside_urban_service_district",
        "site_fact",
        "The parcel is unincorporated county land inside an urban service "
        "district boundary. OAR 660-046-0020(8) makes such land part of a "
        "Large City (\"Sufficient urban services means areas that are within "
        "an urban service district boundary\"), so OAR 660-046-0220(2)(a)(B) "
        "caps a quadplex's minimum lot size there: no more than 7,000 sq ft "
        "where the detached house's minimum is 7,000 or less. Multnomah "
        "County's LR-5, LR-7 and MR-4 ask 4,500, 5,000 and 4,000 sq ft a "
        "unit (MCC 39.4830(C), 39.4862(C), 39.4990(C)). Outside the boundary "
        "the county's own figure stands. A relief: unknown or outside keeps "
        "the county's minimum.",
        evidence=(
            "Gresham's Urban Services Boundary, Comprehensive Plan Vol. 2 "
            "Appendix B Map AB-1 (rev. 04/2025), traced to its inside edge, "
            "plus the Table 1 tax lots -- held as Multnomah County's "
            "drawn_areas (FOLLOWUPS 257)"
        ),
        assume=None,
    ),
    ConditionDef(
        "inside_mapped_use_area",
        "site_fact",
        "The parcel lies inside a boundary the code draws INSIDE a zone to "
        "turn a use on or off. Gresham allows a plex in the Downtown "
        "Commercial Core only \"north of NE 8th Street\", which is not an "
        "overlay, not a plan district and not on the zoning map -- it is one "
        "sentence in a table note, and it decides the use outright for every "
        "lot on the wrong side of it. Distinct from `civic_corridor`, which "
        "relaxes a dimension along a mapped corridor, and from "
        "`site_specific_limitation`, which attaches to one parcel because of "
        "its own history. Assumed unknown, so a use the area switches ON "
        "stays off. Measured only where a layer draws the area "
        "(`drawn_areas`, :mod:`flats.geom.drawn`) or its map code is the "
        "area (an alias ruling's `observes`).",
        evidence=(
            "the boundary the citing rule names, cut against the parcel -- held "
            "only where a layer's drawn_areas traces it"
        ),
        assume=None,
    ),
    ConditionDef(
        "narrow_frontage",
        "site_fact",
        "The lot's street frontage is at or below the figure the CITING rule "
        "names, the way `low_rise` asserts the pod clears whichever height a "
        "table steps at. Gresham's Downtown note reaches only lots with "
        "\"70 feet of street frontage or less\" -- a carve-out for the small "
        "legacy lot, and the whole reason a plex is allowed in the Commercial "
        "Core at all. It is a maximum, so it is the mirror of "
        "`min_frontage_ft` and cannot be folded into it: one says the lot is "
        "big enough to build on, the other says it is small enough to "
        "qualify. Assumed unknown, which keeps the narrow-lot permission "
        "shut rather than opening it on a measurement nobody took.",
        evidence="the parcel's street frontage against the cited threshold — the frontage measurement is not built",
        assume=None,
    ),
    ConditionDef(
        "abuts_nonresidential_zone",
        "site_fact",
        "Every lot line that is not a street lot line abuts a commercial, "
        "employment, industrial, open-space or central-residential zone. "
        "Portland's commercial zones require no setback at all from such a "
        "line and 10 feet from a line abutting anything more residential, so "
        "the same building is legal against one neighbour and illegal against "
        "the next. Assumed unknown, which leaves the 10 feet binding: reading "
        "it the other way is how a lot with a house behind it screens as "
        "buildable to its own rear lot line.",
        evidence="the zoning layer, read at the neighbouring parcels rather than at this one",
        assume=None,
    ),
    ConditionDef(
        "abuts_side_yard",
        "site_fact",
        "The lot's side lot line adjoins the SIDE yard of the neighbour "
        "rather than the neighbour's rear yard. Troutdale asks seven and a "
        "half feet of a two-storey building along a side lot line that "
        "adjoins another side yard and fifteen along one that adjoins a rear "
        "yard, which is the neighbouring lot's ORIENTATION rather than its "
        "zoning -- a different unmeasured fact from "
        "`abuts_nonresidential_zone`, and one the zoning layer cannot answer "
        "at all. Assumed unknown, which leaves the fifteen binding: a lot at "
        "the end of a row, backing onto the rear of the lots on the "
        "perpendicular street, is exactly the case the larger number is "
        "written for, and it is not visible from the parcel record.",
        evidence=(
            "the neighbouring lots' front lot lines, read against this lot's "
            "side lot line -- none held"
        ),
        assume=None,
    ),
    ConditionDef(
        "flag_lot",
        "site_fact",
        "Reaches the street by a pole, so frontage and access are measured "
        "differently and the buildable area is the flag, not the parcel.",
        evidence="parcel geometry — pole detection in flats.geom",
        assume=False,
    ),
    ConditionDef(
        "middle_housing_child_lot",
        "site_fact",
        "One of the lots a duplex, triplex, fourplex or cottage cluster was "
        "divided onto under a middle housing land division. Happy Valley "
        "prints the consequence in the note over all three of its residential "
        "use tables: those buildings \"are not permitted on a child lot\", "
        "because the code already counted them against the parent. A screen "
        "that cannot tell a child lot from an ordinary one would offer a "
        "fourplex on a parcel whose fourplex is already built next door. "
        "Assumed false, unlike most facts here. Middle housing land divisions "
        "date from 2022 and are a small share of any county's lots, so "
        "assuming every parcel might be one would hold a whole jurisdiction "
        "at UNKNOWN for a condition almost none of them have; and the answer "
        "is in the plat record rather than out of reach forever. An assumed "
        "answer is still visible -- it comes back as FACT_ASSUMED against "
        "the check it settles.",
        evidence="plat records — the child lots of a middle housing land division",
        assume=False,
    ),
    ConditionDef(
        "through_lot",
        "site_fact",
        "Street on two opposite sides. Gresham states the consequence plainly "
        "-- \"for double frontage lots, each street frontage shall be "
        "considered a front yard\" -- which turns the rear setback into a "
        "second front one and takes the depth a rear-court pod parks in. "
        "Assumed unknown, because the two ways of being wrong are not "
        "symmetric: treating a through lot as an ordinary one is how a lot "
        "with no room for the pod screens as buildable.",
        evidence="parcel geometry against the street centreline layer -- opposite frontages",
        assume=None,
    ),
    ConditionDef(
        "abuts_accessway",
        "site_fact",
        "A lot line abuts an accessway rather than a road, and the code counts "
        "it as a front lot line. Clackamas County's Table 315-3 note 15 says "
        "so in six words -- \"frontage on an accessway shall be considered a "
        "front lot line\" -- which turns a 5 ft side into a 10 ft front on "
        "whichever face it lands, and an accessway is not a street, so nothing "
        "in a street layer answers it. Same shape as the through lot and the "
        "same asymmetry: reading an accessway frontage as an ordinary side is "
        "how a lot with no room for the pod screens as buildable.",
        evidence="jurisdiction accessway / private-lane layer -- none held",
        assume=None,
    ),
    ConditionDef(
        "sidewalk_easement",
        "site_fact",
        "Sidewalk access is carried by an easement rather than by the "
        "right-of-way. Gresham then measures the setback from the easement "
        "line nearest the building rather than from the property line, which "
        "moves the whole envelope back by however wide the easement is.",
        evidence="jurisdiction recorded-easement layer -- none held",
        assume=None,
    ),
    ConditionDef(
        "access_easement",
        "site_fact",
        "A vehicular or pedestrian access easement crosses the lot, and the "
        "code measures the setback from its line rather than from the "
        "property line. Wilsonville's Table 8A note K does exactly that for "
        "the front setback in the Frog Pond neighborhoods, which starts the "
        "envelope somewhere inside the lot -- how far inside depends on an "
        "easement nothing here holds. Distinct from the sidewalk easement: "
        "that one carries a footpath at the frontage, this one can run "
        "anywhere and carries vehicles.",
        evidence="jurisdiction recorded-easement layer -- none held",
        assume=None,
    ),
    ConditionDef(
        "split_zone",
        "site_fact",
        "The lot carries more than one base zone. Lake Oswego's use table "
        "stamps its R-3 and R-0 columns \"if lot has multiple zones, e.g., "
        "R-0/EC, see LOC 50.02.002.2.e\", and what that section does is apply "
        "each zone to the part of the lot it covers -- so the pod is bound by "
        "whichever zone it sits in, and the buildable area is a fraction of "
        "the lot rather than the lot. Every screen here reads one zone per "
        "parcel, which for a split lot is a coin flip nobody is told about.",
        evidence="zoning polygons intersected against the parcel -- more than one hit",
        assume=None,
    ),
    ConditionDef(
        "site_specific_limitation",
        "site_fact",
        "A limitation attached to this parcel in particular rather than to "
        "its zone. Lake Oswego footnotes the R-0 column of both its use table "
        "and its dimensional table with \"site-specific standards, see LOC "
        "50.02.002.2.c\", which is a list of named properties carrying "
        "conditions from past approvals. Nothing here holds that list, and a "
        "parcel on it can be barred from a use its zone permits.",
        evidence="the jurisdiction's site-specific conditions list, keyed by parcel",
        assume=None,
    ),
    ConditionDef(
        "net_developable_area",
        "site_fact",
        "How much of the lot counts toward a density calculation once "
        "sensitive lands, right-of-way dedications and the rest are taken "
        "out. Minimum density is computed on it -- Lake Oswego asks a "
        "subdivision for 80 percent of the theoretical yield in R-7.5, R-5 "
        "and R-3, and 20 units per acre in R-0 -- so a four-unit plat on land "
        "that could hold six is short of the floor rather than over a "
        "ceiling. The lot's own square footage is an upper bound on it and "
        "nothing more: the deductions are a survey, not an attribute.",
        evidence="constrained-lands layers deducted from the parcel -- none held",
        assume=None,
    ),
    ConditionDef(
        "utility_easement",
        "site_fact",
        "A recorded public utility easement crosses the buildable area. "
        "Oregon City prints \"public utility easements may supersede the "
        "minimum setback\" under every dimensional table in Title 17, which "
        "makes the table's setback a floor rather than the answer: the "
        "easement can push the building further in and nothing in the zoning "
        "text says by how much. Assumed unknown, because a lot screened as if "
        "no easement existed is the one way this footnote produces a GREEN "
        "that a surveyor would not.",
        evidence="county recorded-easement layer -- none held",
        assume=None,
    ),
    ConditionDef(
        "abuts_residential_zone",
        "site_fact",
        "The site shares a boundary with a residential zone, looked at from "
        "outside one. Every commercial and mixed-use chapter of Oregon City's "
        "Title 17 states its setbacks twice over on this one hinge -- "
        "\"Minimum required setbacks if not abutting a residential zone: "
        "None\" against twenty feet where it does -- and the same sentence "
        "recurs across the corpus wherever a code lets a commercial building "
        "come to its own lot line but not to a neighbour's. Held apart from "
        "`abuts_lower_density_zone`, which asks about intensity between two "
        "residential districts and answers a different question: this one "
        "turns on which side of the residential/non-residential line the "
        "neighbour sits, and a zone can be denser than ours and still trip "
        "it.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "abuts_lower_density_zone",
        "site_fact",
        "The site shares a boundary with a less intense residential zone. "
        "Codes buy the neighbours a buffer with it -- Oregon City requires a "
        "ten-foot landscaped yard on the side abutting R-10, R-8 or R-6 -- so "
        "the setback that binds is not the one in the row for this zone.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "abuts_commercial_zone",
        "site_fact",
        "A lot line that is not a street lot line abuts a commercial zone. "
        "King City 16.124.110 C asks a multi-family property for five feet of "
        "buffer beside a single-family zone (C.2, `abuts_lower_density_zone`) "
        "and ten beside a commercial one (C.3), so the two neighbours are two "
        "facts. True when ANY line has such a zone across it. Assumed "
        "unknown, which leaves the ten feet binding.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    # Washington County's Screening and Buffering Matrix (CDC 411-5) splits
    # the neighbouring districts into six columns, and each subject row
    # prints its own buffer type per column. The NMU and CCMU rows fit the
    # three facts above; the TO:R24-40 / TO:BUS row (5 4 4 0 0 1) and the
    # TO:R40-80 row (6 6 6 5 4 0) do not -- they owe nothing beside their own
    # column and a buffer beside TO:R40-80 or IND -- so they read the columns
    # themselves (lane washco-transit-431, 2026-12-09). Each is an any-line
    # fact: one line with such a district across it settles True.
    ConditionDef(
        "washington_411_beside_r5_r6",
        "site_fact",
        "A lot line that is not a street lot line has Washington County's "
        "R-5 or R-6 district across it: the first column of the CDC 411-5 "
        "Screening and Buffering Matrix, and the \"existing R-5 or R-6 "
        "neighborhood\" of 431-8.2 B to G, where a transit oriented "
        "district owes its widest buffer and, in TO:R24-40, keeps new homes "
        "within 100 feet to 35 feet. True when ANY line has one across it.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "washington_411_beside_residential",
        "site_fact",
        "A lot line that is not a street lot line has one of the first three "
        "columns of Washington County's CDC 411-5 matrix across it: R-5, R-6, "
        "R-9, R-15, TO:R9-12, R-24, R-25+ or TO:R12-18 -- the residential "
        "districts the TO:R24-40, TO:BUS and TO:R40-80 rows buffer at type 4 "
        "or more. Unlike `abuts_residential_zone` it leaves out TO:R18-24, "
        "TO:R24-40 and TO:R40-80, which the matrix files with the commercial "
        "and employment districts. True when ANY line has one across it.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "washington_411_beside_column_4",
        "site_fact",
        "A lot line that is not a street lot line has the fourth column of "
        "Washington County's CDC 411-5 matrix across it: NC, OC, TO:R18-24 "
        "or NMU. True when ANY line has one across it.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "washington_411_beside_column_5",
        "site_fact",
        "A lot line that is not a street lot line has the fifth column of "
        "Washington County's CDC 411-5 matrix across it: CBD, GC, TO:BUS, "
        "TO:RC, TO:R24-40 or CCMU. True when ANY line has one across it.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "washington_411_beside_column_6",
        "site_fact",
        "A lot line that is not a street lot line has the sixth column of "
        "Washington County's CDC 411-5 matrix across it: IND, TO:EMP or "
        "TO:R40-80. True when ANY line has one across it.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "abuts_industrial_zone",
        "site_fact",
        "A lot line that is not a street lot line abuts an industrial zone. "
        "Forest Grove's buffer matrix (FGDC 17.8.425, Tables 8-2 and 8-3) "
        "asks a four-unit project for ten feet beside a commercial or "
        "institutional zone and twenty-five beside an industrial one, so the "
        "two neighbours are two facts, the way King City's single-family and "
        "commercial neighbours are. True when ANY line has such a zone across "
        "it. Assumed unknown, which leaves the twenty-five feet binding.",
        evidence="jurisdiction zoning polygons, adjacency on the shared edge",
        assume=None,
    ),
    ConditionDef(
        "faces_residential_zone_across_street",
        "site_fact",
        "A STREET lot line has a residential zone on the far side of the "
        "street. Portland's CM2, CM3, CE and CX zones state no street setback "
        "except two: 10 ft on a Map 130-1 corridor, and 5 ft (a building "
        "entirely in residential use) \"from a street lot line facing an RF "
        "through RM2 or RMP zone\" across a local service street "
        "(33.130.215.B.1.b). A rule about one street line, so it is read and "
        "applied PER LINE and never answered for the lot: the zone's street "
        "setback is 5 on every street line (the tight reading, since neither "
        "the street's Transportation System Plan class nor the transit-street "
        "exception is held), and the envelope gives back the plain \"none\" "
        "row -- setback_street_across_nonresidential_ft -- only to a line off "
        "every corridor stretch whose five rays across the street all found a "
        "lot of this city in a zone the code does not name. The layer's "
        "`neighbours:` block holds which codes are which.",
        evidence=(
            "quadfit s4 street_across_json: per street edge, the zone of the "
            "first private lot a ray square to the edge enters beyond the "
            "right-of-way (Lot Analysis/quadfit/s4_edges.py street_across)"
        ),
        assume=None,
    ),
    ConditionDef(
        "abuts_park",
        "site_fact",
        "A lot line that is not a street lot line has a park across it, "
        "whatever the park is zoned. Troutdale's mixed-use table (3.230.A) "
        "gives an MU-3 lot 20 feet against a residential district, none "
        "against a non-residential one and 10 feet \"when abutting a park "
        "(regardless of zoning district)\" -- so a park zoned commercial, or "
        "open space, is not the zero its zone would give. ANY line settles "
        "it True; False needs every non-street line read with no park "
        "across it. Which kinds of open land are a park is the code's own "
        "definition, held per layer (`parks:`), not ORCA's.",
        evidence=(
            "Metro RLIS ORCA unit polygons (LAND/orca.shp, UNITTYPE), sampled "
            "across each non-street lot line by quadfit's s4 (park_across_json)"
        ),
        assume=None,
    ),
    ConditionDef(
        "protected_water_feature",
        "site_fact",
        "A stream, wetland or water body whose vegetated corridor eats the "
        "buildable area. The corridor is measured from the feature and runs to "
        "fifty feet and beyond on slopes, which can exceed every setback in "
        "the zone put together.",
        evidence="jurisdiction natural-resource overlay -- none held",
        assume=None,
    ),
    ConditionDef(
        "constrained_sites_overlay",
        "site_fact",
        "Some part of the lot carries Portland's Constrained Sites overlay, "
        "the \"z\" on the zoning map (PCC 33.418). The city lays it over R20 "
        "through R2.5 lots touching an environmental zone, the flood hazard "
        "area, the floodway, a mapped landslide hazard, the 1998 wildfire "
        "map, an industrial sanctuary or the airport's 68 DNL noise contour "
        "(33.418.030), and 33.418.040 then switches off the triplex and "
        "fourplex allowance. The state's middle housing law leaves that "
        "standing: ORS 197A.420(5)(b) lets a city \"regulate middle housing "
        "to comply with protective measures adopted pursuant to statewide "
        "land use planning goals\", which is the purpose 33.418.010 states.",
        evidence=(
            "Portland zoning map OVRLY letters, any part of the lot inside a "
            "\"z\" polygon (quadfit s2 has_z_overlay)"
        ),
        assume=None,
    ),
    ConditionDef(
        "willamette_greenway_zone",
        "site_fact",
        "Some part of the lot is in a city's Willamette Greenway. Milwaukie's "
        "Willamette Greenway Zone, the WG on the city's Zoning Map (MMC "
        "19.401): there \"all land use "
        "actions and any change or intensification of use, or development "
        "permitted in the underlying zone, are conditional uses\" (19.401.3), "
        "and none of the thirteen exemptions in 19.401.5.B is a new dwelling. "
        "Oregon City's Willamette River Greenway Overlay District, the WRG "
        "(OCMC 17.48): \"A Willamette River Greenway permit shall be required "
        "for all developments\" (17.48.050), none of whose exceptions is a new "
        "dwelling, decided on the considerations of 17.48.080; since Steph "
        "2026-12-12 Oregon City closes no use on it and the lot is a closer "
        "look (RESOURCE-PERMIT oregon_city_greenway). "
        "Statewide Goal 15 is what the zone implements, so the state's middle "
        "housing law leaves it standing (ORS 197A.420(5)(b)).",
        evidence=(
            "Milwaukie Zoning Map WG boundary (quadfit s5o "
            "ovl_milwaukie_greenway) or Oregon City's Willamette River "
            "Greenway layer (ovl_oregon_city_greenway), any part of the lot "
            "inside it"
        ),
        assume=None,
    ),
    ConditionDef(
        "north_of_marine_drive",
        "site_fact",
        "The lot lies north of NE Marine Drive, between the road and the "
        "south bank of the Columbia River. Gresham Table 4.0130's height "
        "cell carries note 12 -- \"Also see Section 10.1100 for shoreline "
        "height standards\" -- and 10.1102 is not a setback or a corridor: "
        "on that land a new structure may not exceed \"a height equivalent "
        "to an elevation of three feet above the elevation of that portion "
        "of the Marine Drive roadway which abuts the development site\". "
        "Three feet above the road, not thirty-five above grade. A 26 ft "
        "pod clears it only where the site sits some twenty-three feet "
        "below the roadway, which is a survey question and not a zoning "
        "one. Narrow and real: Gresham holds fourteen lots above lat "
        "45.5555 and every one is addressed on NE Marine Dr, so the "
        "question of which SIDE of it they sit on is the whole fact -- "
        "an address on a road does not say which side. On the run of "
        "2026-09-02 thirteen are red and one is in review, so nothing "
        "green rides on the answer today.",
        evidence=(
            "the Marine Drive centerline against the parcel -- held as Gresham's "
            "drawn_areas, the land north of the RLIS centerline"
        ),
        assume=None,
    ),
    ConditionDef(
        "rockwood_design_district",
        "site_fact",
        "The lot lies inside Gresham's Rockwood Design District. There the "
        "front setbacks come from Section 7.0512.A.2 rather than from the "
        "zone's own table (Table 4.0400, line 480). The district is a layer "
        "the city publishes apart from its zoning (Planning MapServer layer "
        "11, Design Districts, Name = Rockwood), so a lot outside it is "
        "settled by the zone's table and a lot inside it keeps the hold.",
        evidence=(
            "Gresham's Design Districts layer, Name = Rockwood -- held as "
            "Gresham's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "sandy_bornstedt_village",
        "site_fact",
        "The lot lies inside Sandy's Bornstedt Village Overlay (SDC 17.54), "
        "whose boundary is the hatched 'S' area on the City of Sandy Zoning "
        "Map (17.54.00 E, 17.54.60) and nothing else: row houses there owe "
        "the overlay's lot widths (17.54.80 -- 30 ft average in R-1, 20 ft "
        "in R-2 and R-3, 20 ft at the building line). The city publishes no "
        "layer; the line is traced from the 2026 zoning map.",
        evidence=(
            "the 2026 Sandy zoning map traced and registered to the county "
            "taxlots -- held as Sandy's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "troutdale_town_center",
        "site_fact",
        "The lot lies inside Troutdale's Town Center Overlay District. The "
        "city's residential tables print two extra columns for it, MDR (TC) "
        "and HDR (TC) (TDC 3.120, 3.130), and the zoning layer carries only "
        "MDR and HDR, so which column a lot is measured against is this "
        "fact. HDR (TC) permits the quadplex that HDR refuses; both TC "
        "columns put a 20 ft front yard on a lot whose driveway comes off "
        "the front. The district is a layer the city publishes apart from "
        "its zoning (City_GIS MapServer layer 78, Town Center).",
        evidence=(
            "Troutdale's Town Center layer -- held as Troutdale's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "troutdale_airport_surface",
        "site_fact",
        "The pod would reach one of Troutdale Airport's imaginary surfaces "
        "on this lot. TDC 4.114.A: \"no structure shall penetrate into the "
        "airport imaginary surfaces as defined in Section 1.030\", and the "
        "Airport Landing Field overlay takes in all the land beneath them "
        "(4.110). Inside the arcs the horizontal surface is 150 ft above the "
        "airport (188.9 ft), and beyond it the conical surface climbs 20:1, "
        "so a two-storey building on Troutdale's hills reaches them. The "
        "ground is traced from the FAA's runway ends and the USGS 3DEP "
        "elevation model on the visual-runway reading of 1.030 (Steph's "
        "ruling 2026-11-30: 14 CFR 77.3's meaning of a visual runway, as "
        "the FAA's circling-only approach and the Port's B-II-Visual plan "
        "show; the city's Airport Approach and Clear Zone Map is not held). "
        "Nothing measures the pad's own elevation against the surface, so a "
        "lot inside or cut by the line is held, never failed.",
        evidence=(
            "TDC 1.030 surfaces over the FAA runway and the 3DEP ground -- "
            "held as Troutdale's drawn_areas airport_surface"
        ),
        assume=None,
    ),
    ConditionDef(
        "hillsboro_downtown_plan_district",
        "site_fact",
        "The lot lies inside Hillsboro's Downtown Plan District, whose "
        "boundary is Figure 12.61.200-A and nothing else (CDC 12.61.200). The "
        "SCR-LD, SCR-MD and SCR-HD zones lie both inside and outside it, as "
        "does R-7 and MR-1 ground the traced line takes in though 12.61.200's "
        "zone list leaves them out (Steph 2026-11-14: the roof rule reaches "
        "every lot inside the line, whatever its zoning), and "
        "inside it 12.61.800 binds new residential construction to a pitched "
        "roof (\"Flat roofs are not permitted as the primary roof form\", "
        "4/12 hipped, 6/12 gabled), which the flat-roofed pod fails. The city "
        "publishes no plan-district layer (Community_Development FeatureServer "
        "holds zoning, natural resources and the comprehensive plan only, "
        "checked 2026-11-10), so the figure is traced as Hillsboro's "
        "drawn_areas (2026-11-11); a lot the traced line cuts is unanswered "
        "and stays off GREEN on it.",
        evidence=(
            "Figure 12.61.200-A, Downtown Plan District Boundaries -- held as "
            "Hillsboro's drawn_areas downtown_plan_district"
        ),
        assume=None,
    ),
    ConditionDef(
        "fairview_outside_storefront_district",
        "site_fact",
        "The lot lies in Fairview's Town Center Commercial (TCC) zone OUTSIDE "
        "its Halsey Street storefront district, a subarea whose boundary is "
        "Figure 19.65.030(B) and nothing else (FMC 19.65.030(A)-(B)). Inside "
        "the district residential uses are permitted only as part of a mixed "
        "use development (19.65.030(D)(1)); outside it Table 19.65.020(A) row "
        "1.h permits Quadplexes outright. The city publishes no layer; the "
        "area is the figure's unshaded ground within its frame, traced, so a "
        "lot beyond the frame reads False.",
        evidence=(
            "Figure 19.65.030(B) traced and registered to the taxlots -- held "
            "as Fairview's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "sunnyside_village_resource_protection",
        "site_fact",
        "The lot lies inside a Resource Protection Area of the Sunnyside "
        "Village Plan (Comprehensive Plan Map 10-SV-1, the successor of the "
        "Map X-SV-1 that ZDO 1002.09 names). In the VR-4/5 and VR-5/7 "
        "districts a dwelling there needs a Type I review and its buildings "
        "and yards must fit a 5,000 sq ft disturbed area, which nothing here "
        "measures, so a lot inside is held open. The county publishes no "
        "layer; the areas are traced from the map's own vector drawing.",
        evidence=(
            "Map 10-SV-1's Resource Protection clipping paths, registered to "
            "the county road centrelines -- held as the county's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "fuller_road_station_community",
        "site_fact",
        "The lot lies inside the Fuller Road Station Community of "
        "unincorporated Clackamas County (ZDO 1005.09, Comprehensive Plan Map "
        "10-CRC-1), whose local connecting streets are Figure 10-CRC-10's "
        "Type D, an 82 ft right-of-way. The county publishes no layer; the "
        "line is traced from the Station Area Boundary of ZDO Map 1005-1.",
        evidence=(
            "ZDO Map 1005-1 traced and registered to the county road "
            "centrelines -- held as the county's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "gladstone_town_center",
        "site_fact",
        "The lot lies inside the Gladstone Town Center adopted by Ordinance "
        "1539 (2025), whose boundary is a map (Exhibit A, Appendix A) and "
        "nothing else: R-5 takes a 10 ft front and street-side setback "
        "inside it (GMC 17.12.050), and C-2 inside it is the Downtown Core "
        "Overlay (GMC 17.21). The city publishes no layer; the line is "
        "traced from the ordinance map.",
        evidence=(
            "the Ordinance 1539 map traced and registered to the city zoning "
            "layer -- held as Gladstone's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "happy_valley_center_overlay",
        "site_fact",
        "The lot lies inside Happy Valley's Pleasant Valley Neighborhood "
        "Center or Carver Riverfront Center overlay (HVMC 16.36, 16.37), "
        "each drawn only on a code figure. Development there needs a master "
        "plan (16.65: street, corridor, trail and park alignments, 20 percent "
        "useable open space) or, in Carver under five acres, a showing of "
        "compliance with those alignments, none of which is measured here. "
        "Steph 2026-11-30: the answer only carries HAPPY-VALLEY-CENTER-PLAN, "
        "below the yellow line, so no standard leans on it.",
        evidence=(
            "the city's PVNC layer and Figure 16.37.020-1 traced beside the "
            "city's Carver layer -- held as Happy Valley's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "gladstone_parking_exception_area",
        "site_fact",
        "The lot lies inside the Gladstone Town Center or within a quarter "
        "mile of its boundary, where GMC 17.48.010(1)(a)-(b) requires no "
        "off-street parking, 'measured using a straight line'. The city's "
        "Parking Mandate Exception Map is not published; the area is the "
        "traced Town Center grown by 1,320 ft. The third exception area, "
        "half a mile of McLoughlin Boulevard, is not drawn.",
        evidence=(
            "the traced Town Center grown by a quarter mile -- held as "
            "Gladstone's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "troutdale_cfec_parking_area",
        "site_fact",
        "The lot lies inside Troutdale's Town Center Overlay District or "
        "within a quarter mile of its boundary line, where TDC 9.035 "
        "(OAR 660-012-0435, Climate Friendly Areas) requires no off-street "
        "parking. The city's CFEC Parking Delineated Area Map is not "
        "published; the area is the Town Center layer grown by 1,320 ft, "
        "straight line, as 9.035 words it ('from the district boundary "
        "line').",
        evidence=(
            "Troutdale's Town Center layer grown by a quarter mile -- held as "
            "Troutdale's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "tigard_bridgeport_village",
        "site_fact",
        "The lot lies inside Tigard's Bridgeport Village Plan District "
        "(TDC 18.620). The district is zoned MUC, and its own chapter's "
        "standards govern there in a conflict (18.620.020.B): a residential "
        "density floor of 25 units per net acre, a 20 ft maximum front "
        "setback, and parking kept off the street side of the building. "
        "The zoning layer prints only MUC; the city's Community Plan Areas "
        "layer draws the district.",
        evidence=(
            "Tigard's Community Plan Areas layer (Bridgeport Village) -- held "
            "as Tigard's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "north_bethany_special_setbacks",
        "site_fact",
        "The parcel fronts a street segment the North Bethany Special Setbacks "
        "Map marks along the Park Blocks or the Northeast Neighborhood Linear "
        "Park. General Design Element 7 of the North Bethany Subarea Plan "
        "then sets a build-to line -- a front yard of 5 to 15 ft, street side "
        "8 ft, rear 12 ft in R-15 NB and R-24 NB -- which controls over the "
        "district's own yards (CDC 390-3 makes the plan govern). Answered "
        "from the map, traced as Washington County's drawn_areas (FOLLOWUPS "
        "129); a lot a mapped future street runs through, or at a segment's "
        "end, stays unknown.",
        evidence=(
            "The Special Setbacks Map (Map 8) of the North Bethany Subarea "
            "Plan (Washington County), traced 2026-10-30"
        ),
        assume=None,
    ),
    ConditionDef(
        "north_bethany_park_blocks",
        "site_fact",
        "The parcel lies in North Bethany's Park Blocks Area of Special "
        "Concern (ASC 5) where one of its two lot-level rules reaches the "
        "pod: item 4, no vehicle access from the Park Blocks to the "
        "residential property beside them (a lot facing the Park Blocks), or "
        "item 5, no parking lot between the street and the building (a lot "
        "with a street on two opposite sides, where the court behind the "
        "building faces a street). Answered from the ASC 5 outline traced "
        "for FOLLOWUPS 129 and the lots inside it read for FOLLOWUPS 132, as "
        "Washington County's drawn_areas; any other lot in ASC 5 is False, "
        "and a lot the outline cuts stays unknown.",
        evidence=(
            "The Areas of Special Concern map (Map 17) of the North Bethany "
            "Subarea Plan (Washington County), traced 2026-10-30, with the "
            "county taxlots"
        ),
        assume=None,
    ),
    ConditionDef(
        "bethany_asc_1",
        "site_fact",
        "The parcel lies in Area of Special Concern 1 of the Bethany "
        "Community Plan (Central Bethany), where all development must comply "
        "with the conditions of approval of the 1994 Central Bethany Planned "
        "Development and its design guidelines (Exhibit G of R&O 94-104), "
        "which are not held. Steph 2026-10-30: green with a flag below the "
        "yellow line, so the fact moves no colour; it only carries the flag "
        "(BETHANY-ASC1-PD-CONDITIONS). Answered from Map 5 of the plan, "
        "traced as Washington County's drawn_areas (FOLLOWUPS 130); the one "
        "lot the outline cuts is added whole, so it carries the flag too.",
        evidence=(
            "The Areas of Special Concern map (Map 5) of the Bethany Community "
            "Plan (Washington County, September 2026 edition), traced 2026-10-30"
        ),
        assume=None,
    ),
    ConditionDef(
        "bethany_asc_1a",
        "site_fact",
        "The parcel is one of Parcels 1 to 5 of Area of Special Concern 1A of "
        "the Bethany Community Plan, where every development application "
        "goes through the Type III procedure after two public design "
        "workshops (design element 2). Inside an urban growth boundary that "
        "review is GREEN with CLEAR-OBJECTIVE (Steph 2026-10-15); where the "
        "statute does not reach the lot it is YELLOW with REVIEW-CONDITIONS. "
        "Answered from Map 5 of the plan, traced as Washington County's "
        "drawn_areas (FOLLOWUPS 130).",
        evidence=(
            "The Areas of Special Concern map (Map 5) of the Bethany Community "
            "Plan (Washington County, September 2026 edition), traced 2026-10-30"
        ),
        assume=None,
    ),
    ConditionDef(
        "washington_plan_rule_unmeasured",
        "site_fact",
        "The lot lies where a Washington County community plan rule binds a "
        "pod that the screen cannot measure: an access-point cap, shared "
        "access or access bar on a named street (Raleigh Hills ASC S, T and "
        "M; Bull Mountain ASC 1 and the Pacific Highway frontage; Aloha ASC "
        "10; Cedar Hills ASC 6 and 8 and the Willow Creek arterials; Sunset "
        "West ASC 3 on Cornell Road; Metzger - Progress ASC 1 on Oleson Road "
        "and ASC 2 on Hall Boulevard), a park access improved with the lot's "
        "development (Aloha's Winterborne Park), the commercial-strip ASCs' "
        "Type 1 landscape buffer (CDC 411, not stored), conditions of an old "
        "case (Raleigh Hills ASC U), an outline whose letter or rule the plan "
        "does not give, East Hillsboro's Reedville and Tualatin Valley Highway "
        "subareas (the city of Hillsboro's development standards, not held), "
        "or a pedestrian connectivity facility built with the lot's "
        "development. Answered from the plans' Areas of Special Concern and "
        "Pedestrian Connectivity maps, traced as Washington County's "
        "drawn_areas (FOLLOWUPS 109 chunks 7 and 8, FOLLOWUPS 135 chunk 6 "
        "re-read); "
        "the lots it holds are True, every other lot False.",
        evidence=(
            "The Areas of Special Concern and Pedestrian Connectivity maps of "
            "the Raleigh Hills - Garden Home, Bull Mountain, Aloha - Reedville - "
            "Cooper Mountain, Cedar Hills - Cedar Mill, Sunset West, Bethany, "
            "Metzger - Progress and East Hillsboro Community Plans (Washington "
            "County), traced 2026-10-30 and 2026-10-31"
        ),
        assume=None,
    ),
    ConditionDef(
        "washington_special_area_street",
        "site_fact",
        "The Washington County lot lies within 60 ft of the centreline of a "
        "designated Special Area street on the county TSP's Special Area "
        "Street Overlay: outside a Transit Oriented district a Neighborhood "
        "Route, Commercial Street or Local Street (CDC 501-8.1 E); inside one "
        "those or a Special Area Collector (501-8.2 H), or within 60 ft of a "
        "Special Area street corridor. A 9 or 10 ft pedestrian/utility "
        "easement is then recorded along that frontage, and yards are "
        "measured from an easement for public travel (106-221), so the "
        "street yards start an unknown distance inside the lot. Answered from "
        "the county's TSP_Layers Special Area Streets layers, held as "
        "Washington County's drawn_areas (FOLLOWUPS 222, 2026-11-30; inside "
        "the TO districts since Steph's ruling of 2026-11-30, 'Trust the 2015 "
        "map'); the lot is held YELLOW, never RED.",
        evidence=(
            "Washington County TSP_Layers MapServer layers 8 (Special Area "
            "Streets) and 9 (Special Area Streets Corridors), fetched "
            "2026-11-30 (drawn_areas washington_special_area_street and "
            "washington_special_area_street_tod)"
        ),
        assume=None,
    ),
    ConditionDef(
        "washington_local_street_connectivity",
        "site_fact",
        "The lot lies on the Local Street Connectivity Lands of a Washington "
        "County community plan (Raleigh Hills - Garden Home, Bull Mountain, "
        "Aloha - Reedville - Cooper Mountain, Cedar Hills - Cedar Mill, "
        "Sunset West, Bethany with its North Bethany Subarea, or Metzger - "
        "Progress), where development must provide on-site "
        "streets that connect to the street system (Bull Mountain: blocks no "
        "longer than 530 ft). The street's ground is not measured, so the lot "
        "cannot be GREEN (coordinator ruling 2026-10-30). Answered from each "
        "plan's Local Street Connectivity map, traced as Washington County's "
        "drawn_areas (FOLLOWUPS 109 chunk 7, FOLLOWUPS 135 chunk 6 "
        "re-read, FOLLOWUPS 246 North Bethany); a lot the lands cut stays "
        "unknown.",
        evidence=(
            "The Local Street Connectivity maps of the Raleigh Hills - Garden "
            "Home, Bull Mountain, Aloha - Reedville - Cooper Mountain, Cedar "
            "Hills - Cedar Mill, Sunset West, Bethany and Metzger - Progress "
            "Community Plans (Washington County), traced 2026-10-30 and "
            "2026-10-31, and Map 19 of the North Bethany Subarea Plan, traced "
            "2026-12-06"
        ),
        assume=None,
    ),
    ConditionDef(
        "abuts_stub_street",
        "site_fact",
        "A public street stops at the lot, end-on, so that carrying it on "
        "would run it into or through the site. Washington County CDC 408-5.3 "
        "has on-site streets connect to every existing or approved stub "
        "street that abuts the development site (408-6.2 E on the mapped "
        "lands), and 418-2.3 keeps structures off the stub's extension; the "
        "pod's court is a parking lot that 408-2.1 C brings under 408 (Steph "
        "2026-12-05), so the lot fails check parking_lot_street. True where "
        "the street's line carried on enters the lot within 40 ft of a public "
        "street's true end; False where no street ends within 200 ft or none "
        "carried on meets the lot; unknown where a private road ends there, "
        "the line meets the lot 40-80 ft past the end, or the ends were not "
        "read (flats.geom.stub_street). An approved stub not yet built is in "
        "no centreline file.",
        evidence="quadfit s1 street centrelines' end points (RLIS TYPE; whole and public networks), each carried on in the direction its street ran, against the taxlot (flats.geom.stub_street, bridge column stub_streets_json)",
        assume=None,
    ),
    ConditionDef(
        "washington_pedestrian_bicycle_district",
        "site_fact",
        "The lot lies in a Pedestrian/Bicycle District of the Washington "
        "County Transportation System Plan's Pedestrian System map. CDC 408-6 "
        "applies its review standards to these lands exactly as to a "
        "community plan's Local Street Connectivity Lands, and 408-6.2 says "
        "on-site streets shall be provided; the pod's court is a parking lot "
        "that 408-2.1 C brings under 408 (Steph 2026-12-05), so a lot inside "
        "fails check parking_lot_street (coordinator call "
        "2026-12-06-washco-ped-bike-district-same-as-connectivity-lands). "
        "Answered from the county's TSP_Layers layer 13 (drawn_areas "
        "washington_pedestrian_bicycle_district); a lot the line cuts stays "
        "unknown.",
        evidence="Washington County TSP_Layers MapServer layer 13 (Pedestrian polygons), the 13 features of Type 'Pedestrian/Bicycle District', fetched 2026-12-06",
        assume=None,
    ),
    ConditionDef(
        "washington_408_accessway",
        "site_fact",
        "Building the pod's court (a parking lot, 408-2.1 C) on land no "
        "Local Street Connectivity map shows may owe a pedestrian and bicycle "
        "way across the lot under Washington County CDC 408-5.4 where a map "
        "puts one there: a trail the county's Transportation System Plan "
        "draws across or beside the lot, or a Regional Trail Refinement Area "
        "it touches (408-5.4 B(2), C, G; 408-5.3's stub trails); and "
        "408-2.1 E may bring 408-6 to a lot of five acres or more. Nothing "
        "places the trail's ground, so such a lot is held. An accessway to "
        "an abutting parcel that no map shows (408-5.4 B) holds nothing: "
        "Steph 2026-12-07, ignore unless mapped. Answered from the county's "
        "taxlots and TSP trail layers (drawn_areas "
        "washington_408_accessway): True on the lots the file holds, False "
        "elsewhere.",
        evidence="Washington County Open_Data_AGOL MapServer layers 1 (Tax Lots) and 2 (Land Use Districts) and TSP_Layers layers 11 (Trails) and 14 (Regional Trail Refinement Areas), fetched 2026-12-06 (drawn_areas washington_408_accessway)",
        assume=None,
    ),
    ConditionDef(
        "washington_plan_review",
        "site_fact",
        "The lot lies where a Washington County community plan sends every "
        "development through a review deciding on more than measured "
        "standards: Bull Mountain ASC 8's master planning - planned "
        "development review, the Type III review of the R-25+ site in "
        "Raleigh Hills - Garden Home ASC L, Metzger - Progress ASCs 2, 3, 9 "
        "and 18, East Hillsboro ASC 3, Sherwood ASC 2, the master-plan ASCs "
        "of Sunset West (2, 3, 7) and Cedar Hills - Cedar Mill (2, 7, 8), or "
        "a frontage on a county arterial or collector, where every plan "
        "requires shared or consolidated access as a condition of the permit "
        "(FOLLOWUPS 137). Inside an urban growth boundary "
        "it is GREEN with CLEAR-OBJECTIVE (Steph 2026-10-15); where the "
        "statute does not reach the lot it is YELLOW with REVIEW-CONDITIONS. "
        "Answered from the plans' Areas of Special Concern maps and the "
        "county TSP functional classification, traced as Washington County's "
        "drawn_areas (FOLLOWUPS 109 chunks 7 and 8, FOLLOWUPS 137).",
        evidence=(
            "The Areas of Special Concern maps of the Bull Mountain, Raleigh "
            "Hills - Garden Home, Metzger - Progress, East Hillsboro, Sherwood, "
            "Sunset West and Cedar Hills - Cedar Mill Community Plans, and the "
            "Washington County TSP functional classification (Washington "
            "County), traced 2026-10-30 and 2026-10-31"
        ),
        assume=None,
    ),
    ConditionDef(
        "beaverton_significant_grove",
        "site_fact",
        "The lot lies in a Significant Grove mapped on Beaverton's Inventory "
        "of Significant Trees and Groves (BDC Chapter 90): a project there "
        "preserves at least 25 percent of the surveyed trees' DBH (15 percent "
        "in a Multiple Use zone) or goes to a Tree Plan Three public hearing "
        "(BDC 60.60.15.2.C), and removing trees in the grove is a Tree Plan "
        "application whose criteria are judgement (40.90.15). Inside an urban "
        "growth boundary it is GREEN with CLEAR-OBJECTIVE (Steph 2026-10-15); "
        "where the statute does not reach the lot it is YELLOW with "
        "REVIEW-CONDITIONS. Answered from the city's own grove polygons, "
        "traced as Beaverton's drawn_areas (FOLLOWUPS 204).",
        evidence=(
            "City of Beaverton pubNaturalResources MapServer layers 2-4, "
            "2009 TI - Significant Grove (a), (b) and (c), retrieved 2026-11-18"
        ),
        assume=None,
    ),
    ConditionDef(
        "east_hillsboro_city_standards",
        "site_fact",
        "The lot is an R-5 or R-24 lot in the Reedville or Tualatin Valley Highway "
        "Corridor subarea of the East Hillsboro Community Plan, whose design "
        "elements make development proposals 'address the city of "
        "Hillsboro's development standards'. Steph 2026-10-31: an overlay -- "
        "the lot is screened against both the county district and the "
        "Hillsboro standards, the stricter governing each check. The county "
        "R-5 district takes Hillsboro's Low Density Residential zones (R-10, "
        "R-8.5, R-7, R-6), the strictest figure of the four on each standard "
        "(FOLLOWUPS 138). The subareas' three county R-24 lots, which the "
        "City of Hillsboro Comprehensive Plan map designates RH, take MR-2, "
        "which implements RH (Hillsboro CDC 12.22.020 B). Answered from the "
        "plan's subarea bounds, traced as Washington County's drawn_areas "
        "(FOLLOWUPS 109 chunk 8), and the city's plan map (2026-10-31).",
        evidence=(
            "Map 2 (Subareas) and the subarea text of the East Hillsboro "
            "Community Plan (Washington County, November 2024 edition), traced "
            "2026-10-31; City of Hillsboro Comprehensive Plan Land Use "
            "(LandUseGallery_Prod MapServer layer 21), queried 2026-10-31"
        ),
        assume=None,
    ),
    ConditionDef(
        "beaverton_downtown_connections_unmeasured",
        "site_fact",
        "The lot lies on a large block or the area determined at time of "
        "development of Beaverton's Figure 70.20.05.3.1 Future Connections, "
        "where streets or public paths are built and dedicated as the "
        "figure draws them, within 25 ft of the mapped spot (Table "
        "70.20.05.3.A S1, S2, S4, S5). Nothing measures where the path falls "
        "on the lot, so the lot stays in review (coordinator call "
        "2026-11-30). Assumed unknown: it decides the colour.",
        evidence=(
            "Figure 70.20.05.3.1 of the Beaverton Development Code (PDF page "
            "562), traced 2026-11-30 on the base map the Active Frontage "
            "trace registered -- held as Beaverton's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "beaverton_downtown_corner_enhancement",
        "site_fact",
        "Some of the lot lies within 100 ft of one of the eight Downtown "
        "intersections Beaverton's Table 70.20.05.4.A S4 names (Canyon and "
        "Watson, Canyon and Hall, Farmington and Watson or Hall on the south "
        "side, Cedar Hills and Canyon, Millikan, Westgate/Dawson or Hall), "
        "whose corner takes a 10 by 10 ft hardscaped area of 400 sq ft, open "
        "space, or a building held 20 ft from the curb. Nothing places that "
        "corner on the lot, so the lot stays in review (coordinator call "
        "2026-11-30). Assumed unknown: it decides the colour.",
        evidence=(
            "The crossings of the named RLIS centrelines, checked against "
            "Figure 70.20.05.4.2 (PDF page 569), traced 2026-11-30 -- held as "
            "Beaverton's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "bethany_asc_3",
        "site_fact",
        "The parcel lies in Area of Special Concern 3 of the Bethany "
        "Community Plan (Dogwood Park and Wildwood, R-5), where any "
        "development action that would add housing must review the "
        "established character of the two subdivisions and determine and "
        "mitigate its impact through the development review process. Inside "
        "an urban growth boundary that judgement review is GREEN with "
        "CLEAR-OBJECTIVE (Steph 2026-10-15); where the statute does not "
        "reach the lot it is YELLOW with REVIEW-CONDITIONS. Answered from "
        "Map 5 of the plan, traced as Washington County's drawn_areas "
        "(FOLLOWUPS 134); the lots the outline cuts are added whole.",
        evidence=(
            "The Areas of Special Concern map (Map 5) of the Bethany Community "
            "Plan (Washington County, September 2026 edition), traced 2026-10-31"
        ),
        assume=None,
    ),
    ConditionDef(
        "cedar_mill_asc12_road",
        "site_fact",
        "The Washington County lot lies within 60 ft of the centreline of one "
        "of the three arterial stretches where Area of Special Concern 12 of "
        "the Cedar Hills - Cedar Mill Community Plan says 'ROW shall be 98 "
        "feet' for land development actions: Murray between Sherry Street "
        "and Cornell Road, Barnes Road between Saltzman Road and the Johnson "
        "Creek wetland, and Cornell Road between Dale Avenue and 143rd "
        "Avenue (CDC 300-1 makes the plan's ASCs bind development). Its "
        "street line on that stretch then dedicates to 49 ft from the "
        "centreline, not the county's arterial 45. Answered from the three "
        "stretches traced on Metro's street centrelines, held as Washington "
        "County's drawn_areas.",
        evidence=(
            "Metro RLIS street centrelines between the cross streets ASC 12 "
            "names, and the Johnson Creek crossing of Barnes Road, traced "
            "2026-12-04 (drawn_areas cedar_mill_asc12_road)"
        ),
        assume=None,
    ),
    ConditionDef(
        "raleigh_hills_asc_u",
        "site_fact",
        "The parcel is Area of Special Concern U of the Raleigh Hills - "
        "Garden Home Community Plan (taxlot 1S123AA00100), where the "
        "conditions Washington County imposed in Case #74-96C (1974) "
        "continue. They are not online and not held. Steph 2026-10-31: "
        "yellow with a flag -- the lot stays YELLOW on the plan-rule hold "
        "(washington_plan_rule_unmeasured), and this fact only carries "
        "RALEIGH-HILLS-ASC-U-CASE-74-96C, which says why. Answered from Map "
        "5.1 of the plan, traced as Washington County's drawn_areas "
        "(FOLLOWUPS 136).",
        evidence=(
            "Map 5.1 (Areas of Special Concern) of the Raleigh Hills - Garden "
            "Home Community Plan (Washington County), traced 2026-10-30"
        ),
        assume=None,
    ),
    ConditionDef(
        "north_bethany_kaiser_main_street",
        "site_fact",
        "The parcel is an R-24 NB lot facing Kaiser Road inside the North "
        "Bethany Main Street area of ASC Road Corridor 2. The plan's Main "
        "Street standards then hold the Kaiser-facing building between 5 and "
        "10 ft of the street over at least 75% of the frontage (CDC "
        "390-11.6 A sends the Kaiser setbacks there). Answered from the ASC "
        "2 outline on the Areas of Special Concern map and the county's "
        "Kaiser Road centreline, traced as Washington County's drawn_areas "
        "(FOLLOWUPS 129); a lot the outline cuts stays unknown.",
        evidence=(
            "The North Bethany Main Street area of ASC Road Corridor 2 on the "
            "Areas of Special Concern map (Map 17) of the North Bethany "
            "Subarea Plan (Washington County), traced 2026-10-30"
        ),
        assume=None,
    ),
    ConditionDef(
        "oregon_city_park_place",
        "site_fact",
        "The parcel is inside Oregon City's Park Place Concept Plan area. "
        "OCMC 17.21 reaches every new quadplex and townhouse there "
        "(17.21.020) and asks two things of the building that no base zone "
        "asks: a primary roof pitched at least 5:12 (17.21.030.A) and, for a "
        "residence over 1,200 sq ft, secondary masses of no more than 600 "
        "under separate roof-lines (17.21.040.A). The pod is a flat-roofed "
        "box of 2,000 sq ft or more, so it misses both. Assumed unknown, "
        "because the answer decides the colour and the zones do not carry it.",
        evidence=(
            "Oregon City's own Park Place Concept Plan boundary -- held as "
            "Oregon City's drawn_areas, from the city's LandUseAndPlanning "
            "MapServer"
        ),
        assume=None,
    ),
    ConditionDef(
        "oregon_city_south_end",
        "site_fact",
        "The parcel is inside Oregon City's South End Concept Plan area. "
        "OCMC 17.22 reaches every new quadplex and townhouse there and "
        "carries Park Place's massing rule word for word (17.22.040.A: over "
        "1,200 sq ft, secondary masses of no more than 600 under separate "
        "roof-lines), but no roof pitch. Assumed unknown, for the same "
        "reason as Park Place.",
        evidence=(
            "Oregon City's own South End Concept Plan boundary -- held as "
            "Oregon City's drawn_areas, from the city's LandUseAndPlanning "
            "MapServer"
        ),
        assume=None,
    ),
    ConditionDef(
        "oregon_city_thimble_creek",
        "site_fact",
        "The parcel is inside Oregon City's Thimble Creek (formerly "
        "Beavercreek Road) Concept Plan area. In MUC-2 there, every "
        "residential use but live/work is held to upper stories over a "
        "ground floor of non-residential use (OCMC 17.29.080.E), which an "
        "all-residential pod cannot be. For an R-5 lot the fact is narrower: "
        "any portion of the lot within twenty feet of the area's southern "
        "boundary between Beavercreek Road and the eastern-most point of Tax "
        "Lot 00316 (17.10.070.C), where every primary structure stands forty "
        "feet back from that boundary (C.3), a setback nothing here draws. "
        "Assumed unknown, because the answer decides the colour and the "
        "zones do not carry it.",
        evidence=(
            "Oregon City's own Thimble Creek / Beavercreek Road Concept Plan "
            "boundary -- held as Oregon City's drawn_areas, from the city's "
            "LandUseAndPlanning MapServer layer 43 (MUC-2); for R-5, its "
            "southern edge traced as a line and measured to twenty feet "
            "(drawn_areas thimble_creek_southern_boundary)"
        ),
        assume=None,
    ),
    ConditionDef(
        "south_hillsboro_plan_district",
        "site_fact",
        "The Hillsboro lot lies inside the South Hillsboro Plan District, "
        "whose standards 'apply only within the South Hillsboro Plan "
        "District boundary as shown on Figure 12.65.930-A' (12.65.020.A). "
        "12.65.710 reaches quadplexes and townhouses there and asks windows "
        "on each side and rear elevation (D.2.b-c), so the pod's end walls "
        "must stand where a wall may have openings (FOLLOWUPS 187). A lot "
        "the boundary cuts is unanswered.",
        evidence=(
            "the City of Hillsboro's Community Plan Areas layer, its South "
            "Hillsboro Plan Area polygon -- held as Hillsboro's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "wilsonville_iamp_overlay",
        "site_fact",
        "The Wilsonville parcel lies wholly or partly in the Wilsonville Road "
        "Interchange Area Management Plan (IAMP) Overlay Zone (WDC 4.133, "
        "Figure I-1). Access to a public street there is a Class II decision "
        "made after joint City and ODOT review against the IAMP Access "
        "Management Plan (4.133.04(.04)), and a development needing a "
        "Development Permit submits a Traffic Impact Analysis judged on "
        "words such as 'the least negative impact', after which the City may "
        "deny, approve, or approve with conditions (4.133.05(.01) C, E, F). "
        "A review deciding on more than measured standards: GREEN with "
        "CLEAR-OBJECTIVE inside an urban growth boundary (Steph 2026-10-15), "
        "else YELLOW with REVIEW-CONDITIONS. Answered from the city's Figure "
        "I-1, traced as Wilsonville's drawn_areas (cov-clack-c, 2026-12-05).",
        evidence=(
            "the city's IAMP Overlay map (Figure I-1, GeoPDF of 2023-06-16), "
            "its boundary stroke read as a vector path and georeferenced from "
            "the map's own coordinates"
        ),
        assume=None,
    ),
    ConditionDef(
        "wilsonville_future_street",
        "site_fact",
        "Some of the Wilsonville parcel comes within the required setback of a "
        "future street the city's adopted Transportation System Plan draws "
        "(Roadway Extensions RE-04 to RE-17 and the RE-P cards), widened by "
        "how far the drawing may sit from the ground. WDC 4.113(.02) A.4 and "
        "B.4: no structure shall be erected within the required setback for "
        "any future street shown within the adopted TSP. The plan draws the "
        "streets only on NO SCALE figures, so where a planned street and its "
        "setback fall on such a lot is not known to within the setback's own "
        "width: True holds the lot open (YELLOW), never RED; False lifts it. "
        "Answered from the figures traced as Wilsonville's drawn_areas "
        "(wilsonville-future-streets, 2026-12-05).",
        evidence=(
            "the TSP's Figure 3-2 and its quadrant project figures 5-3 to 5-8, "
            "georeferenced on street intersections and the city's centrelines "
            "and traced line by line, plus the city's own 2012 'Future' "
            "functional-class lines; each line carries its class's setback "
            "reach and its figure's fit error"
        ),
        assume=None,
    ),
    ConditionDef(
        "whvs_plan_district",
        "site_fact",
        "The Hillsboro lot lies inside the Witch Hazel Village South Plan "
        "District, whose standards 'apply only within the WHVS Plan District "
        "boundary as shown on Figure 12.68.020-A' (12.68.020.A). 12.68.520.E "
        "admits parking courts there only 'as part of a PUD application' "
        "(Steph 2026-11-28: Red). A lot the boundary cuts is unanswered.",
        evidence=(
            "Metro RLIS UGB history, the 2018 Witch Hazel Village South "
            "addition, with the figure's north-east square from the RLIS "
            "taxlots -- held as Hillsboro's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_johnson_creek_impervious",
        "site_fact",
        "The site is one PCC 33.537 caps at 50 percent impervious surface: "
        "any portion of it lies in the Johnson Creek Basin plan district's "
        "South subdistrict (33.537.140.D) or in the combined flood hazard "
        "area (33.537.150.E). Portland's base zones cap building coverage "
        "only; this cap counts buildings and paving together, and building "
        "eaves with them. Assumed unknown: it decides whether the cap applies.",
        evidence=(
            "the South subdistrict outline (Portland Maps BPS zoning layer 1) "
            "and every Johnson Creek lot touching it or the 1996 flood and "
            "FEMA flood layers, traced whole -- held as Portland's "
            "drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_johnson_creek_unmeasured",
        "site_fact",
        "The site is one a Johnson Creek Basin rule reaches that the screen "
        "does not measure: the Springwater Corridor's 20 ft landscaped "
        "buffer and vehicle-area setback (33.537.130), on either form of the "
        "pod; and, on the townhouse form only, the South subdistrict's "
        "slope-class density for land divisions (33.537.140.E) or the Flood "
        "Risk Area's limits on land divisions (33.537.160), which "
        "pdx_johnson_creek_land_division answers and configure() folds in "
        "(LAND_DIVISION_FOLDS). The screen does not set the buffer on the "
        "one lot line that abuts the corridor, and nothing records the slope "
        "classes or the Flood Risk Area's share of the site, so the lot stays "
        "in review. Assumed unknown: it decides the "
        "colour.",
        # 33.537.125 (tree removal) no longer holds a lot: Steph's ruling
        # 2026-11-01-trees-ignored-entered-per-lot, FOLLOWUPS 140.
        evidence=(
            "every lot that abuts, or lies within 25 ft of, the Springwater "
            "Corridor parcel (Portland Parks property 679, Portland Maps "
            "Parks_Misc layer 2, fetched 2026-11-09), and the corridor's own "
            "lots -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_johnson_creek_land_division",
        "site_fact",
        "The site is one a Johnson Creek Basin land-division rule reaches: any "
        "of it in the South subdistrict, whose land divisions and planned "
        "developments take a density cut by the slope class of their land "
        "(33.537.140.E), or in the Flood Risk Area, where a land division is "
        "prohibited (the whole site) or must put that part in a tract "
        "(33.537.160). Both rules govern land divisions and planned "
        "developments only (33.537.010: density 'is limited by applying "
        "special regulations to new land division proposals'), so they reach "
        "the pod as four townhouses on four unit lots and not as one "
        "building on the one lot it stands on (ruling "
        "2026-10-15-townhomes-separate-lots). It holds no standard of its "
        "own: on the townhouse form configure() folds it into "
        "pdx_johnson_creek_unmeasured (LAND_DIVISION_FOLDS); on the one-lot "
        "form it is not asked. Assumed unknown.",
        evidence=(
            "the South subdistrict and every lot touching it, the Flood Risk "
            "Area and every lot touching it -- split 2026-11-08 (FOLLOWUPS 58) "
            "from the Johnson Creek unmeasured tracing, held as Portland's "
            "drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_flag_lot",
        "site_fact",
        "The lot is a flag lot as Portland's Title 33 defines one (33.910.030: "
        "a flag behind another lot, reached by a pole that provides the only "
        "street frontage and is at some point narrower than the zone's minimum "
        "lot width). 33.110.255 and 33.120.284 then set the same setback along "
        "every lot line, a landscaped buffer round the flag, and coverage on "
        "the flag alone -- standards no value here carries, so the lot is held. "
        "Not `flag_lot`: that name is assumed False wherever nobody looked, and "
        "this one decides the colour. Assumed unknown; answered False only, "
        "where the outline is plainly an ordinary lot's.",
        evidence=(
            "the lot's own ring of edges against the zone's minimum lot width "
            "(flats.geom.flag_lot, flats/config/flag_lot.yaml)"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_shared_court_front",
        "site_fact",
        "The lot has a front lot line on a shared court, a street paved as one "
        "space for cars, people and bicycles (PCC 33.910.030). 33.110.263.C.1 "
        "and 33.120.282.C.1 then limit the lot to a house, an attached house or "
        "a duplex, with or without an ADU: no fourplex. No layer marks a shared "
        "court. Assumed unknown; answered False only: where no street line of "
        "the lot is one a private road or drive makes (pdx-gaps-1204), where "
        "no land division since shared courts entered the code (2006-01-20) "
        "reaches the private way, or where the lot's front lot line is "
        "plainly its public street (FOLLOWUPS 326).",
        evidence=(
            "s4's street_kind_json, RLIS TYPE 1700 / 1800 centrelines "
            "(flats.ingest.quadfit.observed_shared_court_front); the county "
            "surveyor's recorded plats (flats.ingest.shared_court, "
            "flats/config/shared_court.yaml)"
        ),
        assume=None,
    ),
    ConditionDef(
        "flag_lot_by_code",
        "site_fact",
        "The lot is a flag lot as its own city's code defines one, in a city "
        "outside Portland that writes flag-lot rules of its own (FOLLOWUPS "
        "232): the pole or access strip is left out of the lot area (Canby "
        "16.04.300, Estacada 16.08.010, Tigard 18.40.080.A, Cornelius "
        "18.20.050 and its twins), and Tigard asks at least 10 ft along every "
        "side lot line (18.40.080.C). A pole's area is not a number anything "
        "here holds, so a lot-area standard on a lot not shown to be ordinary "
        "is held; a setback that becomes a stated number is a variant. "
        "Assumed unknown; answered False only, where the outline or the "
        "street frontage plainly makes an ordinary lot.",
        evidence=(
            "the lot's own ring of edges and its street frontage against the "
            "city's definition (flats.geom.flag_lot, flats/config/flag_lot.yaml)"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_special_building_setback",
        "site_fact",
        "The parcel is in Portland's Laurelhurst/Eastmoreland plan district, "
        "whose required building setbacks are only on the Special Building "
        "Setbacks maps held at the Development Services Center (33.540.030), "
        "not published. The front setback that governs there is unread, so "
        "the lot stays in review. Assumed unknown: it decides the colour.",
        evidence=(
            "the Laurelhurst and Eastmoreland plan district outlines (Portland "
            "Maps BPS zoning layer 0) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_min_site_frontage_area",
        "site_fact",
        "The parcel is in one of the Eastern Portland centres shown on Map "
        "120-2, where a multi-dwelling site more than 160 ft deep may take "
        "new homes only with at least 90 ft of frontage on a street (PCC "
        "33.120.206). Assumed unknown: it decides the colour.",
        evidence=(
            "Zoning Code Map 120-2, the City's Minimum Required Site Frontage "
            "Areas layer (Portland Maps COP_OpenData_ZoningCode layer 1278) -- "
            "held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_east_corridor_min_far_half",
        "site_fact",
        "The lot is in an East Corridor plan district area that Map 521-3 "
        "labels 4:1 (.5:1): new development there must reach a floor area "
        "ratio of at least 0.5 to 1 (PCC 33.521.220.C). The figure is "
        "printed only on the map.",
        evidence=(
            "the Map 521-3 .5:1 areas as Portland Maps publishes it (BPS Zoning Code Layers "
            "layer 50) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_east_corridor_min_far_one",
        "site_fact",
        "The lot is in the East Corridor plan district area that Map 521-3 "
        "labels 4:1 (1:1): new development there must reach a floor area "
        "ratio of at least 1 to 1 (PCC 33.521.220.C). The figure is "
        "printed only on the map.",
        evidence=(
            "the Map 521-3 1:1 area as Portland Maps publishes it (BPS Zoning Code Layers "
            "layer 50) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_ec_122nd_avenue",
        "site_fact",
        "The lot is in the East Corridor plan district's 122nd Avenue "
        "subdistrict (PCC 33.521.300, Map 521-1). On a site whose floor area "
        "is all in Residential uses the maximum setback from a street lot "
        "line is 20 ft (33.521.300.C), on every street.",
        evidence=(
            "the 122nd Avenue subdistrict outline as Portland Maps publishes it "
            "(BPS Zoning Code Layers layer 1) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_gateway_min_far",
        "site_fact",
        "The lot is in a Gateway plan district area that Map 526-3 labels "
        "4:1 (.25:1): new development there must reach a floor area ratio "
        "of at least 0.25 to 1 (PCC 33.526.220.C). The figure is printed "
        "only on the map.",
        evidence=(
            "the Map 526-3 .25:1 areas as Portland Maps publishes it (BPS Zoning Code Layers "
            "layer 50) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_glendoveer_lr75",
        "site_fact",
        "The lot is R7 land in Portland's Glendoveer plan district, which "
        "Multnomah County zoned LR7.5 before City zoning (33.530.020). The "
        "plan district's own setbacks govern there: 30 ft front, 10 ft side, "
        "15 ft rear (33.530.040). Its flag-lot standards (050) are held "
        "under pdx_plan_district_unmeasured, not encoded on this fact.",
        evidence=(
            "the Glendoveer plan district outline (Portland Maps BPS zoning "
            "layer 0) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_site_frontage_neighbour_exception",
        "site_fact",
        "Every lot that shares a side lot line with the site is zoned other "
        "than multi-dwelling, or is multi-dwelling and meets its zone's "
        "minimum density or holds at least three homes -- the exception PCC "
        "33.120.206.C.2.b makes to the 90 ft frontage rule. Answered no "
        "where one side neighbour on the county roll plainly meets none of "
        "the three; never answered yes, so any other deep, narrow lot inside "
        "Map 120-2 is held for review. Assumed unknown: it decides the "
        "colour.",
        evidence=(
            "flats/config/pdx_frontage_neighbours.csv: the side neighbour "
            "that is vacant multi-dwelling land, or one house where the zone "
            "asks for three homes or more (flats.ingest.frontage_neighbours)"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_hayden_island",
        "site_fact",
        "The lot is in Portland's Hayden Island plan district. In its "
        "commercial/mixed use zones at least one main entrance faces the "
        "street or stands within 45 degrees of it, and on a site with more "
        "than one street, the Island Core Access Street (33.532.250).",
        evidence=(
            "the Hayden Island plan district outline (Portland Maps BPS "
            "zoning layer 0) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_kenton_building_line",
        "site_fact",
        "The lot has a site frontage on Kenton plan district Map 538-4, where "
        "buildings extend to the street lot line and their exterior walls "
        "must be at least 25 feet high (PCC 33.538.230; multi-dwelling zoned "
        "sites are exempt). Assumed unknown: it decides the colour.",
        evidence=(
            "the Map 538-4 frontages as Portland Maps publishes them (BPS Zoning "
            "Code Layers layer 72, Required Building Areas) and the lots they "
            "overlap -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_ni_building_line",
        "site_fact",
        "The lot has frontage on a street North Interstate plan district Map "
        "561-4 draws, where buildings extend to the street lot line and their "
        "exterior walls must be at least 25 feet high (PCC 33.561.270; "
        "multi-dwelling zones are exempt). Assumed unknown: it decides the colour.",
        evidence=(
            "the Map 561-4 stretches as Portland Maps publishes them "
            "(required-building-lines.geojson PLDIST NI) and the lots with 20 ft "
            "or more of lot line along one -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_wp_min_far",
        "site_fact",
        "The lot is in West Portland Multicultural Subdistrict A or B, where the "
        "minimum floor area ratio is 1.5 to 1 outside the single-dwelling and "
        "RM1 zones (PCC 33.595.210.C).",
        evidence=(
            "the Subdistrict A and B outlines (Portland Maps BPS zoning layers, "
            "plan-subdistricts) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_hollywood_min_far",
        "site_fact",
        "The lot is in Hollywood Subdistrict A, where the minimum floor area "
        "ratio is 1 to 1, parking floor area not counted (PCC 33.536.240.C).",
        evidence=(
            "the Subdistrict A outline (Portland Maps BPS zoning layers, "
            "plan-subdistricts) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_wp_subdistrict_c",
        "site_fact",
        "The lot is in West Portland Multicultural Subdistrict C, where RM1, RM2 "
        "and RM3 sites take a rear setback of 25 percent of the site's depth, no "
        "more than half of it vehicle area (PCC 33.595.270.B).",
        evidence=(
            "the Subdistrict C outline (Portland Maps BPS zoning layers, "
            "plan-subdistricts) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_wp_max_far_half",
        "site_fact",
        "The lot is in a West Portland Multicultural Map 595-4 area whose "
        "maximum floor area ratio is 0.5 to 1 (PCC 33.595.210.B).",
        evidence=(
            "the Map 595-4 0.5:1 features of Portland Maps BPS zoning layer 50 "
            "-- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_kenton_min_far",
        "site_fact",
        "The lot is in a Kenton plan district Map 538-3 area whose minimum floor "
        "area ratio is 1 to 1 (PCC 33.538.220.B).",
        evidence=(
            "the Map 538-3 MINFAR 1:1 features of Portland Maps BPS zoning layer "
            "50 -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_south_shore",
        "site_fact",
        "The lot is in Portland's Columbia South Shore plan district, where every "
        "development meets the EG2 zone's pedestrian standards, a 6 ft walk "
        "(PCC 33.515.257, 33.140.240).",
        evidence=(
            "the Columbia South Shore plan district outline (Portland Maps BPS "
            "zoning layer 0) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_nw_min_far_cm2",
        "site_fact",
        "The lot is in Portland's Northwest plan district, where new "
        "development in the CM2 zone must reach a floor area ratio of at least "
        "1.5 to 1 (PCC 33.562.220.B.1.a).",
        evidence=(
            "the Northwest plan district outline (Portland Maps BPS zoning layer "
            "0) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_nw_min_far_cm3",
        "site_fact",
        "The lot is in Portland's Northwest plan district within 200 ft of a "
        "Map 562-7 main street or the streetcar alignment, where new "
        "development in the CM3 zone must reach a floor area ratio of at least "
        "1.5 to 1 (PCC 33.562.220.B.1.b).",
        evidence=(
            "the Northwest outline cut to 240 ft of the Map 562-7 main street and "
            "streetcar centrelines -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_lombard_subdistrict_a",
        "site_fact",
        "The lot is in Subdistrict A of Portland's Lombard Street plan "
        "district. On RM2 sites there the main entrance of each primary "
        "structure faces the street lot line; entrances facing a shared "
        "landscaped courtyard are exempt (33.545.120.C.2).",
        evidence=(
            "the Lombard Street Subdistrict A outlines (Portland Maps BPS "
            "zoning layer 1) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_nw_residential_limited",
        "site_fact",
        "The lot is CM3 land in the Northwest plan district's Residential "
        "Use Limitation Area (Map 562-2), where at most 20 percent of a "
        "building may be in Residential uses and more is prohibited "
        "(PCC 33.562.100.B). A four-home building is all Residential.",
        evidence=(
            "the Map 562-2 area as Portland Maps publishes it (Limited Use "
            "Areas, layer 157) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_eastern_pattern_area",
        "site_fact",
        "The parcel is in Portland's Eastern Pattern Area (Map 120-3), where "
        "the multi-dwelling zones' rear setback is a quarter of the site's "
        "depth, no more than half of it vehicle area, on lots deeper than "
        "100 ft that are not corner lots (PCC 33.120.220.B.2). Assumed "
        "unknown: it decides the colour.",
        evidence=(
            "Zoning Code Map 120-3, the Eastern Neighborhoods polygon of the "
            "City's Pattern Areas layer (Portland Maps COP_OpenData_ZoningCode "
            "layer 1279) -- held as Portland's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "pdx_plan_district_unmeasured",
        "site_fact",
        "The lot is one a Portland plan district rule reaches that the screen "
        "does not measure: where parking and driveways may go against a named "
        "street or light rail line (East Corridor, Hollywood, Lombard, North "
        "Interstate), a required building line (North Interstate), a minimum "
        "floor area ratio printed only on a map or above what the pod "
        "supplies (Hollywood, Kenton, West Portland), a Kenton lot whose answer "
        "to the 25 ft walls of Map 538-4 is in doubt (one the frontage only "
        "touches, or one partly multi-dwelling zoned) or that has a Map 538-6 "
        "frontage no driveway may cross, residential use prohibited on a map (West Portland "
        "Employment Focus Area), a rear setback of a quarter of the site's "
        "depth (West Portland), setbacks set by wall-plane area and a light "
        "rail setback (Macadam), the Linnton Hillside lot-of-record rule "
        "(Northwest Hills), or Glendoveer's flag-lot standards on an R7 lot "
        "whose shape could be a flag lot; or, in batch B, parking and access "
        "against Gateway streets and light rail and Northwest main streets, "
        "residential use held to 20 percent (Northwest), a height printed "
        "only on a map below the pod's (Northwest, Columbia South Shore, "
        "Central City, Marquam Hill), walls set parallel to Sandy Boulevard, "
        "the Powell Boulevard sound wall, South Auditorium's landscaped "
        "street edge, or Hayden Island's commercial height step and floor "
        "area rules; or York's required non-residential floor area on EX "
        "sites (33.597.135), held on its EX Subdistricts B, D, E and F. Gateway and "
        "East Corridor lots are answered by measuring the drawn plan's vehicle "
        "areas instead (MEASURE-PDX-PLAN-PARKING, 2026-12-05), and so are "
        "Northwest, North Interstate, Hollywood (outside Subdistrict A), "
        "Sandy, Hayden Island and Lombard lots whose every held rule is now "
        "measured on the plan (MEASURE-PDX-PLAN-RULE) or read in the zone "
        "file (pdx-plan-measures-2, 2026-12-05); and West Portland (outside "
        "700 ft of I-5 in Subdistricts A and B and on CM2 and CM3 lots), Powell "
        "Boulevard, Columbia South Shore (away from its mapped streetscapes, "
        "trails, archaeology, low view-corridor heights and environmental "
        "zones), Kenton (more than 10 ft from a Map 538-4 line) and Glendoveer "
        "lots likewise (pdx-plan-measures-3, 2026-12-05). The lot stays in "
        "review. Assumed unknown: it "
        "decides the colour.",
        evidence=(
            "the plan district lot tracing in "
            "plan-district-unmeasured-lots.geojson -- held as Portland's "
            "drawn_areas"
        ),
        assume=None,
    ),
    # FOLLOWUPS 232 (2026-11-29): MCC 39.4782(E) (LR) and 39.4910(F) (MR-4).
    ConditionDef(
        "multco_street_widening_unmeasured",
        "site_fact",
        "A street lot line of the lot abuts a road narrower than the width the "
        "Multnomah County Transportation System Plan specifies for its "
        "functional classification, so the county's urban yard grows by the "
        "street widening (MCC 39.4782(E) in LR-5, LR-7 and LR-10; 39.4910(F) "
        "in MR-4). The widths are the Design and Construction Manual's urban "
        "cross sections (Tables 2.2.1-2.2.4, drawn in metres), read at their "
        "maximum and held as row_to_centerline_*; the yard is measured from "
        "where the widened street would end (flats/geom/dedication.py). "
        "Answered False only where every public street line of the lot has a "
        "measured right-of-way and a class on the county's map; a line with "
        "neither, a city or state road the county map does not draw, or a "
        "rural class leaves it unknown. Assumed unknown: it decides the colour.",
        evidence=(
            "every public street lot line's half-width off Metro's centrelines "
            "and its class on the county's Road Functional Classification "
            "(LandUsePlanning EPL_Layers 46, pipeline street_class_multco)"
        ),
        assume=None,
    ),
    # Lane cov-clack-b (2026-12-05, FOLLOWUPS 232 Estacada report item 5).
    ConditionDef(
        "estacada_street_widening_unread",
        "site_fact",
        "A street the Downtown (D) lot abuts is proposed for widening or "
        "relocation, so Estacada's special street setback applies: the "
        "zone's front or street-side setback 'plus one-half of the ultimate "
        "planned street right-of-way width, as measured from the street "
        "centerline' (EMC 16.26.040 (C)(4)). Which streets the city proposes "
        "to widen is the 2024 Transportation System Plan's project list, "
        "whose downtown entries upgrade streets to its cross sections "
        "(e.g. A2 SW 3rd Ave, Figure 22) without saying whether the "
        "right-of-way grows; no layer reads it per street line. Assumed "
        "unknown: it decides the colour.",
        evidence=(
            "the 2024 TSP project list (Section Six) and cross sections, "
            "street by street -- not held as data"
        ),
        assume=None,
    ),
    ConditionDef(
        "oregon_city_historic_overlay",
        "site_fact",
        "The parcel is inside Oregon City's historic overlay district as the "
        "city maps it (OCMC 17.40.030): the Canemah Historic District, the "
        "McLoughlin Conservation District or the Oregon Trail-Barlow Road "
        "Historic Corridor. 17.40.060.A allows no new construction in any of "
        "them without a certificate of appropriateness from the Historic "
        "Review Board, decided at a hearing on compatibility, and a historic "
        "area is one of the exceptions ORS 197A.400 leaves to the city "
        "(rulings.yaml 2026-10-15-clear-objective-green-flag), so the lot is "
        "RED. Held apart from `historic_resource`, the general question of a "
        "listing. Assumed unknown: it decides the colour.",
        evidence=(
            "Oregon City's own historic overlay layers (Canemah, McLoughlin, "
            "Barlow Road corridor) unioned into one file -- held as Oregon "
            "City's drawn_areas, from the city's LandUseAndPlanning MapServer"
        ),
        assume=None,
    ),
    ConditionDef(
        "forest_grove_historic_district",
        "site_fact",
        "The parcel is inside one of Forest Grove's four historic districts "
        "as the city maps them (Clark, Painters Woods, Walker-Naylor and "
        "Downtown). FGDC 17.5.220 reaches \"New development within a "
        "district\" and asks a gabled or hipped roof, \"Parapets and "
        "non-visible roofs are not allowed\"; the pod's roof is flat "
        "(rulings.yaml 2026-10-21-pod-roof-flat) and a historic district is "
        "one of the exceptions ORS 197A.400 leaves to the city, so the lot is "
        "RED. Assumed unknown: it decides the colour.",
        evidence=(
            "Forest Grove's HistoricDistrictBoundary feature service, held as "
            "Forest Grove's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "clackamas_historic_landmark",
        "site_fact",
        "The parcel is a Historic Landmark site or inside a Historic District "
        "of unincorporated Clackamas County, as the County zoning map carries "
        "the HL and HD overlay (ZDO 707.02). 707.06(C)(4) sends every new "
        "structure there to a Type II review approved only if its design is "
        "compatible with the landmark's scale, style, height, detail, "
        "materials and colours -- a one-off judgement -- and a historic area "
        "is one of the exceptions ORS 197A.400 leaves to the county "
        "(rulings.yaml 2026-10-15-clear-objective-green-flag), so the lot is "
        "RED. Held apart from `historic_resource`, the general question of a "
        "listing. Assumed unknown: it decides the colour.",
        evidence=(
            "the HL and HD polygons of Clackamas County's own zoning layer "
            "(ZOVER), saved as the unincorporated layer's drawn_areas"
        ),
        assume=None,
    ),
    ConditionDef(
        "no_existing_dwelling",
        "site_fact",
        "The lot holds no home today. Wilsonville's Village zone writes its "
        "only quadplex standards -- Table V-1's single-family row with a "
        "7,000 sq ft minimum -- in 4.125(.23), and (.23) opens \"For lots "
        "previously developed with at least one residential unit\". A vacant "
        "Villebois lot is built under the Village Zone permit process "
        "instead (4.125(.18)(B): Specific Area Plan, Preliminary and Final "
        "Development Plans before the Development Review Board, the Pattern "
        "Book's unit types, Site Design Review), which states no quadplex "
        "standard and whose approved plans nothing here holds. So True holds "
        "the lot open; False -- a home on the roll -- lets (.23) answer it. "
        "A lot whose home was pulled down reads True, which the code would "
        "count as previously developed: the conservative way to be wrong.",
        evidence=(
            "the assessor roll on the s4 row (flats.geom.roll."
            "no_existing_dwelling): BLDGVAL 0 with LANDUSE VAC or a vacant "
            "property class is True; a building value on a residential land "
            "use or class is False; anything else unanswered"
        ),
        assume=None,
    ),
    # --- design facts: true of the building, not of the parcel ---------
    ConditionDef(
        "multi_story",
        "design_fact",
        "The building is two storeys or more. Side and rear setbacks are "
        "commonly written per storey, and a pod screened against the "
        "single-storey column is screened against a standard it can never "
        "meet.",
        evidence="the design catalog entry — Design.stories",
    ),
    ConditionDef(
        "low_rise",
        "design_fact",
        "The building sits under the height at which a code steps a standard "
        "up. Portland RM3 and RM4 ask 5 feet of side and rear setback of "
        "buildings up to 55 feet tall and 10 feet of anything above that; "
        "Lake Oswego steps lot coverage instead, 45 percent at 22 feet down "
        "to 35 above 30. Either way the threshold is the code's, not ours -- "
        "what this condition asserts is that the pod clears whichever one "
        "the cited table names. A two-storey townhome clears most such "
        "thresholds in Oregon, so it is usually true; it is registered "
        "rather than assumed because the stricter number is the one that "
        "may not be dropped by accident, and because 22 feet is close "
        "enough to a two-storey building that the answer is a measurement "
        "rather than a shrug.",
        evidence="the design catalog entry -- Design.height_ft against the cited threshold",
    ),
    ConditionDef(
        "unit_lots",
        "design_fact",
        "The four units are being platted onto lots of their own rather than "
        "sharing one. Cities state different standards for the two paths — a "
        "townhouse lot width where the quadplex row states the parcel's — and "
        "which set governs is decided by how the product is brought to "
        "market, not by the parcel.",
        evidence="the design catalog entry — Design.plat",
    ),
    ConditionDef(
        "attached_wall",
        "design_fact",
        "The property line in question is the line a party wall stands on. "
        "Codes that permit attached housing say so in the setback cell rather "
        "than in prose — Lake Oswego R-3 and R-5 both read \"10 ft exterior "
        "wall, 0 ft attached wall\" — and the second number is the whole "
        "reason four units may touch. It is a design fact and not a site one "
        "because whether a side line carries a party wall is decided by how "
        "the four units are laid out, which is the pod, not the parcel.",
        evidence="the design catalog entry — which walls the pod shares",
    ),
    # --- relief: an approval the developer applies for ------------------
    ConditionDef(
        "adjustment",
        "relief",
        "A staff-level modification of a development standard. Oregon cities "
        "generally offer one; the size of miss it will carry is what varies.",
        evidence="the jurisdiction adjustment chapter",
        tier=Tier.administrative,
    ),
    ConditionDef(
        "variance",
        "relief",
        "A discretionary modification decided on criteria at a hearing. "
        "Slower and riskier than an adjustment, and not numerically capped — "
        "a variance is granted on findings, not on how small the miss was.",
        evidence="the jurisdiction variance chapter",
        tier=Tier.discretionary,
    ),
    ConditionDef(
        "conditional_use",
        "relief",
        "Permission for a use the zone lists as conditional rather than "
        "permitted. Only available where the code enumerates it.",
        evidence="the zone conditional use list",
        tier=Tier.discretionary,
    ),
    ConditionDef(
        "judgement_review",
        "relief",
        "Approval of a use the zone PERMITS, through a review decided on "
        "judgement words -- \"compatible\", \"design character\", \"intent\" "
        "-- rather than on measurable standards. Canby's Type III site and "
        "design review (CMC 16.49.030, 16.49.040) is the case: the fourplex "
        "is listed outright and the hearing can still refuse it on fit with "
        "the neighbourhood. Kept apart from `conditional_use` because the use "
        "is not conditional; the approval is. Where ORS 197A.400 reaches the "
        "lot, both reduce to the clear and objective standards (Steph "
        "2026-10-15, FOLLOWUPS 85; flats.score.screen.CLEAR_OBJECTIVE_RELIEF).",
        evidence="the zone's site and design review chapter and its criteria",
        tier=Tier.discretionary,
    ),
    ConditionDef(
        "review_use",
        "relief",
        "Permission for a use a code lists as a REVIEW use -- a third "
        "category between permitted and conditional that Multnomah County's "
        "resource districts use throughout. MCC 39.4225 opens \"the following "
        "uses may be permitted when found by the approval authority to "
        "satisfy the applicable standards of this Chapter\", which is a "
        "decision on criteria rather than an over-the-counter permit. Kept "
        "separate from `conditional_use` because the code keeps them separate "
        "-- the same article lists both, with different sections and "
        "different findings -- and folding one into the other would report a "
        "cost the county does not charge. Tiered discretionary, the "
        "conservative of the two readings, until the Part 7 procedure is "
        "stored and says which it is.",
        evidence="the zone review-use list; MCC Chapter 39 Part 7 procedure is unread",
        tier=Tier.discretionary,
    ),
    ConditionDef(
        "planned_development",
        "relief",
        "Approval of a Planned Development overlay on the site. Multnomah "
        "County's PD, MCC 39.5300 through 39.5350, is the one place in this "
        "corpus where a rural residential zone names an attached dwelling: "
        "39.5350(A) says the housing types in a residential PD \"may include "
        "only duplexes and single family detached or attached dwellings\". "
        "It is expensive in exactly the way that sentence is cheap. A PD is a "
        "Planning Commission decision on a preliminary and then a final "
        "development plan; 39.5320 lets the PD's own standards override the "
        "base zone's on conflict, so nothing dimensional is fixed in advance; "
        "and 39.5340(A) computes the units the site may hold by dividing it "
        "by the underlying district's minimum lot area per dwelling, which in "
        "rural zones is acres. Tiered discretionary because it is a hearing "
        "with findings, not a permit counter.",
        evidence="a Planning Commission decision on a PD development plan and program",
        tier=Tier.discretionary,
    ),
    ConditionDef(
        "attached_house_division",
        "relief",
        "The four units built as four attached houses, each on its own lot, "
        "after the lot is divided. Portland's Constrained Sites overlay "
        "(33.418.040) takes away the triplex and fourplex allowance but not "
        "the attached house, which Table 110-2 allows in R20 through R2.5; "
        "33.910 defines an attached house as \"a dwelling unit, located on its "
        "own lot\", so the way round is a land division the city has to "
        "approve first, on ground the overlay says is hazardous or protected. "
        "Nothing here checks the four new lots. Logged on the bind, never "
        "taken (Steph 2026-10-04: red, way in noted).",
        evidence="a land division approved by the city, then four attached-house lots",
        tier=Tier.discretionary,
    ),
    ConditionDef(
        "state_middle_housing",
        "relief",
        "The state's middle housing law read over a city or county code that "
        "has not caught up with it. ORS 197A.420(2), as HB 2138 (2025) words "
        "it, has every county, every city of 25,000 or more and every city "
        "over 1,000 inside Metro allow all middle housing types \"on each lot "
        "or parcel zoned for residential use\" -- inside a UGB, residential "
        "base zoning, a detached house allowed, not primarily commercial, "
        "industrial, agricultural or public, and incorporated or urban "
        "unincorporated land (ORS 197A.015(12): sewer and water district, "
        "urban zoning, no future-urbanization holding designation). Where a "
        "zone meets that and its own code still refuses a quadplex, the "
        "permit is an argument with the local government, and a denial goes "
        "to LUBA; from 2027-01-01 the state model code replaces conflicting "
        "provisions of a government that has not acted (OAR 660-046-0040). "
        "Offered only on zones read against every exception (Steph "
        "2026-09-30, FOLLOWUPS 21(b)). Tiered discretionary: a real path, "
        "slow and uncertain, never a GREEN.",
        evidence="the city or county's middle housing ordinance or DLCD's compliance finding",
        tier=Tier.discretionary,
    ),
)

CONDITIONS: dict[str, ConditionDef] = {c.name: c for c in _C}

#: A site fact whose truth carries another with it. `alley_at_rear` is a
#: statement about WHICH line abuts the alley, so holding it is holding
#: `abuts_alley`; the two per-line facts are the only way `abuts_alley` is
#: ever answered, so a parent observed False settles both children too.
#: `configure` applies this in both directions and refuses an observation
#: that contradicts it (a rear alley on a lot said to abut none), because a
#: registry that lets the pair drift apart has split one concept into two.
#: `civic_corridor_setback_all_streets` is the same shape the other way
#: round -- every street line on a Map 130-1 stretch is at least one -- so a
#: lot asserted onto the 20 ft maximum is also held to the 10 ft minimum,
#: and a lot with no line on a stretch has not every line on one.
ENTAILS: dict[str, tuple[str, ...]] = {
    "alley_at_rear": ("abuts_alley",),
    "alley_at_side": ("abuts_alley",),
    "civic_corridor_setback_all_streets": ("civic_corridor_setback",),
}


def close_entailed(observed: Mapping[str, bool]) -> dict[str, bool]:
    """Close a set of observations under ENTAILS, both ways.

    A child observed True makes each parent True; a parent observed False
    makes each child False where the child was not stated. A child True
    against a parent stated False is refused: two sources disagree and
    nothing here can pick. Names are not validated -- ``configure`` does that
    -- so the closure can be applied to a raw data-layer answer first.
    """
    out = dict(observed)
    for child, parents in ENTAILS.items():
        if out.get(child) is True:
            for parent in parents:
                if out.get(parent) is False:
                    raise ValueError(
                        f"{child} observed True but {parent} observed False -- "
                        f"holding {child} is holding {parent}"
                    )
                out[parent] = True
    for child, parents in ENTAILS.items():
        if child not in out and any(out.get(p) is False for p in parents):
            out[child] = False
    return out

#: Site facts that answer a rule reaching only a LAND DIVISION, each with the
#: fact that holds the lot for it. A land-division rule does not reach the pod
#: built as one building on the one lot it stands on; it reaches the pod as
#: four townhouses on four unit lots, which is a land division (ruling
#: 2026-10-15-townhomes-separate-lots). The child names no standard of its
#: own: ``configure`` folds it into the parent on the townhouse form (the
#: parent becomes True where either is, unknown where neither is True and
#: either is unknown) and leaves it out on the one-lot form. The bridge
#: screens the townhouse twin wherever a child is not answered False
#: (``flats.ingest.quadfit._plat_matters``), so the twin's colour is its own.
#: Johnson Creek's South subdistrict (33.537.140.E) and Flood Risk Area
#: (33.537.160) are the case (FOLLOWUPS 58, 2026-11-08).
LAND_DIVISION_FOLDS: dict[str, str] = {
    "pdx_johnson_creek_land_division": "pdx_johnson_creek_unmeasured",
}


def fold_land_division(observed: Mapping[str, bool], *, unit_lots: bool) -> dict[str, bool]:
    """``observed`` with each :data:`LAND_DIVISION_FOLDS` child folded into
    its parent on the townhouse form, and dropped on the one-lot form.

    A name absent from ``observed`` is unknown, as in ``configure``: on the
    townhouse form a parent stays absent unless either fact is True or both
    are False."""
    out = dict(observed)
    for child, parent in LAND_DIVISION_FOLDS.items():
        kid = out.pop(child, None)
        if not unit_lots:
            continue
        mum = out.get(parent)
        if kid is True or mum is True:
            out[parent] = True
        elif kid is False and mum is False:
            out[parent] = False
        else:
            out.pop(parent, None)
    return out


#: Conditions whose truth we assert rather than observe. A configuration
#: leaning on one of these cannot be GREEN — it is our belief, not a fact.
ASSUMED = frozenset(c.name for c in _C if c.kind == "site_fact" and c.assume is not None)

#: The three site facts about what zone lies across the lot lines, answered
#: from quadfit's per-line reading of the fabric (`flats.geom.neighbour`)
#: against each layer's own list of which of its codes are which
#: (``Layer.neighbours``). Named here because the loader has to know which
#: conditions a layer may declare a neighbour list for: any other name in
#: that block is a typo, or a fact the fabric cannot answer.
NEIGHBOUR_ZONE_CONDITIONS: tuple[str, ...] = (
    "abuts_residential_zone",
    "abuts_lower_density_zone",
    "abuts_nonresidential_zone",
    "abuts_commercial_zone",
    "washington_411_beside_r5_r6",
    "washington_411_beside_residential",
    "washington_411_beside_column_4",
    "washington_411_beside_column_5",
    "washington_411_beside_column_6",
    "abuts_industrial_zone",
)

#: The site facts about what open land lies across the lot lines, answered
#: from quadfit's per-line reading of Metro's ORCA layer (`flats.geom.park`)
#: against each layer's own list of which ORCA unit types its code calls a
#: park (``Layer.parks``). Named for the same reason as the neighbour facts:
#: the loader refuses any other name in that block.
PARK_CONDITIONS: tuple[str, ...] = ("abuts_park",)

#: The site facts a layer may answer from an area it draws itself
#: (``Layer.drawn_areas``, :mod:`flats.geom.drawn`): a boundary the code puts
#: inside a zone -- on a map nobody publishes as data, in a layer the city
#: publishes apart from its zoning, or along a line the code names in words.
DRAWN_CONDITIONS: tuple[str, ...] = (
    "abuts_cooper_mountain_nature_park",
    "beaverton_downtown_connections_unmeasured",
    "beaverton_downtown_corner_enhancement",
    "beaverton_significant_grove",
    "bethany_asc_1",
    "bethany_asc_1a",
    "bethany_asc_3",
    "cedar_mill_asc12_road",
    "clackamas_historic_landmark",
    "cooper_mountain_parks_overlay",
    "cooper_mountain_resource_overlay",
    "east_hillsboro_city_standards",
    "fairview_outside_storefront_district",
    "forest_grove_historic_district",
    "fuller_road_station_community",
    "gladstone_parking_exception_area",
    "gladstone_town_center",
    "happy_valley_center_overlay",
    "hillsboro_center_core",
    "hillsboro_downtown_plan_district",
    "inside_mapped_use_area",
    "inside_urban_service_district",
    "king_city_regulating_plan_reserved",
    "north_bethany_kaiser_main_street",
    "north_bethany_park_blocks",
    "north_bethany_special_setbacks",
    "north_of_marine_drive",
    "oregon_city_historic_overlay",
    "oregon_city_park_place",
    "oregon_city_south_end",
    "oregon_city_thimble_creek",
    "pdx_east_corridor_min_far_half",
    "pdx_east_corridor_min_far_one",
    "pdx_ec_122nd_avenue",
    "pdx_eastern_pattern_area",
    "pdx_gateway_min_far",
    "pdx_glendoveer_lr75",
    "pdx_hayden_island",
    "pdx_johnson_creek_impervious",
    "pdx_johnson_creek_land_division",
    "pdx_johnson_creek_unmeasured",
    "pdx_kenton_building_line",
    "pdx_kenton_min_far",
    "pdx_lombard_subdistrict_a",
    "pdx_hollywood_min_far",
    "pdx_min_site_frontage_area",
    "pdx_ni_building_line",
    "pdx_nw_min_far_cm2",
    "pdx_nw_min_far_cm3",
    "pdx_nw_residential_limited",
    "pdx_plan_district_unmeasured",
    "pdx_south_shore",
    "pdx_special_building_setback",
    "pdx_wp_max_far_half",
    "pdx_wp_min_far",
    "pdx_wp_subdistrict_c",
    "raleigh_hills_asc_u",
    "rockwood_design_district",
    "sandy_bornstedt_village",
    "south_hillsboro_plan_district",
    "sunnyside_village_resource_protection",
    "tigard_bridgeport_village",
    "troutdale_airport_surface",
    "troutdale_cfec_parking_area",
    "troutdale_town_center",
    "washington_408_accessway",
    "washington_local_street_connectivity",
    "washington_pedestrian_bicycle_district",
    "washington_plan_review",
    "washington_plan_rule_unmeasured",
    "washington_special_area_street",
    "whvs_plan_district",
    "willamette_historic_district",
    "wilsonville_iamp_overlay",
    "wilsonville_future_street",
)

#: The site facts about what zone lies across the STREET from a street lot
#: line, read per line (``flats.geom.neighbour.street_lines_clear``) against
#: the same ``Layer.neighbours`` block and never answered for a whole lot:
#: the rules that turn on them are rules about one street line, and each
#: reaches the envelope through a per-line field, not a variant.
ACROSS_STREET_CONDITIONS: tuple[str, ...] = ("faces_residential_zone_across_street",)


def condition(name: str) -> ConditionDef:
    """Look up a condition, refusing anything unregistered.

    The refusal is the point. A screen that accepts ``"affordability"`` beside
    ``"affordable"`` silently splits one lever into two, and the batch view
    then offers the user both.
    """
    try:
        return CONDITIONS[name]
    except KeyError:
        raise KeyError(
            f"unknown condition {name!r} — register it in flats/rules/conditions.py"
        ) from None


def of_kind(kind: Kind) -> tuple[ConditionDef, ...]:
    return tuple(c for c in _C if c.kind == kind)


def electives() -> tuple[ConditionDef, ...]:
    """Conditions the developer chooses — the levers a batch view offers."""
    return of_kind("elective")


def site_facts() -> tuple[ConditionDef, ...]:
    """Conditions about the parcel — overridable on one lot, assumed on many."""
    return of_kind("site_fact")


def design_facts() -> tuple[ConditionDef, ...]:
    """Conditions about the building — settled by the catalog, not the lot."""
    return of_kind("design_fact")


def reliefs() -> tuple[ConditionDef, ...]:
    """Approvals the developer may apply for."""
    return of_kind("relief")


def deepest(tiers: Iterable[Tier]) -> Tier:
    """The hardest ask in a group — what the whole configuration costs.

    A configuration needing one administrative adjustment and one variance
    costs a variance. Taking the maximum rather than the count is deliberate:
    two staff-level asks are still a staff-level project, while one hearing
    makes it a hearing project.
    """
    found = list(tiers)
    return max(found, key=lambda t: t.rank) if found else Tier.as_of_right


__all__ = [
    "ACROSS_STREET_CONDITIONS",
    "ASSUMED",
    "ASSUMED_TIER",
    "ASSUMED_USE_TIER",
    "CONDITIONS",
    "DRAWN_CONDITIONS",
    "ENTAILS",
    "LAND_DIVISION_FOLDS",
    "NEIGHBOUR_ZONE_CONDITIONS",
    "PARK_CONDITIONS",
    "ConditionDef",
    "close_entailed",
    "Kind",
    "Tier",
    "condition",
    "deepest",
    "design_facts",
    "electives",
    "fold_land_division",
    "of_kind",
    "reliefs",
    "site_facts",
]
