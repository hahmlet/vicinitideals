# 574. How much would Rust help? Speed audit

**Tags:** [Claude] [scan: NO]

Steph 2026-12-28: "do an audit on the how helpful rust might be... target slow areas and seek out rust solutions for them. Don't change anything. Also keep any eye out for solutions to slow stuff that may not be in rust". Two read-only agents: the lot scan, and everything else from finished code to live. Results: ../vicinitideals-worktrees/speed-audit/scan.md and rest.md, then one ranked list to Steph. Nothing is built without Steph's go. Earlier work: 289.

**DONE 2026-12-28.** Full write-ups: ../vicinitideals-worktrees/speed-audit/scan.md and rest.md. Nothing in the project was changed.

Offered to Steph, in this order:
1. No Rust, low risk: load production once with an automatic undo (12 min a release); make workers give memory back and share maps (rel37 kept 10.1 of 24 workers busy); remember `_first_seen` and `largest_square` per lot (3 to 4 of 49 hours); shapely 2.2.0 (0 to 5 hours, needs a proof run); then write only changed lots, bundle beside the comparisons, browser tests three at a time.
2. Rust, small: ready-made polars and orjson in splice and bundle (3 to 5 min a release).
3. Rust, ours: the car search in fit/turning.py `_search` (about 4 of 49 hours, could be 1 to 8; 3 to 5 days). Decide after profiling the lots over 300 s (24% of the time, not measured; the command is in scan.md; run it when 137 is free).

Not worth it: a rewrite in Rust (months, every ruling restated), a Rust geometry library in place of GEOS (edge answers could change), Rust YAML readers (misread 10 to 34 of 128 rule files), tools that skip unchanged tests (blind to rule files).

**STEPH 2026-12-28:** "Do the 4 non rust fixes": one production load with an automatic undo, less memory per worker, the two remembered calculations, shapely 2.2.0. Two agents building, for rel39; each must give exactly today's answers (1,000-lot trial, every column). The ready-made Rust tools (polars, orjson) and the Rust car search are not approved yet.

**12-28, single load BUILT** (flats/load-once-574 fe26cbb7f, on rel38; not merged): same tables as the two loads on a private copy with the real rel36b and rel37 bundles; 13 failed checks, 2 kills and 1 disconnect each undone completely; 485 s against 1,175 s there, production estimate 17 to 22 min against 39.5. Merge before the commit rel39 assigns on (rehold.sh refuses scripts/ changes later). Gate must confirm six help-text test failures are only the borrowed environment. Release runner: give the new command in its brief (hand-off ../vicinitideals-worktrees/load-once-574.handoff.md). Built, awaiting real-lot trials: speed-memory-574 f2b222f9d, speed-repeats-574 cb009d52b, shapely-22-574 c729aacc7.

**Long lots profiled 2026-12-30** (4 lots, ../vicinitideals-worktrees/speed-574-scan.handoff.md): 63% of the time is the car driving in and turning; 85% is the second search at a lower floor level, which repeats that car work. Even an instant car search in Rust would make these lots 2.7 times faster at most (1.3 to 5.5 by lot). Coordinator: first reuse the first search's car answers at the lower floor (flats/speed-lower-floor-574), then put the Rust question to Steph with what is left to gain.
