# 387. Corner lots: a side-street driveway's distance to the lot line beside it is not measured when that line is the rear

Tags: [Claude] [scan: YES -- false GREEN, 2 of 16 new Oregon City GREENs; live lots, Gladstone and West Linn not counted]

Found 12-23 by the rel29 read (vicinitideals-worktrees/rel29.G7.read.md). Oregon City asks 5 ft (16.12.035.txt#L20 note 2).
31E12AD02400 has 2.5 ft, 22E32CB01200 has 0.2 ft. flats/config/driveway_lot_line.yaml measures side lines only, so on a corner lot with
a side-street drive the line beside it counts as "rear" and is skipped. Fix: also measure a rear line that meets the drive's street;
look for another spot first; a miss is YELLOW. Gladstone and West Linn share the setting.

Same lane: Estacada C-1, a parking lot of more than four stalls needs its curb 4.5 ft back from the street (16.76.010.txt#L22), not encoded:
34E20AC01400 (1.1 ft) and 34E20AD00301 (0.2 ft).
