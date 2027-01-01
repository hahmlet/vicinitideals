# 672. The turning ground at the end of a side drive is not measured to the lot line

[Claude] [scan: maybe]

Found 2027-01-01 by the reader of release 46's 665 lots, checking the rule line by line. Plans that park "along" the drive are
held to the drive's distance from the lot line: Clackamas County 2 ft (ruling 2026-12-23-clackamas-drive-2ft-whole-drive),
Oregon City 5 ft (16.12.035 note 2). Only the drawn lane is measured. The turning ground at its far end runs to the back line.

Held in rel46: 4043 SE Boardman (0.7 ft), 15047 SE Brightwood (0.1), 5420 SE Oetkin (0.0), 4664 SE Brae (0.5), 989 Netzel (1.1),
18640 Allegheny (0.3, side).

1. Read in both codes whether the turning ground is part of the driveway, or is parking or paving with its own distance.
2. If it is: measure it over live GREENs and rel46 in those two places, then any other place with a printed drive-to-line distance.
3. Fix: measure it with the lane; slide the plan forward first (Oetkin and Brae have 4 to 6 ft free), YELLOW only if nothing fits.
