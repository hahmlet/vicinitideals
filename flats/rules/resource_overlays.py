"""Mapped stream, wetland, habitat and flood areas the code builds in only
with a permit -- each one a closer look, never a pass (FOLLOWUPS 42(b)/(c)).

quadfit's s5o lays every overlay in ``Lot Analysis/quadfit/config/overlays.yaml``
over the lots and records, per lot, whether it touches each one
(``ovl_<key>``). It gives each overlay one of three actions, read from the
city's code on 2026-07-27 and after:

* ``carve`` -- the code forbids building there. s5o takes the ground off the
  envelope (``carve_wkb``), and FLATS places the building on what is left.
* ``kill`` -- the code makes everything there a hearing. Portland's
  environmental zones are the z overlay's triggers (``constrained_sites_overlay``,
  33.418.030), a use rule in the corpus. Milwaukie's and Oregon City's
  Willamette Greenways were kills until 2026-12-12, when Steph ruled a lot
  needing the greenway permit YELLOW in both (rulings.yaml
  2026-12-12-greenway-permit-yellow-*): they are flags now, below, and
  Milwaukie's use rule on ``willamette_greenway_zone`` stays.
* ``flag`` -- the code lets a house go up there, with a permit, a report,
  mitigation planting or a raised floor. Nothing is taken off the lot.

Until 2026-10-05 FLATS read the third kind only as square feet a city's net
area may deduct, so a lot touching one passed GREEN with nothing said: 5,482
Washington County greens on mapped habitat, 1,756 in a Clean Water Services
corridor, 2,917 on Clackamas habitat, 1,099 in the FEMA flood fringe. Each
of those is a permit a builder has to get and price, so it is a closer look
(YELLOW), exactly as the planted strip and the 5-15% slope are. The flag
itself never takes ground. Phase 2 (2026-10-05) read each one's sentences
and, where the code forbids the pod inside the area -- a Clean Water Services
corridor, Milwaukie's and Gladstone's water quality areas, the Clackamas,
Milwaukie and Gladstone habitat caps, Wilsonville's SROZ, West Linn's
riparian corridors -- quadfit carves the same map under a ``*_core`` (or
``west_linn_rci_resource`` / ``west_linn_wra_riparian``) key as well. The
flag stays on the lot whose pod clears the area: the letter, the planting
and the plan are still owed.

Portland's three environmental zones sit here too. A lot the z covers is RED
on the use rule already; the few the city's z map leaves out while its
environmental-zone map touches them are a map disagreement, and a person
reads the lot rather than the screen picking a side. Since 2026-10-06 quadfit
also carves what 33.430 and 33.465 leave no building on (``pdx_ezone_*_core``:
the p resource area plus 5 ft, the c resource area, all of v), so the pod is
placed off it first. Portland's River Environmental overlay ("e", 33.475)
is carved whole the same way since 2026-11-18 (``pdx_river_e``): its one
by-right path for a house caps disturbance inside it at Table 475-4 less the
site outside it, and anything more goes to River Review. It is no z trigger,
so it carries no flag (CLEARED). Wood Village's WQR and HCA (WVDC 430.170) carve under the
Metro keys and are flagged under ``wood_village_*`` for the plan 430.190 asks.

The carves quadfit held before 2026-10-05 had no flag of their own, so a lot
whose pod cleared one passed GREEN with nothing said: 47 lots in the
2026-10-07 weekly, on Gresham's, Tualatin's and West Linn's no-build maps and
Troutdale's (FOLLOWUPS 50). Each city's sentence was read for what it asks of
a site that holds the area while the building stays out of it. Where it asks
for something -- a construction management plan or an exemption form, a
surveyed boundary, a delineation, the boundary on the application -- the same
map is flagged under a ``*_site`` key. Where it asks for nothing, the carve is
in CLEARED below with the sentence that says so.

Touch-only: quadfit's ``ovl_<key>`` is True when any part of the lot is in
the area. Several codes reach 25 to 100 ft past it (Wilsonville 4.139.05,
Milwaukie 19.402.3.A, Gladstone 17.25.020(A)); a lot
inside that reach but outside the polygon is not flagged. That is the
under-reach overlays.yaml records for each of them. Happy Valley's 100 ft
(16.34.060.A.1) is held since 2026-12-05 by ``happy_valley_nroz_reach``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Permit:
    """One mapped area a house goes up in only with a permit."""

    #: quadfit's overlay key; s5o's column is ``ovl_<key>``.
    key: str
    #: What the area is, said to somebody reading a lot page.
    words: str
    #: Where the code says so, as quadfit's overlays.yaml read it.
    cite: str
    #: The standing ruling (its id in ``flats/config/rulings.yaml``) under
    #: which a lot touching the area is RED outright, whatever would fit
    #: beside it (:func:`red_on`, read as :attr:`LotFacts.open_space`); ''
    #: where touching is a closer look (:func:`permits_on`).
    red_ruling: str = ""

    @property
    def column(self) -> str:
        return f"ovl_{self.key}"


#: The state's own permit, which binds whatever a city's wetland map says
#: (FOLLOWUPS 42(d)): both DSL maps are laid over every jurisdiction.
_STATE_FILL = (
    "ORS 196.810(1)(a): removing material from or filling a wetland needs a Department of "
    "State Lands permit (wetlands are waters of this state, ORS 196.800(16)-(17); fill is "
    "50 cubic yards or more at one location, ORS 196.800(3))"
)

#: What a site holding the area owes while the building stays out of it
#: (FOLLOWUPS 50): Gresham asks for a plan within 50 ft and a form beyond it.
_GRESHAM_NRO = (
    "GDC 5.0703(A)(1) and 5.0706(A) (a construction management plan within 50 ft of the "
    "resource area, Type I); 5.0705(A)(3) (an NRO exemption form beyond 50 ft)"
)
_WEST_LINN_WRA = (
    "WLCDC 32.060 (an application for development on property containing a WRA meets the "
    "approval criteria); 32.020(B) (the owner's burden; a survey or delineation on request)"
)

#: Every quadfit overlay whose action is ``flag``, and Portland's three
#: environmental zones. ``flats/tests/test_resource_overlays.py`` holds this
#: list against overlays.yaml, so an overlay added there cannot go unread here.
PERMITS: tuple[Permit, ...] = (
    Permit(
        "pdx_ezone_p",
        "Portland environmental protection zone (p) the city's z map leaves out",
        "PCC 33.430; 33.418.030.A puts a z on every R20-R2.5 lot it touches",
    ),
    Permit(
        "pdx_ezone_c",
        "Portland environmental conservation zone (c) the city's z map leaves out",
        "PCC 33.430; 33.418.030.A puts a z on every R20-R2.5 lot it touches",
    ),
    Permit(
        "pdx_ezone_v",
        "Portland Pleasant Valley natural resource overlay (v) the city's z map leaves out",
        "PCC 33.418.030.A (z trigger)",
    ),
    Permit(
        "metro_wetlands",
        "a wetland on Metro's regional inventory",
        "DSL removal-fill applies to the wetland footprint itself (overlays.yaml metro_wetlands)",
    ),
    Permit(
        "wood_village_wqr",
        "on or within 100 ft of a Wood Village water quality resource area (stream or "
        "wetland corridor)",
        "WVDC 430.190 (a Construction Management Plan before any permit in a WQRA); "
        "430.140.A-B (the section, and the plan, reach 100 ft beyond it); "
        "430.170.A forbids new structures inside it",
    ),
    Permit(
        "wood_village_hca",
        "on or within 100 ft of a Wood Village habitat conservation area",
        "WVDC 430.140.A-B (the section, and a Construction Management Plan, reach 100 ft "
        "beyond it) and 430.210.A(7) (the HCA marked and kept undisturbed through "
        "construction); 430.170.A forbids new structures inside it",
    ),
    # Wood Village's WQ Map is only "a general indicator" of its stream
    # corridors (streams-207, 2026-12-07): the federal stream map is held at
    # Table 1's widest corridor plus the section's 100 ft reach.
    Permit(
        "wood_village_wqr_nhd",
        "within 300 ft of a stream on the federal stream map (Wood Village's stream corridor "
        "reaches up to 200 ft on steep ground and its rules 100 ft beyond that, and its own "
        "map is only a general indicator: the corridor is fixed in the field)",
        "WVDC 430.140.D(1) ('The WQ Map is a general indicator of the location of vegetated "
        "corridors'), 430.130 Table 1 (15 to 200 ft by the stream's class and the slope beside "
        "it, neither measured here), 430.140.A and H (the section reaches 100 ft beyond the "
        "corridor), 430.170.A (no new structures in it)",
    ),
    Permit(
        "dsl_lwi_wetlands",
        "a wetland on the state's approved local wetland inventory",
        _STATE_FILL,
    ),
    Permit(
        "dsl_nwi_wetlands",
        "a wetland or pond on the National Wetlands Inventory",
        _STATE_FILL,
    ),
    Permit(
        "washington_cws_corridor",
        "a Clean Water Services vegetated corridor beside a stream or wetland",
        "Clean Water Services Design and Construction Standards, Chapter 3: a Service Provider "
        "Letter, an alternatives analysis and mitigation (Metro Title 3 map as proxy)",
    ),
    Permit(
        "washington_habitat",
        "mapped Goal 5 habitat",
        "Metro Title 13 as each Washington County jurisdiction applies it through its own Goal 5 "
        "overlay (Metro's map as proxy); CDC 422-2 reaches only a property that contains "
        "Significant Habitat, so an unincorporated lot clear of the county's adopted 2024 SNR map (10 ft from "
        "upland habitat, 50 ft from riparian, 200 ft from a stream only the federal map draws) is released (flats.ingest.quadfit.washington_habitat_released)",
    ),
    Permit(
        "hillsboro_snro",
        "a Hillsboro significant natural resource site or its impact area",
        "Hillsboro CDC 12.27.220.A.9.b (a written verification of exemption, boundaries "
        "verified and fenced) or 12.27.220.B (a Significant Natural Resource Permit)",
    ),
    Permit(
        "clackamas_hca",
        "a Clackamas County habitat conservation area",
        "ZDO 706.02(A): the district is a parcel holding an HCA and any area under 100 ft outside one "
        "(a lot 100 ft or more from every High, Moderate or Low HCA is released, "
        "flats.ingest.quadfit.clackamas_hca_released); 706.05 prohibits no dwelling; "
        "706.06/706.10 require a construction management plan and an HCA development permit",
    ),
    Permit(
        "clackamas_wqra",
        "a Clackamas County water quality resource area",
        "ZDO 709.05 prohibits no dwelling; 709.06/709.10 require a construction management plan "
        "and a WQRA development permit; inside CCSD No. 1 or SWMACC, which 709.02 leaves out, WES "
        "Buffer Standards 2.2 (April 2023) require the WQRA boundary verification and permit instead",
    ),
    # The WQRAs the county's map leaves out (FOLLOWUPS 236, 2026-11-30): ZDO
    # 709.02 sets the boundary by the text, not the map, and says some are not
    # on it. The federal stream map and the two wetland maps are held at Table
    # 709-1's widest corridor, 200 ft, because the resource's class and the
    # slope beside it are not measured; a stream line, being the channel's
    # centre, carries a 25 ft coordinator margin on top. Natural lakes
    # (709.02(3)) joined on 2026-11-30 (clack-709-nhd). A closer look only.
    # In the Oak Lodge district the slope is measured toward each lot, and one
    # clear of the measured corridor is let go (flats.ingest.stream_corridor,
    # FOLLOWUPS 349, 2026-12-23).
    *(
        Permit(
            key,
            f"within {reach} ft of {source} (Clackamas County's water quality resource area "
            "reaches up to 200 ft from a stream or wetland on steep ground, and the county's own "
            "map does not show every one: a WQRA boundary verification decides it)",
            "ZDO 709.02 (the district is every parcel holding a WQRA; the text, not the WQRA Map, "
            "sets its boundary, and 'there may be WQRAs not shown on the WQRA Map'); Table 709-1 "
            "(a corridor of 15 to 200 ft from the edge of bankfull stage or a wetland's delineated "
            "edge by the resource's class and the slope beside it, not measured to clear this lot); 709.06 (a construction management "
            "plan, WQRA Boundary Verification, and a WQRA Development Permit in the WQRA)",
        )
        for key, reach, source in (
            ("clackamas_wqra_nhd", 225, "a stream line on the federal stream map"),
            ("clackamas_wqra_nhd_area", 200, "a river's area on the federal stream map"),
            ("clackamas_wqra_nhd_lake", 200, "a lake on the federal stream map"),
            ("clackamas_wqra_lwi", 200, "a wetland on DSL's local wetland inventory"),
            ("clackamas_wqra_nwi", 200, "a wetland on the National Wetlands Inventory"),
        )
    ),
    Permit(
        "west_linn_rci",
        "a riparian corridor on West Linn's water resource map",
        "WLCDC 32.120(A); Table 32-2 row D",
    ),
    Permit(
        "west_linn_flood",
        "West Linn's flood management area",
        "WLCDC 27.020 (a flood management area permit) and 27.070/27.080 (floor elevation)",
    ),
    Permit(
        "wilsonville_sroz",
        "Wilsonville's Significant Resource Overlay Zone or its 25 ft impact area",
        "WDC 4.139.02 (a Significant Resource Impact Report); 4.139.03(.04)",
    ),
    Permit(
        "happy_valley_nroz",
        "Happy Valley's Natural Resources Overlay Zone",
        "HV LDC 16.34.060 (further environmental review; map verification)",
    ),
    Permit(
        "happy_valley_nroz_reach",
        "within 100 ft of Happy Valley's Natural Resources Overlay Zone (map verification is "
        "the Planning Official's call)",
        "HV LDC 16.34.060.A.1 (development may skip map verification only where it is clearly "
        "at least 100 ft from the NROZ with no impact)",
    ),
    Permit(
        "happy_valley_slope",
        "Happy Valley's Steep Slopes Development Overlay Zone",
        "HV LDC 16.32.020 and 16.34.060 (a review trigger)",
    ),
    Permit(
        "milwaukie_hca",
        "a Milwaukie habitat conservation area",
        "MMC 19.402.5.A; Table 19.402.3.K (Type I review, 19.402.11.D mitigation planting)",
    ),
    Permit(
        "milwaukie_wqr",
        "a Milwaukie water quality resource (vegetated corridor)",
        "MMC 19.402.5.A; Table 19.402.3.K and 19.402.6.B (limited disturbance, Type I review)",
    ),
    Permit(
        "milwaukie_wetlands",
        "a wetland on Milwaukie's inventory",
        "MMC 19.402.3.A and 19.402.3.D.2",
    ),
    Permit(
        "gladstone_hca",
        "a Gladstone habitat conservation area",
        "GMC 17.25.060 (an HCA development permit); 17.25.100 Table 3 caps the disturbance area; "
        "17.25.020(A): the district is a parcel holding an HCA and any area under 100 ft outside one "
        "(a lot 150 ft or more from every High, Moderate or Low HCA, the 100 ft plus a 50 ft "
        "margin for the regional map's unstated accuracy, is released, "
        "flats.ingest.quadfit.gladstone_hca_released)",
    ),
    Permit(
        "gladstone_wq",
        "a Gladstone water quality resource area",
        "GMC 17.27.040(3)(a) (subject to review) and 17.27.045(1)(a) (no practicable alternative)",
    ),
    Permit(
        "tualatin_wfa",
        "Tualatin's Wetlands Fringe Area",
        "TDC 71.030 and 71.040(1) (an Oregon-licensed engineer's certification)",
    ),
    Permit(
        "tualatin_stream_piped",
        "a piped stream on Tualatin's map",
        "TDC 72.040(3)(a)-(b) measure the buffer from a top of bank a pipe does not have",
    ),
    Permit(
        "gresham_hcra_site",
        "a Gresham natural resource area on the site (the building is kept out of it)",
        _GRESHAM_NRO,
    ),
    Permit(
        "gresham_wetlands_site",
        "a Gresham wetland or its 50 ft buffer on the site (the building is kept out of it)",
        _GRESHAM_NRO,
    ),
    # GDC Article 5, read end to end 2026-11-28 (FOLLOWUPS 222); the ground
    # each map holds is carved under its own key in quadfit's overlays.yaml.
    Permit(
        "gresham_hgro_site",
        "Gresham's Hillside and Geologic Risk Overlay on the site (the building is kept out of it)",
        "GDC 5.0210(A)(1) (on a lot with 6,000 sq ft outside the overlay, all permanent and "
        "temporary disturbance outside it); 5.0208(A) (the rest retained in a natural state and "
        "protected during construction); Table 5.0206-1 (Type I, on a geotechnical certification, "
        "5.0207)",
    ),
    Permit(
        "gresham_pra",
        "a Gresham Potential Resource Area (an unreviewed potential wetland) on the site",
        "GDC 5.0703(A)(4) and (B) (a Type I review for wetlands over the disturbance and 100 ft "
        "around it; a wetland found becomes a Resource Area with its buffer); 5.0704(B)",
    ),
    Permit(
        "gresham_butte_scenic_site",
        "Gresham's Butte Scenic View Overlay on part of the lot (the building is kept out of it)",
        "GDC 5.0604(A) (triplexes, quadplexes and townhouses prohibited in the GBSV District); "
        "5.0602 (the boundary on Map 5.0610)",
    ),
    # Touching it is RED, not a closer look: Steph's 2026-11-18 open-space
    # words, extended to Gresham by the coordinator (rulings.yaml 2026-11-28-gresham-open-space-red).
    Permit(
        "gresham_open_space_site",
        "Gresham's Open Space Overlay District reaches this lot; a lot touching mapped open "
        "space is red (Steph 2026-11-18, extended to Gresham 2026-11-28)",
        "GDC 5.0520(A) (no market-rate dwelling among the uses permitted in the OS district); "
        "5.0521 (density transfer off the OS part); 5.0532 (limit intrusion of buildings, parking "
        "and driveways); ruling 2026-11-28-gresham-open-space-red",
        red_ruling="2026-11-28-gresham-open-space-red",
    ),
    Permit(
        "troutdale_veco_site",
        "Troutdale's vegetation corridor or steep slope district on the site (the building is kept out of it)",
        "TDC 4.311(A) (the boundary set at the development proposal by a licensed surveyor's "
        "topographic and slope analysis, and a wetland delineation if applicable)",
    ),
    Permit(
        "fairview_nrl_site",
        "a Fairview creek or wetland protection area on the site (the building is kept out of it)",
        "FMC 19.106.070(A) (a Type I boundary verification unless the site plan shows the building "
        "more than 40 ft from the mapped area)",
    ),
    Permit(
        "west_linn_wra_stream_site",
        "a West Linn stream water resource area on the property (the building is kept out of it)",
        _WEST_LINN_WRA,
    ),
    Permit(
        "west_linn_wra_ephemeral_site",
        "a West Linn ephemeral stream water resource area on the property (the building is kept out of it)",
        _WEST_LINN_WRA,
    ),
    Permit(
        "west_linn_wra_riparian_site",
        "a West Linn riparian corridor stream area on the property (the building is kept out of it)",
        _WEST_LINN_WRA,
    ),
    Permit(
        "west_linn_wetlands_site",
        "a West Linn wetland water resource area on the property (the building is kept out of it)",
        _WEST_LINN_WRA,
    ),
    Permit(
        "tualatin_nrpo_site",
        "a Tualatin greenway or natural area on the site (the building is kept out of it)",
        "TDC 72.040(3)(c) (the boundary, a wetland delineation, top of bank, topography and a "
        "vegetation inventory on the application); 72.060(3) (building setback as a condition)",
    ),
    Permit(
        "tualatin_stream_buffer_site",
        "a Tualatin 50 ft stream buffer on the site (the building is kept out of it)",
        "TDC 72.040(3)(c) (the boundary, a wetland delineation, top of bank, topography and a "
        "vegetation inventory on the application)",
    ),
    Permit(
        "fema_sfha",
        "the FEMA 100-year flood area outside the floodway",
        "fringe building stays by right with elevation and fill standards (Gresham GDC 5.0120, "
        "Troutdale Development Code 14.025.B.1 and 14.040.H.1, MCC 39.5030, PCC 24.50; West Linn 27.070)",
    ),
    # Portland's own flood map beside FEMA's (FOLLOWUPS 202, 2026-11-18): the
    # same conditions, so the same closer look, under its own key so a lot
    # says which map put it there.
    Permit(
        "pdx_flood_1996",
        "Portland's 1996 flood area (the City's Composite February 1996 Flood Inundation Area)",
        "PCC 24.50.040 E adopts the map; 24.50.050 J sets the flood protection elevation 2 ft "
        "above the 1996 flood (1 ft by the Columbia); 24.50.060 F.2.a lowest floor at or above it, "
        "G.2.c 1:1 compensating excavation for fill",
    ),
    # Portland's unmapped watercourses and its greenway letters (reread-gaps,
    # 2026-12-08; quadfit overlays.yaml says which layer and why).
    Permit(
        "pdx_watercourse_nhd",
        "within 50 ft of a stream on the federal stream map (Portland makes any watercourse "
        "draining about an acre a flood hazard area with a floodway at least 15 ft wide, set "
        "case by case; no city map shows it)",
        "PCC 24.50.050 I (unidentified watercourse flood zones, floodway at least 15 ft); "
        "24.50.060 D (no building in a floodway without an engineer's no-rise analysis)",
    ),
    Permit(
        "pdx_greenway",
        "Portland's Greenway overlay (n, r, g, i or q on the zoning map)",
        "PCC 33.440.310.A (new development needs greenway review) and 33.440.350.A (the "
        "Willamette Greenway design guidelines must be met)",
    ),
    # Portland's River General and River Recreational overlays (cards-live-clack,
    # 2026-12-10; quadfit overlays.yaml pdx_river_gr says which layer and why).
    Permit(
        "pdx_river_gr",
        "Portland's River General or River Recreational overlay (g* or r* on the zoning map)",
        "PCC 33.475.210 (nothing but river-dependent development within 50 ft of the top of "
        "the bank) and 33.475.200.B (r* admits only river-dependent recreation)",
    ),
    # Unincorporated Multnomah's own Part 5 maps (FOLLOWUPS 232, read
    # 2026-11-29; quadfit overlays.yaml multco_* says which layer and why).
    # Each asks for a county permit whose criteria nothing here measures.
    Permit(
        "multco_flood_1996",
        "the county's 1996 flood area (an area of special flood hazard in unincorporated Multnomah)",
        "MCC 39.5005 (the February 1996 flood area outside the FIRM is special flood hazard); "
        "39.5015(A) a flood permit; 39.5030 development standards",
    ),
    Permit(
        "multco_sec",
        "the county's Significant Environmental Concern overlay (SEC)",
        "MCC 39.5505(A), 39.5510(A)(1) (an SEC permit for all development); 39.5530 (Type II "
        "criteria, among them 'balance functional considerations' and 'compatible with the "
        "character')",
    ),
    Permit(
        "multco_sec_s",
        "the county's Significant Streams overlay (SEC-s)",
        "MCC 39.5505(A), 39.5510(A)(1) (an SEC permit for all development); 39.5550, 39.5590",
    ),
    Permit(
        "multco_sec_h",
        "the county's Significant Wildlife Habitat overlay (SEC-h)",
        "MCC 39.5505(A), 39.5510(A)(1) (an SEC permit for all development); 39.5540",
    ),
    Permit(
        "multco_sec_wr",
        "the county's Significant Water Resources overlay (SEC-wr)",
        "MCC 39.5505(A), 39.5510(A)(1) (an SEC permit for all development); 39.5590",
    ),
    Permit(
        "multco_willamette_greenway",
        "the county's Willamette River Greenway overlay (WRG)",
        "MCC 39.5905, 39.5910 (a Greenway Permit for any use); 39.5930 (findings of "
        "compatibility with the Greenway Design plan)",
    ),
    Permit(
        "multco_geologic_hazard",
        "the county's Geologic Hazards overlay (GH)",
        "MCC 39.5075 (no development on the mapped hazard area but by a Geological Hazards "
        "permit); 39.5090 (the permit standards)",
    ),
    # Portland's Scenic Resource overlay "s" (FOLLOWUPS 204 item 1,
    # 2026-11-18). The scenic corridor setback is drawn per street line
    # (setback_scenic_corridor_ft); the chapter's other standards are not
    # measured, so the lot is a closer look whether or not the pod clears it.
    Permit(
        "pdx_scenic",
        "Portland's Scenic Resource overlay zone (s)",
        "PCC 33.480.035 (any development within the zone); 33.480.040.B.2 (the scenic corridor "
        "setback, structure length, landscaped setback and the trees in it); 33.480.040.A.2.a "
        "(view corridor height limits); 33.480.050 (tree review)",
    ),
    # Oregon City's Geologic Hazards Overlay (FOLLOWUPS 204 item 2,
    # 2026-11-18): the review reaches the whole property, so a pod standing
    # clear of the carved landslide and slope ground still owes it. A
    # measurable review that may add conditions (Steph 2026-10-14), held as
    # happy_valley_slope is.
    Permit(
        "oregon_city_geohazard",
        "Oregon City's Geologic Hazards Overlay Zone",
        "OCMC 17.44.025 (a property that contains a mapped area needs the chapter's approval); "
        "17.44.050 (geotechnical report); 17.44.060.I.2 (graded and covered ground capped at half "
        "the lot or 4,000 sq ft); 17.44.060.L (the review authority may impose conditions)",
    ),
    # Clackamas County's mass movement hazard areas (FOLLOWUPS 204,
    # 2026-11-18), held as Oregon City's geologic hazards are: the mapped
    # landslide ground is carved, and a lot holding any of it whose pod stands
    # clear still owes a permit the county may attach conditions to (Steph
    # 2026-10-14). Steph ruled both halves 2026-11-18 (rulings.yaml
    # 2026-11-18-clackamas-landslide-under-building-red): RED when the
    # building cannot be fitted clear of the mapped ground, YELLOW when the
    # lot holds some and the building fits clear. Two of DOGAMI's layers, so
    # two areas.
    Permit(
        "clackamas_landslide",
        "a landslide deposit on the state's landslide map (Clackamas County mass movement hazard area)",
        "ZDO 1003.02(A) (a mass movement hazard area development permit for development in areas "
        "of land movement, slump or earth flow, or mud or debris flow); 1003.02(B)(2)-(3) (an "
        "engineering geologic study that establishes the site is stable; the county may attach "
        "conditions); 1003.02(B)(5) (DOGAMI's maps the principal source)",
    ),
    Permit(
        "clackamas_landslide_scarp",
        "a landslide scarp on the state's landslide map (Clackamas County mass movement hazard area)",
        "ZDO 1003.02(A) (a mass movement hazard area development permit for development in areas "
        "of land movement, slump or earth flow, or mud or debris flow); 1003.02(B)(2)-(3) (an "
        "engineering geologic study that establishes the site is stable; the county may attach "
        "conditions); 1003.02(B)(5) (DOGAMI's maps the principal source)",
    ),
    # Gladstone holds the same state map to a study at building permit, not a
    # land-use bar: a flag only, never carved (ruling
    # 2026-11-18-gladstone-landslide-yellow-note).
    Permit(
        "gladstone_landslide",
        "a landslide deposit on the state's landslide map (Gladstone requires a soils report or "
        "engineering study before the building permit)",
        "GMC 17.58.020(2) (the building official 'shall require soils reports and/or engineering "
        "studies before issuing a building permit for ... construction ... involving soils with "
        "restrictive features such as instability'); ruling 2026-11-18-gladstone-landslide-yellow-note",
    ),
    Permit(
        "gladstone_landslide_scarp",
        "a landslide scarp on the state's landslide map (Gladstone requires a soils report or "
        "engineering study before the building permit)",
        "GMC 17.58.020(2) (the building official 'shall require soils reports and/or engineering "
        "studies before issuing a building permit for ... construction ... involving soils with "
        "restrictive features such as instability'); ruling 2026-11-18-gladstone-landslide-yellow-note",
    ),
    # Washington County asks the same of its landslide study ground, a geology
    # report before the application (CDC 410-4.1 B); its own maps are not
    # published, so the state's stands in, flagged only (coordinator
    # 2026-11-28, ruling 2026-11-28-washington-landslide-yellow-note).
    Permit(
        "washington_landslide",
        "a landslide deposit on the state's landslide map (Washington County requires an "
        "engineering geology report before the development application)",
        "CDC 410-4.1 B (an engineering geology report stamped by an Oregon certified engineering "
        "geologist before the development application, on High or Moderate landslide "
        "susceptibility ground or within 250 ft of it); ruling 2026-11-28-washington-landslide-yellow-note",
    ),
    Permit(
        "washington_landslide_scarp",
        "a landslide scarp on the state's landslide map (Washington County requires an "
        "engineering geology report before the development application)",
        "CDC 410-4.1 B (an engineering geology report before the development application on "
        "landslide-susceptible ground); ruling 2026-11-28-washington-landslide-yellow-note",
    ),
    # Sandy and Estacada name DOGAMI's mapping in their own codes (SDC
    # 17.56.10; EMC 16.68.030, with a 100 ft reach): the state's SLIDO layers
    # flag the lot for the study each asks, never carved (overlay-maps-204,
    # FOLLOWUPS 204; rulings 2026-12-08-sandy-landslide-yellow-note and
    # 2026-12-08-estacada-landslide-yellow-note).
    Permit(
        "sandy_landslide",
        "a landslide deposit on the state's landslide map (Sandy's hillside chapter applies to a "
        "parcel with DOGAMI-mapped slope hazards and asks an engineering geology report for "
        "building on them)",
        "SDC 17.56.10 (the chapter applies to any parcel with slope hazards mapped by DOGAMI); "
        "17.56.40 Table 1 rows A and C (nothing further only where development avoids DOGAMI hazard "
        "areas and the analysis areas; an Engineering Geology Report for development on them)",
    ),
    Permit(
        "sandy_landslide_scarp",
        "a landslide scarp on the state's landslide map (Sandy's hillside chapter applies to a "
        "parcel with DOGAMI-mapped slope hazards and asks an engineering geology report for "
        "building on them)",
        "SDC 17.56.10 (the chapter applies to any parcel with slope hazards mapped by DOGAMI); "
        "17.56.40 Table 1 row C (an Engineering Geology Report for development on DOGAMI hazard areas)",
    ),
    Permit(
        "estacada_landslide",
        "a landslide deposit on the state's landslide map lies on or within 100 ft of this lot "
        "(Estacada asks a geotechnical analysis of landslide areas and all property within 100 ft)",
        "EMC 16.68.030 (hazards identified in DOGAMI Bulletin 99; 4.1, a site specific geotechnical "
        "analysis for geologically recent landslide areas including all property within 100 ft); "
        "16.16.040 and each zone (a geotechnical analysis for a natural hazard area listed in 16.68.030)",
    ),
    Permit(
        "estacada_landslide_scarp",
        "a landslide scarp on the state's landslide map lies on or within 100 ft of this lot "
        "(Estacada asks a geotechnical analysis of landslide areas and all property within 100 ft)",
        "EMC 16.68.030 4.1 (a site specific geotechnical analysis for geologically recent landslide "
        "areas including all property within 100 ft)",
    ),
    # Washington County's drainage hazard areas, the 25-year flood ground off
    # FEMA's map, admit no pod (CDC 106-63, 421-2.4, 421-5, 421-6) and are
    # mapped only on Army Corps sheets kept at the county (421-1.2). A lot
    # within 250 ft of a mapped stream (the reach 421-3.1 gives a mapped
    # boundary) is a closer look, never carved, on three stream maps (ruling
    # 2026-11-29-washington-drainage-hazard-yellow-note; FOLLOWUPS 228).
    *(
        Permit(
            key,
            f"within 250 ft of a stream on {source} (Washington County's drainage hazard areas, "
            "the 25-year flood ground off FEMA's map, where a fourplex is not allowed, are mapped "
            "only on Army Corps sheets at the county: ask Current Planning for a Drainage Hazard "
            "Area Information Request, or have an engineer delineate the 25-year flood)",
            "CDC 106-63 (a drainage hazard area: land outside the mapped base flood area "
            "inundated in the four percent chance annual flood); 421-1.2 A (the Army Corps "
            "Floodplain Series, on file at the county); 421-3.1 (an engineer's or surveyor's "
            "delineation within 250 ft of a mapped boundary); 421-5, 421-6 (the listed uses, no "
            "quadplex or townhouse); ruling 2026-11-29-washington-drainage-hazard-yellow-note",
        )
        for key, source in (
            ("washington_drainage_hazard", "the county's floodplain map"),
            ("washington_drainage_hazard_metro", "Metro's stream map"),
            ("washington_drainage_hazard_nhd", "the USGS stream map"),
        )
    ),
    # King City's identical chapter (KCMC 16.140, coverage wave 1, cov-wash
    # 2026-12-05): no map of its 25-year flood ground, and a delineation for a
    # permit within 250 ft of FEMA's boundary (16.140.040 B.2), so a lot that
    # near FEMA's area is the same closer look, never carved.
    Permit(
        "king_city_drainage_hazard",
        "within 250 ft of FEMA's flood area (King City's drainage hazard areas, the 25-year flood "
        "ground where a fourplex is not allowed, are on no map: have an engineer delineate the "
        "floodplain and the 25-year flood before applying)",
        "KCMC 16.24 (a drainage hazard area floods in a twenty-five year storm); 16.140.040 B.2 "
        "(a registered engineer's or surveyor's delineation within 250 ft of the map boundary); "
        "16.140.020 (no quadplex or townhouse listed); rulings "
        "2026-11-29-washington-drainage-hazard-yellow-note and 2026-12-05-king-city-flood-area-red",
    ),
    # The water areas five cities' codes say their own maps leave out
    # (offmap-hunt, 2026-11-30): Gladstone, Happy Valley, Milwaukie, West
    # Linn and Troutdale make the text, not the map, the boundary, and their
    # tables reach 200 ft from a stream or wetland on steep ground. The
    # federal stream map and both wetland inventories are held at that
    # widest corridor, because the class and the slope are not measured.
    *(
        Permit(
            key,
            f"within 200 ft of {source} (the city's water quality area reaches up to 200 ft "
            "from a stream or wetland on steep ground, and its own map does not show every "
            "one: a boundary verification or delineation decides it)",
            "Gladstone 17.27.020(5) ('the map is reference only, there may be water features "
            "not shown on the map'), Table 1; Happy Valley 16.34.020.A (the zone applies 'within "
            "200 feet of a Protected Water Feature'), Table 16.34.060-1; Milwaukie 19.402.15 "
            "('the NR Map is a general indicator'), Table 19.402.15; West Linn 32.020.A ('all "
            "verified, unmapped WRAs'), Table 32-2; Troutdale 4.311 ('Title 3 and Title 13 maps "
            "are used as reference only'), 4.316: each a corridor of 15 to 200 ft by the "
            "feature's class and the slope beside it, neither measured here",
        )
        for key, source in (
            ("title3_offmap_nhd", "a stream on the federal stream map"),
            ("title3_offmap_nhd_area", "a river's area on the federal stream map"),
            ("title3_offmap_nwi", "a wetland on the National Wetlands Inventory"),
            ("title3_offmap_lwi", "a wetland on the state's local wetland inventory"),
        )
    ),
    # Milwaukie and Troutdale protect an intermittent stream only where 50
    # acres or more drain to it (lakes-drainage, 2026-12-07): the federal
    # stream map less the intermittent and ephemeral lines draining under 50
    # acres on NHDPlus HR.
    Permit(
        "title3_offmap_nhd_drained",
        "within 200 ft of a stream on the federal stream map that runs year-round, is "
        "unclassified, or drains 50 acres or more (the city's water quality area reaches up to "
        "200 ft from such a stream on steep ground, and its own map does not show every one: a "
        "boundary verification decides it)",
        "Milwaukie 19.402.15 ('the NR Map is a general indicator'), Table 19.402.15, 19.201 "
        "(protected streams: those carrying year-round flow, or downstream of the point where 50 "
        "acres drain to them); Troutdale 4.311 ('Title 3 and Title 13 maps are used as reference "
        "only'), 4.316, 1.040 (the same definitions): a corridor of 15 to 200 ft by the stream's "
        "class and the slope beside it, the slope not measured here",
    ),
    # Natural lakes are primary protected water features in the same codes
    # (lakes-drainage, 2026-12-07); none of them held a lake layer.
    Permit(
        "title3_offmap_nhd_lake",
        "within 200 ft of a lake on the federal map (the city protects natural lakes, its water "
        "quality area reaches up to 200 ft from one on steep ground, and its own map does not "
        "show every one: a boundary verification decides it)",
        "Gladstone 17.27 (natural lakes are primary protected water features; 'the map is "
        "reference only'), Table 1; Happy Valley 16.34.020.A (the zone applies 'within 200 feet "
        "of a Protected Water Feature', natural lakes included); Milwaukie 19.201 and 19.402.15 "
        "('the NR Map is a general indicator'); Troutdale 1.040 and 4.311 ('used as reference "
        "only'), 4.316: a corridor of 50 to 200 ft by the slope beside the lake, not measured "
        "here",
    ),
    Permit(
        "wood_village_wqr_nhd_lake",
        "within 300 ft of a lake on the federal map (Wood Village protects natural lakes, its "
        "corridor reaches up to 200 ft on steep ground and its rules 100 ft beyond that, and its "
        "own map is only a general indicator)",
        "WVDC 430.130 Table 1 note 1 (natural lakes are primary protected water features; up to "
        "200 ft), 430.140.D(1) ('The WQ Map is a general indicator'), 430.140.A (the section "
        "reaches 100 ft beyond the corridor)",
    ),
    Permit(
        "fairview_lake_nhd",
        "within 50 ft of Fairview Lake on the federal map (Fairview's lake buffer, which its "
        "natural resource map shows only as a general indicator)",
        "FMC 19.106.060 (a protected riparian buffer of 50 ft from the top of Fairview Lake's "
        "bank; alteration in it needs a permit) and 19.106.080.A (the map 'is a general "
        "indicator of protected resources')",
    ),
    Permit(
        "fairview_nrl_nhd",
        "within 80 ft of a stream on the federal stream map (Fairview's natural resource map "
        "is only a general indicator, and its creek corridors reach 80 ft from the centreline)",
        "FMC 19.106.080.A (the map 'is a general indicator of protected resources'; the actual "
        "resource protection areas follow Table 19.106.080(A), widest 80 ft each side of the "
        "creek's centreline)",
    ),
    # Clean Water Services' corridor off every map (cws-buffers, 2026-11-30):
    # CWS counts any wetland, stream, spring, lake or pond as a Sensitive Area
    # by what it is, wants a site assessment for one within 200 ft of the
    # site, and runs the corridor to 200 ft beside steep ground. The federal
    # stream map and both wetland inventories are held at that widest width.
    *(
        Permit(
            key,
            f"within 200 ft of {source} (Clean Water Services' corridor reaches up to 200 ft "
            "from a stream or wetland on steep ground, and any one within 200 ft of the site, "
            "mapped or not, needs a site assessment: its Service Provider Letter decides it)",
            "Clean Water Services Design and Construction Standards 1.03.68 (a Sensitive Area is "
            "any wetland, river, stream, spring, lake or pond), 3.02.2(a) ('If Water Quality "
            "Sensitive Areas appear on or within 200 feet of a site, a Simplified or Standard "
            "Site Assessment is required'), Table 3-1 (a corridor of 0 to 125 ft on ground under "
            "25 percent slope, to 200 ft beside steeper ground, by the feature's type, neither "
            "measured here)",
        )
        for key, source in (
            ("cws_offmap_nhd", "a stream on the federal stream map"),
            ("cws_offmap_nhd_area", "a river's area on the federal stream map"),
            ("cws_offmap_nwi", "a wetland on the National Wetlands Inventory"),
            ("cws_offmap_lwi", "a wetland on the state's local wetland inventory"),
            ("cws_offmap_nhd_lake", "a lake, pond or reservoir on the federal map"),
        )
    ),
    # The federal stream map (USGS NHD, 1:24,000) where a city has no stream
    # layer of its own (FOLLOWUPS 207 item 2, 2026-11-29): a closer look only.
    Permit(
        "nhd_flowline_canby",
        "within 75 ft of the Molalla River on the federal stream map (Canby allows no structure "
        "in its riparian corridor)",
        "CMC 16.130.030(1) (the corridor 75 ft upland from the top of each bank) and 16.130.040 A "
        "(no structures in it); the bank is not measured",
    ),
    Permit(
        "canby_molalla_river_area",
        "within 75 ft of a river's area on the federal stream map (Canby's Molalla riparian "
        "corridor)",
        "CMC 16.130.030(1) and 16.130.040 A; the bank is not measured",
    ),
    Permit(
        "canby_wetland_reach",
        "within 50 ft of a mapped wetland (Canby asks for a wetland delineation)",
        "CMC 16.140.030 (a delineation for development within 50 ft of a significant wetland) "
        "and 16.140.050(1) (no new development inside one)",
    ),
    Permit(
        "nhd_flowline_molalla",
        "within 75 ft of a stream on the federal stream map (Molalla's Water Resources overlay, "
        "50 ft from the top of bank, where no structure may be placed)",
        "MDC 17-2.4.030 B.2 (50 ft upland from the tops-of-bank of Bear Creek, Creamery Creek "
        "and the Molalla River tributary) and G.2 (structures prohibited); the bank is not measured",
    ),
    Permit(
        "molalla_wetland_reach",
        "within 50 ft of a mapped wetland (Molalla's Water Resources overlay, where no "
        "structure may be placed)",
        "MDC 17-2.4.030 B (50 ft from the upland edge of a significant wetland in a riparian "
        "corridor, 25 ft from an isolated one; structures prohibited); the city's wetland "
        "inventory is not held",
    ),
    Permit(
        "nhd_flowline_sandy",
        "within 80 ft of a stream on the federal stream map (Sandy's stream setback, where its "
        "flood-and-slope overlay reaches)",
        "SDC 17.60.30 A.1-2 (80 ft from the top of bank of a fish-bearing stream, 50 ft of "
        "another perennial one), inside the FSH overlay district (17.60.10 A)",
    ),
    Permit(
        "sandy_nhd_river_area",
        "within 80 ft of a river's area on the federal stream map (Sandy's stream setback, "
        "where its flood-and-slope overlay reaches)",
        "SDC 17.60.30 A.1 (80 ft from the top of bank of a fish-bearing stream), inside the "
        "FSH overlay district (17.60.10 A)",
    ),
    # OAR 660-046-0010(3)(a)(A)(iii): a city with no OAR 660-023-0090 riparian
    # programme "must apply a 100-foot setback to Middle Housing developed
    # along a riparian corridor" (lane state-gaps 2026-12-08). A closer look. Asked
    # of the building, so the plan drawn settles it where the streams near the
    # lot are on file (flats.ingest.stream_setback, FOLLOWUPS 349).
    *(
        Permit(
            key,
            f"within 100 ft of {what} on the federal stream map (the state's riparian "
            "setback where no riparian corridor programme is held)",
            "OAR 660-046-0010(3)(a)(A)(iii) (100 ft along a riparian corridor where the city "
            "has adopted no OAR 660-023-0090 regulations); the bank is not measured",
        )
        for key, what in (
            ("state_riparian_nhd", "a stream"),
            ("state_riparian_nhd_area", "a river's area"),
            ("state_riparian_clackamas", "a stream"),
            ("state_riparian_clackamas_area", "a river's area"),
            ("state_riparian_canby", "a stream"),
            ("state_riparian_sandy", "a stream"),
            ("state_riparian_molalla", "a stream"),
            ("state_riparian_medium_area", "a river's area"),
        )
    ),
    # The same 100 ft along a lake, pond or reservoir: OAR 660-023-0090(1)'s
    # riparian corridor holds a lake's water area (nhd-streams-207, 2026-12-13).
    Permit(
        "state_riparian_nhd_lake",
        "within 100 ft of a lake, pond or reservoir on the federal water map (the state's "
        "riparian setback where no riparian corridor programme is held)",
        "OAR 660-046-0010(3)(a)(A)(iii) (100 ft along a riparian corridor where the city has "
        "adopted no OAR 660-023-0090 regulations), and 660-023-0090(1) (a lake or pond's water "
        "area is part of the corridor); the shore is not measured",
    ),
    Permit(
        "estacada_currin_creek",
        "within 95 ft of Currin Creek's line on the federal stream map, its 70 ft from the "
        "high water line plus half the channel (Estacada allows no structure there)",
        "EMC 16.16.040 M.1 and 16.25.050: no structure within 70 ft of the mean high water "
        "line of Currin Creek",
    ),
    Permit(
        "nhd_flowline_estacada",
        "a stream on the federal stream map",
        "Estacada states no width outside Currin Creek; work in the channel is state "
        "removal-fill (ORS 196.810)",
    ),
    Permit(
        "nhd_river_area",
        "a river's area on the federal stream map",
        "Estacada states no width outside Currin Creek; work in the channel is state "
        "removal-fill (ORS 196.810)",
    ),
    # The two city Willamette Greenways quadfit measures off each city's own
    # map (FOLLOWUPS 42, 204 item 3). Steph 2026-12-12 (Duet batch 1, Q1.2,
    # answer B): "both yellow for a closer look, matching the Clackamas
    # greenway answer" (2026-11-28-clackamas-greenway-yellow-within-100ft).
    # Oregon City's WRG closed the use until then and closes nothing now
    # (oregon-city.yaml); Milwaukie's WG still makes the fourplex a
    # conditional use (milwaukie.yaml, MMC 19.401.3), opened GREEN with
    # CLEAR-OBJECTIVE inside the UGB, and this flag holds those lots YELLOW.
    # A lot RED for anything else stays RED.
    Permit(
        "oregon_city_greenway",
        "Oregon City's Willamette River Greenway overlay district reaches this lot: any new "
        "building needs a greenway permit, decided on the city's considerations, and within "
        "150 ft of low water on Planning Commission findings (Steph 2026-12-12: a closer look)",
        "OCMC 17.48.050 (a Willamette River Greenway permit for all developments); 17.48.080 "
        "(the considerations); 17.48.100 (compatibility review within 150 ft of low water); "
        "ruling 2026-12-12-greenway-permit-yellow-oregon-city",
    ),
    Permit(
        "milwaukie_greenway",
        "Milwaukie's Willamette Greenway Zone reaches this lot: any new building is a greenway "
        "conditional use (Steph 2026-12-12: a closer look)",
        "MMC 19.401.3 (all development in the Willamette Greenway Zone is a conditional use); "
        "19.401.5.D (a greenway conditional use for all development); ruling "
        "2026-12-12-greenway-permit-yellow-milwaukie",
    ),
)

BY_KEY: Mapping[str, Permit] = {p.key: p for p in PERMITS}


@dataclass(frozen=True, slots=True)
class Traced:
    """A permit area nobody publishes as data, traced here off the adopted
    map and read against the lot's own shape by the bridge
    (:func:`flats.geom.drawn.touches_area`) -- quadfit measures nothing for
    it, so it has no ``ovl_`` column and is not one of :data:`PERMITS`."""

    key: str
    words: str
    cite: str
    #: quadfit's jurisdiction key whose lots it reaches.
    jurisdiction: str
    #: The tracing, under ``flats/config/areas``; the file states how it was
    #: made and how far off its edge can be (``EDGE_FT`` per feature).
    file: str
    #: The standing ruling (its id in ``flats/config/rulings.yaml``) under
    #: which a lot that touches the traced area is RED outright, whatever
    #: would fit beside it; '' where touching is only a closer look. A lot
    #: within the tracing's ``EDGE_FT`` of the traced line, on either side of
    #: it, is the closer look either way: the tracing cannot say whether it
    #: touches.
    red_ruling: str = ""


#: Clackamas County's open space (FOLLOWUPS 204, ZDO 1011 and 1103 read whole
#: 2026-11-18). 1103.01: Open Space Review "applies to development that
#: affects an open space resource described in Section 1011 ... and shown
#: generally on Comprehensive Plan Map IV-6 ... as Resource Protection, Major
#: Hazards, or Public and Community Use Open Space" -- a Type II review that
#: weighs "the probable impact of the proposed development" and identifies
#: "alternative development proposals" (1103.02). The county publishes no
#: layer of it, so Map 4-06 is traced (the file says how, and that its edge
#: is good to 14 ft).
#:
#: The text leaves two things open. 1011.02(B) preserves "outright" only the
#: high-priority open space, which turns on the resource present (wetland,
#: land movement, slope over 35 percent) and not on the map's class; and
#: Table 1001-1 does not apply Section 1011 to a quadplex or townhouse in the
#: R and VR districts at all (zdo.1001, the two middle-housing rows), where
#: 1103.01 still states its own reach. Steph ruled both 2026-11-18
#: (rulings.yaml 2026-11-18-clackamas-open-space-red): "if its free of mapped
#: open space, it's available to be green. If it's touching open space, it's
#: a red. We aren't fighting on developing open space." So in every zone, the
#: standard residential zones included:
#:
#: * a lot the traced open space plainly reaches is RED outright, whatever
#:   would fit beside it (``red_ruling``;
#:   :data:`flats.score.screen.MAPPED_OPEN_SPACE`);
#: * a lot clear of it carries nothing from this rule.
#:
#: Whether a lot touches is a question of fact, and the tracing answers it
#: only to the 14 ft its drawn line is wide (coordinator 2026-11-18, for
#: Steph to overrule). So "plainly" is an overlap deeper than 14 ft, into
#: the lot or into the open space (:func:`flats.geom.drawn.reaches_past_edge`);
#: and a lot within 14 ft of the traced line on either side -- a strip of
#: overlap along a lot line no deeper than that, or a gap no wider -- is the
#: closer look (YELLOW): the map only just reaches the lot line, or only
#: just misses it, and a person must look. The county's own Public and
#: Community Use polygons are held to the same 14 ft on the inside (three
#: neighbouring lots overlap one by the same 2.1 ft strip, so that layer and
#: the tax lots do not agree to the foot); they carry no band outside.
#: Before any of it the lot loses a 0.5 ft rim
#: (:data:`flats.geom.drawn.TOUCH_SHRINK_FT`), as for every overlay flag.
TRACED: tuple[Traced, ...] = (
    Traced(
        "clackamas_open_space",
        "the open space on Clackamas County's Comprehensive Plan Map 4-06 only just reaches "
        "this lot's line, or stops just short of it -- by less than the 14 ft width of the line "
        "the map draws it with, so the map cannot say whether the lot touches it and a person "
        "must look; a lot it plainly reaches into is red (Steph 2026-11-18)",
        "ZDO 1103.01 (Open Space Review for development that affects an open space resource "
        "shown on Map IV-6 as Resource Protection, Major Hazards, or Public and Community Use "
        "Open Space); 1103.02 (Type II; impact evaluated, alternatives identified); 1011.02(A)-(C) "
        "(development shall avoid disturbance of identified open space resources; high-priority "
        "open space preserved outright, second-priority to the maximum extent possible)",
        jurisdiction="clackamas_unincorporated",
        file="or/clackamas/_unincorporated/zdo-map-4-06-open-space.geojson",
        red_ruling="2026-11-18-clackamas-open-space-red",
    ),
    # Portland's flood edge (FOLLOWUPS 202, pdx-flood-left 2026-11-28). PCC
    # 24.50.050 (or/multnomah/portland/24.50.txt#L155): "When topographic
    # data shows ground surface elevations at the boundary of the special
    # flood hazard area as shown on the FIRM are at or below the base flood
    # elevation, the boundary of the special flood hazard area will be
    # extended until it intercepts the elevation contour equal to the base
    # flood elevation." FEMA's line is a floor: ground beside it that is at or
    # below the flood elevation is flood area too, and "When a structure is
    # partially located in a flood hazard area, the entire structure is
    # subject to the requirements" (same line). quadfit measures only FEMA's
    # line (fema_sfha), so scripts/flats_trace_flood_edge.py traces the
    # extension off the lidar ground and FEMA's BFEs; the file says how. The
    # same closer look as fema_sfha (ruling 2026-10-06-fema-fringe-stays-yellow):
    # a lot it touches is YELLOW, never RED.
    Traced(
        "pdx_flood_edge",
        "ground on this lot is at or below FEMA's 100-year flood elevation and runs, at that "
        "level, from the edge of FEMA's mapped flood area, so Portland's flood rule carries the "
        "flood area onto the lot though FEMA's map stops short of it; a survey settles where "
        "the line falls",
        "PCC 24.50.050 (where ground at the boundary of the special flood hazard area shown on "
        "the FIRM is at or below the base flood elevation, the boundary is extended until it "
        "intercepts the base flood elevation contour; a structure partly in a flood hazard "
        "area is wholly subject to the requirements); 24.50.060 (flood hazard reduction: "
        "lowest floor, fill and compensating excavation); ruling "
        "2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="portland",
        file="or/multnomah/portland/flood-edge-24-50-050.geojson",
    ),
    # The same rule past the 1,000 ft band pdx_flood_edge was traced in
    # (FOLLOWUPS 202, pdx-flood-202 2026-11-29). 64 of its features run to the
    # band's outer edge, where the trace stopped, not the ground. Every
    # Portland GREEN 950-6,000 ft from FEMA's area was screened for ground at
    # or below the nearest boundary sample's BFE plus the tolerance; the 60
    # that were (all in the lidar gap of outer SE Portland, 1S2E12/14,
    # 1S3E06/07) were traced again over a 3 sq mi clip with a 6,500 ft band
    # on the 10 m DEM. The file is that trace. A full-city re-run with a wider
    # band is still owed (hand-off). Same closer look, never RED.
    Traced(
        "pdx_flood_edge_wide",
        "ground on this lot is at or below FEMA's 100-year flood elevation and runs, at that "
        "level, from the edge of FEMA's mapped flood area more than 1,000 ft away, so "
        "Portland's flood rule carries the flood area onto the lot though FEMA's map stops "
        "short of it; the ground there is known only to the coarse 10 m map, so a survey "
        "settles where the line falls",
        "PCC 24.50.050 (where ground at the boundary of the special flood hazard area shown on "
        "the FIRM is at or below the base flood elevation, the boundary is extended until it "
        "intercepts the base flood elevation contour); 24.50.060 (flood hazard reduction); "
        "ruling 2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="portland",
        file="or/multnomah/portland/flood-edge-24-50-050-wide.geojson",
    ),
    # Gresham's FIRM boundaries (FOLLOWUPS 202, pdx-flood-202 2026-11-29).
    # GDC 5.0103: "The Manager shall determine the exact location of the
    # boundaries of the areas of special flood hazards (for example, where
    # there appears to be a conflict between a mapped boundary and actual
    # field conditions), based on data referenced in Section 5.0101"
    # (5.0100.floodplain.txt#L55-L57) -- the flood study, whose base flood
    # elevations are the elevations the ground is read against. Ground beside
    # FEMA's line at or below its BFE is that conflict; where the Manager puts
    # the line is the city's call, so the lot is the closer look, as FEMA's
    # fringe is. Traced by scripts/flats_trace_flood_edge.py, as Portland's;
    # Gresham has no 1 m lidar on the scan host, so the 10 m DEM (3 ft
    # tolerance, 6 m cells, EDGE_FT 20) over a 3,000 ft band, in six clipped
    # pieces dissolved. 1S3E10CA-12200, 4.5 ft off an AE line on ground below
    # its BFE of 304 ft, was GREEN. The 3,000 ft band stopped short (FOLLOWUPS
    # 202, flood-202 2026-12-19): nine Gresham GREENs past it stood on ground
    # at or below the nearest boundary sample's BFE plus the tolerance, so a
    # clip of Gresham zoning round them was traced again with a 6,500 ft band
    # (same DEM, cells and tolerance) and the 111 features reaching past the
    # first tracing appended whole (the file's source "extended" says so).
    # Eight are reached, most by one Johnson Creek feature off the AH zone at
    # 273 ft, and are the closer look; 1N3E32AB-07300 is not. Seeded from
    # Gresham's own mapped area only: Portland's 24.50.050 extends only the
    # area on Portland's FIRMs (24.50.040 B, 24.50.txt#L143), so the same
    # water carried west over the city line is not Portland flood area.
    Traced(
        "gresham_flood_edge",
        "ground on this lot is at or below FEMA's 100-year flood elevation and runs, at that "
        "level, from the edge of FEMA's mapped flood area, so where Gresham's flood boundary "
        "falls here is the city's determination though FEMA's map stops short of the lot; a "
        "survey settles where the line falls",
        "GDC 5.0103 (the Manager determines the exact location of the special flood hazard "
        "boundaries where a mapped boundary conflicts with actual field conditions); 5.0104 "
        "(applicability); 5.0120 and 5.0125 (standards for development in the floodplain "
        "overlay; flood management performance standards); ruling "
        "2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="gresham",
        file="or/multnomah/gresham/flood-edge-5-0103.geojson",
    ),
    # Beaverton's floodplain limits (FOLLOWUPS 202, pdx-flood-202 2026-11-29).
    # BDC 60.10.10.1: "For all development applications, the best available
    # information as determined by the City Engineer shall be used in the
    # determination of the floodplain limits"; 60.10.10.2: where "there
    # appears to be a conflict between a mapped boundary and actual field
    # conditions, or if a development application is received for a site
    # where a floodplain is unclear or lacks an established elevation", a
    # hydraulic report is required and "the base flood elevation shall be
    # established by the City Engineer" (bdc.60.10.floodplain.txt#L52-L60).
    # Two things follow, both closer looks: ground beside FEMA's line at or
    # below its BFE (the same lidar trace as Portland's, 2 m cells, EDGE_FT
    # 7, eight clipped pieces dissolved); and a 50 ft ring round every Zone A
    # and AO polygon, where FEMA gives no elevation and the ground cannot
    # settle the edge (HOW no_bfe_ring; the 50 ft is a judgement, the
    # distance the FOLLOWUPS 202 near-edge read used). 1S116DA06200 (ground
    # 199.04 ft against an AE BFE of 199), 1S116AC05500 and 1S116AC05900
    # (Zone A, no BFE) were GREEN.
    Traced(
        "beaverton_flood_edge",
        "this lot is on ground at or below FEMA's 100-year flood elevation beside FEMA's "
        "mapped flood area, or within 50 ft of a mapped flood area FEMA gives no elevation "
        "for, so Beaverton's City Engineer sets the floodplain limit here from a hydraulic "
        "report though FEMA's map stops short of the lot; a survey settles where the line "
        "falls",
        "BDC 60.10.10.1 (the best available information as determined by the City Engineer "
        "is used to determine the floodplain limits); 60.10.10.2 (a conflict between a mapped "
        "boundary and field conditions, or a site where a floodplain is unclear or lacks an "
        "established elevation: hydraulic report, base flood elevation set by the City "
        "Engineer); 60.10.25 (residential uses in the floodway fringe); ruling "
        "2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="beaverton",
        file="or/washington/beaverton/flood-edge-60-10-10.geojson",
    ),
    # Clackamas County's Willamette River Greenway (ZDO 705, read whole
    # 2026-11-28, lane clack-zdo-overlays): "Section 705 applies to
    # development ... on lands and water within the Willamette River
    # Greenway" and "All intensification, change of use, or development shall
    # require a Willamette River Greenway (WRG) permit", Type II
    # (zdo.705.txt#L27,L49). The section names no map and no lot-accurate
    # county line is held; the state's 1976 greenway line is. Steph
    # 2026-11-28 (rulings.yaml 2026-11-28-clackamas-greenway-yellow-within-100ft):
    # "Yellow within 100 ft" -- a lot any part of which is within 100 ft of the
    # state line, on either side, is a closer look. The file is that line
    # buffered 100 ft (EDGE_FT 0: the band is the ruling's, not a tracing's).
    Traced(
        "clackamas_greenway",
        "this lot is within 100 ft of Oregon's 1976 Willamette River Greenway line, so it may "
        "lie in Clackamas County's greenway, where any new building needs a greenway permit; "
        "the county's own boundary settles it (Steph 2026-11-28)",
        "ZDO 705.02 (Section 705 applies to development within the Willamette River Greenway); "
        "705.03 (all development requires a WRG permit, Type II under 1307; landscaped area or "
        "vegetation up to 150 ft from the river, a 100-150 ft structure setback from mean low "
        "water); ruling 2026-11-28-clackamas-greenway-yellow-within-100ft",
        jurisdiction="clackamas_unincorporated",
        file="or/clackamas/_unincorporated/willamette-greenway-1976-100ft.geojson",
    ),
    # Wilsonville's Willamette River Greenway (FOLLOWUPS 232, rel14-b,
    # 4.500-4.514 read 2026-11-29). 4.504: the boundary is the state's,
    # "defined on the City of Wilsonville Zoning and Comprehensive Plan Maps"
    # (4/4.504.txt#L2). 4.506 lists no housing; 4.508 puts every other use of
    # the underlying zone under a Greenway Conditional Use Permit from the
    # Development Review Board (4.508.txt#L2-L3), on findings made "to the
    # greatest extent possible" (4.510.txt#L2-L4). That path alone is
    # judgement, which inside the UGB is GREEN with a flag
    # (2026-10-15-clear-objective-green-flag) -- but 4.514(.04) also sets all
    # development "back a minimum of 75 feet upland from the top of each
    # bank" (4.514.txt#L6), a measured standard nothing here measures, so a
    # lot the greenway touches is the closer look: YELLOW, never GREEN, and
    # never RED (no ruling makes it so). The file is the city's adopted layer
    # unioned with the faces where the state's 1976 line runs upland of it;
    # it says how. Since 2026-12-13 (FOLLOWUPS 263 D15) it also holds what the
    # city's June 2023 greenway map, drawn "for use with" 4.500-4.515, puts in
    # and the layer leaves out: 14.9 ac south of the river from Curry Dr to
    # Illahee Ct (HOW map2023, EDGE_FT 22, scripts/flats_wilsonville_greenway_2023.py).
    # Coordinator call 2026-12-13 (rulings.yaml
    # 2026-12-13-wilsonville-greenway-yellow): YELLOW, as Steph's
    # 2026-12-12 Oregon City and Milwaukie greenway rulings.
    Traced(
        "wilsonville_greenway",
        "Wilsonville's Willamette River Greenway reaches this lot: building here needs the "
        "city's greenway conditional use permit, and every building must stand at least 75 ft "
        "upland from the top of the river bank, which nobody has measured for this lot",
        "WDC 4.504 (the greenway boundary, the state's as defined on the city's zoning and "
        "comprehensive plan maps); 4.506 (uses permitted outright, no housing); 4.508 "
        "(all other underlying-zone uses by Greenway Conditional Use Permit); 4.510 (findings); "
        "4.514(.04) (development set back at least 75 ft upland from the top of each bank); "
        "the city's Willamette River Greenway map, June 2023; ruling "
        "2026-12-13-wilsonville-greenway-yellow (coordinator call)",
        jurisdiction="wilsonville",
        file="or/clackamas/wilsonville/willamette-river-greenway.geojson",
    ),
    # Gladstone's Greenway Conditional Use District (GMC 17.28, read whole
    # 2026-12-05, lane cov-clack-b). 17.28.030: every development of the
    # primary zone's uses in the GW district is "subject to GMC Section
    # 17.28.040 (requirements to obtain a development permit) and Chapter
    # 17.70 (conditional uses)" (17.28.greenway.txt#L35), on findings made
    # "to the greatest possible degree" (#L55-L59, #L67-L75), and 17.28.050(6)
    # sets the greenway setback line "on a case-by-case basis" (#L107). The
    # district is "as designated on the Gladstone Plan and Zoning Map" (#L27),
    # which the city publishes with base zones only; the state's 1976 line
    # (ORS 390.310-390.368, the statute 17.28 implements) is held. Coordinator
    # call 2026-12-05 (rulings.yaml 2026-12-05-gladstone-greenway-yellow-
    # within-100ft), by analogy to Steph's county ruling: a Gladstone lot
    # within 100 ft of the line, either side, is a closer look, never RED.
    Traced(
        "gladstone_greenway",
        "this lot is within 100 ft of Oregon's 1976 Willamette River Greenway line, so it may "
        "lie in Gladstone's greenway district, where any new building needs a greenway "
        "development permit and a conditional use, with a setback from the river set case by "
        "case; the city's own map settles it (coordinator call 2026-12-05)",
        "GMC 17.28.020 (the GW district as designated on the Gladstone Plan and Zoning Map); "
        "17.28.030 (development subject to a 17.28.040 development permit and Chapter 17.70 "
        "conditional uses); 17.28.050(6) (a greenway setback line established case by case); "
        "ruling 2026-12-05-gladstone-greenway-yellow-within-100ft (coordinator call, by "
        "analogy to 2026-11-28-clackamas-greenway-yellow-within-100ft)",
        jurisdiction="gladstone",
        file="or/clackamas/gladstone/willamette-greenway-1976-100ft.geojson",
    ),
    # Milwaukie's regulatory floodplain (FOLLOWUPS 202 and 222, Title 18 read
    # whole 2026-11-28). MMC 18.08.010 defines it as "floodplain mapped as either:
    # 1. The land area inundated by the base flood on the Flood Insurance Rate
    # Map (FIRM), or 2. The land area inundated by the February 1996 flood on
    # the Metro Water Quality and Flood Management Area maps"
    # (18.flood-hazard.txt#L360-L368), and 18.12.020.B incorporates those
    # Metro maps by reference (#L437). quadfit flags FEMA's line (fema_sfha)
    # and nothing of the 1996 flood, so a Milwaukie lot in the 1996 area off
    # FEMA's was GREEN. Metro's Title 3 layer (FLOOD96, with its own copy of
    # the FEMA area beside it) is that adopted map; the file is the layer,
    # EDGE_FT 0. The 0.5 ft rim alone missed 12E30AD04301, 0.3 ft off FEMA's
    # AE line on ground below the base flood elevation; Metro's copy of the
    # line reaches 97 sq ft past the rim. A permit with standards
    # (18.16.030 floodplain development permit; 18.20.110 lowest floor; 18.24
    # floodplain functions: undeveloped space, pervious surface and trees
    # replaced in ratio), not a prohibition, so the closer look of ruling
    # 2026-10-06-fema-fringe-stays-yellow: YELLOW, never RED.
    Traced(
        "milwaukie_flood_metro",
        "Metro's flood map, which Milwaukie's flood rules adopt -- the 1996 flood and Metro's "
        "copy of FEMA's 100-year flood area -- reaches this lot, so building on it needs the "
        "city's floodplain permit (raised floors, flood storage and pervious ground replaced); "
        "a survey settles where the line falls",
        "MMC 18.08.010 regulatory floodplain (the base flood on the FIRM, or the February 1996 flood "
        "on the Metro Water Quality and Flood Management Area maps); 18.12.020.B (the Metro maps "
        "incorporated by reference); 18.16.030 (floodplain development permit); 18.20.110 "
        "(residential construction); 18.24 (floodplain functions); ruling "
        "2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="milwaukie",
        file="or/clackamas/milwaukie/title18-metro-flood.geojson",
    ),
    # West Linn's flood management area (FOLLOWUPS 202 and 222, CDC 27 read
    # whole 2026-11-28). CDC 02.030: "All lands contained in the flood
    # management area overlay zone, which include: areas inundated by the base
    # flood ... as shown on the FEMA flood insurance map dated June 17, 2008;
    # the area of inundation for the February 1996 flood; and lands which have
    # documented evidence of flooding" (02/02.030.txt#L461); 27.020: "A flood
    # management area permit is required for all development in the flood
    # management area overlay zone" (27.flood-management.txt#L71). The city's
    # FMA layer (west_linn_flood) misses 21E24BA00300 by 0.6 ft where Metro's
    # 1996 map is on it by 373 sq ft, and touches 31E02AC01201, which Metro's
    # FEMA copy covers whole, at 0 sq ft. Metro's Title 3 layer is the same
    # two maps the definition names; a lot it reaches is the closer look the
    # city layer is (27.040 prohibits only what the base zone does), YELLOW.
    Traced(
        "west_linn_flood_metro",
        "Metro's map of the 100-year and 1996 floods, both of which West Linn's flood "
        "management area includes, reaches this lot though the city's own layer stops short "
        "of it, so building on it needs the city's flood management permit; a survey settles "
        "where the line falls",
        "WLCDC 02.030 flood management areas (the FEMA base flood of June 17, 2008 and the area "
        "of inundation for the February 1996 flood); 27.020 (a flood management area permit for "
        "all development in the overlay zone); 27.070 and 27.080 (general and riverine "
        "standards); ruling 2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="west_linn",
        file="or/clackamas/west-linn/ch27-metro-flood.geojson",
    ),
    # Oregon City's flood management areas (FOLLOWUPS 202, pdx-flood-202,
    # OCMC 17.42 read 2026-11-29). 17.42.020.B: "The flood management areas
    # which have been mapped include ... the area of inundation for the
    # February 1996 flood; and 2. Lands that have physical or documented
    # evidence of flooding within recorded history based on aerial photographs
    # of the 1996 flooding and / or the water quality and flood management
    # areas maps" (17.zoning.txt#L9931-L9942); the overlay "restricts the uses
    # that are allowed in the base zone" (#L9928-L9929). quadfit measures FEMA's
    # line and the city's own layers. Metro's Title 3 layer is the water
    # quality and flood management areas map the section names (its FEMA
    # part is the pre-2004 FIRM copy; its FLOOD96 part the 1996 flood). As
    # Milwaukie's: the layer as published, EDGE_FT 0, a closer look. No GREEN
    # touched it on run 137's base (FOLLOWUPS 202 title3-greens read).
    Traced(
        "oregon_city_flood_metro",
        "Metro's water quality and flood management map, which Oregon City's flood overlay "
        "names along with the 1996 flood, reaches this lot, so building on it falls under the "
        "city's flood management overlay; a survey settles where the line falls",
        "OCMC 17.42.020.A-B (the flood management overlay district includes all flood "
        "management areas: FEMA's 2008 maps, the area of inundation for the February 1996 flood, "
        "and lands with documented evidence of flooding on the water quality and flood "
        "management areas maps); ruling 2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="oregon_city",
        file="or/clackamas/oregon-city/17.42-metro-flood.geojson",
    ),
    # Gladstone's flood management areas (FOLLOWUPS 202, pdx-flood-202, GMC
    # 17.29 read 2026-11-29). 17.29.030(3): "Flood management areas also
    # include lands that have physical or documented evidence of flooding
    # within recorded history, including areas of inundation for the February
    # 1996 flood" (17.29.flood.txt#L109); (4) Map 13 is "a reference only"
    # and "there may be flood management areas not shown on the map that are
    # regulated pursuant to the text" (#L91); an FM district development
    # permit is required for all structures (17.29.060(4), #L175). Metro's
    # FLOOD96 polygons are the 1996 inundation area; the file holds only them
    # (where FLOOD96=1), not Metro's copy of the older FEMA map, which the
    # section does not name. EDGE_FT 0, a closer look. No GREEN touched it on
    # run 137's base.
    Traced(
        "gladstone_flood_metro",
        "Metro's map of the February 1996 flood, which Gladstone's flood management district "
        "includes, reaches this lot, so building on it needs the city's flood management "
        "permit; a survey settles where the line falls",
        "GMC 17.29.030(3) (flood management areas include the areas of inundation for the "
        "February 1996 flood); 17.29.030(4) (Map 13 a reference only); 17.29.060(4) (an FM "
        "district development permit for all structures); ruling "
        "2026-10-06-fema-fringe-stays-yellow",
        jurisdiction="gladstone",
        file="or/clackamas/gladstone/17.29-metro-flood.geojson",
    ),
    # West Linn's WRA where it is wider than quadfit carves it (CDC 32 read
    # 2026-11-28). quadfit carves the mapped streams at Table 32-2 row A's
    # 65 ft and the riparian corridor streams at row D's 100 ft, and flags the
    # lots those carves touch (west_linn_wra_*_site). The table goes wider:
    # a bank over 25 percent runs "From water resource to top of slope (30-foot
    # minimum), plus an additional 50 feet" (row B) or "200 feet" where no top
    # of slope comes within 150 ft (row C), and a fish-bearing stream takes
    # "100 feet when no greater than 25% slope" (row G)
    # (32.water-resource-areas.txt#L365-L371, footnotes #L374-L380). 32.060(D)
    # prohibits all development in that width (#L361), and Table 32-1 bars
    # "Driveways/streets/bridges and parking lots: No, unless a WRA crossing is
    # the only available route. No parking lots." (#L112-L113) -- the lane,
    # court and drive as much as the building. The file is the wider area
    # measured off the 1 m DEM (scripts/flats_west_linn_steep_banks.py; every
    # stream taken as possibly fish-bearing, as no ODFW reach list is held).
    # A lot it reaches is the closer look the narrower carves' own flags are
    # (the 32.060 application on a property containing a WRA): YELLOW, never
    # GREEN, wherever the plan is drawn.
    Traced(
        "west_linn_wra_wide",
        "West Linn's water resource area runs wider than the stream buffer FLATS cuts -- up "
        "to 200 ft from a stream with a steep bank, and 100 ft from one that may hold fish -- "
        "and reaches this lot; nothing, the building, the parking court and the driveway "
        "included, may be built in it, so the area's true width needs the city's slope "
        "measurements and a closer look",
        "WLCDC 32.060(D) (all development prohibited in the WRA as established in Table 32-2); "
        "Table 32-2 rows B, C and G and footnotes 1-4 (WRA width on steep banks and "
        "fish-bearing streams); Table 32-1 (driveways and parking lots: No, unless a WRA "
        "crossing is the only available route; no parking lots); 32.060 (an application for "
        "development on property containing a WRA)",
        jurisdiction="west_linn",
        file="or/clackamas/west-linn/ch32-wra-steep-banks.geojson",
    ),
    # West Linn's Willamette and Tualatin River Protection Area where it holds
    # a Metro HCA (FOLLOWUPS 105, CDC 28 read 2026-11-09, mapped 2026-11-29).
    # 28.030.A.3: "if all, or any part, of a lot or parcel is in the
    # Willamette Greenway and Tualatin River Protection Area boundaries, and
    # there are HCAs on the lot or parcel, a Willamette and Tualatin River
    # Protection Area permit shall be required" (28.river-protection.txt#L75),
    # a quasi-judicial review (28.060, #L175) whose criteria are judgement
    # (28.110.A.2 "avoided to the greatest degree possible") with measured
    # rules the screen does not measure: the house kept off HCA land wherever
    # 5,000 sq ft of non-HCA land exists for it and its paving (28.110.B.1,
    # #L258), 15 ft back from the edge of the non-HCA land (28.110.C.1-3,
    # #L284-L288), and, once on HCA land, "no more than 5,000 square feet of
    # impervious surface" (28.110.B.4, #L266). That cap does not bind the
    # pod (read 2026-12-13, FOLLOWUPS 105): its building is 80 x 30 ft,
    # 2,400 sq ft (flats/config/pods/pod80x30.yaml#L18), and "Driveways,
    # paths, patios, etc., that are constructed of approved water-permeable
    # materials will not count" (#L266, B.5 #L270), which 28.110.N requires on
    # moderate and high HCA land anyway (#L405). So it is no RED; a permit and
    # porous paving relieve it. The judgement path alone would be GREEN with
    # a flag inside the UGB (2026-10-15-clear-objective-green-flag); the
    # unmeasured placement and 15 ft rules make it the closer look the other
    # river greenways are: YELLOW, never GREEN, never RED (coordinator call
    # 2026-12-13-west-linn-greenway-yellow, as Steph's 2026-12-12
    # Oregon City and Milwaukie greenway rulings). A lot in the protection area with no HCA on it needs
    # no permit (28.040.S, T), so the file is the protection area intersected
    # with the HCAs: on the city's taxlots every lot holding both holds them
    # together (scripts/flats_west_linn_river_protection.py says how).
    Traced(
        "west_linn_river_protection",
        "West Linn's Willamette and Tualatin River Protection Area reaches this lot where it "
        "holds habitat Metro maps for conservation, so building here needs the city's river "
        "protection permit, a hearing that steers the building off the habitat and 15 ft back "
        "from it, which nobody has measured for this lot; on habitat land the building and any "
        "solid paving may total 5,000 sq ft, which the fourplex's 2,400 sq ft meets if its "
        "parking court and driveway are porous paving",
        "WLCDC 28.030.A.3 (a protection area permit where any part of the lot is in the Willamette "
        "Greenway and Tualatin River Protection Area boundaries and there are HCAs on the lot); "
        "28.040.S-T (no permit where development keeps out of the HCAs); 28.060 (quasi-judicial, "
        "Chapter 99); 28.110.A-B (HCAs avoided; on HCA land the home and its impermeable surfaces "
        "total at most 5,000 sq ft, water-permeable driveways and patios not counted); 28.110.C "
        "(15 ft structural setback from the non-HCA land's edge); ruling "
        "2026-12-13-west-linn-greenway-yellow (coordinator call)",
        jurisdiction="west_linn",
        file="or/clackamas/west-linn/ch28-river-protection-hca.geojson",
    ),
    # Sandy's Flood and Slope Hazard overlay (SDC 17.60; overlays-204,
    # FOLLOWUPS 204, 2026-11-30). 17.60.10: "This chapter does not regulate
    # development on lots or parcels entirely outside the FSH Overlay
    # District" (17.60/17.60.10.txt#L6), so a lot any part of which it
    # reaches is regulated, and "No development shall occur within the FSH
    # overlay district without first obtaining City approval" (#L18). Inside
    # it the restricted development areas (the stream and wetland buffers and
    # the slopes over 25 percent, 17.60.20 A, #L8) take only listed uses, a
    # house or a duplex among them, not the fourplex (#L32, #L60); development
    # wholly outside them is a Type II review on a third-party-reviewed site
    # study (17.60.40 B.7, #L62), anything else Type III (#L72), and the
    # authority may deny (17.60.60, #L4). Where the restricted areas fall on
    # the lot nobody has measured, so the closer look: YELLOW, never GREEN.
    # The flood fringe inside the district is carved RED on its own
    # (sandy_flood_area, ruling 2026-11-29-sandy-flood-area-red). The file is
    # the city's FSH layer as published.
    Traced(
        "sandy_fsh_overlay",
        "Sandy's Flood and Slope Hazard overlay (stream and wetland buffers, slopes over 25 percent) "
        "reaches this lot, so building here needs the city's approval after a site study, and inside "
        "the overlay's restricted areas only a house or a duplex may be built; nobody has measured "
        "where those areas fall on this lot",
        "SDC 17.60.10 and 17.60.10 A (the FSH Overlay District is the area on the City of Sandy Zoning "
        "Map and FEMA's flood areas; the chapter does not regulate lots entirely outside it); 17.60.10 "
        "B (no development within the district without City approval); 17.60.20 A-B (restricted "
        "development areas, where permitted uses are limited to a list whose only new home is a "
        "single-family residence or duplex); 17.60.40 B.7, C "
        "(Type II only for development completely outside restricted development areas, Type III for "
        "all other); 17.60.60 (approve, approve with conditions, or deny)",
        jurisdiction="sandy",
        file="or/clackamas/sandy/fsh-overlay-17-60.geojson",
    ),
    # Canby's significant wetlands (FOLLOWUPS 204 item 2, overlays-204
    # 2026-12-05). CMC 16.140.030 (or/clackamas/canby/cmc.16.140.030.txt#L3)
    # asks a wetland delineation "For any proposed development impacting
    # significant wetlands or within 50 feet of identified significant
    # wetlands", and 16.140.050(1) bars new development inside one. The map
    # 16.37.020 and 16.39.020 adopt (the 1994 inventory) is kept on file, not
    # published; the city's 2018 "Wetland and Riparian Map" sheet, which says
    # it is for illustration and planning, is traced off its vector outlines,
    # registered to the city limits (median 15 ft, 90th percentile 55 ft) and
    # grown 50 ft. A closer look only, never red: the sheet is not the adopted
    # map and its line is coarse. quadfit's canby_wetland_reach (the national
    # inventory grown 50 ft) stays beside it.
    Traced(
        "canby_significant_wetland",
        "a significant wetland on Canby's wetland and riparian map lies on or within 50 ft of this "
        "lot, so development here needs a wetland delineation first, and none may be built inside "
        "the wetland; the map is a planning sheet traced to about 55 ft, so a person must look",
        "CMC 16.140.030 (the wetland rules apply to significant wetlands on the Canby Wetlands and "
        "Riparian map; a delineation for development within 50 ft of one); 16.140.050(1) (no new "
        "development within a locally significant wetland); 16.37.020, 16.39.020 (the inventory "
        "map adopted by reference)",
        jurisdiction="canby",
        file="or/clackamas/canby/significant-wetlands-50ft.geojson",
    ),
    # Canby's Hazard Overlay Zone (FOLLOWUPS 204, overlay-maps-204
    # 2026-12-08). CMC 16.40.010 puts H on the properties "identified as
    # having steep slopes or potential for flooding" (cmc.16.40.txt#L17-L21);
    # inside it the only home permitted outright is "One single-family
    # dwelling per lot" (#L55), and every other use the base zone allows is a
    # conditional use on which the Planning Commission requires proof of a
    # floor a foot above base flood and "may impose special conditions"
    # (16.40.030 A, #L75-L80), with grading and tree-cutting plans reviewed
    # (16.40.040, #L84-L93). The floor height is a measured standard nobody
    # has measured for the lot, and the hazard that put H there is not
    # measured either, so the closer look, as Sandy's FSH overlay is: YELLOW,
    # never GREEN, never RED. The city publishes no H layer; the county's
    # zoning layer carries it for Canby (JUR 145, ZOVER 'H', four polygons),
    # held as served and widened by how far each sits off the tax lots.
    Traced(
        "canby_hazard_overlay",
        "Canby's Hazard Overlay (steep slopes or flood-prone ground) reaches this lot, so anything "
        "beyond one house per lot is a conditional use: the Planning Commission must see the floor "
        "a foot above flood level and may add conditions, and grading and tree-cutting plans are "
        "reviewed; nobody has measured the hazard or the floor height for this lot",
        "CMC 16.40.010 (H applies to properties identified as having steep slopes or potential for "
        "flooding); 16.40.020 A (one single-family dwelling per lot permitted outright); 16.40.030 A "
        "(all other uses of the base zone conditional; base floor at least one foot above base "
        "flood; special conditions may be imposed); 16.40.040 (grading and tree-cutting plans "
        "reviewed)",
        jurisdiction="canby",
        file="or/clackamas/canby/hazard-overlay-16-40.geojson",
    ),
)

#: Every area a RESOURCE-PERMIT flag can name, measured or traced.
AREAS: Mapping[str, Permit | Traced] = {**BY_KEY, **{t.key: t for t in TRACED}}

#: quadfit flag overlays measured for something else and read as nothing here,
#: each with the sentence that releases it. West Linn's piped streams stay on
#: the WRA Map and in its net-area deduction, but the chapter exempts them.
EXEMPT: Mapping[str, str] = {
    "west_linn_wra_piped": (
        "WLCDC 32.040(F) Exempt areas: '2. Existing enclosed or piped sections of streams, "
        "including any development at right angles to the enclosed or piped sections.'"
    ),
}

#: quadfit carves whose code asks nothing of a site while the building stays
#: out of the area, each with the sentence that confines it (FOLLOWUPS 50).
#: The carve still takes the ground; nothing else is owed, so no flag.
CLEARED: Mapping[str, str] = {
    # The High Slope Subarea alone (GME/Environmental/MapServer/8). It lies
    # inside the HGRO, whose own carve is flagged as gresham_hgro_site, so a
    # lot holding HSS is already a closer look on that map (FOLLOWUPS 222).
    "gresham_hillside": (
        "GDC 5.0211(A): 'Triplex, Quadplex, Townhouses, and Cottage Clusters are prohibited in "
        "HSS'; 5.0210(A)(2): 'The disturbance area must be entirely outside the HSS'"
    ),
    "oregon_city_nrod": (
        "OCMC 17.49.030(1): 'This chapter applies to all development within the natural "
        "resources overlay district'; 17.49.060(B)(2): 'The requirements of this chapter apply only "
        "to areas within the NROD'"
    ),
    "tualatin_wpd_nobuild": (
        "TDC 71.040(1): the engineer's certification is for buildings 'upon lands lying within "
        "the Wetlands Protection District'; the fringe half is flagged as tualatin_wfa"
    ),
    "fema_floodway": (
        "the floodplain chapters regulate development within the flood area (GDC 5.0110: "
        "'any proposal for development within the Floodplain Overlay District'); the fringe "
        "around a floodway is flagged as fema_sfha"
    ),
    # Portland's River Environmental overlay (FOLLOWUPS 202, 2026-11-18). Not
    # a z trigger (33.418.030.A names c, p and Pleasant Valley only), so no use
    # rule and no map-disagreement flag reach it; the one standard a house
    # meets by right (440.O) caps disturbance inside "e" only.
    "pdx_river_e": (
        "PCC 33.475.440: 'the standards in this Section apply to development, exterior "
        "alterations, and land divisions in the River Environmental overlay zone'; 440.O.1: "
        "'The maximum disturbance area allowed within the River Environmental overlay zone on "
        "the site'; 33.475.050.A: supplemental site plans 'when a permit for development or "
        "exterior alteration within the River Overlay zones is reviewed'"
    ),
}

@dataclass(frozen=True, slots=True)
class Crossing:
    """What the code asks of paving laid across a carve that carries no flag
    of its own: the drive from the street to the parking, or a lane or court
    the drawing puts on it (FOLLOWUPS 206).

    A lot clear of these carves owes nothing for them (CLEARED; rulings.yaml
    ``2026-11-18-river-e-clear-stays-green`` and
    ``2026-11-18-multnomah-title3-clear-stays-green``), so nothing names them
    on a lot page until the plan touches one. Where it does, the lot is held
    YELLOW by :func:`flats.ingest.quadfit.plan_on_carve_checked`, whose flag
    names each such carve on the lot with the sentence below. None of the
    six lets a new private drive across by right: each asks a review, a
    certification, or forbids it -- so the hold stands, and is YELLOW rather
    than RED only because another placement may keep the drive off it."""

    #: quadfit's overlay key; s5o's column is ``ovl_<key>``.
    key: str
    #: What the area is, said to somebody reading a lot page.
    words: str
    #: What the code asks of a new drive across it, with the stored text
    #: (``path#Lnn``) that says so.
    asks: str
    #: Where the carve has no flag twin; empty = wherever quadfit lays it.
    jurisdictions: tuple[str, ...] = ()

    @property
    def column(self) -> str:
        return f"ovl_{self.key}"


_DOCS = "flats/provenance/docs/or"

#: The six carves with no flag twin (carve-overlap hand-off, 2026-11-18), each
#: with what its code asks of a drive laid across it (read 2026-12-05).
CROSSINGS: tuple[Crossing, ...] = (
    Crossing(
        "pdx_river_e",
        "Portland River Environmental overlay zone",
        "a new drive is disturbance inside 'e': by right only within PCC 33.475.440.O.1's cap "
        "('The maximum disturbance area allowed within the River Environmental overlay zone on the "
        "site ... Table 475-4', unmeasured here) and O.2's setbacks, else River Review; 33.475.405.D "
        f"exempts only existing roads ({_DOCS}/multnomah/portland/33.475.txt#L1482-L1486, #L932-L934)",
    ),
    Crossing(
        "gresham_hillside",
        "Gresham Highly Sloped Subarea (HSS)",
        "GDC 5.0210(A)(2): 'The disturbance area must be entirely outside the HSS except as provided "
        "in Section 5.0212' (Alternate Review, Type II); 5.0211(A): 'Quadplex, Townhouses ... are "
        f"prohibited in HSS' ({_DOCS}/multnomah/gresham/5.0200.hillside-geologic-risk.txt#L479, "
        "#L556, #L162)",
    ),
    Crossing(
        "oregon_city_nrod",
        "Oregon City Natural Resource Overlay District",
        "OCMC 17.49.090(G): roads 'subject to OCMC 17.49.150' 'pursuant to a Type II process'; "
        "17.49.150 applies to 'private roads within the NROD, including ... driveways' "
        f"({_DOCS}/clackamas/oregon-city/17.zoning.txt#L12368-L12371, #L12394-L12395, "
        "#L12634-L12639)",
    ),
    Crossing(
        "tualatin_wpd_nobuild",
        "Tualatin Wetlands Protected Area",
        "TDC 71.065: 'no permanent use of the Wetlands Protected Area (WPA) will be allowed other "
        "than passive nature study, wildlife protection and enhancement' and named works; 71.067: "
        "'All crossings of the Wetland Protection District have been completed and no additional "
        f"crossings are contemplated' ({_DOCS}/clackamas/tualatin/71/71.065.txt#L2-L3, "
        f"{_DOCS}/clackamas/tualatin/71/71.067.txt#L2)",
    ),
    Crossing(
        "fema_floodway",
        "FEMA regulatory floodway",
        "GDC 5.0121: 'encroachments, including fill, new construction, substantial improvements, "
        "retaining walls, and other development shall be prohibited', a private drive not among "
        "5.0121(B)'s exceptions; FMC 19.105.070(B)(5)(a) only with an engineer's no-rise "
        f"certification or a CLOMR ({_DOCS}/multnomah/gresham/5.0100.floodplain.txt#L206-L209, "
        f"#L240-L242; {_DOCS}/multnomah/fairview/19.105.txt#L1012-L1016)",
    ),
    Crossing(
        "metro_title3",
        "Metro Title 3 water quality resource (unincorporated Multnomah, standing in for SEC-w)",
        "MCC 39.5510(A)(1): an SEC permit 'is required for: (1) All development'; 39.5580(A)(1): "
        "SEC-w applications 'shall be processed through the Type II review', on criteria that weigh "
        "'no practicable alternative' and 'as few adverse impacts as is practical' "
        f"({_DOCS}/multnomah/_unincorporated/39.sec.txt#L63-L66, #L1655-L1659, #L1745-L1750)",
        jurisdictions=("multnomah_unincorporated",),
    ),
)
CROSSING_BY_KEY: Mapping[str, Crossing] = {c.key: c for c in CROSSINGS}
#: s5o's columns the bridge reads for them.
CROSSING_COLUMNS: tuple[str, ...] = tuple(c.column for c in CROSSINGS)


def crossings_on(row: Mapping[str, Any], jurisdiction: str) -> tuple[str, ...]:
    """The keys of every no-twin carve (:data:`CROSSINGS`) this stage-file
    row touches in ``jurisdiction``. A missing column or a null says
    nothing, as in :func:`permits_on`."""
    return tuple(
        c.key
        for c in CROSSINGS
        if (not c.jurisdictions or jurisdiction in c.jurisdictions) and _truthy(row.get(c.column))
    )


def _truthy(value: Any) -> bool:
    if value is None or isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)


#: s5o's columns the bridge reads for these.
COLUMNS: tuple[str, ...] = tuple(p.column for p in PERMITS)
#: The flag columns whose touch is RED outright (``Permit.red_ruling``); the
#: bridge also reads each one's ``_sqft`` area for the sliver rule (:func:`red_on`).
RED_COLUMNS: tuple[str, ...] = tuple(p.column for p in PERMITS if p.red_ruling)


def permits_on(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The keys of every permit area this stage-file row touches.

    A column the s5o file lacks, or a null, says nothing, as everywhere in
    the bridge; s5o writes these as plain booleans for every lot (False
    outside the overlay's jurisdictions), so a run on a current s5o never
    meets one.
    """
    return tuple(p.key for p in PERMITS if not p.red_ruling and _on(row, p))


#: A touch thinner or smaller than the carve checks' own rounding is no touch
#: (coordinator 2026-11-28, rel13): s5o already shrinks the lot by
#: :data:`RED_TOUCH_MIN_FT` before it flags a touch (s5o_overlays.SHRINK_FT),
#: and an overlap under :data:`RED_TOUCH_MIN_SQFT` of the whole lot is
#: rounding, the thresholds of ``flats.ingest.quadfit.PLAN_ON_CARVE_FT`` /
#: ``PLAN_ON_CARVE_MIN_SQFT``.
RED_TOUCH_MIN_FT = 0.5
RED_TOUCH_MIN_SQFT = 1.0


def red_on(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The keys of every measured area this row touches where a standing
    ruling makes touching it RED outright (``Permit.red_ruling``); the bridge
    carries them as :attr:`flats.score.screen.LotFacts.open_space`.

    A sliver is not a touch: s5o flags only an overlap deeper than the
    0.5 ft rim, and here one whose measured area on the lot
    (``ovl_<key>_sqft``) is under :data:`RED_TOUCH_MIN_SQFT` does not count
    either. A row with no area measured keeps the flag's answer (unmeasured =
    the conservative answer)."""
    return tuple(p.key for p in PERMITS if p.red_ruling and _on(row, p) and not _sliver(row, p))


def _sliver(row: Mapping[str, Any], p: Permit) -> bool:
    value = row.get(f"{p.column}_sqft")
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or math.isnan(value):
        return False
    return value < RED_TOUCH_MIN_SQFT


def _on(row: Mapping[str, Any], p: Permit) -> bool:
    value = row.get(p.column)
    if value is None or isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)


__all__ = [
    "AREAS", "BY_KEY", "CLEARED", "COLUMNS", "CROSSINGS", "CROSSING_BY_KEY", "CROSSING_COLUMNS", "Crossing", "EXEMPT",
    "PERMITS", "Permit", "RED_COLUMNS", "TRACED", "Traced", "crossings_on", "permits_on", "red_on",
]
