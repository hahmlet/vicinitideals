# 279. Plans the screen never tries (wrong-RED round 2)

[Claude] [scan: YES]

Source: ../vicinitideals-worktrees/wrong-red-2.report.md (2026-12-16; 60 comparable REDs: 5 wrong; 40 near misses: 13 wrong). Estimates over the 14,176
REDs that fail only on placement checks, from 297 of 674 planned lots, so rough.

| Cause | to GREEN | to YELLOW |
|---|---|---|
| 1. Corner building whose parking opens off the side street never tried in another spot (flatter.py `_lane_in_from_street`, passing_plan.py SEARCH_RED) | ~170 (60-350) | ~190 |
| 2. Building never tried turned the other way once a later check fails (rectangle.py `Fitter.fit`) | ~5-20 | ~1,200 |
| 3. Corner lot never entered from the front street where the code allows either | 0 proven | ~220 |

The report lists GREENs its scratch patch produced that must NOT be GREEN (busier street, parking setback, drive not drawn): must-not-be-GREEN tests.
Lane flats/placement-search, hand-off ../vicinitideals-worktrees/placement-search.handoff.md. Rides a splice after the rel20 full run.
