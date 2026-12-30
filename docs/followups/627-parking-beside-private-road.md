# 627. Portland: parking nearer a private road than the building is

**Tags:** [Claude] [scan: YES -- toward yellow, few lots]

Found 2026-12-30 by the first reading of rel42 (../vicinitideals-worktrees/rel42.reading/batch1.read-A.csv). Portland 33.266.120.C.1.a: parking may not stand nearer a street than the building. The check reads Metro's streets, not the private roads in flats/config/side_lanes.jsonl (item 610), which Portland's text makes streets when they lie in a tract and serve two or more lots.

Reach: 5 of rel42's first 46 Portland GREENs (1S1E27CD -01700, -01800; 1S2E03DA -03500; 1S2E10BB -01900; 1S2E12DA -00400), held by name; 610 held 5 more. Live run 175: 0 of 11,038 GREENs.

**Fix:** the parking rule reads side_lanes.jsonl with the same `lanes` settings as the window check (window_rules.yaml), in placement so another spot is tried, then the named holds come off. A drive to one home is no street (Steph 2026-12-30). Check whether other places' parking rules need the same.

**Also in this lane (12-30, Read-42C):** the lane list of 610 counts parking aisles, so some lots go YELLOW wrongly (1S109BA03600, 1S113BA07502, 1S115CC02800 for certain). Being sized and fixed: an aisle on the lot's own land, or one complex's parking aisle, is no street (coordinator call); in doubt it stays a street. Assign step only.

**12-30, aisles job BUILT:** 6c66fb1b6, riding rel42 (assign step): 18 lots let off (2 at $100k a home or less: 8220 SE Cornwell Ave, 15150 NE Glisan St). Counts: 116 lots held for a private lane alone. Kept as streets, to read: Portland condominium drives (about 17 lots), NW Arch Lane beside 219 NW Ebberts Ave, Hillsboro.

**12-30, parking rule BUILT:** flats/lane-parking-627 c5e5ed600, rides rel43 (1,214 lots declared: Portland 785, Milwaukie 276, Multnomah pockets 153). Trial of 50: up to 10 to GREEN (one at $100k a home or less), no GREEN lost, all ten named holds off. The five SE Roswell St lots stay YELLOW: Milwaukie keeps the street, and Portland's list of accepted keepers does not name Milwaukie. 219 NW Ebberts stays held. Coordinator call: a condominium's shared drive in Portland is a driveway, no street (16 lots, two at $100k a home or less); being built for rel43. Not covered: Portland's 10 ft parking setback and paving shares beside these roads; ten places with a like ban and no lane setting (hand-off).

**12-30, condominium drives BUILT:** flats/lane-parking-627 f29826a12, part 7 of rel43. 18 lots to GREEN by it (14 of the 16, 4 more), 2 stay YELLOW. Whole branch: up to 21 to GREEN, three at $100k a home or less (1N2E27AC  -00601, 1N2E36CB  -07800, 1S2E11CB  -03500), no GREEN lost. In the merge the last 12 item-610 holds come off. No city text names condominiums, so Steph may overrule. Closes 627 once rel43 ships.
