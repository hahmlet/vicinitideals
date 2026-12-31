# 636. Prices shown too low: half-empty county records and older, dearer sales

**Tags:** [Claude] [scan: NO]

From Cheap-A, 2026-12-30 (../vicinitideals-worktrees/cheap-greens-633/w1-A.read.csv). Follows 620.

1. **Partial county record** (house on the ground, no building size or year on the roll, so the price is land or less): 16 greens. rlis_taxlots PROP_CODE=101, BLDGSQFT=0, YEARBUILT=0: 21E01CC03601, 31E12AA04800, 12E29DB11600, 12E31AA08900, 12E31DB00800, 12E32AD02601, 21E13BB02700, 22E19BB00900, 21E01DC00500, 1S111AB01401, 21E02DB02700, 21E01DB01401, 11E25DC05000, 21E02AD05000, 12E29CA02700, one in Portland.
2. **Last sale far above the price shown:** 20 lots (over $400k and over 1.3 times the county value). 620 counts a sale only within two years. 2465 SW Scenic shows $7,755 a home and sold in 2023 for $705,000. Newer ones may be missing from 620 altogether: 1S2E20AD  -09900 (2026-03, $520k), 1S2E10BB  -02200 (2025-12, $675k), 1S2E18DC  -11300 (2025-10, $550k), 1S2E11CB  -04600 (2025-05, $500k). Some are sales of several lots together.

**Next:** find why the four recent sales are not counted; show a dated note with an older, dearer sale; mark the partial records "price unknown, likely higher" and keep them out of the $100k filter.

3. **Building or land missing from the county account** (Cheap-B): flats.lot_best run 175 colour 0 joined to flats.lot_occupancy where disagreement is roll_vacant_footprint_stands, roll_improvements_only or roll_has_no_value: 156 live GREENs, 38 at $100k a home or less; suspects, to be read. Plus 9 with a building value, no year and a roof over 2,000 sq ft. Certain: 1N2E23CD  -01402 (shown $18,650, truly about $1.07M a home), 1S2E02CA  -06500, 1S2E15BA  -10100 and 1N2E22AC  -07100 (community land trust: house on another account), 1N1E24AD  -13000 (5-unit building on another account), 31E12AA04800.

**A way to list stale county values (12-30, Cheap-A w6):** lots where the city's land plus building value is more than 10% above the county total, usually after a rebuild or an added home. Examples: 11814 NE Brazee ($511,510), 3024 SE 136th ($438,000), 5819 NE Alberta ($512,480).

**LIVE 2026-12-31 UTC** (e6e9c5885, migration 0177; 37 production browser tests pass). The page adds up every county account on a lot, uses newer sales and shows the highest figure; a part figure shows "price unknown" with the reason; dearer sales over two years old are dated notes. Greens at $100k a home or less: 1,397 to 1,297 (78 dearer, 22 unknown); 85 of them carry an older, dearer sale as a note. Yellows 2,785 to 2,452. The database part of the cheapest-first list went from 4.1 s to about 1.7 s. Hand-off with all 100 lots: ../vicinitideals-worktrees/price-truth-636.handoff.md.

**Left:** refetch the county accounts monthly (steps P1 to P3 in docs/ops/flats-county-refresh.md); the clash with 632 is solved on origin/flats/price-truth-636-rel43 for Pack-43.
