# Wood Village completeness check: are there unread overlays, unfollowed references or missed definitions?

**Short answer: no to all three.** Two of the ledgers have blind spots, and both hide sections that set the height, setback and coverage numbers in the zones where Wood Village lots can go GREEN. I edited nothing and made no rulings.

I re-ran `flats.encode.crossrefs` and `flats.encode.uncited`. The Wood Village rows came out the same as before, but both runs rewrote `data/flats/crossrefs.csv` and `data/flats/uncited.csv`, which already had uncommitted changes. I also ran `flats.encode.glossary --terms`.

## Findings, worst risk of a wrong GREEN first

1. **Section 730 "Measurements" is a real reference, but it is closed as a misread.** `wood-village.yaml#L747-753` rules "730" a page-navigation artefact. That is right for `720.030.definitions.txt#L13` but wrong for #L378 (SETBACK): "See Section 730 Measurements, for measurement information." 720.030 has no definition of building height, only HEIGHT OF SIGN (#L418). So we have read nothing about how height and setbacks are measured. We do not hold 730.
   - Question: does 730 measure height from a stricter grade, or set setback rules that cut into the 35 ft height or the yards?

2. **The height, setback and coverage sections that our cited table cells point to are not held, and the ledger cannot see them.**
   - In `210.320.txt`: #L69 "Maximum Height (See 210.340)", #L79 "Rear setback (See 210.330)" (corner lots), #L80 "Maximum Site Coverage (See 210.350…)".
   - In `220.320.txt`: #L70 "See 220.340", #L75 "See 220.330", #L76 "See 220.350".
   - In `210.375.txt#L84`: "210.330(C)(1)".
   - None of these appears in the config or in `crossrefs.csv`. There are two reasons:
     - (a) The pattern at `crossrefs.py#L118-153` does not match a bare "See 210.340": no keyword, and only two number groups.
     - (b) The publisher prints the previous and next section numbers at the top of each page (e.g. `210.320.txt#L13` "210.330", `220.320.txt#L13` "220.330", `220.355.txt#L9` "220.350"). The ledger counts those as held documents.
   - These sections cover LR 7.5, LR 12, MR 2 and MR 4, where most GREENs are.
   - Question: do they hold extra setbacks, height step-downs or coverage inclusions? I can't tell without fetching them.

3. **There is a second STREET definition, and it includes alleys.** `720.030.definitions.txt#L486`, in the "SUBDIVISION AND LAND PARTITION RELATED" block, says a street includes "'lane', 'avenue', 'alley'…", and #L488 says "Alley: A narrow street…". The config (`#L382-384`) says alleys are out "twice", citing only #L526 and #L280. The glossary captures #L486, but no decision about it is recorded. If an alley counted as a street, more lots would be corner lots, which in LR means a 10 ft side and 20 ft rear setback.
   - Question: is #L486 limited to land division, so that it does not decide corner-lot status?

4. **Which coverage definition applies is unsettled.** The tables say "Site Coverage". 720.030 defines LOT COVERAGE as "primary and accessory buildings" (#L262) and BUILDING COVERAGE as "buildings or other roofed structures, including eaves" (#L74). 210.350 and 220.350, which presumably decide between them, are not held (see 2).
   - Question: do eaves and roofed porches count toward the 45% limit?

5. **Overlays are complete only as far as anyone has looked; we hold no table of contents for Section 400.**
   - Wood Village's natural-resource chapter, WVDC 430, is handled through quadfit and `flats/rules/resource_overlays.py#L43-44,130-141`. Water-quality and habitat areas are carved out and flagged.
   - None of 430's text is stored in `flats/provenance/.../wood-village/`, so those quotes can't be checked from the store.
   - Section 400 exists (`390.020.applicability.txt#L66`, "200 300 400"; 450 is subdivisions, per config #L629). Whether any other 4xx chapter is an overlay: can't tell.
   - Flood risk is covered by the general FEMA floodway carve and flood-area flag in quadfit `overlays.yaml#L1419,1439`.
   - Question: fetch the Section 400 table of contents.

6. **"Planned development district."** Config #L666 dismisses it as one of "other procedures". An existing planned development with approved conditions could override the base zone on a mapped lot. Can't tell.

7. **Town Center: three sections are unread and hidden from the ledger by the same navigation-line problem.**
   - 235.430, street types (`235.420.txt#L62,64,74`; navigation line `235.420.txt#L13`).
   - 235.455, plazas (#L90).
   - 235.470, gateways (#L86; navigation line `235.465.txt#L13`).
   - 235.420(C)(5) requires a "corridor of appropriate width shall be reserved" for future streets (#L82), and 720.030#L226 makes such dedications unbuildable. Either could take land from a lot.
   - Lower risk: the config already says a Town Center GREEN "means less" (#L1312-1313), and the entrance rule there is `unclear` (#L1150-1152).

8. **Grade is defined three times and none is tied to height:** #L202 (slope), #L204 (the lowest adjacent ground, which is the strict one), and #L404 (signs only). This goes with item 1.

9. **Building lines are defined twice:** #L76 is a setback-like limit; #L464 is "a line on a plat… beyond which buildings… may not be erected". A recorded plat line can be deeper than the zone setback, and we hold no plat data. Low.

10. **Lot depth:** 720.030 defines only "LOT DEPTH, AVERAGE" (#L264), measured from the narrowest frontage. The config's `min_lot_depth_ft` 100 doesn't say which measure it uses. Low to medium.

11. **Footnote (2) says "Minimum site coverage for a townhouse is seventy (70) percent"** (`210.320.txt#L84`). The config encodes it as a 70% *maximum* under `unit_lots` (#L1478-1481). That is inactive, since no pod creates unit lots. Low.

## Already handled or harmless

- Metro Title 4 overlays (`250.200.txt#L70-78`): the zone refuses Household Living (config #L1126).
- Concept plan: noted in the TC notes.
- Open ledger rows 345 (food pods), 235.490 (modifications) and 620 (conditional use): none can tighten a lot standard.
- MR 5-unit note (1) (`220.320.txt#L87`): it belongs to Table 220-4, which this building doesn't use.
- FRONTAGE versus FRONT LOT LINES: already decided at config #L959-967.

## Not done
I couldn't fetch anything: network commands needed approval. So 730, 210.330/.340/.350, 220.330/.340/.350, 235.430/.455/.470 and the Section 400 contents are unread.

## For the coordinator
- **Two `crossrefs.py` defects need fixing:** bare "See NNN.NNN" pointers go unmatched, and navigation lines are counted as held documents. Both will hide the same kind of gap in other municipal.codes cities.
- **The "730" ruling should be narrowed** to the L13 navigation line only.

