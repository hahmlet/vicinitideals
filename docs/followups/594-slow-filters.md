# 594. Slow Lots filters, and the first city check page after a restart

**Tags:** [Claude] [scan: NO]

Found 2026-12-28 releasing rel38. The Lots page's "State waiver" filter takes about 12 s with its data in memory and 26 to 38 s without; once the page gave up with no list. "Windows" takes 10 to 18 s. It reads the whole 7 GB results table to find 40 lots. The browser test failed 3 of 4 runs in rel38 because of it. The vacuum and index rebuild did not help.

The first city check page opened after a restart (Gresham) took 52 s; the next ones 0.2 to 4 s. 581 repaired only the overview page.

**Fix:** a small lookup table of flags like the one behind "Works as", written by the load and pruned with its run; warm the city pages as 581 does the overview. The browser test must fail when a filter is slow, not pass on a warm retry.

**Also:** the server's nightly backup ran 21:00 to 23:14 UTC and slowed everything: keep loads and timings out of it.
