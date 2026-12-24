# 503. Lots a reader would not pass are held by a list

**Tags:** [Claude] [scan: NO]

**Status:** 12-24 BUILT 6d6c65753, in flats/rel30; ships with rel29b (14 lots). Closes when it is live; each lot leaves the list when its own item is fixed.

flats/config/reader_holds.yaml names each lot, its item and why; assign.py turns a listed GREEN YELLOW (READER_HOLD). Cuts out a re-scan when a reader finds a wrong GREEN late. Lots: 398, 504, 505, 506, 507, 336, 331.
