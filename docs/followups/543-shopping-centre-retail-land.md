# 543. Shopping centres mapped only as retail land are not seen

**Tags:** [Claude] [Steph: is one supermarket's car park a shopping centre, asked 12-25] [scan: NO -- assign step]

**Status:** LIVE 12-27 UTC (run 162, rel34b 1f617c522): 166 GREEN to YELLOW, waiting on Steph (asked again 12-26 in five groups, ../vicinitideals-worktrees/rel34.shops.csv). Pick: small strip or single shop (85) and car business (45) stay GREEN; big store (12) and shared car park (17) YELLOW. On a yes: one line in flats/config/retail_land.yaml, `asked: {small_shop: clear, car_business: clear}`, then assign and ship. 115 more GREENs with a shop but no retail outline follow the same answer.

rel33 holds 13 GREENs that stand on a shopping centre's car park. The check does not read centres mapped only as retail land (landuse=retail). To do: count GREENs on such land, look at each, extend the check. Steph's open question decides single shops; until answered YELLOW.

**STEPH 2026-12-27 (start-here page):** car businesses: no, "due to environmental remediation risk" (held YELLOW); small shops: yes where "the value of the acquisition is in the land and not the husiness" (coordinator's test: county land value at least equal to building value). Building: flats/answers-1227.

**LIVE 12-27 (run 166).**
