# 276. (was 272, a number the OM batch board also took) Placement leftovers from the rel19 move read

[Claude] [scan: YES -- toward yellow/green, few lots]

From the rel19 move read (../vicinitideals-worktrees/rel19-move-reader.md) and lane rel19-fix (../vicinitideals-worktrees/rel19-fix.handoff.md), 2026-12-14:
- Molalla 52E08A05300 and 52E08A05600: wrong RED. The plan has no lane in from the street; such plans are only slid toward the street, never re-placed, and no slide gets
  within the 20 ft entrance line (building placed 170 ft back on a lot with 290 ft frontage). Needs a wider placement search for lane-less plans.
- Wilsonville 31W15DB00100: building flipped so parking takes > half the frontage; rel19-fix found its only fail is the parking frontage share, probably moved by the
  rulings-1209 lane (street-side yard). Read whether the RED is right.
- Someday: 11 named Beaverton lots stay RED (not YELLOW) because rel19-fix kept STRIP_HELD_REACH at 3 (reach 6 cost ~20% run time).

