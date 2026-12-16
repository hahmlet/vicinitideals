# 281. L-shaped parking court fed from a rear alley is never tried

[Claude] [scan: YES]

Found 2026-12-16 by lane red-leftovers (../vicinitideals-worktrees/red-leftovers.handoff.md). The screen tries a straight court behind the building, a stall row
along the rear alley (85c552bc) and L-courts fed from a street, but not an L-court fed from a rear alley. Known wrong REDs: Portland 1N1E16BB05300 (an L-shaped
lot) and 1N1E08CD17500.

First step, cheap: count Portland / Multnomah pocket / Gresham lots with a rear alley that are RED only on fit, where an L of 4 stalls with the code's aisle
would stand on the lot's free ground beside the building. Build only if the count is worth it (tens of lots or more).
