# 288. rel20 lost greens: planted strip, L court, steps not slid (2026-12-17)

**Status:** lane lost-green-fix BUILDING (Fable agent), branch `flats/lost-green-fix` off rel21 151672f2e; hand-off
`../vicinitideals-worktrees/lost-green-fix.handoff.md`.

**Found by** the rel20 lost-green read (`../vicinitideals-worktrees/rel20-lost-green.read.md`): of 111 lost greens, 62 right,
32 wrong, 17 unsure. No false GREEN. Faults:
- F1 (24 lots): G>Y on a planted-strip miss <= 0.5 ft (some "short by 0.0 ft"); rulings tight-fit-green and steps-inch say green+flag.
- F2 (7 lots): G>R on the strip though other positions keep it; `strip_drive_checked` never moves the plan.
- F3 (29 lots, 2 green): L court lost; rectangle returns at another angle with negative slack so the L pass never runs.
- U1: steps on the driveway never slid sideways (12 G>R + ~37 Y>R).
Coordinator call (not Steph's): any legal position on the lot counts, so sliding to keep the strip or steps is legitimate.

**Plan:** rel20 ships if its gained greens read clean (wrong losses are fixed forward); this lane gets a scoped scan of its lots
after rel21's scan, then rides the next release.
