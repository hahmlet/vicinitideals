# 345. Wrong REDs: a parking cap fails and other layouts are never tried

[Claude] [scan: YES -- ~105 wrong REDs to YELLOW, some may go GREEN] Status: open, lane cap-layouts-345 RUNNING off rel29.

Reading rel28's moves (12-23): of 181 lots that went RED, 144 are not proven RED and
should be YELLOW (list: `../vicinitideals-worktrees/rel28.wrong-red.txt`). rel28
ships with them: they were YELLOW, never GREEN, and rel28 takes false GREENs off the
site. Causes:
1. 36 lots, seven cities: `_other_fixes` tries no narrower stall layout when only a
   parking frontage cap fails, and drops one that reads YELLOW.
2. 14 lots, Oregon City 40 ft cap: a court set behind the building front is never tried.
3. 55 lots, Portland yard share (PCC 33.266.120.C.1.b), 4 of them ex-GREEN: a court
   behind or at the end of the building is never tried.
4. 4 lost GREENs: a curved street is read piece by piece for "behind the building line".
5. 3 lost GREENs: the slide-credit retry skips shifts of a few feet.
Read `1N1W12AD  -09600` first: opening the Portland search turns it GREEN.
Report: `../vicinitideals-worktrees/rel28.losses.read.md`.
