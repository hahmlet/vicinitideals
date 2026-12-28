# 586. The state aerial photo is drawn off the lot lines

**Tags:** [Claude] [scan: YES -- possible wrong GREENs] For rel39, branch flats/photo-shift-586.

Found 2026-12-28 (Greens-38): the state's 2022 photo (OSIP), as our requests ask for it, draws the ground about 3.6 ft west and 2.2 ft north of the lot lines. PortlandMaps photos line up. The 51 strips in flats/config/others_ways.csv measured on it can be too shallow on a lot's west and north sides. 31 GREENs rest on one; at risk 1S2E03DC  -09600 (building laps the corrected strip 0.4 ft) and 1S2E01AD  -02400 (3.6 ft gap falls to about zero): held in rel38. Steps not measured on the 31.

**Do:** find why (projection or datum step in the request), correct the photo request, re-measure the 51 strips, list everything else ever measured on that photo (pavement edges, alleys, hand readings) with the lots it could move.
