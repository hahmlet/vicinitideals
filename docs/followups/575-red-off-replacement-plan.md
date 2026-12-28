# 575. A RED read off a replacement plan that paves more than the first

**Tags:** [Claude] [scan: YES -- wrong REDs, small]

Found 2026-12-28 (Clack-Drive, from 563). When the car's turn is not proven, the screen draws another plan; in Fairview the only proven turn needs parking 58 ft deep, 67% paved against 65%, so the lot goes RED although the first plan failed nothing measured. 20 lots: 1N3E21DA  -08100; 1N3E28CC  -02503; 1N3E28DA  -01300 -01400 -03200 -05200 -05800; 1N3E28DB  -02400 -03400 -03500 -04700 -05100 -05200; 1N3E28DC  -00300 -01000 -03200; 1N3E28DD  -03300 -03301 -04300 -04400. rel37 keeps their YELLOW.

Fix, in lane_in_line.checked: (1) before a RED on something the parking's shape can change, screen once more with the turn forgiven; (2) if that is not RED keep it YELLOW through held_plan.held_over, reason the unproven turn; (3) give the second looks to lots that also miss on depth ratio or step room; (4) also try the drive 1 and 4 ft past the parking. Also: 1S116DB10800, 1S127CD07000 and 21E12DC02300 may be missed GREENs from the same gap.
