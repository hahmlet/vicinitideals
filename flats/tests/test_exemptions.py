"""The exemption ledger: does the cited page say the standard is not there?

``exempt: true`` is the only value in this corpus that can produce a false
GREEN with no lot-level margin to soften it. Every other number can be a
little wrong; an exemption is either right or the standard it removed was
real. So the assertion worth making is not that the readings are correct --
nothing automatic can judge a reading -- but that a reviewer opening the
citation would find the exemption there.

Two ratchets, and they do different jobs. The counts move deliberately, the
way the refusal ledger's do. The marker count does not move at all.
"""

from __future__ import annotations

import pytest

from flats.encode.exemptions import ORDER, counts, exemptions, survey, verdict
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

#: As of 2026-08-26. These are meant to move -- what they are not meant to do
#: is move quietly. An exemption added with a citation nobody can read the
#: exemption out of is the false GREEN this whole ledger exists to catch, and
#: it should cost a line here on the way in.
#:
#: ``numeric`` is 25 and every one of them was read on 2026-08-26. They fall
#: into two shapes, and neither turned out to be a standard somebody missed:
#:
#: * *the header came along with the cell.* Oregon zoning tables print three
#:   districts on one printed line, so a citation has to quote the header to
#:   say which column a figure came from -- and that drags the other two
#:   columns' figures in with it. Happy Valley's six density rows are this,
#:   and so are Gresham's four minimum density rows and Wood Village's two.
#: * *exemption by omission.* The section states every standard it has and the
#:   one in question is not among them. Fairview's six, Portland's three,
#:   Troutdale's two and Wilsonville's two are this shape, and no text match
#:   can ever close them: there is no sentence to find, which is the point.
#:
#: They stay counted anyway. The bucket means "a reviewer has to read this",
#: and next time one of them will not be innocent.
#:
#: ``marker`` fell 7 -> 0 the same day. See the test below.
#:
#: ``stated`` went 166 -> 167 on 2026-08-26 for Fairview's parking maximum,
#: and it is the plainest exemption in the corpus: every residential row of
#: Table 19.164.030(A) prints None in both maximum columns, and the same table
#: gives banks 5.4 and fast food with a drive-through 12.4, so the column is a
#: ceiling and None means there is not one.
#:
#: 167 -> 168 on 2026-08-27 for Happy Valley's, which is the same shape read
#: from the other end. Table 16.43.030-1 prints "None required" in both maximum
#: columns of the row this building sits on, and footnote 4 says why rather
#: than leaving it to inference: "Parking maximums apply only to multifamily
#: units in town centers, regional centers, and the transit areas in LDC
#: Section 16.43.030.B.12.a through b." A quadplex is none of those, so the
#: empty cell is the rule and not a hole in the table.
#: numeric 25 -> 37 on 2026-08-27, twelve of them, and eleven are one shape
#: repeated. Six cities cap a townhouse's maneuvering area on unit lots and
#: state no width at all for a quadplex on one lot; five state their
#: front-parking rule as a CAP -- half the street frontage -- rather than as
#: the ban Portland and Milwaukie write. Both fields therefore carry
#: `exempt: true` on the one-lot branch, and the quote that proves the
#: exemption is the sentence stating the cap, which is a number. The header
#: came along with the cell, again: showing a reader what the city says
#: INSTEAD is the whole job of the quote, and here what it says instead is 50
#: percent. The twelfth is Portland CX, whose Table 130-2 row prints a figure
#: for the zones around it.
#:
#: stated 168 -> 170 the same day, both Portland: 33.120.240.B ends by naming
#: the RX and RMP zones as having no outdoor area requirement, which is an
#: exemption written down rather than inferred from an empty cell.
#:
#: 170 -> 171 on 2026-08-29 for Troutdale's parking maximum, the third city to
#: state one this way and the clearest of the three. Every band of the Triplex
#: and Quadplex row of Table 1 in TDC 9.010 prints "No maximum" in the
#: right-hand column -- words, not an empty cell -- and the same column caps
#: general retail at 6.2 spaces per 1,000 sq ft and a restaurant at 19.1, so
#: it is a ceiling that has been read and found not to contain this building.
#: 172 as of 2026-08-29: Gladstone's Table 1 prints "Max: None" against the
#: Duplex/Triplex/Quadplex/Townhouse/Cottage row in Zone A and "Not Applicable"
#: in Zone B, in a chapter that splits the city in two for the purpose of the
#: maxima, exempts five kinds of space from them and gives a variance path out
#: of one. The apparatus is built and none of it points at this building.
#: 173 on 2026-08-30, Tualatin's parking maximum and the fourth city to state
#: one this way. Table 73C-1's heading is MAXIMUM PERMITTED VEHICLE PARKING and
#: it gives multi-family 1.2 and 2.0 spaces per unit two rows down, so the
#: ceiling exists and has numbers in it; the Middle Housing row that lists
#: Quadplexes by name prints None in both of its maximum columns. Words in a
#: built apparatus, not an empty cell. Worth noting that the same table is why
#: the MINIMUM is a stated zero rather than an exemption: there is no minimum
#: vehicle column at all, so nothing was built and pointed away -- absence, and
#: the two are not the same reading.
#: 174 on 2026-08-30, Wood Village's parking maximum, and the fifth city in a
#: row to state one this way. Table 350-1B is titled "Maximum Parking Ratios"
#: and gives a restaurant 23 spaces per 1,000 sq ft, one with a drive-through
#: 15, and a college 0.3; the row this building sits on, Household Living,
#: prints "no maximum" in both of its columns. Words in an apparatus that has
#: numbers in it, none of them pointed here.
#
# 183 -> 189 stated and 37 -> 43 numeric on 2026-09-07, and it is one finding
# twelve times: Portland waives the garage entrance setback against an alley in
# BOTH residential chapters, and neither waiver was held. 33.110.220.D.9 says
# it for the single-dwelling zones -- "Alley. No side, rear, or garage entrance
# setback is required from a lot line abutting an alley" -- and 33.120.283.E.1.b
# says it for the multi-dwelling ones. Every one of the twelve zones carried
# Table 110-3's or Table 120-4's flat 18 feet and nothing else.
#
# The split across the two buckets is an artefact and not a distinction: the
# 33.110 citation has to include its own subsection number to be readable, and
# a bare "9." is a figure to the ledger. The six from 33.120 quote prose with
# no number in it and land in `stated`. Both are the same sentence and the same
# reading.
#
# Nothing moves today. `setback_garage_entrance_ft` is captured and never
# screened -- no rule in flats/fit or flats/score reads it -- so twelve
# exemptions on it change no lot's verdict. They are counted because the day
# that field is wired to a verdict is the day the reading has to already be
# right, and because an exemption is the one value form a person has to sign.
# 43 -> 48 numeric on 2026-09-12, and it is the 33.110 half of the finding
# above, five more times: unincorporated Multnomah's Portland-administered
# pockets are encoded off the county's own copy of 33.110, which prints the
# same sentence at the same lines (33.110.220.D.9 -- the 2026-09-07 notes had
# said C, which is the extensions subsection; fixed the same day), and R5,
# R7, R10, R20 and RF had the flat 18 only. Same bucket for the same reason:
# the citation opens on a bare "9.". Found from the quadfit side, where s5 now
# cuts the building envelope to the alley line under the same sentence and
# the port asked what the corpus held for it. No county lot carries an alley
# edge in the street file, so nothing moves on either screen.
# 385 -> 388 on 2026-10-01, Cornelius GMU (flats/cornelius-draft). Steph
# opened the zone's townhouse path, so it now carries standards: "There is
# no maximum density" (18.75.065 (C)) is one, and the one-lot defaults under
# the townhouse lot size and width -- 18.75.050 (A), "No minimum lot size is
# required. All lots must be functional and meet the minimum setback and
# parking requirements" -- are the other two. Those two are moot: the one-lot
# path is refused on the use row, and the townhouse figures are variants.
# 388 -> 399 stated and 63 -> 69 numeric: Tigard (below) merged after Cornelius.
# 410 -> 411 stated and 80 -> 84 numeric on 2026-10-08, Estacada NCR (admitted
# near Eagle Creek Rd and Hinman Rd) and CMU's minimum density: NCR prints no
# minimum lot width (stated), and no coverage, impervious or landscaped
# limit for a residential use (numeric); CMU's density floor is the unit-lot
# variant's 15 with the base exempt (numeric). Each was read against the
# zone table when it was encoded.
# 411 -> 415 stated on 2026-10-08 (zone gaps, FOLLOWUPS 52a): four more statements of no
# limit arrived with the zones encoded that day (Tualatin MUC's lot size among them); each
# cites its row.
# 418 -> 422 stated and 100 -> 108 numeric on 2026-10-19, the townhouse-lots merge
# (FOLLOWUPS 93, carrying the ORS 197A.400 lane, item 85): the unit-lot rows of
# Troutdale, Wilsonville, Fairview and the zones the clear-objective lane admits state
# their no-limit cells; each cites its row.
# 422 -> 423 stated on 2026-10-20 (page check 386): Gresham TR townhouse lot depth, whose
# cell prints "NA", was held as a zero; it is a standard that does not apply.
# 108 -> 112 numeric on 2026-10-21 (FOLLOWUPS 96, Steph feedback 14): Gresham Table 4.1130
# prints "Depth, interior lot: 70 feet" and no corner depth; DRL-1, DRL-2, DCC and DTM
# exempt a corner lot, cited on the width and depth rows that name interior and corner.
# 455 -> 458 stated on 2026-10-31 (FOLLOWUPS 109 chunk 9, Sandy Bornstedt Village): R-1, R-2
# and R-3 gain min_average_lot_width_ft exempt off 17.36.30/17.38.30/17.40.30's "No minimum"
# for row houses, with the overlay's 30/20/20 ft as variants behind the traced
# sandy_bornstedt_village fact -- a hold, never a release.
# 455 -> 467 stated on 2026-11-01 (FOLLOWUPS 109, Portland plan districts part 1):
# twelve Johnson Creek Basin zone blocks state no impervious-surface cap outside the
# South subdistrict and the flood hazard area, citing 33.537.020, whose own words
# exempt a flood-hazard site from 33.537.140; the 50 percent cap is the variant.
# 467 -> 470 on merge: both of the above (3 Sandy + 12 Johnson Creek on 455).
# 173 -> 187 numeric on 2026-11-04 (FOLLOWUPS 109 pd2c, Portland map-sheet figures): fourteen
# zones gain min_far exempt off 33.526.220.C / 33.521.220.C ("shown on Map 526-3 / 521-3"),
# exemption by omission -- the minimum exists only where the map prints one -- with the
# drawn .25, .5 and 1 to 1 figures as variants behind the traced Map 526-3 / 521-3 areas.
# 470 -> 471 stated on 2026-11-04: Beaverton MR's maximum front setback is
# exempt because note 18 applies only where 60.05.15.6 governs.
# 471 -> 473 stated on 2026-11-05: TO:R24-40 and TO:R40-80 print None for the
# frontage minimum in Table B(2) (375-10.txt#L342).
# 473 -> 477 stated on 2026-11-08 (FOLLOWUPS 105 round 2): Beaverton RC-BC, RC-OT,
# RC-MU and RC-DT state no ground-floor minimum off the streets of Figure
# 70.20.10.6.2 (70.20.10.6.D.1, 70.20.10.txt#L486-L489); the 16 ft Type A floor is
# the variant behind the unobserved beaverton_type_a_frontage fact -- a hold.
# 477 -> 478 stated on 2026-11-08 (FOLLOWUPS 2(a), rel5 merge): Oregon City R-2 restates the layer's
# 17.52.060.C parking strip so Table 17.12.040 note 1 can widen it, and the townhouse
# plat's variant is exempt as the defaults' `unless` was -- 17.52.010 says the parking
# chapter "does not apply to ... townhouses" (17.zoning.txt#L14791-L14797).
# 202 -> 206 numeric on 2026-11-08 (FOLLOWUPS 37 iii, rel5 merge): Gresham LDR-5, LDR-7, TLDR and TR
# owe no maximum front setback but Table 4.0131 note 5's, at the end of a Minor Access Street.
# The exempt base quotes the table title ("Minimum Setbacks", L146) and note 5 (L179), whose
# 25 is the variant's figure on at_street_end -- read, and not a standard somebody missed.
# 206 -> 205 numeric on 2026-11-09 (pagecheck-findings): Gresham RTC's townhouse exemption
# from the 7.0420(J)(1)(a) frontage share rested on 7.0431, which does not list RTC; removed.
# 205 -> 215 numeric on 2026-11-09 (pagecheck-findings): Gresham DCC, DTM, DMU, DEM and DCL
# restate the city's exempt parent-lot bases for parking_maneuvering_max_width_ft and
# parking_side_prohibited (5 x 2) so their townhouse variants can cite 4.1152 S13/S14.
# rel6 2026-11-09, combining: the FOLLOWUPS 68 lines below (486 stated, 219 numeric) plus
# flats/pagecheck-findings' net +9 numeric above (206 -> 215) = 486 stated, 228 numeric.
# 206 -> 226 numeric on 2026-11-09 (FOLLOWUPS 112(b), Multnomah pockets on Title 33): R5, R7,
# R10 and R20 each restate five county parking defaults as PCC 33.266.120 states them -- no
# minimum (the chapter's section list, 33.266.txt#L8-L17), no aisle and no perimeter buffer
# (120 never prints either; 130.B keeps Table 266-4 and 130's landscaping off this building,
# L385-L386), and an open interior side yard (C.1.a(1)) -- read, and the same encoding the
# Portland layer holds for the same sentences.
# rel6 2026-11-09, combining: 486 stated / 228 numeric above plus multco-pockets' +20 numeric
# (206 -> 226 on its base) = 486 stated, 248 numeric.
# 185 -> 188 numeric on 2026-11-04 (FOLLOWUPS 147, round 2, South Hillsboro Center Cores):
# MU-VTC takes the same three Active Use exemptions as MR-3 -- building share, band and
# ground storey exempt off an Active Use Street (12.65/12.65.850.txt#L16), Table 12.65.850-1
# and D.6 as variants -- now that the 3-storey minimum no longer turns every MU-VTC lot RED.
# 173 -> 185 numeric on 2026-11-04 (FOLLOWUPS 147, South Hillsboro Active Use Streets): Hillsboro
# R-4.5, MR-1, MR-2 and MR-3 hold the building share of the frontage, its band and the ground
# storey exempt off an Active Use Street -- 12.65.850.B applies the standards only to lots with
# frontage on one (12.65/12.65.850.txt#L16), and the code grepped whole for "property line
# coverage" and "building frontage" states no other share for these zones -- with Table
# 12.65.850-1 and D.6 as variants behind the traced Figure 12.65.930-A's facts.
# 470 -> 482 stated and 173 -> 186 numeric on 2026-11-01 (FOLLOWUPS 68, Portland Maps 120-2
# and 120-3). Numeric: the 90 ft site frontage of RM1-RM4 (three exempt variants each: 160 ft
# deep or less, 33.120.206.txt#L10; the C.2.b neighbour exception, #L15-L18, a fact nothing
# measures; both) and RX's neighbour exception. Stated: the Eastern Pattern Area's 50% vehicle
# share of the rear setback, exempt for corner lots and sites up to 100 ft deep
# (33.120.220.txt#L28). Those variants are all gated by only_when, so none opens a lot outside
# its map. Round 3 removes the four redundant corner-and-depth exemption variants, one per RM
# zone: corners are exempt at every depth.
# rel6 2026-11-09, combining two lanes: 478 -> 486 stated and 206 + 13 = 219 numeric --
# rel5's 478/206 (above) plus flats/pdx-map-120's Maps 120-2/120-3 rows (+13 numeric; +8 stated:
# its +12 less the four corner-and-depth variants its round 3 removed).
# 248 -> 240 numeric on 2026-11-09 (pockets-parking, ruling 2026-11-09-multco-pockets-portland-
# parking): R5, R7, R10 and R20's two exempt aisle fields (8) became Steph's 20 ft value.
# 248 -> 253 numeric on 2026-11-10 (flats/rf-farm-land, FOLLOWUPS 173): Steph ruled RF farm
# land outside the state middle-housing law, so the Portland-administered pockets' RF takes the
# same Title 33 parking card as their R5-R20 -- five exemptions, as each of those zones carries:
# no minimum (33.266 has no minimum section), no aisle one-way and two-way (33.266.130.B), no
# side-yard ban (120.C.1.a(1)) and no perimeter buffer (130.B). RF refuses the pod at the use
# gate, so none of them is reached by a screen.
# 240 + 5 = 245 numeric on 2026-11-10 (rel7 assembly): both lanes above land together, the
# pockets-parking -8 and rf-farm-land +5 from rel6's 248.
# 486 -> 485 stated and 248 -> 249 numeric on 2026-11-09 (FOLLOWUPS 166, drift-wash):
# Cornelius Ordinance 2026-06 struck GMU's "There is no maximum density" (old 18.75.065 (C)),
# so max_density is held exempt on the chapter's silence (grepped whole) and quoted from
# 020 (I)'s "at least 14 dwelling units per acre": a numeral in the quote, so numeric.
# 485 stated / 246 numeric: rel6 486/248, pockets-parking -8, rf-farm-land +5, drift-wash -1 stated +1 numeric (rel7 assembly, 2026-11-10, with drift-wash).
# 8 -> 7 silent on 2026-11-09 (FOLLOWUPS 166, drift-clack). Happy Valley Ord. 603
# printed a parking maximum for the quadplex row (2.0 per non-studio unit), so
# parking_max_per_unit is a value now, not an exemption (one fewer `stated`), and
# parking_side_prohibited re-cites 16.43.030.D/H, whose words now state the
# subject, moving it from `silent` to `stated` (one more): stated nets to 486.
# 485 / 246 / silent 7: the sum above plus drift-clack's silent 8 -> 7 (stated nets to zero) (rel7 assembly, 2026-11-10, with drift-clack).
# 2026-11-10 (flats/pdx-drift, FOLLOWUPS 165): stated 486 -> 485. CI1's own "no minimum lot
# size" exemption (33.150.202) left with the reprint; CI1 now reads as RM1 (33.150.200) and
# takes RM1's 4,000 sq ft minimum -- one exemption fewer, the conservative direction.
# 484 / 246 / silent 7: the sum above plus pdx-drift's stated -1 (CI1 reads as RM1) (rel7 assembly, 2026-11-10, with pdx-drift).
# 246 -> 250 numeric on 2026-11-10 (flats/roof-ban, false-green round 4): min_roof_pitch_in_12
# exempt: true in Wood Village TC (235.440.E allows a flat roof with a cornice; stops the
# `like: MR 2` 5:12) and Hillsboro SCR-LD, SCR-MD, SCR-HD (no roof form outside the Downtown
# Plan District; the 4/12 sits in a variant under hillsboro_downtown_plan_district).
# 246 -> 255 numeric on 2026-11-10 (flats/fg4-fixes, rel7 reader D note 4a): Clackamas R5, R7,
# R8.5, R10, R15, R20, R30, VR45 and VR57 hold the ZDO 1009.03(B)(1) parking strip exempt.
# Table 1001-1's row for middle housing in those districts leaves the 1009 column blank where
# the all-other-districts row ticks it (zdo.1001.txt#L31-L32,L94,L99-L105, read by column
# position). The quoted lines print section numbers, so numeric; a blank cell states nothing.
# rel7 add-ons 2026-11-10: roof-ban (+4) and fg4-fixes 4a (+9) land together: 246 -> 259 numeric.
# 2026-11-28 (rel12 second batch): stated 484 -> 487, flats/credit-gresham-far-buffer
# 24d74e92 (via credit-gresham-buffers): LDR-5, LDR-7 and TR's Table 4.0130 row J max FAR
# "All other uses: NA" exempts the townhouse path (4.0130.txt#L9,L106-L109); numeric
# 279 -> 281, flats/credit-clack-1009: SHD and RCHDR hold the 1009.08(A) recreation area
# exempt (not named in 1009.08(A)).
# 279 -> 280 numeric on 2026-11-28 (flats/rulings-1128): Oregon City defaults
# front_porch_within_ft exempt: true outside the South End Concept Plan area (17.22.020,
# 17.zoning.txt#L6339-L6345; the 20 ft porch distance sits in a variant under
# oregon_city_south_end, rulings.yaml 2026-11-28-oregon-city-south-end-porch-red).
# 280 -> 281 numeric on 2026-11-28 (flats/rulings-1128, Park Place extended by the
# coordinator): front_porch_min_sqft exempt: true outside the Park Place Concept Plan
# areas (17.21.020, 17.zoning.txt#L6129-L6134; the 80 sq ft sits in a variant under
# oregon_city_park_place).
# rel12 (2026-11-28): both together, stated 487 and numeric 279 + 2 (clack-1009) + 2
# (rulings-1128) = 283.
# 289 -> 290 numeric on 2026-12-04 (flats/oldcards-hbt): Tigard MUC min_building_height_ft
# exempt: true outside Bridgeport Village (Table 18.280.1 prints no MUC column; the 20 ft floor
# sits in a variant under tigard_bridgeport_village, tdc.18.620.bridgeport.txt#L75).
# 488 -> 487 stated on 2026-12-05 (flats/hunts-201-58, FOLLOWUPS 201 hunt): Happy Valley
# MURA min_density_du_per_acre is no longer exempt: the MUR-A minimum cell prints a bare
# "10 du/net acre" with no [2] marker (16.22/16.22.050.txt#L269), so note 2's exemption
# does not reach it.
# 290 -> 292 numeric on 2026-12-05 (flats/glad-sight-240, FOLLOWUPS 240): Estacada R-2 is
# encoded; min_lot_width_ft and max_impervious_pct are exempt: true as in R-3 -- 16.20.040
# states no lot width and no impervious cap (16.20/16.20.040.txt#L7-L12,L17 and #L77-L82).
# 488 -> 492 stated on 2026-12-05 (coverage wave 1, cov-wash): Hillsboro MR-2, MR-3, SCR-HD and
# MU-N open_space_min_pct exempt: true for a plex (their tables print no quadplex row, so 12.50.210
# reaches them only for townhouses; the share sits in a variant under unit_lots,
# 12.50/12.50.210.txt#L21-L25,L50-L51).
# 2026-12-05 coverage pack (rel17): hunts' stated -1, cov-wash's stated +4 and glad-sight's
# numeric +2 combined (487 + 4 = 491 stated; 290 + 2 = 292 numeric).
# 8 -> 22 silent on 2026-12-05 (flats/holds-reading, coverage wave 2): Oregon City R-10, R-8,
# R-6, R-5, R-3.5 and West Linn R-40, R-20, R-15, R-10, R-7, R-5, R-4.5, R-3, R-2.1
# parking_lot_line_buffer_ft exempt: true. Each quotes OAR 660-046-0220(2)(e)(E) (a Large City
# applies the house's parking landscaping standards to a quadplex, or/660/660-046-0220.txt#L79-L80)
# and sends the reader through `via` to the city text that spares the house the strip. The state
# sentence states no exemption in words, so the rows sit on the open list for review, which is
# where a two-part reading belongs (coordinator call 2026-12-05-oar-strip-same-as-house).
# 292 -> 293 numeric on 2026-12-07 (flats/rulings-1207, Steph 2026-12-07
# 2026-12-07-canby-townhouse-density-cap-off): Canby R-1.5 max_density_du_per_acre exempt: true
# on unit_lots; 16.18.030 (A)(3) prints the 13 an acre for two-, three- and four-family dwellings
# only (16.18/16.18.030.txt#L16). The plex path was already exempt by the state layer.
# 512 -> 513 stated on 2026-12-30 (FOLLOWUPS 612): Happy Valley MUR-S min_lot_width_ft on unit_lots;
# Ord. 607 gives the zone R-5's lot width and R-5's note 2 with it (amended/ord607.txt#L685-L686).
EXPECTED = {"stated": 513, "numeric": 333, "marker": 0, "dash": 2, "silent": 28}
# 2026-12-13 (lane fg-tct): Forest Grove TCT opened for townhouses on unit lots (stated +6,
# 506 -> 512): min_lot_sqft, min_lot_width_ft, min_lot_depth_ft and max_coverage_pct (Table
# 3-11 prints none), min_density_du_per_acre under half an acre (footnote [7]) and
# parking_max_per_unit (Table 8-4 None).
# 2026-12-13 (flats/canby-53, FOLLOWUPS 53(e)): Estacada C-2, R-3 and NCR min_density_du_per_acre
# exempt on the one-lot path (16.60.070 (A) binds subdivisions and new multi-family only), with
# the unit-lot variant 2500 sq ft x 0.5 = 8.712 du/ac, as CMU holds it (numeric +3, 329 -> 332).
# 329 -> 330 numeric on 2026-12-13 (parallel-read-92): unincorporated Multnomah RF
# parking_parallel_aisle_two_way_ft exempt: true -- the Title 33 pocket states no aisle
# (33.266.120; 130.B excludes it from Table 266-4), so 39.6565's 12 ft parallel aisle in
# `defaults:` does not reach it and the parallel court stays flagged there. Its quote opens on
# 33.266.120's "9 feet by 18 feet", hence numeric.
# 24 -> 28 silent on 2026-12-13 (flats/parking-strips-36, FOLLOWUPS 36 part 5): Wood Village
# LR 7.5, LR 12, MR 2, MR 4 parking_lot_line_buffer_ft exempt: true, the same OAR
# 660-046-0220(2)(e)(E) override read through `via` to WVDC 350.065(A) (coordinator call
# 2026-12-13-oar-strip-same-as-house-wood-village).
# 2026-12-13 (rel20 pack): fg-tct + canby-53 + parallel-read-92 + parking-strips-36 together:
# stated 512, numeric 333, silent 28.
# 2026-12-11 (rel19 pack): washington-cities-cards (stated +1) on 505 -> 506.
# 2026-12-11 (rel19 pack, FOLLOWUPS 260): Wilsonville open_space_min_pct exempt in defaults
# and as the state override in R, OTR, PDR1-6, RN and V (numeric +11, 318 -> 329), and
# planned_development_required exempt below two acres (silent +1, 23 -> 24).
# 2026-12-11 (rel19 pack): forest-grove (stated +8, numeric +11) on rulings-1211's 497 / 307 / 23
# -> 505 / 318 / 23.
# 2026-12-11 (rulings-1211 merge): clackamas-small-cards (stated +2, numeric +2) on rulings-1210's
# 495 / 305 / 23 -> 497 / 307 / 23.
# 2026-12-10 (rulings-1210 merge): washco-transit-431 (stated +4, numeric +3) and
# cards-live-clack (numeric +9, silent +1) summed -> 495 / 305 / 23.
# 491 -> 495 stated and 293 -> 296 numeric on 2026-12-09 (flats/washco-transit-431):
# Washington County TO:R24-40, TO:R40-80 and TO:BUS min_landscaped_pct exempt (431-9.2 "No
# minimum landscaping standard", cdc.431#L1068-L1072), entrance_angle_max_deg exempt (431-5.2
# B(2) entrance oriented to the street, read as square-on, L518-L524), and TO:BUS
# setback_front_ft exempt (375-10 Table B(2) prints None, 375-10.txt#L309,L342).
# 293 -> 302 numeric, 22 -> 23 silent on 2026-12-10 (flats/cards-live-clack): Clackamas County
# parking_street_setback_ft (ZDO 1009.03(B)(1)'s strip at a right-of-way) is exempt: true in the
# nine R-5 to R-30 and VR districts whose Table 1001-1 row leaves 1009 blank (1001.03.txt#L61,
# L66-L72), as parking_lot_line_buffer_ft already is; Fairview TCC min_ground_story_ft is exempt
# on the one-lot path, 19.65.090(A) reaching the four-townhouse form only (a 10 ft variant there).
# 491 -> 493 stated and 293 -> 295 numeric on 2026-12-09 (clackamas-small-cards, triage
# 247-23): Estacada C-1 min_lot_sqft, min_lot_width_ft, max_coverage_pct and
# max_impervious_pct exempt: true. 16.28.040 prints no lot size or width (#L5-L8) and
# leaves coverage to the setbacks, height and the 5% landscaping (#L3,L30,L32).
# 293 -> 304 numeric and 491 -> 499 stated on 2026-12-09 (forest-grove-encode): Forest Grove
# encoded; its exempt: true fields (CC depth and coverage, the refused zones' and state-capped
# fields) join the ledger, each quoting 17.3.x/17.12.x text in the stored second-hand copy.
# 491 -> 492 stated on 2026-12-09 (flats/washington-cities-cards, coverage wave 2 L4): Cornelius
# CMU min_lot_sqft exempt: true -- 18.60.050 (A) prints "No minimum lot size is required"
# (18.60/18.60.050.txt#L3,L5).
# 2026-11-30 (rel16 pack round 2): stated 488 from cards-mult, numeric 289 from rulings-1130b;
# the two moved different counts, so both stand.
# 288 -> 289 numeric on 2026-11-30 (rulings-1130b, coordinator call on Troutdale MDR (TC)):
# min_frontage_doubt_ft in MDR is exempt: true on unit_lots, as the two yards above.
# 282 -> 288 numeric on 2026-11-30 (rulings-1130b, Steph 2026-11-30 Troutdale ruling):
# setback_front_doubt_ft and setback_rear_doubt_ft in LDR-1, LDR-2 and MDR are exempt: true
# on unit_lots, the townhouse plat 8.130.B.1.b holds to 3.130.C with no single-family clause
# (8/8.130.txt#L15-L19); the 20s are the single-house table's (3/3.130.txt#L14-L15,L20-L21).
# 487 -> 488 stated on 2026-11-30 (flats/cards-mult): Gresham defaults
# townhouse_offset_every_units exempt: true outside the Rockwood Design District
# (7.0502, 7/7.0502.txt#L2,L7,L11-L12; the offset every two townhouses sits in a
# variant under unit_lots + rockwood_design_district, rulings.yaml
# 2026-11-30-gresham-townhouse-offset-red).
# 283 -> 282 numeric, 7 -> 8 silent on 2026-11-29 (FOLLOWUPS 218, Gladstone on eCode360):
# parking_side_prohibited read "numeric" only because its quote opened on the list label
# "(2) Parking."; eCode360 prints the label on its own line, a bare "(2)" reads as a note
# marker, so the quote now skips the labels (17.48/17.48.040.txt#L29,L49-L50) and the
# rule it cites spells its figures ("four inches", "five feet"): silent, which it always was.
# 272 -> 279 numeric on 2026-11-18 (flats/commercial-fixes, FOLLOWUPS 203): Gresham's seven
# Downtown sub-districts (DCC, DTM, DMU, DEM, DCL, DRL-1, DRL-2) hold
# ground_floor_commercial_min_pct exempt: true off the stretches GDC 4.1121(A) names "in the
# following locations" (4/4.1121.txt#L1-L6), the 75 percent in a variant under
# gresham_first_floor_uses_street (flats.geom.first_floor_uses).
# rel9 merge of rel8 final 2026-11-15: kc-buffer (+4, 266 -> 270) and the Hillsboro hold (+2) together: 272.
# 266 -> 270 numeric on 2026-11-13 (FOLLOWUPS 146, kc-buffer): King City's 16.124.110 C buffer
# is owed only "on all portions of the lot abutting a lesser zone" (kcc.16.124.landscaping.txt
# #L193-L198), so `parking_lot_line_buffer_ft` is exempt off that fact in the defaults, KTTC and
# KTBB, with the ten-foot rows as variants on abuts_lower_density_zone / abuts_residential_zone;
# and exempt outright in R-9, which admits no multi-dwelling (16.84.010) and so is no
# multi-family or commercial property C buffers.
# 2026-11-14 (rel8 hold, FOLLOWUPS 193): 266 -> 268 numeric. Hillsboro R-7 and MR-1 hold
# min_roof_pitch_in_12 exempt: true outside the traced Downtown Plan District, the 4/12 in a
# variant under hillsboro_downtown_plan_district (Steph 2026-11-14: every lot inside the line).
# 259 -> 266 numeric on 2026-11-11 (FOLLOWUPS 187, wall glass): Oregon City's window count
# (17.21.080.A, 17.22.080.A) is exempt off the Park Place and South End concept plan areas on
# the six residential zones (17.21.020, 17.22.020; a quadplex elsewhere meets only the
# 17.14.030 menu, 17.16.060.B), and Gladstone C-2's non-street glass off the Downtown Core
# Overlay (17.21.010; 17.18 asks glass only of the Portland Avenue facade), each with the
# area's figure as a variant so a lot the traced line cuts stays unanswered.
# 171 -> 173 numeric on 2026-10-30 (FOLLOWUPS 131, Tualatin CO): Table 50-2 prints no density,
# floor or ceiling (50/50.300.txt#L4-L35, and Chapter 50 grepped whole for "densit"), so both
# CO density rows are exempt off Block 1; Table 58-7's 16-25 du/ac stands as the Block 1 variant.
# 168 -> 171 numeric on 2026-10-30 (FOLLOWUPS 109 chunk 6, North Bethany Subarea Plan): the
# maximum front yard of R-15 NB and R-24 NB and R-24 NB's building share of the frontage are
# exempt off the plan's map-drawn areas -- Sections 305, 306 and 390 print minimum yards and
# no maximum (whole-document grep) -- with the build-to and Kaiser Main Street figures as
# variants behind facts nothing measures, so no lot is opened by them.
# 454 -> 455 stated and 158 -> 168 numeric on 2026-10-29 (chunk 5, Steph's go on Tualatin,
# Gladstone, Troutdale). Stated: Gladstone's parking waiver inside the Town Center and its
# quarter mile (17.48.010(1)(a)-(b), "not required"). Numeric: Troutdale's 9.035 waiver
# re-keyed to the quarter-mile ring and asked of every zone (four on the layer default's
# parking row, one on MU-1's); Gladstone C-2's three frontage-share
# fields, exempt outside the Downtown Core Overlay (17.21.010); Tualatin CO's coverage (Table
# 50-2 prints none for a residential use); Canby C-1's lot size, which 16.20.030 bounds only
# by its floor-area minimum.
# 153 -> 158 numeric on 2026-10-29 (chunk 5, Troutdale Town Center): TDC 9.035 waives
# off-street parking inside the Town Center overlay -- one exempt variant on HDR's
# parking row, and four on MDR's restated Table 1 (the plain row and each lot-size band).
# 450 -> 454 stated and 148 -> 153 numeric on 2026-10-29 (FOLLOWUPS 109 chunk 5). Numeric:
# Tigard MUC's density floor, maximum front setback, impervious, landscaping and front-parking
# rows are blank in Table 18.280.1's MUC column and exempt there, with Bridgeport Village's
# own figures (18.620) as variants. Stated: Estacada D's lot size and width ("Minimum lot
# size: none", 16.26.040 A), coverage and impervious (no row printed).
# 141 -> 148 numeric on 2026-10-28 (FOLLOWUPS 109 chunk 4, King City townhouses): the "-"
# cells of 16.84.040 in the columns that open -- R-15's depth, street side and interior side,
# R-24's depth and street side, AT's street side and garage -- each cited on its row, whose
# other columns print figures.
# 445 -> 450 stated and 7 -> 8 silent on 2026-10-28 (FOLLOWUPS 109 chunk 4, Troutdale Town
# Center). Stated: HDR's townhouse width and depth "none" (base, and kept for the townhouse plat
# inside the Town Center). Silent: HDR (TC)'s lot size, which 3.130.B prints as "see 3.235" and
# 3.235.A answers "based on the minimum lot width and minimum lot depth standards" -- a
# deferral to the width (20) and depth (70) encoded beside it, read the way MU-2 reads it.
# 435 -> 445 stated and 137 -> 141 numeric on 2026-10-28 (FOLLOWUPS 109 chunk 4, Gresham's
# townhouse-only zones). Stated: the townhouse lot size "none" in CNTH, CNTM, CNRM, DMU, DEM
# and DCL, and the density ceilings "none" / "No maximum" in CNTH, CNTM, DMU and DEM. Numeric:
# the Downtown "Depth, interior lot: 70 feet" read as no corner depth in DMU, DEM and DCL (as
# DCC and DTM read it), and RTC's townhouse frontage share (J.1 names plexes only), as CMU.
# 131 -> 137 numeric and 3 -> 7 silent on 2026-10-22, Steph's rulings on the chunk 3 questions.
# The six numeric are Washington County 431-7's open space and its 20 ft square in TO:R24-40,
# TO:R40-80 and TO:BUS, taken off the site within 1,300 ft (the quote holds the 400 and the
# 1,300). The four silent are Sandy's row-house path off 17.90.160 (three roofs and the parking
# share): the quote is 17.10's two building-type definitions, which say no "exempt" -- the
# exemption is the ruling that a row house is not a multi-family dwelling.
# 427 -> 435 stated, 112 -> 124 numeric and 2 -> 3 silent on 2026-10-22 (design districts
# chunk 3): a district rule is a variant on a base the rest of the zone does not carry.
# Oregon City's concept-plan massing cap and Park Place roof pitch are exempt outside the
# plan areas (12, cited on the plan chapters' own applicability lines); West Linn's 6:12
# roof is exempt outside the Willamette historic district (8). The silent one is Happy
# Valley VTH's roof rule on one lot: 16.22 sets it for attached single-family dwellings,
# and a four-unit building on one lot is not multifamily either (16.12, five or more), so
# the quote is the definition that puts the one-lot pod outside both.
# 112 -> 119 numeric on 2026-10-22 (FOLLOWUPS 109 chunk 3, 104(f)): Gresham 7.0420(J)(1)(a)'s
# 50 percent frontage share names "single detached dwellings and plexes" only, and 7.0431,
# the townhouse standards, states none, so the townhouse form (unit_lots) holds it exempt in
# MDR-12, MDR-24, OFR, CMF, CMU, DRL-1 and DRL-2, each citing J.1's scope and 7.0431's list.
# 423 -> 427 stated on 2026-10-21 (FOLLOWUPS 104(e)): Gresham Table 4.0430 note 6 lifts row
# C's width/depth ratio for lots created for townhouses, in SC, SC-RJ, CMU and CMF
# (unit_lots variants on the new max_lot_depth_ratio).
# 85 -> 100 numeric on 2026-10-16 (FOLLOWUPS 84 phase 3): Oregon City 17.16.060.D's width
# caps open "In residential zones", so the mixed-use and commercial zones hold them exempt
# (15 values); 17.16.060.E governs those zones instead.
# 84 -> 85 numeric on 2026-10-15 (FOLLOWUPS 84): Troutdale `parking_front_prohibited`,
# exempt where TDC 8.120.C.4.d lets parking stand inside half the street frontage.
# 415 -> 418 stated on 2026-10-14: Clackamas HDR, SHD and RCHDR, whose Table
# 315-4 height cells print "None" (FOLLOWUPS 61, the 1005.02(L) bearing).
# 72 -> 80 numeric on 2026-10-07: Estacada (FOLLOWUPS 53), whose C-2, CMU and R-3 print
# no lot width, coverage or impervious limit (eight exempt values, each citing the
# standards table that is silent).
# 399 -> 410 stated and 71 -> 72 numeric on 2026-10-07: Sandy (FOLLOWUPS 53). The numeric one is
# R-3 lot area, whose table prints only a minimum average lot WIDTH; the stated ones
# are R-1/R-2/R-3 coverage, impervious and row-house lot width (the tables print "No minimum" / "No maximum")
# and R-1/R-2 lot area ("No minimum").
# 70 -> 71 numeric on 2026-10-07: Canby (FOLLOWUPS 53). R-2's standards print
# no minimum lot area (a density, a width, yards, height), so its lot area is
# exempt, quoted from the head of the standards section.
# 69 -> 70 numeric on 2026-10-02: Tualatin CC's lot coverage. Table 53-2
# prints no coverage row and Table 58-7 none for CC -- silence, which is
# none (Steph, 2026-09-29) -- quoted from the head of Table 53-2.
# 381 -> 385 stated on 2026-10-01: Cornelius, a Washington County draft. The
# 18.145.030 table's "none" parking maximum for Middle Housing; R-7's and
# A-2's "Maximum density does not apply to ... quadplexes" / "This maximum
# density does not apply to middle housing"; CR's "There is no maximum
# density standard for this zoning district".
# 390 -> 392 stated and 64 -> 69 numeric on 2026-10-01, all Tigard MUC, on
# Steph's ruling that day that MUC's empty rowhouse boxes mean no limit
# ("Empty means no limit"). The two `stated` are Table 18.805.1's lot size
# and width, where the MUC cell is blank: the "None" the ledger reads is the
# NEIGHBOURING columns' (MU-CBD, MUR), so a reviewer reads the cite, which
# names the ruling. The five `numeric` are Table 18.280.1's front, street
# side, side and rear yards and height, a table that prints no MUC column
# at all: exemption by omission, quoted with 18.280.020.A, which applies the
# chapter in MUC.
# 381 -> 390 stated and 63 -> 64 numeric on 2026-10-01: Tigard, a draft from
# a cloud session. Nine "None" cells: Table 18.805.1's rowhouse minimum lot
# size and maximum density in RES-E and MUR and minimum width in RES-D,
# Table 18.650.3's minimum lot size and width in MU-CBD, and 18.660.040's
# "no minimum lot area, width, or depth standard in the TMU zone". The
# numeric one is the layer default parking_max_per_unit: Table
# 18.410.3 sends Residential Use to the housing type chapters, and the
# rowhouse chapter states no maximum, so the citation shows the table's
# figures and no word of exemption.
# 380 -> 381 stated on 2026-09-30: the distance to transit is measured, and
# Hillsboro SCC-SC's "Beyond 800 ft. of an LRT Station None" minimum height
# is a banded exemption quoting that row.
#
# 378 -> 380 stated on 2026-09-29, night: Steph ruled that a table which
# states no minimum sets none, and the county's transit-oriented Middle
# Housing table (CDC 375 Table B(1)) prints a front yard and no side or rear
# yard. TO:R9-12's side and rear yards are exempt, quoting the table and
# note (H) of Table B(2); TO:R12-18 and TO:R18-24 inherit them by `like:`.
# 377 -> 378 stated on 2026-09-29, later again: Durham, the sixth Washington
# County draft from the same cloud session, one exemption: Table 3.7.5's
# "No maximum" parking for residential uses, held as the layer default
# (ddc.3.site-design L429-L437). Its maximum density is not exempt in the
# layer: 7.12.7's 18 units an acre is held as a figure and the state layer
# exempts it on one lot.
# 375 -> 377 stated on 2026-09-29, later again: King City, the fifth
# Washington County draft from the same cloud session, two exemptions and
# both `stated`. One is Table 16.114-13's "Not Applicable" parking maximum
# for "Duplex, Triplex, Fourplex" in Kingston Terrace, held as the layer
# default; the other is Town Center's "N/A" maximum building height in
# Table 16.114-4 (the other three neighbourhoods print 45, 35 and 35).
# 370 / 55 -> 375 / 63 on 2026-09-29, later again: Sherwood, the fourth
# Washington County draft from the same cloud session, thirteen exemptions.
# Twelve are density: 16.12.010 F.1, "Maximum density standards shall not
# be applied to duplex, triplex, quadplex or cottage cluster development",
# on the maximum in all six residential zone blocks, and the zone purpose
# clauses' "(except middle housing types pursuant to 16.12.010.F)" on the
# minimum in all six, since F sets a minimum for cottage clusters only. The
# eight `numeric` are the six maximums, whose span has no phrase the
# classifier knows and whose only figure is F.1's own list number, and
# VLDR's and VLDR_PUD's minimums, whose purpose clauses print the density
# range the clause excepts the pod from. Four minimums read `stated`, but
# on a neighbouring sentence ("Minor land partitions shall be exempt from
# the minimum density requirement"), not on the clause that does the work:
# a reviewer signing them should read the clause. The thirteenth is
# 16.94.020's quadplex parking maximum, which Table 1 prints as None.
# 338 -> 370 stated on 2026-09-29, later again: Beaverton, the third
# Washington County draft from the same cloud session, thirty-two
# exemptions and every one `stated`. Eighteen are "None" or "N/A" in a
# minimum lot area cell (MR, the commercial, Multiple Use and Cooper
# Mountain tables, and the four downtown districts, whose tables print none
# and whose 70.05.15.7 exempts downtown development from Chapter 20); ten
# are "None" or "N/A" in a maximum height cell (CS, CC, GC, MR, RC-E and
# the Town Center and Station Community districts); four are Table
# 60.30.10.5.A's "N/A" parking maximum for a quadplex in RMA, RMB, RMC and
# CM-RM.
# 272 -> 338 stated on 2026-09-29, later the same day: Hillsboro, the second
# Washington County draft from the same cloud session, sixty-six exemptions
# and every one `stated`. Seventeen are the multi-dwelling and station-
# community tables' "Maximum density does not apply to duplexes, triplexes,
# quadplexes, or cottage clusters"; sixteen are "None" or "Not applicable"
# in a Maximum Lot Coverage row; the rest are "None" in the lot size, width,
# depth and frontage cells of the mixed-use and urban-center tables, and
# UC-AC's "Maximum Building Height None".
# 251 / 47 -> 272 / 55 on 2026-09-29: unincorporated Washington County, a
# draft layer from a cloud session, twenty-nine exemptions. Nearly all are one
# sentence the county prints in every Middle Housing district: "Density is
# not a consideration for development of Middle Housing" (302-6.1 through
# 307-6.1 and the North Bethany 390-8.5 and 390-10.5), held as exempt on the
# minimum and maximum density; and "All other Middle Housing" with no
# frontage minimum beside the 15 feet a townhouse lot needs. The eight
# `numeric` are the maximum-density half of that sentence: its quote spans
# the section heading, whose number ("305-6.1") is the only figure in it, so
# the verdict is the heading and not a competing standard. The Transit
# Oriented tables add seven: "None" and "N/A" in the minimum lot area,
# density and frontage cells of Tables B(1), B(2) and C(1).
# 249 / 37 / 0 -> 251 / 47 / 2 on 2026-09-19: `parking_side_prohibited`, a
# bool exempt in fourteen layers (FOLLOWUPS 5 slice A). The field is the
# townhouse-branch sentence "No off-street parking shall be allowed in the
# front yard or side yard of a townhouse", and it is TRUE only as a
# `unit_lots` variant in the six cities that carry the sentence (Gresham,
# Oregon City, Milwaukie, Troutdale, Wilsonville -- Fairview's side yard is
# its setback strip by 19.13 and so is a setback, not a ban). The base is
# exempt everywhere because on one lot every quadplex chapter either allows
# parking beside the building or is silent on it, and the quote is the
# sentence that PLACES parking in that city -- the front-street rule, the
# street setback, the frontage cap -- so that a reviewer opening it sees the
# rule that would have named the side yard and does not. Ten of those read
# `numeric` because a placement rule states a figure (50 percent, 5 feet, 10
# feet). The two `silent` are Happy Valley 16.43.030.E and unincorporated
# Multnomah 39.6580(A): prose placement rules with no figure and no exemption
# language, which is exactly what an absence claim can cite and nothing more.
# Silent had been pinned at zero as the least readable verdict; these two are
# read, in the yaml comment above each, with the whole-document grep that
# backs them. Each of the fourteen is the false-GREEN form when a side court
# is drawn, and nothing reads the field yet.
# 232 -> 249 stated on 2026-09-15, evening: the SIDE half of the same alley
# sentence, seventeen times, and the third value form the one sentence has
# taken. The garage half is a variant on the garage entrance keyed to the
# lot; the rear half is a variant on the rear setback keyed to the rear line;
# the side half is a rule about ONE of a lot's two side lines and
# `setback_side_ft` is one number for both, so it could not be a variant on
# anything without waiving the far yard. It is a base `exempt: true` on a
# field that IS the line, `setback_alley_side_ft` -- optional, like the
# street-side setback it is modelled on -- in the twelve Portland zones and
# the county's five, quoting 33.110.220.D.9 or 33.120.220.B.3.g. Seventeen
# more exemptions to sign, each of them the false-GREEN form, each of them
# read by the envelope for the side edge on the alley and nothing else.
# 202 -> 232 stated and 48 -> 37 numeric on 2026-09-13, late evening, and it
# is two things at once. Nineteen new exemptions: the REAR half of Portland's
# alley sentence, `exempt: true when: [alley_at_rear]` on `setback_rear_ft` in
# the twelve Portland residential zones (RM3 and RM4 twice, spelled out
# against `low_rise` so the two do not tie) and the county's five -- keyed to
# the line the alley touches, not the lot, because `abuts_alley` is filled
# from quadfit's measured alley edges now and a rear waiver switched by "an
# alley somewhere" would open the rear yard of a lot whose alley is beside
# it. The RM/RX/RMP copy is 33.120.220.B.3.g ("No side or rear building
# setback is required from a lot line abutting an alley"), cited for the
# first time. And a ledger correction: that sentence and the 33.110 one had
# been landing in `numeric` (the "9." opening the line) and `silent`, so the
# ledger admitted the phrase "no ... setback is required" and the twenty-two
# garage-entrance rows of 2026-09-07 and 2026-09-12 moved to `stated` with
# the nineteen. Every row on the alley sentence now reads as what it is.
# 201 -> 202 on 2026-09-11: Gresham TLDR's minimum lot size, and this one is a
# CORRECTION with an exemption as its price. The cell had held 8,000 sq ft
# quoting 4.0137 -- the Large Lot Subdivision Option for LDR-5 and LDR-7, a
# subdivision type in two other districts. Table 4.0130's TLDR column prints
# None in both rows that could carry a minimum (site size, lot size), and the
# file's own CMF prose already said "TLDR has no minimum lot size". Found
# from the OTHER side of the mirror: the quadfit audit's unfilled-cell ledger
# asked why rules.yaml left TLDR blank when the corpus stated a number, and
# the answer was that the number was filed under the wrong district. The
# blind re-read of 2026-09-07 could not have caught it, because it re-reads
# the cited line and the cited line does say 8,000. A wrong number in the
# refusing direction while it stood; an exemption to sign now that it does
# not.
# 196 -> 201 on 2026-09-08, and all five are the same sentence in five
# different chapters of Oregon City's Title 17: "Minimum lot area: None."
# MUC-1, MUC-2, MUD, C and WFDD each print it, each on its own line, each
# in the district's own dimensional-standards section. This is the safest
# shape an exemption comes in -- the cell is printed, the code is answering
# the question, and the answer is that it does not measure this. It is
# counted here with the dangerous ones because the ledger cannot tell them
# apart and should not try: a person signs every one.
# 189 -> 196 on 2026-09-08, all seven from unincorporated Clackamas Table
# 315-4, and they are the safe shape of this value rather than the
# dangerous one: every cell is printed and every one of them prints a word
# meaning no standard. Three are "Maximum Building Height: None" in PMD,
# MR-1 and MR-2 -- three districts with no height ceiling at all, in a
# table whose VA column prints 45. Two are "Minimum Building Separation:
# None" in MR-1 and MR-2. Two are VA's "Minimum Rear Setback: None" and
# "Minimum Side Setback: None". None of the seven is a standard we could
# not read; each is a standard the county declines to state, which is the
# only thing exempt: true may ever mean.
# 174 -> 175 on 2026-09-01: the Village zone's combined side yard. Its base
# had been a 10 derived from two printed 5 ft yards, and no line of 4.125 says
# ten, so the base became exempt and note 15's 15 ft kept its band. An
# exemption is the one value form that can only ever produce a false GREEN, so
# it is counted rather than assumed -- see the module docstring.
#
# 175 -> 176 on 2026-09-02: Portland IR's MAXIMUM front setback, and this one
# arrived by a route the other 175 did not -- not a cell read as pointing away,
# but two encoded numbers that together described a zone no building fits in.
# IR's minimum front setback is 1 ft per 2 ft of height, 13 ft for the pod,
# against a flat 10 ft maximum. Table 150-2's note [5] -- "for frontages where
# the maximum building setback applies, there is no minimum setback" -- was
# already read onto the minimum and not onto the maximum, and the maximum's own
# row is headed "Street Lot Line, Transit Street or Pedestrian District". So the
# ceiling reaches only the frontage where the floor lifts. The base is now
# exempt with the 10 kept as an on_transit_street variant. Counted here like any
# other exemption because the danger is identical whatever produced it: an
# exemption is the corpus saying a standard does not apply, and if that reading
# is wrong the screen greens a lot the city would refuse.
#
# 176 -> 178 on 2026-09-02, both Gresham, and both a correction rather than a
# new reading. Table 4.0130 G.1's townhouse row prints seven cells across the
# residential districts -- 16 / 16 / 16 / None / None / 16 / None -- and 16 had
# been carried across all six of the encoded ones. TLDR and MDR-12 print None,
# so their unit-lots street frontage is now exempt. Two more exemptions to sign,
# which is the price of the correction; the row directly below in the same table
# was read this way from the start, so the shape was already understood here.
#
# 178 -> 183 the same day, same city, same check. Table 4.0130 B's Townhouse
# row prints None in all seven columns and five districts had encoded a lot
# size of 0 against it. Zero is a standard a lot can be measured against;
# None is the code declining to measure. The screen treats the two the same --
# every lot clears a minimum of zero -- so no verdict moves, and they are
# counted here anyway, because an exemption is a claim a person has to sign and
# five of them just came into existence.

LAKE_OSWEGO = "or/clackamas/lake-oswego"


@pytest.fixture(scope="module")
def rows():
    return survey()


def test_the_ledger_sees_every_exemption_in_the_corpus(rows) -> None:
    assert counts(rows) == EXPECTED
    assert len(rows) == sum(EXPECTED.values())


def test_no_citation_in_this_corpus_points_at_a_footnote_marker(rows) -> None:
    """The one count that stays at zero.

    A citation resolving to ``[2]`` and nothing else is a pointer to a
    pointer. Every one of Lake Oswego's density exemptions was one: the note
    one line below states "Duplexes, triplexes, quadplexes, and cottage
    clusters are exempt from maximum density standards", in as many words, and
    no reviewer signing the card could have seen it. Seven values and five
    ``quadplex_allowed`` variants cited the marker line; the fix was to widen
    the span by one line, which is also how R-W was already written.

    Nothing else in the corpus does this, so the floor is zero rather than a
    number to be walked down.
    """
    marked = [r for r in rows if r.verdict == "marker"]
    assert marked == [], [r.label for r in marked]


def test_lake_oswego_cites_the_note_rather_than_the_number_beside_it(rows) -> None:
    """The fix, from the reader's end: open any of those citations now and the
    exemption is in the text."""
    lo = [r for r in rows if r.layer == LAKE_OSWEGO and r.field == "max_density_du_per_acre"]
    stated = [r for r in lo if r.verdict == "stated"]

    assert len(lo) == 10, [r.label for r in lo]
    assert len(stated) == 8, [r.label for r in lo if r.verdict != "stated"]
    # Against the store rather than the row's own text, which is trimmed to
    # something a terminal can print and drops the sentence past 300 chars.
    store = ProvenanceStore()
    for row in stated:
        assert "exempt from maximum density" in store.quote(row.quote), row.label


def test_the_two_that_are_not_stated_are_cells_holding_an_em_dash(rows) -> None:
    """R-2 and R-6 carry no footnote marker at all. Their Maximum (units/acre)
    cell is an em dash, which is how these tables print "no standard here" --
    real evidence, and evidence no regular expression can tell apart from an
    extraction that dropped a number. Counted in its own bucket rather than
    waved through or reported as broken."""
    dashes = {r.zone for r in rows if r.verdict == "dash"}

    assert dashes == {"R-2", "R-6"}
    for row in (r for r in rows if r.verdict == "dash"):
        assert row.layer == LAKE_OSWEGO
        assert row.field == "max_density_du_per_acre"


def test_a_layer_reports_only_its_own(rows) -> None:
    lo = exemptions(load_rules()[LAKE_OSWEGO])

    assert {r.layer for r in lo} == {LAKE_OSWEGO}
    assert len(lo) == len([r for r in rows if r.layer == LAKE_OSWEGO])


# --- the classifier -----------------------------------------------------


@pytest.mark.parametrize(
    "text,want",
    [
        ("None", "stated"),
        ("There is no required minimum lot size for development of land", "stated"),
        ("Quadplexes are exempt from maximum density standards.", "stated"),
        ("This subsection does not apply to middle housing.", "stated"),
        ("DLA is not the minimum lot area required per dwelling unit.", "stated"),
        ("This subsection applies only to properties in the Historic District.", "stated"),
        ("Single Detached,     1.0     0.7     NA     NA", "stated"),
        ("Townhome maximum density (units per net acre)   17.4 du/net acre", "numeric"),
        ("[2]", "marker"),
        ("[2],[3]", "marker"),
        ("(4)", "marker"),
        ("—", "dash"),
        ("Development standards for the district.", "silent"),
    ],
)
def test_the_classifier_reads_a_line_the_way_a_reviewer_would(text, want) -> None:
    assert verdict(text) == want


def test_a_span_takes_the_worst_line_in_it_and_stated_answers_for_the_rest() -> None:
    """One line stating the exemption settles the span -- that is a reviewer
    finding the answer. Failing that, a printed figure outranks a dash,
    because a figure is the one that could be a standard nobody noticed."""
    assert verdict("Maximum (units/acre)\n[2]\nQuadplexes are exempt") == "stated"
    assert verdict("Maximum (units/acre)\n17.4 du/net acre\n—") == "numeric"
    assert verdict("Maximum (units/acre)\n—") == "dash"
    assert ORDER.index("numeric") < ORDER.index("dash")


def test_a_cell_holding_a_bare_number_is_the_cell_and_not_a_marker() -> None:
    """The marker pattern requires brackets, and the requirement is load
    bearing. Without it "7,000" and "55" read as footnote references, which
    would have put forty-odd of Lake Oswego's, Milwaukie's and Fairview's
    perfectly good dimensional citations into the bucket reserved for
    citations that point at nothing."""
    assert verdict("7,000") == "numeric"
    assert verdict("55") == "numeric"
    assert verdict("15") == "numeric"


def test_na_is_matched_on_its_case_because_the_case_is_the_signal() -> None:
    """Gresham prints NA for four of seven districts on its floor area ratio
    row. A case-insensitive match for it would take the "na" out of half the
    words in a paragraph -- "national", "internal", "ordinance" -- and close
    every silent row in the corpus by accident."""
    assert verdict("Single Detached,   1.0   NA") == "stated"
    assert verdict("The national standard for internal ordinance drafting") == "silent"


def test_a_standard_is_not_an_exemption_however_negative_it_sounds() -> None:
    """The near misses, kept out on purpose. Each of these removes nothing."""
    for line in (
        "Residential density shall not exceed 45 units per acre.",
        "Buildings shall cover no more than 75 percent of each lot.",
        "The minimum density shall be no less than 20 units per net acre.",
    ):
        assert verdict(line) == "numeric", line
