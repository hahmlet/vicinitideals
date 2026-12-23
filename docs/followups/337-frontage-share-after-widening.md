# 337. Building frontage share is measured from the old street line where the street is widened

[Claude] [scan: YES -- toward green, ~15 G] Status: open, lane frontage-share-337 RUNNING.

The share of the frontage the building fills counts only a building within a fixed
distance of today's street line. In Milwaukie the yard plus the widening strip puts
the buildable ground 32 to 46 ft back and the limit is 30 ft, so no placement can
pass. Probe on 42 lots: 15 GREEN (Milwaukie 12 of 14, Gresham 3; `1N3E30CD  -00900`
tight at 9.5 of 10 ft). The other 25 have another cause, not read.
Fix: add only the strip each street's yard really took. Coordinator call: the
required setback line moves with the widened street. 752 YELLOW lots carry the flag.
Files: frontage-share functions in quadfit.py, flats/fit/frontage.py.
Lists: `../vicinitideals-worktrees/sizer-greens-2.md`.
