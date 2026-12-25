# 520. A second street whose line does not touch the first is not seen

**Tags:** [Claude] [scan: YES -- false GREEN, 1 so far]

**Status:** BUILT 12-24, branch flats/reader-finds-520, for rel32: missed streets read both ways (flats/config/missed_streets.jsonl, 12,428 lots), an unbuilt strip YELLOW with a flag (Steph 12-24). 11 lots held in run 156.

The drive opens onto 185th Ave (arterial) though the lot also fronts the 186th turning circle, where today's driveway is. Fix: count street lines that do not touch as two streets, then ACCESS-STREET-RANK-UNKNOWN where the class is unread. See ../vicinitideals-worktrees/rel31.N6.read.md.
