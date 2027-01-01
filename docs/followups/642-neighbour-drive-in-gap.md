# 642. A neighbour reaches its rear garage through the gap on our lot

Found 2026-12-30 by Cheap-B (633, w4-B) at 5110 SE 128th Ave (1S2E14BD  -01800): the south neighbour's drive to its rear garages runs through the gap between the two houses, on our lot, where our drive is drawn. A long-used drive may be a legal right, so the lot is YELLOW. Item 631 covers a mapped drive to a home two lots back; this one is on no map.

**To list suspects:** GREENs whose drive runs along a side line, with the neighbour's house within about 5 ft of that line, less than about 9 ft on its other side, and a garage or parking behind. Then read each in the photos.

**Read so far, 12-30** (../vicinitideals-worktrees/gap-drives-642.csv): holds asked for rel42 at 5110 SE 128th, 13027 SE Mill, 2815 SE 165th, 4040 NE Cesar E Chavez, 1725 NE 61st, 4129 SE 80th (less certain), 6132 NE 34th (less certain), 3816 NE 33rd, 4952 NE 41st, and from the cheap reading 2309 SE 101st and 13705 SE Knight. The second pair parks behind the house with no garage on the map, so the list must not need a garage.

**Widened test, 12-30:** every neighbour, both side gaps under 11 ft, no garage needed. All cheap pairs read (3 wrong: 12505 SE Mill, 13705 SE Knight, 2309 SE 101st; 2 less certain: 10512 SE Pardee, 3050 SE 119th). Dearer pairs: a random 40 had none wrong, so the rest are not read; 5319 SW Scholls Ferry Rd found among 57 at exactly 11.0 ft. All asked for rel42. The script is saved to run on new greens before each release.

**Counts, 12-31 UTC:** 6,604 pairs on 5,476 lots; 1,476 read: 13 wrong, 5 unsure. The unread 5,128 are all over $100k a home or unpriced; none wrong in a random 40, but at the rate seen elsewhere 25 to 50 may be left, so the likeliest (beside apartments, then both gaps under 9 ft with something behind) are being read into gap-drives-642-b.csv. The script cannot see neighbours with no house of 450 sq ft on the map, gaps of 11 ft or more, or shared lines under 40 ft.

**Lasting fix:** a measured row in flats/config/others_ways.csv for each wrong lot, then re-screen; the plan may fit clear of the neighbour's way. Measure the strips first, the csv's widths are read by eye.

**Side findings:** 6337 N Houghton (1N1E07AC  -04600), a new building across the line, hold asked under 632; 6702 N Syracuse (1N1E07CA  -04800), the neighbour's building stands 1.5 to 5 ft over the line, GREEN, needs a note.

**Second reading, 12-31 UTC** (gap-drives-642-b.csv, 608 pairs, likeliest first): 10 wrong, 1 unsure, all held in rel43: 3758 SE 122nd, 8347-8357 SE Brooklyn, 5242 NE Prescott #A, 19305 SW Anderson, 2512 SE 52nd, 5364 SE Malden, 15110 NW West Union, 76 NE Alberta, 12518 SE Steele, 102 NE 75th; 9209 SE Stark not settled. None at $100k a home or less. 1.4 to 2.0 percent wrong in each group, so reading goes on: 470 pairs with a 9 to 11 ft gap and a building behind, then more of the paved ones, then samples and the 2,380 neighbour lots with no house on the map.

**12-31 UTC, steps 2 to 4 done (Gap-Reader):** 1,771 pairs read; 4 wrong and 2 unsure more, asked for rel43 (3460 NE 36th, 125 NW 139th, 13040 SE Alder, 2646 NE Hamblet; 7301 N Washburne, 3660 SW 106th), none at $100k a home or less. About 1% to 2% wrong in the likeliest groups, about 1% in the rest: some 35 wrong greens may remain among about 3,400 unread pairs (small sample), and nothing measured points to them. **Full read stopped here.** Left: the lane behind SE Alder, and the standing check on new greens.

**Lane behind SE Alder, 12-31 UTC:** serves the garages of 13035, 13045 and 13059 SE Morrison. 760 SE 130th and 13021 SE Morrison held for rel43 (parking drawn on the lane). 13054, 13040 and 13022 SE Alder stay GREEN with a note. **Coordinator call (Steph may overrule):** a neighbour's way over our ground that the drawn plan stays clear of is a note, not a hold, as with easements. The earlier 642 holds are being tested the same way. Standing check tried on rel42's 459 new greens: 126 pairs read, none wrong, about 10 minutes; hand-off `gap-drives-642.handoff.md`, scripts in /root/gapread on 137 (do not delete).

**Earlier 642 holds tested, 12-31 UTC:** 47 in rel43; 5 go to a note (3050 SE 119th, 5364 SE Malden, 13054, 13022, 13040 SE Alder), 42 stay. Measure again if rel43 moves the plan. Table: `gap-drives-642.clear.csv`.

**Flag drives that turn behind the lot, 12-31 UTC:** 95 greens listed and read; 11 held for rel43 (935 and 835 SE 141st, 3825 SW Canby, 10620 NE Morris, 2931 SE 133rd, 5729 SE Ogden, 3055 SE 115th, 1035 NE 160th, 5406 SE Raymond, 12600 SE Steele, 10836 NE Klickitat), 12 get a note.
