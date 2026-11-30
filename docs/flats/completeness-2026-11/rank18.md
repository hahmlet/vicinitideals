# Ranked list: likely wrong GREENs in the 18 completeness reports (t2-rank18)

**Read-only. Nothing was edited, run, or ruled on.**

I read all 18 reports and 222. Sixteen reports are complete. **Rivergrove's report is only a 9-line note; the full report was lost.** That doesn't matter today: both Rivergrove and Johnson City are switched off (`rivergrove.yaml#L3` and `johnson-city.yaml#L3`, `eligible: false`), so neither can produce a wrong GREEN.

I left out items already tracked: no-map overlays in Canby, Cornelius, Estacada, Sandy, Durham, Sherwood and Happy Valley are in item 204 (`204-overlay-inventory.md#L7-L8`), and the Gladstone greenway is parked under P. I had no database access, so there are no GREEN counts.

## 1. Likely wrong GREEN, text held (most likely first)

1. **Fairview: the 65% cap on buildings plus paving is not encoded.** It is 65% in R-6, R-7.5, R-10 and the Townhouse Overlay, and 70% in RM. Evidence: `19.30/19.30.030.txt#L225-L230`. **CONFIRMED.** Those lines read "16. Maximum Impervious Area Coverage 65% 65% 65% 65% 70%". In `fairview.yaml` the word "impervious" appears only at L153-L162, in the industrial readings. The field already exists (`fields.py#L107`).
2. **Wilsonville PDR-1 to PDR-6: minimum lot width and depth are missing.** PDR-1 is 80 ft wide and 100 ft deep. Evidence: `4/4.124.txt#L91-L109`. **CONFIRMED.** The PDR1 block (`wilsonville.yaml#L1874-L2029`) holds `min_frontage_ft` 80 and coverage, both quoted from L104. It has no `min_lot_width_ft` or `min_lot_depth_ft`. The note at L2028-L2029 mentions "Depth 100ft" in text only.
3. **Sandy: new homes are banned in the FEMA flood zone, except a single-family home or duplex.** Evidence: `sdc.17.60.txt#L660` and `#L193`. **CONFIRMED that the text is held.** Item 204 still lists 17.60 as "not in library", and so does `sandy.yaml#L611`. The FLATS-wide `fema_sfha` layer is `action: flag` (`overlays.yaml#L1439-L1443`), so a Sandy lot in the flood fringe gets a flag where the code says no. Whether that flag stops a GREEN is something I couldn't tell.
4. **Wilsonville corner lots: 4.169(.01) asks for the front setback on both streets.** Only the through-lot half of that rule is applied. Evidence: `4/4.169.txt#L2`. **CONFIRMED.** The config's own comment quotes "and corner lots" (`wilsonville.yaml#L1380-L1383`), but `setback_street_side_ft` is still 10 (e.g. `#L1988-L1990`). This needs a ruling from Steph, because 4.113(.02) has its own corner side-yard rule.
5. **Sandy, Bornstedt Village, R-2 and R-3: 75% coverage cap for multi-family, and coverage counts paving.** Evidence: `sdc.17.54.txt#L317` and `17.10/17.10.30.txt#L574`. **CONFIRMED.** The table columns are SFR, R1, R2, R3 (L303), and R2/R3 carry the 75%. Multi-family means 3 or more units (`17.10.30.txt#L166`). Meanwhile R-2 coverage and impervious are both `exempt: true` (`sandy.yaml#L887-L893`), with no Bornstedt variant.
6. **Canby corner lots: the code does say which line is the front.** It is the street line the building faces, and the shorter street side only when no building exists. Evidence: `cmc.16.04.320.txt#L3`. **CONFIRMED.** `canby.yaml#L1989` says "The code names none" and sets `front_lot_line_corner: shortest` (#L2078-L2083). The corner rear yard is 15 ft (#L2235-L2237) against a 7 ft side (#L2239-L2242), so taking the wrong front can pass a lot it shouldn't.
7. **Tualatin: there is a front lot line definition (the shortest street line), and the config says there isn't.** Evidence: `tdc.txt#L1750-L1754`. **CONFIRMED.** `tualatin.yaml#L1077-L1078` says the flag-lot sentence "is the only front-lot-line definition" and sets `entrance`. The definition is in the held book, not in the stored text. Whether Table 40.300's front-door rule overrides it is Steph's call.
8. **Estacada: driveways must be 50 ft from an intersection, and spacing depends on street class.** Evidence: `16.116/16.116.010.txt#L30-L32`. **CONFIRMED.** Estacada isn't in `driveway_spacing.yaml`; a grep finds no Estacada block there.
9. **Sherwood: parking stalls are 9 × 20 ft with a 24 ft aisle.** Evidence: `sdc.16.94.parking.txt#L857-L864` and `#L889-L890`. **CONFIRMED.** `sherwood.yaml` has no stall or aisle fields (only the stall count at L405-L410), even though the fields exist (`fields.py#L1139-L1176`). The site plan then falls back to the design's 18 ft depth.
10. **Canby C-R: 10 ft side and rear yards where the lot adjoins a residential zone.** Evidence: `cmc.16.24.030.txt#L13,L15`. **CONFIRMED for the side yard.** C-R takes R-1.5's figures (`canby.yaml#L2373`), and R-1.5's side is 7 ft (#L2239-L2242). The rear is 20 ft, already stricter, so only the side matters.
11. **Flag lots: the pole is excluded from lot area.**
    - Tigard: `tdc.18.40.measurements.txt#L212-L213`. The quote actually sits at L214.
    - Canby: `cmc.16.04.300.txt#L3`.
    - Estacada: `16.08/16.08.010.txt#L260`.
    - Tigard also has a 10 ft flag-lot side setback (`18.805.030.txt#L201,L205`).
    - **CONFIRMED:** `flag_lot.yaml` has only Portland (#L33) and unincorporated Multnomah (#L61).
12. **Wilsonville Willamette River Greenway: a conditional use permit is needed for any use 4.506 doesn't list, and 4.506 lists no housing.** Evidence: `4/4.508.txt#L2-L3`. **CONFIRMED that the text is held.** There is no layer and it isn't in item 204. It needs a boundary polygon.
13. **Estacada: a drive serving 3 to 6 lots is a "private road".** That means a 20 ft minimum width and planning commission approval. Evidence: `16.08/16.08.010.txt#L452-L458`. **CONFIRMED that it is unencoded** (the yaml grep shows only the D(3) street choice, L256-L265). It affects only the four-lot townhouse path.
14. **Estacada: the side setback grows with a high bedroom windowsill.** Evidence: `emc.16.zones.txt#L670`, also #L248, #L499, #L846 and others. **CONFIRMED that it is unencoded.** It bites only where a sill is more than 15 ft up (a sloped lot), and sprinklers are an alternative.
15. **Sandy: maximum density is the lesser of two formulas, one using unrestricted area × 1.5.** Evidence: `sdc.17.30.txt#L77-L85`. **CONFIRMED.** `sandy.yaml#L879` has no adjustment. It needs the restricted-area map (item 204).
16. **Troutdale: 8.120.B.1.a(ii) may bring in the single-family setbacks for a quadplex.** Evidence: `8/8.120.txt#L11-L12`. **CAN'T TELL.** The text is as quoted, but 3.130.B is a quadplex-specific table (`3/3.130.txt#L35-L49`), and (ii) yields "unless those standards conflict". That probably displaces 3.130.A. This is a ruling.
17. **Troutdale airport: approach and transitional surfaces start much lower than the 350 ft conical surface the config relies on.** Evidence: `1.020.definitions.txt#L891-L948`. **CAN'T TELL.** The config reasons only from the conical surface (`troutdale.yaml#L234-L240`). It needs runway geometry.
18. **King City Kingston Terrace (KT): KT street widths feeding the right-of-way setback.** **NOT CONFIRMED.** 16.80.060 A.2 itself lists the "applicable" widths, with "All other city streets — Twenty-five feet" (`16.80.060.txt#L4,L12`), and the config follows it (`king-city.yaml#L313-L318`).
19. **Canby: driveways 50 ft from an intersection.** **NOT CONFIRMED.** Already encoded at `driveway_spacing.yaml#L760-L767`.
20. **Canby: alley setback raised to 24 ft for backing out.** Evidence: `cmc.16.46.020.txt#L9`. **CAN'T TELL, probably moot.** When no alley figure is set, the parking court keeps its own aisle, which is the conservative reading (`fields.py#L1491`).

## 2. Needs a document we don't hold

- **Unincorporated Multnomah:**
  - MCC 39.4900–39.4965, the Medium/High Density "General Provisions" that MR-4 says apply (`39.mr-4.txt#L5-L7`).
  - Part 5 overlays, 39.5xxx.
  - The county overlay maps were already downloaded on 11-18 to `data/flats/books/overlays/multnomah-county/` and nothing reads them. `overlays.yaml#L343` still says they can't be downloaded.
- **Wood Village:** 730 Measurements, which config #L747-753 closes wrongly as a misread; 210.330/.340/.350, 220.330/.340/.350, 235.430/.455/.470; and the Section 400 table of contents.
- **Sherwood:** 16.60 Yards (through and corner lots), 16.144.030.
- **Happy Valley:** 16.35 Flood Management Overlay, 16.36, 16.37 (also 16.33 and 16.21).
- **Troutdale:** Chapter 4 (airport, 4.300 vegetation corridor and slope, 4.500 flood), Chapter 7, and runway geometry.
- **Tigard:** Part 18.500 (18.510 Sensitive Lands).
- **Tualatin:** Chapter 31 from A through "Lot Types", and Chapter 68 (20 landmarks with tax lots). Both are in `tdc.txt` but not in the store.
- **Cornelius:** Natural Resource Protection Plan Table A and the NRO map; Clean Water Services (CWS) standards; Public Works Standards Chapter 5.
- **Durham:** zoning map (needed to place the NRO), Chapters 1, 6 and 11.
- **Fairview:** Title 19 table of contents; Standard Specifications pp. 53–55; Title 16.
- **Gladstone:** 17.50 applicability, 17.42.030, Transportation System Plan (TSP) Table 16. Also a text extraction of the full code PDF.
- **Canby:** 16.70/16.72 planned unit developments, the 16.13 PDF, the landmark register, Downtown Figure 11.
- **Estacada:** 16.68, 12.12, its flood chapter, and the TSP.
- **King City:** Figure 16.114-9, 16.140, 16.128, 16.212, and the habitat map held at City Hall.
- **Wilsonville:** Greenway boundary, IAMP Figure I-1, TSP.
- **Sandy:** Parks Master Plan Maps 8/14, TSP Figure 12.

## 3. Questions only the owner can answer

- Wilsonville: does 4.169's front setback on both streets override 4.113(.02)'s corner side yard?
- Tualatin: does the front-door rule in Table 40.300 override the "shortest line is the front" definition?
- Canby: should a corner lot's front follow the way the pod faces, not the shorter street?
- Tigard: rowhouses must have a 48 sq ft porch. Does the 11-08 no-porch ruling make them RED? This is the same question as Oregon City's porch in 222.
- Tigard: should flag lots get a `flag_lot.yaml` entry, and does 18.40.080 reach an existing lot?
- Tigard River Terrace: do rowhouses with a shared rear court owe on-street spaces (18.640.100)?
- Troutdale: does 3.130.B "conflict" with, and so displace, the single-family setbacks? Is "3.130.C" a misprint?
- Canby: does the 16.21.070 points menu survive the 10-15 ruling, which voided only the judgement criteria?
- Estacada: is "unless no other reasonable access" a clear and objective escape? Does "access drive = street" put a street setback on the pod's own drive?
- Gladstone: is "in the R-5 or R-7.2 zone" in the middle-housing definition descriptive or limiting? It matters for MR.
- Gladstone and Sandy: does a by-right permit on an existing lot have to give up land for street widening?
- Happy Valley, Wood Village and King City: does an alley or shared drive count as a "street" under the second definitions?
- King City: are KT's street sections a "city standard" under 16.80.060 A.1?
- Wilsonville: which front setback holds where 4.182 front-yard averaging applies? Is an arterial lot (4.177) held back from GREEN?
- Unincorporated Multnomah: should the Portland-run R5/R7/R10/R20 pockets use Portland's corner-lot definition?

## 4. Ledger and reading-tool blind spots seen in more than one report

- **crossrefs misses references written without the usual form:**
  - A bare "See 210.340", or a chapter number with no keyword (Wood Village, King City).
  - A name with no number: "Medium and High Density General Provisions", "Table A", CWS, Standard Specifications, "jurisdiction's standards" (Multnomah, Cornelius, Fairview, Troutdale, Sherwood).
  - "Part N", and a second number after "and" (Multnomah).
  - A number wrapped to the next line (Sherwood 16.62, like Gresham in 222).
  - A table-of-contents list (Sherwood 16.60.010–030).
- **crossrefs counts page headers as real references:** Wood Village's next/previous section headers; Johnson City's "Title 19" breadcrumb; Cornelius's redline numbers run together.
- **uncited misses lines** whose cell is already cited by another field (Wilsonville PDR), or whose figure is a bare "65%" or "50'" (Fairview, Canby).
- **glossary/words get definitions wrong:**
  - Canby gets 1 entry because the code is stored one section per file. Every Canby word card is wrong.
  - Wrong entry picked: Tigard building height (tree DBH), Wilsonville height, frontage and "attached dwelling", Sandy density (gross instead of net) and story (half-story), Multnomah "silent" height and street.
  - Definitions read from part of a chapter only: Tualatin starts at "Lot Types"; King City's `definitions_at` excludes townhouse.
- **Flood coverage is unclear outside Multnomah:** `fema_floodway` and `fema_sfha` say `jurisdictions: all`, but their coverage lists only Multnomah cities (`overlays.yaml#L1432-L1438`). Cornelius, Durham, Sherwood, Tualatin and Sandy couldn't confirm the layers run there. The floodway citation "TDC Ch 14" is Troutdale's code, not Tualatin's.
- **1996 flood beyond the FEMA map:** Troutdale and Gladstone, in addition to Gresham, Oregon City and Portland (items 202 and 222).
- **Flag-lot pole and area rules** exist in Tigard, Canby, Estacada, Cornelius and Durham; `flag_lot.yaml` covers only Portland and unincorporated Multnomah.
- **Lot width "at the building line" versus "midway between front and rear":** Wilsonville, Multnomah MR-4, Fairview and Sandy all raise it. Nobody traced which one the engine measures.
- **Config notes say "not encoded" or "the code names none" when that is false:** Tigard L556/L563/L401, Tualatin L1077 and L2660, Canby L1989 and L2006, Gladstone L1579.

## For you to check

- At least seven workers re-ran `crossrefs` and `uncited`, so `data/flats/crossrefs.csv` and `uncited.csv` (modified in git) are a mix of their runs. Run `git diff` before committing.
- Item 204 needs updating: Sandy 17.60 is now held, and the Multnomah County overlay maps are on disk but unused.
- I did not spot-check Fairview's lot-width point, Happy Valley's alley question, Cornelius's dedication point, or the Wood Village items (all their targets are documents we don't hold).

