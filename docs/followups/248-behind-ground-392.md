# 248. 392 fit-only reds where quadfit seats the court: where is the ground behind the building?

[Claude] [scan: YES -- possible wrong REDs, toward yellow/green]

Found 12-05 by lane court-shape-4a (../vicinitideals-worktrees/court-shape-4a.handoff.md). In run 142, 392 lots are RED
with the fit as their only failure while quadfit seats 4+ stalls (Portland 174, Gresham 143, Clackamas uninc 61).
quadfit draws one ~38 ft row starting ~46 ft behind the building; FLATS finds only ~15 ft of usable ground behind it
and needs ~40. 3,839 lots miss the court by under 10 ft. Lists on 137: /root/court_shape_4a_392.csv,
/root/court_shape_4a_near10.csv. Lane behind-ground-392 (12-05) is finding the cause per lot and fixing FLATS where
it is wrong.

**12-05 result (flats/behind-ground-392 6b89c0a61):** mostly right reds. Gresham (127) counted the sidewalk strip on
top of the widening: fixed, 44 R->Y, 0 G. Clackamas/OC/West Linn/Milwaukie (~65) widening right; Portland corner side
courts (~120) FLATS right; Troutdale (21) court depth; ~40 deeper yards not traced. Also fixed a rel17 crash (240ed00eb,
road-width-range flag kind). Spin-off: an L court failing fire access is never followed by the next court (lane
l-court-next). Close this item when the pack carries 6b89c0a61.
