# 302. False GREEN in rel23: the passing search escapes the six-step check via a private road

Found 12-20 by Reader-23 (../vicinitideals-worktrees/rel23.read.md). 32E04DC01100 (Oregon City R-3.5) RED in rel22 (door needs > 6 steps) -> GREEN in rel23: passing_plan moves the building north and runs its drive onto Ira Ln, a private drive on other land, made possible by tails-294 (private road read as local street; coordinator call C6, open with Steph). The second reading (without Ira Ln) is never checked against the six-step cap inside the passing search.

Status: 12-20 Fixer-302 building flats/fg-private-road-302 off flats/rel24; hunt other checks the passing search escapes. rel23 NOT released; release waits for this fix, scanned after rel24 (rel24 contains rel23).
