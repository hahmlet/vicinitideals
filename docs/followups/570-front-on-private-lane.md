# 570. The front may be on the wrong line where a private lane serves the lot

**Tags:** [Claude] [scan: YES -- up to 1,845 lots]

Found 2026-12-28 by Way-Out. 1,845 live lots (1,707 RED, 120 YELLOW, 18 GREEN) have a whole front line facing another lot's land and are reached only by a private lane. That is an upper limit: where the lane runs beside the lot the front may be right. A wrong front means wrong yards: possible wrong GREENs and wrong REDs.

First: the 18 GREENs are being read one by one (12-28). Then: in s4_edges.py, where a private lane runs along or over one of the lot's own lines, make that line the front, not the line the lane crosses to get in. Read a sample of the REDs before sizing the gain. Known: 21E02DC06003 faces north (Teddy Ln), 22E01CC06604 faces west. List on 137: /root/rel36_wayout/fronts568.txt.
