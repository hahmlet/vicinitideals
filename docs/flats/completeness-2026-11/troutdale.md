# Troutdale completeness check: overlays, cross-references and defined words (FOLLOWUPS 217 tier 2)

**Short answer:** No, we don't have everything. The biggest gap is that the whole overlay chapter (TDC Chapter 4) is missing. Our copy of it, `troutdale/3/chapter-4.txt`, holds only the heading "CHAPTER 4". The config cut stops at the words "ZONING DISTRICT OVERLAYS" (`troutdale.yaml#L530`). So the airport overlay, the vegetation corridor and slope district, and the flood management area are each only partly covered, through map layers and the definitions. I ran the `crossrefs`, `uncited` and `definitions` ledgers. Nothing was edited and nothing was ruled on.

Findings are ranked by whether they could make a GREEN wrong. Already-handled items are left out: NSA (`troutdale.yaml#L10-16, L2832-2853`), Town Center (flags `FACT-TROUTDALE-TOWN-CENTER`), historic landmarks (`historic/protection.yaml#L74-98`), corner lot (`troutdale.yaml#L484-498`), through lot (`#L968-981`) and front lot line (`#L956-967`).

## Could make a GREEN wrong

1. **Airport overlay: not held, no map layer, and the reason it was set aside is wrong.** The note at `troutdale.yaml#L234-240` says the 350 ft conical surface "rises away from the runway, so no two-storey building anywhere in the city can reach it." But 1.030 defines other surfaces that start much lower:
   - Approach surface: 20:1 "outward and upward from each end of the primary surface" (`1.020.definitions.txt#L891-906`).
   - Transitional zones: 7:1 starting at "the same elevation as the runway surface" (`#L945-948`).
   - Horizontal plane: 150 ft above airport elevation (`#L925-929`).
   - Clear Zone (`#L915-916`) and Noise Impact at 55 LDN (`#L931`).

   A 35 ft building about 700 ft out along an approach, or about 245 ft beside the primary surface, would stick through the surface it sits under. So would one on ground more than about 115 ft above the airport inside the 5,000/10,000 ft arcs. There is no airport entry in `pipeline.yaml`, `resource_overlays.py` or `flags.yaml`. **Question:** fetch the Chapter 4 airport section and the Troutdale Airport runway geometry. Does any residential or mixed-use lot fall under these surfaces, and what does the overlay do to an obstruction?

2. **Floods outside the FEMA map get no flood flag, unless the city layer happens to carry them.** Troutdale's Flood Management Area is FEMA's 100-year floodplain and floodway "and the area of inundation for the February 1996 flood. In addition, all lands which have documented evidence of flooding" (`1.020.definitions.txt#L1313-1315`).
   - Our flood permit is FEMA only, and it cites "Troutdale TDC Ch 14" (`resource_overlays.py#L295-300`), which we don't hold. Section 1.016 calls the flood rules "4.500" instead (`1/1.016.txt#L5`); not held either.
   - The city layer does have a `flood96` field (`pipeline.yaml#L1071-1077`), but whether those polygons are inside the keep-out is unknown.

   **Question:** do 1996-flood polygons reach the `troutdale_veco_site` keep-out?

3. **Vegetation corridor and slope district: the rule text isn't held, and the map may miss the slope part.** The keep-out cites "TDC 4.311(A)" (`resource_overlays.py#L251-256`) with no held text. The layer's fields are Title 3 ones (`flood96, fema, wetbuf, riparian, title3`). The Slope District is defined by measurement, "Slopes of twenty-five percent (25%) or greater … minimum horizontal distance of fifty (50) feet" (`1.020.definitions.txt#L1536-1538`), and may not be in that layer at all. The corridor widths in 4.316/4.317 are unread (`1/1.040.txt#L344`). The general 15% slope flag (`flags.yaml#L1478`) catches most steep ground. Whether the layer matches the code's widths is an open question; any extra limits in 4.300 beyond the corridor are unknown.

4. **A quadplex may also owe the single-family setbacks.** 8.120.B.1.a says a quadplex meets "(i) the dimensional standards table in Section 3.130.C" (that is the *townhouse* table) and "(ii) All other clear and objective development standards that apply to detached single-family dwellings in the same zone (including … minimum and maximum setbacks, and building height), unless those standards conflict with this Code" (`8/8.120.txt#L11-12`).
   - The config uses (ii) only for the HDR (TC) height (`troutdale.yaml#L2535-2543`) and reads 3.130.B for everything else. It raises (ii) only for the parking buffer (`#L887-895`).
   - If (ii) brings in 3.130.A, the LDR front setback becomes 20 ft instead of 10, and the rear 15 or 20 instead of 10 (`3/3.130.txt#L14,L20` against `#L44,L49`). Tight lots would turn wrong.

   **Questions:** does 3.130.B "conflict" with 3.130.A and so displace it? Is "3.130.C" a misprint for 3.130.B?

5. **Chapter 7 (land division) was missed by the crossrefs ledger.** 8.130 says townhouses must meet "Any applicable clear and objective platting standards contained within Chapter 7" (`8/8.130.txt#L18`; also `#L9`). The ledger has no row for target 7, and we don't hold Chapter 7. It could change the townhouse (`unit_lots`) path through lot frontage or access rules. **Question:** does the LAND-DIVISION flag (`troutdale.yaml#L2526`) cover every `unit_lots` GREEN?

6. **Alley and arterial access rules point at standards with no section number, so no ledger can see them.**
   - "improved alley (defined as an alley that meets the jurisdiction's standards for width and pavement), access must be taken from the alley" (`8/8.120.txt#L72`).
   - "frontages only on collectors and/or arterial streets must meet the jurisdiction's access standards applicable to collectors and/or arterials" (`#L74`).

   Neither target is held. The config already says these are not encoded (`troutdale.yaml#L764-772`). **Question:** is any flag raised on lots that front only an arterial or abut an alley? Driveway spacing could refuse the approach.

7. **Net Area subtracts an overlay no document defines.** The definition takes out "area within a community resource protection overlay district" (`1/1.020.txt#L429`). A search of every held document finds that phrase only there; the nearest thing is a "structure designated Community Resource" (`8/8.165.txt#L26`). It is not among the deductions the config subtracts (`troutdale.yaml#L1180`, `#L1206`, `#L1776` and others). That matters for townhouse density at 25 units per net acre (3.140.B.3.c). **Question:** which map is this overlay?

8. **8.225 doesn't exist in the chapter we hold.** "Off-street parking, garages, and carports: See Section 8.225" (`3/3.130.txt#L162`), from 3.130.E, which the HDR quadplex reads (`troutdale.yaml#L2544-2545`). Our Chapter 8 goes from 8.220 (Reserved) to 8.230; a search finds no 8.225. The ledger already shows it as open; what's new is that the target is absent from the source, so it may be repealed or renumbered. Can't tell.

## Unlikely to make a GREEN wrong

9. **5.010 "Structures in setback areas" and 5.020 "Projections"** (`3/3.130.txt#L158-160`) are still open in the ledger. Projections can only loosen. 5.010 is probably about accessory structures; can't tell.
10. **"Planned Development District"** (`3/3.130.txt#L120`) isn't in the ledger and isn't held. It can only allow more units.
11. **Grade** is defined only as "as defined in the Uniform Building Code, as adopted by the City" (`1/1.020.txt#L298`), which we don't hold and Oregon no longer uses. Height measures from its own grade plane (`#L66-69`), so the risk is low. Story and lot coverage use "grade" too.
12. **Corner-lot depth** is "the length of its longest side lot line" (`1/1.020.txt#L352-353`). Our engine measures the lot's extent square to the front (`geom/corner.py#L318-324`), and nothing in `flats/` mentions "longest side". The two agree on rectangles. On a slanted lot the code's number is at least ours, so the risk runs toward a false YELLOW or RED, not a false GREEN.
13. **Rear yard on a lot with no rear line** is measured "from a 10-foot line parallel to the front lot line" (`1/1.020.txt#L574-575`; the sentence is garbled). The config never mentions it. How the engine draws a rear on a triangular lot here is unknown.
14. **Frontage counts private streets** (`1/1.020.txt#L279`). If we count public streets only, we are stricter, not looser.

## Defined words with no second definition found
I searched every held Troutdale document for "for the purposes of", "as used in", "(defined as", "shall mean" and "means".
- **Reached by the brief's words** (corner lot, through lot, frontage, story, alley, townhouse, quadplex):
  - Corner lot (`1/1.020.txt#L348`) and through lot ("Lot, Double Frontage", `#L356-361`) each have one definition.
  - Townhouse has one definition. "Attached Dwelling", "Single-Family Attached" and "Townhouse or Townhome" all send you to it (`#L42, L179, L187, L541`).
  - Quadplex has one definition; the second entry at `#L475` is only a pointer.
- **No local definition at all:** "flag lot", "setback" and "driveway" (only "Driveway Approach", `#L146`).
- **Second definitions in 1.040:** "Development" (`1/1.040.txt#L87` against `1/1.020.txt#L134`), plus "Site", "Structure" and "Basement" (`1/1.040.txt#L286, L313, L33`). These are scoped to the Chapter 4, 5 and 14 rules; none of our values depends on them.
- **The only "for purposes of" definitions that touch this building** are the rounding rules: maximum density rounds down (3.140, `3/3.140.txt#L14`) and parking rounds up (9.005, `9/9.005.txt#L6`). Neither changes anything for a fixed 4 units.

## Not done
- I did not go through the Troutdale rows in `uncited.csv` (about 34 KB) line by line.
- The glossary `--terms` output was too large to view and my filter on it was refused, so I read the term headings straight from the documents instead.
- Running the two ledgers rewrote `data/flats/crossrefs.csv` and `data/flats/uncited.csv`; both were already modified before I started.

