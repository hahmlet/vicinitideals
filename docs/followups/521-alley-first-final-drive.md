# 521. Portland: the drive finally drawn is not tested again for the alley or the corner

**Tags:** [Claude] [scan: YES -- false GREEN, 6 so far]

**Status:** BUILT 12-24, branch flats/reader-finds-520, for rel32: an earlier hold is kept unless the final drawing passes that same rule. 10 lots held in rel31.

Portland asks for the alley first (33.266.120.txt#L33-L34, C.3; trn-10.40.txt#L78). The check passes another possible drive and the one then drawn is not checked. 1S2E16CC  -09700 is on Woodstock Blvd inside the barred corner stretch. Fix: run drive_spot_missed on the final drive. See ../vicinitideals-worktrees/rel31.N4.read.md and rel31.N1.read.md.
