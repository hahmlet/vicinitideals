I answered all three questions for Tualatin. The biggest gap: the stored definitions (`31.definitions.txt` and `31/31.060.txt`) start partway through Chapter 31, at "Lot Types: Corner Lot". Every definition from A up to the lot types is missing from the store. The full code is already held, though: `data/flats/books/sight-manuals/tualatin/tdc.txt` (21,643 lines) has all of Chapter 31 plus Chapters 68 and 70. Two config notes say "not in the stored code" when the code does answer the question. I edited nothing and made no rulings.

## Findings that could make a GREEN wrong, most serious first

**1. A front lot line definition exists. The config says there isn't one.** (C)
- The book defines it at `tdc.txt#L1750-L1754`: "Front Lot Line. A lot line that abuts a street. If two or more lot lines abut a street, the shortest of the lot lines is the front lot line; if … equal length … the lot line that abuts the street of the lower functional classification…"
- `tualatin.yaml#L1077-L1078` says "Chapter 31's flag-lot sentence is the only front-lot-line definition and does not reach a corner lot" and sets `front_lot_line_corner: entrance`. That lets the site plan try either street as the front.
- **Question:** on a corner lot, does Table 40-3's secondary-frontage rule ("determined by the orientation of the structure, based on the location of the front door", `40/40.300.txt#L72-L74`) override the definition's "shortest line is the front"? If it doesn't, `entrance` can produce a GREEN on the longer street that the code forbids. That needs Steph.
- The same definition answers the through-lot case that `tualatin.yaml#L1088-L1095` leaves unencoded "because the stored code does not say". That one isn't a GREEN risk today: every street edge is treated as a front, which is the stricter reading.

**2. The city's list of 20 landmarks, with tax lot numbers, is held but not used.** (A)
- The list is `tdc.txt#L14488-L14515` (TDC 68.040(4)), e.g. "Luster House (c.1857) 9030 SW Sagert Street (2S126AB, 102)".
- Under 68.140(1) (`#L14805-L14809`), new construction on a landmark property needs a Landmark Alteration Permit plus Architectural Review.
- `flats/config/historic/protection.yaml#L359-L364` marks Tualatin "doubtful … the chapter saying what a listing does is not stored". It is held in the book.
- **Question:** do those 20 lots get flagged today, or only those that also appear on the state/federal historic lists? I couldn't tell.

**3. The rear lot line definition isn't held in the store.** (C)
- `tdc.txt#L1755-L1759`: for a triangular lot, "the rear lot line is a line ten feet in length within the lot … parallel to and at a maximum distance from the front lot line"; for an irregular lot, "the line or lines most distant".
- **Question:** does the screen measure the rear yard this way on odd-shaped lots? Can't tell from the config.

**4. RH and RH/HR blocks of the Central Tualatin Overlay are not traced.** (A, already known and deferred)
- Not drawn: RH Blocks 25 and 4; RH/HR Blocks 26, 31 and 33. Table 58-7 sets minimum lot sizes of 40,000 / 25,000 sq ft there (`58.central-tualatin-overlay.txt#L336-L354`), and RH Blocks 25 and 4 can mix with CC uses.
- Deferred at `tualatin.yaml#L2047-L2057` because every RH and RH/HR lot was red in run 69. **Check:** is that still true in the current run?

**5. The natural resource overlay (Chapter 72) carves less ground than the code text.** (A, known, graded B)
- `Lot Analysis/quadfit/config/overlays.yaml#L1366` says it: "where the mapped polygon is thinner than the sentence, the sentence wins and this does not know it" (72.030 sets 50/30 ft creek widths and a 40 ft riverbank band).
- Still open.

**6. The floodplain chapter (Chapter 70) isn't stored, but the screen still covers it.** (A)
- `72.natural-resource-overlay.txt#L748-L749` points to it. The book has it at `tdc.txt#L15098+`.
- What it says: fringe homes need the lowest floor 1 ft above base flood elevation (block line ~296-298); floodway encroachment is prohibited (~451).
- The existing `fema_floodway` cut-out and `fema_sfha` flag match that, so no GREEN risk if they cover Tualatin. **Check:** Tualatin has no coverage line under either (`overlays.yaml#L1419-L1447`). Also, `fema_floodway`'s citation "TDC Ch 14" is Troutdale's code, not Tualatin's.

**7. The 100 ft yard next to a Wetland Protected Area in RH/HR isn't encoded.** (A)
- The row: "Any Yard Adjacent to a Wetland Protected Area 100 feet" (`44/44.300.txt#L73`).
- Not encoded (`tualatin.yaml#L2464`). The wetland cut-out only draws 40 ft and touches 0 lots (`overlays.yaml#L1383`), and every RH/HR lot is red. Low risk.

## Handled, or no GREEN risk (checked so nobody has to redo it)

**Overlays and special areas:**
- **Central Tualatin Overlay (CC and CO):** encoded — CC at `tualatin.yaml#L1869-L2010`, CO Block 1 at `#L1511-L1546`.
- **Tonquin Light Manufacturing Overlay:** ruled out at `#L1720-L1726`; caretaker housing only.
- **Commercial Services Overlay and Limited Commercial Setback:** industrial land; no dwellings (`61.mg.txt#L191-L203`).
- **Chapter 69 (Industrial Business Park Overlay):** industrial; not residential.
- **Hedges Creek setbacks:** apply only to the 125 ft height bonus (`53.cc.txt#L197-L202`), not to this building.
- **Wetlands Protection District:** cut out and fringe-flagged (`overlays.yaml#L1376-L1391`).
- **Basalt Creek Parkway yard:** measured; reaches no lot.
- **Greenway setback reductions:** relief only, never stricter.

**Cross-references near cited lines (B):**
- Every "see TDC 4x.310 / 41.330 / 44.315 / 53.310 / 57.400 / 73C / 75" target is held and read. The 4x.310 sections are projection allowances; 41.330 is repealed.
- 73C.090(1)(e) → Chapter 75 access spacing is applied in `flats/config/driveway_spacing.yaml#L157-L203`, read as reaching townhouses (a judgement dated 2026-11-09).
- The comment at `tualatin.yaml#L2660-L2661` ("The 200 ft Table 75-1 spacing is not checked") is out of date.
- The crossref ledger shows no open Tualatin row that could change a value.
- The RML front-setback ladder (`41/41.300.txt#L87-L89`, uncited) applies to multi-family only.

**Other defined words (C) — one meaning each, or no conflict:**
- **Coverage — two definitions:** "Lot Coverage … covered by buildings" (`tdc.txt#L1748`) and "Building Coverage … a building or structure, excluding parking lots and driveways" (`#L1471`). The tables say "lot coverage". Low risk; check that carports or covered parking count the way the encoding assumes.
- **Structure height:** `tdc.txt#L1677-L1685` (reference datum up to 10 ft above lowest grade, roofs measured to the average gable height) is not stored. The pod is 26 ft against limits of 35 ft or more, so low risk.
- **No general definition anywhere:** "Grade" (only "Grade (for signs)", `#L6333`), "Story" (the only one is 73A.130's 12 ft increment, Basalt Creek Employment design only), "Lot Depth", "Middle Housing", "Rowhouse".
- **Also defined in the unheld part, no conflict found:** Alley (`#L1418`), Driveway (`#L1593`), Frontage ("Means Lot Line, Front", `#L1638`), Accessory Structure (`#L1402`), Lot Area (`#L1744`), Floor Area (`#L1620`).
- **One meaning each in the store:** Corner Lot, Through Lot, Double Frontage Lot, Lot Width, Average Lot Width (`31.definitions.txt#L2-L25`), Setback and the yard setbacks (`#L287`, `#L437-L449`), Townhouse (`31/31.060.txt#L147`, repeated as a pointer at L187).
- **Driveway width:** 73C.090(1)(a) says "measured at the right-of-way line" — cited.

## What I didn't get to, and things to check
- **Ledgers:** `crossrefs` ran in full (it ignored `--help`) and rewrote `data/flats/crossrefs.csv`, which was already modified before I started. I didn't re-run `uncited`; I read the existing CSV instead. My session couldn't run Python helpers, so I didn't run `definitions.py`, `glossary.py` or `words.py`; section C is from a grep of the whole store and the book.
- **Suggested fix:** fetch Chapter 31 from the start through "Lot Types" into the store, plus Chapter 68, so the definitions in findings 1–3 can be cited. Then Steph rules on the corner-lot front question in finding 1.

