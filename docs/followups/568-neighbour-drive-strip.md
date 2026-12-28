# 568. A neighbour's drive drawn as a centre line takes too much ground

**Tags:** [Claude] [scan: YES -- small list, wrong REDs]

Found 2026-12-28 by Way-Out, checking 12 Clackamas lots that rel37 turned RED: 7 right, 5 not proven. The five are set back to `likely` (YELLOW) in rel37: 22E07DC02207, 22E19BD00800, 21E11DB00700, 22E18DB04501, 21E02DC06003.

To do: (1) `_through()` in flats/geom/others_way.py adds the lot's largest yard on both sides; use the yard of that side. (2) Let the parking be trimmed or slid clear of the strip and report the smallest miss. (3) Count live REDs that rest on this and re-screen them. (4) Two lots have the wrong front (21E02DC06003 faces Teddy Ln on the north, 22E01CC06604 faces west); count others like them. (5) 22E19BD00800 stays held until its corner is measured again.

Sized 2026-12-28: 15 live lots have such a drive (10 YELLOW, 4 GREEN, 1 RED); none is wrongly RED. Fix proven in scratch on 137 (/root/rel36_wayout/rd13p.py); lot area was also losing the yards. Expected colour moves: none. Item (4), wrong fronts, is now 570.

BUILT 2026-12-28, flats/way-strip-568 124230121. 94 lots trialled old against new: no colour moves, four lots show a truer room or miss. Left: re-measure 22E19BD00800's corner; the five `likely` rows. Hand-off: vicinitideals-worktrees/way-strip-568.handoff.md.
