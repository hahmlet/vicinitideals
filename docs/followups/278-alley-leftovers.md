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
