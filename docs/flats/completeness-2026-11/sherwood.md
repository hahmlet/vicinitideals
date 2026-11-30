## Sherwood completeness check: overlays, cross-references, defined words

**Short answer to Steph's three questions:**
1. **Overlays:** no. Every overlay or special area the stored code names is either encoded or doesn't affect the building.
2. **Cross-references:** not all of them. Three unread places could change a number for the building, and the crossrefs ledger misses or under-ranks all three: Chapter 16.60 (yards for through and corner lots), the 16.144.030 natural-areas rule, and the parking-stall size rule.
3. **Defined words:** one second definition we haven't captured could matter: the "parking space" size. The rest are listed in C.

I edited nothing and made no rulings. I ran both ledgers as the brief asked. The full-corpus crossrefs run, which rewrites `data/flats/crossrefs.csv`, was still going when I finished. Both CSVs were already modified before I started.

### Findings that could make a GREEN wrong, worst first

1. **Chapter 16.60 "Yards" is not held, and the ledger can't see it.**
   - Our copy of 16.58 stops at the start of 16.60 (`sherwood.yaml#L207`, `end: "Chapter 16.60"`). Its last lines list what follows: "16.60.010 Through Lots / 16.60.020 Corner Lots / 16.60.030 Yards" (`sdc.16.58.vision-clearance.txt#L152-L155`).
   - The crossrefs ledger lists only 16.60.040, found in the Old Town chapter and ranked not binding. It misses 010 to 030 because they appear only in that list of sections.
   - The definition of "Yard" defers to the rest of the code: "except as otherwise provided by this Code" (`sdc.16.10.definitions.txt#L1049`).
   - The config never mentions through lots (grepped "through": no match).
   - **Question:** what yard rules does 16.60 set for through and corner lots? Fetch it.

2. **Parking stall and aisle sizes are not encoded.**
   - 16.94.020 B.1: "For the purpose of this Chapter, a 'parking space' means a stall nine (9) feet in width and twenty (20) feet in length." Up to 25% may be 8×18 compact stalls (`sdc.16.94.parking.txt#L857-L864`).
   - Table 2 at 90°: a 9 ft × 20 ft stall needs a 24 ft aisle (`#L889-L890`).
   - The config has no `parking_stall_*` or aisle fields (grepped "stall|aisle": only the stall count at L405-410). The design's default stall depth is 18 ft (`flats/designs/model.py#L208`).
   - With four stalls, one may be compact, so three need 20 ft depth. If the screen falls back to the design's 18 ft, a tight rear parking court could pass when it shouldn't.
   - The uncited ledger doesn't flag these lines either.
   - **Question:** confirm the fallback, then encode 9×20 and 24 ft.

3. **16.144.030 (Wetland, Habitat and Natural Areas) changes the dimensional table directly and is not held.**
   - "Except as modified under Chapter 16.68 (lnfill Development), Section 16.144.030 (Wetland, Habitat and Natural Areas), or as otherwise provided, required minimum lot areas, dimensions and setbacks shall be provided in the following table" (`ord.2022-004.16.12.030.txt#L10-L12`).
   - The ledger has it with binding = 0. That's probably because the table values quote the `sdc.16.12` file, not this ordinance file.
   - Related pointers we don't hold:
     - "environmental resources … see Divisions V, VIII, IX" (`sdc.16.12.residential.txt#L481-L483`). This is a text reference, so no ledger catches it.
     - Metro Habitat Map V-2 (`sdc.16.10.definitions.txt#L709-L711`).
     - Clean Water Services vegetated corridor (`#L247`).
   - **Can't tell** whether it tightens or loosens anything. **Question:** fetch 16.144, and check whether the screen has a habitat or vegetated-corridor layer for Sherwood.

4. **"Story" counts under-floor space, and "grade" is never defined.**
   - Under-floor space counts as a story if the floor above it is "more than six feet above grade for more than fifty percent (50%) of the total perimeter or is more than twelve (12) feet above grade at any point" (`sdc.16.10.definitions.txt#L876-L879`).
   - The cap is 2 stories (`sherwood.yaml#L653-655`). On a sloping lot the building could count as 3.
   - The 16.10 glossary has no "Grade:" entry; a search of every stored Sherwood file finds no definition. "Lowest grade" also sets the height measurement point (`#L84-L86`).
   - **Can't tell** without slope. **Question:** does the screen look at slope for the story count?

5. **Corner-lot "width" and "frontage" are defined in ways that pull against each other.**
   - **Width:** for a corner lot it is "the horizontal distance between the front lot line and a side lot line" (`#L512-L514`). But the config treats both street lines as fronts (`sherwood.yaml#L504-509`), so which front is meant?
   - **Frontage** has two definitions:
     - "Frontage": "the shortest side of a corner lot facing a street, shall not be deemed the lot frontage" (`#L362-L364`).
     - "Lot Frontage": measured at the street line (`#L492-L493`).
   - The config sets `min_frontage_line: front` (`#L632-636`) and doesn't say which front it means on a corner lot.
   - Probably conservative. **Question:** which line does the screen test?

6. **Low risk:**
   - **16.12.040 C** requires the front yard to be "fully landscaped excluding paved off-street parking areas, paved pedestrian paths, and utility areas" (`sdc.16.12.residential.txt#L476-L479`). A driveway is not named in that list. The config doesn't cite 16.12.040 at all (grep: none). The uncited ledger shows the 16.12.040 A garage-size table lines (L470-473) as unread but doesn't show this one.
   - **Setback** is measured from "a public street right-of-way line" (`#L743-L745`), but the config counts private drives as streets (`#L332-346`). It's unclear what the setback is measured from along a private drive.

### A. Overlays and special areas (handled, or can't move a GREEN)
- **Flood Plain Overlay (FP)** (`sdc.16.04.districts.txt#L23`; 16.12.050 at `sdc.16.12.residential.txt#L485-L486`): handled as narrows-only (`sherwood.yaml#L65-74`). That note says flood hazards come from their own map layers. **Check** that layer actually covers Sherwood.
- **Old Town Overlay:** ruled out under zone_rulings (`sherwood.yaml#L1387-1400`).
- **PUD overlay** (`sdc.16.40.pud.txt#L140,L155`): `VLDR_PUD` is marked site-specific (`#L689-709`); residential PUD handled at `#L1123-1149`.
- **SE Sherwood Master Plan** (`sdc.16.12.residential.txt#L40-L66`): only a VLDR-PUD density path. Quadplexes are exempt from density, and its 10,000 sq ft minimum lot equals `VLDR_PUD min_lot_sqft` (`#L710`). No.
- **Natural Resources and Recreation Plan Map** (`#L27-L29`): only a condition of the VLDR density bonus. No.
- **Tonquin Employment Area** (16.31) and **Adams Avenue Concept Plan** (`sdc.16.22.commercial.txt#L463`): industrial and commercial zones, which refuse the building anyway. No.
- **Climate-friendly-area parking near Sherwood Town Center** (`sdc.16.94.parking.txt#L355-L371`): only removes parking. No.
- **16.14's "or per applicable overlay zones"** (`sdc.16.14.residential-design.txt#L34-L35`): 16.04.010 lists only FP and OT as overlays, plus PUD zoning from 16.40.

### B. Other unfollowed cross-references (won't change a number)
- **16.62** (chimneys over the height limit, `sdc.16.12.residential.txt#L450-L451`): missing from the ledger, probably because "Chapter / 16.62" is split across two lines. It only relaxes.
- **16.52** (ADUs, `#L123-L124`): missing from the ledger; about another building.
- **Open-ended "otherwise provided" clauses:**
  - "or as otherwise provided" (`ord.2022-004.16.12.030.txt#L11`)
  - "subject to the other requirements of this code" (`ord.2022-004.16.14.030.txt#L16`)
  - "Except as otherwise provided" (`sdc.16.12.residential.txt#L486`)
- **Transportation System Plan cross-sections and Community Development Plan chapter 6** (`16.106/16.106.020.txt#L12`): outside documents. The config reads the plan's street classes through code (`sherwood.yaml#L569-578`), but the plan text itself isn't held.
- **Old Town's references to repealed chapters** 16.16/16.20/16.28 (`16.162/16.162.030.txt`): stale, but Old Town is ruled out.

### C. Defined words
- **Already captured** (all in `sdc.16.10.definitions.txt`):

  | Word | Lines |
  |---|---|
  | Corner lot | L488 |
  | Front lot line | L505 |
  | Rear lot line | L507 |
  | Yard | L1048 |
  | Building height | L77 |
  | Story | L873 |
  | Quadplex | L221 |
  | Townhome | L994 → Dwelling Types |
  | Middle housing | L568 |
  | Street, with Alley inside it | L885-888 |
  | Floor area / FAR | L337-349, used by `max_far` |

- **Not defined anywhere:** "Driveway" (only "Driveway Approach", L176) and "Grade".
- **Defined but not used by the config:** "Lot, Through" (L503), with 16.60.010 unread (finding 1).
- **Second definitions** (searched every chapter outside 16.10 for "for the purpose", "means", "shall be deemed", "is defined"):
  - Parking space, 16.94.020 B.1: **not captured** (finding 2).
  - "Distinct plane", 16.68.030 B.2 (`16.68/16.68.030.txt#L15-L17`): design only, recorded as not encoded at `sherwood.yaml#L565-567`.
  - 16.50.040 accessory exemptions "for the purposes of this section" (`sdc.16.50.accessory-structures.txt#L58`): not the building.
  - Floodplain-only "Structure" (`sdc.16.10.definitions.txt#L937`) next to the general one (L934): floodplain use only.
- **Floor area** includes "stairwells … garages and structured parking" (L338-339). **Check** that the building's floor-area figure used for the 16.68.030 FAR is counted that way.

### Not done
- I didn't run `glossary.py`, `words.py` or `definitions.py`; the defined-word check was done by hand with grep.
- The ±12-line scan around cited lines was done with grep on the cited files (16.12, 16.40.050, 16.68.030, 16.94.020, both 2022-004 ordinance files, 16.106.020). A scripted version was blocked by permissions.
- The full crossrefs CSV rewrite had not finished when I wrote this.

