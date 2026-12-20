# 296. The reach scope leaked on rel21b (15 of 5,210 control lots moved answer)

[Claude] [scan: NO]

What happened (2026-12-19 00:56Z): rel21b's scoped scan (25,405 lots; scope by
`flats/ingest/reach.py`, base efc1bbf73, new 24c32ae7, declared 39,716) failed
its reach check: 15 of 5,210 control lots changed their answer (1 Y>G
1S1E12BA-16400, 6 Y>R where an entrance-side closer-look became a drawn
side-door plan that is red, 4 R>Y stair room, 4 reason only), plus 2,284 rows
changed only `foundation_cap`. Files: /root/rel21b_reach/control_moves.json and
scope.json on 137. The coordinator overrode (every green was in scope by the
green guard, so no false GREEN could ride along) and made the next scan a full
awake scan (rel22), which resets the leak.

The leak rate is about 0.3% of unscoped lots, the same order as rel20b's
control (1 R>Y + 14 red reason-only of ~5k).

To do:
- Find why the declared scope missed these lots: which rel21 parts (placement
  search / side-door drawing, stair room door by door, lost-green-fix strip)
  reach lots outside their declaration, and whether the declaration or the
  tool's code-unit tracing should have caught them.
- Fix the declarations or the tool so a control miss is rare, or decide a
  tolerance rule (e.g. red-only and reason-only control moves pass; any move
  touching green fails).
- Do this before the next scoped scan after rel22.

Status 12-19: BUILT on flats/reach-leak-296 50ee4b0ec (off rel22 cca631471; gate passed). Cause: the declaration merge script stripped spaces/dashes from Multnomah TLIDs; reach scope dropped 23,937 of 39,716 declared lots without a word. All 15 movers were declared-but-dropped. Fix: any-spelling match, unmatched lot = error. Hand-off: ../vicinitideals-worktrees/reach-leak-296.handoff.md. Merge into rel22 before release.
