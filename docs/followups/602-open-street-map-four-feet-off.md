# 602. Our OpenStreetMap roads sit about 4 ft off

**Tags:** [Claude] [scan: YES -- possible wrong GREENs, 402 touched, 60 tried, 2 held]

Found 2026-12-29 (Pack-34) comparing the November county copy with ours.

The OpenStreetMap roads in use sit 3.6 ft east and 2.1 ft south of the right place. 398 (12-23) fixed the setting, but the layer was never fetched again, so every release since has used the old file. The county's own streets did not move; the first explanation given (a redrawn county map) was wrong.

- 402 live GREENs are touched. 60 tried on the corrected file: 1S201BC08400 (road line 1 to 1.7 ft nearer) and 1S123DD10400 fell, both held in rel39. The other 342 are running.
- 1S123DD10400 falls because a sample point lands at the joint of two road pieces and reads neither. Mend in rel40: take the class when both pieces agree, else the stricter.
- rel40 screens with the corrected file, after an independent check of its position. The hold text on both lots is corrected in rel40.
- YELLOW and RED lots it may help: the January full scan.
