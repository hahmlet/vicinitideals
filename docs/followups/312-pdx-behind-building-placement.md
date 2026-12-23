# 312. Portland plan districts: try a plan with parking behind the building (94 lots)

[Claude] [scan: YES -- toward green, 94 YELLOW lots]

## What
MEASURE-PDX-PLAN-PARKING holds 94 lots YELLOW (East Corridor 79, Gateway 15): the drawn
court, lane or drive stands between the building and a street (PCC 33.521.290.C.1,
33.526.340.C), but each lot has a second street, an alley or a private road. Opening them
needs a placement search: the court behind the building's far face from every street,
reached by the alley or by C.3.b's straight driveway (33.521.txt#L332-L336, not more than
20 ft or 120 percent longer than the straight line), plus the C.1.a-b exceptions for through
lots, three frontages or full blocks (needs street class per frontage).

## How
Its own lane, using the passing-plan search (flats/ingest/passing_plan.py) with the
plan-district parts as the pass test. Write-up in
../vicinitideals-worktrees/holds-batch-6.handoff.md section (c). Feature push (301) candidate
if it fits before the 2027-01-11 freeze.

## Built 12-22 (28c06b1c9, in flats/rel28)
13 East Corridor corners go GREEN, 81 stay YELLOW, none RED. Hand-off ../vicinitideals-worktrees/pdx-behind-312.handoff.md.
- Steph (via Duet 12-22): nine lots front only on the light-rail street; does parking seen straight down the driveway
  count as "behind the building"? Kept YELLOW until answered.
- Coordinator call: 14 Gateway corner lots with no alley cannot pass on any layout; left YELLOW (YELLOW to RED only,
  Someday).
