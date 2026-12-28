# 576. A shared drive serving a neighbour that touches a street is not suspected

**Tags:** [Claude] [scan: YES -- possible wrong GREENs]

Found 2026-12-28 reading 1S127CC04900 (Beaverton): a paved drive shared with 1S127CC05000 runs about 13 ft onto the lot and is the only way seen to that lot's rear parking. The finder skips any neighbour that touches a street. It should also suspect one that touches a street but has no driveway of its own to it. 1S127CC08000 and 08100 look the same. To do: size it (duplex and attached rows first), then read or hold.

Sized 2026-12-28 (Alley-Look): 960 suspects, 60 looked at: 1 wrong (1S127CC04900), 2 doubtful (1S1E01DA  -07000, 1S2E08DD  -11900); all held in rel37. Estimate for the 960: roughly 40, anywhere from 5 to 130. 98 sharper suspects being read. Then the fix in scripts/flats_others_ways.py --look: also list a neighbour that touches a street when it has under 8.5 ft beside its house on our side, no 8 ft way of its own to the back, and a garage near the line or a mapped driveway on it, with our plan within 8 ft (14 where a driveway is mapped); treat 'N WI/ street' as the same address as 'N street'. Suspects: 137 /root/rel37_576/suspects.csv.
