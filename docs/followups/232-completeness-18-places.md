# 232. "Do we have everything?" for the other 18 places (11-29, credit tier 2)

[Claude] [Steph: questions in rank18 section 3, ask after the encoders try] [scan: YES -- several likely false GREENs]

The 11-29 credit run finished the completeness check for the 18 places 222 did not cover (reports in
[docs/flats/completeness-2026-11/](../flats/completeness-2026-11/), one per place; the ranked, spot-checked list is
[rank18.md](../flats/completeness-2026-11/rank18.md)). Rivergrove's report was lost, but Rivergrove and Johnson City
are switched off (eligible: false), so nothing is at risk there.

**Checked by the coordinator 11-29:** the worry that the FEMA flood layers only run in Multnomah is unfounded. The
quadfit_ow fema_sfha layer (4,180 features) spans x 7.46M-7.86M, y 516k-758k (state plane ft), i.e. all three counties.
The `coverage:` block in overlays.yaml only lists Multnomah grades; that is documentation, not the run's reach.
Fix the stale "TDC Ch 14" citation (Troutdale's code, cited as Tualatin's) when overlays.yaml is next touched.

**Likely false GREEN, text held, CONFIRMED by the ranker (rank18 section 1) -- encoder lanes, rel14:**
- Fairview 65% impervious cap (70% RM), 19.30.030 #L225-L230.
- Wilsonville PDR-1..6 min lot width/depth missing (4.124 #L91-L109); Willamette Greenway CUP (4.508), needs a boundary.
- Sandy: FEMA flood-zone ban except SFR/duplex (17.60, now held); Bornstedt R-2/R-3 75% coverage incl. paving
  (17.54 #L317); density lesser-of formula (17.30) needs the restricted-area map.
- Canby: corner-lot front = the street the building faces (16.04.320) -- config says "names none"; C-R 10 ft side yard
  next to residential (16.24.030).
- Tualatin: a front lot line definition exists (tdc.txt #L1750-L1754) -- config says none.
- Estacada: driveway 50 ft from an intersection + street-class spacing (16.116.010); 3-6 lot drive = private road
  (20 ft, PC approval; townhouse path only); side setback grows with a high sill (sloped lots).
- Sherwood: stall 9 x 20 ft, aisle 24 ft (16.94) not encoded.
- Flag lots: pole excluded from lot area in Tigard, Canby, Estacada (+ Cornelius, Durham per reports); Tigard 10 ft
  flag side setback. flag_lot.yaml covers only Portland and Multnomah uninc.
- Wilsonville 4.169 corner lots: front setback on both streets (needs Steph, see below).
- CAN'T TELL (read in the lanes): Troutdale 8.120.B.1.a(ii) single-family setbacks for a quadplex; Troutdale airport
  approach/transitional surfaces below the conical surface (needs runway geometry).

**Documents to fetch (standing download OK):** rank18 section 2 (Multnomah MCC 39.4900-39.4965 + Part 5; Multnomah
county overlay maps already on disk under data/flats/books/overlays/multnomah-county/ but unread; Wood Village 730;
Sherwood 16.60; Happy Valley 16.35-16.37; Troutdale Ch 4/7; Tigard 18.510; Tualatin Ch 31 + 68 (in tdc.txt, not cut);
Cornelius NRPP Table A; Durham zoning map; and the rest listed there).

**Reading-tool blind spots (rank18 section 4) -- these are reading-accuracy faults, so they stay priority:** crossrefs
misses bare "See 210.340", named-but-unnumbered references, "Part N", second numbers after "and", wrapped numbers,
TOC lists; counts page headers as references; uncited misses bare "65%"/"50'"; glossary picks wrong entries (Canby
one-section-per-file gives 1 entry, Tigard height, Wilsonville height/frontage, Sandy density/story, Multnomah height
and street); config notes claiming "not encoded"/"names none" when false (Tigard, Tualatin, Canby, Gladstone);
which lot width the engine measures (at the building line vs midway) is untraced. Overlaps the wave C
ledger-blindspots and glossary-beyond branches -- build on them.

**Questions for Steph (rank18 section 3; ask once, after the lanes say which ones the standing rulings already
answer):** Wilsonville 4.169 vs 4.113(.02) corner side yard; Tualatin front-door rule vs shortest-line definition;
Canby corner front by building facing; Tigard rowhouse 48 sq ft porch (likely answered by the 11-08/11-28 porch
rulings -> RED); Troutdale 3.130.B conflict; Estacada "no other reasonable access"; Gladstone MR middle-housing
definition; alleys/shared drives as streets (Happy Valley, Wood Village, King City); and the others listed.

Item 204 also needs updating: Sandy 17.60 is now held; the Multnomah county overlay maps are on disk, unused.

**11-29/30 lanes (all on origin/flats/estacada-tsp, ride rel15):** mult-docs-232 (MR-4/LR design review + county overlay flags; county road-width hold being lifted with the max DCM width), docs-b2-232 e24ed032 (Troutdale airport surfaces computed, strict reading; Troutdale 20 ft unit-lot frontage; Durham NRO traced from the 2009 map; Tigard 18.510 no change), docs-b1-232 (running), blindspots-2 (running), mil-wl-read 5683beb8 (Milwaukie corner radius).
Left: Cornelius (339-page scanned ordinance, CWS behind a browser check); Troutdale city airport map not found -- the Port report + FAA 5010 say B-II-Visual, which would hold ~435 acres instead of ~1,040; not applied (TTD circling approaches may make Part 77 wider; check the FAA approach plates before relaxing). Tigard flood fringe Y->R only = Someday.

**More 11-29/30 lanes:** docs-b1-232 99b57e62 (Wood Village airport surface TC yellow, LR paving cap; Sherwood lot-of-record R->Y; Tualatin 20 landmarks; HV chapters read) -- PACK: B1 added a fact with no flags.yaml entry (one test fails). hv-trace-232 ad5b0353 (on b1): HV Pleasant Valley (city layer) + Carver (traced + city layer, union) overlays -> YELLOW; Sherwood landmarks chapter read, no list published. blindspots-2 956b98c7 (reader fixes; routing/missed ledgers stale -- regenerate at pack). pws-gw running (Gresham + Wilsonville PWS + two quadfit lot-width cites).
OPEN READING (not a Steph ruling): does OAR 660-046 middle-housing let a fourplex on an existing lot in HV Pleasant Valley / Carver skip the master plan (check 660-046 master-planned-community provisions)? READ 11-30: UNCLEAR (660-046 MPC definition needs a city-adopted plan; same-process + same-dedication clauses favour the city; closed siting list favours the builder). Stays YELLOW; Steph batch question: HV center overlays yellow, or green + flag?

**11-30 credit:** TTD approach (49f102bb3, flats/credit-ttd-approach): FAA lists RNAV (GPS)-A, so the strict Troutdale surfaces stay (~1,040 acres YELLOW). It's circling-only, so 77.3 'visual runway' could still apply; settling it needs the approach chart and the Port's airport layout plan. Cornelius Table A: not found in any archive. It wouldn't free lots anyway, because the NRO needs a PUD of 1 acre or more (cmc.18.110.pud.txt#L31), so those lots stay YELLOW. Closed. Gladstone sight row -> item 239.

**11-30 Wilsonville corner (credit RO, out/t3-wilsonville-corner.md):** today the street side carries the front setback (15/20 ft), which is the stricter reading. Reading B uses the 4.113 corner side yard (10 ft or 20% of width, 10 ft minimum), because 4.169 is headed "Double-Frontage Lots". No Wilsonville ruling was found in the first 635 lines of rulings.yaml; check the rest before asking. It is toward green only, so it goes in a batch question to Steph.

**11-30 status check:** every section-1 encoder item is ALREADY ENCODED on rel15. Checked by the gaps-232-rest and flag-pole-232 lanes: Fairview cd3fb2320; Wilsonville PDR + Sandy Bornstedt 9f4543a5c; Canby C-R c50a96752; Estacada spacing ec72fa44e; Sherwood stall cd3fb2320; flag poles c50a9675. One added test: flats/flag-pole-232 2f04222e. Durham has no pole rule. Left: the Steph questions (q232-triage lane is sorting them against the standing rulings) and the section-4 reader blind spots.

**11-30 dedicate-sandy-glad 5f324345e:** Gladstone and Sandy dedication take the widest width; Estacada 4-lot drive form held YELLOW. Open toward-green questions for a later Steph batch: (1) Gladstone accepting narrower widths on existing streets (coordinator keeps the widest); (2) Estacada shared drive as a separate tract or an easement. Not done: tracing the Gladstone/Sandy printed street-class maps; Gladstone on-site walkway rule; Estacada private-road clear-sight corner.
