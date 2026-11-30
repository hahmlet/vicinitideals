I answered all three questions for Happy Valley. Four of its overlay chapters have never been fetched, and one of them, flood management, could make a GREEN wrong. Cross-references near our cited lines are almost all followed. Two definitions need a check of how we measure. I edited nothing and made no rulings.

**What I ran:** `flats.encode.crossrefs` and `flats.encode.uncited`, which rewrote `data/flats/crossrefs.csv` and `uncited.csv`; both were already modified in the working tree. I couldn't run my own scan script (`uv run python -c` and stdin both needed approval), so B and C were done with grep.

## A. Overlays and special districts — ranked by risk to a GREEN

The full Title 16 contents page (`data/flats/books/sight-manuals/happy-valley/t16.html`) lists Article 16.3 as 16.31–16.37. We hold only 16.31, 16.32 and 16.34. The config's own note says the article runs "through 16.37" (`happy-valley.yaml#L669`).

1. **16.35 Flood Management Overlay Zone — not held, not mentioned anywhere in the config. Could make a GREEN wrong: yes.**
   - The contents page lists "§ 16.35.010 – § 16.35.080". Held text names the zone: "Natural Resource Overlay Zone or in a Flood Management Overlay Zone" (`16.42.landscaping.txt#L624`), and "an environmental overlay district in Chapter 16.32, 16.34, or 16.35" (`16.63.land-divisions.txt#L1285`).
   - Held text in a stricter direction: "in a 100-year floodplain shall comply with the National Flood Insurance Program … including elevating structures above the base flood elevation" (`16.63.land-divisions.txt#L169`).
   - The crossrefs ledger lists 16.35 with binding=0, reached only from 16.63.130, so it never ranks.
   - The only layers wired in are `happy_valley_nroz` and `happy_valley_slope` (`yaml#L108`). The `FACT-IN-FLOODPLAIN` flag is still pending (`flags.yaml#L2045`).
   - **Question:** does the natural-resources (NROZ) map cover the flood areas, or does a Happy Valley lot in a floodplain grade as clear land?
2. **16.36 Pleasant Valley Neighborhood Center Overlay — not held. Can't tell.** No held document names it, so the crossrefs ledger can't see it. Grep for "pleasant valley" finds nothing in the stored text or the config.
3. **16.37 Carver Riverfront Center Overlay — not held. Can't tell.** Same situation: no held text names it.
4. **16.33 Historic Properties Overlay — not held. Low risk.** It applies only to designated properties. FLATS holds the state historic register (`flats/config/historic/state/...`). **Question:** are Happy Valley's local landmarks in that list?
5. **16.21 Land Use District Administration — not held.** This is the chapter that sets up the zones and overlays ("See also Chapter 16.21", `16.12.definitions.txt#L29`). The config quotes 16.21.020 at `yaml#L3490`, but no held document contains it. **Question:** where did that quote come from?

Already handled, for the record:
- 16.32 and 16.34 send a lot to REVIEW via flags (`yaml#L106-118`).
- Rock Creek PMU, Eagle Landing (RCMU) and the East Happy Valley commercial centre (MCC) are encoded with no quadplex.
- The Town Center Plan Area is noted at `yaml#L239`.
- The Aldridge Road Subarea sits inside 16.32.045.

## B. Cross-references near cited lines

I grepped "pursuant to / subject to / per / in accordance with / see / comply with" plus a section number in 16.22.010–.060, 16.41.030, 16.42.020/.030, 16.43.030, 16.44.010 and 16.44.120.

- **Followed or dispositioned:** 16.42.080, 16.63.020(F), 16.63.130, 16.61, 16.62.020-1, 16.69.x, 16.71, 16.65 and 16.43.030(H). 16.44.020 (wireless), 16.44.040 (mobile homes) and 16.44.080 (neighbourhood commercial) only govern uses that aren't our building.
- **One unfollowed, not held:** "Garages shall comply with the front yard setback standards of Clackamas County ZDO Subsection 1604.06(F)" (`16.22/16.22.050.txt#L471`). We don't hold ZDO 1604. The ledger shows it at binding=0 with no outcome. It sits in the accessory-structure list, so it reaches a detached garage, not the building itself. Low risk; it only matters if our design ever includes a detached garage.
- **A ledger row that could be closed:** uncited.csv marks "Any use which is required to provide off-street parking for five or more vehicles shall provide buffering…" (`16.42.030.txt#L278`) as unread. That line is in subsection J, and 16.42.020 exempts it: quadplexes and townhouses "are not subject to Section 16.42.030(D), (F), (G), (H), (J) and (K)" (`16.42.020.txt#L4`). It's harmless.
- **Not done:** I didn't scan "except as" sentences that carry no section number. My scan also covered only the main cited sections, not every cited line plus or minus 12 lines.

## C. Defined words — ranked

The search for a second definition (`for the purposes of this section|as used in this|shall mean|is defined as|means the`) found nothing that redefines a dimensional word outside 16.12. It turned up only tree hazard, hybrid car, loading and density-bonus terms.

1. **Alley (`16.12.definitions.txt#L1685`): "An undedicated private right-of-way". Could make a GREEN wrong: possibly.**
   - The definition lists the alley as street type 7 under "Street". "Street lot line does not include lot lines that abut an alley" (`#L908`). "Private street" (`#L1388` area, type 9) uses the same words.
   - The config's `private_drives` block (`yaml#L3948-3962`) treats a private tract as a street but says nothing about alleys.
   - **Question:** a dedicated public alley doesn't meet this definition of alley, so is it a "street" (a public right-of-way)? If so, the lot becomes a corner or through lot with street setbacks. How does the street-finding step treat public alleys in Happy Valley?
2. **Finished grade, the height datum (`#L750`).** Height is measured from "the lowest point of elevation of the finished surface … between the building and a line five feet from the building". The base tables say "Building height is measured pursuant to Chapter 16.12" (`16.22.residential.txt#L1321`).
   - The config's note on the definitions chapter (`yaml#L246-268`) calls it "nothing_here" and doesn't mention this.
   - `designs/model.py#L471` tests the design's stated height, with no allowance for slope.
   - Risk is low because the maximum is 45 ft. **Question:** is the lowest-grade datum handled anywhere for sloped lots?
3. **Lot coverage vs building footprint.** Lot coverage counts "decks, stairways and entry bridges that are more than 30 inches above grade" (`#L887`). Building footprint uses "more than six feet above grade" (`#L249`). "Building coverage" just points to lot coverage (`#L246`). If our design has stoops or decks between 30 inches and 6 ft, coverage is understated. Can't tell without the design.
4. **"Street frontage" (`#L1706`)** is defined as a frontage road: "A street parallel to and adjacent to arterial street…". Yet the zone tables print "Street frontage (minimum)" (`16.22.020.txt#L180`, `.030#L175`, `.040#L154`), and the config uses the phrase 5 times. The plain-meaning definition is "Frontage" (`#L731`). This is a wording ambiguity for whoever owns rulings; probably harmless.
5. **Through lot vs double-frontage.** A through lot is "frontage on more than one street" (`#L932`); a double-frontage lot is "two parallel or approximately parallel streets" (`#L952`). The residential tables use only "corner lot", and "through lots" appears only in industrial 16.25 (`16.25.industrial.txt#L109`). Low risk.
6. **Captured, no second definition found:** corner lot (`#L884` points to `#L924`; config `#L563-588`), front lot line (`#L728` points to `#L899`; config `#L967-997`), lot width (`#L955`), lot depth (`#L890`), setback (`#L1370`, measured to the foundation, which loosens), yard (`#L1926`), townhouse (`#L583`), quadplex (`#L574`), attached structure (`#L172`), attached duplex (`#L568`; in the config), middle housing (`#L1015`).
   - "Floor area" has a second definition at `16.44.special-standards.txt#L1614`, but it sits in 16.44.080 (neighbourhood commercial), so it doesn't touch our building.

## Not done
- Story (`#L1632`: a basement counts as a story if the floor above is more than 5 ft above grade). I didn't check whether any Happy Valley standard is written in stories.
- I didn't compare the state OAR 660-046 definitions against Happy Valley's.

## For you to check
The top three are the A1 flood question, the C1 alley question and the C2 grade-datum question. Fetching 16.35, 16.36 and 16.37 (all in the same Article 16.3 print the config already uses, per `yaml#L669`) would settle A1–A3.

