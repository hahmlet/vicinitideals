I've answered all three questions (A, B, C) for unincorporated Multnomah County. I edited nothing by hand. Running the two ledgers as you asked rewrote `data/flats/crossrefs.csv` and `data/flats/uncited.csv`, which already had uncommitted changes before I started. Check `git diff` before you commit them.

**Where GREEN can happen at all.** Only five zones here can come out GREEN:
- **MR-4**, the one county zone that permits a multiplex outright. The config says two lots carry it (`_unincorporated.yaml#L2592-L2594`).
- **R5, R7, R10 and R20**, the Portland-run pockets, which use Portland's zoning code (Title 33).

LR-5 and LR-7 need a conditional use, LR-10 only opens through the state middle-housing path, and that path is "Never GREEN" (`#L2863`). The rest refuse the building. So the findings below are ranked by how much they touch MR-4 or the pockets.

## Ranked findings

**1. Yes, it could make a GREEN wrong: MR-4's general provisions are not held and nobody has noticed.**
- `39.mr-4.txt#L5-L7`: "For purposes of this base zone, the Urban Medium and High Density Residential Base zones General Provisions apply."
- That article sits between MCC 39.4900 and 39.4968. The LR-10 document stops at "39.4900 AREA AFFECTED" (`_unincorporated.yaml#L1724`) and the MR-4 document starts at 39.4968 (`#L1683`), so nothing in between is held.
- A grep for "medium and high" in the config finds nothing, and the crossrefs ledger misses it because it is a name, not a section number.
- The low-density version of this article had a stricter rule in it (39.4782(E), yards widened beside narrow streets, `#L2160-L2170`). The medium-density version may too.
- Question: should 39.4900–39.4965 be fetched?

**2. Can't tell: the county's overlays (Part 5) are neither read nor mapped onto lots.**
- The only trace of Part 5 in our text is its first heading, where the MR-4 extract runs into it: `39/39.4990.txt#L28-L29`, "PART 5: OVERLAYS / 5.A – FLOOD HAZARD OVERLAY (FH)".
- The county's own overlay maps were downloaded 2026-11-18 into `data/flats/books/overlays/multnomah-county/`: environmental concern (`sec*.geojson`), geologic hazard, Willamette Greenway, airport notification. No code or config reads them; I searched `.py`, `.yaml` and `.md` for the folder name and file names.
- `Lot Analysis/quadfit/config/overlays.yaml#L343` still says "proxy: county SEC overlay maps not publicly downloadable". The files on disk say otherwise.
- What does reach these lots: the FEMA floodway removed from the buildable area and the flood fringe flagged (`#L1426-L1452`), Metro's water-quality map standing in for the county's environmental-concern map (`#L333-L343`), and wetland flags.
- Nothing at all covers the county's geologic hazard / hillside overlay or its Willamette River Greenway.
- It matters only for MR-4 and any GREEN that a relief unlocks on county land. Which of these overlays are stricter can't be told without the 39.5xxx text.
- Question: should Part 5 be fetched and these layers wired up?

**3. Can't tell: the pockets use the county's "corner lot" definition instead of Portland's.**
- Definitions apply to the whole layer, not per zone (`flats/rules/resolver.py#L345-L356`).
- The one corner-lot definition in this layer is the county's: "less than 135 degrees … street and an accessway" (`_unincorporated.yaml#L1338-L1346`).
- The R5/R7/R10/R20 zones take their front lot line from Portland's definitions (`#L3459-L3470`, `#L3805-L3816`, `#L4083-L4094`). Portland's corner-lot test is different: frontages that intersect, and a street that curves 120 degrees or less counts as two streets (`portland.yaml#L1571-L1595`).
- Lots where the two tests disagree get a different front line and corner access. The usual direction looks conservative, because Portland calls more lots corners and corners get the easier rule, but I haven't checked that.
- Question: should the pockets carry Portland's definition?

**4. Can't tell: the definitions review shows the county's words against the pockets' Portland numbers.**
- `uv run python -m flats.encode.words` lists every card for this layer against the county definitions only (lot width, yard, grade, story and so on). The 33.110 values for the pockets are measured in Portland's own definitions (33.910 / 33.930), which are held under `portland/` and not linked to this layer.
- Two of its "silent" cards are wrong:
  - **building height:** the county does define it, at `39.2000.definitions.txt#L210-L232`. The reference level can sit up to 10 ft above the lowest grade.
  - **street:** defined indirectly. "Street – See road." (`#L1233`) points to "Road – The entire right-of-way…" (`#L1085`).
- Question: is that a bug in the words review?

**5. Already known, still open: MR-4's yard rule next to LR land (39.4990(K)).** "a yard equal to the structure height … any adjacent LR base zone lot line" (`39/39.4990.txt#L24`). It isn't encoded, and the config says so (`_unincorporated.yaml#L2581-L2591`). It would turn a 5 or 15 ft setback into about 26 ft.

**6. Can't tell: Portland's Willamette Greenway rules (33.440) on the pockets.** Neither layer cites 33.440. The pockets include Dunthorpe, on the Willamette. Portland's River overlay (33.475) is removed from the buildable area on pocket lots too (`Lot Analysis/quadfit/tests/test_s5o.py#L78-L95`). I didn't establish whether 33.440 still applies anywhere in the pockets.

**7. No GREEN risk: two gaps in the crossrefs ledger itself.**
- A second section number after "and" without "MCC" in front is skipped. For example `39/39.4990.txt#L3`: "MCC 39.3140(B) and 39.4910(A)". 39.4910 is in no ledger row. That clause is about single-family lot size, so it doesn't move our numbers.
- "Part N" is not a keyword the ledger recognises (`flats/encode/crossrefs.py#L124`), so "Part 7 of this Chapter" (LR-5 `#L258-260`, MR-4 `#L89`, `#L131`) and "Part 5" are never listed. Those lines are conditional-use routes, which are YELLOW anyway.

## Already handled (checked, not repeated)
- Every crossrefs row for this layer that sits beside a number already has a ruling.
- Design review 39.8000–8050 (`#L850-L862`, `#L1531-L1540`).
- The solar shade-point rule 39.4801 and its own "Front Lot Line" definition, scoped to the solar rules, `39.urban-ldr-general.txt` lines 932–958 (`#L2138-L2158`).
- The steep-lot height rule in 33.110.215.D, ruled as only ever loosening (`portland.yaml#L262-L278`).
- Portland's Constrained Sites overlay, the plan-district hold, and the Main Street and historic overlays on the pockets (`flats/geom/pdx_overlays.py#L169`).
- Of the uncited lines, the "unread" ones that would matter are reliefs or other building types; the "unfielded" ones I didn't sample (next section).

## Definitions not in the county glossary (searched all of `39.2000.definitions.txt`)
None of these has an entry: through lot, lot depth (it is used inside "Lot Width", `#L867-L869`), middle housing, town house (the config already flags this, `#L2561-L2568`), street-side yard. Flag lot is defined at `#L578-L579`.

One possible second definition: MR-4 measures lot width "at the building line" (`39/39.4990.txt#L11`, with "Building Line" defined at `#L235-L236`), while the glossary measures it "midway between the front and rear lot lines" (`#L867-L870`). I couldn't find which of the two the engine uses.

## Not done
- I didn't read every 33.110 cited line for references that aren't section numbers, only the MR-4 and county urban texts.
- I didn't sample the 531 uncited lines the ledger couldn't tie to a field.
- I didn't trace how the engine measures lot width.

