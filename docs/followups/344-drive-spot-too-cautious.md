# 344. The driveway-spot check is too cautious in three ways

[Claude] [scan: YES -- toward green, ~80 G beyond 318] Status: open, lane drive-spot-344 RUNNING on top of 318.

Reading of the 503 GREENs rel27 lost: 32 right, 270 over-cautious, 201 can't tell;
499 of them held by the driveway-spot check. 318 wins 172 back. Beyond it:
1. A street end read fully clear is taken as a miss: 46 GREEN, same plans as rel25.
2. The spot check reads a street as unread though the spacing check read its class: 31.
   Must respect 2026-10-09-quiet-street-both-agree.
3. Codes that measure to the drive's centre are asked at its edge: 3 (Gresham, Clackamas).
**Waits on Steph (C18):** doors more than 20 ft past the nearest street line, looking
at the busier street over an open yard, as "facing the street": about 15 GREEN.
Another 148 have room by geometry, no plan passed.
Report: `../vicinitideals-worktrees/rel27.losses.read.md`.
