I answered all three questions (A overlays, B cross-references, C defined words) for Cornelius only. Nothing was edited. I ran the crossrefs and uncited ledgers with the Cornelius layer argument, so neither CSV was rewritten; glossary and words were run read-only. One gap in method: I couldn't run my own script to list every cited line ±12, because the sandbox blocked `python -c`. So for B I searched the cross-reference phrases in all the cited sections of R-7, R-10, A-2 and CR, plus 18.145, 18.100.040 and the use sections. The GMU ordinance's cross-references are covered only by the crossrefs ledger.

The short answer: yes, there are overlays we have not read. The natural resources overlay (NRO), the floodplain district (FP) and Clean Water Services (CWS) stream buffers can each make a GREEN wrong. None of them has map data, and two of the documents they point to are not held.

## Ranked by whether a finding could make a GREEN wrong

**1. The NRO is set up as a zone, but it is an overlay with no map, and its setback table is not held.**
- The config treats NRO as its own zone that refuses the building (`cornelius.yaml#L1613-L1632`), and notes it is "Not on either map" (L1614).
- The code says the NRO applies to "the resource sites **and abutting properties** identified in the natural resources inventory and map" (`cmc.18.95.nro.txt#L23`). It also applies to "All parcels newly annexed into the city containing Goal 5 natural resources" (L39).
- Setbacks come from "Table A in the natural resource protection plan" (L35, L39). Neither that plan nor the 2002 Natural Resources Inventory and Map is held, and the crossrefs ledger can't see them because they have no section number.
- **Could make a GREEN wrong: yes.** An R-7 or A-2 lot under the overlay is judged on its base zone alone. It can be GREEN while needing a conditional use permit or PUD (L167) or a setback we never take.
- Question: where can we get the NRO map and Table A?

**2. Floodplain district (FP, 18.90): not encoded, and the config gives no flood check.**
- The config says "Flood construction and no-net-loss standards ... the flood layers are local work" (`cornelius.yaml#L668-L670`, L1633-L1635).
- What the code adds:
  - In the floodway: "Prohibit encroachments in the regulatory floodway including fill, new construction" (`cmc.18.90.fp.txt#L678`).
  - Where no floodway is mapped, no new construction in A1–A30/AE zones unless the base flood rises no more than one foot (L578).
  - "no net loss" standards across the whole special flood hazard area (L254, L730).
  - AO zones: residential lowest floor raised above grade (L706).
- The land-division code also bars dwellings on NRO or FP land in an expedited partition (`cmc.17.subdivisions.txt#L1343-L1351`). That reaches the townhouse unit-lot path. The config does not mention it (I searched for "expedited|ELD|land division" and found nothing).
- FP also has its own glossary: Basement, Structure, Development, Footprint, Lowest floor (`cmc.18.90.fp.txt#L931-L1239`). Its Basement entry is a second definition beside `cmc.18.195.definitions.txt#L87`.
- **Could make a GREEN wrong: yes,** wherever a lot is in a mapped flood zone.
- Question: does any FLATS-wide flood layer run on Cornelius lots? From the config, none does.

**3. R-7: setbacks measured from CWS buffer areas.**
- The code: "All setbacks shall be measured from Clean Water Services (CWS) required buffer areas, where applicable" (`18.20/18.20.050.txt#L68`).
- It is recorded as NOT ENCODED (`cornelius.yaml#L653-L655`). The CWS standards are not held, and the ledger can't see them (no section number).
- **Could make a GREEN wrong: yes,** on any R-7 lot near a stream or wetland.

**4. Known gaps the config already records, which can each produce a GREEN that should not be one:**
- Setbacks are measured from "the lot line following any required dedication" (`cmc.18.195.definitions.txt#L646`; recorded at `cornelius.yaml#L368-L370`). The street width that decides any dedication sits in "Chapter 5 of the adopted public works standards" (`18.20/18.20.060.txt#L49,L62`; `18.35/18.35.060.txt#L69`; `18.100/18.100.040.txt#L19`). **We hold only Section 2c of the public works standards (driveway spacing, `cornelius.yaml#L291-L297`); Chapter 5 is not held.** Could make a GREEN wrong: can't tell.
- The flag-lot pole counts toward lot area. The code says it should not (`cornelius.yaml#L707-L709`).
- GMU's corner front: the code says "the frontage with the higher street classification shall be deemed the front lot line" (`ord.2026-06.18.75.txt#L135-L136`). The config keeps the narrowest-frontage reading anyway (`cornelius.yaml#L1482-L1484`). This is a second definition of front lot line that we have read and chosen not to follow. Question: does keeping narrowest frontage move any GMU townhouse lot?
- "Not more than two lots may be served by one shared driveway" on the townhouse plat (`cornelius.yaml#L632-L647`; FOLLOWUPS 25).
- The 100 ft distance from an intersection for an entrance in A-2 and CR (`cornelius.yaml#L624-L630`).

**5. Crossrefs ledger: 8 items marked BINDING are still open, but they are not real gaps.**
- All 8 are in `ord.2026-06.18.75.txt`, e.g. "18.75.0605", "18.75.04550", "18.75.060065". They are redline mark-up where a struck section number and its replacement ran together (L44, L113, L130, L157, L188).
- Every target section is in the same ordinance and is read in the GMU block (`cornelius.yaml#L1427-L1457`).
- They could be closed as misreads; I did not edit anything.

## A. Overlays and special districts the code names
The district list is at `cmc.18.05.general.txt#L51-L70`. I also searched all docs for overlay, plan district, subarea, combining, corridor, historic and hazard.

| Name | Handled? | Could it make a GREEN wrong? |
|---|---|---|
| NRO | Set up as a zone; never fires (no map) | Yes (item 1) |
| FP / special flood hazard area | Not encoded | Yes (item 2) |
| CWS buffer areas | Not encoded | Yes (item 3) |
| MSDO Main Street Design Overlay, MSC, CE | Ruled out: repealed by Ord. 2019-10 (`cornelius.yaml#L272-L274`, L1639) | No |
| C-1 | Ruled out: repealed (L1637) | No |
| GMU subdistricts A/B/C (Figure 18.75.045-1) | Known; figure not traced (L1420-L1425) | Already held short of GREEN |
| Council Creek Regional Trail corridor, 30 ft buffer, GMU only | GMU only (`ord.2026-06.18.75.txt#L338`) | No |
| Solar balance point (18.160) | Flagged as a warning, not a colour change (L553-L581) | Ruled by Steph; GREEN can stand with a warning |
| "registered historic district" | Appears only inside the FP definition of historic structure (`cmc.18.90.fp.txt#L1053`) | No historic overlay exists in the stored code |

The zone list printed at `cmc.18.05.general.txt#L51-L70` includes no subarea or plan district, and no other overlay turned up in the search.

## B. Cross-references with no section number (the crossrefs ledger misses these)
| Reference | Target held? | Could it change a number for the building? |
|---|---|---|
| Natural resource protection plan, Table A (`cmc.18.95.nro.txt#L35,L39`) | No | Yes (setbacks) |
| CWS standards and buffers (`18.20.050.txt#L68`; `cmc.18.90.fp.txt#L442`) | No | Yes |
| Public works standards, Chapter 5 (`18.20.060.txt#L49,L62`; `18.100.040.txt#L19`) | No (only Section 2c held) | Can't tell (dedication width) |
| "public works standards" for the driveway curb apron (`18.20.060.txt#L54`) | Only Section 2c held | Can't tell (apron or width) |
| Parking zone "Map 1" (`18.145.030.txt#L5`) | No | No: the table applies "regardless of the parking zone" |
| "city site development code" (`18.100.040.txt#L51`) | No | No (grading) |

Numbered references still open and not held: Chapters 18.105, 18.110, 18.115, 18.120, 18.125 and 18.135. Each leads only to a conditional use, PUD, variance, temporary use, zone change or nonconforming use, not to a standard for a by-right building. Also open: ORSC R322.2.2 flood openings (`cmc.18.90.fp.txt`) and CMC 13.30.020 (CWS, `18.10.040.txt`). The rest of the open list (about 100 rows) is history notes ("Code 2000 § 11.xx"), not yet closed as misreads.

The uncited ledger (101 rows) shows no residential-zone figure for the building that is unhandled. The GMU 18.75.065 and ordinance lines it lists are old struck text the config has already read (L1432-L1459). A-2's "minimum average lot width shall be 75 feet" (`18.35/18.35.050.txt#L93`) applies only to multi-unit dwellings (5+ units, `cornelius.yaml#L344-L346`), and (1) names the quadplex separately (L89).

## C. Defined words
All definitions are in `cmc.18.195.definitions.txt`. I listed its entries and searched every doc for "for purposes of this", "means", "is defined as" and "as used in this" outside 18.195. Second definitions found:
- **Front lot line:** the 18.195 entry is "for purposes of the solar access regulations" (L291-L292). CMU and CC each define their own (`cmc.18.60.cmu.txt#L191`, `cmc.18.65.cc.txt#L219`), and so does GMU (`ord.2026-06.18.75.txt#L135`). CMU and CC refuse the building; GMU is item 4.
- **Parking space:** 8.5 × 20 in 18.195 (L520) against 9 × 20 in `cmc.18.145.parking.txt#L501`. Ruled 9 (`cornelius.yaml#L449-L457`).
- **Clear vision zone, and private access treated as a street:** both apply only in 18.150.070 (`cmc.18.150.special-use.txt#L211,L215`). Not encoded and recorded.
- **Net acre:** R-7 and A-2 each define their own (32,670 sq ft). Already captured (`cornelius.yaml#L377-L386`).
- **FP glossary:** see item 2.

Defined once only: corner lot (L417), through lot (L757), lot width (L429), lot depth (L420), yard (L830), setback (L645), height of building (L323, file 18.195.080), grade (L310), story (L702), townhouse (L218), middle housing (L191), floor area (L282), lot coverage, alley (L62), street (L705), street side lot line (L708), accessory structure (L32), flag lot (L259).

Not defined anywhere, per the words tool: driveway, frontage, front/rear/side yard, multifamily, attached dwelling.

Open wording questions (no rulings made):
- "Height of building" is measured from "average grade" (L323), but the code defines only "Grade (ground level)" (L310). Is that the same thing?
- "Lot" means "a unit of land created through a subdivision" (L411). Does a parcel from a partition fall under the "No lot shall..." standards?
- "Street side lot line" includes an alley (L708). The corner-lot definition excludes alleys, and the zones apply the street-side yard only "On corner lots", so I see no effect.

## What the coordinator should check
- Whether any FLATS-wide layer (FEMA flood, wetlands, CWS) runs on Cornelius lots outside this config. If none does, items 1–3 are live gaps that could produce a wrong GREEN.
- The cited-line ±12 sweep for B was done by hand per file, not by script (sandbox), and does not cover the GMU ordinance's cross-reference phrases beyond what the crossrefs ledger shows.

