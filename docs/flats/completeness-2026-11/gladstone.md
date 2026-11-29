I answered all three questions for Gladstone, but A is only partly confirmed: I couldn't check the whole code's table of contents. Running the two ledgers rewrote `data/flats/crossrefs.csv` and `data/flats/uncited.csv`, which were already modified before I started. I edited nothing else; my attempts to write scratch files were blocked.

**The gap in A.** The sandbox would not let me extract Steph's full code PDF (`data/flats/books/steph-drop-2026-11-18/gladstone/gladstone-code-incl-title17.pdf`): pdftotext and inline Python both need approval, and Read can't render the PDF. So I worked only from the stored chapters and the two ordinances. Indirect evidence that no zoning-district chapter is missing: Ord 1545 starts "DIVISION III. LAND DIVISIONS…" at 17.30 (`amended/ord1545.txt#L1104-L1107`), and every district chapter from 17.10 to 17.29 that the stored text names is held. Running `pdftotext -layout` on that PDF and grepping for chapter headings would settle it.

## Findings, ranked by whether they could make a GREEN wrong

**1. Yes, possibly — Greenway (GMC 17.28) is still unscreened.** Any development in it becomes a conditional use with a "case-by-case" setback. The gap is already written down (`Lot Analysis/quadfit/config/overlays.yaml#L1202-L1217`, `docs/followups/204-overlay-inventory.md#L9`). Nobody publishes the polygon. Question: can this be drawn from anything?

**2. Yes, possibly — the flood district reaches past the FEMA map, and that part is not screened.**
- 17.29.030(3): the district includes "areas of inundation for the February 1996 flood" (`17.29.flood.txt#L89`). The map is "a reference only" (`#L91`).
- New homes there must have the lowest floor "a minimum of one foot above the design flood elevation" (`#L387`).
- overlays.yaml#L1193-L1200 calls this "Under-screens", and the data exists (Metro's FLOOD96 field).
- No follow-up tracks it for Gladstone: a grep of FOLLOWUPS finds it only for Portland (202) and Gresham/Oregon City (222#L64).
- Question: add a Gladstone 1996-flood flag?

**3. Can't tell — whether a building permit makes the lot give up street land (Chapter 17.50).**
- Ord 1545 puts all middle housing under "development requirements specific to the lot or parcel or its frontage, in compliance with GMC Chapter 17.50" (`ord1545.txt#L227-L231`, MR `#L757-L761`).
- 17.50.040(1)(a) sets street widths by "Table 16 of the Gladstone transportation system plan" (`#L2070-L2073`). The crossrefs ledger now has a new unruled row, 17.50.040, coming from the public works standards.
- None of these is held: 17.50's applicability section, 17.42.030 (`#L2067-L2068`), or Table 16. The only plan in the books folder is the 1995 one.
- Gladstone is not in `flats/geom/dedication.py`. Ruling 2026-10-02 ("an existing lot dedicates nothing") covers only the net-acre count.
- The config's reading of 17.50 (`gladstone.yaml#L390-L410`) covers driveways only.
- Question: does a by-right permit on an existing lot require handing over land to the plan width? If yes, the front lot line moves and shallow lots on narrow streets could be false GREENs.

**4. Probably not, but the config's stated reason is wrong — "middle housing" is defined only for R-5 and R-7.2.**
- 17.06.149: "'Middle housing' means duplex, triplex, quadplex, cottage cluster, or townhouse in the R-5 or R-7.2 zone" (`17.06/17.06.149.txt`).
- MR allows "(1) Middle housing" outright, and "multi-household" means five or more units (`17.06.definitions.txt#L559`). So a quadplex in MR rests on a definition that names other zones.
- The MR block says "the city states no list of its own" (`gladstone.yaml#L1579-L1582`), which is not true. The parking reading also says "Both zones this layer holds are named" (`#L733-L738`), written before MR was held.
- Ord 1545's MR table lists "Duplex, triplex, quadplex, cottage cluster 5,000 sf" (`ord1545.txt#L667-L670`), which suggests the city means quadplexes to be allowed there.
- Question for Steph: is the zone phrase in 17.06.149 descriptive or limiting?

**5. Low — height is measured from the street centreline, and the config has no reading of that definition.**
- 17.06.055 measures "from the adjoining street center line grade". A building set back from the street "may be measured from the average elevation of the finished grade at the front".
- The code uses three different ground datums: 17.06.055, 17.06.210 (centres of all walls) and 17.06.050 (adjoining ground). 17.06.507 (story) cites "grade as defined in this section" but that section defines no grade.
- A grep finds 17.06.055 nowhere in `gladstone.yaml`. Ruling 2026-11-12-height-measured-per-city asks for each city's definition.
- At about 19 ft against a 35 ft limit, only a lot more than about 16 ft above the street centreline could fail. In C-1 and C-3, with no front setback, the "may" relief doesn't apply.

**6. Low — R-5 and MR cite text that Ord 1545 replaced.**
- Both blocks quote `17.12/17.12.050.txt` and `17.14/17.14.050.txt`, whose histories stop before Ord 1545, and neither block has an `amended: ord1545` entry.
- I compared the numbers and they match: R-5 7,000 / 5,000 project / 1,500 average / 20-5-20-15 / 35 ft; MR 5,000 / 1,200 average / same setbacks / 35 ft / 20% vegetation.
- New in Ord 1545 for both zones: "Mechanical equipment such as heat pumps … may not project into a required setback" (`ord1545.txt#L426-L428`, `#L683-L685`). The R-7.2 block notes and dismisses this (`gladstone.yaml#L1217-L1220`); R-5 and MR say nothing.

**7. Low, already noted — curb-cut geometry.** The 5 ft from the property line and 16 ft minimum width are measured wing tip to wing tip (`pwds.5.streets.txt#L442-L443`, `#L462`, `#L480`). Standard Drawings 503A/503B are not held. `driveway_spacing.yaml#L799-L805` checks this only where an intersection is in reach; the rest is in the hand-off.

**No risk:**
- Historic districts (`17.10.r-7.2.txt#L387`) restrict manufactured housing only.
- The half-mile McLoughlin parking exception only relaxes.
- Town Center, the Downtown Core overlay, habitat, water quality and landslide are all handled in the config or the overlay layer.

## B: cross-references inside cited passages
I checked the cited R-7.2, R-5 and MR tables (Ord 1545 and the stored sections), 17.10.060 and 17.48.040. Apart from finding 3 (17.50, 17.42.030, Table 16), every reference is held and ruled or cannot reach the building:
- Relaxing or not this building: 17.12.065(2) cottage clusters, 17.62.070(4), 17.38/17.72/17.76, 12.02.
- 17.48.040 applies only to "developments subject to design review" (L3), and middle housing is exempt (`gladstone.yaml#L377-L379`).
- Every open Gladstone row in crossrefs.csv has binding=0. Besides 17.50.040, the new "48" row points at manufactured-home parks only (`pwds#L599`).

## C: defined words
Every word on the brief's list has exactly one definition, in 17.06 (`17.06/17.06.NNN.txt`) — except "yard" and "driveway", which have none (grep of all stored text shown in the session).
- "Yard" is still used in 17.06.290 ("minimum yard requirements"), 17.25.110 and 17.76.
- The public works standards define street classes only (`pwds#L535-L549`).
- Second definitions exist only inside overlays or OP, all flag-only or refused zones:
  - "development": 17.25.030 L19, `17.27.wq.txt#L435`, `17.29.flood.txt#L521`
  - "structure" = "a walled and roofed building…": `17.29/17.29.150.txt#L99`
  - "new construction": `17.29.flood.txt#L561`
  - "site area": 17.22.060 L15, OP only
- "Street" includes private ways (17.06.515) and is already encoded (`gladstone.yaml#L2013-L2022`).

**Not done:** the Title 17 table-of-contents check (needs the PDF extracted, as above), and a line-by-line scan of the C-2, C-3 and Downtown Core cited passages; for those I relied on the ledgers.

