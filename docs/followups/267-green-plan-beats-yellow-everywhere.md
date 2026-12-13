# 267. 'Any passing plan wins' beyond the slope case

[Claude] [scan: YES -- toward green, few lots]

From 80 (a2), lane wv-tc-80 (2026-12-13). Steph's ruling 2026-11-03-green-plan-beats-yellow-preferred (a plan passing
every check wins; a yellow preferred plan never hides a fully passing one) is built only for the ground-slope yellow.
Example: 1S113BA07700 (Beaverton RMC) is YELLOW on run 144 only because a door is up to 2 in over the six-step limit;
other placements are not searched to clear a step yellow. Build: when the preferred plan is yellow on a placement-dependent
check (steps, stair room, ...), try the other placements and take any that passes everything. New feature + bound;
never a false GREEN (the winning plan must pass every check). Hand-off ../vicinitideals-worktrees/wv-tc-80.handoff.md.
