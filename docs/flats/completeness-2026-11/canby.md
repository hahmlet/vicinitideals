## Canby completeness check: overlays, cross-references and defined words

I edited nothing and wrote nothing. The crossrefs and uncited ledgers were read from the CSVs already on disk. I did not re-run them, because both CSVs have uncommitted changes and re-running would overwrite them. The words, glossary and definitions modules print to the screen only, so those I did run.

**Biggest finding:** the definition ledgers do not see Canby's definitions at all. `glossary.py` finds 1 entry for Canby; every other city has 35 to 537. `words.py` marks every Canby word "silent", including lot line, setback, yard, street, lot width, height, story, grade, lot area, frontage and townhouse. In fact the store holds 16.04.010–16.04.715, about 150 definitions, one per file (`cmc.16.04.*.txt`). The scanner likely can't read the one-section-per-file layout. Every Canby word card is therefore wrong. Part C below is my own grep of the code text, not a reading of those ledgers.

### Ranked by risk of a wrong GREEN

**Could make a GREEN wrong**

1. **The objective points menu is not encoded.** 16.21.070 applies to "development that contain 3 or more units on a single lot located in any zone" (`cmc.16.21.070.txt#L3`). It needs "60 percent of the total possible points" with 10% from low-impact design (LID) items (L9–L13; 40 of 67 points, L270). The config's not-encoded note (`canby.yaml#L2108-L2110`) dates from before the 2026-10-15 ruling, which voided only the judgement criteria. A points table is not judgement. **Question:** does the menu survive that ruling, and can every green lot reach 40 points?
2. **Who decides the front of a corner lot.** The config says "The code names none" (`canby.yaml#L1989`). But 16.04.320 says: "the street lot line on a corner lot which the principal use or structure is facing. If no such use or structure exists… the street side having the shorter length" (`cmc.16.04.320.txt#L3`). The rear yard is "generally opposite the lot front" (`cmc.16.04.700.txt#L3`). If the pod's door face looks onto the longer street, the 15 ft corner rear yard moves to a line the screen treats as a 7 ft side yard. **Question:** should the front follow the pod's facing instead of `shortest` (`#L2078-L2083`)?
3. **Driveway distance from an intersection is not encoded.** On local streets it is 50 ft, "or no closer than 60% of parcel frontage" (`cmc.16.10.070.txt#L267-L275`). That is within 14 lines of the cited L281. No corpus field holds this; the uncited ledger skips it, probably because the figure is printed as `50'`. **Question:** should corner-lot drives be checked against it?
4. **Alley setback is not encoded.** "Where an existing alley is 20 feet or less in width, the setback abutting the alley shall increase to provide a minimum of 24 feet for maneuvering" (`cmc.16.46.020.txt#L9`). It is missing from the uncited ledger and the config. **Question:** does any green park off a narrow alley?
5. **C-R's own side and rear yards are not encoded.** C-R requires "ten feet where adjoining a residential zone" for interior and rear yards (`cmc.16.24.030.txt#L13,L15`). The C-R block inherits R-1.5's 7 ft side yard. Its notes claim "stricter of its own" but only lay over width and coverage (`canby.yaml#L2409-L2411`). Missing from the uncited ledger too.
6. **A flag lot's access strip is not taken out of lot area.** "Lot area means the total horizontal area… excluding the access strip servicing a flag lot" (`cmc.16.04.300.txt#L3`). This feeds the 5,000 sq ft minimum and the 13 units an acre cap. Neither the config nor any `.py` file handles it (grep for flag_pole, access_strip and similar found nothing). **Question:** flag-lot greens near the area floor?
7. **Historical Protection overlay "A" (16.38, 16.110) is unhandled.** The overlay is listed at `cmc.16.12.010.txt#L29`. The Heritage and Landmarks Commission reviews "all proposed new construction subject to a building permit on property where a Historic Landmark is locat[ed] or within a Historic District" (16.110.030, in `data/flats/books/steph-drop-2026-11-18/canby/canby-or-1.html`). The 11-18 config note names 16.110 but only clears RO, WO and H (`canby.yaml#L1876-L1892`). Can't tell whether any green is affected; it needs the landmark register and district map.
8. **Planned unit development (PUD) overlay (16.36) is unhandled.** Uses in the overlay are allowed "provided they are developed in conformance with the city's regulations and procedures for planned unit developments" (`cmc.16.36.020.txt#L3`). Those rules are in 16.70–16.76, and 16.70 and 16.72 are not held (crossrefs rows 16.70, 16.80, 10.3.35 are open). The zoning layer reads only `ZONE` (`canby.yaml#L38`), and the 2014 map check did not look for PUD. Can't tell.
9. **Downtown overlay sub-areas other than TC.** The Outer Highway Commercial area runs "along Highway 99E both south of Elm Street and north of Locust Street", with no base zones named (`cmc.16.41.020.txt#L17`). Its standards "supplement, and in some cases replace" the base zone's (`cmc.16.41.050.txt#L3`, OHC FAR 0.15 at L39). Only TC is drawn. **Question:** does Figure 11 put any C-R or R-2 green inside the OHC or Core Commercial areas?

**Open, lower risk**

10. **Vehicle access near entrances.** "within fifty (50) feet of the ground floor entrances" (`cmc.16.10.070.txt#L120`). It is already in the uncited ledger as unread and is still open.
11. **North Redwood Plan District (16.13.010).** It has subdivision and PUD criteria and lot-size averaging only (`#L15`, `#L45-L55`); nothing binds a single-lot build. However, `data/flats/books/overlays/canby/code/16.13_plan_districts.pdf` exists and I could not open it (no PDF tool). Can't tell whether chapter 16.13 holds other districts.
12. **Through lots have no `front_lot_line_through` setting.** 12 other jurisdictions have one; Canby defines a through lot at 16.04.370 L3. Probably harmless, since street and rear yards are both 20 ft. The exception is C-1 TC, where 60% of "each lot frontage" must be built at 0 ft.
13. **Wrong statement in the config.** "The stored sections define no 'street'" (`canby.yaml#L2006`) is wrong: 16.04.570 defines it as a way "which provides for public use" (`#L3`). This supports the existing private-drive reading, so the outcome doesn't change; only the note is wrong.
14. **The entrance rule is over-asked and the stored text looks garbled.** 16.21.040 is titled "for single family and two family dwellings", and B.1 reads "Additions or alterations… are exempt. or" (`cmc.16.21.040.txt#L1,L7`). The config cites it as a middle-housing rule and mentions the Large Cities Model Code (`#L2015`). It only asks more than the code, so it can't make a GREEN wrong.
15. **Already read but still open in the crossrefs ledger.** 16.40 (Hazard) was read 11-18 but its ledger row has no outcome. 16.08.120 (height exceptions) is looser. 16.41.070 (screening materials) and 16.21.030 (infill garages) don't reach the pod.

### A. Overlays: summary
- **Encoded or ruled out:** DCO/TC (`#L2434-L2613`, `#L2660`); RO, WO, H, 16.130 and 16.140 (`#L1874-L1893`); I-O overlays only C-M, M-1 and M-2 (`cmc.16.35.030.txt#L3`), all RED, so no risk (the config never mentions it).
- **Unhandled:** Historic "A" (#7), PUD (#8), DCO Core Commercial and Outer Highway Commercial off C-1 (#9), North Redwood (#11).

### B. Cross-references
Unfollowed ones that could change a number: #1 (16.49 → 16.21.070 menu), #3 and #4 (nearby text, not pointers). Already handled: the zero-lot-line pointer (`#L2214-L2216`), infill at 16.21.050 (`#L2117`), 16.64.040, and C-R's lot area via 16.18.030(A).

### C. Defined words
Where each definition sits (`cmc.16.04.NNN.txt#L3`): corner lot 310, through lot 370, lot width 380 (average at the front and rear setback lines), lot depth 315, lot front 320, yard 680/690/700/710, setback 550 (decks 30 in or less are exempt), height 230, grade plane 228, story above grade plane 567, townhouse 195, multi-family 180, floor area ratio 221, impervious surface 253, alley 060 and 570A, street 570, lot frontage 321, accessory 043, flag lot 318, lot area 300.

- **Not defined anywhere:** middle housing, driveway, story (only "story above grade plane"), and "grade" on its own. Height is measured "from the grade" (`cmc.16.04.230.txt#L3`), but only "grade plane" is defined.
- **Second definitions found:**
  - Floor area at `cmc.16.10.020.txt#L3`, for parking only. No value depends on it; parking is counted per unit.
  - Impervious surface again at `cmc.16.18.030.txt#L67`, word for word the same as 16.04.253.
  - The townhouse limits restated at `cmc.16.18.030.txt#L81` and `cmc.16.20.030.txt#L65` (groups of six, 10 ft apart). The pod is one group, so they don't bind.
  - "developed" and "employees" in `cmc.16.35.040.txt#L7`, I-O only.
  - Primary and secondary facades in 16.41.060.C, already handled.
- **Grep used:** `for the purpose[s]? of this|shall mean|is defined as|as defined in|defined as| means ` across every Canby file except 16.04.

### What I did not get to
- I could not open the 16.13 plan-districts PDF or the 16.38 PDF.
- I did not test any lot against Figure 11 or a PUD or historic map.
- I did not do a line-by-line cross-reference pass on 16.49.40, 16.22.030 or 16.16.030.

**For you to check:** the glossary scanner failure is a tooling bug. It probably affects any other city stored one section per file.

