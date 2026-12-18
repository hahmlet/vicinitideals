# 281. L-shaped parking court fed from a rear alley is never tried

[Claude] [scan: YES]

Found 2026-12-16 by lane red-leftovers (../vicinitideals-worktrees/red-leftovers.handoff.md). The screen tries a straight court behind the building, a stall row
along the rear alley (85c552bc) and L-courts fed from a street, but not an L-court fed from a rear alley. Known wrong REDs: Portland 1N1E16BB05300 (an L-shaped
lot) and 1N1E08CD17500.

First step, cheap: count Portland / Multnomah pocket / Gresham lots with a rear alley that are RED only on fit, where an L of 4 stalls with the code's aisle
would stand on the lot's free ground beside the building. Build only if the count is worth it (tens of lots or more).

- **BUILT 2026-12-16** 151672f2e (flats/rear-l-court, fast-forwarded into flats/rel21; ../vicinitideals-worktrees/rear-l-court.handoff.md). Opens 5 Portland lots, provisional
  until 137: GREEN 1N1E21DD04900, 1N1E06DC07200, 1N1E06DC11500, 1N1E06DC05800 (read first: ~45 ft back-out across the lot); YELLOW 1N1E08CD17500. 1N1E16BB05300 stays RED:
  10 ft maximum on its second street; a court slid ~22 ft past the building would open it, one lot, not built. Coordinator call behind the greens: the row may stand off the alley,
  or at an angle to it, when the ground straight behind is the lot's own (rel20's rectangle rule applied to the L).
- Not built, Someday (YELLOW at best): stall row on the alley BESIDE an end-on building, up to 16 Portland lots (list in the hand-off).
