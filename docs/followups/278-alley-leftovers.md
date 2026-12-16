# 278. Alley leftovers from the rel19 alley fix

[Claude] [scan: YES]

From flats/alley-aisle-whole 5a6cd0709 (hand-off ../vicinitideals-worktrees/alley-aisle-whole.handoff.md), 2026-12-16. The fix: a rear alley is the parking
aisle only for a court that backs onto it (false-GREEN round 7, fg7-rate.md W1).

1. **Other plan not tried (toward green).** 22 alley lots fit but fail a later check (steps, grade, front setback) and the screen does not go back for its
   other plan. About 8 might pass another way; 1N1E24BA19000 was GREEN before. Probe scripts in /root/r19alley/probe on 137 (unfinished).
2. **Paving not counted (possible false GREEN, look first).** 163 GREENs back out over more than 20 ft of their own ground behind the court. That paving is not
   in the paved-area / landscaping / coverage sums. Check which of their zones limit paving or require landscaping, and whether any lot then fails.
3. **Stacked allowances (waits on Steph, asked 12-16):** the 6 in fit allowance and the half-foot steps allowance used on the same ground (8-10 in in all):
   green or yellow? Held at half a foot shared: 1S110AA03700 YELLOW; 1S2E06AD04200 and 1S212AA03800 RED as live.
   Register: 2026-12-15-steps-and-fit-share-the-half-foot (coordinator call).
4. Not re-screened by that run, covered by the rel20 full run: 518 fitting alley lots and ~10,900 that never fitted.

## Status 2026-12-16

- Item 1 mostly done: flats/alley-aisle-whole 85c552bc adds a stall row along the rear alley and tries further plans (R>G 79, R>Y 180 vs the first fix; all 79
  GREENs read right, rel19-fix-move-reader.md "Third read"). Rides rel19.
- Item 2 done: all 163 right, no lot fails even fully paved (../vicinitideals-worktrees/alley-paving.md).
- Left, from the third read:
  - 1S1E29BB12300 (Portland RM2): RED, should be YELLOW as it was on run 144. Building endwise, court behind with ~36 ft of back-out; the alley test rejects it.
    1S1E29BB12200 next door may share the fault.
  - 1N1E24BB00100 and 1S2E18AC11400: GREEN on run 144, RED on room for steps, though the 39 ft townhouse row leaves 1.4 and 0.9 ft. Why did the townhouse try not
    rescue them? (1S2E08CC08500 is an exact tie.)
  - Unexamined: 1N1E16BB05300 (L-shaped), 1N1E08CD17500, and 20 of the 158 still RED on room for steps.
  - 1N1E07DC12100, 1N1E24BC16000, 1S2E16CB07100 draw stalls 3-9 sq ft past the lot line: YELLOW is right; never GREEN on those drawings.
