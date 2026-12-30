"""The refusal ledger, and why a count is the assertion worth making.

A refusal is a reading -- somebody opened the code, understood a standard and
decided it does not reach this building. Nothing can check that automatically
and nothing here tries. What can be checked is that the set is *known*: that
adding a refusal is a deliberate act with a number attached, rather than a
sentence of prose in a notes field that no ledger will ever revisit.

The motivating case is pinned at the bottom. A test docstring declared Table
4.0430's setback rows unreadable and therefore unencodable; four of the seven
columns were encoded from those exact lines afterwards, by somebody who had
never seen the refusal, and it sat there reading like a live constraint. That
is what an uncounted decision looks like weeks later.
"""

from __future__ import annotations

import pytest

from flats.encode.refusals import FLOOR, Refusal, _spans, refusals
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

#: Per source, as of 2026-08-21. These numbers are meant to move -- what they
#: are not meant to do is move quietly. A refusal added without a line here is
#: a reading nobody signed off on; a refusal removed without one is a reading
#: somebody overturned without saying so.
#: Comments went 45 -> 68 on 2026-08-27, twenty-three in one reading, and it
#: is the largest single move this ledger has recorded. The driveway family
#: was encoded across eight layers and every one of them came with sentences
#: that could not be: alley-first access rules in Gresham, driveway spacing
#: off a street classification nothing measures in Oregon City, a ten-foot
#: stall setback in Clackamas that turns out to govern cottage clusters, and
#: -- the one worth reading -- Happy Valley LDC 16.43.030.E.4, which sets
#: parking back from a street by "the same distance as the required building
#: setbacks" and prints only the loose ten-foot floor. Encoding ten would have
#: put half the real standard in the file in the permissive direction, so the
#: number went in the prose instead and this ledger counts it.
#:
#: A jump this size is the thing to be suspicious of. What makes it honest is
#: that the values landed in the same commit: 23 refusals against 21 encoded
#: values across the same eight files, which is a reading, not a retreat.
#:
#: 68 -> 67 on 2026-08-27, and it is the first time this count has gone DOWN
#: for the right reason. Happy Valley 16.43.030.E.4 was refused because it
#: states its standard by pointing at another one -- "the same distance as the
#: required building setbacks" -- and no carrier could say that. `same_as` now
#: can, so the comment came out and eleven values went in. A refusal ledger
#: whose number only ever rises is measuring reading; one that can fall is
#: measuring what the model cannot yet hold, which is what this is for.
#: 70 -> 74 on 2026-08-27, all four in one layer, and they are what a city
#: with GOOD vehicle standards costs. West Linn states a stall, an aisle, a
#: service drive and both ends of a curb cut -- ten values, more geometry than
#: any layer in this corpus outside Gresham -- and states four more standards
#: in shapes nothing here can hold: curb-cut spacing selected by a street
#: classification no parcel carries, an alley-first access rule that moves the
#: driveway rather than sizing it, grade limits on a driveway centerline and a
#: court floor that do not exist until a plan is drawn, and a clearance
#: envelope beside a one-way drive that is not the pavement the field carries.
#: Ten encoded against four refused is the ratio to watch; it is the same
#: shape as the driveway reading that moved this number to 68, and the same
#: reason. The detailed codes are the ones that refuse the most.
#: 74 -> 81 on 2026-08-29, seven of them Troutdale and the same ratio again:
#: ten encoded values against seven refusals, from a code that regulates
#: parking in two chapters at once. The biggest is the CFEC waiver -- a lot
#: within half a mile of a frequent transit corridor, or in the Town Center
#: Overlay and a quarter mile beyond it, owes ZERO stalls, and both are read
#: off a delineation map no parcel record carries. The rest are the familiar
#: shapes: a second banding of the same requirement keyed on the zone's
#: minimum lot size rather than the lot's; driveway spacing and street
#: classification; the neighbour's setback; compact stalls; on-street credits;
#: and a sentence tying the driveway's width to the approach's, which is a
#: relation between two fields rather than a value in either.
#: 81 -> 88 on 2026-08-29, all seven of them Gladstone, against seven values
#: encoded out of the same chapter -- one refusal per number kept. The largest is the
#: parking mandate exception -- no parking required inside the Town Center
#: boundary, a quarter mile of it, or half a mile of McLoughlin Boulevard, all
#: three read off a map no parcel record carries. Then the side and rear halves
#: of a parking setback whose street half is encoded; the compact-stall table;
#: three loosenings that all subtract from a requirement already met on site;
#: a forward-access rule that stops one stall short of this building; a
#: screening standard the building itself can satisfy; and bicycle parking,
#: which reaches the pod by a parenthetical that overrides a definition.
#: 88 -> 99 on 2026-08-30, all eleven unincorporated Multnomah, against six
#: encoded values -- the first layer in this corpus to refuse nearly twice what
#: it kept out of one reading. Two of them are the side-and-rear halves of two
#: different parking setbacks stated one section apart (a four-inch curb three
#: feet off any lot line, and a five-foot landscaped strip along the same line),
#: and the five-foot one is exactly equal to the smallest side yard in the
#: layer, which is the narrowest margin any refusal here rests on. Then a
#: forward-access rule with no threshold at all; the compact and parallel stall
#: geometries; a rule about what may be paved in a street yard; a setback taken
#: from the NEIGHBOUR's zoning; five reliefs granted at a counter; a fifteen
#: percent landscape share of an undefined "development area"; enclosed storage
#: with no dimension in it; and 48 sq ft of private outdoor space per ground
#: floor unit, which this model cannot hold beside the shared reserve that IS
#: encoded on LR7.
#: 99 -> 103 on 2026-08-30, all four Tualatin. Three are landscaping: a
#: five-foot planted strip around every parking area, a hundred square feet of
#: landscape island at the aisle ends, and thirty percent tree canopy over the
#: court. The fourth is the one that matters -- RML states a ten-foot setback
#: between parking and any lot line and only the street half has a field, so
#: for the first time in this corpus a refusal is NOT inert: RML's side yard
#: is five feet and a court drawn to the envelope would stand five feet closer
#: to each side line than the code allows. Nothing turns on it today because
#: RML holds no lots at all, which is written into the refusal itself.
#: 103 -> 106 on 2026-08-30, all three Wood Village, against six encoded
#: values -- the smallest ratio of refusals to numbers any parking reading in
#: this corpus has produced. The reason is that the city's whole chapter is
#: one table: Table 350-3 states the stall and both aisle widths by parking
#: angle, and Table 350-2 states three setbacks, of which the street one has a
#: field.
#:
#: The first is the familiar side-and-rear pair, and inert here in a way
#: Tualatin's was not -- five feet is exactly the side yard in LR 7.5, MR 2 and
#: MR 4, half of LR 12's ten, and a third of every rear yard, so a court drawn
#: to the envelope already stands where the parking rule wants it.
#:
#: The second is the curb cut, and it is the weaker twin of Clackamas County's
#: Standard Drawing P100: 350.030(D) says access points "shall be the minimum
#: necessary" and curb cuts "shall be designed to established City standards",
#: naming no document at all. At least the county pointed at a drawing.
#:
#: The third is forward access, and unlike Gladstone's it reaches -- the
#: exception is for parking areas of one or two spaces and the pod owes four.
#: The fourth city to state it flat rather than by street class, and the
#: fourth to have no field for it. Satisfied by the typology rather than by
#: anything this layer holds, which is the whole reason it is written down.
#:
#: 107 the same day, and the fourth one is not about parking at all. Storing
#: WVDC 720.030 for the article split put the city's CORNER LOT definition in
#: the store, which is how the tagging ledger noticed it was uncaptured while
#: two zones price a corner at five feet of side yard and five of rear. The
#: definition is now encoded; what is refused is Figure 710-1, the drawing it
#: points at, on the same grounds as Troutdale's -- a figure with no text
#: saying what it adds to a test the words already state completely.
#: 100 -> 101 notes on 2026-09-01, and the extra one is a refusal getting
#: SMALLER rather than a new thing nobody could encode. Happy Valley 16.32/16.34
#: were refused whole on 2026-08-26 because "the binding form is a buildable-area
#: mask, not a number" and "this layer has no overlay mechanism". The screen has
#: one now: both city overlay maps are wired into quadfit as FLAGS, so a lot
#: touching either goes to review. The paragraph rewritten to say so still opens
#: with NOT ENCODED -- the density caps of 16.32.090 and 16.34.050(B) genuinely
#: are not encoded -- so the ledger counts it again, correctly. A count that
#: moves up while the refusal shrinks is the honest reading of a partial lift:
#: this ledger measures how much prose declares a limit, not how much is left.
#: MOVED 104 -> 105 on 2026-09-02: Fairview 19.155, the Village Trail System
#: Plan. Fetched because it was the last hole in a contiguous range -- 19.115.010
#: binds a Village lot to "any other applicable Fairview Village standards in
#: Chapters 19.110 through 19.155" and 19.108 through 19.150 were all stored
#: while the first and last of the range never had been. It states no dimension
#: a lot is measured by. What it does state is an exaction: 19.155.040 makes the
#: developer build the trail across the site before occupancy and 19.155.050
#: makes them dedicate it or pay in lieu, with which lots carry any of it decided
#: by Figure V-10, a map printed after the chapter. Same shape as 19.165.025(M)
#: one entry above -- a complete citation chain that ends in a document this
#: store does not hold.
#:
#: The same session fetched three more Fairview chapters and NONE of them added
#: a refusal, which is worth as much as the one that did. 19.110's Village
#: glossary agrees with the general one on the density denominator, so its
#: conflict clause never fires; its required front porch is exempt by name from
#: both the setback and the coverage limit it would otherwise consume. 19.106's
#: resource corridors are screened by the pipeline overlay rather than refused,
#: and 19.105 turned out to be the floodplain chapter the FEMA carve had been
#: citing without anyone holding it -- now stored, and the carve rests on a
#: quote. Reading a chapter is not the same as refusing one.
#:
#: 113 -> 115 on 2026-09-02, both out of MCC 39.4778-39.4813, the general
#: provisions every one of Multnomah County's three urban low-density articles
#: opens by naming and which nothing had opened back. The block was fetched to
#: close a crossref and it added two refusals of a kind this corpus had not
#: held before. 39.4801 states a height limit as a formula against the distance
#: to the NORTHERN lot line, so the side of the building it constrains is
#: decided by a compass rather than by a named lot line, and no value form here
#: can say that; 39.4806's mandatory relief from the side, rear and front yards
#: is the other half of the same rule and is refused with it. 39.4782(E) widens
#: a yard "to provide for street widening" where the abutting street is
#: narrower than its TSP classification asks, which is a tightening standard
#: that states no quantity and rests on a fact nothing measures.
#:
#: Worth being exact about the direction: fetching that block also CLOSED five
#: sections without refusing anything -- the access rule, the eave and porch
#: projections, the parking redirect into a chapter already stored, conditional
#: use lot sizing and the unsewered site plan. A read that costs two refusals
#: and settles five sections is the ledger working, not the corpus decaying.
#: 120 -> 124 comments on 2026-09-07, all four from the blind second reading of
#: every cited number in the corpus -- 1,902 passages read by a reader who was
#: shown the page, the zone and the standard and NOT the number we hold. It
#: found three of a kind and one of its own.
#:
#: The three: Gladstone's garage entrance setback in R-7.2, R-5 and the R-10
#: placeholder, each quoting a cottage cluster's garage door WIDTH maximum --
#: "must not exceed 20 feet in width" -- as though it were a setback. A whole
#: chapter grep for "garage" turns up five more sentences and not one of them
#: sets a garage back from anything, so the value came out. Oregon City had the
#: identical misread against the identical sentence and is NOT in this count,
#: because that city does print a real garage setback row: the citation moved
#: onto it and picked up the alley exception it had been hiding. Same error,
#: two different endings, and only the one that ends in a refusal is counted.
#:
#: The fourth is the one worth reading. Troutdale MU-3 states "Middle housing
#: dwelling units shall have a minimum building height of twenty-five (25)
#: feet" -- the only standard in this corpus a pod could fail by being too
#: SHORT, aimed by name at this building, in a zone that permits it. There is
#: no field for a height floor; `max_height_ft` is a ceiling and nothing sits
#: opposite it. The catalog pod clears it by one foot, on a height the catalog
#: itself marks as not taken from a drawing set. A refusal is the honest place
#: for that until the model grows somewhere to put it.
#:
#: 124 -> 127 on the same day, from the second half of the same reading. Two
#: more shapes, and both are an exception that had been standing in for a rule:
#:
#: Gresham's four downtown districts each carried a party-wall zero quoted from
#: a table cell that reads "Common (Townhouse): 0". Two things put that cell out
#: of reach and either would do it alone -- the row it sits in extends Townhouse
#: only to DRL-1 and DRL-2, and the cell is labelled for the townhouse half of a
#: row whose other half is ours. GDC 3.0100 settles which half: "Middle housing
#: quadplex units that have been divided onto individual lots through a Middle
#: Housing Land Division are considered a quadplex", so no plat moves this pod
#: into a townhouse row. That reading was already written down three times in
#: the same file, under DMU, DEM and DCL; the four setback cells had simply
#: never been held to it. Four values came out and the ledger counts two,
#: because the argument reads differently in two pairs -- DRL-1 and DRL-2 are
#: in the row and not in the cell, DCC and DTM are in neither -- and identical
#: text in one layer is one refusal here by design. Pleasant Valley keeps its
#: bare `attached_wall` zero and is right to: there the Common Wall column sits
#: in the quadplex row itself.
#:
#: The third is Fairview VA, where 19.125.040.D offers a MENU -- "either zero
#: feet or 10 feet or 15 feet" -- and the file held 20, which is not on it. The
#: 20 is the next sentence's Halsey Street exception. It stays as the strictest
#: reading on the page, and what is refused is the condition underneath it: no
#: registered condition marks a parcel as adjacent to a named street, and the
#: one thing of that shape, `north_of_marine_drive`, was written for a single
#: boundary in a different city.
#:
#: 127 -> 128 the same day, from the missed-standard queue rather than the
#: second reading, and it is a shape this model has no room for. Portland
#: 33.120.283.E.1.a states the garage entrance setback in RM2, RM3, RM4 and RX
#: as a forbidden BAND: "the garage entrance must be either 5 feet or closer to
#: the street lot line, or 18 feet or farther from the street lot line." Not a
#: floor with an exception -- two permitted zones with a gap between them, and
#: which one a garage takes is the architect's choice rather than any fact
#: about the site or the pod. A value here is one threshold with variants hung
#: off facts, so the far branch is held and the near one is written down.
#: notes 105 -> 107 on 2026-09-08, and both came in with Oregon City R-2 --
#: which is the honest way this number is supposed to move. Encoding a district
#: does not only add values; it adds the standards in that district's table
#: that this model has no room for, and R-2's block says so out loud. The two
#: are the table's garage setback row ("20 feet from ROW, except 5 feet from
#: alley"), left out on the same-day ruling that the pod parks in a rear court
#: and has no garage, and a block covering 17.12.060 (the Thimble Creek Concept
#: Plan Area supersedes the district inside one geography, the same treatment
#: 17.16.155 already gets for R-5) together with 17.12.050.C (an
#: affordable-housing density bonus reaching only projects of five or more
#: units, so it cannot help a fourplex). The rest of R-2's block -- the three
#: table notes -- reads as ruled rather than refused, because those rulings
#: live in the footnote file.
#:
#: Worth saying because the direction is counter-intuitive: closing a zone gap
#: RAISES this count. A district nobody encoded refuses nothing.
#:
#: comments 130 -> 133 on 2026-09-09, and the net of three is four added and
#: one RETIRED, which is the first time a row has left this ledger for the
#: right reason. The four:
#:
#:   or/_state, two. OAR 660-046-0220(2)(d)'s height parity rule -- a Large
#:   City may not hold middle housing to a lower ceiling than a detached house
#:   in the same zone -- can only ever raise a limit, so the conservative
#:   default declines it; and (3)(b)'s 20-foot cap on a townhouse minimum
#:   street frontage, with (3)(a)'s average minimum lot size beside it, are
#:   both standards about a townhouse subdivision rather than a pod on a lot.
#:
#:   Wilsonville, two, and both are the same refusal to guess. One is the
#:   split-path question underneath the 15 percent landscaping default; the
#:   other is TC, where a four-column table would have to be picked from to
#:   move a zone whose quadplex_allowed is false and which therefore no screen
#:   ever reaches. Inventing a number to fill a cell nobody reads is how the
#:   invented numbers of the provenance audit got there.
#:
#: The retirement is Portland's: 33.120.240.B.2's required COMMON area used to
#: be refused because the model had nowhere to put a per-site area that turns
#: off above 20,000 square feet, and on 2026-09-09 it was encoded instead. A
#: refusal that leaves because the model grew is the only kind worth
#: celebrating, and it is why this count is asserted rather than floored.
#:
#: notes 120 -> 122 and comments 133 -> 135 later on 2026-09-09, all four rows
#: in unincorporated Clackamas and all four the residue of encoding ZDO
#: 1005.02(E) as `orientation_constraint: axis_required` in PMD, MR-1 and MR-2.
#: Reading a section to encode one sentence of it is how this ledger grows
#: fastest, and the growth is the honest part: the encoding took the half of
#: the subsection a field can hold and this records the half it cannot.
#:
#:   The two comments are deduplicated across three zone blocks, which is why
#:   three insertions produce two rows. One is the ceiling hiding inside a
#:   percentage: "50 percent of the street frontage ... shall have buildings
#:   located at the minimum front setback line" is also a cap on frontage,
#:   because one pod is one building and can cover half a frontage only up to
#:   twice its own width. No field holds a building's share of a frontage --
#:   `min_frontage_ft` and `parking_area_max_frontage_pct` are the nearest and
#:   neither is it -- and this is the SECOND county to leave the same hole,
#:   Gresham 7.0420(J)(1)(a) being the first. The other is 1005.02(E)(1),
#:   which buys a 20-foot front setback with pedestrian amenities in it: a
#:   relaxation, declined by the conservative default.
#:
#:   One note is Subsection (H), cited by the same Table 315-4 cell as (E),
#:   which reaches buildings "located at a major transit stop" and turns on a
#:   200-foot radius. That is a site fact nothing measures, so it joins the
#:   unmeasured list rather than a value.
#:
#:   The last note is the one worth reading twice, because it is not a
#:   dimension at all. ZDO 845.01(3) prohibits a quadplex outright in the
#:   Floodplain Management District -- and A FLAT PROHIBITION STATES NO
#:   MEASUREMENT, SO NO MEASUREMENT-BASED LEDGER CAN EVER SURFACE IT. All four
#:   reading queues are built from sentences that state a number; 845.02 and
#:   845.04 each raised a card and 845.01(3) raised none, though it is the
#:   strongest of the three. It stays unencoded because the district's own
#:   chapter is not in this store, because `in_floodplain` is registered in
#:   conditions.py and used by nothing, and because capping `quadplex_allowed`
#:   on an unmeasured fact would send every lot in thirteen zones to UNKNOWN,
#:   which is its own change and not a footnote to this one.
#:
#: notes 122 -> 123 the same day, and this one is the reason the sentence above
#: is written in capitals. Asking "how many prohibitions are invisible to these
#: queues" directly -- a scan for prohibition grammar across the whole corpus,
#: 697 sentences, 19 of them naming a housing type this pod could be -- turned
#: up a SECOND unrecorded one, in the largest land base in the corpus. PCC
#: 33.110.240.E: "Triplexes and fourplexes are prohibited on lots that do not
#: have frontage on a maintained street", with narrow exceptions for a private
#: street or a pedestrian connection that reaches one, and "Payment in lieu of
#: street improvements does not satisfy this requirement" closing the escape.
#: It reaches every R zone this corpus encodes a fourplex into.
#:
#: Everything MEASURABLE in 33.110.240 is already quoted by portland.yaml --
#: Table 110-7's lot areas, the outdoor area, the 25-foot accessory ceiling --
#: so the section is fully cited, raised no card in any of the four queues, and
#: the one sentence in it that can refuse this building outright was never put
#: in front of anybody. Two counties, two codes, same blind spot.
#:
#: The other seventeen are accounted for and none is a new hole: Wilsonville
#: RN already carries `quadplex_allowed: false` from the Frog Pond West
#: sentence (encoded conservatively across all three neighbourhoods, since
#: nothing published says which one a lot is in); Happy Valley's child-lot
#: prohibition is ruled in the footnote ledger; the rest are townhouse access
#: rules, middle-housing land divisions, and one about outdoor storage.
# 272 -> 285 comments: Tigard (below) merged after Cornelius.
# 285 -> 281 on 2026-10-02: Tualatin's perimeter and islands, Gladstone's and
# Multnomah's side-and-rear strips encoded (parking_lot_line_buffer_ft,
# parking_island_sqft_per_space).
# 134 -> 135 notes and 281 -> 282 comments on 2026-10-07: Canby (FOLLOWUPS 53),
# whose refused zones (R-1, C-1, C-2, C-M, M-1, M-2) and unencoded Downtown
# Canby Overlay sub-area are each declared in the layer.
# 135 -> 148 notes on 2026-10-08 (zone gaps, FOLLOWUPS 52a): NOT ENCODED decisions written
# with the Gladstone, Tualatin, Milwaukie, West Linn and Clackamas zones encoded that day.
# 148 -> 149 notes on 2026-10-09: Clackamas uninc HDR (RED BY RULING; its bearing-plane
# setbacks stay unencoded).
# 284 -> 285 comments on 2026-10-10: Oregon City 16.12.035.F (one approach per two
# townhouses) recorded as NOT ENCODED and OVERRIDDEN by OAR 660-046-0225(1)(c) and the
# Large Cities Model Code (FOLLOWUPS 24, branch flats/driveway-state-law).
# 285 -> 287 comments on 2026-10-10: Cornelius (two lots per shared driveway, not
# state-overridden, no colour to move) and Durham 7.12.9 (paired front driveways, an option
# the pod does not use), both from the FOLLOWUPS 24 driveway sweep.
# 287 -> 286 comments on 2026-10-10: Washington County's right-of-way dedication
# (CDC 302-2.14 C(1)) is encoded now (`row_to_centerline_*_ft`, FOLLOWUPS 67), so its
# NOT ENCODED comment is replaced by the rule.
# 286 -> 287 comments on 2026-10-14 (FOLLOWUPS 77): Sherwood's and King City's
# right-of-way refusals are replaced by the rule (16.106.030 D, 16.80.060 A); Tigard
# 18.210.030.A.1 (TSP widths not held) and Beaverton 60.55.10.5 (no width stated) are
# recorded as NOT ENCODED, and Sherwood's 16.106.020 B street improvements likewise.
# 154 -> 157 notes and 285 -> 286 comments on 2026-10-19, the townhouse-lots merge
# (FOLLOWUPS 93 + 85): notes arrive on Troutdale HDR and MU-1 (the 8.130.C townhouse
# design standards, read and NOT ENCODED), Fairview VTH and Milwaukie SMU, and leave
# Milwaukie NMU (now encoded); one Fairview comment arrives.
# 287 -> 286 comments on 2026-10-23 (oc-driveway-preempt merge, FOLLOWUPS 24): Oregon
# City 16.12.035.F is encoded (driveway_units_per_approach = 2) with the state override
# on top, so its NOT ENCODED comment becomes ENCODED AND OVERRIDDEN.
# 286 -> 287 comments on 2026-10-31 (east-hillsboro-r24, FOLLOWUPS 138): county R-24's
# East Hillsboro overlay states that Hillsboro's 12.50.210 usable open space is NOT
# ENCODED on the three MR-2 lots, as in Hillsboro's own MR-2.
# 288 -> 287 comments on 2026-11-04 (hillsboro-active-streets round 2, FOLLOWUPS 147):
# MU-VTC's minimum FAR (Table 12.24.360-1, 0.4 / 0.5) is encoded, held on the
# 12.65.150.A doubt, so its NOT ENCODED comment goes.
# 2026-11-06 (FOLLOWUPS 146): comments +3, West Linn, Clackamas and Washington County side-yard strips.
# 2026-11-07 (rescreen-1110): both together, 288 - 1 + 3 = 290.
# 290 -> 292 comments on 2026-11-08 (FOLLOWUPS 105 round 3): Canby 16.41.060 and Gladstone 17.76
# were fetched and read, so their crossref rulings became READ AND NOT ENCODED comments (+2);
# Tigard's S-3 refusal is encoded (-1) and its 18.420.050 ruling became a comment (+1).
# 165 -> 164 notes on 2026-11-09 (FOLLOWUPS 52): Clackamas SCMU's note no longer refuses the
# front setback; Map 1005-1 is read and the front window (10-15 ft) is encoded.
# 292 -> 294 comments on 2026-11-09 (FOLLOWUPS 105 round 4): West Linn Chapters 42 and 28 were
# fetched and read, so their `fetch` crossref rulings became one READ AND NOT ENCODED block with two
# NOT ENCODED readings (vision triangles, river protection).
# 292 -> 293 comments on 2026-11-09 (pagecheck-findings): Wilsonville OTR's garage line is
# the design book's (4 ft behind the front building line), which no field holds as printed,
# so 4.113's 20 ft came out and a NOT ENCODED comment went in.
# 293 -> 294 comments on 2026-11-09 (pagecheck-findings): Gresham Downtown's 4.1152 S13(a)(ii)
# 15-foot townhouse-lot frontage gate is NOT ENCODED with the reading written down (it
# conditions the front-access path the rear court does not take; unit-lot minimum is 16).
# rel6 2026-11-09: notes 164 (FOLLOWUPS 52); comments 292 + 2 (FOLLOWUPS 105 round 4,
# flats/crossref-follow-3) + 2 (FOLLOWUPS 112, flats/pagecheck-findings) = 296.
# 2026-11-10 (flats/pdx-drift, FOLLOWUPS 165): notes 164 -> 163. The 11/1/26 reprint puts
# CI1 household living under RM1's standards (33.150.200), so CI1 no longer carries its own
# "NOT ENCODED, on purpose: Maps 150-1 through 150-5" note; CI2 and IR keep theirs.
# 296 -> 297 comments on 2026-11-10 (rel7 add-ons, flats/roof-ban): Wood Village LR 7.5/LR 12/MR 2/MR 4
# roof pitch -- 210.375 C(1) / 220.355 C(1) (a development set behind another dwelling) NOT ENCODED.
# 297 -> 298 comments on 2026-11-11 (flats/roof-rereads, FOLLOWUPS 181(b)): Tualatin's new
# roof_design_elements_min default -- 73A.020(2)(b) (a facade behind another dwelling) NOT ENCODED.
# 298 -> 300 comments on 2026-11-13 (flats/crossref-5, FOLLOWUPS 105 round 5): Gresham 9.0700
# Future Street Plans, fetched and read; the Manager's reservation/dedication of a mapped future
# street is NOT ENCODED (a decider's condition, and no future-street map is held), written twice
# on the declaration's comment block.
# 300 -> 302 comments on 2026-11-19 (rel11 assembly, counted on the merged branch):
# -1 flats/commercial-fixes (FOLLOWUPS 203): Beaverton's two "NOT ENCODED: minimum FAR" comments are
# encoded (Table 20.20.15 row B.1) and one new comment refuses the Cooper Mountain / CM zones' FAR;
# +1 flats/overlay-fixes-a (FOLLOWUPS 204): Portland 33.480's scenic standards that nothing measures;
# +2 flats/gladstone-fixes (FOLLOWUPS 204 / 205): the two 2026-11-18 Gladstone reading blocks (17.58, 17.50).
# The 2026-08 narrative above that ZDO 845.01(3) "stays unencoded" is history: it is held since
# flats/clackamas-fixes (quadfit clackamas_fmd carve, ruling 2026-11-18-clackamas-flood-ban-red).
# 163 -> 164 notes on 2026-11-28 (rel12 assembly): flats/step-setbacks (FOLLOWUPS 214) fetched
# Gresham 9.0900 and moved the 9.0901 dangling-reference ruling into a READ AND NOT ENCODED note
# (9.0901(B), projections above the maximum height).
# 164 -> 161 notes and 302 -> 307 comments on 2026-11-28 (rel12 second batch, counted on
# the merged branch): +2 comments flats/credit-milwaukie-vegetation (R-MD/R-HD 40% front-yard
# planting and the R-HD usable-recreation half, both NOT ENCODED); +3 comments
# flats/credit-clack-1009 (ZDO 1009 SCMU recreation cap, the SHD/RCHDR recreation facility,
# the townhouse relief); +1 comment flats/credit-west-linn-38030 (38.030 B, the TSP widths);
# flats/credit-beaverton-cm's S8 tract comment +1, then -1 when rel12 held the tract form
# (qualified_by cooper_mountain_open_space_tract); flats/credit-text-bugs -2 notes, -1 comment
# (three stale "not encoded" lines removed); flats/credit-oregon-city-thimble -1 note (the
# R-5 header no longer calls 17.10.070 not encoded); flats/credit-pdx-narrow-cm 4 in, 4 out.
# 303 -> 302 comments on 2026-11-28 (flats/hbo-whvs, FOLLOWUPS 222): Witch Hazel Village South
# 12.68.520.E is now encoded too, its boundary (Figure 12.68.020-A) held as the drawn
# whvs_plan_district, so the city yaml's "NOT ENCODED" WHVS comment is gone.
# 302 -> 303 comments on 2026-11-28 (FOLLOWUPS 222, Hillsboro PUD-only parking court, Steph
# "Red"): South Hillsboro 12.65.520.G is encoded, and the city yaml's plan-district comment
# records Witch Hazel Village South 12.68.520.E, the same sentence, as NOT ENCODED because no
# WHVS boundary (Figure 12.68.020-A) is held.
# 307 -> 308 -> 307 comments on 2026-11-28 (rel13): flats/credit-washco-hbo-reads +1, then
# flats/hbo-whvs -1 (both above).
# 302 -> 304 comments on 2026-11-28 (flats/wash-bvt-chapters, FOLLOWUPS 222): the two reading
# blocks for the newly held chapters -- Washington County CDC 379's District B quarry review (no
# District A/B map held or published) and Beaverton BDC 60.37's Cooper Mountain Resource Overlay
# standards (the overlay touches no green; the Title 13 stand-in flags what it covers).
# 307 -> 309 comments on 2026-11-28 (rel13 merge of flats/wash-bvt-chapters, the +2 above).
# 302 -> 303 comments on 2026-11-28 (flats/pdx-overlay-chapters, FOLLOWUPS 222): Portland 33.475's
# 50 ft river setback of the g* and r* overlays, read and not encoded as a figure (it touches
# YELLOW lots only). The Title 17 driveway note is rewritten in place (17.28.110 now held), one row still.
# 309 -> 310 comments on 2026-11-28 (rel13 merge of flats/pdx-overlay-chapters, the +1 above).
# 314 -> 315 -> 314 comments on 2026-11-29 (flats/clack-dedicate-229, FOLLOWUPS 229): Clackamas
# Roadway Standards 160.4(a)'s 8 ft public utility easement along every front lot line was first
# recorded as read and not encoded, then encoded the same day (easements.yaml, on the coordinator's
# word), so the comment went.
# 314 -> 313 comments on 2026-11-29 (flats/mult-docs-232, FOLLOWUPS 232): unincorporated
# Multnomah's 39.4782(E) street-widening yard is no longer refused but HELD -- every LR and
# MR-4 street yard carries qualified_by multco_street_widening_unmeasured (the lot YELLOW,
# flagged by name). MR-4's 39.4910(F) note went 161 -> 162 -> 161 the same day for the same
# reason.
# 161 -> 162 notes on 2026-11-29 (flats/docs-b1-232, FOLLOWUPS 232): the Wood Village "READ AND NOT
# ENCODED" paragraph (210/220.340-.350, 730, 235.4xx, 420) -- every item in it is a relief or a rule
# that cannot tighten what is held.
# 314 -> 315 comments on 2026-11-29 (flats/mil-wl-read): Milwaukie's NOT ENCODED block for the
# rest of 19.700 and PWS Section 5 (frontage work in the right-of-way, 5.0015, 5.0093, 19.708.5-.6,
# the 5.0082 100 ft spacing parity rules out).
# 314 -> 313 comments on 2026-11-29 (flats/bvt-street-type): Beaverton's 70.15.15.1 crossref note
# no longer says "not traced" -- the Street Typology Diagram is traced (street-typology.geojson).
# 314 -> 316 comments on 2026-11-29 (flats/pws-gw): Gresham A5.501 note 2's 4 feet, read and not
# encoded because it is inert by arithmetic; Wilsonville 4.177(.02)C, reopened and not encoded
# while the TSP is not held.
# 316 -> 315 comments on 2026-11-29 (flats/pws-gw, second pass): Wilsonville 4.177(.02)C.1 and C.3
# are now encoded from the TSP drawings (drawn: true), so that card no longer refuses.
# Merged in the rel15 pack (2026-11-29), each lane counted from the same base (161 notes, 314
# comments): hv-trace notes +1; comments mult-docs -1, mil-wl-read +1, bvt-street-type -1,
# pws-gw +1, docs-b1/docs-b2/crossref-6 and the rest as their own comments above say. The test's
# own count on the merged corpus is 162 notes and 315 comments.
# 315 -> 314 comments on 2026-11-30 (flats/street-class-41, FOLLOWUPS 41): Tualatin's "NOT
# ENCODED: front_lot_line_through" block is gone -- 31.060's Front Lot Line definition is encoded
# as `shortest` with Map 8-1's classes (street-class.geojson).
# 314 -> 317 comments on 2026-11-30 (flats/through-drive-8): Estacada, Sandy and Sherwood each
# record their through lot's front as read and NOT ENCODED (no front_lot_line_through value
# holds EMC 16.08.010's "frontage", SDC 17.10's unnamed front, or SZCDC 16.60.010's access street).
# 162 -> 163 notes on 2026-11-30 (flats/credit-crossref-fetch): Milwaukie 19.905, Conditional
# Uses, fetched and read; it holds no standard for the pod and is recorded READ AND NOT ENCODED.
# Both sides on 2026-11-30 (rel16 pack round 2): notes 163 (crossref-fetch), comments 317
# (street-class-41 + through-drive-8). Re-checked against the merged tree at the end of round 2.
# 315 -> 316 comments on 2026-11-30 (flats/dedicate-sandy-glad): Gladstone's 17.50.020 crossref
# ruling went stale when Chapter 17.50 was fetched for the road dedication; its reasoning moved
# into a READ AND NOT ENCODED comment beside the chapter's code entry (with 17.50.020(6)'s walkway).
# Summed 2026-11-30 (rel16 pack round 2, +dedicate-sandy-glad); recomputed on the merged tree at the end.
# 162 -> 161 notes and 315 -> 314 comments on 2026-11-30 (flats/cards-clack-2): Oregon City MUC-2's
# note no longer refuses 17.29.060.G.3 (encoded as setback_street_side_max_ft), and West Linn's
# comment no longer refuses 54.020(B)(3)(h)'s street strip (encoded as parking_street_setback_ft).
# Summed 2026-11-30 (rel16 pack round 2, +cards-clack-2); recomputed on the merged tree at the end.
# 317 -> 316 comments on 2026-12-03 (flats/fg-222-rest, FOLLOWUPS 222): West Linn's 38.030 B
# comment no longer refuses the TSP widths -- Exhibits 6-9 are read (each constrained half-width
# within the 25 ft held) and the lines they cannot measure are held (MEASURE-ROW-WIDTH-UNREAD).
# 162 -> 161 notes on 2026-12-05 (flats/cov-mult, FOLLOWUPS 222): Multnomah MR4's note no longer
# refuses 39.4990(K) (the LR-line yard, held in lot_line_buffers.yaml).
# 316 -> 315 comments on 2026-12-05 (coverage wave 1, cov-clack-a): West Linn's stale
# refusal of 48.060(C)/(D) curb cut spacing now points at driveway_spacing.yaml, where it
# has been encoded since the street-class layer arrived; it refuses nothing now.
# 316 -> 317 comments on 2026-12-05 (flats/glad-sight-240, FOLLOWUPS 240): Estacada R-2's new
# block records what 16.20.040 holds that does not bind the pod (the 7,500 sq ft conversion
# minimum, the garage-door front, the bedroom-window side, the corner rear, the side PUE).
# 2026-12-05 coverage pack (rel17): cov-mult notes -1; comments 316 -1 (cov-clack-a) +1
# (glad-sight-240) = 316, checked on the merged tree.
# 316 -> 318 comments on 2026-12-05 (rel17 coverage pack): two crossref rulings went stale when
# their documents came into the store (West Linn "Public Works Standards", pwds.5-street-requirements;
# Washington "430-46", cdc.430-46.flag-lot) and moved to READ AND NOT ENCODED comments, as Gresham's
# did on 2026-08-20 (test_crossrefs::test_and_no_layer_in_the_corpus_carries_one).
# 316 -> 315 comments on 2026-12-05 (flats/wash-gaps-2, coverage wave 1): Durham's comment no longer
# refuses DDC 7.2, the Flood Management Area -- 7.2.11's floodway is the fema_floodway carve (a Durham
# coverage row added) and the fringe limbs stay YELLOW under 2026-10-06-fema-fringe-stays-yellow.
# rel17 coverage pack, after wash-gaps-2 (2026-12-05): 318 - 1 (Durham DDC 7.2) = 317 comments,
# notes 161 (wash-gaps-2 sat on cov-wash, before cov-mult's -1), checked on the merged tree.
# rel17 third pack (2026-12-05): 317 -> 318 comments, holds-misc c36e6608d -- Washington County
# CDC 408 fetched and read, its four crossref rulings (408-6, 408-8.2, 408-9, 408-9.8) moved to
# a READ AND NOT ENCODED comment.
# 161 -> 162 notes, 318 -> 320 comments, 18 -> 20 tests on 2026-12-07 (flats/cards-240-work,
# FOLLOWUPS 240): Lake Oswego's 50.04.001.1 card note records the floor-area formula as not
# encoded (layer off and RED), and test_lake_oswego_zones says so twice where it guards it;
# Wilsonville OTR's comment refuses the 60 percent facade rule (no field) and Cornelius GMU's
# refuses the 40 percent / 20 ft enhanced-setback relief.
# 320 -> 322 comments on 2026-12-07 (rel18 pack, round 1): cards-240-work's +2 (above) and
# crossref-6's +2 summed -- crossref-6 added READ AND NOT ENCODED comments on the Gladstone
# GMC 17.42 code entry and the Washington County CDC 405 code entry. Both lanes moved 318 -> 320
# on their own branches; notes 162 and tests 20 are cards-240-work's alone.
# 322 -> 321 comments on 2026-12-08 (lane state-gaps, FOLLOWUPS 249): the _state.yaml
# "NOT ENCODED ... the boundary around everything in this file" note on OAR
# 660-046-0010(2) is gone because the boundary is now encoded (residential_use).
# 20 -> 21 tests the same day: test_oregon_city_commercial now says Oregon City's own
# parking minimum is not encoded in MUC-1, MUC-2, MUD, C and WFDD (FOLLOWUPS 249 notes).
# 322 -> 323 comments on 2026-12-08 (drive-street-ricap, FOLLOWUPS 86): Portland's comment
# beside parking_alley_backout_ft records RICAP 11 MP5 (back-out pads of one or two stalls) as
# NOT ENCODED, ruled out -- 33.266.130 does not reach the one-lot pod and the change only loosens.
# 2026-12-08 (rel18 round 4): state-gaps -1 and drive-street-ricap +1 summed -> 322.
# 322 -> 323 comments on 2026-12-09 (washco-reread, triage L2): Washington County TO block
# comment records 431-6.2 B(4)(b)'s 10% parking-area landscaping as NOT ENCODED and owed
# (CLEAR-OBJECTIVE GREEN is reachable there; no run-142 lot is GREEN in TO today).
# 323 -> 321 comments on 2026-12-09 (flats/washco-transit-431): the two NOT ENCODED
# comments over Washington County's TO zones (the 411-5 buffer rows, 431-6.2 B(4)(b)) are
# encoded now; the corner and 10% parking standards are held by unmeasured facts instead.
# 322 -> 321 comments on 2026-12-10 (cards-live-wash): Hillsboro's "NOT ENCODED: J.1" comment
# (12.50.130 J.1, the setback from a narrow alley's centreline) is gone because J.1 is now held
# on the drawn plan (flats/geom/plan_clearances.py).
# 322 -> 321 comments on 2026-12-10 (flats/cards-live-clack): Clackamas County's "NOT ENCODED:
# the strip's street half" (now parking_street_setback_ft) and Milwaukie's "NOT ENCODED:
# 12.16.040.B.4" (now driveway_lot_line.yaml) are gone; Portland's 33.475 note keeps "Not encoded as
# a figure" and Milwaukie's history line says the old note recorded it as NOT ENCODED.
# 2026-12-10 (rulings-1210 merge): washco-transit-431, cards-live-wash and cards-live-clack each
# -1 from 322, summed -> 319.
# 322 -> 323 comments on 2026-12-09 (clackamas-small-cards, triage 247-23): Estacada C-1's
# comment records the 16.28.040 rows that stay unencoded (parking, sidewalks, fences,
# drive-through, the 16.28.050 exceptions) -- none sets a yard, height or lot figure.
# 2026-12-11 (rulings-1211 merge): clackamas-small-cards +1 on 319 -> 320.
# 322 -> 323 comments on 2026-12-09 (molalla-encode, FOLLOWUPS 53(b)): Molalla's
# new layer and its refusal blocks.
# 2026-12-11 (rel19 pack): molalla +1 on 320 -> 321.
# 322 -> 324 comments on 2026-12-09 (forest-grove-encode): Forest Grove's layer records two
# NOT ENCODED comments -- the list of standards read and ruled out (the parking aisle drawn
# only in figures, among others) and the parking aisle note beside it.
# 2026-12-11 (rel19 pack): forest-grove +2 on 321 -> 323.
# 2026-12-11 (rel19 pack, FOLLOWUPS 260): Wilsonville's "split plat is the open question ...
# Not encoded either way" comment is gone -- the 4.113 25 percent is now encoded with the
# state override on top: 323 -> 322.
# 322 -> 323 comments on 2026-12-13 (parallel-read-92): Oregon City's 17.52.030.D.1 parallel
# row "READ, NOT ENCODED" -- the stored OCR runs the aisle's digits apart, so the row is left
# on the PARKING-PARALLEL-UNREAD flag until a clean copy is stored.
# 2026-12-13 (parking-strips-36 + parking-chapters-36b, FOLLOWUPS 36): Troutdale's stale
# "NOT ENCODED: 9.095(A)" comment is gone (-1, already encoded) and Sherwood's "READ AND NOT
# ENCODED" comment over 16.92 Landscaping is new (+1): 322 -> 321 -> 322.
# 2026-12-13 (rel20 pack): parallel-read-92 (+1) with parking-strips-36/-36b (-1 +1): 323.
# 323 -> 324 comments on 2026-12-21 (state-cutover-r27, FOLLOWUPS 249): the state layer's parity
# note records that the townhouse-row parity on the split-plat path is not encoded; the city's own
# figure stands there, the cautious side.
# 162 -> 163 notes on 2026-12-23 (FOLLOWUPS 398): Happy Valley MURM's note lists the townhouse
# density, minimum densities and stepped heights left out of a zone that cannot be GREEN.
# 324 -> 325 comments on 2026-12-30 (state-cutover-r42): the state sources note says Division 47
# (Oregon Homes, adopted as LCDD 13-2026) is not encoded.
EXPECTED ={"notes": 163, "comments": 325, "tests": 22}
# 21 -> 22 tests on 2026-12-23 (FOLLOWUPS 356): test_lot_table.py quotes the old table's "city not encoded".
# 312 -> 314 comments on 2026-11-29 (rel14 pack): rel14-a's +2 and rel14-c's +2 summed.
# 311 -> 312 comments on 2026-11-29 (rel14-a): Fairview RM/TOZ's comment records Table
# 19.30.030.A row 2's overlay maximum lot size (4,500 sq ft) as not encoded -- no field holds it.
# 310 -> 311 comments on 2026-11-29 (rel14-a, FOLLOWUPS 232): Estacada's comment records the
# high-sill side setback (16.32.040 and the zone chapters) as read and not encoded.
# 310 -> 312 comments on 2026-11-29 (flats/rel14-c, FOLLOWUPS 232): Durham's 3.1.3
# flag-lot NOT ENCODED note, and Tigard's 18.920 turnaround NOT ENCODED now its own
# block.
# 164 -> 165 notes and 286 -> 287 comments on 2026-10-29 (chunk 5, Steph's go on Tualatin,
# Gladstone, Troutdale; Canby's floor-area minimum): Canby C-1 and Tualatin CO each gain a note
# recording their townhouse path / greenway reduction as not encoded, and Gladstone R-5's note no
# longer refuses the Town Center (traced and encoded); Gladstone C-2's comment refuses 17.21.040(2)'s
# upper-floor rule along Portland Avenue (held open by the 2026-10-09 ruling). Gladstone's
# parking exception and Troutdale's CFEC waiver each stay one refusal, narrowed to the half not drawn.
# 165 -> 164 notes and 287 -> 286 comments on 2026-10-29 (chunk 5, looser rules): Troutdale
# HDR's note no longer refuses 9.035's parking waiver and 3.235.C.5.a's ten-foot rear (both
# encoded), and King City's Kingston Terrace comment no longer refuses the corner-lot front
# relief to 8 (encoded as a corner_lot variant).
# 163 -> 165 notes on 2026-10-29 (chunk 5, Gresham DCC and DTM townhouses): each note records
# the townhouse row's maximum front setback as not encoded, as the plex row's is not.
# 162 -> 163 notes and 286 -> 287 comments on 2026-10-29 (FOLLOWUPS 109 chunk 5): Tigard
# MUC's comment records Bridgeport's 20 ft height floor, 50-an-acre ceiling, street-side
# maximum and arterial frontage share as read and NOT ENCODED; Estacada D's note records the
# Lakeshore Trail open space as not encoded (outside the opened area).
# 156 -> 157 notes on 2026-10-28 (FOLLOWUPS 109 chunk 4, Troutdale Town Center): HDR's note
# records 9.035's Town Center parking waiver and 3.235.C.5.a's ten-foot rear against a
# non-residential district as read and not encoded (both could only loosen).
# 157 -> 162 notes the same day (chunk 4, King City townhouses): R-9, R-12, R-15, R-24 and
# AT each record the porch and alley-garage rows, the corner relief, 16.84.050's design
# rows and the common outdoor alternative as read and not encoded.
# 157 -> 156 notes on 2026-10-28 (FOLLOWUPS 109 chunk 4): Gresham DCL's note recorded its
# 60-unit density ceiling as not encoded because the use was barred; the townhouse form is
# open now and the ceiling is encoded.
# 286 -> 287 comments on 2026-10-22 (gresham-corner): Rockwood 7.0512(A)(2) S3.b-c, the
# 60 ft of building at a corner, binds neither of the pod's forms (S3 is "All Development",
# which leaves townhouses out, and 7.0502(B) leaves plexes out of 7.0501-7.0512).
# 156 -> 157 notes on 2026-10-22 (design districts chunk 3): Wood Village TC's note
# encodes Table 235-5's ground floor height and records its building frontage row
# (60/60/40 per cent by street type, measured along the block) as not encoded.
# 289 -> 286 comments on 2026-10-21 (FOLLOWUPS 109): the building frontage
# share is encoded -- Beaverton 60.05.15.6 (layer comment), Washington County
# 392-8 and King City 16.114.060 C.4 (the entrance faces the street).
# 157 -> 156 notes on 2026-10-21 (FOLLOWUPS 108): Gresham MDR-24's note no longer
# refuses Table 4.0130 note 2, now encoded as lot_of_record_relief on the zones
# whose row B it marks (Steph's lots-of-record ruling).
# 286 -> 289 comments on 2026-10-20 (FOLLOWUPS 88/89): Gladstone Ord. 1545 and
# Happy Valley 16.44 carry their refusals in comments.
# 286 -> 285 comments on 2026-10-16 (FOLLOWUPS 84 phase 3): Oregon City 17.16.060.E,
# parking behind the facade in mixed-use and commercial zones, is now encoded.
# 153 -> 154 notes on 2026-10-15 (FOLLOWUPS 78): storing PCC 33.700 for
# 33.700.070.F moved the older 33.700.060 covenants ruling into Portland's notes.
# 150 -> 153 notes on 2026-10-14 (FOLLOWUPS 61): Clackamas RTL, CC, C3 and OC
# each record Table 510-2's residential density as not encoded (net acreage
# undefined here; the maximum is one OAR 660-046-0220(2)(b) forbids), and HDR's
# old "Dimensional standards are NOT encoded" went with the bearing it waited on.
# 287 -> 286 comments on 2026-10-14: Hillsboro SCR-MD's 5 ft maximum side setback
# (FOLLOWUPS 80(b)) was read and held as one wall within 5 ft, which the pod
# always meets, so it is a reading, not a refusal.
# 149 -> 148 notes on 2026-10-09: Gladstone C-2's Portland Avenue limitations
# (GMC 17.18.050(3)) were READ AND NOT ENCODED; `along_portland_avenue` now
# measures the lot and qualifies the permission (FOLLOWUPS 52,
# test_portland_avenue).
# 148 -> 150 notes on 2026-10-09: Tualatin RL and RML record the 50 ft Basalt
# Creek Parkway yard as NOT ENCODED and measured to reach no lot (nearest
# Tualatin lot 2,234 ft from the built parkway, 343 ft from a straight course
# for its unbuilt extension; FOLLOWUPS 52). The reading cards that called it
# "corridor geometry" were corrected in the same change.
# 282 -> 283 comments on 2026-10-07: Sandy (FOLLOWUPS 53), whose refused zones are
# declared in the layer; the rest of its NOT ENCODED decisions repeat reasons.
# 283 -> 284 comments on 2026-10-07: Estacada (FOLLOWUPS 53), whose NOT ENCODED
# block sits above its zones.
# 274 -> 272 the same day, two more Cornelius comments turned into encoding
# by Steph's rulings: the solar balance point (18.160) is now
# `solar_shade_limit` in R-7 and R-10, a warning beside the colour ("Green
# with a warning"; first held as a `qualified_by`), and covered
# parking is `parking_covered_required` (test_covered_parking).
# 275 -> 274 later on 2026-10-01: Steph ruled "Yes, charge them" and
# 18.145.010 (B)'s side-and-rear-yard comment became a field,
# `parking_required_yard_prohibited` (test_parking_out_of_yards).
# 250 -> 275 comments on 2026-10-01: Cornelius, the seventh Washington County
# draft, from a worktree. 25 comments, no note or test. They are the CMC
# standards no field or measured fact holds: 18.145.010 (B)'s required
# parking kept out of the side and rear yards (a doubt that can move a
# verdict), 18.145.050's compact stalls and its aisle "of sufficient
# width", 18.145.070's five-foot strips, covered parking in every
# residential zone, 18.150.070 clear vision, 18.143.050 driveway spacing
# and the 100 ft from an intersection, 18.100.070 design features, CWS
# buffers, open space at 20 units, discretionary perimeter strips, the
# affordable-housing bonus, the FP district, 18.05.040 similar uses, the
# through-lot front, parking beside or before the building, the R-7 flag
# pole and in-fill relief, the R-10 townhouse depth, building separation
# in A-2 and CR, the repealed C-1, and setback dedication. Two paragraphs
# run on into the next (the affordable bonus into FP; the dedication
# sentence in the definitions comment), so FP is counted twice. The 25th
# is 18.160's solar balance point, a height limit set by the distance to
# the northern lot line in R-7 and R-10 (a doubt that can move a verdict).
# 135 -> 134 notes and 262 -> 263 comments on 2026-10-01, later: Tigard, on
# Steph's rulings that day. The note was TMU's 12 ft first storey, now held
# as min_ground_story_ft against the pod's stated ground storey ("Yes, 12 ft
# or more"); the storey comment stays, for the first storey's 25 ft and the
# top storey's 18 ft maxima. The new comment is Table 18.805.1's Rowhouse
# maximum lot as a ceiling on each rowhouse's own lot: a rowhouse is a
# state-law townhouse on its own lot ("If it's split lots, then that's our
# answer"), and no field holds a maximum lot area.
# 134 -> 135 notes and 250 -> 262 comments on 2026-10-01: Tigard, a draft
# from a cloud session. The note is TMU's first story of at least 12 ft
# (18.660.080.B), a question for Steph. The twelve comments are the layer's
# refusals: the through-lot front, the 24 ft shared-access ceiling, tandem
# driveways, S-3 parking screening, detached garages, the rowhouse design
# standards, vision clearance, 18.920 driveway spacing, River Terrace, front
# setback averaging, the storey height and 18.805.030.B's lot shape (new
# and reconfigured lots only; found by the step-10 prohibition grep).
#
# 133 -> 134 notes on 2026-10-01: Happy Valley FU-10's dimensions are encoded
# now the state path opens the zone, and its density row ("One unit for each
# 10 acres") is declared NOT ENCODED beside them.
#
#
# 252 -> 250 comments on 2026-09-30, evening: the distance to a MAX station
# is measured (flats.geom.transit), so Hillsboro's beyond-1,300-ft rows --
# SCR-DNC's 9 du/na and SCC-SC's 36 du/na ceiling -- are encoded as bands.
#
#
# 255 -> 252 comments on 2026-09-30, later: two fields now hold what the
# Washington drafts could only describe -- Sherwood's driveways at most half
# the frontage (driveway_max_frontage_pct) and Durham's 5 ft walk beside the
# access way (driveway_walkway_ft) -- and Sherwood's alley-as-front doubt is
# settled by its own Alley definition ("typically abutting to the rear").
#
# 256 -> 255 comments on 2026-09-30: Steph adopted Table 266-4's 20 ft aisle
# for Portland ("Use 20 for Portland"), so the "NOT ENCODED: an aisle width"
# comment is now the note on an encoded value.
#
# 134 -> 133 notes and 260 -> 256 comments on 2026-09-29, night: Steph's
# answers to the first five Washington city questions retired five "NOT
# ENCODED" doubts in the drafts. Hillsboro's story count ("2 1/2 stories" is
# now held as 25 ft through the `stories` form), SCC-DT's surface parking
# (now the zone's refusal, 12.50.350 D.1, in the layer comment, the zone
# comment and the zone's note), and the county's transit-oriented side and
# rear yards (now exempt: a table that states no minimum sets none).
#
# 129 -> 128 comments on 2026-09-29: a FIELD arrived. Portland RF's comment
# "NOT ENCODED, in the row below it: the minimum DIMENSION, 12 ft. by 12 ft.
# ... That is a shape test and this registry holds an area" is now held as
# `open_space_min_dimension_ft` on RF through R2.5 and read by the screen's
# `_outdoor_shape` (FOLLOWUPS 7(b), `flats/tests/test_outdoor_shape.py`).
# On this branch that is 413 -> 412 (comments 261 -> 260), a second merge
# of main into the Washington drafts the same day.
#
# 411 -> 413 on 2026-09-29, a merge: main's FOLLOWUPS 6(i) (Tualatin and
# Fairview's residential districts say nothing of which end of a through lot
# is the front; both are screened at the worse end) added 2 comments while
# the Washington County drafts below were being written on their own branch.
#
# 393 -> 411 on 2026-09-29, later again: Durham, the sixth Washington County
# draft from the same cloud session. 18 comments, no note or test. They are
# the Development Code's standards no field or measured fact holds: the
# stalls and aisles Chapter 3 never states, 3.7.1.6's additional 5-foot
# pedestrian way beside a drive, the rest of 3.7.1.7 (the apron 5 feet from
# the neighbour and 100 feet from a curb return), 3.7.1.1's 50-foot vehicle
# access, 7.12.9's rear parking on unit lots, 3.1.1's city-wide density
# average, 3.1.6 projections, 3.1.7 vision clearance, the 3.1.8/3.1.9 open
# space waiver, 3.7.3 and 8.9.2.8 dedication, 3.7.6 to 3.7.9 bicycle
# parking, 3.9 streets and 3.10 traffic study, Chapter 5 trees, 7.2 flood,
# 2.17's accessory structures, 7.5's manufactured-home standards (found
# reading Chapter 7 in step 10; the pod is not chassis-built), the 2021
# handout's reading of SDR's "20 feet from the corner" as a distance from
# the lot's corner (no field holds one), and 7.12.5's spacing between
# townhouse sets.
#
# 379 -> 393 on 2026-09-29, later again: King City, the fifth Washington
# County draft from the same cloud session. 14 comments, no note or test.
# They are Kingston Terrace's standards no field or measured fact holds:
# the no-backing rule of 16.114.130 C.4.e, the compact stalls of C.9.b,
# Table 16.114-12's vehicle access rows (none for a fourplex), the
# 16.144.030 A.2 twenty-foot visual clearance at intersections, the
# 16.80.060 A setback from a short right-of-way and 16.80.060 B's
# projections, the 16.82 unlisted-use list, the porch, garage, street-side
# and alley rows of Table 16.114-4 and its note 14, the neighbourhood-wide
# unit targets of Table 16.114-3, the 16.114.060 design standards, and
# 16.114.120 streets and dedication. The unlisted-use paragraph is counted
# twice: the projections paragraph before it runs on into it.
#
# 367 -> 379 on 2026-09-29, later again: Sherwood, the fourth Washington
# County draft from the same cloud session. 12 comments, no note or test.
# They are the code's standards no field or measured fact holds: the alley
# as a front lot line, the CFEC parking relief near transit (16.94.020 A),
# the driveways' 50 percent share of frontage and their spacing (16.14.030
# A.2, A.4, A.5.b), the Sufficient Infrastructure report a middle housing
# permit needs (16.12.030 B.3), the 60 percent garage width of 16.14.010,
# the side elevation planes and garage orientation of 16.68.030 B.2 and
# C, the cul-de-sac lot width note, the 16.58 clear vision area, the 16.68
# infill relaxations, 16.106 right-of-way dedication, and 16.50 projections.
#
# 341 -> 367 on 2026-09-29, later again: Beaverton, the third Washington
# County draft from the same cloud session. 21 comments and 5 notes, no
# test. The comments are the Development Code's standards no field or
# measured fact holds: minimum FAR (Multiple Use, Cooper Mountain,
# Chapter 70), frontage occupancy (60.05.15.6.A), the minimum-density
# rounding, the design standards-or-guidelines choice (60.05.11.3), garage
# setbacks, the 60.05.60 middle housing design rules, unit lots, the 10.32
# overlays, the 20.25.10.1.B gross-site-area relief and the transit-distance
# density alternatives, the cul-de-sac frontage share, the 12-by-12 common
# open space square, the Cooper Mountain Nature Park setback, the NS
# district's 50 percent residential share, Chapter 70's S5.c and street-side
# maximums, and the UPAA annexation note's lot coverage clause. The overlay
# paragraph is counted twice: the unit-lot paragraph before it ends "not
# encoded as variants", and that window runs on into it. The notes are the zone summaries of NS (the 50
# percent share), SC-MU, SC-HDR and SC-S (the lower density beyond 400 feet
# of a light rail platform) and RC-OT (Figure 70.15.10.2.3's alternative
# 18 units an acre).
#
# 287 -> 341 on 2026-09-29, later the same day: Hillsboro, the second
# Washington County draft from the same cloud session. 46 comments, 7 notes
# and 1 test. The comments are the Community Development Code's standards
# that no field or measured fact holds: minimum FAR and front property line
# coverage in the mixed-use and urban-center zones, lot coverage stated as a
# floor area (gsf), maximum side setbacks and maximum lot sizes, the
# corner-lot and substandard right-of-way setback rows, the 12.50.140 C
# height transition, the 2 1/2-story count, 12.40.104's middle-housing
# coverage bonus, stall and aisle dimensions, SCC-DT's in-structure parking
# rule and figure-drawn front setback, the plan districts (12.61 to 12.68),
# and the density bands that collapse against a held floor. The notes are
# the zone summaries saying so (MU-VTC's plan-area density, SCC-DT's
# figure-drawn height, R-6's table misprinted "SR-6"). The test is the
# Hillsboro test module's own docstring: four map codes "ruled, not
# encoded".
#
# 284 -> 287 on 2026-09-29, the same layer: the prohibition grep (rulebook
# step 10) turned up three North Bethany rules the district blocks had not
# said out loud -- 390-20's facade and siding standards, 390-22.1's window
# and roof-equipment rules, and 390-18.5 / 390-19.2 A, which prohibit
# development in a mapped Natural Features Buffer and driveways at the
# subarea's rural edge. All three are comments on the North Bethany block.
#
# 266 -> 284 on 2026-09-29: unincorporated Washington County, a draft layer
# from a cloud session, and every one of the eighteen is a comment. Eleven are
# layer-wide: things the county code states and no field or measured fact
# holds (porch yards, yards measured from a sidewalk easement, right-of-way
# dedication, the 419-1 height step-down, airport heights and the airport
# approach-zone prohibition, the 430-37 future-development plan, the eleven
# Community Plans, the Bonny Slope West overlay, a parking maximum with no
# row for four units, driveway spacing by road class). Seven sit on the
# transit-oriented and mixed-use districts: a Middle Housing height that
# needs "does not abut R-5 or R-6", minimum FAR, the unstored Section 431
# design standards, frontage occupancy, the 392-9 facade standards, the
# plaza-and-open-space density ranges and the per-dwelling outdoor area.
# The last of those was first written with the marker at the END of its
# paragraph and rendered as a stub carrying the next paragraph's text --
# the trap the "lead with the marker" note above describes. Moving it to the
# front fixed it without moving the count.
#
# 267 -> 266 on 2026-09-20: a DOCUMENT arrived. One refusal LEFT, Wood
# Village's header paragraph on the O (Open Space) zone, which had said the
# zone was "not encoded and is not a gap in the reading" because WVDC 260.200
# names Table 260-1 three times and the publisher served the table as an
# image the store could not read. The publisher files the table under the
# next leaf, 260.210, and that page holds it as text (fetched with
# `allow_thin`, since five of its 142 lines carry a section number). Fourteen
# rows and no residential category, so O is now a use-gate refusal
# (`quadplex_allowed: false` quoting 260.210.txt#L62,L64-L81) and the header
# records the encoding where it recorded the refusal. The other 99 codes the
# September 2026 map carried were ruled the same day without touching this
# count: 51 more use-gate refusals are zone blocks, not NOT-ENCODED notes,
# and the 48 `zone_rulings` entries are a ledger this census does not read.
#
# 268 -> 267 on 2026-09-16: a FORM arrived. One refusal LEFT, Wilsonville's
# header paragraph "NOT ENCODED: on a lot over 10,000 sq ft the corner-lot
# street side setback is 20 percent of the lot width with a ten-foot floor
# (4.113(.02)A.2). That is a function of the lot, not a number" -- the one
# refusal in the corpus whose every gate was measured (corner, area, width)
# and whose only missing piece was a place to put a share of the lot's own
# width. `pct_of_lot_width` with a `floor_ft` on a variant is that place
# (`flats/tests/test_lot_width_share.py`), worked out on the lot at
# resolution and refused where the width is unmeasured; the eight zones that
# take their setbacks from 4.113(.02) carry it under `corner_lot` and two
# bands, lot_sqft over 10,000 and lot_width_ft under 100. The header now
# records the encoding where it recorded the refusal.
#
# 270 -> 268 on 2026-09-15, evening, and this time no fact arrived -- a FIELD
# did. Two refusals LEFT, the same clause in two copies of one chapter: the
# SIDE half of PCC 33.110.220.D.9 / 33.120.220.B.3.g, "No side, rear, or
# garage entrance setback is required from a lot line abutting an alley",
# refused beside the rear half on Portland RF and the county's R10 since
# 2026-09-13 because `setback_side_ft` is one number for both side lines and
# an exemption on it switched by `alley_at_side` would have waived the far
# side yard too. The fact was measured all along; what the model lacked was
# a place to put a rule about ONE side line. `setback_alley_side_ft` is that
# place -- the side setback on the one side lot line abutting an alley, the
# way `setback_street_side_ft` is the one on a street -- and it is held as a
# plain exemption on the seventeen zones that hold the other two halves. The
# envelope (`flats.geom.envelope`) reads it for the alley edge alone.
#
# 274 -> 270 on 2026-09-15, afternoon, and once again a fact arrived. Five
# refusals LEFT, all one row: Happy Valley's "Lots fronting on cul-de-sac"
# street frontage, refused in a comment beside the interior number on all
# seven of its residential zones (three of them, R-10/R-8.5/R-7, share one
# window and counted once) for the one reason a looser row should be --
# "whether a lot fronts a cul-de-sac is not a fact this screen measures".
# quadfit's s4 measures it now (`fronts_cul_de_sac`: the front chords on one
# circle of a turnaround's radius, turning toward the street, with a street
# ending inside it; `flats.geom.culdesac` reads it), and the row is held as a
# variant switched by the fact, on those seven and on Wilsonville's PDR3,
# PDR4 and RN. One ARRIVED in the same file: the other half of Wilsonville
# Table 8A note J, no frontage at all "when the lot fronts on an approved,
# platted private drive", which the RN comment had declined without the
# marker ("Neither relief is encoded") and now states as the refusal it is.
# Nothing here measures a platted private drive.
#
# 276 -> 274 on 2026-09-13, late evening, and the count moved in both
# directions on one day for a second time. Four refusals LEFT, all the same
# sentence in four codes -- "access shall be taken from the alley" in Portland
# 33.266.120.C.3, Gresham 7.0420(B)(1), West Linn 48.025(B)(3)(a) and the
# Wilsonville Village Zone's 4.125(.05)(B) -- and every one of them had been
# refused for one stated reason, that `abuts_alley` was "a registered site
# fact nothing computes". quadfit's s4 computes it now, so the four became
# `parking_alley_access_required`. Two ARRIVED in the same files: the SIDE
# half of Portland's alley waiver ("No side, rear, or garage entrance setback
# is required from a lot line abutting an alley"), refused on the RF and the
# county R10 rows the day its rear half was encoded, because `setback_side_ft`
# is one number for both side lines and a waiver on it would drop the far yard
# too. The rear half had been the same refusal since 2026-09-07 and it closed
# the way this ledger says a refusal should: by the fact arriving, not by the
# reason being forgotten.
#
# 275 -> 276 on 2026-09-10, and it is the first time the ledger has been asked
# to record a field ARRIVING. Four refusals left and five came in, which is
# what the module's own docstring means by a count that moves both ways.
#
# The four that left were all the same standard, and they left because it is
# now storable: `min_building_height_ft` and `min_building_height_stories`
# were registered, so Troutdale MU-3's comment and Oregon City's MUC-2, MUD
# and WFDD zone notes stopped being refusals and became values. That is the
# only reason a refusal should ever disappear.
#
# The five that arrived are the rest of the corpus survey done in the same
# pass, and every one of them is refused on SCOPE rather than for want of a
# field -- which is the stronger kind, and only available because somebody
# read the applicability sentence:
#
#   Clackamas ZDO 1005.09's twenty feet applies in the mapped Fuller Road
#   Station Community, which is a site fact nothing measures.
#   Milwaukie 19.304.5.B.2.b's twenty-five feet is in the DOWNTOWN chapter
#   and the quadplex zones here are R-HD and R-MD.
#   Wilsonville Table CC-4's thirty feet -- the one number in the corpus a
#   catalogued pod would FAIL -- is the Coffee Creek INDUSTRIAL overlay.
#   Gresham's live floor is Table 4.1521.G in VC-SW, an unencoded zone, so
#   it is a zone gap and not a field gap. (Its Table 4.0430 footnote 18,
#   which looked live in two encoded districts, is scoped to TOWNHOUSES.)
#   Oregon City NC's 17.24.050.D.2 writes "whichever is less", a third form
#   of the sentence the value model has no shape for, in a district whose
#   use gate already refuses this building.
#
# Two of those five were phrased without the marker when they were first
# written and were counted by nothing, which is the under-reporting direction
# this module says it does not want. They now say the words.
#
# 258 -> 267 on 2026-09-08, later still, and every one of the nine is Oregon
# City's non-residential side. Nine notes, no comments, which is itself the
# finding: these are not one block header standing over a family of related
# refusals, they are nine separate readings of nine separate paragraphs.
#
# Three shapes, and only one of them is a hole in this model:
#
#   Exempted by the code itself (3). MUC-1's five-foot maximum front yard
#   and its 17.4 units-per-acre minimum density, and MUD's maximum front
#   setback, are all switched off by the same sentence in three different
#   chapters -- "standalone residential development of fewer than five
#   units" -- and this pod is four. Nothing is missing; the standard does
#   not reach us.
#
#   Out of scope (2). MUC-2's minimum FAR of 0.25 and MUD's of 0.30/0.5 are
#   refused because 17.29.070.A and 17.34.080.A say in their own words what
#   minimum FARs reach: "all nonresidential and mixed-use building
#   development". A standalone quadplex is neither. Refusing on scope is
#   stronger than refusing for want of a field, and it is worth the extra
#   reading every time it is available.
#
#   No field, three of which cannot bite and one of which can (4). Three
#   minimum building heights -- MUC-2, MUD, WFDD, all "twenty-five feet or
#   two stories" -- have nowhere to go in this registry and it does not
#   matter: the pod is two storeys at twenty-six feet and clears both limbs
#   of all three. WFDD's minimum FAR of 1.0 is the one that bites, because
#   Chapter 17.35 states no scope limit of its own and so the exemption the
#   other two districts hand us is absent here. Four lots, and the honest
#   place to record that is a refusal rather than a silence.
#
#   Plus MUC-2's twenty-foot cap on the CORNER side setback: a maximum
#   street-side setback, which no field in the registry is shaped for.
#
# 252 -> 258 on 2026-09-08, and the note above about direction is exactly
# why: unincorporated Clackamas gained five districts, and six refusals it
# could not have carried while those districts were absent.
#
# Four are notes. PMD, MR-1, MR-2 and VA each decline the district land
# area Table 315-4 prints for them -- 3,630, 3,630, 2,420 and 1,500 square
# feet per dwelling unit, which ZDO 1012.04(A) waives in nine named
# districts and not in these. The county states a lot area per dwelling
# unit; this model holds one density field and it is in units per acre.
# 43,560 / 3,630 = 12 is arithmetic we would be doing, and the column
# ledger refused it in those words before this suite ever saw it.
#
# Two are comments, and they are one block header counted twice, because
# the refusal has two independent reasons and each is stated as its own
# refusal: the missing field above, and OAR 660-046-0220(2)(b), which
# forbids applying a density maximum to a quadplex at all. Either alone
# would hold the number out; both are recorded because the state one could
# be repealed and the model one could be fixed, and the day either happens
# the other still has to be answered.

#: STILL 115 on 2026-09-03, and the flat number hides a swap worth more than
#: most movements on this list. Clackamas County's drive aisle closed -- a
#: person opened Standard Drawing P100 and read 24 feet at 90 degrees off the
#: sheet -- and the same block opened a new refusal in its place: the 45, 60
#: and parallel rows printed beside it.
#:
#: The two are not the same shape and that is the point of recording both. The
#: aisle was unreachable: the chain of authority was complete, terminated in a
#: picture, and no reader here could follow it, which is why it cost 17,486
#: lots and a month. The angled rows are reachable and unbuilt -- the numbers
#: are on a sheet we hold, and what is missing is a layout that could use them
#: and a field registry that could say which angle a value belongs to.
#: `parking_aisle_two_way_ft` is one field, not four.
#:
#: A ledger that counted only closures would have reported this as -1 and
#: called the county finished. It is not finished; it is usable, which is a
#: different claim and a smaller one.

#: 115 -> 116 later on 2026-09-03, by Gladstone 17.25.110, and it is the second
#: time this corpus has refused the SAME RULE in two jurisdictions for the same
#: reason. A parcel containing a Habitat Conservation Area gets a minimum front,
#: rear and side yard setback of zero -- garages and fire code excepted -- which
#: is Clackamas ZDO 706.11 written for a city that has lots worth the ground.
#:
#: It is not refused for want of a field. `setback_front_ft` and its siblings
#: could hold a zero, and the value form for a conditional standard exists. It
#: is refused because the condition cannot be evaluated: the rule fires on the
#: parcel CONTAINING an HCA, and the only HCA geometry anyone publishes for
#: Gladstone is Metro's regional Title 13 inventory standing in for the map
#: Comprehensive Plan Chapter 6 adopts and the city does not release. The same
#: grade C proxy now flags 51 Gladstone lots into review, and that asymmetry is
#: the whole ruling: a proxy boundary may take ground away, because the cost of
#: being wrong is a lot somebody reads. It may not hand ground back, because the
#: cost of being wrong there is a green.
#:
#: Recorded here rather than in the layer's notes because the reason lives in
#: the data and not in the words -- it reopens the day the adopted HCA Map is
#: published, with no re-reading required.

#: MOVED 2026-09-02 by Oregon City 16.12.035.A note 2, +1 comment, and this
#: one is a refusal a RE-READ produced in a chapter already fetched, already
#: cited and already ruled on twice. Note 2 is one unconditioned sentence --
#: "All driveways, except for shared driveways, shall be placed a minimum of
#: five feet from the property line" -- sitting directly under the spacing
#: table whose every row exempts a quadplex. The exemption is what made the
#: block look settled: the rows above were ruled NOT ENCODED because they do
#: not reach this building, and the sentence below them does. No field holds
#: a driveway's offset from the lot line it runs beside, so it is refused and
#: flagged as a live gap rather than a dismissal.

#: MOVED 2026-09-02 by Fairview 19.165, +1 note, and it is a refusal a FETCH
#: produced rather than one it removed. The chapter was the loudest reference
#: left in that jurisdiction -- twelve mentions, three beside a number with a
#: distance in it -- and reading it answered the flagged question in the boring
#: direction: 19.165.025 P sends driveway approaches straight back to Chapter
#: 19.162, which the layer already held, so the reference stood beside a
#: driveway width by proximity and not by content.
#:
#: What it left behind is worse than what it settled. 19.165.025 M requires
#: additional right-of-way "whenever existing rights-of-way adjacent to or
#: within a tract are of less than standard width", at the time of subdivision
#: OR DEVELOPMENT -- a rule that takes ground off the front of an existing lot.
#: The width lives in the Fairview transportation system plan, which is not
#: part of this code, and 19.165.010 D makes the dedication a condition of
#: approval shown "roughly proportional to the impact". Clackamas County's
#: Standard Drawing P100 in a different costume, and worse: a drawing can be
#: read, a plan nobody holds cannot.

#: MOVED 2026-09-02 by Portland's Title 11, +1 note, and the refusal arrived by
#: DEMOTION rather than by reading. Chapter 11.50, Trees in Development
#: Situations, was the loudest unfetched reference in the corpus -- 33.110.227
#: sends every residential zone there and five more zoning chapters repeat the
#: sentence word for word. It was fetched, read, and ruled `fee_in_lieu`, the
#: tenth crossref outcome and the first that is not about whether a chapter
#: REACHES the building: it reaches, it is full of numbers, and every number
#: discharges in cash.
#:
#: The ruling went stale the hour it was written, because reading a chapter
#: means fetching it and a fetched chapter no longer dangles. So the reasoning
#: moved where the corpus already puts a chapter it has read and declined --
#: the layer's notes, under READ AND NOT ENCODED, beside Gresham's 7.0512 --
#: and this ledger counts it, correctly. The crossref ruling survives only on
#: or/multnomah/_unincorporated, which takes Portland's chapters by reference
#: without holding the documents.
#:
#: MOVED 2026-09-02 by Gresham 7.0420(G)(1)(b), +1 note, and it is the FIRST
#: refusal in this corpus recorded because a rule would give ground BACK. The
#: rear roof-height plane is now derived by the pipeline, and (b) switches the
#: whole plane off for any lot touching the Hillside Geological Risk Area or a
#: Resource Area -- so those lots are screened five feet stricter than the code
#: asks. Refused anyway: there is no condition for "inside an overlay", the
#: envelope is drawn before overlays are measured, and both overlays are carves,
#: so handing five feet back to a lot whose resource area was just subtracted is
#: not obviously the code's arithmetic.
#:
#: It also demonstrated the dedup rule below in the other direction. Written
#: first with "NOT ENCODED" opening the paragraph AND "Not encoded" opening a
#: later sentence, it rendered as TWO rows for one decision. The count moved by
#: two and only one thing had been refused. Lead with the marker, once.
#:
#: MOVED 2026-09-01 by Wilsonville's V and TC, +8 notes, +4 comments, +1 test.
#: The Village Zone is the largest single reading in the corpus and it refuses
#: five things -- the 25 percent open space, the Architectural Pattern Book,
#: the 60 percent building-frontage build-to, the alley-access rule and four
#: garage notes -- against ten encoded values. That ratio is the pattern this
#: ledger keeps finding: the more carefully a code is written, the more of it
#: this model cannot hold.
#:
#: The one test is this ledger doing exactly what its own prose says it does.
#: test_wilsonville_last_notes now asserts that no Town Center ruling still
#: says "the Town Center Zone is not encoded", and quoting the stale phrase in
#: order to forbid it reads to the regex as a refusal. It is a reference, not a
#: decision, and it is counted anyway -- because a ledger that tries to tell
#: the two apart is parsing prose, which this module states plainly it does
#: not do.
#: Two of the sixteen are this file, which quotes the marker while
#: explaining it, and one is a back-reference in test_gresham_rockwood --
#: prose saying a zone *was* not encoded until it was. Left in rather than
#: special-cased, both of them: a ledger that skips one file because the file
#: is inconvenient is a ledger with an exception nobody remembers, and a
#: ledger that tries to tell a refusal from a reference to one is parsing
#: prose, which this module states plainly that it does not do.
#:
#: The two added on 2026-08-22 are test_lake_oswego_commercial_notes, and they
#: are the shape this ledger exists for: the NC zone is readable, it carries
#: 88 of the 93 lots that jurisdiction reports as zone_missing, and it is
#: deliberately not encoded until LOC 50.03.003.2 is fetched. A decision that
#: size should cost a line here.
#:
#: A refusal was added on 2026-08-24 for Portland's parking aisle, withdrawn on
#: 2026-08-25, and REINSTATED on 2026-09-01. That round trip is the ledger
#: working twice. The refusal said 33.266.120 states no aisle, which is true;
#: it was withdrawn because 120.B.1 sends parking in a parking tract to
#: 33.266.130, whose Table 266-4 states one. Following that pointer to the end
#: is what brought it back: 130.B applies "except for residential vehicle areas
#: subject to the standards of 33.266.120", and 33.910 defines a tract as land
#: created by a land DIVISION that is "not a lot". A court on the same lot as
#: its building is not a tract, so on the one-lot plat this screen draws, the
#: table is out of reach and Portland states no aisle after all. Comments 107
#: -> 108. A count that moves both ways is the point of counting.
#:
#: Notes fell 90 -> 89 on 2026-08-25 for the same reason and the worse case.
#: Fairview R-6 refused a maximum FAR because the registry had no floor-area
#: field; ``max_far`` was added afterwards and encoded on that zone and four of
#: its siblings, and the refusal sat on top of the encoded value for weeks
#: reading like a live constraint. This ledger counted it the whole time --
#: counting is not checking, and nothing here can tell a refusal that is still
#: true from one that has been overtaken. What a count buys is that the
#: withdrawal has to be deliberate.
#:
#: Comments went 24 -> 25 on 2026-08-26, in the state layer, and it is the
#: widest refusal in the corpus: OAR 660-046-0010(2)(a) takes lots not zoned
#: for residential use out of Division 46 entirely, and this preemption layer
#: applies its defaults to every zone below it without asking which kind of
#: zone it is. The refusal carries the measurement -- 88 zones where the
#: density exemption cancels something, 26 where the ceiling was a real
#: number, seven of those in zones the rule arguably never reached and all
#: seven prohibiting the pod outright -- because a refusal about scope is
#: worth exactly as much as its evidence that the scope does not currently
#: bite.
#:
#: Notes went 89 -> 90 on 2026-08-26, for Gresham's Clear Vision Area, and it
#: is a refusal of a kind this corpus has not had before. 9.0200 was fetched
#: because eleven district-chapter sentences say "Comply with Section 9.0200",
#: and the section turned out to be two paragraphs that both end "The
#: dimensions of the clear vision area and exceptions are described in the
#: Public Works Standards (6.04)." The constraint is real and corner-specific
#: and there is no number in the land use code to encode. The refusal is not
#: "we read this and it does not bite" but "we read this and the number lives
#: in an engineering manual no jurisdiction file declares" -- a document class
#: the corpus has never taken in. That distinction is why it is recorded
#: rather than quietly dropped.
#:
#: Notes went 90 -> 92 the same day for Happy Valley's 16.32 and 16.34, and
#: those two are the heaviest refusals in the corpus. Both cap density on
#: slope-constrained and resource-constrained land at one or two dwelling
#: units per acre, and development on a conservation slope area -- 25% or
#: steeper over 1,000 contiguous square feet -- is prohibited outright. Four
#: units at two per acre is two acres, so where either overlay reaches, this
#: building is dead. They are refused because the form that binds is a
#: buildable-area mask and not a number: 16.32.045(A) excepts "an activity
#: that avoids conservation slope areas and transition slope areas", so the
#: question is whether the pod fits on the part of the lot under 15%, and no
#: field can say that. Encoding the density figure instead would be wrong in
#: both directions at once. This is the clearest case in the corpus of a
#: refusal that is a work order rather than a dismissal.
#:
#: Comments went 25 -> 31 on 2026-08-26 for Fairview, from the three chapters
#: the cross-reference ledger ordered. Four are in the layer defaults and two
#: are zone-level, and each group is a different kind of decline.
#:
#: 19.162.020(O), Vision Clearance, is the Gresham 9.0200 shape one step
#: worse. It is the qualifier on an exemption this layer encodes -- FMC
#: 19.70.020.A.3 waives the side setback "except that buildings shall conform
#: to the vision clearance standards in Chapter 19.162 FMC" -- and it states a
#: height and no extent: structures over three feet are barred from "'vision
#: clearance areas,' as shown above". 19.13's definition closes the loop by
#: saying the area "means the shaded area as shown on the following figure".
#: Two documents, no number, because the number is a drawing. 19.162.020(L),
#: Driveway Openings, is refused for the opposite reason -- it states two
#: numbers and the registry has nowhere to put either. L.1 gives a quadplex a
#: 10-foot minimum driveway and L.2 gives a four-to-seven-unit development 20.
#: 19.163.030(E)(3)(b) is the same shape once more and the one that costs the
#: most: a parking or maneuvering area adjacent to a building must be separated
#: from it by at least four feet, and where the building is residential
#: ground-floor living space the four feet must be landscaped rather than a
#: raised pathway. A rear court in Fairview is four feet deeper than its stalls
#: and its aisle, and ``min_building_separation_ft`` is building-to-building.
#:
#: The fourth is the largest, and it was added after Steph pointed out that
#: "no minimum" is not the same question as "what applies if we build it" --
#: which this product will. Fairview requires no parking and regulates parking
#: fully, and the rules that do the regulating sit in FMC 19.30, a chapter this
#: file already reads four values out of. 19.30.040(E) bars parking between a
#: building and a public street unless a dwelling screens it or the garages and
#: paving stay under half the frontage; 19.30.040(F)(1) caps all driveway
#: approaches at 32 feet per frontage, the same figure as Clackamas ZDO 845.02
#: because both are the state middle-housing model code; 19.30.050(D) gives the
#: townhouse branch a 12-foot cap on outdoor parking and maneuvering per lot,
#: or sends parking to the rear yard entirely. None of it was written down,
#: because no field could hold it and nothing counts a standard nobody has a
#: field for. It is transcribed into the layer now so the field family, when it
#: is built, is a copy job rather than a re-read.
#:
#: The zone pair, VSF and VMU, are refusals to copy a number sideways.
#: 19.163.030(C) states landscape minimums for six named district types and no
#: village district is among them, because the village article answers
#: landscaping itself: 19.145.070 covers VTH and VA, 19.150.070 covers VO and
#: VC. VSF is tempting because its name ends in Residential; VMU is tempting
#: because Chapter 19.150 is *titled* for it and its landscaping sentence is
#: not. Both are the shape that produces an invented standard.
#:
#: Comments went 31 -> 34 on 2026-08-26, in the state layer, and all three are
#: the tail of OAR 660-046-0220(2)(e) -- the subsection whose (B) this corpus
#: has encoded since Phase 0 and whose (C), (D) and (E) nobody had read. Same
#: lesson as Fairview, one level up: the parking clause was opened for the
#: number it caps and closed again before the sentences that say what a city
#: may do about parking it does not require.
#:
#: (E) is the one that matters and it is a redirect: a Large City "must apply
#: the same off-street parking surfacing, dimensional, landscaping, access,
#: and circulation standards that apply to single-family detached dwellings in
#: the same zone." Every stall width, stall depth and aisle width in this
#: corpus was read from a general parking table, and this sentence says the
#: standards that bind a quadplex are whichever ones bind a house on the same
#: ground. It is the fourth rule in the corpus whose content is a pointer --
#: after Gresham 9.0802(F), Clackamas ZDO 845.02 and the Portland aisle -- and
#: the first that puts a live question over geometry already encoded, in every
#: Large City at once. Refused rather than encoded because no zone here
#: records what its single-family parking standards are; until now nothing
#: asked.
#:
#: (D) and (C) are recorded for the opposite reason: neither binds. (D) says a
#: city may allow but not require a garage or carport, which is the sentence
#: that guarantees the pod's surface stalls are legal, and a guarantee is
#: worth a line. (C) lets a city credit on-street spaces against a
#: requirement, which can only ever help a lot, so leaving it out is the
#: conservative direction and saying so is cheaper than re-deciding it later.
#:
#: Comments went 34 -> 37 the same day for Wilsonville, and they are the first
#: fruit of running the required-versus-regulated question over a city that
#: was already finished. Wilsonville requires no parking and caps none -- both
#: fields read `exempt` since 2026-08-22 -- and Section 4.113(.14) subsection
#: D is titled "Standards applicable to Triplexes and Quadplexes" and regulates
#: the parking anyway: half the street frontage for garages and manoeuvring
#: areas, 32 feet of driveway approach per frontage, and on the townhouse
#: branch a 12-foot cap on outdoor parking and manoeuvring per lot. Twelve feet
#: around a nine-foot stall is a single-file driveway, so on unit lots the
#: court the site-plan generator draws is not a thing Wilsonville permits.
#:
#: The third is an absence rather than a refusal, and it is recorded because
#: absences of this kind are invisible: Chapter 4 dimensions a standard space,
#: a compact space and a motorcycle space, and states no drive-aisle width at
#: all. Holding a stall and no aisle is not the same object as an aisle of
#: zero, and 4.113(.14)D.4.c.ii points at the Public Works Standards, which is
#: the Gresham 9.0200 shape again.
#:
#: Comments went 37 -> 45 on 2026-08-27, and all eight came out of one sweep:
#: reading three cities' parking chapters to answer what parking has to LOOK
#: like, given that we build it whatever a code requires. Milwaukie three,
#: Oregon City two, Happy Valley three. They divide into three shapes, and
#: the shapes are the finding rather than the count.
#:
#: A rule that excludes this building from the standard everyone assumes
#: applies. Milwaukie's aisle table is real, is 22 feet at 90 degrees, and
#: does not reach a quadplex: the purpose paragraph of Section 19.606 excepts
#: middle housing from everything in the section except the quarter-acre
#: parking lot rules. Reading the table without reading the paragraph above it
#: would have put a number in this corpus that Milwaukie does not apply. That
#: is the whole-document-grep rule with a jurisdiction attached.
#:
#: A row whose number is legible and whose UNIT is not. Oregon City's Table
#: 17.52.020 asks a triplex or quadplex for a minimum of "2.00" and a maximum
#: of "4" under a header that says the table's figures are per 1,000 square
#: feet of net leasable area unless otherwise stated -- and the row above it
#: says "per unit" and this one says nothing. Per 1,000 square feet, per unit,
#: or in total are three different buildings, and only the third is lawful
#: under the state cap. Deducing the unit from which reading would survive
#: preemption is an argument, not a citation, so both cells are refused and
#: the state cap governs. This is the first refusal in the corpus about a
#: denominator rather than a number.
#:
#: A placement rule with no field to hold it -- now in its sixth and seventh
#: jurisdiction, and no longer a gap so much as a missing field family. Happy
#: Valley 16.43.030.E.4 sets parking back from a street lot line by the
#: building setback, which in its residential zones bans front-yard parking
#: outright rather than capping it -- LIFTED 2026-08-27, see `same_as` and
#: flats/tests/test_same_as.py; the field family it was waiting on was built,
#: and then the carrier for a standard stated by reference; Oregon City
#: 17.16.060.D caps outdoor
#: parking and manoeuvring at forty feet or half the frontage, whichever is
#: less, and 17.16.040 drops that to twelve feet on townhouse lots; Milwaukie
#: 19.607.1.D allows a quadplex a fourth front-yard space and no more, and
#: 19.505.5.F drops to ten feet on townhouse lots. Every one of them is the
#: state middle housing model code in local words, and the registry has no
#: driveway approach width, share-of-frontage, facade-relative placement or
#: manoeuvring-area width to put any of it in.
#:
#: Comments went 67 -> 70 on 2026-08-27, all three in unincorporated Clackamas
#: and all three from the same read: what parking has to look like on the third
#: largest block of pod-fitting lots in the corpus, 18,662 of them, which lays
#: out nothing today because its aisle is unknown.
#:
#: The aisle refusal is a shape the corpus has not had. It is not that the
#: county is silent -- ZDO 1015.02(A)(4) hands curb length, stall depth and
#: aisle width to the Roadway Standards, whose 320.3(a) hands them on to
#: Standard Drawings P100 and P200. Both sheets are now declared and stored,
#: and each stores three lines, because a CAD sheet's only extractable text is
#: its title block. The chain is complete and it terminates in a picture. The
#: nearest relative is Gresham's Clear Vision Area, where the number lives in
#: an engineering manual nobody declared; here the manual was declared, fetched
#: and read, and the number is still drawn rather than written. The title block
#: is not a total loss -- it names the stall, "(9' x 18')" and "(8.5' x 16')",
#: and that is where this layer's stall geometry now comes from.
#:
#: The second is Table 1015-2 note 2: above 3,500 feet in elevation, covered
#: parking for three or more dwelling units. A roof over four stalls is a
#: second structure competing for the same ground, so it is a fitment standard,
#: and there is no field for whether a stall has a roof and no layer holding a
#: lot's elevation. Recorded because unlike almost everything this corpus
#: refuses on a site fact, the condition is reachable: this jurisdiction runs
#: from the Willamette to Mount Hood.
#:
#: The third is a refusal to write `exempt`. The county caps nothing on a
#: quadplex -- Table 1015-1's Dwellings row defers to 1015-2, and 1015-2 states
#: a maximum only in the note about townhouses -- but `parking_max_per_unit` is
#: left absent rather than exempt, because exempt resolves over the state layer
#: and OAR 660-046-0220's cap is real. Absence inherits; exempt overrides. That
#: distinction has cost this corpus a wrong number before and is worth a line.
#:
#: Worth knowing about this ledger, learned writing those two: the window runs
#: FORWARD from the marker, and rows are deduplicated on the window text. A
#: refusal that puts "NOT ENCODED" at the end of its paragraph renders as a
#: stub, and two stubs in one layer collapse into one row. Both zone refusals
#: were written that way first and the count moved by one instead of two. The
#: cure is prose, not code -- lead with the marker -- but a reviewer who
#: expects a count to move and watches it not move should suspect this first.

#: 116 -> 120 on 2026-09-04, all four out of Milwaukie's Title 12, and the
#: interesting thing about them is where they were. The layer file had said
#: "Milwaukie has no encodable driveway approach width, which is why the field
#: is absent rather than exempt" -- a claim about a city, resting on a reading
#: of one chapter. The width is in MMC 12.16.040.E.3, in the STREETS title, and
#: the zoning title points at that chapter three times without restating it.
#: The width is now encoded and these four are what came with it:
#:
#:   12.16.040.B.4  the apron kept 5 ft off the side property line
#:   12.16.040.B.5.a 45 ft from an intersection, excused on any existing lot
#:                   by the same sentence that asks for it
#:   12.16.040.B.1 / C.3  600 ft and 300 ft accessway spacing, selected by a
#:                   street classification nothing here measures
#:   12.16.040.D.3  every backing movement contained on site, with the
#:                   exception written for single detached uses only
#:
#: B.4 is the one worth watching, because it is the SECOND jurisdiction to
#: refuse this exact rule for this exact reason -- Oregon City 16.12.035.A
#: note 2, above, is the same five feet with the same missing field. Every
#: driveway field in the registry is a width and neither of these is a width.
#: Two independent cities asking for the same thing is what turns "no field
#: holds this" from a note into a design request.
#:
#: Five blocks were written and the count moved by four: the 12.24 refusal and
#: 12.16.040.D.3 sit adjacent in the same layer and dedupe on window text,
#: which is the collapse the paragraph above warns about. Recorded here rather
#: than repaired, since both readings are in the file and only the row count
#: is short.
#:
#: Chapter 12.24 is the fifth: it bans any structure over 3 ft in a sight
#: triangle at every driveway and every corner, says the ban may not be varied,
#: and then sizes the triangle by pointing at the AASHTO green book. A rule
#: with no number in it is not a rule this screen can apply, and no amount of
#: field registry fixes that one.


def test_the_corpus_declares_more_refusals_than_any_ledger_counts() -> None:
    rows = refusals()
    counts = {kind: sum(1 for r in rows if r.kind == kind) for kind in EXPECTED}

    assert counts == EXPECTED
    assert len(rows) == sum(EXPECTED.values())


def test_every_layer_that_refuses_is_named() -> None:
    """Fifteen of the seventeen layers carry at least one, which is the real
    finding: this is not a corner case, it is how the corpus records judgement.
    The two that carry none are the state layer, which holds no zones, and the
    one jurisdiction encoded from a single table."""
    where = {r.where for r in refusals() if r.kind in ("notes", "comments")}
    layers = set(load_rules())

    assert where <= layers | {"or/_state"}
    assert len(where) >= 14


def test_a_refusal_folded_across_a_yaml_line_ending_is_still_found() -> None:
    """Read from the model, not the file. A folded block scalar breaks long
    prose at whatever column it likes, so "not\\nencoded" appears in the file
    and "not encoded" appears in the loaded string. Scanning the file would
    silently under-report, and under-reporting is the one direction this
    subsystem never takes."""
    assert list(_spans("something is not\n   encoded here for a reason")) == [
        "not encoded here for a reason"
    ]


def test_the_window_does_not_stop_at_a_header() -> None:
    """Half the corpus writes "NOT ENCODED, on purpose. (1) ..." and cutting at
    the nearest full stop would report the header and drop the refusal, which
    is a ledger that costs a file-open per row."""
    text = "NOT ENCODED, on purpose. (1) " + "the actual reason goes here. " * 6
    span = next(iter(_spans(text)))

    assert span.startswith("NOT ENCODED, on purpose. (1) the actual reason")
    assert len(span) > FLOOR


def test_a_refusal_carries_where_it_was_found() -> None:
    row = next(r for r in refusals() if r.zone)

    assert row.label == f"{row.where}:{row.zone}"
    assert Refusal("notes", "or/x", None, "t").label == "or/x"


def test_one_layer_can_be_asked_on_its_own() -> None:
    """Test docstrings are dropped when a layer is named, because they belong
    to no layer. Worth stating: the per-layer view is deliberately narrower
    than a filter of the whole."""
    rows = refusals("or/multnomah/gresham")

    assert {r.where for r in rows} == {"or/multnomah/gresham"}
    assert not [r for r in rows if r.kind == "tests"]


def test_the_refusal_that_prompted_this_module_is_gone() -> None:
    """Table 4.0430 was declared unreadable and then read.

    The refusal said its cells "wrap across a dozen lines each and the
    extraction shifts fragments between columns; the setback rows in particular
    cannot be assigned to a district by reading the text." That was true of the
    commercial half of those cells and never true of the Residential sub-cell,
    which RTC, SC and SC-RJ share and which reads identically in all three.

    Nothing detected the contradiction. Four columns were encoded from those
    lines while the sentence still stood."""
    stale = [r for r in refusals() if "guess wearing a citation" in r.text]

    assert stale == []
    gresham = load_rules()["or/multnomah/gresham"]
    for zone in ("RTC", "SC", "SC-RJ", "CMF", "CMU", "CC", "MC"):
        assert "setback_front_ft" in gresham.zones[zone].values, zone
