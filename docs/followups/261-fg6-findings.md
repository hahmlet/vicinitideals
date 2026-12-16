# 261. False-GREEN round 6 (run 144, 12-12): fix the new kinds it found

[Claude] [scan: YES -- false GREENs, toward yellow/red]

Round 6 (item 64) on live run 144, seeds 68/69: Multnomah 50/0/0 (../vicinitideals-worktrees/fg6-rate-A.md),
Wash+Clack 46 right / 2 wrong / 2 can't tell (fg6-rate-B.md). POOLED 96/2/2 = 2% wrong (round 5: 3%).

Wrong / doubtful lots:
- 1S201CD07900 WashCo R-5 (NEW): drive squeezes past the building corner, 15.9 ft gap < 12 ft drive + 5 ft CDC
  407-6.4 planted strip (Steph 12-05: strip drawn in). The strip is only checked when a plan fails on its first try;
  first-try greens never measure it. Reaches WashCo uninc, Hillsboro, Tualatin, Gladstone.
- 1S109DA04101 Beaverton MR: 12 in parapet on flat roofs -- rel19 fixes (coordinator call 2026-12-09-beaverton-parapet-yellow).
- 21E24DD00207 West Linn R-7 (can't tell): only access a private street already serving ~6 homes; 48.030.D public
  street for 5+ single-family -- does it reach an existing lot on an existing private street? A reading.
- 1N128DC00400 WashCo R-5 (can't tell): doors pass the 45-degree street test only against a 22 ft bulb piece.

Classes to hunt and fix (lanes started 12-12):
(a) drive-strip-firsttry: measure every kept plan's drive against the planted strip (and the routed drive against
    front steps -- batch A latent kind, 1S3E06BA -05000: a routed drive passing the door face is checked against the
    building, not the steps).
(b) curve-entrance: round 5's fix counts every piece of a curved frontage as its own street direction; cul-de-sac
    bulb pieces fan 40+ degrees, so a turned building passes the entrance rule (1N128DC00400, 1S128CB02600,
    22E07AC02700; street-facing plans found by hand, colours hold today).
(c) fg6-leftovers: WashCo sewer mains layer looks incomplete (nearest main up to 27,074 ft in sewered Aloha) and no
    lot carries an unmeasured-sewer flag; Gladstone 12 in exposed-foundation limit unencoded; West Linn 48.030.D
    reading; two green lot pages print "held yellow" wording; Hillsboro 1N230DC06100 rests on NE 9th read as local.

**12-12 lanes BUILT (all off flats/rel19 8e7918760; pack into rel20; hand-offs in ../vicinitideals-worktrees/<lane>.handoff.md):**
- drive-strip-firsttry c0af56454: every kept plan's drive measured against the strip and the steps; census ~20 R + 29 Y WashCo uninc, ~3 R + 4 Y Hillsboro, up to ~22 step reds (mostly Portland R7). Nothing toward green.
- curve-entrance b4e7a0966: bend = one street (coordinator call 2026-12-12-bent-frontage-is-one-street, registered); ~32 G->Y on ENTRANCE_DRAWN. Follow-on: the fitter still picks door angles from separate pieces, so lots with a plan facing the bend may stay YELLOW (toward-green lane); ~11 corner greens pass only via the rounding piece (watch).
- fg6-leftovers 1e9d064fc: WashCo sewer was fine (screen reads CWS; quadfit's old nearest-main shows on the lot page, relabelled); Gladstone 12 in foundation (note under 4 ft cut, yellow at 4 ft+); West Linn 48.030.D 1 G->Y (21E24DD00207); green lot pages no longer show hold wording (93 lots). Steph Qs P1 (Gladstone dig) and P2 (West Linn private street) in the Duet queue (D18); built as the recommended options.
