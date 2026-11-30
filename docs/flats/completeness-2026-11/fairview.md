I answered all three questions for Fairview, but some of the answers need a fact I couldn't check myself. One finding is a likely wrong GREEN today: Fairview's 65% cap on buildings plus paving is not encoded in any residential zone, and neither ledger flags it. I edited nothing, made no rulings and committed nothing. I ran `crossrefs` and `uncited` (both regenerated their CSVs, which were already showing as modified before I started) and `definitions`. I did not run `glossary.py` or `words.py`. The findings below are ranked by how likely they are to make a GREEN wrong.

## Could make a GREEN wrong

1. **The impervious-area cap is missing.** Table 19.30.030.A row 16, "Maximum Impervious Area Coverage", reads 65% / 65% / 65% / 65% / 70% for R-6, R-7.5, R-10, the Townhouse Overlay and RM (`19.30/19.30.030.txt#L225-L230`). The field already exists (`flats/rules/fields.py#L107` `max_impervious_pct`) and other cities use it. In `fairview.yaml` the word only appears in the industrial readings (L153, L162), and `uncited.csv` has no 19.30.030 rows. VSF borrows the R-6 dimensional standards (`19.115/19.115.020.txt#L9`), so it probably inherits the cap too.
   - Why it matters: the building plus four stalls, aisle and drive can pass 65% on a 6,000 sq ft lot while the 50% building-coverage check still passes.
   - Question: encode it per zone, and does VSF inherit it?
   - Separately, the uncited ledger misses lines that are a bare "65%", which is worth a look.

2. **Driveway openings point at a city document we don't hold.** "All driveway openings must comply with the 'Standard Specifications for Public Works Construction,' pages 53 – 55" (`19.162/19.162.020.txt#L201`). That line sits inside the cited range L199-L211. The yaml never mentions it and the crossrefs ledger doesn't catch it because it has no section number. It could set apron flare or a distance from the lot corner.
   - Question: fetch pages 53–55?

3. **Overlay or district chapters we may not hold.** "Direct street access may be restricted for some land uses, in conformance with the provisions of Chapters 19.20 through 19.155 – Land Use Districts" (`19.162/19.162.020.txt#L114`).
   - In that range we hold 19.25, 19.30, 19.65, 19.70, 19.80, 19.85 and 19.105–19.155.
   - 19.20 shows in the ledger with binding 0 and no outcome. Nothing stored says whether 19.35–19.60, 19.75 or 19.90–19.100 exist.
   - I can't tell whether an unread overlay is in that gap. One fetch of the Title 19 table of contents settles it.

4. **Steep slopes are defined but nothing we hold regulates them.** "Steep slopes" means slopes over 30 percent, and constrained slope means 15–20 percent (`19.13.definitions.txt#L748-L749`, `#L171-L172`). "Sensitive lands" includes steep slopes "designated ... by the Comprehensive Plan" (L704). A whole-folder search finds both terms used only in the definitions (and on street and utility topography in 19.162/19.165). 19.106.030 says the chapter applies "in addition to ... FMC Title 16, Environmental Regulations", and 16.15 is cited for erosion control (crossrefs: binding 0, no outcome).
   - Question: does Title 16 carry hillside or grading limits? We hold none of it.

5. **Lot width is defined in two places.** Table row 5 measures "Minimum Lot Width at Front Property Line" (`19.30/19.30.030.txt#L134`). 19.13 "Lot width" measures "at a point midway between the front and rear lot lines" (`19.13.definitions.txt#L463-L464`). On a lot narrow at the street, the midway reading passes where the front-line reading fails.
   - Question: which point does the geometry measure for Fairview `min_lot_width_ft`? Not visible in the yaml.

6. **The Townhouse Overlay is still open (already recorded).** Its own content appears nowhere in the stored text: TOZ is only a column header in `19.30.020.txt#L36` and `19.30.030.txt#L26`. The config already records this (`fairview.yaml#L2340-L2362`), and the review cap is what holds those lots, not a reading. What's new:
   - Row 2 gives TOZ a 4,500 sq ft *maximum* lot size, and RM "4,500 for townhomes" (`19.30.030.txt#L76-L83`).
   - No `max_lot_sqft` is encoded anywhere in the Fairview yaml.

7. **Driveway spacing on local streets is recorded but not encoded.** 19.162.020(G)(1) requires 50 ft between a driveway and the next driveway or intersection (`#L105`). The yaml lists it as not encoded (`fairview.yaml#L1316-L1318`). On a small corner lot this can rule out every driveway position, so it is a live risk, not one that's been ruled out. Collector and arterial spacing goes to the transportation plan (`#L107`), which we don't hold.

## A. Overlays: everything the stored code names, and how it's handled

| Overlay | How it's handled |
|---|---|
| 19.105 Floodplain | read; the overlay layer handles it as map shapes (yaml L74-82) |
| 19.106 Natural Resources, incl. Fairview Village easements and the Fairview Lake area | same (L54-71, L385-505) |
| 19.108 Community Service/Parks | mapped zone R/CSP (L3105) |
| VC flex area | FLX treated as VC (L3202) |
| Halsey storefront district | traced map area (L3224) |
| Village chapters 19.110–19.155 | encoded |
| "Four corners area" (VMU) | noted (L340) |

Nothing else turned up from searching for overlay, district, plan district, subarea, special, combining, hazard and historic. One caveat: 19.30.100 L1170 bars manufactured homes from historic districts, but no historic district chapter is held. That only matters for manufactured homes.

## B. Cross-references near cited lines that aren't followed

- Items 2 and 7 above.
- "Improved alley (defined as an alley that meets the jurisdiction's standards for width and pavement)" (`19.30/19.30.040.txt#L147`). It decides whether access must come from the alley, and the standard it points to is never named. It could be 19.140.030's 16 ft right-of-way, the Public Works specifications, or the transportation plan.
- Accessory-structure setbacks point to 19.30.080(G) (`19.30.030.txt#L204-L208`). We hold that section and it's read (yaml L317). No number for the building changes.
- All the other references near cited lines (19.162, 19.163, 19.164, 19.165, 19.145, 19.170, 19.200, 19.490, 19.520) are held, or are already on the ledger with an outcome.

## C. Defined words: gaps and second definitions not captured

- **Townhouse is defined twice and the two disagree.** "Single-unit attached housing (townhouses) means two or more single-unit dwellings with common end-walls" (`19.13.definitions.txt#L724-L725`) has no lot condition. "Townhouse" requires "each dwelling unit is located on an individual lot or parcel" (L816-L817). The VTH variant cites only the second (yaml L3017-L3024). The first would loosen, so the risk is a wrong RED, not a wrong GREEN.
  - Question for Steph: does the 2026-10-15 ruling cover the twin definition?
- **Street is defined twice.** One: "not less than 16 feet in width ... dedicated or deeded to the public" (L757-L758). Two: "a public or private way ... that meets the city standards" (L760-L761). "Frontage" means a line "abutting a public or private street" (L319-L320).
  - Question: does a lot fronting only a private way have a front lot line and frontage?
- **Driveway has a local second meaning.** 19.163.030 L209 says "For the purposes of this standard, a 'driveway' shall mean a vehicular maneuvering area that connects the street to a parking lot". That differs from 19.13 L226. It's scoped to the parking-lot tree standard, so low impact.
- **Words with no definition anywhere in the stored folder:**
  - corner lot (`definitions.py` already reports it as silent)
  - through lot (19.162.020 L91 says "double-frontage", undefined)
  - lot depth (only "Lot depth, average", L457, measured "from the narrowest frontage"; row 6 uses "3 times the lot width")
  - front lot line (the "Property line" entry at L634 says only "legal borders")
  - story (19.13 L76 defers to "the building code"; yaml L1463 says the building is 2 stories, so this is low risk)
  - The front on a corner lot is set by the main entrance (L325-326), and that's encoded at yaml L1238.
- **The definitions folded into section text are all captured or don't matter here:** "Established residential area" (`19.30.030.txt#L289`, encoded), 19.110.040's ten terms (read), and 19.30.090's "site area" (RM, five units or more, not this building).

## Not done / for you to check

- I did not run `glossary.py` or `words.py`, so the definitions section relies on my own search plus `definitions.py`.
- I couldn't check whether the `fairview_nrl` layer (`pipeline.yaml#L1079`) includes upland habitat and the 50-ft Fairview Lake buffer, because that needs a live query. If it doesn't, those areas aren't being removed from buildable land.
- The table of contents fetch for item 3 is the one step that would close the "is there an unread overlay" question.

