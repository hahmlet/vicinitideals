# 226. Back-door wall: apply the building code's 3 ft no-openings rule everywhere, not only where windows are required

[Claude] [Steph: go?] [scan: YES -- toward red/yellow]

Steph asked 2026-11-28 whether anything stops the back door opening straight onto the rear line or setback.
Today: the building is always placed behind the zone's rear and side setbacks; each door's precast steps must
land on the lot and off the court/lane (fd8, live run 134+); steps in required yards (214) ships in rel12.
GAP: ORSC R302.1 / Table R302.1 allows no opening (door or window) in a wall under 3 ft from a side or rear lot
line. flats/ingest/wall_openings.py measures it, but screen.py wall_glass_floor() only applies it in zones that
REQUIRE glass on non-street walls (Gresham, Gladstone, Oregon City, Beaverton, Hillsboro). The pod's back wall
always has doors, so the rule binds every zone -- most matter only where the rear/side setback is under 3 ft
(e.g. Portland commercial/mixed-use zones with 0 ft setbacks). Fix: apply wall_opening_min_ft to the door walls
in every zone (end walls only where glass is required), reuse wall_openings_checked (tries another placement
before RED). Count moves first. Not covered by any code: a usable "backyard" beyond the steps -- only cities that
require private/common outdoor area check that (FOLLOWUPS 7).

## Measured 2026-11-28 (../vicinitideals-worktrees/back-door-count.md)
0 of 31,875 drawn G/Y lots (run 137) have a back door or back wall under 3 ft from a side/rear line; nearest 3.48 ft.
The precast steps (>= 3.5 ft, must land on the lot) already keep every stepped door clear. Backstop only; low
priority. 5 Portland commercial lots have a stretch of the FRONT wall 1-2.5 ft from a side line (no door there).
Back-door steps: RED >6 steps 4,269 (front 3,195); RED no room 903 (front 2,634, both 835).
