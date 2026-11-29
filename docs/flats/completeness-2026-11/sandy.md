I've answered all three for Sandy (A, B and C), with one gap: I didn't check the live zoning layer, so whether flood-zone lots actually come out GREEN is unconfirmed. I edited nothing and made no rulings. Both ledgers ran: `crossrefs` and `uncited` rewrote `data/flats/crossrefs.csv` and `uncited.csv`.

In the crossrefs ledger, every Sandy row points at other city codes (Titles 12, 13, 15) or at ORS/OAR. Only four rows bind a value, and all four have an outcome. So the open items below are things the ledgers miss, or lines `uncited` lists as unused without anyone having decided them.

Paths below are short forms: `D/` is `flats/provenance/docs/or/clackamas/sandy/` and `cfg` is `flats/config/jurisdictions/or/clackamas/sandy.yaml`.

## Ranked by whether it could make a GREEN wrong

**1. Yes: the Flood and Slope Hazard overlay is not held, and inside it Sandy forbids the building outright, not just with a permit.** `cfg#L611`: "Flood Slope Hazard and Cultural and Historic Resource: not held by FLATS for Sandy."
- Inside the overlay's restricted areas, only "a single-family residence or duplex on a legal lot" may be built (`D/sdc.17.60.txt#L193`, `#L415`).
- In the federal flood zone: "No new residential structures ... with the exception of Subsection 17.60.40.B.3 [single-family/duplex] ... shall be permitted" (`#L660`).
- It also sets building-free strips (`#L336-L348`): 80 ft from Tickle Creek and fish-bearing streams, 50 ft from other perennial streams, 25 ft around wetlands, and 25 ft from the top of any 25% slope break.
- Our ground-slope screen does not cover the 25 ft back from a slope break or the stream and wetland strips.
- Open question: does the statewide floodplain fact (`flags.yaml#L2045`, still pending) or the resource-permit flag (`#L1599`) fire on Sandy lots? Even if it does, that flag treats the problem as a permit to price, while Sandy prohibits a 4-unit building there.

**2. Yes: Sandy's density cap shrinks on lots with restricted ground, and we don't apply that.** `D/sdc.17.30.txt#L77-L85`: the maximum is "the lesser of" net site area × the zone maximum and unrestricted area × the zone maximum × 1.5.
- The config's maximum-density fields have no measured-on adjustment at all (`cfg#L723`, `#L879`, `#L1034`).
- Example in R-1 (8 per acre): a 0.5 acre lot with 0.2 acre of stream buffer can hold 0.3 × 8 × 1.5 = 3.6 units, rounded down to 3 (`#L95`), so the 4-unit pod fails.
- `uncited` lists only the minimum-density line (L31), not this one. The minimum also uses unrestricted area (`#L73`) while we use net area; that is stricter than the code, so it can only cause a false RED.

**3. Yes, inside the Bornstedt Village overlay (R-2/R-3, multi-family path): a 75% coverage cap that counts paving.** `D/sdc.17.54.txt#L317`: "Maximum—75 percent maximum for multi-family."
- The definitions chapter counts gravel and paving in coverage: "percent of a development site covered, including all gravel and paved surface areas and areas encompassed by buildings" (`D/17.10/17.10.30.txt#L574`).
- The config has R-2 coverage `exempt: true` with no Bornstedt version (`cfg#L887-L890`, same for R-3). `uncited` lists the line but nobody has decided it.
- The building plus its parking and drive can top 75% on a tight lot.

**4. Can't tell: on-street parking for new partitions.** `D/17.98/17.98.200.txt#L10-L12`: new subdivisions and partitions must provide "one on-street parking space within 300 feet of each single family residence or duplex"; multi-family is exempt. It is reached from `17.98.20.txt#L31` and is neither encoded nor in either ledger.
- Question: on the four-lots path (each home on its own lot), does a row house count as a "single family residence"? The parking table groups "single family detached/attached".

**5. Can't tell: parking-lot planting strips.** `D/sdc.17.92.txt#L207` requires 5 ft buffers "from adjacent properties and the public right-of-way", and on-site plantings "between parking bays and vehicle maneuvering areas". Trees must be "dispersed throughout the lot" (`17.92/17.92.30.txt#L10`), in planters at least 5 ft across (`sdc.17.92.txt#L34`).
- The lot-line strip is already covered (`cfg#L779`, 5 ft). The interior strips are not.
- The width points to "Subsection 17.82.10.D", which does not exist: 17.82.10 is a single sentence (`sdc.17.82.txt#L20`).

**6. Yes on some lots: land taken for wider streets, parks and trails is assumed to be zero.** `cfg#L877-L878` assumes no land dedicated for public use.
- The code requires street dedication wherever existing right-of-way is too narrow, for any development, not only land divisions (`D/sdc.17.84.txt#L849`). That shrinks the lot, moves the setback line and cuts net area.
- Parkland must be dedicated at multi-family design review (`sdc.17.86.txt#L20-L35`). A fee is accepted instead only when the land is not on the 2022 Parks and Trails Master Plan Maps 8/14 (`#L189-L193`). We don't hold those maps.
- Trail land on the 2023 Transportation System Plan's Figure 12 must also be dedicated (`sdc.17.84.txt#L845`). Not held either.

**7. Yes, but already known: through lots.** 17.80.20 puts 20 ft on "front, rear, and side yards" along collectors and arterials (`D/17.80/17.80.20.txt#L4-L5`). `cfg#L605-L607` says the rear-yard case is not encoded.

**8. Low: the hillside chapter.** "No development ... is permitted within areas with slopes greater than 25 percent" (`D/sdc.17.56.txt#L184`). Applicability: `#L18`.
- Our slope screen already keeps the building and parking off ground steeper than 15% (`flags.yaml#L1088`).
- What's left: lots steep only on the coarse elevation map (YELLOW with a flag, `flags.yaml#L1479`), and the report requirement for development near steep slopes (`#L142-L144`), which adds cost but isn't a ban.

**9. Low: local historic designations.** Not held (`cfg#L611`). Demolishing a designated landmark goes through `D/sdc.17.62.txt#L233` onward. It matters only if the lot already has a landmark on it; the state historic-listing flag exists (`flags.yaml#L1433`).

**10. Low: vision clearance.** Triangles of 30 ft (street/street) and 20 ft (street/alley), measured from curb lines (`D/17.74/17.74.30.txt#L16-L17`). Not encoded (`cfg#L610`). The 10–20 ft setbacks probably clear it, but that can't be checked without curb lines.

**11. Low: tree retention.** It applies only to properties over 1 acre (`D/sdc.17.102.txt#L63`), and the trees can stand anywhere on the site. Inside Bornstedt it is 6 trees per acre, or 9 within 300 ft of the flood overlay (`sdc.17.54.txt#L555`).

## A. Every overlay and special area the code names
The zoning chapter's own list is Cultural and Historic Resource, Flood Slope Hazard and Specific Area Plan (`D/sdc.17.30.txt#L29-L32`). The code also names:
- **Hillside Development Overlay District Map** (`sdc.17.56.txt#L18`): not on that list, not handled; see item 8.
- **DOGAMI slope-hazard areas** (same line): trigger reports only.
- **Federal flood zone** (`sdc.17.60.txt#L62`): see item 1.
- **Transit streets** (17.82): every collector and arterial, plus streets in the 2020 Sandy Transit Master Plan, which we don't hold. The entrance rule is already parked as `unclear` (`cfg#L400-L410`).
- **Collector/arterial setback** (17.80): encoded, charging 20 ft on every street.
- **Bornstedt Village**: encoded (`cfg#L1277-L1304`) except the coverage cap (item 3). Its Highway 211 parkway rule is landscaping only (`sdc.17.54.txt#L433`).

There is no 17.58 in the stored code and no held text refers to one. 17.64 is "Reserved": the old planned-development chapter was repealed (`sdc.17.64.txt#L6`).

## B. Cross-references near cited lines
- **Followed but not encoded:** density procedure 17.30.20 (items 2 and 6); on-street parking 17.98.200 (item 4); landscaping 17.92 (item 5); vision clearance 17.74 (item 10); through-lot rear yard 17.80.20 (item 7).
- **Target not held:** the 2023 Transportation System Plan (street classes; handled by charging 20 ft everywhere), the 2020 Transit Master Plan, and the 2022 Parks and Trails Master Plan maps (item 6).
- **Broken references (harmless):** `17.10.30.txt#L259` sends density transfer to "Section 17.60.120", which is the Disclaimer (`sdc.17.60.txt#L924`); the transfer rule is 17.60.100 (`#L862`). Item 5's "17.82.10.D" also doesn't exist.

## C. Defined words: second definitions found
I searched every chapter outside 17.10 for "for the purposes of", "means", "is defined as" and "shall mean".
- **Density:** `words.py` picks "Density, gross" (`17.10.30.txt#L254`), but our values use "Density, net" (`#L256`). Two more net-area definitions exist: "Acre, Net" (`#L29`) and net site area (`sdc.17.30.txt#L52`). They agree on the dedicated-land exclusion.
- **Coverage:** `#L574` counts paving (item 3).
- **"Oriented toward":** three definitions: Facing (`#L323`), 17.82's version, which adds "within 25 feet" (`sdc.17.82.txt#L30-L38`), and Bornstedt's (`sdc.17.54.txt#L456`). All three are already captured in `cfg#L400-L429`.
- **Building line:** two definitions, `#L186` (a plat line) and `#L187` (the front setback line). Question: which one does Bornstedt's "minimum lot width at building line" (`17.54/17.54.80.txt#L8`) mean?
- **Row house:** two definitions, `#L162` and `#L772`. The config cites L162; they don't conflict.
- **Setback:** a second meaning for the flood chapter only (`#L788`).
- **Driveway and "shared private driveway":** not defined anywhere. The reading in `cfg#L615-L620` (the building's one drive serving four homes counts as a shared private driveway) rests on undefined words.
- **Townhouse:** not defined locally. It comes in only through ORS 197A.420 (`#L631`).
- **Corner lot (`#L572`), through lot (`#L599`), flag lot (`#L337`), front lot line (`#L583`), lot width (`#L601-L602`), grade (`#L416`), height (`#L444-L452`), story (`#L833`):** no second definition anywhere. The only other height-measuring sentence is for screening (`sdc.17.92.txt#L230`). The front lot line of a flag lot is undefined.
- **Tool slip:** `words.py` also shows the half-story text (`#L431`) as Sandy's "story". Nothing depends on it, since no zone limits stories.
- **Stale comments in the config:** `cfg#L358` says "L553" and `cfg#L363` says "L563"; the actual lines are 572 and 583. The `quote:` fields themselves are correct.

## For you to check
- Whether `zoning_sandy` carries the flood overlay polygons, and whether the statewide floodplain flag fires on Sandy lots. This decides how big item 1 really is.
- Items 4 and 5, plus the building-line question, need a ruling from Steph.

