# 580. The Lots page's best-colour table is never cleaned

**Tags:** [Claude] [scan: NO]

Found 2026-12-28 by the speed audit (574). The release prune drops old runs from the results but not from the table behind the Lots page's best colours: 25 runs where 3 are needed, about 4 GB, on a production disk with about 13 GB free. To do: check the size first, make the normal prune step cover it (and vacuum), with a test; the clean-up of the old rows runs through that same step or a one-shot script, never by hand. Details: ../vicinitideals-worktrees/speed-audit/rest.md.
