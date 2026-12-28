# 569. The screen would crash on two-row parking with a bent drive

**Tags:** [Claude] [scan: NO unless a lot failed on it]

Found 2026-12-28 by Homes-Per-Lot while building 561 slice 2. `ways()` in flats/fit/drive_bend.py reads `court.end_fed`, which TwoRowCourt lacks. A crash shows as a failed lot in the scan's own check; none has been seen. Fix with a test, cautious answer if unsure.
