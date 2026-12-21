# 313. False GREENs: the drawn drive is not checked against the read stretch (rel24)

[Claude] [scan: YES -- 26 G>Y, blocks release]

## What
The rel24 move read (../vicinitideals-worktrees/rel24.read.md, Finding 1) found 26 false
GREENs from leads-297 (part-frontage driveway spacing). `partial_reading` in
flats/geom/driveway_spacing.py proves a clear stretch of 30 ft or more exists on a frontage,
but nothing checks that the plan's drawn lane or court opening meets the frontage on that
stretch; on these lots it meets it where spacing is still unread (should be YELLOW).
None of the 26 is live (rel24 is not released); rel25 and rel26 carry the bug.

## Fix
Lane fg-drive-spot-313 (branch flats/fg-drive-spot-313 off flats/rel26): spot-check the
drawn opening's full width on the read stretch; mirrored plan, else hold YELLOW. Also check
drive-spacing-unread and the street's-end readings for the same gap. Target: ride rel26.

## Also from the read
1N128CD08400 Y>R is the pool flap (FU 310); YELLOW is the right answer.
