# 521. Portland: the drive finally drawn is not tested again for the alley or the corner

**Tags:** [Claude] [scan: YES -- false GREEN, 6 so far]

**Status:** 12-24 cause found: sight_driveway_checked screens the lot again and wipes an earlier hold; 10 lots held in rel31; lane reader-finds-520 RUNNING.

Portland asks for the alley first (33.266.120.txt#L33-L34, C.3; trn-10.40.txt#L78). The check passes another possible drive and the one then drawn is not checked. 1S2E16CC  -09700 is on Woodstock Blvd inside the barred corner stretch. Fix: run drive_spot_missed on the final drive. See ../vicinitideals-worktrees/rel31.N4.read.md and rel31.N1.read.md.
