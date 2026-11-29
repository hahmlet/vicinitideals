I answered A, B and C for King City. I made no edits and no rulings; I ran `crossrefs` and `uncited` (their CSVs were already modified in the tree beforehand). The main point: only the four Kingston Terrace (KT) zones can go GREEN — every older district has `quadplex_allowed: false` (king-city.yaml#L622–L1541) — so everything below is about KT.

## Could make a GREEN wrong (ranked)

1. **KT's own street widths may never feed the right-of-way setback.** 16.80.060 A.1 widens the setback by whatever right-of-way "applicable city, county, or state standards" require (16.80/16.80.060.txt#L3). Table 16.114-1 keeps 16.80 in force in KT (kingston-terrace.txt#L62–L63). The config uses 25 ft from centerline for "all other city streets" (king-city.yaml#L313–L318). KT's street sections print 42 to 102 ft rights-of-way (16.114/16.114.120.txt#L95, L192, L201, L228, L251), and the uncited ledger lists them as unfielded. **Question:** is the KT street table a "city standard" under A.1, so a lot on a 102 ft Median Street needs 51 ft from centerline rather than 25? A separate known gap: the config already says the dedication itself is not encoded (king-city.yaml#L1648).

2. **A Town Center map we don't hold.** "The Regulating Plan, Figure 16.114-9, identifies the location of a Municipal Zone…", a Mixed-Use Zone, and "the location of public parks and open space within the Town Center" (16.114/16.114.100.txt#L22–L31). A grep of the config for "Regulating Plan", "Municipal Zone", "16.114-9" and "16.114.110" finds nothing. A Town Center lot inside the Municipal Zone or a planned park could screen GREEN. Yes / can't tell: the figure isn't held, and Table 16.114-2 has no Municipal column (kingston-terrace.txt#L142–L153).

3. **Wetland review reaches 100 ft, but the flag only fires on touch.** "contains all or part of a locally significant wetland, or is within one hundred feet of such a wetland, must comply" with a Goal 5 safe-harbor review (kingston-terrace.txt#L719–L722, L776–L781). The `dsl_lwi_wetlands` and `metro_wetlands` flags fire only when the lot touches the polygon (resource_overlays.py#L57–L63). A lot 1–100 ft away is GREEN with a review still owed. That is paperwork, not a ban: building inside the protection area is limited (L836–L858), but nothing stops a building outside it.

4. **Three chapters KT says apply are not held, and the crossrefs ledger misses them.** The ledger misses them because the table prints bare chapter numbers with no "Section" or "Chapter" in front, which the ledger doesn't pick up.
   - **16.140 Floodplain and Drainage Hazard** ("Applies", L74). The FEMA floodway and flood-zone flags cover all jurisdictions (overlays.yaml#L1419–L1442). But "Drainage hazard area" means areas "subject to flooding as the result of a twenty-five year storm" (kcc.16.24.definitions.txt#L182–L184), and no layer maps it. Can't tell.
   - **16.128 Tree Removal** ("Applies", L67). Can't tell whether tree retention limits where the building can sit.
   - **16.120 Manufactured/Mobile Home Regulations** ("Applies", L65). Probably harmless: 16.24.030 says a manufactured home "does not mean any building or structure subject to the structural specialty code" (definitions.txt#L1271–L1280). But the floodplain list defines it differently — "transportable in one or more sections… built on a permanent chassis" (L292–L298). **Question:** does the factory-built pod ever fall under the first wording?
   - 16.180 Fences and 16.164 Variance also apply; neither changes a number for the building.

5. **The detailed habitat map lives at City Hall.** Upland habitat areas use "A more detailed map… available at City Hall… resources and buffers" (kingston-terrace.txt#L1048–L1052). The screen flags them using Metro's Title 13 map as a stand-in, graded C (overlays.yaml#L519–L530). Where the city map is wider, a lot could be wrongly GREEN. Can't tell. The HCA section ties itself to "a mapped Upland HCA identified in the Metro Title 13 Inventory" (L1073–L1075), which partly backs the stand-in.

## B. Cross-references near cited lines (only what the ledgers don't already show)

- 16.114.150 B.2 (cited at L3016–L3019): middle housing on an existing lot is allowed outright "subject to design and dimensional standards and HCA standards". 16.114.090 is held but not encoded, and it is covered only by the proxy flag (item 5).
- The 16.80.060 A.1 link to 16.114.120 is item 1.
- **16.212 Neighborhood Circulation** ("Applies as modified by Section 16.114.120", L105): we don't hold it. It shows in crossrefs.csv with no outcome recorded, and it could take ground from the lot.
- Everything else within ~12 lines of a cited line is either held or doesn't reach the pod:
  - Table 16.114-5/-6 and private/common open space are for multi-unit buildings only (16.114.060.txt#L111, L129; kingston-terrace.txt#L579, L593).
  - ORS 455.417 is EV wiring capacity.
  - Note 14's building-code setbacks are already marked not encoded.
  - The no-backing-into-the-street rule in 16.136.070 A is already noted (king-city.yaml#L363).

## C. Defined words

These come from a grep of all 13 held texts.

**Defined twice, with only one version captured:**
- **"Street"**: the config uses L589–L591 ("a public or private way… to provide access"). A second entry at **L958–L962** reads "a way which provides access to property, or provides travel between places by means of vehicles or other modes". **Question:** does an alley or shared drive count as a street under L958? If so, it creates another front lot line, and the front maximum of 26 ft would apply on that side too.
- **"Front lot line"**: L464 (used) and L807–L815, which is for solar access only ("for corner lots… narrowest frontage"). Harmless, because both solar chapters are exempt in KT (L64, L102).
- **"Structure"**: L352 (floodplain: "walled and roofed") and L963 (general). **"Development"**: L111, L173 (flood) and L667 (signs). These only matter if 16.140 is ever read.
- **"Manufactured home"**: L292 and L1271 (item 4).

**Not defined anywhere in the held code:**
- **"story"**: Table 16.114-4 note 19 says "5 feet for a single-story structure, and 10 feet for two-story structures" (kingston-terrace.txt#L297) and nothing for three stories. The config holds 10 ft (king-city.yaml#L2138). **Question:** how many stories is the pod, and does 10 ft hold for three?
- **"grade"**: height is measured from "average grade along the front foundation" (L67–L69), but grade itself is undefined.
- Also undefined: **alley, driveway, flag lot** (only in the solar definition at L815), **middle housing** (used at L3016) and **floor area** (only floor area ratio, at L391). **"Frontage"** is defined only for signs (L688).
- "Townhouse" appears only as another name for "Dwelling, single-family attached" (L1209–L1214). That entry sits outside `definitions_at` L20–L1117, which the config already admits (king-city.yaml#L109–L116).
- KT's own net-density definition (16.114.050 B) is already captured.

## Not done
- I did not run `words.py`, `glossary.py` or `definitions.py`. Part C comes from a direct grep, so I can't say what those ledgers already show as handled.
- The `uncited` run printed the totals for every layer; I read only King City's rows in `data/flats/uncited.csv`.
- I did not open Figures 16.114-9, -10 or -11, or Chapters 16.128, 16.140 or 16.212; none of them is held.

