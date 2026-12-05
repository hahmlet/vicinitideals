# 246. Owed after rel16 (run 142, live 2026-12-05)

[Claude] [scan: YES]

- **Full re-screen owed.** The rel16 splice used `--remeasure-red` (flats/ingest/splice.py, 0dcd07174/0b5f4e062): about
  79,000 RED or institutional lots outside the bound scope carry new s4 widths and depths with their old RED answers. The
  bound covered 162,557 of 447,022 lots. Run the full re-screen once the home pool (65) and 244(a) are in, so it is
  fast.
- **Foundation stage for run 142.** 157 gained greens have no foundation record (142 were on slab before). Carry the
  old soil class forward as described in ../vicinitideals-worktrees/stair-churn-rel16.handoff.md, then run the
  foundation step on new drawings. Do it after the pool proof releases heavy.lock.
- **rel17** is being packed (rounds 1-4): ../vicinitideals-worktrees/rel17.handoff.md.
- **Move-read fix-forwards** are on rel17: clack-assumed-yellow, mult-fixfwd, stair-churn (Steph's 12-04 pile ruling),
  tigard-porch-layout. Verdicts are in ../vicinitideals-worktrees/rel16-read-*.md.
