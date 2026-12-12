# 245. Questions for Steph from the 12-04 lanes (ask once, in one batch)

[Claude] [Steph] [scan: YES]

**ANSWERED 12-05 (question tool; registered flats/rulings-1205 fc4ae4b64; lanes rulings-1205-a/-b/-strip/-shapes building):** q1 every lot; q4 RED both; q6 PD zones only; q9 hold close calls only; q16 keep held; q20 DRAW the strip into the layout (fits=pass, else fail); q22 screen decides; q23 the code's parking-lot definition decides, RED if owed; q24 assume the right; q25 yes corner; q26 side drive IS between. 12-06: Hollywood + East Corridor same as Gateway (RED); private-road lots GREEN without a paving record; q5 Hillsboro try assigned stalls (yes); measure width on odd-shaped lots (build).
**ANSWERED 12-07 (question tool; lane flats/rulings-1207, rides rel18):** q29 walkway strip IGNORE UNLESS MAPPED (coordinator extends to the other unmapped WashCo walkway rules); q16 fire dead ends KEEP HELD; q27 no driveway as placed RED; q14 untyped city streets trust when Metro + OSM both say residential; q19 Hollywood GREEN + flag (fourplex under middle-housing rules; 33.910 never defines the phrase); q12 Gresham bulbs KEEP HELD; q18 NW excused building COUNTS + flag; q3 Portland 33.420 corner entrance RED.
Also 12-07: q28 NOT single-family; q13 overlap OK; q11 each street sizes its own side; q7 keep bus streets + main roads; q2 Gresham trails ignore unless traced; q15 charge nothing; q17 owner chooses; q21 Fairview GREEN + flag.
**Still open (ask next):** q10 LUZ (scout checking what it means); plus the FYI coordinator calls.

From new-cards (flats/new-cards b0bef5337; hand-off ../vicinitideals-worktrees/new-cards.handoff.md):
1. **Wilsonville driveways:** do the city's driveway rules (distance from a corner, driveway width) apply to every lot,
   or only to lots on new streets? If every lot, a September reading is overturned (toward yellow/red).
2. **Gresham trails:** where a mapped trail crosses a lot, should the lot stay YELLOW until the trails map is traced?
   It's built that way today.

3. **Portland design-overlay corners (33.420, from oldcards-pdx 74489aa58):** outside downtown, in RX, EX and CX
   zones in a neighbourhood or town center, a corner building must have a lobby or shop entrance at the corner. Four
   townhouses have neither. Is that a design detail we ignore (stays GREEN), or design review (YELLOW/RED)? Not
   built either way yet.

4. **Milwaukie townhouse porch (oldcards-clack ea752240c):** Milwaukie townhouses must have a covered porch at least
   5 ft deep, or front steps rising 3-8 ft, between the street and each front door. The pod has neither. You ruled
   this kind of rule RED for Oregon City (11-28) and Tigard (11-30). Should Milwaukie's four-townhouse plan be RED
   too? Sandy has the same 5 ft covered porch rule (clack-gaps-1204). Recommended: yes for both, same as OC/Tigard.

5. **Hillsboro parking islands (oldcards-hbt 3d909f85a; read 12-04 at 12.50.360):** a shared parking area for 3 or
   more homes needs a 5 ft planted island at each end of every parking row, so the pod's court qualifies, and that is
   built (G->Y/R). The code exempts stalls that are "adjacent and assigned to individual units" (12.50.360#L9). If we
   assign each stall to a unit and lay them out next to it, does that count, so the island isn't needed (toward green)?

6. **Wilsonville townhouses (clack-gaps-1204 e8724bbd2):** inside an existing planned development, density is capped
   by that plan's own approved density, and we hold no PD boundaries or densities. The four-townhouse plan is now held
   YELLOW in EVERY Wilsonville zone; the quadplex-on-one-lot plan is exempt. Should only the planned-development zones
   be held (toward green)?

7. **Sandy transit streets (sandy-transit 47cf39ea7):** Sandy's rule that an entrance must be within 25 ft of a
   transit street now applies only near collectors/arterials (traced from the 2023 TSP) plus streets a bus runs on today.
   That's because the 2020 Transit Master Plan never actually defines "transit street". Keep bus streets held (safer,
   more YELLOW), or collectors/arterials only (the plan's own "reasonable" reading, more GREEN)?

FYI, coordinator call (by analogy, not a Steph ruling): Troutdale front-yard averaging (TDC 5.020.A) is built as
GREEN plus a warning, the same as Steph's 11-30 Wilsonville averaging ruling (oldcards-mult 009552727).

FYI, coordinator calls from the rel16 move read (12-04, lane clack-assumed-yellow, rides rel17; Steph may overrule):
- Unincorporated Clackamas: a lot that fits only without an ASSUMED 8 ft utility easement is YELLOW, not RED (as Gresham).
- A road width printed as a range: RED only if it fails at the narrowest, GREEN only if it passes at the widest,
  YELLOW between (as Steph's Gladstone narrowest ruling, without ever making a false GREEN).

Answered 12-04: Cedar Mill 98 ft plan width governs (Steph, rulings.yaml 2026-12-04-cedar-mill-asc12-98ft, rel17).

9. **West Linn neighbour access strips (cov-clack-a 4d092236e):** West Linn measures lot area without any strip that
   carries a neighbour's access across the lot, and we have no map of those strips. Hold every West Linn lot for a
   closer look in case one crosses it (nearly every West Linn green goes yellow), or not (built: not held)? A data
   scout is looking for a public easement layer first.

10. **Clackamas "LUZ" mark (cov-clack-a):** some unincorporated Clackamas lots carry "LUZ" on the county zoning map
   and the code never explains it. Hold such lots? Built: nothing (every such lot is already yellow or red). Scout
   checking what it means.

FYI, coordinator calls from cov-clack-a (12-05): West Linn curb cut 5 ft + 5 ft wing from the side line, a miss is
YELLOW never RED; West Linn driveway line of sight ("should", no figure) ruled out.

11. **Gladstone corner sight on a wide + a narrow street (glad-sight-240 1b241e9a8):** which street sizes the
   clear-vision triangle? Built: the narrower street decides and both sides get its bigger triangle (safe). Letting
   each street size its own side would clear more corners. (Street width is now measured; up to ~30 lots Y->G.)

12. **Gresham round cul-de-sac bulbs (gresham-minor-access 573ea60f5):** Gresham says a minor access street may not
   end in a round bulb. May the screen treat any dead end ending in a bulb as NOT minor access, however short?
   Built: bulbs still held (an older street could break the rule). Measuring freed 87 of 308 held lots.

13. **Gresham widening + sidewalk strip (behind-ground-392 6b89c0a61):** Gresham takes a strip to widen the street
   and also asks for a sidewalk strip. Built as OVERLAPPING (the code's street widths already include the sidewalk),
   not added together. Not the most cautious reading; 44 Gresham lots go red->yellow, none green. OK?

14. **City maps that draw a street with no type (leftovers-194-229-201 0ce048539):** West Linn unlabelled, Oregon
   City "not a valid street", Milwaukie blank/proposed. Count them quiet when Metro and OpenStreetMap agree they
   are residential (more greens), or keep them unknown (built: unknown)?

15. **Hillsboro open space (cov-wash 5be85b48a):** four apartment zones print no open-space row for a fourplex;
   built as charging nothing (a reading of the code). The cautious charge would be ~800 sq ft. No lot moves today.

FYI coordinator calls 12-05 (cov-wash, leftovers): King City flood area -- a lot that can't fit outside it is RED
(as Clackamas); Beaverton Cooper Mountain zones and King City town centre YELLOW until their maps are traced;
Milwaukie county roads take the county's widest width (green only if it fits there).

16. **Fire trucks past the dead-end length (census, 801 lots held YELLOW):** where a street dead-ends longer than
   the fire code's dead-end length, may the screen treat the truck as able to drive it anyway (more greens), or keep
   these lots held for a fire-marshal look (built: held)?

17. **Beaverton main street on a tie (holds-traces e04a3325c):** a commercial lot on two streets of the same rank,
   neither with a bus -- the code doesn't say which street needs building along 60% of it. Let the owner choose
   (more greens), or keep it yellow unless the building covers 60% of both (built)?

18. **Portland Northwest main-street parking (pdx-plan-measures-2 42750ce0e):** parking on a big main-street site
   must sit behind a building meeting the 12 ft ground-floor shop-height rule; homes are excused from that rule until
   2029. Does an excused building count as meeting it (more greens)? Built: no, those lots stay YELLOW.

19. **Portland Hollywood Subdistrict A:** it bans "single-dwelling residential development" without defining it.
   Do four attached homes on their own lots count? Built: held YELLOW (75 lots).

FYI coordinator call 12-05: Portland North Interstate -- walls on the mapped building lines must be at least 25 ft
high and the pod is ~19 ft, so lots within reach of a required building line go RED (as Kenton's same wording); 3
live greens become RED (1N1E22CB -07100, -07300, 1N1E16DD -20000).

20. **BIG -- planted strip by the neighbour's line (holds-reading 185ff59fd; ~900 lots; FOLLOWUPS 36's OAR strip
   question):** in Washington County, Hillsboro, Tualatin and Gladstone the code asks a planted strip beside the
   neighbour's line for EVERY parking area, houses included -- but a single house almost never has a parking area,
   so in practice only the fourplex meets it. Does the state's "same parking rules as a house" cancel the strip
   there? Yes -> toward green; no -> red where the strip blocks the fit. Built: yellow.

21. **Fairview historic demolition delay:** Fairview's board can only DELAY a demolition (up to 4 months), not refuse
   it. Built: those lots count as unprotected (can go green). Cautious alternative: yellow.

FYI 12-05 (holds-reading): Oregon City R-10..R-3.5 and West Linn R zones -- the state rule strikes the strip (the
house is spared it, so the fourplex is too); Oregon City MUC/MUD/C and Clackamas MR/HDR/commercial zones -- strip
stands (no house allowed there). ~10 Washington County lots on the county's adopted historic overlay go Y->R (demolition
review that can refuse = RED, standing rule).

FYI, coordinator calls from coverage lane cov-clack-b (12-05, flats/cov-clack-b b7bf500f7; Steph may overrule):
- Gladstone river greenway: a lot within 100 ft of the state's 1976 greenway line is "closer look" (YELLOW), as the
  county greenway rule. ~10-40 riverfront lots.
- Estacada downtown: on streets the city plans to widen, the front yard runs from the future edge; we can't yet tell
  which streets, so downtown lots are "closer look" until a street list is found (data gap, not a judgement).

FYI, from lanes overlays-204 (3913afcad) and flag-shape (beb8ea152), 12-05, applying standing rules (not asked):
- Hillsboro: the city's own historic list now outranks the state survey (Steph 11-06 rule, as Gresham/West Linn):
  67 lots RED, 15 YELLOW, ~178 held only by the state survey may go GREEN -- the move reader reads each.
- Canby wetlands from an "illustration only" city map: used for YELLOW (closer look) only, never RED.
- Flag lots whose shape can't be settled (6 G/Y, ~540 R in Hillsboro/Milwaukie/WashCo): screened both ways, worse
  answer kept (no false GREEN), not held yellow like Portland.

FYI, coordinator calls 12-05 (cov-clack-c cf18fa978, street-class-maps): Estacada Currin Creek 70 ft rule measured
from the mapped centre line widened to a 95 ft closer-look band (as county streams); Canby landmarks from the city's
Historical Sites page (5 lots RED); Hillsboro street-class map from a university-hosted copy, busier of it and the
county map; Canby county roads take the stricter of city and county spacing. Wilsonville planned streets are being
traced (lane wilsonville-future-streets) rather than left as a gap.

FYI coordinator calls 12-05 (wash-gaps-2 bf1ed7bf6): King City town-centre parks/city hall are an "illustrated" sketch
in the code, lined up to ~130 ft -- lots within 150 ft held YELLOW, never RED (127 of ~395 held, the rest released);
Beaverton Cooper Mountain habitat area -- building within 25 ft needs a special review -> YELLOW (review tiers).

Answered by standing rulings, so not asked: Happy Valley streets the city map leaves undrawn stay YELLOW (10-09
unranked-street ruling).

Carried from earlier batches (see 232/239): Multnomah lots relying on a future-street plan; North Bethany 53 ft;
Wilsonville 4.169 corner side yard (toward green); Gladstone sight by street width (239); HV center overlays yellow or
green + flag (232).

22. **Odd-shaped lots (holds-outlines 222b3c29a):** about 1,400 L-shaped, notched and flag-pole lots stay "a person has to look"
   because the app's back/side label for a line disagrees with a person's or sits on the boundary. Let the app relabel the lines itself
   (more lots screened, the app makes the call) or keep them for a person (built: held)?

23. **Washington County street connections (holds-misc c36e6608d; 257 lots):** the county excuses a fourplex from building a new
   street connection, but the same rule still covers "construction of new parking lots". Is the pod's four-car parking court a
   "parking lot"? Built: yes (257 stay yellow). No -> about 237 clear.

24. **Private road over a neighbour's land (access-street-400 fffc90e90; ~190 lots):** the only way in is a private road crossing a
   neighbour's land or the lot itself; most have their address on it, some mapped as paved. Assume the right to use it exists (as we
   assume lots are legal) and leave it to the title report, or keep them yellow (built: yellow)?

25. **Private drive meeting the street next to a lot (driveway-unread-2 aa2a5bbff):** does it count as a street corner for the city's
   driveway-distance rule? Built: yes (holds more lots; ~740 Portland readings involve one).

26. **Portland Gateway/Hollywood: is a drive past the building's side "between" the building and the street? (pdx-plan-measures
   55a5c9e41)** Gateway bans any vehicle area between the building and a street. Built: a side drive is NOT between (the screen's
   11-08 reading; 20 live Gateway greens already rest on it; coordinator call gateway-lane-between). The other reading (Portland's base
   rule treats drives to rear parking as between) would make every Gateway lot without an alley RED/YELLOW.

FYI coordinator call 12-05 (rulings-1205-b 41eeda365): Sandy's porch rule names every home's front door beside a transit street, not
only townhouses, so the one-lot fourplex is covered too (RED beside a mapped transit street, YELLOW where the map doesn't settle it).

27. **No driveway fits as the building is placed (drive-to-side-line d1311bbbb; ~426 run-142 plans, 8 green):** yellow (another
   placement might work -- built) or red?

28. **WashCo: does a row of four townhomes count as "single-family" in the county's street-connection rule? (wash-408-5 0241c7288)**
   The county lists houses and duplexes apart from middle housing. Built: NOT single-family, so the stricter connection rules reach the pod.

29. **WashCo: the county may require a 15 ft walkway/trail strip across a lot to a big neighbouring parcel (wash-408-5).** Fail or closer
   look? Built: closer look (yellow) -- the county can waive it and nothing says where it would go (7,460 lots held).

**Next batch (12-09):** T-top frontages outside Portland -- Gresham ~109, Beaverton ~13 (rulings-1209 hand-off). Steph's 12-09 'let them through' was asked for Portland only; read each city's corner-driveway wording first, ask only if it differs.
- Estacada driveway width (clackamas-small-cards 60c9bb7f3): table has a 12 ft single-family row and a 24 ft multi-family row; a fourplex fits neither by the code's definitions. Built 24 ft (safe). 12 ft would let narrower lots pass. Toward green.
- WashCo transit zones (washco-transit-431 0ad80ed2, ~20 yellow lots): '10% of the parking area planted' -- designed into the plan like the planted strip (12-05 ruling), or held yellow? Toward green.

## Next batch, added 12-10 (lane front-max-l8, flats/front-max-l8 575199a87)
- **King City corner front maximum:** the code calls every street side a front, but its table gives a corner lot a smaller yard on the second street. Does the 26 ft maximum distance from the street apply on both streets of a corner, or only the main one? Built meanwhile: corners pass only within 26 ft of both streets, otherwise YELLOW.
- **Gresham through lots (a street at each end):** coordinator call extends Steph's "main street only" corner ruling to these, so the half-frontage building rule is owed on the main street only. Confirm, or should both ends owe it? (If both: those lots go back to YELLOW/RED.)
- **Clackamas planned rapid-transit bands (lane clack-transit-trace 95852b94a):** the county's rail-plan map (Map 5-8c) draws planned rapid-transit routes as broad bands (e.g. north of Sunnyside Rd), not on named streets. The code counts a street with planned rapid transit as a "major transit street". Should a lot beside one of those bands be treated as on a major transit street? Built meanwhile: those lots stay YELLOW on it and never go GREEN.
- **Beaverton parking curb (lane cards-live-wash a9e4ce47f):** Beaverton's engineering manual wants a curb set 6 ft in from the property line along parking-lot spaces. You ruled 11-28 that the pod's drive is a home driveway. Do the pod's four parking spaces count as a "parking lot" that needs the curb? Built meanwhile: a lot that fails only on the curb stays YELLOW. (North Bethany Shackelford Rd 39 ft, the wider of 37-39, is a coordinator call by analogy with Springville; not asked.)

**Answered 12-10/12-11 (question tool):** neighbour drives green+flag; Gresham through lots main street only; Beaverton curb required (curb-only miss YELLOW); WashCo 10% planting designed in; King City both streets; Clackamas rail bands YELLOW; Estacada 12 ft; Multnomah urban-service relief: find the map first. Lanes rulings-1210, rulings-1211, mult-usd-scout. T-tops outside Portland: lane ttops-outside-pdx reads each city's wording first.
