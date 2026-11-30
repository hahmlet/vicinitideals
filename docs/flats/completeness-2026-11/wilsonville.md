I answered all three questions for Wilsonville. **Three gaps could each make a GREEN wrong, and none of them is in the config, the existing ledgers or rulings.yaml:**

1. The Willamette River Greenway is not screened at all.
2. 4.169's corner-lot rule (a front setback on both streets) is applied only to through lots, so corner lots get a smaller street-side setback.
3. The planned-development zones PDR-1 to PDR-6 carry no minimum lot width or depth.

I edited nothing and made no rulings. I ran `crossrefs` and `uncited` as the brief said, so `data/flats/crossrefs.csv` and `uncited.csv` were rewritten; both already showed as modified in git before I started. I also ran `definitions` and `words` (they print only).

## A. Overlays, special districts, hazard areas

Ranked by how likely each is to make a GREEN wrong.

1. **Willamette River Greenway (4.500–4.514): not handled. Yes, it can make a GREEN wrong.**
   - `4/4.508.txt#L2-L3`: "may be allowed within the Willamette River Greenway Boundaries subject to a Conditional Use Permit by the Development Review Board: A. All uses permitted in the underlying zone which are not listed as permitted uses in Section 4.506."
   - 4.506 lists no housing (`4/4.506.txt#L2-L9`). The boundary is "generally 150 feet from the ordinary low water line" (`4/4.504.txt#L3`).
   - No Wilsonville greenway layer exists in `pipeline.yaml` (grep shows only the Oregon City and Milwaukie greenway layers, L1296 and L1327).
   - The only config mention is the 4.514 card (`wilsonville.yaml#L915-L923`), which says the 75 ft bank setback is "held by the natural-resource overlay layer". The only such layer for Wilsonville is SROZ, and nothing addresses the conditional use permit.
   - Gladstone has the same gap, and it is written down in `Lot Analysis/quadfit/config/overlays.yaml#L1202-L1217`. Wilsonville's is not written down anywhere.
   - Question: kill or flag riverfront lots in Wilsonville, and where would the boundary polygon come from?
2. **Wilsonville Road IAMP Overlay (4.133): not handled. Can't tell if it reaches residential lots.**
   - Access approval inside the overlay "is a Class II decision" and "shall be granted only after joint review by the City and [ODOT]" (`4.planning.txt#L9264-L9272`).
   - It applies to development on parcels of two acres or less (L9253).
   - No layer, and no reading card. Whether any R or PDR lot sits inside Figure I-1 can't be told from the text.
3. **Earth-movement and hillside hazards (4.171(.03), (.07)): partly handled. Can't tell.**
   - Slopes over 25% need an "engineering geologic study approved by the City" (`4/4.171.txt#L15-L16`).
   - Hazard areas are mapped from DOGAMI (L60). The DOGAMI landslide layers serve only unincorporated Clackamas and Gladstone (`pipeline.yaml#L1346-L1362`).
   - The slope screen bins on the 85th-percentile slope, with "> 20 = cost_prohibitive" (`overlays.yaml#L25-L29`). A lot with a steep patch below that statistic, or one on a mapped slide, would not be caught.
4. **Already handled, no action:**
   - SROZ: layer `overlay_wilsonville_sroz` plus a carve (`overlays.yaml#L945-L973`). Its own note admits it under-flags lots near the 100 ft no-review distance.
   - Flood plain 4.172: FEMA floodway carve and SFHA flag, jurisdictions "all" (`overlays.yaml#L1419-L1443`).
   - Old Town overlay: `wilsonville.yaml#L745-L760`.
   - Coffee Creek: L111-L120.
   - PDI-RSIA: zone at L3627, plus the 2026-10-02 ruling.
   - Solar "S" overlay: L37-L53, guarded by a test.
   - Village Center address overlay: the Pattern Book flag, `flags.yaml#L1494`.
   - Historic resources (4.171): `historic/protection.yaml#L290`.
5. **No risk to a GREEN:**
   - Screening and Buffering overlay 4.137.5 applies only to PDC and PDI land (`4.137/4.137.5.txt#L12-L17`). No card, but nothing to screen.
   - Lighting overlay zones 4.199.30 cover lighting only.
6. **Side note (could cause misses, not a wrong GREEN):** zones PDR-7 and RA-H are in 4.110 (`4.planning.txt#L2892`, L2902) but have no entry in the config. The config says it holds "PDR-1 through PDR-6" (`wilsonville.yaml#L88-L89`).

## B. Cross-references near cited lines

Ranked by risk to a GREEN.

1. **4.169(.01) covers corner lots too, but only its through-lot half is applied.**
   - The text: "Buildings on double frontage lots (i.e., through lots) and corner lots must meet the front yard setback for principal buildings on both streets" (`4/4.169.txt#L2`).
   - The config cites it only for `front_lot_line_through` (`wilsonville.yaml#L1380-L1389`).
   - Corner lots keep `setback_street_side_ft` at 10, or 20% of lot width, from 4.113(.02) (e.g. L1643-L1646, L1988, L2144, L2300). The front setback is 15 or 20 ft, so this is stricter.
   - The target is held and read. No ruling covers it.
   - Question: does 4.169 override 4.113(.02)'s corner side yard? That is Steph's call.
2. **PDR Table 2's lot width and lot depth columns are not encoded.**
   - The column header is "Minimum Lot Width at building Line/Minimum Street Frontage of Lot" and the next column is "Minimum Lot Depth" (`4/4.124.txt#L91-L96`).
   - PDR-1 is "80/80 100" (L104) and PDR-2 is "60/30 70" (L109). PDR-3 to PDR-6 widths are 40, 35, 30, 30, with depth 60.
   - PDR-1 to PDR-6 carry only `min_frontage_ft` and coverage, which are quoted from the same lines. The zone notes say "Depth 100ft" and "Depth 70ft" but encode neither (`wilsonville.yaml#L2028-L2029`, L2184).
   - In PDR-1, a 56 ft pod with 10 ft side setbacks needs 76 ft, so a lot 76–80 ft wide passes today when it should fail on 80.
   - **The uncited ledger misses this because the line is already cited by another field.**
3. **Front-yard averaging (4.182): not followed, no card.**
   - "the front yard depth shall not be less than the average depth … of existing front yards on at least two adjoining lots within 150 feet" (`4/4.182.txt#L2-L3`).
   - 4.113(.02) opens "unless otherwise provided for by the Code" (`4/4.113.txt#L41`). Averaging can raise the front setback above 15 or 20 ft.
   - Question: can we measure neighbouring setbacks, and if not, how is the lot held?
4. **Arterial special setback (4.177).**
   - "The minimum setback shall be 55 feet from the centerline or 25 feet from the right-of-way designated on the Master Plan, whichever is greater" (`4/4.177.txt#L17-L18`).
   - The card closes it as `other_stage` but admits it is "the same gap" as Multnomah's recorded refusal (`wilsonville.yaml#L891-L904`).
   - Question: is an arterial-fronting Wilsonville lot held back from GREEN, or only noted? `street_class_wilsonville` exists to identify those lots.
5. **Future-street setback (4.113(.02)A.4 and B.4).**
   - "No structure shall be erected within the required setback for any future street shown within the City's adopted Transportation Master Plan or Transportation Systems Plan" (`4/4.113.txt#L50`, L59).
   - The config waves it off as not applying "to a four-unit pod on its own lot" (`wilsonville.yaml#L31-L34`). It actually applies to any lot a planned street crosses.
   - We do not hold the TSP.
6. **Already open in the config, so not new:**
   - 4.125(.22) to 4.140(.10)C, approved Village plans (L3099-L3100).
   - Frog Pond Table 8B unread (L2997).
   - The Villebois Pattern Book.
   - The Old Town book's façade-width cap ("shall not exceed … 60 percent of the lot width", `old-town-residential-design-standards.txt` around L518) is unencoded, but OTR is RED anyway on roof and height.
7. **Crossrefs ledger noise for Wilsonville:** 4.150, 4.139.5 and 4.600.00 are listed as unanswered, but each target is held (4.150 is a range reference; 4.139.5 is probably a typo for 4.139.05). Only 4.1.4, a Comprehensive Plan reference, is truly not held. None of them binds.

## C. Defined words

The main glossary is 4.001, at `4.planning.txt#L232-L1674`. I searched the whole chapter for local definitions ("for the purpose(s) of this…", "as used in this", "shall mean", "is/are defined as"; 70 hits). None of them redefines lot width, depth, coverage, setback, yard or height for our zones. The only second definitions that touch our values are below.

1. **"Lot width" versus "width at building line."**
   - 4.001(165) defines lot width as "the mean horizontal distance between the side lot lines" (`4/4.001.txt#L297`).
   - The R and OTR standards say "Minimum lot width at building line" (`4/4.122.txt#L43-L45`). "Building Line" is defined at 4.001(42), L82.
   - The two can differ on a lot that narrows toward the street. Question: which measure does the screen use?
2. **"Building or Structure Height", 4.001(44)** (`4/4.001.txt#L84-L85`): "If a building is divided into units by means of masonry division walls, each unit shall be considered separately." On a slope, a downhill unit measured separately could come out over the limit. Can't tell, because it depends on the pod's wall type.
3. **Front lot line has two definitions.** One is 4.001(161), which is captured. The other is 4.001(121), "For purposes of the solar access regulations… For corner lots the front lot line is that with the narrowest frontage" (L206-L207). It is solar-only, so no risk.
4. **Side yard, 4.001(371):** "Where a corner lot has an existing building with a primary entrance, the side … without the entrance shall be deemed the side yard" (L709-L710). This can move which street gets the front setback on a lot with a house still standing. Not captured; low risk.
5. **Errors in the `words.py` ledger:**
   - "building height" is attached to the Appropriate Potential Tree Height entry (`4.001.txt#L35`), not 4.001(44).
   - "frontage" is attached to "Building Frontage Width, Minimum" (L80). Street or lot frontage is in fact undefined anywhere in the code; the only frontage rules are the cluster-courtyard notes at `4.planning.txt#L5045` and L7266.
   - "attached dwelling" is shown as silent, but 4.001(94) defines "Dwelling Unit, Attached" (L168).
   - "grade" is silent, and correctly so: height is measured from "average elevation of the adjoining ground".
6. **Checked and consistent:** corner lot (captured, `wilsonville.yaml#L959-L987`), through lot, lot depth, yard, setback, story, townhouse versus quadplex (4.001(335) and (251)), middle housing, floor area, lot coverage, alley, private drive and flag lot. Lot coverage has one other rule, the townhouse combined-lots basis at `4.planning.txt#L7429` and in the OTR book, and neither touches the pod on one lot.

## Not done, and what you should check

- I checked cross-references by grep around the cited ranges, not line by line through every one. The RN (4.127) and Village (4.125) cited blocks got a lighter pass than R, PDR and OTR.
- I did not run `glossary.py`, and did not check whether the IAMP overlay or the Greenway boundary actually covers any R or PDR lots; that needs the GIS.
- Items A1, B1, B2 and B3 are the four to check first. B1 and B3 need Steph to rule.

