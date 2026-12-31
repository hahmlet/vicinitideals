# 644. Oregon City: a lane shared by two or more homes is not counted as a side street

Found 2026-12-30 (rel42 batch 8 part S). `side_lanes.jsonl` covers almost no Oregon City lots, because `window_rules.yaml` gives the city no window rule. A shared lane along a side line then never makes the lot a corner lot, though the city's file says private drives are streets.

- Wrong green: 160 Barker Rd (32E06BB03001), building 8.6 ft from the lane, corner side yard 10 ft (Table 17.08.040). Hold asked for rel42.
- 25 of the 191 live Oregon City greens have a mapped drive or side-by-side strips along a side or rear line; being read (`../vicinitideals-worktrees/rel42.reading/lanes-oc-644.csv`). List made by /root/rel42S8/rd4.py on 137.
- To do: read lanes for every city whose code counts private drives as streets, window rule or not; check which other cities have the gap.
- A drive serving one home is no street (Steph).

Aside: Glenview Ct, no address (32E08DB04401) shows $16,618 a home and is a real empty lot, but the county value looks far too low (636).

**Oregon City read, 12-30** (31 lots, rel42.reading/lanes-oc-644.csv): 20 right, 10 with a lane fault (2 of them already held under 628, 8 asked under 644 with 160 Barker), 1 power-line tower (12777 Myrtlewood Way, 637).

**The gap is wider than Oregon City.** Only the window check reads `side_lanes.jsonl`; yards, the front line and the rear line never do, and 628 adds only the drive distance. No lanes are read at all in West Linn (10 suspects), Durham (2), Gladstone, Estacada, Molalla, Happy Valley, Sandy, Tigard, King City and Wood Village, though their codes count private ways as streets. 51 more greens have a lane listed for windows only: unincorporated Washington County 30, Portland 9, unincorporated Clackamas 8, Beaverton 2, Forest Grove 2.

**Fix to build:** (1) list lanes for every place whose code calls a private way a street; (2) judge corner yard, front, rear and drive distance with the lane as a street and without, and keep the worse; (3) count side-by-side access strips on the tax map too. Read first whether Oregon City's exception for quadplexes in the driveway table also covers the distance from a corner. Build it on item 639's count fix.

**West Linn, Durham and the 51 read, 12-30** (63 lots, rel42.reading/lanes-644-b.csv): 3 holds asked for rel42: 21E24BD01800 (4322 Mapleton Dr), 1S114DD00101 (8520 SW Jamieson Rd), 1S2E11BC  -10600 (3312 SE 122nd Ave, not certain; 2 ft north cures it). The other 60 give no hold for a lane. The fix is being built on flats/lane-streets-644.

**Code rules for the builder (Read-42R8, 12-30; check each against the text):**
- Oregon City: the fourplex exception waives only the spacing between driveways. 16.12.035 part B (#L22) keeps the corner distance; a lot too small for it puts the drive as far from the corner as it can, no more than 5 ft from the neighbour's line, as the city engineer approves. Measured along the street from the crossing street's right-of-way to the nearest part of the drive.
- Which line is the front: narrowest frontage in unincorporated Washington County (106-113.1); shortest line in West Linn, Portland, Forest Grove; both lines in Durham; owner's choice in Beaverton. The rear line and the no-parking front yard move with it.
- Unincorporated Washington County: yards are measured from the property line, sidewalk or easement for public travel, whichever is closest to the building (106-221).
- West Linn: a street includes a private way (02.definitions#L971), street side yard 15 ft. Durham: street side yard 20 ft.
- Unincorporated Clackamas: a private road line is a front only where the car comes in from it; else a side line, no yard changes.
- Portland CM/CX zones (33.130.215.C): the maximum setback applies to two streets only, those of the highest transit class; a line that is no Civic Corridor needs half the wall within 10 ft.
- Forest Grove: a lane is a street only when it serves three or more lots.
- Wrong counts in side_lanes.jsonl: 1S114DD00101 (listed 3, serves 2), 1S201BC08400 (own forecourt), 1S113BA07600 (church car park), 1S1E01BD  -25600 (listed 10; own aisle and one neighbour's car park), 1S1E19BA  -14200 (listed 2, serves 1).
- Look for a moved plan before turning a lot YELLOW: 1S114DD00101 and 1S2E11BC  -10600 may pass.
