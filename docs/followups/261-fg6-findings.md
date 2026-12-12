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
