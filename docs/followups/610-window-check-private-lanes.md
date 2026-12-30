# 610. The window check misses private roads that only OpenStreetMap shows

**Tags:** [Claude] [scan: NO -- assign step]

Found 2026-12-30, false-green round 10 (../vicinitideals-worktrees/fg10-rate-wc.md: 48 right, 1 wrong, 1 can't tell of 50). At 15765 SE Ruby Dr (21E11DA03600) a paved private road for five homes runs along one side; the county counts it as a street, so that end wall owes windows. The check reads Metro's streets only.

Reach: 33 unincorporated Clackamas GREENs; at most 33 in unincorporated Washington, 17 Hillsboro, 8 Beaverton, 113 Portland. Held in rel40: that lot, 2S109BB02000, and 10 Clackamas lots beside lanes for three or more homes. A drive to one house: treated as no street unless the place says so (coordinator's pick; up to 103 Washington lots to list for Steph).

**Built 2026-12-30** (hand-off `../vicinitideals-worktrees/window-lanes-610.handoff.md`). 133 run-173 GREENs go YELLOW: Clackamas County 45, Washington County 39, Portland 35, Beaverton 12, Hillsboro 1, Wilsonville 1; 13 at $100k a home or less. Owed: Portland's parking rule should read these lanes itself (5 lots held by name).
**Steph 2026-12-30:** "Private drive serving one home isn't a street." 166 GREENs stay; `from_lots: 2` stands. Kept as the exception (coordinator): unincorporated Clackamas `one_lot: other_land`, whose road definition says "one or more lots" (5 lots YELLOW). Owed: the ruling in rulings.yaml, on the rel42 branch if it takes another commit, else rel43.
