# 301. Feature push before the 2027-01-11 freeze (toward GREEN)

Steph 12-20: ship a major chunk of toward-GREEN features before the freeze that precedes the core clean-up (300). Sizing: ../vicinitideals-worktrees/sizer-greens.md (ceilings from /root/assign_rel22; scripts /root/sz300 on 137). Common lane rules: ../vicinitideals-worktrees/feature-push-common.md. All lanes branch off flats/rel23 e30ba8639.

Lanes started 12-20:
- drive-spacing-unread -- ACCESS-DRIVEWAY-SPACING-UNREAD sole hold 449 Y (+~106); load missing street class, measure Gresham arterial rule.
- pdx-corner-reads -- 247(e) Portland MEASURE-FRONT-MAX-STREET 79 + MEASURE-DRIVE-SETBACK-STREET 111 + both 33.
- doors-court-end -- ENTRANCE-DRAWN 202, then ACCESS-COURT-END 117 (corner lots).
- holds-batch-6 -- PARKING-STRIP-UNCONFIRMED 86 (Beaverton/Portland), MEASURE-LOT-WIDTH-LINE 70, MEASURE-PDX-PLAN-PARKING 94.
Ceiling sum ~1,400 Y>G (~+20% on 6,801 greens); real pass rate from each lane's trial.

Not started: court out of front yard (154, high false-GREEN risk; only if a reader is free); 279 cause 3 (~220 R>Y, 0 G proven); compact courts 7/92 (needs Steph's go; lots asleep until the sweep).
Sizer side notes: 282 is already built (in rel22; 0 G, 15 R>Y); 247(e) soil-class hold now 0 (closed); DRIVE_STRIP sole-red 29 lots (WashCo) look like 288's strip tolerance -- check against rel22-read-fixes/288 before building; six-step cap sole-red 270 (needs a ruling to move); side-door sole-yellow 7,977 (ruled never GREEN).
