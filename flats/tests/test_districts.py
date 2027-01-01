"""Every district a city's own documents name, and what we decided about it.

:mod:`flats.encode.districts` reads the stored corpus and reports the
designations a jurisdiction prints that its encoded zone list does not carry.
That is a lead generator; this file is the answer sheet. One line per
designation, each opening with a verdict and then arguing from the page.

The property being defended is not that the answers are right -- it is that
**no designation goes unanswered**. The zone gap has been found four times in
this project, and every time the failure was silence rather than error: nobody
looked (Lake Oswego), a chapter stated a district with no observed lots
(Wilsonville V), two lists were never compared (the 35 zones ``rules.yaml`` had
never heard of), and a zone refused on a category the city's own glossary
disproves (Oregon City R-2). A ledger that prints a designation nobody has
ruled on is the same failure a fifth time, so this test fails when that
happens -- in either direction. A ruling for a designation the corpus no
longer prints is also a failure, because a decision that has outlived its
question is the staleness the dismissal re-read spent a day removing.

**What this file cannot see.** The ledger finds a designation only where the
corpus prints it as a parenthesised introduction, as a repeated bare line, or
inside a run of bare lines long enough to be a table's column heads. Three
kinds of district slip through all three: a one-character designation (Oregon
City's ``C``), one that appears exactly once and alone, and one that appears
in a document nobody has fetched. Those are recorded in :data:`BY_HAND`, found
while ruling the ledger's rows and kept here so the reading is not lost.
"""

from __future__ import annotations

import re

from flats.encode.districts import by_layer, unheld

#: How a ruling may open, and what each opening word commits us to next.
#:
#: ``encode``       a real base zone where our building belongs; queue it.
#: ``fetch``        a real base zone whose governing text is not in the store.
#: ``prohibited``   the code says our building may not go there.
#: ``conditional``  allowed only on a discretionary approval, which we refuse
#:                  the same way Oregon City R-2 was *accepted* -- by asking
#:                  whether the use is permitted outright, not whether it is
#:                  imaginable.
#: ``not-listed``   the use table carries no row our building could be.
#: ``column``       the document is held and the row is found, and the cell
#:                  still cannot be read because the table's cells and its
#:                  column heads do not line up in the extracted text. Lake
#:                  Oswego forced this one into existence. It is neither a
#:                  fetch (nothing to fetch) nor a reading (nothing readable),
#:                  and calling it either hides the only work that closes it.
#: ``overlay``      an overlay or plan district, not a base zone.
#: ``not-a-zone``   a formula variable, a table legend, a plan's name, a FEMA
#:                  map label, or extractor debris.
#: ``aliased``      a real base zone that IS encoded, under the spelling the
#:                  parcel layer uses rather than the one the ordinance
#:                  prints. Oregon City forced this one into existence: Title
#:                  17 says WFD from end to end and the county parcel layer
#:                  says WFDD on the four lots that carry it, and the rules
#:                  have to be keyed on the parcel spelling or they reach no
#:                  land at all. It is not an ``encode`` -- there is nothing
#:                  left to do -- and calling it one would leave a permanent
#:                  entry on a queue of work.
VERDICTS = frozenset(
    {
        "encode",
        "fetch",
        "prohibited",
        "conditional",
        "not-listed",
        "column",
        "overlay",
        "not-a-zone",
        "aliased",
    }
)

#: Verdicts that are claims about what a code says, and so must cite it. The
#: standing rule that a refusal has to argue from the page, applied to the one
#: half of this vocabulary where "the page" means something: ``overlay`` and
#: ``not-a-zone`` are claims about what a token *is*, and the sighting the
#: ledger prints is already the evidence.
MUST_CITE = frozenset(
    {"encode", "fetch", "prohibited", "conditional", "not-listed"}
)

RULINGS: dict[str, dict[str, str]] = {
    "or/clackamas/_unincorporated": {
        # 2027-01-01 (FOLLOWUPS 672), with Roadway Standards section 140.
        "OCRS-PDX": (
            "not-a-zone: the Oregon Coordinate Reference System's Portland map "
            "grid, which a Development Permit's plans are drawn on "
            "(roadway.140.txt#L21)."
        ),
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "RSCA": (
            "overlay: the River and Stream Conservation Area, ZDO Section 704, "
            "named with the Willamette River Greenway in 406.08 "
            "(406/406.08.txt#L40)."
        ),
        "WRG": (
            "overlay: the Willamette River Greenway, ZDO Section 705, named in "
            "406.08 (406/406.08.txt#L40); a greenway overlay, not a base zone."
        ),
        # Table 315-1's column heads are in the store at zdo.315.txt L44-L54:
        # R-5 - R-30 | VR-4/5 & VR-5/7 | R-2.5 | VTH | PMD | MR-1 | MR-2 |
        # HDR | VA | SHD | RCHDR. The Quadplexes row at L296-L306 reads
        # P[7,8], P[7,8], X, P, P, P, P, P, P, P, P -- so the one prohibition
        # is R-2.5 and every other urban residential district permits the pod
        # outright. The column order is confirmed a second way: three rows
        # (Child Care Facilities, Adult Daycare, Civic and Cultural) print an
        # "L" in positions 8, 10 and 11, and 315.03.1.2 names exactly HDR, SHD
        # and RCHDR as the districts with listed limited uses.
        # Five rulings stood here until 2026-09-08 -- R-2.5 prohibited, and
        # PMD, MR-1, MR-2 and VA to encode -- and all five are gone because
        # the work was done. That is the deletion this file's own staleness
        # test demands: a ruling is a decision about a question the ledger is
        # still asking, so when the zone is encoded the ledger stops reporting
        # it and the ruling is a record of a question, not an answer to a live
        # one. Four are left below, all of them fetches.
        #
        # ZDO Section 316 arrived in the store on 2026-09-08 and brought six
        # more designations with it: RA-1, RA-2, RR, RRFF-5, FF-10 and FU-10,
        # printed both as parenthesised introductions in 316.02 and as the
        # column heads of Table 316-1. Five carry lots and were encoded the
        # same day, all five refusals. RR carries none, so it stays a ruling.
        "RR": (
            "prohibited: Recreational Residential, the third column of ZDO "
            "Table 316-1. Its only dwelling rows are detached single-family "
            "(P), manufactured, prefabricated and single room occupancy; "
            "duplexes read X in this column and there is no triplex, quadplex "
            "or townhouse row anywhere in the table. Note 8 states it "
            "affirmatively -- 'each lot of record may be developed with only "
            "one of the following' -- and 316.03(A)(1) makes the silence a "
            "prohibition: 'Uses not listed are prohibited.' No lots carry it "
            "in the parcel layer, which is why it is ruled and not encoded."
        ),
        "VTH": (
            "fetch: Village Townhouse -- quadplexes P in Table 315-1, but its "
            "standards are in Table 315-3, which prints two cells in several "
            "of its three-column rows; lot size, coverage and rear setback "
            "are a column question before they are a reading."
        ),
        # SHD and RCHDR, and the six commercial districts Table 510-1 notes 13
        # and 15 send to RCHDR or HDR (RCC, RCO; RTL, CC, C-3, OC), left this
        # list on 2026-10-14 (FOLLOWUPS 61): 1005.02(L)'s bearing separations
        # are measured per lot line now (flats/geom/bearing.py), and all eight
        # are encoded -- RED BY RULING for design review (ZDO 1102.01(A)) like
        # HDR, which left on 2026-10-09 -- so the ledger stops reporting them.
        "PMU": (
            "encode: Planned Mixed Use -- P on the Quadplexes row, no note. "
            "Its dimensions are site-specific: Table 510-2 prints six "
            "different minimum lot sizes under one column head (PMU1 none, "
            "PMU2 2 acres, PMU3 3, PMU4 1/2, PMU5 10, PMU6 5) and Table 510-3 "
            "states the rest per site. The parcel layer spells them PMU1 "
            "through PMU6, which is 20 lots across four of the six."
        ),
        # The density formula's variables. ZDO 1012.04 spells the whole thing:
        # {GSA - [NR + HRA + (MRA x 0.5)]} / DLA = BD.
        "FAR": (
            "not-a-zone: floor area ratio. Table 510-2 has a Minimum Floor "
            "Area Ratio row and note 21 sends its arithmetic to Subsection "
            "1005.02(K); the harvest reads the capitalised abbreviation as a "
            "designation the way it reads DLA and BD below."
        ),
        "DLA": (
            "not-a-zone: district land area, the per-dwelling divisor ZDO "
            "1012.04 assigns to a district, not a district."
        ),
        "NR": (
            "not-a-zone: new road area, the first subtraction in the ZDO "
            "1012.04 density formula and capped there at 15 percent of GSA."
        ),
        "HRA": (
            "not-a-zone: highly restricted areas -- the steep slope, mass "
            "movement, floodway, greenway, habitat and water quality land ZDO "
            "1012.04 subtracts in full before dividing."
        ),
        "MRA": (
            "not-a-zone: moderately restricted areas, the 20-to-50 percent "
            "slopes ZDO 1012.04 halves before dividing."
        ),
        "BD": (
            "not-a-zone: base density, the result of the ZDO 1012.04 formula "
            "rather than a place it applies to."
        ),
        "HCAD": "overlay: Habitat Conservation Area District, ZDO Section 706.",
        "HCA": (
            "overlay: Habitat Conservation Area, the land ZDO Section 706 "
            "regulates; the same overlay as HCAD, spelled without the D."
        ),
        # Eight more sections arrived on 2026-09-20 -- 401, 406, 407, 511,
        # 513, 602, 604 and 702 -- fetched so that the ten farm, forest,
        # rural commercial, industrial, village service and open space
        # districts the September county map carries could be encoded as
        # use-gate refusals (EFU, TBR, AGF, VCS, RC, BP, LI, GI, RI, OSM are
        # all zone blocks now, so the ledger stops asking about them). Five
        # designations came in with the text that are not on the map.
        "RTC": (
            "prohibited: Rural Tourist Commercial, the first data column of "
            "ZDO Table 513-1. The table's only dwelling row is 'Dwellings, "
            "Detached Single-Family', P[2],A in this column, and note 2 "
            "confines the primary reading to one detached dwelling on a lot "
            "of record created on or before December 7, 1983; no duplex, "
            "triplex, quadplex or townhouse row. No lot inside the UGB "
            "carries it, which is why it is ruled and not encoded."
        ),
        "HV": (
            "not-a-zone: High Value Farmland, the first column head of ZDO "
            "Table 401-1 (401.04(A)(9)), which prints the EFU use table twice "
            "over, once per soil class."
        ),
        "LV": (
            "not-a-zone: Low Value Farmland, the second column head of ZDO "
            "Table 401-1 (401.04(A)(10)); the other half of the same pair."
        ),
        # RSCA and WRG (overlays, ZDO 704 and 705) stood here until
        # 2026-10-31. Their one sighting, 406.08(B)(2), only counted because
        # the whole-document print ran the next sentence ("a primary safety
        # zone") onto the same line; the section file (406/406.08.txt#L40)
        # prints a sentence to a line, the ledger stopped asking, and the
        # rulings went with it (FOLLOWUPS 73 batch 7).
        "WQRAD": (
            "overlay: Water Quality Resource Area District, ZDO Section 709."
        ),
        # 2026-11-29 (FOLLOWUPS 58): zdo.709 stored; it prints the area itself.
        "WQRA": (
            "overlay: Water Quality Resource Area, the land ZDO Section 709 "
            "covers (s5o flag clackamas_wqra)."
        ),
        "HL": (
            "overlay: Historic Landmark, one of the three cultural resource "
            "designations ZDO 202 sends to Section 707."
        ),
        "HD": "overlay: Historic District, ZDO 202 and Section 707.",
        "HC": "overlay: Historic Corridor, ZDO 202 and Section 707.",
        # ZDO 1007 arrived in the store on 2026-11-28 (FOLLOWUPS 222,
        # flats/clack-zdo-overlays) and brought one abbreviation with it.
        "NCPRD": (
            "not-a-zone: North Clackamas Parks and Recreation District, the "
            "park district whose Park and Recreation Master Plan ZDO 1007.04 "
            "names for bikeways and trails (zdo.1007.txt)."
        ),
        # ZDO Section 703 arrived in the store on 2026-11-18 (FOLLOWUPS 204,
        # flats/clackamas-fixes) and brought three abbreviations with it.
        "FMD": (
            "overlay: Floodplain Management District, ZDO Section 703, applied "
            "to FEMA's special flood hazard areas (703.04). ZDO 845.01(3) "
            "prohibits the quadplex in it; quadfit carves the flood area off "
            "every unincorporated lot (overlays.yaml clackamas_fmd)."
        ),
        "SFHA": (
            "not-a-zone: special flood hazard area, the FEMA map area ZDO "
            "703.04 applies the Floodplain Management District to (defined at "
            "703.05(GG))."
        ),
        "FIS": (
            "not-a-zone: the Flood Insurance Study for Clackamas County dated "
            "January 18, 2019, the FEMA document ZDO 703.04 adopts with its "
            "rate maps."
        ),
    },
    "or/clackamas/gladstone": {
        "FM": "overlay: Flood Management Area District, GMC 17.29.",
        "WQ": "overlay: Water Quality Resource Area District, GMC 17.27.",
        "HCAD": "overlay: Habitat Conservation Area District, GMC 17.25.",
        "HCA": "overlay: Habitat Conservation Area, the land GMC 17.25 covers.",
        "AE": (
            "not-a-zone: a FEMA flood insurance rate map zone letter, quoted "
            "by GMC 17.29 where it lists Zones A, AE and so on."
        ),
    },
    "or/clackamas/canby": {
        # 2026-10-07: R-1, R-1.5, R-2, C-R, C-1, C-2, C-M, M-1 and M-2 are zone
        # blocks. What the harvest prints besides is two overlays, a plan name,
        # a sub-area and a definition.
        "WO": (
            "overlay: Wetland Overlay Zone, CMC 16.39 (cmc.16.12.010 L35 lists "
            "it as a designation; cmc.16.76.010 L13 names it)."
        ),
        # 2026-11-29 (FOLLOWUPS 207 item 2): 16.37 and 16.39 came into the
        # store and print their overlay and two worked examples of it.
        "RO": (
            "overlay: Riparian Overlay Zone, CMC 16.37 (cmc.16.37.010 L3), carrying "
            "16.130's Molalla corridor; flagged in quadfit as nhd_flowline_canby "
            "and canby_molalla_river_area."
        ),
        "C-2/RO": (
            "not-a-zone: the purpose statement's example of the overlay laid on a "
            "base zone ('example: R-1/RO, C-2/RO, etc.', cmc.16.37.010 L3)."
        ),
        "C-2/WO": (
            "not-a-zone: the purpose statement's example of the overlay laid on a "
            "base zone ('example: R-1/WO, C-2/WO, etc.', cmc.16.39.010 L3)."
        ),
        # 2026-12-08 (FOLLOWUPS 204, overlay-maps-204): 16.40 came into the
        # store and prints its overlay laid on a base zone.
        "M-2/H": (
            "not-a-zone: the purpose statement's example of the Hazard Overlay "
            "laid on a base zone ('example: R-1/H, M-2/H, etc.', cmc.16.40.010 "
            "L18); the overlay itself is traced as canby_hazard_overlay."
        ),
        "TC": (
            "overlay: the Transitional Commercial sub-area of the Downtown "
            "Canby Overlay, CMC 16.41.020 A.2. Its boundary is a figure in the "
            "code, not a map layer; the C-1 block's notes carry the doubt "
            "(multi-family on R-2 standards is outright there)."
        ),
        "NRDCP": (
            "not-a-zone: the North Redwood Development Concept Plan, which "
            "CMC 16.13.010 (cmc.16.13.010 L5) says the North Redwood Plan "
            "District implements."
        ),
        "CBD": (
            "not-a-zone: the defined term Central business district "
            "(cmc.16.04.110 L1), not a district with a use list."
        ),
        # 2026-12-06 (rel17 fourth pack, canby-cut): the section cut puts the
        # bakery row's trailing industry code on a line of its own.
        "SIC 5461": (
            "not-a-zone: the Standard Industrial Classification code for retail "
            "bakeries closing the C-1 and C-R use-list rows (16.22/16.22.010 L39, "
            "16.24/16.24.010 L12), not a district."
        ),
    },
    "or/clackamas/sandy": {
        # 2026-10-07: SFR, R-1, R-2, R-3, C-1, C-2, C-3, I-1, I-2, I-3 and POS
        # are zone blocks. What the harvest prints besides is the overlays and
        # one defined term.
        "NSA": (
            "not-a-zone: net site area, the density denominator SDC 17.30 "
            "defines ('Calculation of Net Site Area (NSA)') and multiplies by "
            "each zone's units per acre."
        ),
        "FSH": (
            "overlay: Flood and Slope Hazard, SDC 17.60. Not screened by this "
            "layer (UNSCREENED in test_overlay_reach, FOLLOWUPS)."
        ),
        "FIS": (
            "not-a-zone: the Flood Insurance Study, the FEMA document SDC "
            "17.60 names as the source of the FSH flood boundary."
        ),
        "BVO": (
            "overlay: Bornstedt Village Overlay, SDC 17.54.40; applies to a "
            "mapped village area, not a base zone."
        ),
        "CHR": (
            "overlay: Cultural or Historic Resource designation, SDC 17.62; "
            "applied site by site."
        ),
        "DOGAMI": (
            "not-a-zone: the state geology agency whose Hillside Development "
            "slope map SDC 17.56 reads the 25 percent slope test from."
        ),
    },
    "or/clackamas/estacada": {
        # 2026-10-07: C-2, CMU, R-3, R-1, R-2, NCR, D, C-1, MMU, R-C, H-C, O-C,
        # M-1, A-P and O-S are zone blocks. What the harvest prints besides is
        # an overlay, an airport term, a runway-protection term and a heading.
        "P-D": (
            "overlay: Planned Development, EMC Chapter 16.52; 'may be "
            "established in combination with any other zone', at least five "
            "acres, approved case by case (emc.16.zones.txt L3303-L3309)."
        ),
        "ODAV": (
            "not-a-zone: the Oregon Department of Aviation, the agency EMC "
            "16.54 notifies of land use applications near the runway."
        ),
        "RPZ": (
            "not-a-zone: the runway protection zone, a defined term "
            "(emc.16.08.txt L407) the Airport Safety overlay uses; the overlay "
            "is not screened (FOLLOWUPS)."
        ),
        "HISTORY": (
            "not-a-zone: the 'HISTORY' heading the codifier prints under each "
            "section (its amending ordinances)."
        ),
    },
    "or/clackamas/molalla": {
        # 2026-12-13 (street-class-figs), surfaced by the 2018 Transportation
        # System Plan the duet-leads fetch stored: five abbreviations the plan
        # defines in its prose, none of them a zoning district.
        "CBD": (
            "not-a-zone: Central Business District, the TSP's name for the "
            "downtown in its street-design prose (tsp.2018.txt#L4152)."
        ),
        "MRSD": (
            "not-a-zone: the Molalla River School District, an agency "
            "(tsp.2018.txt#L1017)."
        ),
        "STA": (
            "not-a-zone: Special Transportation Area, an ODOT highway "
            "designation (tsp.2018.txt#L2356)."
        ),
        "TAZ": (
            "not-a-zone: Transportation Analysis Zone, a traffic-model unit "
            "(tsp.2018.txt#L498)."
        ),
        "URD": (
            "not-a-zone: Urban Renewal District, a tax-funded financing area "
            "(tsp.2018.txt#L4022)."
        ),
        # 2026-12-09 (molalla-encode): R-1, R-2, R-3, R-5, C-1, C-2, M-1, M-2
        # and PSP are zone blocks. What the harvest prints besides is two
        # overlays, a use-table cell and two agency names.
        "CU/S": (
            "not-a-zone: a cell of Table 17-2.2.030, conditional use subject to "
            "the special use standards (17-2.2.030 L20, L60; Wireless "
            "Communication Facilities rows L482-L486)."
        ),
        "SC": (
            "overlay: Support Commercial, MDC 17-2.4.010; the M-2 district's "
            "uses and standards apply inside it (L10), and M-2 refuses the "
            "building."
        ),
        "WR": (
            "overlay: Water Resources, MDC 17-2.4.030; flagged in quadfit as "
            "nhd_flowline_molalla, state_riparian_molalla and "
            "molalla_wetland_reach."
        ),
        "DLCD": (
            "not-a-zone: the Department of Land Conservation and Development, "
            "notified of legislative amendments (17-4.1.050 L42)."
        ),
        "SCTD": (
            "not-a-zone: South Clackamas Transit District, named in the street "
            "design considerations (17-3.6.020 L369)."
        ),
    },
    "or/clackamas/happy-valley": {
        # 2026-09-20: the September map put 23 Happy Valley codes in front of
        # the screen and five more chapters came into the store to answer
        # them (16.23, 16.24, 16.25, 16.31, 16.67). The FU-10 ruling that
        # stood here from 2026-09-08 (prohibited, Table 16.22.010-1) is gone
        # the way this file's staleness test demands: the refusal it named
        # is now a block, keyed FU10 the way the city's layer spells it on
        # twelve lots, and the harvest stopped printing the token. The five
        # chapters print six tokens of their own, below.
        "NROZ": "overlay: Natural Resources Overlay Zone, HVMC 16.32.",
        # 2026-11-29 (FOLLOWUPS 232): 16.36 and 16.37 came into the store and
        # name their overlays. Both are mapped only on figures; hv-trace-232
        # (2026-11-29) holds them as drawn_areas.center_overlays (PVNC from
        # the city's layer, CR traced), qualified_by on quadplex_allowed.
        "PVNC": (
            "overlay: Pleasant Valley Neighborhood Center Overlay Zone, HVMC "
            "16.36 (16.36.pleasant-valley-center.txt L17)."
        ),
        "CR": (
            "overlay: Carver Riverfront Center Overlay Zone, HVMC 16.37 "
            "(16.37.carver-riverfront.txt L17)."
        ),
        "MUR": (
            "aliased: the family name 16.31 gives the mixed use residential "
            "districts (16.31.rock-creek-pmu.txt L27); the city's layer "
            "prints the four members MURS, MURA, MURM and MURX, all encoded, "
            "and the three MURM tiers as MURM1/2/3, aliased to MURM in the "
            "layer's zone_rulings."
        ),
        "MUE-NC": (
            "not-a-zone: the neighborhood commercial subdistrict a Rock Creek "
            "master plan may establish, named once in 16.31 (L27) as a "
            "district the plan amendment process can create; no chapter holds "
            "a use table for it and no lot on the September map carries it."
        ),
        "PMU6": (
            "not-a-zone: a Clackamas County comprehensive plan designation, "
            "named by 16.23.010.C as the Eagle Landing Plan Area land the "
            "RCMU district may be applied to (16.23.commercial.txt L158) and "
            "converted to RCMU by Table 16.67.070-1 (L224). Neither map "
            "prints it; the county's own PMU districts print PMU1-3."
        ),
        "RSIA": (
            "not-a-zone: Metro's Regionally Significant Industrial Areas, "
            "the Title 4 designation 16.25.010 cites as the purpose of the "
            "Industrial Campus district (L690)."
        ),
        # TIA (traffic impact analysis, not a zone) left the ledger when
        # Happy Valley was cut into sections (2026-10-24): one sentence to a
        # line put its parenthesis three sentences from the word "district".
        # 2026-10-15 (FOLLOWUPS 89): 16.44 came into the store for its
        # driveway sentences and prints two legacy district names.
        "GC": (
            "not-a-zone: General Commercial, named only in 16.44.060.C.1's "
            "affordable-housing density bonus list (16.44.special-standards.txt "
            "L1452), a bonus for projects of five or more units (L1424). No "
            "chapter of the current Title 16 holds the district -- 16.23's are "
            "MUC, MUE, RCMU, VC, VO, CCC and MCC -- and the city's map prints "
            "no GC lot."
        ),
        "NC": (
            "not-a-zone: Neighborhood Commercial, named in the same 16.44.060.C.1 "
            "list as GC (L1452); no chapter holds it and the map prints no NC lot."
        ),
    },
    "or/clackamas/lake-oswego": {
        # LOC 50.03.002's use table is the loosest residential permission in
        # the corpus and the least readable: its only household-living row is
        # "Residential use at R-5 density or greater", and the extractor
        # prints eleven cells against fifteen column heads. Which zones carry
        # the P cannot be read off the page, so every commercial, industrial
        # and public column is ruled the same way -- one fix (reading the
        # table by column) answers all ten at once.
        "NC": (
            "column: Neighborhood Commercial, a head of the LOC 50.03.002 use "
            "table whose 'Residential use at R-5 density or greater' row "
            "prints 11 cells against 15 heads."
        ),
        "GC": "column: General Commercial, same LOC 50.03.002 table.",
        "HC": "column: Highway Commercial, same LOC 50.03.002 table.",
        "OC": "column: Office Campus, same LOC 50.03.002 table.",
        "EC": "column: East End Commercial, same LOC 50.03.002 table.",
        "FMU": "column: Foothills Mixed Use, same LOC 50.03.002 table.",
        "IP": "column: Industrial Park, same LOC 50.03.002 table.",
        "CI": "column: Campus Institutional, same LOC 50.03.002 table.",
        "PF": "column: Public Functions, same LOC 50.03.002 table.",
        "PNA": "column: Park Natural Area, same LOC 50.03.002 table.",
        "R-2.5": (
            "encode: WLG Townhome Residential -- LOC 50.04 Table "
            "50.04.001-15 gives its yard setbacks and 50.04 caps it at 35 ft; "
            "a townhouse zone we hold none of, use permission not yet read."
        ),
        "RMU": (
            "encode: WLG Residential Mixed Use -- LOC 50.04 Table "
            "50.04.001-17 gives its yard setbacks; a residential zone we do "
            "not hold, use permission not yet read."
        ),
    },
    "or/clackamas/milwaukie": {
        # 2026-11-28 (mil-wl-chapters, FOLLOWUPS 222): Title 18, 16.32 and
        # 19.700 stored whole.
        "MHHW": (
            "not-a-zone: mean higher-high water, defined at MMC 18.08.010 "
            "(18.flood-hazard.txt#L310), a tidal datum."
        ),
        "OHWM": (
            "not-a-zone: the ordinary high water mark, defined at MMC "
            "18.08.010 (18.flood-hazard.txt#L328), where the riparian buffer "
            "zone is measured from."
        ),
        "RBZ": (
            "not-a-zone: the riparian buffer zone of MMC 18.08.010 "
            "(18.flood-hazard.txt#L373), a protection area inside the "
            "regulatory floodplain, which milwaukie_flood_metro and fema_sfha "
            "already hold as a closer look."
        ),
        "SFHA": (
            "not-a-zone: the special flood hazard area, FEMA's base flood, "
            "defined at MMC 18.08.010 (18.flood-hazard.txt#L382); fema_sfha "
            "flags it."
        ),
        "RPZ": (
            "not-a-zone: a tree's root protection zone, MMC 16.32.042.G "
            "(16.32.tree-code.txt#L919)."
        ),
        "PAR": (
            "not-a-zone: the Downtown and Riverfront Plan's Public Area "
            "Requirements, the street designs MMC 19.708.1.C sends downtown "
            "frontages to (19.700.public-facility-improvements.txt#L679)."
        ),
        "SDC": (
            "not-a-zone: a system development charge, named in MMC 19.700 "
            "(19.700.public-facility-improvements.txt#L1050), a fee."
        ),
        # Seven rulings left here on 2026-09-20 -- OS, MUTSA and NME as
        # refusals read off Tables 19.304.2 and 19.312.2, and BI, M, C-CS and
        # C-G, which the ledger never printed at all -- because all seven are
        # zone blocks now: use-gate refusals quoting the chapter, written the
        # day the September county map carried them onto lots. The four that
        # stay are the ones the map carries and the city permits in some form;
        # the layer's `zone_rulings` holds them as `to_read` so the copy stops
        # asking, and this ledger holds them as what they are.
        "NMIA": (
            "not-a-zone: the North Milwaukie Innovation Area Plan, named at "
            "MMC 19.312.1.A as what MUTSA and NME implement."
        ),
        # 2026-11-09 (FOLLOWUPS 166): two tokens Ord. 2265 printed when it
        # recast the M and BI zones as tables.
        "ACC": (
            "not-a-zone: the legend code \"ACC = Accessory\" under Tables "
            "19.309.2 and 19.310.2 (19.309.2.txt L163, 19.310.2.txt L176), "
            "a use-table cell value, not a district."
        ),
        "D.E.Q": (
            "not-a-zone: the Oregon Department of Environmental Quality, "
            "named in MMC 19.309.4 (L41) as the agency whose nuisance "
            "definitions an M-zone use must not breach."
        ),
    },
    "or/clackamas/oregon-city": {
        # Four rulings stood here until 2026-09-08 -- MUC-1, MUC-2, MUD and
        # WFD, all four to encode -- and three are gone because the zones are
        # encoded and the ledger no longer asks. WFD is the fourth and it is
        # the odd one: the zone is encoded, under the parcel layer's spelling
        # WFDD, so the ledger goes on printing the ordinance's WFD forever and
        # a ruling has to stay to answer it. That is what `aliased` is for.
        #
        # Two of the three that went taught something worth keeping even
        # though the ruling itself is gone. The MUC-1 ruling written from the
        # use table said the district carries "a 5 ft maximum front setback"
        # and "the same 17.4 du/acre minimum density" -- and reading the
        # section found that OCMC 17.29.050.I exempts a standalone residential
        # development of fewer than five units from BOTH. So the two standards
        # that ruling named are the two this pod does not carry, and the
        # difference is one paragraph that MUC-2, C and the general commercial
        # district do not have. A ruling made off a use table is a queue
        # entry, never a reading.
        "WFD": (
            "aliased: OCMC 17.35, the Willamette Falls Downtown District, is "
            "encoded -- as WFDD, which is how the county parcel layer spells "
            "it on the four lots that carry it. Title 17 says WFD throughout "
            "and never WFDD; the rules must be keyed on the parcel spelling "
            "or they reach no land, and Oregon City has exactly one "
            "Willamette Falls Downtown district, so the two names cannot be "
            "two places."
        ),
        "MUC": (
            "not-a-zone: the chapter name OCMC 17.29.010 gives the mixed-use "
            "corridor; the zone list at 17.06.010 carries MUC-1 and MUC-2, "
            "not a bare MUC."
        ),
        "NROD": (
            "overlay: Natural Resource Overlay District, OCMC 17.49, one of "
            "the five overlays 17.06.010 lists after the base districts."
        ),
    },
    "or/clackamas/rivergrove": {
        "HID": (
            "overlay: the RLDO's Flood Hazard District, which it abbreviates "
            "HID; an overlay carrying special requirements in addition to the "
            "base zone."
        ),
    },
    "or/clackamas/tualatin": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "NRPO-GR": (
            "overlay: the Riverbank Greenway part of the Natural Resource "
            "Protection Overlay District, TDC 72.030(2) (72/72.030.txt#L5)."
        ),
        "NRPO-OG": (
            "overlay: the Other Greenways part of the Natural Resource "
            "Protection Overlay District, TDC 72.030(4) (72/72.030.txt#L21)."
        ),
        "SDC": (
            "not-a-zone: a Parks Systems Development Charge, a fee (TDC 72.100, "
            "72/72.100.txt#L1)."
        ),
        # The six chapters fetched 2026-09-20 (42, 50, 54, 56, 60, 61) each
        # run to the NEXT chapter's first section, so the next chapter's
        # heading sits at the tail of the slice and the harvest prints it.
        # Five real zones arrived that way with no Clackamas lot under them.
        # Washington County's map (run 51, 2026-10-01) put lots under four
        # of the five and under six more, and the eleven chapters were
        # fetched that day (43, 44, 49, 51, 52, 53, 57, 58, 62, 64, 65). CN
        # and MP are refusal blocks now and left this ledger; RH and MUC
        # moved from fetch to encode; CC and RH-HR arrived, and CC left
        # again when it was encoded (2026-10-02, Map 10-3 traced). Only
        # CO/MR is still the tail of another chapter's slice, with no lot.
        "CO/MR": (
            "fetch: Mid-Rise/Office Commercial, TDC Chapter 55 -- its "
            "heading closes 54.cg.txt (L358). No Clackamas lot carries it, "
            "and none of the Washington side's (run 51, 2026-10-01)."
        ),
        # 2026-11-29 (FOLLOWUPS 232): the definitions slice came into the store.
        "CWS": (
            "not-a-zone: Clean Water Services, 'A special service district' "
            "(31.definitions-a.txt L189) -- the sewer and surface-water agency, "
            "not a zoning district."
        ),
        "TDC 73C": (
            "not-a-zone: a chapter reference split onto its own line -- "
            "'No minimum setback required adjacent to joint access approach "
            "in accordance with / TDC 73C.' in the MP setback table "
            "(62.mp.txt L225-L227, L235-L237), and the flag lot row of "
            "40-41.residential.txt (L519). Chapter 73C is access standards."
        ),
        # GC, the alias Chapter 54's running page header printed, went with the
        # header: the readable section text (2026-10-23) takes page furniture out.
        "CURD": (
            "not-a-zone: the Central Urban Renewal District, an urban renewal "
            "area whose Blocks 11, 28 and 29 the outdoor pet day care "
            "limitation in 54.210 keeps such uses out of (54.cg.txt L258-"
            "L259); a boundary the chapter refers to, not a zoning district."
        ),
        "WPD": "overlay: Wetlands Protection District, TDC Chapter 71.",
        "WPA": (
            "overlay: Wetlands Protected Area, the inner of the two areas TDC "
            "71 divides the Wetlands Protection District into."
        ),
        "WFA": (
            "overlay: Wetlands Flood Area, the balance of the Wetlands "
            "Protection District under TDC 71."
        ),
        "NRPO": (
            "overlay: Natural Resource Protection Overlay District, TDC "
            "Chapter 72."
        ),
        # 2026-10-24: in readable sections a parenthesis is read with the
        # sentence before it, which is how the printed paragraph had it.
        "NRPO-GC": (
            "overlay: the Creek Greenways part of the Natural Resource "
            "Protection Overlay District, TDC 72.030(3)."
        ),
        "SPMA": (
            "overlay: the Sweek Pond Management Area, defined in TDC 71.020 "
            "and fixed on Map 71-1 with the Wetlands Protection District."
        ),
    },
    "or/clackamas/wilsonville": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "FAA": (
            "not-a-zone: the Federal Aviation Administration, named for beacon "
            "lighting in 4.800 (4.800.txt#L39)."
        ),
        "PDR-7": (
            "encode: WC 4.113(.01)C divides Planned Development Residential "
            "into PDR-1 through PDR-7 and we hold PDR-1 through PDR-6; the "
            "seventh was never encoded."
        ),
        "PDR-S": (
            "not-a-zone: a base zone wearing the solar overlay. WC "
            "4.137(.01)A creates an 'S' overlay that 'may be used in "
            "conjunction with any underlying residential base zone (e.g., "
            "PDR-S, R-S, etc.)'."
        ),
        "R-S": "not-a-zone: the R zone under the same WC 4.137 solar overlay.",
        "RSIA": (
            "prohibited: Planned Development Industrial - Regionally "
            "Significant Industrial Area, WC 4.135.5, industrial land whose "
            "use list has one residential line, (.03)J: 'Residential uses "
            "shall not exceed ten percent of total floor area' (4.planning."
            "txt L10454). A lot carrying only the pod is all residential. "
            "Re-ruled 2026-10-01 from not-listed; the refusal block is keyed "
            "PDI-RSIA, the map's spelling, which is why this token stays "
            "unheld."
        ),
        "SROZ": (
            "overlay: Significant Resource Overlay Zone, WC Section 4.139.00."
        ),
        "CCDOD": (
            "overlay: Coffee Creek Industrial Design Overlay District, WC "
            "Section 4.134, an overlay within the RSIA zone."
        ),
        "J 1J 1J": (
            "not-a-zone: extractor debris from a tax-lot schedule in WC 4, "
            "where it sits between 'S2 TL 500' and a street address."
        ),
        # 2026-10-28, surfaced when WC 4 was cut into readable sections (one
        # sentence to a line, so a parenthesis wrapped from a zone word above
        # now sits beside it).
        "C-MU": (
            "not-a-zone: Commercial-Mixed Use, a sub-district of the Town "
            "Center zone (4.132, 'A. Commercial-Mixed Use (C-MU):'); the map "
            "zones the lot TC, which the layer holds."
        ),
        "MU": (
            "not-a-zone: Mixed Use, a Town Center sub-district (4.132, 'D. "
            "Mixed Use (MU):'); the map zones the lot TC."
        ),
        "PDR": (
            "not-a-zone: the Planned Development Residential family named as "
            "a whole (4.008, '(PDR, PDC, TC, PDI, RN etc.)'); its members "
            "PDR-1 to PDR-7 are ruled one by one."
        ),
        "B-H": "not-a-zone: a subsection range, 4.139.05(.04) B-H, not a district.",
        "FDP": "not-a-zone: a Final Development Plan, a Villebois application (4.125).",
        "SAP": "not-a-zone: a Specific Area Plan of the Villebois Village Master Plan (4.001 def. 301).",
        "SR": "overlay: a significant resource under the SROZ, 4.139.00 ('the significant resource (SR)').",
        "SRIR": "not-a-zone: a Significant Resource Impact Report (4.001 def. 290), an application document.",
        # 2026-11-29, surfaced by Supp. No. 7 (FOLLOWUPS 218): the new 4.196
        # variance text names FDA-H, and 4.132 relettered its sub-districts.
        "FDA-H": (
            "aliased: the Future Development Agricultural-Holding zone (4.120) "
            "as the ordinance spells it; the map prints it with a plan letter "
            "and the layer holds all five, FDAHC, FDAHI, FDAHP, FDAHR, FDAHV."
        ),
        "MS": (
            "not-a-zone: Main Street, a Town Center sub-district (4.132, 'B. "
            "Main Street (MS):'); the map zones the lot TC."
        ),
        # 2026-11-29, surfaced when lane pws-gw stored the TSP (tsp.txt).
        "URD": (
            "not-a-zone: an Urban Renewal District, a tax-increment financing "
            "area the TSP names ('Urban Renewal Districts (URD) are \"blighted\" "
            "areas', tsp.txt#L546), not a zoning district."
        ),
    },
    "or/multnomah/_unincorporated": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "FHBM": (
            "not-a-zone: FEMA's Flood Hazard Boundary Map, where an area 'may "
            "be designated as Zone A' (39/39.5005.txt#L8-L9)."
        ),
        "PAM": (
            "overlay: Protected Aggregate and Mineral Resources, 'the special "
            "overlay district designation' applied only to protected Goal 5 "
            "sites (39/39.5415.txt#L31-L32)."
        ),
        "S-1 2022": (
            "not-a-zone: the code supplement stamp printed under a page footer "
            "(39/39.5190.txt#L7)."
        ),
        "S-1 2023": (
            "not-a-zone: the code supplement stamp printed under a page footer "
            "(39/39.4743.txt#L25, 39/39.4925.txt#L7)."
        ),
        "WRG": (
            "overlay: the Willamette River Greenway Overlay, listed with the "
            "SEC and Flood Hazard overlays in 39.9045 (39/39.9045.txt#L14-L15)."
        ),
        # Three designations surfaced 2026-10-31 when FOLLOWUPS 73 batch 7 cut
        # the county code into section files.
        "AA": (
            "not-a-zone: the list letter of an accessory-use item, '(AA) "
            "Solar, photovoltaic and wind turbine alternative energy "
            "production facilities' in MCC 39.4220 (39/39.4220.txt#L118)."
        ),
        "MUF": (
            "aliased: the family name of the Multiple Use Forest zone ('the "
            "MUF base zone', 39.muf.txt#L464); the one district printed is "
            "MUF-19, encoded as MUF19."
        ),
        "RC": (
            "fetch: Rural Center, a base zone whose heading is printed at "
            "the end of 39/39.4395.txt#L6 ('4.C.1 - RURAL CENTER (RC)'); "
            "its own sections are not in the store. Its 14 lots lie outside "
            "the urban growth boundary and are RED in run 99."
        ),
        # 2026-11-29 (FOLLOWUPS 232), surfaced when Part 5 was stored.
        "HP-1": (
            "overlay: the Historic Preservation District, a site-by-site "
            "historic designation on the zoning map (MCC 39.5105, "
            "39.historic-preservation.txt#L22-L24); it keeps the base zone's "
            "allowed uses (39.5160(A)(2), #L114-L115) and sends a building on "
            "the premises through design review under 39.8450 (#L157-L160). "
            "The county publishes no layer for it, so no lot is matched to it."
        ),
        # 2026-12-03 (mult-ch39-xref), surfaced when Part 9 was stored and cut.
        "DIVISIONS": (
            "not-a-zone: a heading word, the wrapped second line of 'CATEGORY "
            "1 LAND DIVISIONS.' and its three siblings (39/39.9035.txt#L2) and "
            "of the part title '9.D - LAND DIVISIONS' (39/39.9300.txt#L10)."
        ),
        "DIVIDED": (
            "not-a-zone: a heading word, the last line of '39.9700 LEGALIZATION "
            "OF LOTS AND PARCELS THAT WERE PREVIOUSLY UNLAWFULLY DIVIDED.' "
            "(39/39.9700.txt#L4) and of the 9.G part title (39/39.9650.txt#L30)."
        ),
        "MUF-20": (
            "not-a-zone: a former district, named only for the dates in "
            "39.9700(A)(1)(c) on which a lot divided under it may be legalized "
            "(39/39.9700.txt#L28-L33). The forest zone on today's map is "
            "MUF-19, encoded as MUF19; no lot carries MUF-20."
        ),
        "MUF-38": (
            "not-a-zone: a former district, named with MUF-19 for the dates in "
            "39.9700(A)(1)(c) (39/39.9700.txt#L34-L39). No lot carries it; "
            "the forest zone on today's map is MUF-19, encoded as MUF19."
        ),
    },
    "or/multnomah/troutdale": {
        # 2026-12-13 (street-class-figs), surfaced by the 2014 TSP as amended
        # in 2022, which the duet-leads fetch stored.
        "CBD": (
            "not-a-zone: Central Business District, a heading in the TSP's "
            "parking prose (tsp.2014-amended-2022.txt#L3196)."
        ),
        "URD": (
            "not-a-zone: Urban Renewal District, a tax-funded financing area "
            "(tsp.2014-amended-2022.txt#L5690)."
        ),
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "SFHA": (
            "not-a-zone: Special Flood Hazard Area, the FEMA map area defined "
            "in 1.040 (1.040.txt#L291)."
        ),
        # 2026-10-24, surfaced when the TDC was cut into readable sections.
        "FHBM": (
            "not-a-zone: FEMA's Flood Hazard Boundary Map, named in the "
            "definitions (1.040) where an area 'may be designated as Zone A'."
        ),
        "CR": (
            "overlay: a Community Resource, a historic designation; 8.165 "
            "keeps a manufactured home from being sited next to one."
        ),
        # 2026-11-29 (FOLLOWUPS 232), surfaced when Chapter 4 was stored.
        "VECO": (
            "overlay: the Vegetation Corridor and Slope District (4.300), "
            "carved from buildable ground by quadfit's troutdale_veco off "
            "the city's own layer."
        ),
    },
    "or/multnomah/wood-village": {
        # 2026-12-13 (street-class-figs), surfaced by the 2017 TSP the
        # duet-leads fetch stored.
        "TIF": (
            "not-a-zone: Tax Increment Financing, a funding source "
            "(tsp.2017.txt#L3599)."
        ),
        # 2026-12-05 (rel17 coverage pack), surfaced when Wood Village was cut into
        # sections (library-242a): the section file prints the wrapped "GLA" of
        # Table 350-1A on a line of its own.
        "GLA": (
            "not-a-zone: gross leasable area, the floor-area divisor of Table 350-1A's "
            "commercial, industrial and daycare parking ratios (350/350.045.txt "
            "L53-L86); the pod's row is Household Living, 1-4 units, 1 per unit "
            "(L50), so no GLA ratio reaches it."
        ),
    },
    "or/multnomah/fairview": {
        "F-2": (
            "aliased: the Agricultural Holding Zone, which FMC 19.25 calls F-2 "
            "from its heading down and the county parcel layer calls AH on the "
            "three lots that carry it. Encoded as AH on 2026-09-20 -- a "
            "use-gate refusal off 19.25.020's six permitted uses, whose one "
            "dwelling is for the farm's owner, operator or help."
        ),
        "MH": (
            "not-listed: FMC 19.30.100 permits manufactured and prefabricated "
            "homes inside a manufactured home park, one per 2,500 sq ft space "
            "at least 30 by 40 ft; a four-unit attached building is not among "
            "its permitted uses."
        ),
        "R2": (
            "not-a-zone: a standard's identifier in the FMC 19.65 town centre "
            "design table, printed at the end of a row beside cells reading "
            "'X' and 'X - 60%'."
        ),
        "V1-30": (
            "not-a-zone: a FEMA flood insurance zone label, quoted in FMC "
            "19.105's definition of area of special flood hazard."
        ),
        "VE": "not-a-zone: the other FEMA flood zone label in that same FMC "
        "19.105 definition.",
    },
    "or/multnomah/gresham": {
        # 2026-12-13 (street-class-figs), surfaced by the Community
        # Development Plan appendices the duet-leads fetch stored.
        "HPCD": (
            "overlay: the Hillside Physical Constraint District, a special "
            "purpose (overlay) district the plan appendix applies to annexed "
            "slopes (cp.vol2.appendices-a-i.txt#L86). The stored development "
            "code no longer prints the name (store-wide grep, 2026-12-13); its "
            "hillside overlay is the HGRO, carved and flagged as gresham_hgro."
        ),
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "HGRO": (
            "overlay: the Hillside and Geologic Risk Overlay, GDC 5.0200 (named "
            "at 5/5.0702.txt#L9); carved and flagged as gresham_hgro."
        ),
        "PL-PV": (
            "aliased: Public Land - Pleasant Valley (4/4.1403.txt#L11), encoded "
            "under the parcel layer's spelling PUB-PV."
        ),
        "S1": (
            "not-a-zone: a design-standard label in a figure caption, 'Figure "
            "4.1252(A)(3)(S1)' (4/4.1252.txt#L452)."
        ),
        "S3": (
            "not-a-zone: a design-standard label in figure captions, 'Figure "
            "4.1252(A)(2)(S3)' (4/4.1252.txt#L345)."
        ),
        "S6": (
            "not-a-zone: a design-standard label, '(A)(1)(S6) standard' "
            "(4/4.1152.txt#L152)."
        ),
        "S7": (
            "not-a-zone: a design-standard label, '(A)(1)(S7) standard' "
            "(4/4.1252.txt#L219)."
        ),
        "TC-PV": (
            "encode: the Pleasant Valley Town Center sub-district, GRC 4.1420 "
            "-- it 'permits a wide range of housing types, including "
            "live-work uses, mixed-use buildings, and adjacent townhouses and "
            "apartments'. We hold its five Pleasant Valley neighbours and not "
            "it; use table not yet read."
        ),
        "VC-SW": (
            "encode: the Springwater Village Center sub-district, which GRC "
            "3.0100 names beside the Townhouse Residential (THR-SW) land we "
            "do hold; a base sub-district we do not hold, use table not yet "
            "read."
        ),
        "ME-PV": (
            "not-listed: the Mixed Employment sub-district of Pleasant "
            "Valley, GRC 4.1400, 'primarily intended to provide a range of "
            "employment'."
        ),
        "CNPD": (
            "overlay: the Civic Neighborhood Plan District, GRC 4.1200, named "
            "in 3.0100 as the extent of the Civic Neighborhood Design "
            "District laid over its base zones."
        ),
        "DPD": (
            "overlay: the Downtown Plan District, GRC 4.1100, the extent of "
            "the Downtown Design District."
        ),
        "SUR": (
            "not-a-zone: a use-table legend cell in GRC 4.1500, printed in "
            "the allowed-use column beside 'P'."
        ),
        "L/SUR": "not-a-zone: the same legend cell in GRC 4.1400's use table.",
        # 2026-10-28, surfaced when Gresham was cut into readable sections
        # (FOLLOWUPS 73, batch 5): one sentence to a line, so a parenthesis
        # wrapped away from the words it abbreviates now sits beside them.
        "FAR": "not-a-zone: floor area ratio, a measure (4.1130, 'floor area ratio (FAR)').",
        "FHBM": (
            "not-a-zone: the Flood Hazard Boundary Map, a federal map (3.0103, "
            "'Zone A on the Flood Hazard Boundary Map (FHBM)')."
        ),
        "GRC": (
            "not-a-zone: the Gresham Revised Code, the city's general code "
            "(4.1220 note 2, 'see Gresham Revised Code (GRC) 9.63.090')."
        ),
        "OCI": (
            "not-a-zone: Orient Commercial-Industrial, a designation of "
            "Multnomah County's West of Sandy River Rural Area Plan that "
            "4.1520 note 20 names for legally existing parcels; it is the "
            "county plan's, not a Gresham zoning district."
        ),
        "PD": (
            "not-a-zone: a Planned Development, a type of land division "
            "(3.0103, 'Planned Development (PD). A type of residential land "
            "division')."
        ),
        "S2": "not-a-zone: a standard number, 4.1152(A)(1)(S2), not a district.",
        "S4": "not-a-zone: a standard number, 7.0512(A)(5)(S2)-(S4), not a district.",
        "S5": "not-a-zone: a standard number, 7.0512(A)(5)(S2)-(S5), not a district.",
        "S9": "not-a-zone: a standard number, 7.0512(A)(1)(S9), not a district.",
        "USGS": (
            "not-a-zone: the United States Geological Survey, named in the "
            "3.0120 definition of Hydrologic Unit Codes."
        ),
        # 2026-11-28, surfaced when Article 5 was stored (FOLLOWUPS 222).
        # Both are overlay districts read off the city's own GIS layers in
        # quadfit's overlays.yaml (gresham_butte_scenic, gresham_open_space).
        "GBSV": (
            "overlay: the Gresham Butte Scenic View Overlay District, GDC "
            "5.0600; 5.0604(A) prohibits quadplexes and townhouses in it, "
            "carved and flagged as gresham_butte_scenic."
        ),
        "OS": (
            "overlay: the Open Space Overlay District, GDC 5.0500; 5.0520(A) "
            "permits no market-rate dwelling in it, carved and flagged as "
            "gresham_open_space."
        ),
    },
    "or/multnomah/portland": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "FAA": (
            "not-a-zone: the Federal Aviation Administration, whose airspace "
            "rules the Aircraft Landing overlay supplements (33.400.025, "
            "33.400.025.txt#L2)."
        ),
        "ROW": (
            "not-a-zone: right-of-way, in an environmental review criterion "
            "(33.440.350.txt#L39)."
        ),
        # 2026-11-28 (pdx-flood-left): PCC 24.50 stored whole.
        "FIA": (
            "not-a-zone: the Federal Insurance Administration, defined at "
            "PCC 24.50.030 N (24.50.txt#L57), whose flood study maps the "
            "special flood hazard area."
        ),
        "PICM": (
            "not-a-zone: Pre-Implementation Compliance Measures, PCC "
            "24.50.030 II (24.50.txt#L99); its riparian buffer zone lies "
            "within the special flood hazard area, which the screen already "
            "flags."
        ),
        "IC": (
            "not-a-zone: the Institutional Campus comprehensive plan "
            "designation named at PZC 33.150.010; the campus institutional "
            "zones that implement it are already in the corpus."
        ),
        # Two tokens surfaced 2026-11-04 when FOLLOWUPS 109 part 2 batch B
        # declared the last plan district chapters.
        "FAR": "not-a-zone: floor area ratio, a measure (33.562.txt#L195, 'an FAR of 1:1').",
        "NORTH": "not-a-zone: a map's north arrow, 33.515.txt#L1555 ('A NORTH').",
        # Surfaced 2026-11-28 when FOLLOWUPS 222 (flats/pdx-overlay-chapters)
        # declared the Cascade Station chapter.
        "CS/PIC": (
            "not-a-zone: the abbreviated name of the Cascade Station/Portland "
            "International Center plan district (33.508.txt#L47), a plan "
            "district, not a base zone."
        ),
    },
    "or/washington/_unincorporated": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "ESEE": (
            "not-a-zone: the Goal 5 economic, social, environmental and energy "
            "analysis that 373-4 names for the Historic and Cultural Resource "
            "Overlay (373-4.txt#L8, L12)."
        ),
        "RTP": (
            "not-a-zone: Metro's Regional Transportation Plan, cited by the "
            "Convenient Access to Transit Overlay District (380-1.txt#L3)."
        ),
        # Twelve tokens surfaced 2026-10-31 when FOLLOWUPS 73 batch 8 cut the
        # CDC into section files (the whole-chapter print ran them into longer
        # lines). Provisional, none is a district; for the coordinator to
        # confirm.
        "ASC": "not-a-zone: the abbreviation of 'Area of Special Concern' (390/390-11.txt#L64), the plan area, not a district.",
        "CABO": "not-a-zone: the Council of American Building Officials code named in 375/375-10.txt#L359.",
        "DUPLEX": "not-a-zone: a column head of the Middle Housing table, 375/375-10.txt#L267, and a definition word, 501/501-2.txt#L74.",
        "EXCEPT": "not-a-zone: a capitalised table word, 501/501-2.txt#L86.",
        "FAR": "not-a-zone: floor area ratio, 375/375-10.txt#L389.",
        "HOA": "not-a-zone: home owners association, 390/390-19.txt#L19.",
        "HOUSING": "not-a-zone: a table heading word, 375/375-10.txt#L363.",
        "MEASURE": "not-a-zone: a parking table column head, 413/413-6.txt#L10.",
        # 2026-11-09 (FOLLOWUPS 105 round 4): CDC 409 fetched.
        "PAVEMENT": "not-a-zone: a column head of the private street standards table (MIN. PAVEMENT WIDTH), cdc.409.private-streets.txt#L80.",
        "MIDDLE": "not-a-zone: a table heading word (Middle Housing), 375/375-10.txt#L362.",
        "ORS 527": "not-a-zone: the Forest Practices Act, named in 342/342-1.txt#L9.",
        "SDC": "not-a-zone: system development charge, 501/501-10.txt#L117.",
        "TDT": "not-a-zone: Transportation Development Tax, 501/501-2.txt#L11.",
        # 2026-11-05 side-yard chapters fetched (FOLLOWUPS 146): CDC 411-5's
        # matrix surfaced combined zoning labels and a category heading.
        "R-9/R-15": (
            "not-a-zone: a combined matrix label in CDC 411-5, not a single "
            "zoning designation (cdc.411.screening-buffering.txt#L69, L88, L108)."
        ),
        "NC/OC": (
            "not-a-zone: a combined matrix label in CDC 411-5, not a single "
            "zoning designation (cdc.411.screening-buffering.txt#L73, L114)."
        ),
        "CBD/GC": (
            "not-a-zone: a combined matrix label in CDC 411-5, not a single "
            "zoning designation (cdc.411.screening-buffering.txt#L76, L118)."
        ),
        "OTHER1": (
            "not-a-zone: a category heading in the CDC 411-5 screening and "
            "buffering matrix, not a zoning designation "
            "(cdc.411.screening-buffering.txt#L85)."
        ),
        # All 42 districts on the county's zoning layer are encoded as zone
        # blocks (2026-09-29, draft); what the harvest still prints is below.
        "ASC 2": (
            "overlay: Area of Special Concern 2 (the Kaiser Road corridor) "
            "of the North Bethany Subarea Plan, named by CDC 390 for the "
            "yards along Kaiser Road; a community-plan area, not a district."
        ),
        # Aloha - Reedville - Cooper Mountain, Cedar Hills - Cedar Mill and
        # Sunset West, stored 2026-10-31 for the chunk 6 re-read (FOLLOWUPS
        # 135).
        "CDC": (
            "not-a-zone: the plans' short name for the Community Development "
            "Code itself, 'The CDC contains specific procedures and "
            "development standards' (aloha-reedville-cooper-mountain#L340)."
        ),
        "PR": (
            "not-a-zone: the former Planned Residential (PR) District under "
            "which existing developments were approved, named only to keep "
            "those approvals conforming (aloha-reedville-cooper-mountain"
            "#L713-L718); no lot is in it on the county's zoning layer."
        ),
        # East Hillsboro, stored 2026-10-31 by design districts chunk 8
        # (FOLLOWUPS 109), prints the same chapter head a second time.
        "SUBAREAS": (
            "not-a-zone: the chapter head over each plan's subarea design "
            "elements (aloha-reedville-cooper-mountain#L731, "
            "east-hillsboro#L784)."
        ),
        # The Bethany Community Plan's map pages, stored 2026-10-30 for
        # ASC 1 (FOLLOWUPS 130), print their street and city labels one
        # word a line, split where the label bends (bethany#L1454-L1459,
        # L1546-L1556): "NW KAISER RD", "NW THOMPSON RD", "NW MILLER RD".
        "BEAVERTON": (
            "not-a-zone: the City of Beaverton's name on a Bethany Community "
            "Plan map (bethany#L1502, L1603)."
        ),
        "ILLER": (
            "not-a-zone: the end of the map label NW MILLER RD, split over "
            "two lines (bethany#L1552-L1555)."
        ),
        "ISER": (
            "not-a-zone: the end of the map label NW KAISER RD, split over "
            "two lines (bethany#L1456-L1459)."
        ),
        "KA": (
            "not-a-zone: the start of the map label NW KAISER RD, split over "
            "two lines (bethany#L1456-L1459)."
        ),
        "NW": (
            "not-a-zone: the compass prefix of street names on the Bethany "
            "Community Plan maps (NW Kaiser Rd, bethany#L1456)."
        ),
        "PSON": (
            "not-a-zone: the end of the map label NW THOMPSON RD, split over "
            "two lines (bethany#L1548-L1551)."
        ),
        "RD": (
            "not-a-zone: 'road', the last word of the map's street labels "
            "(NW KAISER RD, bethany#L1456-L1459)."
        ),
        "THOM": (
            "not-a-zone: the start of the map label NW THOMPSON RD, split "
            "over two lines (bethany#L1548-L1551)."
        ),
        # The North Bethany text's September 2026 edition (FOLLOWUPS 133)
        # prints Table 2's column heads and an agency one a line.
        "CWS": (
            "not-a-zone: Clean Water Services, the sewer and stormwater "
            "provider (north-bethany#L177)."
        ),
        "HEIGHT/": (
            "not-a-zone: a column head, 'HEIGHT/ SPREAD (FEET)', of the North "
            "Bethany Street Tree Guide (north-bethany#L3977-L3981)."
        ),
        "SPREAD": (
            "not-a-zone: a column head, 'HEIGHT/ SPREAD (FEET)', of the North "
            "Bethany Street Tree Guide (north-bethany#L3977-L3981)."
        ),
        # P17 and P18 left this list 2026-10-30: the September 2026 North
        # Bethany text (FOLLOWUPS 133) prints them mid-line, and the reader
        # now sees P3 where that sentence ends.
        "P3": (
            "not-a-zone: a street label, 'intersects with Primary Street "
            "(P3)', the North Bethany plan's numbered streets "
            "(north-bethany#L3359-L3363)."
        ),
        "RPZ": (
            "not-a-zone: the runway protection zone of an airport, defined "
            "at CDC 106-10.19 among the airport terms."
        ),
        "THPRD": (
            "not-a-zone: the Tualatin Hills Park & Recreation District, a "
            "service provider named in CDC 390 and 501."
        ),
        "TVWD": (
            "not-a-zone: the Tualatin Valley Water District, a service "
            "provider named in CDC 501-8."
        ),
    },
    "or/washington/hillsboro": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "CDC": (
            "not-a-zone: the Community Development Code itself, in the TPR "
            "analysis list of 12.70.230 (12.70.230.txt#L8)."
        ),
        "OS": (
            "not-a-zone: the Open Space comprehensive plan designation of the "
            "WHVS plan district; 'All base zones are considered implementing "
            "zones for the OS designation' (12.68.020.txt#L13-L14)."
        ),
        "RSIA": (
            "not-a-zone: Metro's Title 4 Regionally Significant Industrial "
            "Area, cited in 12.25.750 (12.25.750.txt#L3)."
        ),
        # Every zone the Community Development Code prints a Housing Types
        # Permitted table for is encoded (2026-09-29, draft, a cloud
        # session), and the map's ANX, CO, SID I-P and SC-BP are zone
        # rulings in the layer. What the harvest still prints is below:
        # four overlays, two plan-district and zone-family names, and
        # abbreviations.
        "CRO": (
            "overlay: the Cultural Resource Overlay zone, CDC 12.27 "
            "(12.27.overlay-zones L1384); cultural resources, overlay work."
        ),
        "FAR": (
            "not-a-zone: floor area ratio, the development intensity "
            "standard 12.24 applies with du/na in the UC zones."
        ),
        "GFA": (
            "not-a-zone: gross floor area, defined in 12.01.500 and used "
            "for the I-P support commercial cluster cap (12.25)."
        ),
        "RFO": (
            "overlay: the Regulatory Floodplain Overlay zone, CDC 12.27 "
            "(12.27.overlay-zones L127); floodplain, overlay work."
        ),
        "ROW": (
            "not-a-zone: right-of-way, in the facade-window table of the "
            "North Hillsboro Industrial plan district (12.66)."
        ),
        "SID": (
            "overlay: the Special Industrial District, 12.27.610, 'an "
            "overlay zone supplementing the provisions of the underlying "
            "I-P Industrial Park zone'. I-P is encoded and refuses; the "
            "map's 'SID I-P' is ruled an alias of it in the layer."
        ),
        "SNRO": (
            "overlay: the Significant Natural Resources Overlay zone, CDC "
            "12.27 (12.27.overlay-zones L758); overlay work."
        ),
        "TIA": (
            "not-a-zone: Traffic Impact Analysis, a study the South "
            "Hillsboro and Witch Hazel Village South plan districts ask for."
        ),
        "UC": (
            "not-a-zone: the Urban Center family of zones (UC-RM, UC-MU, "
            "UC-AC, UC-NC, UC-OR, UC-RP), each encoded under its own code; "
            "12.64 AmberGlen names the family, not a district."
        ),
        "WHVS": (
            "not-a-zone: the Witch Hazel Village South plan district, CDC "
            "12.68, which modifies the zones under it; a plan district, not "
            "a zone on the map."
        ),
        "ZC": (
            "not-a-zone: a Zone Change application, 12.80 (12.80.applications "
            "L2541), a procedure."
        ),
        # 2026-10-28, surfaced when the CDC was cut into readable sections.
        "A.3": "not-a-zone: a subsection reference in 12.27.235 ('Subsections B-G and A.3').",
        "CMU": "not-a-zone: concrete masonry unit, a building material (12.40.194, '(CMU) construction').",
        "HCT": "not-a-zone: High Capacity Transit, a station type (12.64.120).",
        "LRT": "not-a-zone: Light Rail Transit, a station type (12.64.120).",
        "MU": (
            "not-a-zone: the Comprehensive Plan's Mixed-Use designation, named "
            "in the plan-amendment criteria (12.80.162); zones are mapped "
            "under it."
        ),
        "PUE": "not-a-zone: a Public Utility Easement (12.50.130), not a district.",
        "RL": (
            "not-a-zone: the Comprehensive Plan's Low Density Residential "
            "designation; 12.68.020 lists the zones under it (R-10, R-8.5, "
            "R-7, R-6)."
        ),
        "SNR": "overlay: a Significant Natural Resource area, governed by 12.27.230.",
        "SNRP": "not-a-zone: a Significant Natural Resources Permit (12.01.500), an approval.",
    },
    "or/washington/beaverton": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "VT": (
            "not-a-zone: Visible Transmittance, a glazing value "
            "(70.20.10.txt#L380)."
        ),
        # Every district Chapter 20 and Chapter 70 print standards for is
        # encoded (2026-09-29, draft, a cloud session), and the map's WAcnty
        # and ROW are zone rulings in the layer. What the harvest still
        # prints is the encodeplus export breaking a column head across two
        # lines ("C-" over "WS"), four landscape buffer types, and a park
        # district.
        "C-": (
            "not-a-zone: the first half of the C-WS column head of Table "
            "20.20.20.A (20.20.multiple-use L491-L493), broken across two "
            "lines; C-WS is encoded."
        ),
        "CM-": (
            "not-a-zone: the first half of the CM-CS, CM-HDR and CM-MR column "
            "heads of the 20.22 tables (20.22.cooper-mountain L44-L48); each "
            "is encoded."
        ),
        "HDR": (
            "not-a-zone: the second half of SC-HDR and TC-HDR, broken from "
            "the prefix in the 20.20.16 heading (20.20.multiple-use L466) and "
            "in the column heads of Table 20.20.20.A (L497); both are encoded."
        ),
        "MU": (
            "not-a-zone: the second half of the TC-MU and SC-MU column heads "
            "of Table 20.20.20.A (20.20.multiple-use L495, L499); both are "
            "encoded."
        ),
        "RM": (
            "not-a-zone: the second half of the CM-RM column head of Table "
            "20.22.20.A (20.22.cooper-mountain L331); CM-RM is encoded."
        ),
        "SC-": (
            "not-a-zone: the first half of the SC-MU and SC-HDR column heads "
            "of Table 20.20.20.A (20.20.multiple-use L498-L501); both are "
            "encoded."
        ),
        "TC-": (
            "not-a-zone: the first half of the TC-MU and TC-HDR column heads "
            "of Table 20.20.20.A (20.20.multiple-use L494-L497); both are "
            "encoded."
        ),
        "WS": (
            "not-a-zone: the second half of the OI-WS and C-WS column heads "
            "of Table 20.20.20.A (20.20.multiple-use L491, L493); both are "
            "encoded."
        ),
        "FB-5": (
            "not-a-zone: a landscape buffer type (full buffer, 5 feet) of "
            "Table 60.05.25.13.D, Landscape Buffers (60.05 L1323, L1445)."
        ),
        "FB-10": (
            "not-a-zone: a landscape buffer type (full buffer, 10 feet) of "
            "Table 60.05.25.13.D (60.05 L1466)."
        ),
        "FBN-10": (
            "not-a-zone: a landscape buffer type (full screen with noise "
            "attenuation, 60.05.25.13.E.3 at 60.05 L1275) of Table "
            "60.05.25.13.D (60.05 L1467)."
        ),
        "FBN-20": (
            "not-a-zone: a landscape buffer type (full screen with noise "
            "attenuation) of Table 60.05.25.13.D (60.05 L1493)."
        ),
        "THPRD": (
            "not-a-zone: the Tualatin Hills Park & Recreation District, a "
            "service provider named in 60.50 (60.50.special-uses L290)."
        ),
    },
    "or/washington/sherwood": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "ESEE": (
            "not-a-zone: the economic, social, environmental and energy impacts "
            "16.166.040(B) asks of a landmark designation (16.166.040.txt#L11)."
        ),
        "CLOMR": (
            "not-a-zone: FEMA's Conditional Letter of Map Revision, defined in "
            "16.10.020 (16.10.020.txt#L60)."
        ),
        # Every district the city's map prints and the code sets standards
        # for is encoded (2026-09-29, draft, a cloud session); the map's
        # Old Town, OS, UGA and unannexed codes are zone rulings in the
        # layer. What the harvest still prints is the overlay's own
        # abbreviation, a use-table heading and a plan area.
        "OT": (
            "overlay: the Old Town (OT) Overlay District of Chapter 16.162 "
            "(16.162.old-town L1, L17), over RC, HDR and MDRL. The map "
            "prints it as \"Old Town\" with no base zone, and the layer "
            "rules that code unencodable."
        ),
        "CIVIC": (
            "not-a-zone: a use-category heading of the industrial and "
            "institutional use tables (16.31.industrial L65, "
            "16.36.institutional-public L30)."
        ),
        "TEA": (
            "not-a-zone: the Tonquin Employment Area, a plan area named in "
            "note 1 of the industrial use table for the EI zone's special "
            "criteria (16.31.industrial L247-L248); EI is encoded."
        ),
    },
    "or/washington/durham": {
        # All eight districts of Chapter 2 are zone blocks (2026-09-29,
        # draft, a cloud session): SDR admits the pod, the other seven are
        # refusals. The one designation left is a utility.
        "CWS": (
            "not-a-zone: Clean Water Services, the sewer and surface-water "
            "district whose standards 3.8 requires connection to "
            "(ddc.3.site-design L476)."
        ),
    },
    "or/washington/king-city": {
        # 2026-10-24: surfaced when KCC was cut into readable sections, which
        # joined the wrapped sentence that defines it.
        "LWI": (
            "not-a-zone: the Local Wetlands Inventory, the wetland map "
            "16.114.080 protects ('the City's adopted Local Wetlands Inventory "
            "(LWI)', 16.114.080 L8)."
        ),
        # 2026-10-24: in readable sections a parenthesis is read with the
        # sentence before it, which is how the printed paragraph had it.
        "CWS": (
            "not-a-zone: Clean Water Services, whose requirements 16.114.080 "
            "supplements."
        ),
        "HCA": (
            "overlay: a Habitat Conservation Area, which note 33 of the "
            "16.114.120 street table lets a narrow street or alley serve."
        ),
        "UBC": (
            "not-a-zone: the Uniform Building Code, named in the LC "
            "multi-family setback (16.104.040)."
        ),
    },
    "or/washington/cornelius": {
        # 2026-12-06 (rel17 suite fix), surfaced by the code-library cuts and by
        # the reader's next-sentence rule, which gives back the paragraph a cut
        # split.
        "TDR": (
            "not-a-zone: transfer of development rights, applied for as a "
            "conditional use permit (18.95.060.txt#L12)."
        ),
        # 2026-10-01, a worktree draft. Every live district with a use list
        # is a zone block (R-7, R-10, MHP, A-2, C-2, LI, M-1, CMU, CC, CR,
        # GMU, NRO). What the harvest still prints is four repealed chapters
        # eCode360 keeps as titles, the flood overlay, a buffer and a
        # procedure.
        "C-1": (
            "not-a-zone: Chapter 18.40, General Commercial, '(Repealed by Ord. "
            "841)' (cmc.18.40.c-1 L13-L15). 18.05.030 still lists it "
            "(cmc.18.05.general L62); neither map carries it."
        ),
        "CE": (
            "not-a-zone: Chapter 18.50, Core Commercial-Employment, '(Repealed "
            "by Ord. 2019-10)' (cmc.18.50.ce L13-L15)."
        ),
        "MSC": (
            "not-a-zone: Chapter 18.80, Main Street Civic, '(Repealed by Ord. "
            "2019-10)' (cmc.18.80.msc L13-L15)."
        ),
        "FP": (
            "overlay: Chapter 18.90, the Floodplain District, 'this "
            "floodplain (FP) overlay zone' (cmc.18.90.fp L130): flood "
            "construction standards with no use list of its own; on neither "
            "map."
        ),
        "RBZ": (
            "not-a-zone: the riparian buffer zone, a tree-removal area inside "
            "the flood chapter (cmc.18.90.fp L778)."
        ),
        # TDR (transfer of development rights, not a zone) left the ledger
        # when Cornelius was cut into sections (2026-10-24): its parenthesis
        # and "residential zones" are now two sentences on two lines.
    },
    "or/washington/tigard": {
        # All thirteen zones Metro's map prints for Tigard are zone blocks
        # (2026-10-01, draft, a cloud session): nine admit the pod, four are
        # refusals. What the harvest still prints is a measurement and a
        # county district.
        "FAR": (
            "not-a-zone: floor area ratio, a measurement defined in 18.30 "
            "(tdc.18.30.definitions L1131) and computed in 18.40 "
            "(tdc.18.40.measurements L274)."
        ),
        "INST": (
            "not-a-zone: Washington County's Institutional district, named "
            "in the annexation conversion table, which maps it to the "
            "equivalent of the adjacent county zone "
            "(tdc.18.720.annexations L66). Not a Tigard zone."
        ),
        "ADT": (
            "not-a-zone: average daily traffic, the count Table 18.910.1's "
            "right-of-way ranges are decided by "
            "(tdc.18.910.improvement-standards L177)."
        ),
    },
    "or/washington/forest-grove": {
        # 2026-12-09 (forest-grove-encode), from the second-hand
        # parkingreform.org copy. The twelve zones the city's layer carries
        # and 17.3.110 lists are zone blocks; what the harvest still prints is
        # below. Older district names (CN, TC, RML, RMH) survive in chapters
        # outside Article 3; none is on the city's zoning layer.
        "AE": (
            "not-a-zone: a FEMA flood zone, 'Zones A1-30, AH and AE' "
            "(17.8.335.txt#L28)."
        ),
        "CN": (
            "not-a-zone: an older commercial name the sign rules still print "
            "(17.8.820.txt#L19, 17.8.825.txt#L4); 17.3.110 lists no CN and the "
            "city's zoning layer carries none."
        ),
        "CWS": (
            "not-a-zone: Clean Water Services, the sewer and surface water "
            "agency (17.8.205.txt#L4)."
        ),
        "EIFS": (
            "not-a-zone: synthetic stucco cladding (17.8.710.txt#L93)."
        ),
        "MUPD": (
            "not-a-zone: a Mixed Use Planned Development, the approval NMU "
            "requires (17.3.330.txt#L41)."
        ),
        "NMU": (
            "conditional: Neighborhood Mixed Use. Quadplexes are 'P' "
            "(17.3.320.txt#L39), but new development 'requires approval of a "
            "Mixed Use Planned Development (MUPD)' and the standards 'are "
            "established through the MUPD process' (17.3.330.txt#L41-L42). "
            "Held unencodable (YELLOW) in the layer's zone_rulings."
        ),
        "PD": (
            "not-a-zone: Planned Developments, a procedure in Article 4 "
            "(17.4.000.txt#L12)."
        ),
        "R-10": (
            "aliased: the city's zoning layer gives R-10 to 48 polygons; "
            "Ord. 2022-01 folded the district into R-7, 'Property previously "
            "zoned R-10 is subject to the R-7 standards' (ord.2022-01.txt#L891). "
            "The layer's zone_rulings alias it to R-7."
        ),
        "AKS": (
            "not-a-zone: AKS Engineering & Forestry, the applicant's consultant "
            "in Ord. 2022-05's record (ord.2022-05.txt#L404)."
        ),
        "CIVIC": (
            "not-a-zone: the 'CIVIC / INSTITUTIONAL' use-category heading of "
            "Ord. 2022-01's use tables (ord.2022-01.txt#L564, L1364)."
        ),
        "RMLRM": (
            "not-a-zone: Ord. 2022-01's redline renaming RML to RM, struck and "
            "inserted text run together (ord.2022-01.txt#L407, L486); the "
            "district is RM, a zone block."
        ),
        "TVID": (
            "not-a-zone: the Tualatin Valley Irrigation District, which "
            "commented on Ord. 2022-05 (ord.2022-05.txt#L1329)."
        ),
        "XX": (
            "not-a-zone: hatching on a scanned plat in Ord. 2022-05's record "
            "(ord.2022-05.txt#L2438)."
        ),
        "RBZ": (
            "overlay: the Riparian Buffer Zone of the floodplain rules, Ord. "
            "2025-02 (ord.2025-02.txt#L498, L1745)."
        ),
        "RMH": (
            "not-a-zone: Residential Multi-family High, an older name the "
            "natural resource and landscaping rules still print "
            "(17.5.035.txt#L26, 17.8.205.txt#L8); 17.3.110 lists RM and RH and "
            "the city's zoning layer carries no RMH."
        ),
        "RML": (
            "not-a-zone: Residential Multi-family Low, the same older name "
            "(17.8.205.txt#L8); not on the city's zoning layer."
        ),
        "SFR": (
            "not-a-zone: a table title's shorthand, 'For All Zones Other Than "
            "SFR' (17.5.035.txt#L75, L86)."
        ),
        "TC": (
            "not-a-zone: the Town Center name the sign rules still print "
            "(17.8.820.txt#L19); the zones are TCC and TCT, both refusals."
        ),
    },
    "or/clackamas/west-linn": {
        # tsp.access-spacing (the 2016 TSP's access tables, stored 2026-11-13
        # for the driveway spacing check, FOLLOWUPS 178) prints STA.
        "STA": (
            "not-a-zone: Special Transportation Area, an ODOT highway access "
            "designation the TSP describes for OR 43 (tsp.access-spacing.txt "
            "L18-L37), not a base zone."
        ),
    },
    "or": {
        # 2026-11-06, FOLLOWUPS 87: OAR 660-023-0200 stored at the state root.
        "PL 89-665": (
            "not-a-zone: Public Law 89-665, the National Historic Preservation "
            "Act of 1966, cited in the rule's definition of a National Register "
            "Resource (oar.660-023-0200.txt#L26)."
        ),
        # 2026-11-30, cws-buffers: Clean Water Services' D&C Standards stored
        # at the state root (a county service district, as TVF&R's guide).
        "IGA": (
            "not-a-zone: Inter-Governmental Agreement, the District/City "
            "agreement under which a city runs CWS's program "
            "(cws.dc-standards.ch1.txt#L174)."
        ),
    },
}

#: Designations found by hand while ruling the rows above, which the ledger
#: cannot surface on its own. Kept because a reading that is not written down
#: is a reading that will be done again.
BY_HAND: dict[str, dict[str, str]] = {
    "or/clackamas/oregon-city": {
        # C is gone from here on 2026-09-08, encoded. It was the entry that
        # justified this whole dict existing: one capital letter, which no
        # harvest can ever see because a lone capital is noise everywhere else
        # in the corpus, so the only way it was ever going to be found was by
        # somebody reading the chapter list. It was, and now it is 74 lots
        # with rules on them.
        #
        # NC and HC stay, and they are not stale. Both are `prohibited`, which
        # owes nobody any work, and both are now ALSO encoded -- as
        # `quadplex_allowed: false`, quoting the same sentences these two
        # rulings quote. The ruling and the rule agree, which is the state
        # this file wants; if they ever stop agreeing, that is worth knowing
        # and deleting the ruling would hide it.
        "NC": (
            "prohibited: OCMC 17.24.020.A lets neighbourhood commercial take "
            "'any use permitted in the mixed-use corridor', which would carry "
            "quadplexes in -- but the prohibited list strikes 'Residential "
            "use that exceeds fifty percent of the total square footage of "
            "the development', and a residential pod is all of it."
        ),
        "HC": (
            "prohibited: OCMC 17.26.035 prohibits 'B. Triplexes and "
            "quadplexes' and 'C. Multi-family residential' outright in the "
            "historic commercial district."
        ),
    },
    "or/clackamas/gladstone": {
        # Seven chapters fetched 2026-09-20 because the September county map
        # carried their districts onto 415 lots, and the harvest sees none of
        # the seven: Gladstone writes "In an MR zoning district" and never
        # parenthesises or tabulates a designation. Two of the seven are zone
        # blocks now -- OP and OS, refusals -- and the five below are what the
        # layer's `zone_rulings` hold as `to_read`, with the verdict this
        # ledger uses for each.
        "MR": (
            "encode: GMC 17.14.020(1) allows middle housing outright and "
            "17.14.050 is a dimensional table with a Quadplex row (5,000 sq "
            "ft) and a Townhouse project row (1,200 sq ft average per lot), "
            "20 ft front setback, 35 ft height -- the same shape as R5 and "
            "R7.2. 80 lots."
        ),
        "C-2": (
            "encode: GMC 17.18.020 allows outright '(11) Attached "
            "residential dwellings (duplex, triplex, quadplex)' and '(12) "
            "Townhouses'; 17.18.060 gives residential uses a 5 ft maximum "
            "front setback and 15 ft rear, and sends attached dwellings to "
            "R-5's minimum lot area. 147 lots on Portland Avenue."
        ),
        "C-1": (
            "conditional: GMC 17.16.040(6), 'Dwellings subject to GMC "
            "Sections 17.10.050(1) through (4)', is the only market-rate "
            "housing row in the chapter and it is on the conditional list. "
            "One lot."
        ),
        "C-3": (
            "conditional: GMC 17.20.040(3), 'Dwellings, subject to GMC "
            "Sections 17.14.050(1) through (5)', on the conditional list; "
            "the outright list's housing rows are conversion, 60 percent AMI "
            "and moderate-income mixed use. 125 lots."
        ),
        "LI": (
            "conditional: GMC 17.24.040(2), the same 'Dwellings, subject to "
            "GMC Section 17.14.050(1) through (5)' clause as C-3, on the "
            "conditional list; outright the chapter allows only a caretaker's "
            "dwelling. 27 lots."
        ),
    },
    "or/clackamas/west-linn": {
        # Chapter 59 fetched 2026-09-20 because the city's zoning layer
        # carried MU onto 25 lots; the chapter's heading is "WILLAMETTE
        # NEIGHBORHOOD MIXED USE TRANSITIONAL ZONE" with no designation
        # anywhere in it, so the harvest cannot see it. The same pass fetched
        # Chapters 18, 19, 21, 22 and 23 and wrote NC, GC, OBC, CI and GI as
        # refusals; those five are zone blocks and need no entry.
        "MU": (
            "encode: CDC 59.030 permits outright '1. Single-family attached "
            "or detached dwelling; c. Quadplex residential units' and '4. "
            "Townhouse', and 59.070 is a dimensional table in R-2.1's shape "
            "(4,500 sf minimum and 10,000 sf maximum lot, 12 ft front with a "
            "20 ft maximum, 7.5 ft side, 35 ft or 2 storeys, 6,000 sf "
            "maximum building). 25 lots; held as `to_read` in the layer's "
            "zone_rulings until encoded."
        ),
    },
    "or/washington/_unincorporated": {
        # CDC 375-2 names nine Transit Oriented districts; the county's
        # zoning layer carries eight. The ninth has no lot, so it is ruled
        # here rather than encoded, as Clackamas RR was.
        "TO:R80-120": (
            "not-listed: CDC 375 Table A has no row for four units on one lot "
            "in TO:R80-120 -- 106-124 grants Middle Housing only in TO:R9-12, "
            "TO:R12-18 and TO:R18-24, and the apartment rows are 106-143 "
            "multi-dwelling structures of five or more; 375-5.2 prohibits "
            "what is not listed. The TO:R24-40 zone block is the same reading."
        ),
    },
}

_VERDICT = re.compile(r"^([a-z-]+): (.+)$", re.S)


def _declared() -> dict[str, set[str]]:
    return {
        layer: {row.token for row in rows}
        for layer, rows in by_layer(unheld()).items()
    }


def test_every_declared_designation_is_ruled() -> None:
    """The property the whole exercise exists for: nothing goes unanswered."""
    unruled: list[str] = []
    for layer, tokens in _declared().items():
        for token in sorted(tokens):
            if token not in RULINGS.get(layer, {}):
                unruled.append(f"{layer}/{token}")
    assert not unruled, (
        "designations the corpus prints that nobody has ruled on: "
        + ", ".join(unruled)
    )


def test_no_ruling_outlives_its_designation() -> None:
    """A decision whose question is gone is the staleness, not the record."""
    declared = _declared()
    orphaned: list[str] = []
    for layer, rulings in RULINGS.items():
        found = declared.get(layer, set())
        for token in sorted(rulings):
            if token not in found:
                orphaned.append(f"{layer}/{token}")
    assert not orphaned, (
        "rulings for designations the ledger no longer reports -- either the "
        "zone was encoded (delete the ruling) or the reader went blind (fix "
        "it): " + ", ".join(orphaned)
    )


def test_every_ruling_opens_with_a_known_verdict() -> None:
    for layer, rulings in list(RULINGS.items()) + list(BY_HAND.items()):
        for token, ruling in rulings.items():
            match = _VERDICT.match(ruling)
            assert match, f"{layer}/{token}: no '<verdict>: ' opening"
            assert match.group(1) in VERDICTS, (
                f"{layer}/{token}: unknown verdict {match.group(1)!r}"
            )


def test_every_ruling_argues_from_the_page() -> None:
    """A refusal that cites nothing is the shape that goes stale unnoticed."""
    thin: list[str] = []
    for layer, rulings in list(RULINGS.items()) + list(BY_HAND.items()):
        for token, ruling in rulings.items():
            match = _VERDICT.match(ruling)
            assert match, f"{layer}/{token}: no '<verdict>: ' opening"
            verdict, reason = match.groups()
            if verdict not in MUST_CITE:
                continue
            if len(reason) < 40 or not re.search(r"\d", reason):
                thin.append(f"{layer}/{token}")
    assert not thin, (
        "rulings that claim what a code says without pointing at where it "
        "says it: " + ", ".join(thin)
    )


def test_the_districts_still_owed_are_the_ones_we_think() -> None:
    """The queue this audit produced, pinned so it cannot quietly change.

    Ten districts to encode, five to fetch and one unreadable table (ten of
    its columns), as of 2026-09-08. Encoding one is what makes this number
    fall; discovering one is what makes it rise, and either is worth a look at
    why.

    Fourteen earlier the same day. The four that went are PMD, MR-1, MR-2 and
    VA in unincorporated Clackamas, encoded off the top of the rebuilt
    two-county coverage ledger along with R-2.5, which was a prohibition
    rather than an encode and so was never in this count. That is the first
    time this number has fallen because the queue was worked rather than
    because the reader changed.

    Five now, later the same evening, and the second fall is Oregon City's
    whole commercial side: MUC-1, MUC-2, MUD and C encoded, and WFD re-ruled
    `aliased` because the zone IS encoded and the ledger will go on printing
    the ordinance's spelling of it forever. Two more districts were encoded in
    the same pass and never appeared in this count at all -- MUE and I are
    refusals reasoned from OCMC 17.06.010.A, which the ledger cannot ask about
    because it only knows what a jurisdiction PRINTS as a designation, not
    what it declines to permit.

    And then it rose, the same evening, from five to sixteen, which is what
    the paragraph above says is worth a look at why. Two things moved at once.
    ZDO Section 510 was fetched and declared eleven urban commercial and
    mixed-use districts; three were encoded that day -- NC and C-2 read X on
    the Quadplexes row and OA reads L[15] -- and the other eight are owed. And
    HDR, SHD and RCHDR stopped being `fetch` and became `encode`, because ZDO
    1005, the document all three rulings named as missing, arrived with
    Section 510.

    That second half is a finding rather than bookkeeping. A ruling whose
    argument is that a document is ABSENT goes silently wrong the day the
    document lands, and nothing in this file or any other was watching for it.
    Six of the eight new entries wait on RCHDR and HDR, so the queue is
    shorter than sixteen in practice: encode two residential districts and six
    commercial ones follow.

    Eighteen on 2026-09-20, and the two that arrived are Milwaukie's GMU and
    DMU, re-ruled from `conditional` and `not-listed` to `encode` on a closer
    read of their tables: both carry a Townhouse row that reads P, which is
    this building split onto unit lots. The same pass wrote seven Milwaukie
    refusals as zone blocks (OS, MUTSA, NME, BI, M, C-CS, C-G) and ten
    Clackamas ones (EFU, TBR, AGF, VCS, RC, BP, LI, GI, RI, OSM); none of
    those was ever in this count, for the reason MUE and I were not.

    Twenty later the same day: Gladstone's MR and C-2, read from chapters
    fetched because the September map carried them, and kept BY_HAND because
    Gladstone never prints a designation in a way the harvest can see.

    Twenty-one, and fetch to six: Tualatin's RMH, whose Chapter 42 was
    fetched the same day for the same reason and permits the building
    outright in both forms, moved from fetch to encode; and the five fetches
    are the next-chapter headings the six new Tualatin slices end on (RH, CN,
    CO/MR, MUC, MP) -- real zones, no Clackamas lot under any of them, held
    as inventory rather than queued.

    Twenty-two: West Linn's MU, Chapter 59, permitted outright and BY_HAND
    because the chapter never prints its designation.

    Twenty-six and fetch to two on 2026-10-01, when Washington County's map
    (run 51) put lots under Tualatin zones the Clackamas corner never had and
    their chapters were fetched. RH and MUC moved from fetch to encode; CC and
    RH-HR arrived as encode; CN and MP became refusal blocks and left the
    ledger (fetch loses four, encode gains four). All four encodes are held as
    `to_read`: each permits the building only as townhouses on unit lots or
    only on mapped blocks, with a dimension the model cannot yet hold. And a
    correction to the paragraph above: RMH does NOT permit the building
    outright in both forms. Its Multi-Family Structure is five or more units
    (TDC 31.060) and Table 42-2 has no Quadplex row, so the only path is
    townhouses on unit lots.

    Twenty-five on 2026-10-02: Tualatin CC encoded, its mapped blocks traced
    from Comprehensive Plan Map 10-3 into the layer's `drawn_areas`.

    Eighteen on 2026-10-08 (zone gaps, FOLLOWUPS 52a): seven fall because the zones are
    now zone blocks -- Milwaukie GMU and DMU, Tualatin RMH, RH, RH-HR and MUC, and
    Clackamas SCMU -- and Happy Valley PMU left as a RED BY RULING block (YELLOW
    since 2026-12-23, FOLLOWUPS 398; still a block).

    Nine on 2026-10-14 (FOLLOWUPS 61): Clackamas SHD, RCHDR and the six commercial
    districts that borrow their standards (RTL, CC, C-3, OC, RCC, RCO) are zone
    blocks now, 1005.02(L) encoded by lot-line bearing.

    One more fetch on 2026-10-31 (FOLLOWUPS 73 batch 7): Multnomah County's
    Rural Center (RC), whose heading the cut code now shows; its 14 lots are
    outside the UGB and RED, so fetching it moves no colour.
    """
    owed: dict[str, list[str]] = {"encode": [], "fetch": [], "column": []}
    for layer, rulings in list(RULINGS.items()) + list(BY_HAND.items()):
        for token, ruling in rulings.items():
            match = _VERDICT.match(ruling)
            assert match, f"{layer}/{token}: no '<verdict>: ' opening"
            verdict = match.group(1)
            if verdict in owed:
                owed[verdict].append(f"{layer}/{token}")
    assert len(owed["encode"]) == 9, sorted(owed["encode"])
    # 2026-12-09 3 -> 4: Forest Grove R-10, on the city's map but in no
    # chapter of the stored code (forest-grove-encode); 4 -> 3 the same day:
    # Ord. 2022-01 folded it into R-7, aliased (forest-grove-streets).
    assert len(owed["fetch"]) == 3, sorted(owed["fetch"])
    assert len(owed["column"]) == 10, sorted(owed["column"])


def test_a_lettered_subsection_range_is_not_a_district() -> None:
    """rel18 round 4 (2026-12-08): ZDO 1001.03's table prints "1015.02(B-D)" beside
    district names (or/clackamas/_unincorporated/1001/1001.03.txt#L44,L50,L72). A letter
    range hung on a section number is that section's subsections, not a designation."""
    from flats.encode.districts import declared

    assert "B-D" not in declared("or/clackamas/_unincorporated")
