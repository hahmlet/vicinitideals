# 511. Lots page after a release: the Works as filter times out and says no lots match

**Tags:** [Claude] [scan: NO]

**Status:** NEW 12-24, lane running on flats/lots-page-511.

1. The loader refreshes the two lookup tables' statistics itself. 2. A timed-out list says so, never 'No lots match'. 3. The foundation live test's wording. 4. Pruning also clears the dropped runs' rows from the Works as lookup table (about 30 runs, 3 GB).
