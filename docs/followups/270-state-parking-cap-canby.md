# 270. Does any state parking cap reach Canby (and other places charged 2 stalls a home)?

[Claude] [scan: YES -- toward green if a cap applies]

Raised 2026-12-13 by the Canby design-points scoring (../vicinitideals-worktrees/canby-design-points.md, Duet Support session).
canby.yaml encodes parking_min_per_unit = 2 (CMC 16.10.050(A), largest printed rate) = 8 stalls for the pod, so Canby lots
that cannot seat 8 carry a parking miss. Steph's 2026-09-18 ruling ('4 is enough to sell') sets the colour floor where the
law lets 4 stand; it does not override a city minimum. Question: does any state law cap a quadplex's parking in Canby
(a medium city outside Metro): ORS 197A.420/OAR 660-046 middle-housing parking limits (note the 2027-01-01 cut-over, item
249, and the Medium City threshold change), or climate-friendly parking reform OAR 660-012-0400..-0450 (Canby in the
Portland metropolitan-area rules?) -- _state.yaml notes CFEC as NOT ENCODED. Do: read both, decide per place which places
charging more than 1 stall a home are capped, encode the cap where it binds (never a false GREEN; cite), and size the
lots that move. Also list every other place charging > 1 stall a home.

