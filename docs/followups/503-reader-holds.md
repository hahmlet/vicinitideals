# 503. Lots a reader would not pass are held by a list

**Tags:** [Claude] [scan: NO]

**Status:** LIVE 12-24 (run 156, rel31 c3f60319): 573 lots held, nearly all for 514, 515 and 518; they leave the list when rel32 is scanned.

flats/config/reader_holds.yaml names each lot, its item and why; assign.py turns a listed GREEN YELLOW (READER_HOLD). Cuts out a re-scan when a reader finds a wrong GREEN late. Lots: 398, 504, 505, 506, 507, 336, 331.
