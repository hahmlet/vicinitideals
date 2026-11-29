# Estacada completeness check: overlays, cross-references, defined words (FOLLOWUPS 217, tier 2)

I edited nothing and made no rulings. I did not re-run `flats.encode.crossrefs` or `uncited`. I read the `data/flats/crossrefs.csv` and `uncited.csv` already in the working tree; git shows both as modified, so their date is unknown. One gap remains: I could not run a script to window every cross-reference within ±12 lines of each cited line (the sandbox blocked it). I grepped the cited section files by hand instead.

## Short answers to Steph's three questions
1. **Is there an overlay we haven't read?** The code names four special overlays: H-R, P-D, ASC and W-R (`16.12/16.12.010.txt#L35-L39`). H-R and W-R are ruled out in the config. ASC is still open and waiting on HUMAN_TODO 30. **P-D is mentioned nowhere in the config.** Several chapters the code points at are not held: 16.68 (geological hazard), 12.12 (driveways), and the chapter that carries the flood rules, which I could not identify.
2. **Have we followed every cross-reference?** No. Four rules that can change a number for the building were never encoded. Three are sizable: a side-setback rule tied to bedroom window height, the driveway distance from an intersection, and the 20 ft minimum and approval for a private road. The fourth is the D-zone extra setback on streets planned for widening.
3. **Have we found every place a word is defined?** Yes for second definitions: none outside 16.08 touch our values. But several words our values depend on have **no definition anywhere**, and "height" is defined only in airport terms.

## Findings, ranked by whether they could make a GREEN wrong

**Could make a GREEN wrong**

1. **Side setback grows with a high bedroom window. Not encoded, and the uncited ledger misses it.**
   - Quote: "Dwellings with a second story bedroom window that faces a side yard and is situated more than fifteen (15) feet above the ground level… the minimum side setback is calculated by dividing the lower windowsill height… by three… The bedroom may instead be equipped with an automatic fire sprinkler system" (`emc.16.zones.txt#L670`, R-3).
   - The same rule is in C-2 (`16.32/16.32.040.txt#L33`), CMU (`16.37/16.37.060.txt#L29`) and NCR (`16.25/16.25.050.txt#L32`).
   - A grep of `estacada.yaml` for "sill|bedroom|window" finds nothing, and none of these lines are in `uncited.csv`.
   - Question: how high is the pod's lowest side-facing upstairs bedroom sill above grade, including on sloped lots? And does the pod have sprinklers?

2. **Driveway spacing from intersections is not encoded.**
   - Quote: "New property access shall not be permitted within fifty (50) feet of an intersection unless no other reasonable access…" (`16.116/16.116.010.txt#L32`).
   - Spacing by street class is set at `#L30`, using the table at `emc.16.116.txt#L262-L270`: private access 10 ft on local streets, 100 ft on minor collectors, 200 ft on major collectors.
   - Estacada is not among the jurisdictions in `flats/config/driveway_spacing.yaml` (list at `#L58-L833`).
   - Related, unencoded: "shall not permit backing onto a public street, except for single-family dwellings" (`16.116.010.txt#L38`).
   - Question: is the "unless no other reasonable access" escape a clear and objective path?

3. **A drive shared by four townhouse lots is a "private road".**
   - Quote: a private road is "a private way… to provide vehicular ingress to… three to six lots or parcels" and needs "approved by the planning commission upon written findings"; "In no case shall a private street be less than twenty (20) feet in width"; a recorded maintenance agreement is required (`16.08/16.08.010.txt#L452-L458`).
   - Also, "access drive" is synonymous with "road"/"street" (`#L440`), so the pod's own drive could count as a street for setbacks.
   - The config handles only drives the lot abuts (`estacada.yaml#L187-L195`). It has no 20 ft minimum and no approval step.
   - Questions: does this hold the four-lot path out of GREEN? Does "access drive = street" put a street setback on the pod's own drive?

4. **NCR: building within 70 ft of Currin Creek is prohibited.**
   - Quote: "Development of structures within seventy (70) feet of the mean high water line of Currin Creek is prohibited" (`emc.16.zones.txt#L886`).
   - Parking fronting Eagle Creek Rd is also banned (`#L872`).
   - The config records both as doubts, neither drawn on the map (`estacada.yaml#L303-L304`, `#L705-L706`).
   - Question: does the creek run inside the 200 ft band from Eagle Creek Rd / Hinman Rd where NCR lots are admitted?

5. **D zone: extra setback on streets planned for widening.**
   - Quote: "Special Street Setbacks… the setback shall be the minimum prescribed above, plus one-half of the ultimate planned street right-of-way width" (`emc.16.zones.txt#L1060`, 16.26.040).
   - The list of streets to be widened is in the Transportation System Plan, which we don't hold. A grep of the config for "widening|TSP|Transportation System" finds nothing.

6. **P-D overlay is not handled.**
   - Quote: "Building permits for all or any portion of a planned development shall be issued on the basis of the approved plan" (`16.52/16.52.020.txt#L42`).
   - Planned unit subdivisions are also "subject to all applicable provisions" of P-D (`16.116/16.116.010.txt#L186`).
   - A grep of `estacada.yaml` for "16.52|P-D" finds nothing.
   - **Can't tell** whether a GREEN is at risk: it depends on whether any P-D overlay is mapped and whether the regional zoning layer carries it.

7. **ASC (airport overlay): still open.** Housing is barred or capped in some airport surfaces, and no map of them is stored (`estacada.yaml#L290-L294`). Height caps also defer to 16.54.030 (`16.24/16.24.040.txt#L83-L84`). Waiting on HUMAN_TODO 30.

8. **Flag-lot pole excluded from lot area.**
   - Quote: "The staff portion of a flag lot shall not be used in computing the size or area of the lot" (`16.08/16.08.010.txt#L260`).
   - Estacada is not in `flats/config/flag_lot.yaml` (only Portland is listed).
   - This could change the 2,500 sq ft per townhouse lot test and lot coverage. **Can't tell** how FLATS computes lot area for Estacada flag lots.

9. **Hazard and flood chapters are not held.**
   - 16.68 is cited only for 16.68.030 (`emc.16.zones.txt#L286`, `#L536`, `#L708`). The config's "procedure" reading (`estacada.yaml#L123-L130`) is unchecked against the chapter itself.
   - "Floodplain" is defined in 16.08 (`emc.16.08.txt#L186`), but no held chapter regulates it.
   - The FEMA flood layer does cover Clackamas (41005C, `pipeline.yaml#L1161`).
   - Question: which chapter or title holds Estacada's flood rules, and does it kill or only flag?

10. **EMC 12.12 Driveways: still open in the crossrefs ledger** (row 593, binding 0, no outcome). It is named at `16.116.010.txt#L114`, and implied by "Sidewalks, driveways and service driveways shall conform to standards established by this code" (`16.24/16.24.040.txt#L65`, and the same line in C-2, CMU and NCR). We don't hold it. It could set driveway width or spacing.

11. **"Height" has only an airport definition.**
    - Quote: "the highest point of a structure… measured from above mean sea level (AMSL) or above ground level (AGL)" (`16.08/16.08.010.txt#L215`).
    - There are no definitions of building height, grade or story (grep below).
    - If that definition applies to the zone caps, height runs to the very top of the building. The pod is 25–30 ft (`estacada.yaml#L775`) against a 35 ft cap, so this is probably safe. Question: on a slope, which ground point is the base?

**Lower: can only make a RED or REVIEW wrong, or carries no number**
- **Corner-lot rear setback equals the side setback** (`16.24.040.txt#L61`, `16.32.040.txt#L45`, `16.37.060.txt#L41`). Not encoded, but it only loosens. In NCR the corner rear equals the Eagle Creek Rd setback, which is zero (`16.25.050.txt#L44`, `#L48`).
- **W-R wetlands overlay** covers "wetlands **and riparian habitat areas** identified on the National Wetlands Inventory" (`16.56/16.56.020.txt#L5`). The config says the NWI layer FLATS already applies is the same map (`#L284-L286`). Check that the NWI layer (`pipeline.yaml#L1127`) actually carries the riparian polygons.
- **O-S is called an "Overlay"** in 16.12.060 (`emc.16.zones.txt#L378`) but listed as a base zone in `16.12.010.txt#L30-L33`. The config treats it as a zone (`#L944`).
- **Conditional uses:** the planning commission may increase setbacks or limit height (`emc.16.88.txt#L35-L37`). This matters for the R-3 one-lot fourplex, which is a conditional use. It is already covered by Steph's ORS 197A.400 ruling (FOLLOWUPS 85).
- **H-R:** ruled out, `estacada.yaml#L287-L289`.
- **16.84:** only 16.84.040 is held. The rest covers nonconforming uses and structures; low relevance.

## C. Where the words are defined (`16.08/16.08.010.txt`)

| Word | Line |
|---|---|
| Corner lot | L262-263 |
| Through lot | L296 |
| Lot width | L298 |
| Lot depth | L265 |
| Lot frontage (all street sides count as frontage on corner and through lots) | L267-268 |
| Front / rear / side lot line | L275-277 / L280 / L283 |
| Setback (incl. "any yard… abutting on a street… shall be considered a front yard") | L474-478 |
| Lot area | L259-260 |
| Alley | L47 |
| Road = street = access drive | L439-440 (also "Street. (See Road)", L487) |
| Private road | L452-458 |
| Parking space | L352 |
| Clear vision area | L99 |
| Accessory | L17 |
| Flag lot | L189 |
| Commonwall dwelling | L137 |
| Fourplex | L145 |
| Middle housing | L155 |
| Height | L215 |

- **Not defined anywhere** (grep of 16.08 for these as defined terms returned nothing): yard, building, story, grade, floor area, lot coverage, townhouse, driveway.
  - Lot coverage is written only as buildings "shall not occupy more than fifty-five (55) percent" (`16.24.040.txt#L87`). Whether eaves and porches count is open.
- **Second definitions:** a grep of every held Estacada chapter outside 16.08 for "for the purpose(s) of this | as used in this | shall mean | defined as | means" finds only two:
  - "public improvements" (`16.116/16.116.010.txt#L179`)
  - "limited use" (`16.54/16.54.050.txt#L5`)
  - Neither touches a value we use.

## Not done / for you to check
- I did not re-run the two ledger scripts. Re-run them to confirm none of findings 1–3 or 5 appear after a fresh run.
- Chapters named in the text but not held: 16.61, 16.62, 16.65, 16.66, 16.68, 16.72, 16.74, 16.80, the rest of 16.84, 16.92, 16.104, 16.108, 16.112, and 12.12. Only 16.68 and 12.12 look able to move a number.
- A full 12-line window check around every cited line needs a script run outside this sandbox. I covered 16.24.040, 16.25.050, 16.32.040, 16.37.060, 16.26.040, 16.76.010, 16.60.010 and 16.116.010 by grep.

