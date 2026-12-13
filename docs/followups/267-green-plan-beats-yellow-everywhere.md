# 267. 'Any passing plan wins' beyond the slope case

[Claude] [scan: YES -- toward green, few lots]

STATUS 12-13: BUILT flats/passing-plan-267 bed62ddfa. Yellow-door search ON (2 Y->G; 44 qualifying lots on run 144, rebuild from rel19 output). Red-door search built behind SEARCH_RED=False: 303-lot stratified sample of the 11,320 door-only REDs opened 0 (rate <=~1%), +7 s/lot (~22 CPU-h per full re-screen) -- left off. Hand-off ../vicinitideals-worktrees/passing-plan-267.handoff.md.

From 80 (a2), lane wv-tc-80 (2026-12-13). Steph's ruling 2026-11-03-green-plan-beats-yellow-preferred (a plan passing
every check wins; a yellow preferred plan never hides a fully passing one) is built only for the ground-slope yellow.
Example: 1S113BA07700 (Beaverton RMC) is YELLOW on run 144 only because a door is up to 2 in over the six-step limit;
other placements are not searched to clear a step yellow. Build: when the preferred plan is yellow on a placement-dependent
check (steps, stair room, ...), try the other placements and take any that passes everything. New feature + bound;
never a false GREEN (the winning plan must pass every check). Hand-off ../vicinitideals-worktrees/wv-tc-80.handoff.md.
