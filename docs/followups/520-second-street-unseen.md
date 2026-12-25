# 520. A second street whose line does not touch the first is not seen

**Tags:** [Claude] [scan: YES -- false GREEN, 1 so far]

**Status:** BUILT, in flats/rel32. Asked Steph again 12-24: unbuilt strips take about 155 GREENs, not 4; pick GREEN with a note where the city's street map plans no street there.

The drive opens onto 185th Ave (arterial) though the lot also fronts the 186th turning circle, where today's driveway is. Fix: count street lines that do not touch as two streets, then ACCESS-STREET-RANK-UNKNOWN where the class is unread. See ../vicinitideals-worktrees/rel31.N6.read.md.
