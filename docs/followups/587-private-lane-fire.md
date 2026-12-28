# 587. Fire check on a private lane that stands on private lots

**Tags:** [Claude] [scan: YES -- possible wrong GREENs] For rel39, branch flats/private-lane-fire-587.

Found 2026-12-28 (Greens-38). flats/fit/fire_roads.py reads no width and no turnaround where a private road stands on private lots. SE Carlton St off SE 122nd: about 18 ft of pavement (a truck needs 20), dead end 395 ft (Portland's limit 300 without a turnaround). 1S2E15DD  -01700 and 1S2E15DD  -02000 held in rel38. At least 18 other GREENs have a measured private road across them; not checked, and the full number is not counted.

**The answer is settled, don't ask Steph:** a named private road serves fire trucks as a public one does (2026-11-19-freeway-only-lot-yellow); too narrow = YELLOW (2026-11-10-narrow-street-fire-yellow); long dead end = YELLOW (2026-11-10, 2026-12-05, 2026-12-07). A private road of unmeasured paving stays as it reads today.
