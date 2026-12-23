# 329. A new hold that drops a GREEN plan should keep that plan and show YELLOW

[Claude] [scan: YES -- RED to YELLOW, a handful] Status: open, lane RUNNING off flats/rel28.

**What:** when a check late in the chain (the second-reading check 302b, the
steps check, the driveway's gap to a side line 319b) holds the plan a lot was
GREEN on, the screen falls back to another plan and reports that plan's miss.
Where the other plan is worse the lot goes RED for a reason its first plan never
had. A held plan is "not proven", so the fair answer is YELLOW on the plan held.

**Where:** `flats/ingest/quadfit.py` (the end of the chain), `each_reading.py`,
`passing_plan.py`, `wall_openings.py:stood_elsewhere`.

**Lots (Reader-27-Gains, 12-22):** 1N2E19BB -03200, 32E06BC02811, and one each in
1S1E12DD, 1S1E02DD, 1N2E25AD. Worse-plan swaps seen on earlier runs: 32E07CC00100,
21E12BC06800, 12E35AA07600, 1N127BA01600.
Full read: `../vicinitideals-worktrees/rel27.gains.read.md` (finding 5).

**Must not change:** no lot may turn GREEN by this; a plan measured to miss a
settled rule stays RED.
