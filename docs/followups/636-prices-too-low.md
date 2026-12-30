# 636. Prices shown too low: half-empty county records and older, dearer sales

**Tags:** [Claude] [scan: NO]

From Cheap-A, 2026-12-30 (../vicinitideals-worktrees/cheap-greens-633/w1-A.read.csv). Follows 620.

1. **Partial county record** (house on the ground, no building size or year on the roll, so the price is land or less): 16 greens. rlis_taxlots PROP_CODE=101, BLDGSQFT=0, YEARBUILT=0: 21E01CC03601, 31E12AA04800, 12E29DB11600, 12E31AA08900, 12E31DB00800, 12E32AD02601, 21E13BB02700, 22E19BB00900, 21E01DC00500, 1S111AB01401, 21E02DB02700, 21E01DB01401, 11E25DC05000, 21E02AD05000, 12E29CA02700, one in Portland.
2. **Last sale far above the price shown:** 20 lots (over $400k and over 1.3 times the county value). 620 counts a sale only within two years. 2465 SW Scenic shows $7,755 a home and sold in 2023 for $705,000. Newer ones may be missing from 620 altogether: 1S2E20AD  -09900 (2026-03, $520k), 1S2E10BB  -02200 (2025-12, $675k), 1S2E18DC  -11300 (2025-10, $550k), 1S2E11CB  -04600 (2025-05, $500k). Some are sales of several lots together.

**Next:** find why the four recent sales are not counted; show a dated note with an older, dearer sale; mark the partial records "price unknown, likely higher" and keep them out of the $100k filter.
