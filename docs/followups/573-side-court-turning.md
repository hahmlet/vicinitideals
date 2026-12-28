# 573. Parking beside the building was never put through the turning test

**Tags:** [Claude] [scan: YES -- wrong GREENs, about 2,350 lots]

Found 2026-12-28 by Homes-Per-Lot while building 561 slice 2. With the building end-on, four stalls beside it and one aisle straight in from the street, the screen never asks whether a car can get in and out within a three-point turn (Steph's ruling 2026-10-02-three-point-turn, everywhere). Skipped at flats/score/turns.py:76-79, paper.py side_court, screen.py:3752, flats/ingest/court_mouth.py:238.

Measured: 2,268 Portland GREENs in rel37 (2,225 live since run 166), car park 43 x 36 ft. As drawn 3 of 4 stalls fail with a 12 ft drive; it needs 14 ft more aisle past the last stall, or 7 ft more width. Every one has 19 ft clear behind. Not tested: slope, steps, trees, yards under the longer car park; the 9 ft drive (167 lots). About 80 more in Clackamas and Washington look the same.

Coordinator 12-28: rel37 ships as is, since the lots are live either way; this goes first in rel38. Portland asks no minimum parking, so this is about usable stalls, not legality.
