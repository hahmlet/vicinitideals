# 626. Small page leftovers from the 12-30 releases

**Tags:** [Claude] [scan: NO]

From the release runner, 2026-12-30 (../vicinitideals-worktrees/rel40b-release.result.md, price-floor-620-release.result.md). No colour depends on any of these.

1. **A test that never tests.** price-floor-620's browser test looks for its lots on page one of the list only; none are there, so it skips. Look each lot up directly.
2. **Price-per-home filter sorted by price takes 4.8 s** on production; the lots-page test fails at 5.0 s. Make it faster before the next load adds rows.
3. **Reason wording.** 1N1E08DD -09400 (3515 N Lombard) shows the general "car business or dry cleaner" sentence; the stored words "what was once a gas station" are not shown.

**12-31:** 1 and 2 are done with 636. Only 3 is left.
