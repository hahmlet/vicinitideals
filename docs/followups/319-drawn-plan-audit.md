# 319. Audit: does every check test the plan we draw?

[Claude] [scan: NO -- read-only audit; its fixes will need one]

## Why
313 found that driveway spacing proved a good spot existed on the frontage and never checked that the
drawn driveway used it. About 430 live GREENs are projected to fall for that one gap, and seven
sampling rounds (item 64) had put the false-GREEN rate at 1-3%, so sampling did not see it.

## What
1. List every check that can hold or fail a lot (flats/score/screen.py, flats/ingest/quadfit.py,
   flats/geom/*) and mark each: tests the drawn plan / proves only that some placement or spot
   exists / reads a lot fact that no drawing can change.
2. Independent recheck: from the stored drawings alone, re-measure every current GREEN (setbacks,
   building on lot, court and lane on lot and clear of the building, drive meets a street, doors
   and steps clear) without calling the screen's own checks.
Lane drawn-audit-319. Report ../vicinitideals-worktrees/drawn-audit-319.md.
