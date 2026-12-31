# 628. Driveway spacing does not see private lanes only OpenStreetMap shows

**Tags:** [Claude] [scan: YES -- toward yellow, possible wrong greens]

Found 2026-12-30 by Read-42B (../vicinitideals-worktrees/rel42.reading/batch1.read-B.csv). Unincorporated Clackamas asks 25 ft between a new drive and other accesses on both sides of the road (roadway.220.txt#L25-L29, L39). The spacing check does not measure to private lanes that only OpenStreetMap shows.

- rel42: 22E18AA00800, 5745 SE McNary Rd, about 10 ft from a lane across the road. Held by name; sliding the drive 15 ft south would cure it.
- Live GREENs measured under 25 ft, not read: 21E02DD07600, 22E19AC03800, 21E02BB00800, 21E02DA02700, 22E18AA00803. Probably the lot's own drive: 21E02BB01900, 22E19BB04200, 12E32DC01600.
- Only 314 of 1,012 live GREENs there could be measured (drawn drive reaches the lot line). Script: /root/read42b/rd4.py on 137.

**Next:** read the named lots, measure the other 698 and the other places with a spacing figure, then make the check read these lanes in placement so the drive can slide clear.

**12-30, measured (Lane-Spacing) over run 175 and every place with a distance:** 26 live GREENs have no spot on their street line clear of a private lane. 13 firm (Portland 9, Oregon City 3, Forest Grove 1; one at $100k a home or less, 6211 SE 136th Ave) are held by name in rel42; 13 more, beside car-park entries that two or more tax lots use, turn YELLOW with rel43. 122 more only need the drive moved along the same frontage and should stay GREEN. Fix built on flats/lane-spacing-628, in trial.

**Correction, 12-30:** the counts just above are too high and are being re-measured. For Portland they used the distance asked at a traffic signal (75 or 150 ft); most lane mouths have none (50 or 75 ft). The three Oregon City lots also need a check against the small-lot exception (16.12.035.txt#L22). No 628 hold goes in until the corrected list arrives.

**Corrected list, 12-30 (replaces both counts above):** 13 live GREENs have no clear spot. Held in rel42 (6): 18951 Pease Rd, 18898 Central Point Rd, 19016 Leland Rd (Oregon City), 2441 B St (Forest Grove), 6211 SE 136th Ave ($100k a home or less) and 5712 SE Belmont St (Portland). YELLOW with rel43 (7, shared car-park entries): 2572 SE 167th, 555 NE 122nd, 2005 SE 82nd, 3333 N Lombard, 5114 NE 42nd, 2610 SE 82nd, 6701 NE Glisan. About 120 more need the drive moved along the same frontage; trial queued.

**BUILT 2026-12-30:** flats/lane-spacing-628 932eb172c, rides rel43 (801 lots). Expected: about 33 live GREENs to YELLOW (13 with no clear spot, about 20 of the 120 whose drive must slide), 664 already clear, 1 gain (5745 SE McNary Rd). Trial: 31 of 38 slid and stayed GREEN. Left: 4 of the 7 trial losses cleared the lane and failed another check, so a further search might recover some. Hand-off ../vicinitideals-worktrees/lane-spacing-628.handoff.md.

**12-31, moved here from 656 (closed, nothing worth building: needless-656.handoff.md):** six lanes that serve one home or one business are excepted in rel44. Up to 4,174 other lane mouths have the same shape and each needs a photo; start beside YELLOW lots. 18898 Central Point Rd stays held: two readers differ.
