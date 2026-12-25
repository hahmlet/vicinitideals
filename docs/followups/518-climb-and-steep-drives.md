# 518. Drives, parking and the climb from the street are not all tested for steep ground

**Tags:** [Claude] [scan: YES -- false GREEN, about 145, most of them live]

**Status:** BUILT, in flats/rel32. Steph 12-24: a climb over 30 percent is RED with a flag; follow-up lane climb-ruling-518 RUNNING. Lots held in run 156.

Straight drives were tested on steep or cut ground; bent drives, courts and their lanes were not (over 15 percent, more than 2 sq ft: 55 GREENs). The climb from street to parking was tested only where a side lane is drawn (over 15 percent on average with 4 ft or more of rise, or a printed city cap: 60 GREENs from the lot line, 41 more from the pavement).

Question for Steph: a steep climb where the city prints no cap, green with a note or yellow? Pick: yellow.

Permanent fix: one test for every drawn piece; the climb starts at the pavement and may run on along the lane (gives back about 26). Lists: ../vicinitideals-worktrees/rel31.518.*.txt.

Steph 12-24: "over 30% is red with flag. I looked at Francis St and it looks fine" (21 percent). Coordinator reading: 15 to 30 percent is GREEN with a note; a cap the city prints still decides.
