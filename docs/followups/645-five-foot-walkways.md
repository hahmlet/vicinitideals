# 645. A public walkway strip 5 ft wide is not seen beside a lot

Found 2026-12-30. `STREET_PARCEL_MIN_FT = 5.5` in `Lot Analysis/quadfit/s4_edges.py` skips a strip 5.0 ft wide. All 14,568 live greens were measured for an even 2 to 6 ft gap: 8 lots, of which 3 fail the window rule once the strip is read as a street line: 12E31AC01400 (11124 SE Wood Ave, Milwaukie), 1S111CA02600 (3225 SW 97th Ave) and 1S111CA07700 (3260 SW 98th Ave, both Washington County). None at $100k a home or less.

- By ruling 2026-12-28-footpath-is-nothing the strip counts only where the code counts a way for walkers as a street. Being read for both places.
- Then: lower the width to about 4.5 ft and name each city's answer in `flats/config/missed_streets.yaml`. For the release after rel43.

**Read 12-30, all three to be held YELLOW in rel42:**
- 12E31AC01400: no footpath. The county tax map prints "PUBLIC ROAD VOL 597-838" on the strip, so it is an unbuilt street (ruling 2026-12-24-unbuilt-street-strip-is-a-street). After the width fix it should come out as an unbuilt street, not an alley.
- The two Washington County lots: the tax map prints "5' WALKWAY". The county code never defines "street"; for: 408-3.9 and state law (368.001#L13); against: 408-3.1 and "Pedestrian Way" as its own term (cdc.106#L821-L822). Unsettled, leaning to no street, so held. If it is ever settled as no street, add the county's line to missed_streets.yaml and both go back to GREEN.
