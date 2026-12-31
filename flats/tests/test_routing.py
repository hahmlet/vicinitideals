"""The redirect ledger, and the one row that proves it works.

This module exists because of a mistake no check in the system could see.
"Portland states no parking aisle width" was read from 33.266.120, encoded,
and shipped -- and 33.266.120.B.1, four lines above the quoted sentence, sends
parking in a parking tract to 33.266.130, which states one. The section was in
a document already fetched, so the cross-reference ledger had nothing to
report; the value had a citation that rendered, so the readiness ladder had
nothing to report; the refusal was counted, so the refusal ledger had nothing
to report. Everything was green and the number was unchecked.

The end of that story, 2026-09-01: following the pointer was right and the
number it produced was wrong anyway. 33.266.130.B applies "except for
residential vehicle areas subject to the standards of 33.266.120", and a tract
is defined by 33.910 as land created by a land DIVISION that is "not a lot" --
so on the one-lot plat this screen draws, the redirect leads to a section that
hands the building straight back. Table 266-4 now lives in a `unit_lots`
variant, the aisle is refused again, and this row is back on OPEN. Nothing
about the ledger changed: it is closed by a citation landing inside the target,
and a citation that only applies on a plat we refuse is not one.

:func:`test_the_ledger_speaks_on_the_state_the_corpus_was_actually_in`
reconstructs that day and asserts this ledger would have spoken. It is the
reason the followed/open split is computed from citations rather than recorded
as a ruling: a ruling channel closes a row when somebody says they read the
section, and that is exactly the sentence that was false.
"""

from __future__ import annotations

import csv

import pytest

from flats.encode.crossrefs import dangling
from flats.encode.routing import (
    _ROUTE,
    Routing,
    _heading_lines,
    _is_followed,
    _spans,
    _within,
    redirects,
    survey,
    write,
)
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def rows() -> list[Routing]:
    return survey()


#: Every redirect the corpus makes, beside a number it uses, pointing at a
#: section nothing was read from -- as of 2026-08-25. Each was read when this
#: ledger was built and each is somebody else's building or a rule that can
#: only loosen. Grouped by the reason, because the reasons repeat:
#:
#: *A bonus we do not claim.* Gresham's 10.1700, six times over. Every one of
#: those sentences removes a MINIMUM density for affordable housing
#: development; the chapter was fetched and read on 2026-08-20 and that
#: layer's notes record it as "a bonus and nothing else".
#:
#: *Somebody else's building.* Multnomah's 39.4753 is UF-20 conditional uses,
#: reached from a farm-use exception in a zone whose minimum lot is twenty
#: acres. Gresham's 4.0330 is industrial development and 4.1414 is commercial
#: use limits. (West Linn's 25.070 -> 25.020, the Willamette Historic
#: District, left on 2026-10-24: cut to one sentence a line, "do not apply"
#: and the matrix in 25.020 are two sentences, and the second hands nothing
#: off.)
#:
#: *A rule that can only loosen.* Lake Oswego's 50.04.003 is Exceptions,
#: Projections and Encroachments, reached from two minimum-density footnotes.
#: Wilsonville's 4.140(.10)C is nonconformity -- about a building that already
#: exists. Portland's 33.140.215 is reached from a footnote reading "Does not
#: apply to lot lines that abut lots in the RX zone", in the employment and
#: industrial chapter.
#:
#: *A rule with no field to hold it.* Clackamas County's ZDO 845.01 states the
#: quadplex minimum lot size this layer reads, and two lines under it hands
#: the rest of middle housing to 845.02 through 845.04. 845.02, Triplexes And
#: Quadplexes, is this building exactly, and it is not somebody else's and it
#: does not only loosen: street-facing windows at 15 percent, entry
#: orientation, driveway entries capped at 32 feet total, and garages and
#: off-street parking barred from between a building and a public street
#: unless a dwelling screens them or they stay under half the frontage. The
#: last two are geometry this screen places. Nothing in the field registry can
#: say where parking sits relative to the street -- Gresham's equivalent rule
#: lives in the site-plan generator as a hard-coded rear-court typology, not
#: as a standard -- so the row stays open on a modelling gap rather than a
#: reading. This one appeared the day `_doc_ids` learned to read a filename
#: that opens with the code's own abbreviation: `zdo.845.txt` claimed no
#: chapter before that, so its own sections read as unfetched and the redirect
#: could not be scored.
#:
#: *A rule read but never cited.* Milwaukie's two arrived 2026-08-27 with
#: Chapter 19.600, and they are the first rows here whose target this corpus
#: HAS opened. MMC 19.607.1 -- the section that dimensions a quadplex's stall
#: at 9 by 18 -- excepts cottage clusters to 19.505.4 and townhouses to
#: 19.505.5, both inside `19.500.supplementary.txt`, which has been in the
#: store since 2026-08-20. 19.505.4 is somebody else's building. 19.505.5 is
#: this building on four unit lots, it was read the same day, and every word
#: of it is transcribed in the layer file: ten feet of outdoor parking and
#: manoeuvring per lot, a twelve-foot garage, two shared accesses for four
#: townhouses, twenty-four feet between them. None of that could be encoded,
#: because the registry holds no manoeuvring-area width and no driveway
#: approach, so no value cites the section and the ledger cannot tell reading
#: from neglect. That is the honest limit of a ledger built on citations, and
#: the row should close by a field appearing rather than by a re-read.
#:
#: *A rule followed all the way, which sent us back.* Portland's 33.266.120 ->
#: 33.266.130 was on the FOLLOWED list below from 2026-08-25 to 2026-09-01, and
#: it came back here for the best possible reason: the section was read to the
#: end. 120.B.1 excepts parking "in a parking tract" and sends it to 130, whose
#: Table 266-4 states the aisle 120 does not. 130.B answers from its own side --
#: the standards apply to all vehicle areas "except for residential vehicle
#: areas subject to the standards of 33.266.120" -- and 33.910 defines a tract
#: as land created by a land DIVISION that is "not a lot". A rear court on the
#: same lot as its building is not a tract, so on `plat: one_lot` the redirect
#: is real and reaches nothing. The corpus now cites Table 266-4 only in a
#: `unit_lots` variant, and a variant for a path this screen refuses may not
#: close a row the base case still has no answer for. That is the rule working
#: twice: it held the row open when nobody had followed the pointer, and it
#: holds it open now that following it produced an exception rather than a
#: number.
#:
#: And back to FOLLOWED on 2026-09-25, by a citation that is not the tract's.
#: `parking_alley_backout_ft` quotes 33.266.130.F.1.b(2) -- 20 ft from the end
#: of a stall to the far side of the alley -- in the base case, applied to the
#: pod by Steph's ruling of 2026-09-13 (the alley is the aisle). The tract
#: redirect still reaches nothing on a one-lot plat; what closed the row is
#: that 130 has now been read for a sentence the base case uses, which is the
#: only thing this ledger asks.
#:
#: A row that is not on this list is the thing to look at. It means a number
#: in use sits beside a sentence handing its standard to a section nobody
#: opened.
#: The Fairview row arrived on 2026-08-27 with the driveway reading, and it is
#: the ledger being literal rather than the ledger finding something. FMC
#: 19.162.020 is a long section and this corpus now cites subsection L of it
#: for the driveway approach; forty lines above, subsection K excepts block
#: length "in the town center commercial district" to FMC 19.65.050, Block
#: layout. A block-perimeter standard in a commercial district is not a
#: standard for this building and never will be, but the pointer sits in a
#: section a value cites and so it counts. Closing it would mean fetching a
#: chapter to prove it is irrelevant.
#: The Clackamas County row arrived with ZDO Section 510 on 2026-09-08 and it
#: is the ledger being exactly right. 510.03 note 4 reads "Permitted uses are
#: subject to the applicable provisions of Subsection 510.04, Dimensional
#: Standards", and 510.04 is in the same stored document -- nobody has to fetch
#: anything to close it. It is open because all three districts encoded from
#: Section 510 are refusals, so no value in this layer cites a dimension from
#: that chapter at all. It closes the day somebody encodes a district the table
#: permits, which is the honest shape for this ledger: a pointer nobody
#: followed because nobody yet had a number to hang on it.
#:
#: *Thirteen more of that shape, 2026-09-20.* The September county map put
#: lots in 100 zone codes no layer held, and 52 of them were read and refused
#: at the use gate. A refusal cites the use table and nothing else, so every
#: pointer printed beside that table is a pointer nobody had a number to hang
#: on, and the ledger is right to list each one:
#:
#: Clackamas County's use-table notes -- "Permitted uses are subject to the
#: applicable provisions of Subsection 401.07" (EFU), 406.07 and 406.08 (TBR),
#: 511.04 (VCS), 602.04 (BP, LI and GI) -- are Section 510's note 4 five times
#: over: the dimensional standards of zones that refuse the building. Their
#: twins 511.05, 513.04 and 602.05 sit on FOLLOWED for the same layout reason
#: 510.05 does. Milwaukie's three (19.309.2 and 19.310.2/.5 -> 19.509) hand
#: marijuana production, warehousing and processing in the M and BI zones to
#: the security and odour standards -- somebody else's use in a zone that
#: refuses ours. Wilsonville's four are the PDI zone's sign clause (4.135 ->
#: 4.156.01 through 4.156.11) and the PF and PF-C zones' "all principal and
#: conditional uses shall be subject to Section 4.400 through 4.450 (Site
#: Design Review)", a procedure; the row labelled 4.135.5 is that sentence
#: in 4.136, filed under the previous page's running header, which this
#: ledger's heading reader still takes for a heading. Multnomah County's
#: 38.3060(A) -> 38.3030(A)(8) excepts community parks and playgrounds, a
#: conditional use, from the GGR-2 minimum lot size; the zone permits one
#: house per parcel and refuses ours.
#:
#: *Two from Hillsboro, 2026-09-29*, a draft from a cloud session, both in
#: 12.61.400, the downtown plan district's standards for SCC-DT. The first,
#: "The following standards apply in addition to, but supersede, the
#: requirements of Section 12.23.300", points back at the zone the layer
#: already reads: SCC-DT's values cite Tables 12.23.320-1 and 12.23.360-1.
#: It stays open because Hillsboro numbers a zone's subsections as siblings
#: of its heading (12.23.360 beside 12.23.300, not 12.23.300.60), and the
#: ledger closes a row only on a citation inside the target. That is the
#: ledger's containment rule meeting a numbering scheme, not a pointer
#: nobody followed; it is in the Washington handoff rather than fixed here.
#: The second, "The standards of Section 12.50.845 do not apply in the
#: SCC-DT", hands nothing on: it switches the city's step-back standard off
#: in the zone, and nothing in the layer cites 12.50.845 because there is
#: nothing there to hold.
#:
#: *Two from Beaverton, 2026-09-29*, the same cloud session. Table 20.05.15
#: note 22 lets up to six single-room occupancy units on a lot "except for
#: in the MR zone where minimum and maximum density requirements are subject
#: to Section 20.25.05". 20.25.05 is stored, and the layer names 20.25.05.1.A
#: in every minimum density's `measured_on` cite, but those quote the
#: Chapter 90 net acreage definition, so no value is read from inside
#: 20.25.05 and the row stays open. It is the single-room-occupancy path,
#: not the pod's. The second is Table 20.15.15 note 3, "Except as provided
#: by Section 60.50.05 (Accessory Uses and Structures)", beside the setbacks
#: of OI, OI-NC and IND -- zones that refuse -- which is the Clackamas shape
#: above.
#:
#: *One from Sherwood, 2026-09-29*, the same cloud session. 16.40.050 C.1
#: sets a Residential PUD's density at the underlying zone's "except as
#: provided in Sections 16.40.040.D and 16.40.050.C.2": the density of a PUD
#: that spans several zones may be pooled and clustered. 16.40.040 is
#: stored and read, but no value quotes it -- the PUD blocks take the base
#: zone's figures, the density they would move is exempt for a quadplex
#: (16.12.010 F.1), and every PUD block's use is qualified on the approved
#: plan -- so the row stays open.
#:
#: *Two from King City, 2026-09-29*, the same cloud session. Table 16.114-2
#: note 2 sends cottage clusters to "the development and design standards in
#: 16.84.060, Cottage clusters" (kcc.16.114.kingston-terrace L173). 16.84.060
#: is stored with 16.84, and nothing quotes it: the pod is a fourplex, not a
#: cottage cluster. And 16.114.130 B says the Parking and Loading standards
#: of Chapter 16.132 "do not apply to new development in the Kingston Terrace
#: District" (L2536-L2539) -- a pointer that shuts a chapter out rather than
#: sending a reader to it. 16.132 is stored and read for the layer's parking
#: comment, and no value quotes it, because the Kingston Terrace zones take
#: their parking from 16.114.130. Both rows stay open.
#:
#: *Somebody else's building, once more, 2026-09-28.* Portland's
#: 33.130.215 -> 33.120.280 arrived when the commercial zones' 20 ft maximum
#: front setback on Map 130-1's corridors was quoted from 33.130.215.C.1
#: (33.130.txt L957-L959) -- the table row prints "Selected Civic Corridors"
#: and only that sentence names Map 130-1. Eight lines above it, 215.B.4
#: sends DETACHED ACCESSORY STRUCTURES on all-residential sites to the
#: multi-dwelling standards of 33.120.280. The pod is a primary structure;
#: the pointer reaches a shed or a garage this screen never places.
OPEN = {
    # 2026-12-14 (rel20 pack; parking-chapters-36b stored 16.90.020): 16.14.010 holds
    # "Multi-Family Housing that is Subject to the Provisions of Chapter 16.90 Site Planning"
    # out of its design standards, and "Multi-family development is subject to the
    # provisions of Chapter 16.90" (sdc.16.14.residential-design.txt#L10,L38-L39). A
    # quadplex is middle housing, not multi-family (16.10.020), and 16.90.020 B.1 exempts
    # middle housing from Site Plan Review (sdc.16.90.020.site-plan-review.txt#L46-L51).
    "or/washington/sherwood 16.14.010 -> 16.90",
    # 2026-12-11 (rel19 pack; clackamas-small-cards encoded C-1 off 16.28.040): 16.28.040(5)(3)
    # puts fences under "clear vision regulations of EMC 16.60.010" (16.28/16.28.040.txt#L27).
    # The pod builds no fence, and 16.60.010 itself is held in clear_vision (estacada.yaml).
    "or/clackamas/estacada 16.28.040 -> 16.60.010",
    # molalla-encode 2026-12-09: three pointers in sections Molalla's values are read from.
    # 17-2.2.040's preamble ("Except as provided under Section 17-4.3.050") points at lot
    # size averaging (A: a 20 percent modification granted in a land division, so no relief
    # to an existing lot) and flag lots (B, held in flag_lot.yaml) (17-4.3/17-4.3.050.txt#L5,L17-L19).
    "or/clackamas/molalla 17-2.2.040 -> 17-4.3.050",
    # 17-2.2.050 sends reverse frontage lots to the fence rules of 17-3.4.040: fences and
    # walls not part of a building (17-3.4/17-3.4.040.txt#L5,L9). The pod builds none.
    "or/clackamas/molalla 17-2.2.050 -> 17-3.4.040",
    # 17-3.2.030's orientation standards apply "pursuant to Section 17-3.2.020": to all new
    # buildings (17-3.2/17-3.2.020.txt#L3). The pod is one; entrance_faces_street is held
    # unclear off 17-3.2.030 itself, and nothing here loosens it.
    "or/clackamas/molalla 17-3.2.030 -> 17-3.2.020",
    # 2026-12-09 (forest-grove-encode): 17.8.515 B's parking minimum and maximum hold "Except
    # as ... modified under the variance process outlined in § 17.2.700" (17.8.515.txt#L34).
    # Read: 17.2.700 is the variance and adjustment procedure (17.2.700.txt#L3-L5). The screen
    # takes no variance (flag plan rulings, 2026-10-02); nothing for the pod.
    "or/washington/forest-grove 17.8.515 -> 17.2.700",
    # 2026-12-06 (county-cuts): cutting WashCo 408 makes its pointer countable. 408-9.7 sends
    # trees in the right-of-way to 407-3. Read 12-06 (coordinator): 407-3 is procedure only --
    # applicability/exemptions (407-3.1-3.2), submission and tagging (407-3.3-3.4), and removal
    # standards that bar clear-cutting commercial timber (407-3.5 B). No dimension, setback or
    # bar for the pod (407/407-3.txt#L1-L60); street trees are a permit step, not a fit.
    "or/washington/_unincorporated 408-9 -> 407-3",
    # 2026-12-05 (rel17 coverage pack): two pointers out of sources the pack's lanes now quote.
    # Each was read:
    # - 20.22.45.4.E -> 60.50.25.15 (20.22.45.txt#L44-L45; 60.50.25.txt#L81), Beaverton: the
    #   construction of park components on Parks Overlay open space. cov-wash and wash-gaps-2 hold
    #   every lot that includes or touches the overlay YELLOW already; nothing for the pod.
    # - 16.20.040 -> 16.60.010 (16.20.040.txt#L62), Estacada R-2 (glad-sight-240): fences are
    #   subject to the clear vision area, which the sight-line layer already carries.
    "or/washington/beaverton 20.22.45 -> 60.50.25.15",
    "or/clackamas/estacada 16.20.040 -> 16.60.010",
    # 2026-11-13 (FOLLOWUPS 105 item 4, the resolver gap): these targets used
    # to read as unfetched in the crossrefs ledger, because the store prints
    # them only as a local "14." / "D." under a held section or as a table
    # caption. Now they resolve, so each pointer is a redirect into a held
    # section nothing cites inside. Each was read:
    # - 16.23.010D, Happy Valley RCMU: the master-plan standards
    #   (16.23.010.txt#L162-L172), already quoted in RCMU's
    #   quadplex_allowed: false. A process, in a zone that is closed.
    "or/clackamas/happy-valley 16.23.010 -> 16.23.010D",
    # 2026-11-29 (rel15 pack): hv-trace-232 stored Chapter 16.65, Master
    # Planned Developments (16.65.master-plans.txt), so these two pointers now
    # land in a held chapter nothing cites inside. Both send a planned mixed
    # use area (RCMU, 16.23.010.txt#L176) or a 20-acre Mixed Commercial Center
    # development (16.23.030.txt#L236) to a master plan: a discretionary path
    # this screen does not take (the layer's old 16.65 crossref note).
    "or/clackamas/happy-valley 16.23.010 -> 16.65",
    "or/clackamas/happy-valley 16.23.030 -> 16.65",
    # - 50.04.003.10, Lake Oswego: the exceptions to minimum density. They lift
    #   a floor, so they can only admit (the old crossrefs ruling, narrows_only).
    #   The layer is switched off.
    "or/clackamas/lake-oswego 50.04.001.1 -> 50.04.003.10",
    "or/clackamas/lake-oswego 50.04.001.2 -> 50.04.003.10",
    # - 40.35, Beaverton (2026-11-18, overlay-fixes-b, FOLLOWUPS 204 item 3):
    #   70.20.10's pointer sends landmark changes and demolition to 40.35 Historic
    #   Review, stored that day and read for the historic list
    #   (flats/config/historic/protection.yaml `beaverton`, 40.35.10.1 and the
    #   Type 3 demolition). A list reading, not a zone standard, so no zone cites it.
    "or/washington/beaverton 70.20.10 -> 40.35",
    # - 60.50.25.14, Beaverton: Vehicle Camping, a use the pod is not.
    "or/washington/beaverton 20.05.20 -> 60.50.25.14",
    "or/washington/beaverton 20.10.20 -> 60.50.25.14",
    "or/washington/beaverton 20.15.20 -> 60.50.25.14",
    "or/washington/beaverton 20.20.20 -> 60.50.25.14",
    "or/washington/beaverton 20.22.20 -> 60.50.25.14",
    # - 60.05.25.13, the landscape buffers. Table 60.05.25.13.D's Middle
    #   Housing row reads N/A (the beaverton.yaml crossrefs ruling, read).
    "or/washington/beaverton 60.05.25 -> 60.05.25.13",
    # - 60.30.10.11, compact cars. Residential stalls stay at the standard size
    #   of 60.30.10.7, which this layer encodes (60.30.10.txt#L413-L415).
    "or/washington/beaverton 60.30.10 -> 60.30.10.11",
    # - 70.15.10.5, Downtown's reduced minimum density for small pre-1999
    #   sites. It lowers a floor (narrows_only).
    "or/washington/beaverton 70.15.10 -> 70.15.10.5",
    # - Tigard Table 18.660.4, the Triangle use table. TMU's quadplex_allowed
    #   cites it at 18.660.060.txt#L55, but a caption has no section span for
    #   a citation to land in, so the row cannot close as followed.
    "or/washington/tigard 18.660.060 -> 18.660.4",
    # - Table 18.660.6 allows 1 driveway per street frontage up to 300 ft
    #   (18.660.070.txt#L264-L284). The pod's plan draws one drive
    #   (flats/score/screen.py#L333-L334).
    "or/washington/tigard 18.660.070 -> 18.660.6",
    # - Table 18.660.8 sets window shares (residential: 30% of the first
    #   storey, 20% above; 18.660.080.txt#L117-L122). Facade glazing is a
    #   design matter that the screen does not grade.
    "or/washington/tigard 18.660.080 -> 18.660.8",
    # 2026-11-08 (FOLLOWUPS 140): Johnson Creek Basin's South, Springwater and
    # floodplain sections each send tree removal to 33.537.125. Followed on
    # 2026-11-01 while the hold quoted it; Steph's ruling
    # 2026-11-01-trees-ignored-entered-per-lot took trees out of the screen, the
    # hold no longer quotes 125, so the rows are open again (read and set aside).
    # 2026-11-10 (FOLLOWUPS 165): 33.537.130 -> 33.537.125 left the ledger with
    # the 11/1/26 reprint. The redirect still stands (33.537.txt L279-L281), but
    # the reprint's text layer prints "a" / "re subject to" on two lines, so the
    # "are subject to" pattern no longer sees it. Set aside as before (trees out
    # of the screen, ruling 2026-11-01-trees-ignored-entered-per-lot).
    "or/multnomah/portland 33.537.140 -> 33.537.125",
    # 2026-11-18 (FOLLOWUPS 204): arrived when the scenic corridor setback was
    # quoted from 33.480.040.B.2.a. The pointer is B.2.e(1)-(3) (33.480.txt
    # L157-L173): "When alterations are made to a site with an existing
    # nonconforming use, allowed use, limited use, or conditional use, and the
    # alterations are over the threshold stated in 33.258.070.D.2.a", the
    # landscaping is brought up to standard. Alterations to a site that keeps
    # its use; the pod is new development, which provides the landscaping "at
    # the time of development" (L155-L156). Nothing is quoted from 33.258.
    # rel13 2026-11-28: the row left this set (mil-wl-chapters' crossrefs `_in_block` fix:
    # a chapter file holds only its own block, so 33.258.070 now reads as unheld and is a
    # dangling crossref row, not a redirect). The reading above stands.
    "or/multnomah/portland 33.537.150 -> 33.537.125",
    "or/clackamas/_unincorporated 401.04 -> 401.07",
    "or/clackamas/_unincorporated 406.04 -> 406.07",
    "or/clackamas/_unincorporated 406.04 -> 406.08",
    "or/clackamas/_unincorporated 510.03 -> 510.04",
    "or/clackamas/_unincorporated 511.03 -> 511.04",
    "or/clackamas/_unincorporated 602.03 -> 602.04",
    # 2026-11-28 (FOLLOWUPS 222, flats/clack-zdo-overlays): arrived when
    # 707.06(C)(4) was quoted for the Historic Landmark refusal. The pointers
    # in 707.06 to 707.04 (zdo.707.txt L209, L312) are the conditional uses of
    # 707.04(B)(2) -- uses "not otherwise allowed in the underlying zoning
    # district" -- and the floor-space cap on commercial ones. Read: the pod
    # is allowed in the district, so it never takes that path.
    "or/clackamas/_unincorporated 707.06 -> 707.04",
    # rel13 2026-11-28 (mil-wl-chapters, 19.708 read): 19.708.1.C (19.700 L679)
    # "the standards in Section 19.708 do not apply to development located in
    # the downtown zones or on street sections shown in the PAR per Subsection
    # 19.304.6". The PAR is unread; the lane keeps the widest strip (89 ft) for a
    # lot in or across from a downtown (DMU) or OS zone, so the pointer can only
    # narrow what is held.
    "or/clackamas/milwaukie 19.708.1 -> 19.304.6",
    # rel13 2026-11-28 (wash-bvt-chapters store of 501-8): 501-8.1 B(5) (L39)
    # "The remainder of Section 501-8.1 B does not apply to housing as described
    # under 501-8.1 B (1)(a) through (d)" -- middle housing on an existing lot
    # takes only (2)-(4), the right-of-way minimums the layer already reads. A
    # relief; it lifts requirements, never adds one.
    "or/washington/_unincorporated 501-8 -> 501-8.1",
    # 2026-11-08 (FOLLOWUPS 105 round 3): Gladstone Chapter 17.76, Exceptions,
    # fetched with Steph's OK and read. Each dimensional table opens "Except as
    # provided in ... Chapter 17.76"; every subsection relaxes, so no value cites it.
    "or/clackamas/gladstone 17.14.050 -> 17.76",
    "or/clackamas/gladstone 17.18.060 -> 17.76",
    "or/clackamas/gladstone 17.24.060 -> 17.76",
    # 2026-11-05 side-yard chapters fetched (FOLLOWUPS 146).
    # Estacada (FOLLOWUPS 53, 2026-10-07), each read when it was added. The
    # fence lines (16.08.010, and 16.60.010 from the C-2, CMU, R-3 and NCR
    # fence clauses) point at the clear vision rule, which the screen does not
    # draw; the 16.60.070 minimum density pointers are followed now that CMU
    # encodes the rule (2026-10-08, see FOLLOWED); the 16.116 rows are the
    # land-division performance agreement and the street-class driveway
    # spacing table.
    "or/clackamas/estacada 16.08.010 -> 16.60.010",
    "or/clackamas/estacada 16.116.010 -> 16.116.030",
    "or/clackamas/estacada 16.116.010 -> 16.116.050",
    "or/clackamas/estacada 16.24.040 -> 16.60.010",
    "or/clackamas/estacada 16.32.040 -> 16.60.010",
    "or/clackamas/estacada 16.25.050 -> 16.60.010",
    "or/clackamas/estacada 16.37.060 -> 16.60.010",
    "or/clackamas/estacada 16.42.040 -> 16.60.010",
    # 2026-10-29 (districts chunk 5): D's fence clause points at the same
    # clear vision rule; 16.26.050's site plans go through the 16.132.015
    # staff review, which Steph ruled by-right (rulings.yaml
    # 2026-10-08-estacada-staff-review-by-right).
    "or/clackamas/estacada 16.26.040 -> 16.60.010",
    "or/clackamas/estacada 16.26.050 -> 16.132.015",
    # 2026-11-08 (FOLLOWUPS 153), each read: 16.16.040, quoted for Estacada's
    # entrance menu, carries the same fence clause to clear vision; 19.505.1,
    # quoted for Milwaukie's main entrance, sends a manufactured home on its own
    # lot to 19.506, which the pod is not.
    "or/clackamas/estacada 16.16.040 -> 16.60.010",
    "or/clackamas/milwaukie 19.505.1 -> 19.506",
    # Milwaukie's three M and BI rows (19.309.2 and 19.310.2/.5 -> 19.509)
    # left on 2026-11-09 (FOLLOWUPS 166): Ord. 2265 recast both use lists as
    # Tables 19.309.2 and 19.310.2, the refusals now quote the closed-list
    # clauses (19.309.2.G, 19.310.2.F), and the marijuana pointers sit in a
    # Standards column beside no quoted line.
    "or/clackamas/milwaukie 19.607.1 -> 19.505.4",
    # 2026-10-08, Milwaukie GMU (draft). Table 19.303.2 note 1 (L922): "The
    # limit of 4 consecutive townhouses established in 19.505.5 does not
    # apply in the GMU Zone." A relaxation of a limit of four, and the pod is
    # four. 19.505.5 was read whole: E.2's 1,500 sq ft lot is quoted by the
    # DMU variant and matches GMU's own table; F's driveway and parking
    # placement and D's entry transition are the townhouse rules R-MD and
    # R-HD already carry. E.1 (two abutting lots meeting Tables 19.301.4 /
    # 19.302.4) is recorded unencoded on the DMU notes; no citation lands in
    # the section for GMU, so the row stays open. (2026-12-06: followed now,
    # by the townhouse porch quote; the row moved to FOLLOWED.)
    # 2026-10-08, Milwaukie GMU (draft). 19.303.4.B.3 (L1148): up to two
    # development-incentive bonuses "in Subsection 19.303.4.B.3.a. and Section
    # 19.510". 19.510 (L4521) only defines the green-building certifications
    # (LEED, Passive House ...) that earn the height bonus; the bonus raises
    # the 45 ft ceiling and is not taken, so nothing in it can tighten.
    # Left the ledger when Milwaukie was cut into sections (2026-10-24): one
    # sentence to a line, and the routing words on the old printed line
    # belong to the next sentence, not the one naming 19.510.
    "or/clackamas/lake-oswego 50.04.001.3 -> 50.04.003",
    "or/clackamas/wilsonville 4.136 -> 4.400",
    # 2026-10-28, surfaced or re-labelled when Beaverton, Hillsboro and
    # Wilsonville were cut into one file per section (batch 4): one sentence
    # to a line, so a pointer wrapped across two printed lines is seen, and
    # the section a line sits in is the file's, not a guess (Wilsonville's
    # "4.135 -> 4.156.01/.11" and "4.135.5 -> 4.400" were 4.125's and
    # 4.136.5's). Not read from: signs (4.156.x), Site Design Review (4.400,
    # 4.138), FDP applications (4.034, 4.421), Beaverton's own subsections of
    # 60.05.60 (tree planting, cottage clusters) and 60.05.15-.30 for compact
    # detached housing, Hillsboro's height-exception and Development Review
    # exemption pointers (12.80.150, 12.80.170).
    "or/clackamas/wilsonville 4.113 -> 4.156.05",
    "or/clackamas/wilsonville 4.113 -> 4.156.07",
    "or/clackamas/wilsonville 4.113 -> 4.156.09",
    "or/clackamas/wilsonville 4.113 -> 4.156.10",
    # 2026-10-31 (FOLLOWUPS 109 chunk 9): OTR now quotes 4.138(.04)A for the
    # attached wall's zero setback, so 4.123's pointer to 4.138 is followed,
    # and 4.138's own sign pointers (4.156.01, 4.156.11) surface. Signs are
    # not read from, as for 4.125 above.
    "or/clackamas/wilsonville 4.138 -> 4.156.01",
    "or/clackamas/wilsonville 4.138 -> 4.156.11",
    "or/clackamas/wilsonville 4.125 -> 4.034",
    "or/clackamas/wilsonville 4.125 -> 4.156.01",
    "or/clackamas/wilsonville 4.125 -> 4.156.11",
    "or/clackamas/wilsonville 4.125 -> 4.421",
    "or/clackamas/wilsonville 4.136.5 -> 4.400",
    "or/washington/beaverton 60.05.60 -> 60.05.30",
    "or/washington/beaverton 60.05.60 -> 60.05.60.2",
    "or/washington/beaverton 60.05.60 -> 60.05.60.3",
    "or/washington/beaverton 60.05.60 -> 60.05.60.4",
    # Visible since Chapter 70 was cut (FOLLOWUPS 123): a downtown facade
    # design rule pointing at the active ground floor rules. Listed open.
    "or/washington/beaverton 70.20.05 -> 70.20.10.6",
    "or/washington/hillsboro 12.50.140 -> 12.80.150",
    "or/washington/hillsboro 12.80.040 -> 12.80.170",
    # Visible since Subchapter 12.70 was fetched (FOLLOWUPS 105 round 5, 2026-11-13):
    # Development Review "subject to the Type II procedure as described in Section
    # 12.70.040" (12.80/12.80.040.txt#L40). Notice and appeal steps; the tier the
    # review lands in is carried by review_discretion. Listed open.
    "or/washington/hillsboro 12.80.040 -> 12.70.040",
    # 2026-10-08: was FOLLOWED while EFU's farm-labor-housing variant was
    # encoded (its citation landed in the target). Steph's by-right-only
    # ruling removed that variant, so the row is open again. 39.4245(A)
    # (L1343): "Except as provided in MCC 39.3070, the minimum lot size for new
    # parcels shall be 80 acres" -- 39.3070 is the Lot of Record section (named
    # as such at L1193, L1464, L1631; the section itself is not stored). It
    # lets an existing lot stand under the 80-acre minimum, a relaxation, and
    # EFU is now refused outright, so no lot reaches it.
    # rel13 2026-11-28: the row left this set (mil-wl-chapters' crossrefs `_in_block` fix:
    # a chapter file holds only its own block, so 39.3070 now reads as unheld and is a
    # dangling crossref row, not a redirect). The reading above stands.
    "or/multnomah/_unincorporated 38.3060 -> 38.3030",
    "or/multnomah/_unincorporated 39.4751 -> 39.4753",
    "or/multnomah/fairview 19.162.020 -> 19.65.050",
    "or/multnomah/gresham 4.0120 -> 10.1700",
    "or/multnomah/gresham 4.0130 -> 10.1700",
    "or/multnomah/gresham 4.0420 -> 4.0330",
    # 2026-10-28 (FOLLOWUPS 73, batch 5): Gresham cut into sections. Note 15 of
    # Table 4.0430 is in 4.0430 (the whole-chapter heading guess put it in 4.0434).
    "or/multnomah/gresham 4.0430 -> 10.1700",
    "or/multnomah/gresham 4.1130 -> 10.1700",
    # Same cut: 10.1700 now resolves as a held chapter, so note 2 of Table 4.1413
    # (transitional housing needs a Special Use Review "unless the application
    # qualifies as affordable housing under Section 10.1700") shows. A route
    # that can only loosen, on an election nobody has made.
    "or/multnomah/gresham 4.1413 -> 10.1700",
    # 2026-10-28 (FOLLOWUPS 109 chunk 4): the Civic Neighborhood density notes, read now
    # that CNTH, CNTM and CNRM open as townhouses; the affordable-housing route waits.
    "or/multnomah/gresham 4.1230 -> 10.1700",
    "or/multnomah/gresham 4.1413 -> 4.1414",
    "or/multnomah/gresham 4.1415 -> 10.1700",
    "or/multnomah/gresham 4.1508 -> 10.1700",
    # 2026-11-10 (FOLLOWUPS 165): 33.130.215 -> 33.120.280 closed. The 11/1/26
    # reprint deleted 215.B.4's pointer; detached accessory setbacks are now
    # "stated in 33.130.265" (33.130.txt L792-L793), a shed's rule, not the pod's.
    # 2026-12-05 (rel17 second pack): 33.140.210 -> 33.140.215 now reads followed --
    # holds-pdx cites 33.140.215 for the drive setback and front max. Citing it
    # surfaces 215's own pointer: B.5 sends detached accessory structures on sites
    # entirely in residential use to 33.120.280 (33.140/33.140.215.txt#L39-L40).
    # Somebody else's rule -- a detached accessory structure, not the attached
    # pod (the same reading that closed 33.130.215 -> 33.120.280 on 2026-11-10).
    "or/multnomah/portland 33.140.215 -> 33.120.280",
    # 2026-10-29 (FOLLOWUPS 73 batch 6): newly visible when Portland was cut into
    # sections, listed and not yet read -- RM max FAR's bonus options (33.120.210
    # L10 -> 33.120.211) and the garage walls sentence under the multi-dwelling
    # setbacks (33.120.220 L170 -> 33.120.283).
    "or/multnomah/portland 33.120.210 -> 33.120.211",
    # 2026-12-30 (rel42 pack; pdx-lot-lines, FOLLOWUPS 615, stored 33.612 to 33.614):
    # "The creation of new lots is subject to" those chapters. They are read, but no
    # zone value quotes them: what they ask of a new lot is flats/config/unit_lots.yaml,
    # asked at the assign step of a plan that stands only as four townhouse lots. A
    # building on the lot as it is makes no new lot.
    "or/multnomah/portland 33.120.205 -> 33.612",
    "or/multnomah/portland 33.130.200 -> 33.613",
    "or/multnomah/portland 33.150.202 -> 33.613",
    "or/multnomah/portland 33.120.220 -> 33.120.283",
    "or/washington/hillsboro 12.61.400 -> 12.23.300",
    "or/washington/hillsboro 12.61.400 -> 12.50.845",
    # 2026-11-04 (FOLLOWUPS 147): 12.65.850.B applies the Active Use design
    # standards to lots fronting "an Active Use Street designated in
    # accordance with Section 12.65.030". 030.B was read: it designates the
    # streets only by Figure 12.65.930-A, which "illustrate[s] the street type
    # and location" (030.B.2). The figure is traced as an areas file
    # (hillsboro/active-use-streets.geojson), not a value, so no citation
    # lands in 030 and the row stays open by this ledger's one test.
    "or/washington/hillsboro 12.65.850 -> 12.65.030",
    "or/washington/beaverton 20.05.15 -> 20.25.05",
    "or/washington/beaverton 20.15.15 -> 60.50.05",
    "or/washington/king-city 16.114.040 -> 16.84.060",
    # "or/washington/king-city 16.114.130 -> 16.132" left 2026-10-28 (FOLLOWUPS 109
    # chunk 4): 16.132 is read for the older districts' townhouse path and quoted there.
    # 2026-10-24, surfaced when KCC was cut into one file per section: the
    # wrapped line "16.102.060.C, or is subject to liquor license review"
    # opened a printed line, so the old heading guess took it for 16.102.060's
    # own heading. It is the NMU retail-sales use (outdoor display), and NMU
    # refuses the pod.
    "or/washington/king-city 16.102.020 -> 16.102.060",
    # 2026-10-02, Tualatin CC, encoded when Map 10-3 was traced. 53.300
    # sends "some uses and situations" to 53.310, which is stored and read:
    # (1) is a 125 ft height bonus by conditional use permit north of Boones
    # Ferry, (2) a frontage-occupancy rule for "Commercial buildings". The
    # pod is neither, no value quotes 53.310, and the layer's CC notes say so.
    "or/clackamas/tualatin 53.300 -> 53.310",
    # 2026-10-23, surfaced when TDC was cut into one file per section: the
    # line sat in Table 52-1, which the old heading guess filed under 52.100.
    # It is the Retail Sales row of the CR use table ("All uses are subject to
    # TDC 52.120(3)"; there is no 52.120 -- likely 52.210(3)). A shop rule,
    # nothing the pod is measured by.
    # rel13 2026-11-28: the row left this set (mil-wl-chapters' crossrefs `_in_block` fix:
    # a chapter file holds only its own block, so 52.120 now reads as unheld and is a
    # dangling crossref row, not a redirect). The reading above stands.
    # 2026-10-01, Cornelius (a worktree draft). Nine rows, all open, none on
    # a figure the pod needs (a tenth, 18.75.065 -> 18.75.050, closed the
    # same day; see FOLLOWED):
    # - 18.145.010 -> 18.145.020: a change of use that adds parking demand is
    #   excused in CMU and CC "(see CMC 18.145.020(C))". Both zones refuse
    #   the pod, and it is new construction, not a change of use.
    # - 18.35.050 and 18.70.050 -> 18.150.010: A-2's and CR's yards apply
    #   "Except as provided in CMC 18.150.010" (CR adds "for accessory
    #   structures"). 18.150.010 is stored and read for the layer's
    #   covered-parking comment; it relaxes accessory structures, and the
    #   pod is the primary building.
    # - 18.35.060 and 18.70.060 -> 18.100, 18.100.030 and 18.100.070: design
    #   review. 18.100.030 (A)(2) makes a middle housing site plan Type I
    #   (quoted in the layer's comments, not by a value); 18.100.070 is the
    #   menu of design features, not placement. CR's 18.100.030(C) Type III
    #   path is for multi-unit dwellings, five or more units.
    # - 18.75.065 -> 18.75.060, .070 stood here until 2026-11-09 (FOLLOWUPS
    #   166): Ordinance 2026-06 struck old 065 "In lieu of" whole, and GMU
    #   now cites the ordinance, so no GMU citation lands in the codified
    #   18.75 sections and the rows are gone.
    "or/washington/cornelius 18.145.010 -> 18.145.020",
    "or/washington/cornelius 18.35.050 -> 18.150.010",
    "or/washington/cornelius 18.70.050 -> 18.150.010",
    "or/washington/cornelius 18.70.060 -> 18.100.030",
    "or/washington/cornelius 18.70.060 -> 18.100.070",
    # Tigard, a draft from a cloud session, 2026-10-01. Each read:
    # 18.140.040 -> .030 lists the PR zone's restricted uses; PR prohibits
    # Residential Use. 18.280.040 -> 18.920.030 is the tandem-driveway path
    # (one driveway per two units), which the layer does not encode -- the
    # pod's court takes the shared-access path. 18.660.040 -> .090 is a fee
    # in lieu of street improvements, a relaxation. 18.660.070 -> 18.930
    # SWITCHES OFF vision clearance in TMU. 18.660.070 -> 18.920 and the two
    # rows into 18.920.030 send driveways on Dartmouth Street, 72nd Avenue
    # and Pacific Highway to access management; the rowhouse drive cap (10
    # ft, G.2) is held, and those three streets are not measured.
    "or/washington/tigard 18.140.040 -> 18.140.030",
    "or/washington/tigard 18.280.040 -> 18.920.030",
    "or/washington/tigard 18.660.070 -> 18.930",
    "or/washington/tigard 18.660.070 -> 18.920",
    "or/washington/tigard 18.660.070 -> 18.920.030",
    # 2026-12-09 (washington-cities-cards): TMU's right-of-way widths now quote
    # 18.660.090, so .040 -> .090 is followed and .090's own pointers count.
    # .090 -> 18.660.9 and -> 18.660.10 are its own Tables 18.660.9 and
    # 18.660.10 (the section's L133-L149 and L207-L211), read and quoted for the
    # widths; the parser takes the table numbers for sections. .090 -> 18.930
    # (L82) SWITCHES OFF vision clearance at TMU intersections, as .070 does.
    "or/washington/tigard 18.660.090 -> 18.660.9",
    "or/washington/tigard 18.660.090 -> 18.660.10",
    "or/washington/tigard 18.660.090 -> 18.930",
    # 2026-10-15 (FOLLOWUPS 81): 18.910 is stored for its right-of-way table,
    # which surfaces TMU's adequate-utilities sentence (tdc.18.660 L208):
    # easements, sanitary sewers and undergrounding of utilities. Read: public
    # facility standards for the Public Works permit, no dimension the pod
    # meets on its lot. .050 and .090 left the ledger when Tigard was cut
    # into sections (2026-10-24): one sentence to a line, and only the
    # sentence naming .120 carries routing words.
    "or/washington/tigard 18.660.040 -> 18.910.120",
    # 2026-10-15 (FOLLOWUPS 89): Happy Valley 16.44 is stored for 16.44.120's
    # driveway and corner-access sentences, which surfaces three use-table
    # rows sending wireless telecommunication facilities to 16.44.020.
    # Somebody else's building: a cell tower.
    "or/clackamas/happy-valley 16.23.020 -> 16.44.020",
    "or/clackamas/happy-valley 16.25.005 -> 16.44.020",
    "or/clackamas/happy-valley 16.25.010 -> 16.44.020",
    # 2026-10-31, batch-8 cut of the Washington County CDC: one sentence to a line makes these pointers visible; none read (several name a subsection of their own section, e.g. 390-10 -> 390-10.5, an artefact of the dash numbering).
    "or/washington/_unincorporated 302-7 -> 418",
    "or/washington/_unincorporated 303-7 -> 418",
    "or/washington/_unincorporated 304-7 -> 418",
    "or/washington/_unincorporated 305-7 -> 418",
    "or/washington/_unincorporated 306-7 -> 418",
    "or/washington/_unincorporated 307-7 -> 418",
    "or/washington/_unincorporated 308-5 -> 308-4.2",
    "or/washington/_unincorporated 309-5 -> 309-4.2",
    "or/washington/_unincorporated 311-5 -> 311-3.6",
    "or/washington/_unincorporated 320-5 -> 320-3.2",
    "or/washington/_unincorporated 340-4 -> 340-4.3",
    "or/washington/_unincorporated 344-4 -> 344-4.3",
    "or/washington/_unincorporated 354-5 -> 354-2.1",
    "or/washington/_unincorporated 354-5 -> 354-3.1",
    "or/washington/_unincorporated 375-10 -> 431",
    "or/washington/_unincorporated 375-4 -> 431",
    "or/washington/_unincorporated 390-10 -> 390-10.5",
    "or/washington/_unincorporated 390-16 -> 390-21",
    "or/washington/_unincorporated 390-16 -> 390-22",
    "or/washington/_unincorporated 390-6 -> 390-13.3",
    "or/washington/_unincorporated 390-8 -> 390-8.5",
    "or/washington/_unincorporated 390-9 -> 390-9.5",
    "or/washington/_unincorporated 392-9 -> 413",
    "or/washington/_unincorporated 413-6 -> 413-6.1",
    # 2026-11-07 (rescreen-1110, FOLLOWUPS 108 merged): LR-5, LR-7, LR-10 and
    # MR-4 point at MCC 39.3140, now stored (39.3140.lot-of-record.txt) and
    # quoted for the lot-of-record relief. They read OPEN only because the
    # heading finder misses that file's "§ 39.3140" first line and credits
    # its lines to the "39.3005" a sentence opens with at L7. Really followed;
    # a ledger artifact, not an unread section.
    # 2026-11-12 (rel7 release): Hillsboro 12.61.800 and 12.62.400 each say the
    # standard "does not apply to accessory dwelling units created pursuant to
    # 12.40.100.C.1". The pod is not an ADU, so the pointer is set aside, unread.
    "or/washington/hillsboro 12.61.800 -> 12.40.100",
    "or/washington/hillsboro 12.62.400 -> 12.40.100",
    # 2026-12-06 (pdx-cut): cutting Portland 33.480 makes its pointer countable. 33.480.040
    # says that when no development is proposed, tree removal is subject to Title 11, Trees.
    # Read 12-06 (coordinator): the pointer reaches only removal with NO development proposed;
    # the pod is development, so the pointer is set aside (Title 11 is not stored; nothing to read).
    "or/multnomah/portland 33.480.040 -> 11",
}

#: The redirects the corpus can show somebody followed. Small, and worth
#: reading as a list: seven sentences in the whole store hand a standard to a
#: section this corpus then went and read.
#:
#: The two Clackamas County rows were a pair, and on 2026-08-27 the second one
#: closed. ZDO 315.04 reads "The development of a triplex, quadplex, townhouse,
#: or cottage cluster is subject to Section 845", and the layer's quadplex
#: minimum lot size was cited to 845.01 -- so the pointer out of the district
#: chapter had been followed and the pointer 845.01 makes into 845.02 had not.
#: Both rows arrived together when `_doc_ids` learned to read `zdo.845.txt`.
#: 845.02 is where the driveway entries and the parking-placement standards
#: are, and encoding them is what closed it: a redirect closes by a citation
#: landing inside the target, which is the only answer this ledger takes.
FOLLOWED = {
    # molalla-encode 2026-12-09: 17-2.2.050 (setback exceptions) points at the vision clearance
    # of 17-3.3.030 and the lot standards of 17-2.2.040; both are read (clear_vision, zones).
    "or/clackamas/molalla 17-2.2.050 -> 17-3.3.030",
    "or/clackamas/molalla 17-2.2.050 -> 17-2.2.040",
    # 2026-12-09 (forest-grove-encode): 17.8.710 sends new development in a historic district
    # to the design standards of 17.5.220 (17.8.710.txt#L109), which the layer's
    # historic_districts area quotes (17.5.220.txt#L4, L8).
    "or/washington/forest-grove 17.8.710 -> 17.5.220",
    # note-links 2026-12-08: Portland 33.595 (Gateway), cut into sections, prints "See 33.120.210.D.3 or
    # 33.130.205.C.3" in 33.595.210 (FAR transfer limits for receiving sites); the router follows it to
    # 33.120.210, which is read.
    "or/multnomah/portland 33.595.210 -> 33.120.210",
    # city-cuts 2026-12-06: Beaverton 30.15 (nonconforming lots), cut into sections,
    # points at 20.05.15 and surfaces this row; the target is read.
    "or/washington/beaverton 30.15 -> 20.05.15",
    # 2026-12-06 (rel17 fourth pack, rulings-1205-b): Milwaukie's townhouse porch
    # (19.505.5.C.5, front_porch_within_ft on unit_lots) quotes 19.505.5, so the
    # 19.607.1 and 19.303.2 pointers to it now land inside a quoted section.
    "or/clackamas/milwaukie 19.607.1 -> 19.505.5",
    "or/clackamas/milwaukie 19.303.2 -> 19.505.5",
    # 2026-11-08 (FOLLOWUPS 153): 18.100.040 quoted for Cornelius's entrance
    # rules (B, Nonresidential Design Standards). Followed for the entrance
    # reading; 18.100.030 and .070 stay open above.
    "or/washington/cornelius 18.35.060 -> 18.100",
    "or/washington/cornelius 18.70.060 -> 18.100",
    # 2026-11-08 (FOLLOWUPS 153): Hillsboro's design applicability (12.50.710)
    # names 12.50.715, the middle housing standards quoted for the entrance rule.
    "or/washington/hillsboro 12.50.710 -> 12.50.715",
    # 2026-11-12 (rel8, flats/gresham-end-glass FOLLOWUPS 187): 12.65.710 is now
    # quoted for South Hillsboro's side/rear windows; its cottage-cluster pointer
    # (L20) lands on 12.50.715, already quoted. Cottage clusters do not reach the pod.
    "or/washington/hillsboro 12.65.710 -> 12.50.715",
    # 2026-11-06 (FOLLOWUPS 146): Section 1009 stored and read for side-yard parking.
    "or/clackamas/_unincorporated 1005.09 -> 1009",
    # 2026-10-31 (library batch 7): cutting the two unincorporated codes made these
    # five pointers visible, each to the very next section, which is read.
    "or/clackamas/_unincorporated 604.03 -> 604.04",
    "or/multnomah/_unincorporated 39.4750 -> 39.4751",
    "or/multnomah/_unincorporated 39.4820 -> 39.4822",
    "or/multnomah/_unincorporated 39.4870 -> 39.4872",
    "or/multnomah/_unincorporated 39.4970 -> 39.4975",
    # 2026-10-08: CMU's unit-lot density floor is read from 16.60.070, so the
    # three pointers into it count as followed; the same section's floor for
    # R-3, NCR and C-2 is derived (8.712 du/ac) and not encodable yet --
    # FOLLOWUPS 53 (e).
    "or/clackamas/estacada 16.24.040 -> 16.60.070",
    "or/clackamas/estacada 16.25.050 -> 16.60.070",
    "or/clackamas/estacada 16.32.040 -> 16.60.070",
    # Open from 2026-09-29 (SCC-DT's refusal quoted from 12.50.350 D.1, whose
    # D.4 points to 12.50.360 for non-residential front parking); followed
    # 2026-10-02, when 12.50.360.F's perimeter planter strip was encoded as
    # `parking_lot_line_buffer_ft`.
    "or/washington/hillsboro 12.50.350 -> 12.50.360",
    # 2026-10-28 (FOLLOWUPS 109 chunk 4): King City's townhouse districts quote
    # 16.132.030-.050 for their parking, so Kingston Terrace's pointer into the
    # chapter is followed.
    "or/washington/king-city 16.114.130 -> 16.132",
    # Open from 2026-10-01 (MUC's yards quote 18.280.020.A; its subsection B
    # sends Bridgeport Village rowhouses to 18.620); followed 2026-10-29
    # (districts chunk 5), when the Bridgeport variants were read from 18.620.
    "or/washington/tigard 18.280.020 -> 18.620",
    # 510.03 -> 510.05 arrived with Section 510 the same day as the 510.04 row
    # above, and it is worth reading the two together because the ledger calls
    # them differently for a reason that is about our citation and not about
    # our reading. Both pointers sit in the same sentence. This one counts as
    # followed because all three zones encoded from Section 510 name 510.05 in
    # their citation -- and they name it because the county prints every table
    # in the chapter after all of its prose, so the use table physically lands
    # below the 510.05 heading and a citation that did not say so would be
    # unverifiable. Nobody has read the development standards. A redirect can
    # close on a citation landing inside the target, and here the citation is
    # there for layout rather than for a standard.
    "or/clackamas/_unincorporated 510.03 -> 510.05",
    # The same layout answer three more times on 2026-09-20: the VCS, RC and
    # BP/LI/GI refusals name 511.05, 513.04 and 602.05 in their citations
    # because the county prints each use table under the heading after its
    # prose, and a citation that did not say so would be unverifiable.
    "or/clackamas/_unincorporated 511.03 -> 511.05",
    "or/clackamas/_unincorporated 513.03 -> 513.04",
    "or/clackamas/_unincorporated 602.03 -> 602.05",
    # AG/F permits "the uses permitted in the EFU and TBR Districts" and
    # 407.03(A) sends a dwelling to Section 401 or 406 by what the tract was
    # used for on January 1, 1993. Both chapters are held and both are cited
    # by their own refusals, so the pointer lands where a reader already is.
    "or/clackamas/_unincorporated 407.03 -> 401",
    "or/clackamas/_unincorporated 407.03 -> 406",
    "or/clackamas/_unincorporated 845.01 -> 845.02",
    "or/clackamas/_unincorporated 315.04 -> 845",
    # Both arrived with ZDO Section 316 on 2026-09-08 and both are followed,
    # which is the outcome this ledger wants: 316.03(A)(3) sends permitted
    # uses to "Subsection 316.04, Dimensional Standards" and 316.04(B) sends
    # the modifications to Section 1015, Parking and Loading. Table 316-2 is
    # inside the same document and 1015 has been in the store since the
    # parking read, so neither redirect leads anywhere unread.
    "or/clackamas/_unincorporated 316.03 -> 316.04",
    "or/clackamas/_unincorporated 316.04 -> 1015",
    "or/multnomah/fairview 19.115.020 -> 19.30",
    "or/multnomah/fairview 19.115.040 -> 19.30.030",
    "or/multnomah/gresham 9.0802 -> 9.0822",
    # Closed 2026-09-13 by a citation landing inside the SOURCE rather than
    # the target, which is the other way a redirect can close. 48.025(B)(3)(a)
    # Option 1 hands access to "an existing or proposed alley or mid-block
    # lane" and 48.060 held the curb-cut widths that were cited; nothing had
    # ever quoted 48.025 itself. `parking_alley_access_required` quotes it now
    # (48.access.txt#L55), so both ends of the pointer are read by this layer
    # and the ledger has nothing left to send anybody to.
    "or/clackamas/west-linn 48.025 -> 48.060",
    # 2026-09-25: the alley back-out room, quoted from inside 130 (see the
    # note on OPEN).
    "or/multnomah/portland 33.266.120 -> 33.266.130",
    # 2026-12-05 (rel17 second pack): holds-pdx reads 33.140.215 (drive setback,
    # front max), so the footnote pointer from 33.140.210 is followed; see OPEN.
    "or/multnomah/portland 33.140.210 -> 33.140.215",
    # 2026-11-09 (FOLLOWUPS 112(b)): the Multnomah pockets on Title 33 quote
    # 33.266.130.B (L385-L386) for the aisle and buffer 120 never prints.
    "or/multnomah/_unincorporated 33.266.120 -> 33.266.130",
    # 2026-09-29, Beaverton (a cloud draft). Four use tables print the same
    # note: food cart pods "are exempt from the Site Development Standards of
    # 20.10.15 but are subject to the standards of 60.11". The ledger reads
    # the pointer as one into the standards table, which the layer reads for
    # every zone it encodes; 60.11 is not stored and is counted by the
    # crossrefs ledger instead. Nothing the pod needs is in either.
    "or/washington/beaverton 20.10.20 -> 20.10.15",
    "or/washington/beaverton 20.15.20 -> 20.15.15",
    "or/washington/beaverton 20.20.20 -> 20.20.15",
    "or/washington/beaverton 20.22.20 -> 20.22.15",
    # "beaverton 70.15.10 -> 70.15.10.5" stood here until Chapter 70 was cut
    # (FOLLOWUPS 123): a FALSE CLOSE, the wrapped "70.15.10.5 Supplemental
    # Density and Intensity Standards" read as a heading. Readable text joins
    # the wrap, and 70.15.10.5 is a subsection of the section that points at
    # it, so there is no row left to follow.
    # "or/washington/cornelius 18.75.065 -> 18.75.050" stood here until
    # 2026-11-09 (FOLLOWUPS 166): Ordinance 2026-06 struck old 065, and GMU
    # now cites the ordinance, not the codified 18.75 sections.
    # Tigard, 2026-10-01 (draft). 18.660.080 -> 18.30 is TMU's height in
    # storeys (L943), whose basements are "as defined in Chapter 18.30"; the
    # layer reads 18.30 whole. 18.660.060 -> .040 is a WIRELESS FACILITY
    # pointer (L581), closed only because the TMU use gate quotes 18.660.040;
    # the pointer itself reaches nothing the pod is. 18.660.080 -> 18.30 left
    # the ledger when Tigard was cut into sections (2026-10-24): the routing
    # words were in another sentence on the same printed line.
    "or/washington/tigard 18.660.060 -> 18.660.040",
    # 2026-12-09 (washington-cities-cards): TMU's right-of-way widths quote
    # 18.660.090, which closes these.
    "or/washington/tigard 18.660.040 -> 18.660.090",
    "or/washington/tigard 18.660.090 -> 18.660.040",
    "or/washington/tigard 18.660.090 -> 18.910",
    "or/washington/tigard 18.660.090 -> 18.910.030",
    # 2026-10-01, later: the same 18.280.020 quote (MUC's exempt yards and
    # height). Its subsection C sends MU-CBD and TMU rowhouses to 18.650 and
    # 18.660, which the layer reads for those two zones' own blocks.
    "or/washington/tigard 18.280.020 -> 18.650",
    "or/washington/tigard 18.280.020 -> 18.660",
    # 2026-10-08, Milwaukie DMU (draft). 19.508.4 (L4145) says service areas
    # "exclude off-street parking areas which are subject to Subsection
    # 19.304.5.C". The letter is the code's: C is Street Setbacks and the
    # parking rules are D. Both are read and quoted -- C by the DMU front,
    # side and rear yards and street-side yard (L1956), D.2.c by
    # parking_front_prohibited (L2006) -- so the pointer leads nowhere unread.
    "or/clackamas/milwaukie 19.508.4 -> 19.304.5",
    # 2026-10-24, surfaced when the RLDO was cut into one file per section:
    # footnote 2 of 5.050's use list, "RLDO 5.010 is subject to an
    # interpretation of the Rivergrove Planning Commission dated September 5,
    # 2002", printed inside 5.050. 5.010 is read (the layer quotes it).
    "or/clackamas/rivergrove 5.050 -> 5.010",
    # 2026-10-24, open until the SZCDC was cut into one file per section:
    # 16.40.050, PUD density "the same as that allowed in the underlying
    # zoning district, except as provided in Sections 16.40.040.D". The
    # residential PUD variants' quadplex permissions are qualified by
    # 16.40.040 C (L184-L192 of the chapter, a citation that spans two
    # sections and so stays on the chapter), and the cut files those lines
    # under 16.40.040, so the target is read.
    "or/washington/sherwood 16.40.050 -> 16.40.040",
    # 2026-10-28, batch-4 cut: one sentence to a line makes these pointers
    # visible, and a value's citation already lands in each target.
    "or/clackamas/wilsonville 4.113 -> 4.124",
    "or/clackamas/wilsonville 4.113 -> 4.125",
    "or/clackamas/wilsonville 4.123 -> 4.113",
    # 2026-10-31 (FOLLOWUPS 109 chunk 9): OTR quotes 4.138(.04)A, so 4.123's
    # pointer to the overlay is followed, and from 4.138 the pointers to 4.113
    # and 4.176, sections the layer's citations already land in.
    "or/clackamas/wilsonville 4.123 -> 4.138",
    "or/clackamas/wilsonville 4.138 -> 4.113",
    "or/clackamas/wilsonville 4.138 -> 4.176",
    "or/clackamas/wilsonville 4.127 -> 4.113",
    "or/clackamas/wilsonville 4.135 -> 4.131",
    "or/clackamas/wilsonville 4.136 -> 4.131",
    "or/washington/beaverton 20.30.05 -> 20.30.10",
    "or/washington/beaverton 60.05.25 -> 60.05.60",
    "or/washington/beaverton 60.05.60 -> 60.05.15",
    # 2026-10-31, batch-8 cut of the Washington County CDC: newly visible pointers whose target a value's citation already lands in.
    "or/washington/_unincorporated 300-2 -> 300-3",
    "or/washington/_unincorporated 307-6 -> 300-2",
    "or/washington/_unincorporated 375-10 -> 430-84",
    "or/washington/_unincorporated 390-10 -> 300-2",
    "or/washington/_unincorporated 390-11 -> 300-2",
    "or/washington/_unincorporated 390-8 -> 300-2",
    "or/washington/_unincorporated 390-9 -> 300-2",
    # 2026-12-04 (rel17 round 3, clack-gaps-1204): the townhouse plan-density hold
    # quotes 4.140 (L160), so the 4.001 pointer's target is now read from.
    "or/clackamas/wilsonville 4.001 -> 4.140",
    # 2026-12-05 (FOLLOWUPS 242 Canby cut): 16.16.010 is now section-cut and
    # quoted as 16.16/16.16.010, and its pointer to Chapter 16.21 is followed
    # by citations now landing inside 16.21's section files.
    "or/clackamas/canby 16.16.010 -> 16.21",
    # 2026-12-06 (county-cuts): 39.3140 is now a section file, and the Multnomah zone
    # sections that point to it have citations landing inside it.
    "or/multnomah/_unincorporated 39.4830 -> 39.3140",
    "or/multnomah/_unincorporated 39.4862 -> 39.3140",
    "or/multnomah/_unincorporated 39.4878 -> 39.3140",
    "or/multnomah/_unincorporated 39.4990 -> 39.3140",
}


def test_a_standards_column_cell_is_not_a_heading_in_a_marked_document() -> None:
    """Milwaukie's use tables print "Section 19.507 Home Occupation Standards"
    at the margin of a Standards column, and its real headings read
    "§ 19.303.2. Uses." -- number closed by a period. Read as a heading, the
    cell moved Table 19.303.2's notes into 19.507, and because a use gate
    quoted a row below another such cell, 19.507 counted as a section this
    layer had read from: two table notes reported as redirects out of a
    section nobody was in. In a document that marks its headings, the spelled
    period-less form is a cell. Wilsonville marks nothing and spells
    "Section 4.001 Definitions." as a real heading, which stays.
    """
    milwaukie = "\n".join(
        [
            "§ 19.303.2. Uses.",
            "Home occupation",
            "Section 19.507 Home Occupation Standards",
            "1.",
            "The limit of 4 consecutive townhouses established in 19.505.5 does not apply.",
            "§ 19.303.3. Development Standards.",
        ]
    )
    heads = _heading_lines(milwaukie, {"19"}, {"19.300"})
    assert heads == {1: "19.303.2", 6: "19.303.3"}

    wilsonville = "\n".join(
        [
            "Section 4.001 Definitions.",
            "text",
            "Section 4.005 Exclusions from Development Permit Requirement.",
        ]
    )
    heads = _heading_lines(wilsonville, {"4"}, {"4"})
    assert heads == {1: "4.001", 3: "4.005"}


def test_the_open_and_followed_rows_are_the_ones_that_have_been_read(
    rows: list[Routing],
) -> None:
    assert {r.label for r in rows if not r.followed} == OPEN
    assert {r.label for r in rows if r.followed} == FOLLOWED


def test_the_ledger_speaks_on_the_state_the_corpus_was_actually_in() -> None:
    """2026-08-24, reconstructed: the stall cited to 33.266.120.D.1.

    That is the whole state that mattered. One parking value, read from inside
    33.266.120, nothing read from inside 33.266.130, and a counted refusal
    saying Portland states no aisle. Every other check in the system was green
    on it.

    Rebuilt from the live layer rather than a fixture, because a fixture is a
    copy of a document and a copy cannot go stale in the same direction the
    original does -- if the extraction of 33.266 ever shifts, this test should
    move with it or fail, not quietly keep testing a file nobody ships.

    The reconstruction got smaller on 2026-09-01, because the corpus walked
    most of the way back to that state on purpose: the base stall IS .120.D.1
    again and there are no aisle fields to strip. What is stripped now is the
    `unit_lots` variant that carries Table 266-4, which is the only thing left
    in the layer that has ever been read from inside 33.266.130.
    """
    layer = load_rules()["or/multnomah/portland"]
    stall = layer.defaults["parking_stall_width_ft"]
    for field in ("parking_stall_depth_ft", "parking_aisle_one_way_ft",
                  "parking_aisle_two_way_ft", "parking_alley_backout_ft"):
        layer.defaults.pop(field, None)
    # 2026-12-14 (rel20 pack): parallel-read-92 read the parallel row of Table
    # 266-4 (33.266.130) into its own fields; they are stripped with the rest.
    for field in [f for f in layer.defaults if f.startswith("parking_parallel_")]:
        layer.defaults.pop(field, None)
    layer.defaults["parking_stall_width_ft"] = stall.model_copy(
        update={
            "variants": (),
            "prov": stall.prov.model_copy(
                update={"quote": "or/multnomah/portland/33.266.txt#L330-L331"}
            ),
        }
    )

    row = next(r for r in redirects(layer) if r.ref == "33.266.130")

    assert row.section == "33.266.120"
    assert "subject to the standards of Section 33.266.130" in row.text
    assert not row.followed


def test_a_redirect_is_only_closed_by_a_citation_landing_inside_it() -> None:
    """One direction of containment, not both.

    A section read has to *be* the target or sit inside it. Reading a
    chapter's other sections is not evidence anybody opened this one --
    33.266 is where both the aisle and the refusal to state an aisle live, and
    a rule letting any 33.266.x citation answer for 33.266.130 would close the
    row this ledger exists to hold open.
    """
    assert _is_followed("33.266.130", {"33.266.130"})
    assert _is_followed("33.266", {"33.266.130"})

    assert not _is_followed("33.266.130", {"33.266"})
    assert not _is_followed("33.266.130", {"33.266.120"})
    assert not _is_followed("33.266.130", {"33.266.13"})
    assert not _is_followed("33.266.130", set())


def test_a_handed_off_block_is_answered_by_reading_anywhere_inside_it() -> None:
    """Gresham hands off "Sections 9.0822 to 9.0840" and the aisle is in 9.0825.

    Codes name a block, not each section in it. Matching only the number the
    reference starts with would hold that row open forever while the standard
    it points at sits encoded three sections in -- and a ledger with a
    permanent false alarm at the top of it is a ledger people learn to skip.
    """
    assert _spans("design standards (Sections 9.0822 to 9.0840) do not apply") == [
        ("9.0822", "9.0840")
    ]
    assert _spans("FMC 19.65.030 through 19.65.090") == [("19.65.030", "19.65.090")]

    assert _within("9.0825", "9.0822", "9.0840")
    assert _within("9.0822", "9.0822", "9.0840")
    assert not _within("9.0841", "9.0822", "9.0840")
    assert not _within("9.0821", "9.0822", "9.0840")


def test_a_pointer_that_only_adds_a_term_is_not_a_redirect() -> None:
    """The regex is the whole reason this ledger is a page.

    Codes cross-reference constantly and almost none of it replaces a
    standard. Admitting "see" or "in accordance with" would report every
    chapter in the store beside every number, which is a ledger nobody reads
    and therefore no ledger at all.
    """
    assert _ROUTE.search(
        "Parking that is in a parking tract is subject to the standards of "
        "Section 33.266.130 instead of the standards of this section."
    )
    assert _ROUTE.search("Minimum density does not apply to affordable housing.")
    assert _ROUTE.search("the requirements of this chapter supersede Chapter 19.30")

    assert not _ROUTE.search("See Section 10.1700.")
    assert not _ROUTE.search("as defined in FMC 19.162, Access and Circulation")
    assert not _ROUTE.search("in accordance with the standards of Chapter 52")
    assert not _ROUTE.search("intended to control the scale of those uses")


def test_a_layer_with_no_documents_reports_nothing() -> None:
    """The state layer holds no zones and no fetched code of its own.

    Worth pinning because the alternative is a crash on an empty document set,
    and a ledger that raises for one layer is a ledger that gets skipped in
    the run that would have caught something.
    """
    assert redirects(load_rules()["or"]) == []


def test_a_reference_we_cannot_open_belongs_to_the_other_ledger(
    rows: list[Routing],
) -> None:
    """No row here is also a row there.

    The two ledgers partition the same sentences: crossrefs takes the ones
    pointing at text the store does not hold, this takes the rest. An overlap
    would mean a reference counted twice and, worse, a chapter that looks
    fetched in one report and missing in the other.
    """
    layer = load_rules()["or/multnomah/gresham"]
    unfetched = {d.ref for d in dangling(layer)}
    here = {r.ref for r in rows if r.layer == "or/multnomah/gresham"}

    assert here
    assert here & unfetched == set()


def test_the_ledger_writes_one_row_per_redirect(tmp_path, rows: list[Routing]) -> None:
    out = write(rows, tmp_path / "routing.csv")
    with out.open(encoding="utf-8", newline="") as fh:
        got = list(csv.DictReader(fh))

    assert len(got) == len(rows)
    assert {r["followed"] for r in got} <= {"yes", ""}
    # The row this ledger was built around. Open from 2026-09-01, when
    # 33.266.130.B handed the building back; closed again 2026-09-25 by the
    # alley back-out room the base case quotes from inside 130. See OPEN.
    portland = next(r for r in got if r["ref"] == "33.266.130")
    assert portland["followed"] == "yes"
    assert portland["section"] == "33.266.120"
    # Something has to still write "yes", or this assertion would pass on a
    # ledger that had quietly stopped closing rows at all.
    assert any(r["followed"] == "yes" for r in got)


def test_a_redirect_s_see_sentence_on_the_next_line_is_its_pointer() -> None:
    """A section file gives each sentence its own line.

    Gresham's "Minimum net density does not apply to affordable housing
    development. See Section 10.1700." was one line in the proof copy and is
    two in 4/4.1508.txt. Read a line at a time the redirect named nothing and
    five open rows left this ledger when the code was cut.
    """
    rows = redirects(load_rules()["or/multnomah/gresham"])
    row = next(r for r in rows if r.path.endswith("/4/4.1508.txt") and r.ref == "10.1700")
    assert "does not apply to affordable housing development. See Section 10.1700." in row.text
