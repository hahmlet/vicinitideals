# 639. A shared drive on the lot line is counted as serving one home

Found 2026-12-30 by the reader of rel42 batch 7 part N. `served()` in `flats/ingest/side_lanes.py` counts our own lot only if the mapped drive runs well inside it, so a drive mapped on the shared line shows one home where the lot across the line shows two or more. A drive serving two homes is a street under the county rule we hold, and a street-facing wall then owes windows.

- 325 lots of any colour (`../vicinitideals-worktrees/rel42.reading/batch7.lane-count-N.tsv`).
- Wrong green: 1N225BA01300 (3800 NW Chemult Pl), hold requested for rel42. 22E09CB02800 has the same miscount and passes with two homes, but is held for other reasons (632, 576).
- Being done: count the live greens among the 325, fix `served()` on branch `flats/lane-count-639` (from flats/rel43), hand-off in `../vicinitideals-worktrees/lane-count-639.handoff.md`.
- Steph's ruling stands: a private drive serving one home is no street.

**Fixed 12-30** (2c116fcbc, one commit on rel43; hand-off ../vicinitideals-worktrees/lane-count-639.handoff.md). Our lot now counts where the lane is on our land, or within 2 ft of it, for 30 ft or more; 1,892 lots' rows change, 736 of them in the street answer. All 165 GREENs one more home would turn YELLOW were read twice: 135 stand, 30 held in rel42 (22 seen, 8 not settled). The count alone catches 6 of the 30, so keep the other 24 holds after the re-screen. One held lot is under $100k a home: 15310 NE Halsey St (about $67,900), where a street-level look at the curb would settle it.

**Left:** the count misses a neighbour's house that opens on the lane from its own ground (14 of the 165). Until it is built, read on the photo every lot newly GREEN beside a lane counted as one home's.
