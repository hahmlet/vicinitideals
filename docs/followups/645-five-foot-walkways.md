# 645. A public walkway strip 5 ft wide is not seen beside a lot

Found 2026-12-30. `STREET_PARCEL_MIN_FT = 5.5` in `Lot Analysis/quadfit/s4_edges.py` skips a strip 5.0 ft wide. All 14,568 live greens were measured for an even 2 to 6 ft gap: 8 lots, of which 3 fail the window rule once the strip is read as a street line: 12E31AC01400 (11124 SE Wood Ave, Milwaukie), 1S111CA02600 (3225 SW 97th Ave) and 1S111CA07700 (3260 SW 98th Ave, both Washington County). None at $100k a home or less.

- By ruling 2026-12-28-footpath-is-nothing the strip counts only where the code counts a way for walkers as a street. Being read for both places.
- Then: lower the width to about 4.5 ft and name each city's answer in `flats/config/missed_streets.yaml`. For the release after rel43.
