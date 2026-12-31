# 639. A shared drive on the lot line is counted as serving one home

Found 2026-12-30 by the reader of rel42 batch 7 part N. `served()` in `flats/ingest/side_lanes.py` counts our own lot only if the mapped drive runs well inside it, so a drive mapped on the shared line shows one home where the lot across the line shows two or more. A drive serving two homes is a street under the county rule we hold, and a street-facing wall then owes windows.

- 325 lots of any colour (`../vicinitideals-worktrees/rel42.reading/batch7.lane-count-N.tsv`).
- Wrong green: 1N225BA01300 (3800 NW Chemult Pl), hold requested for rel42. 22E09CB02800 has the same miscount and passes with two homes, but is held for other reasons (632, 576).
- Being done: count the live greens among the 325, fix `served()` on branch `flats/lane-count-639` (from flats/rel43), hand-off in `../vicinitideals-worktrees/lane-count-639.handoff.md`.
- Steph's ruling stands: a private drive serving one home is no street.
