# 2. Neighbour zoning per lot line -- loose ends after the measurement (4b25df09 + cfc8c033; run 12 PROMOTED 2026-09-22; 86b06340, 0504ef84).

STATUS 12-13 (audit): (c) CLOSED 11-18 -- re-counted 3,666 lots leaning on an unknown neighbour fact, 53 green, all 53 pass under both answers (93e0729ec); the 11-09 count of 5,102 below is history. (d) on hold, (e) parked.

2. [Claude] [scan: YES] **Neighbour zoning per lot line -- loose ends after the measurement** -- (a) Oregon City R-2 note 1 + Beaverton lists LIVE (run 124); (c) lots leaning on an unknown neighbour fact still open (5,102 on 11-09; re-count); (d) guard done, CI2 on hold; (e) parked.
   DONE (one line): s4 reads the zone across every non-street line (4b25df09, carve fix cfc8c033, 86b06340, 0504ef84, `abuts_park` a89a3b9b); (a) OC R-2 Table 17.12.040 note 1 encoded 9057467b + e354dc4c, Beaverton neighbour lists off BDC 10.25 a14f4e43 (merged via rel6, in main); (d) CI1/CI2 guard now resolves the law in force.
   STILL OPEN, most lots first:
   - (c) RE-COUNTED 2026-11-09 on rescreen-1110: 5,102 lots lean on an unknown neighbour fact (177 green, 3,944 red, 981 yellow) -- a blank point across a line (park / ROW / fabric gap), no non-street line at all, a split-zone neighbour, a neighbour in another city. ORCA is acquired (nothing leans on abuts_park). Beaverton's block (1,754 lots, 1,276 now answered) is built; the rest is the blank/split/other-city points everywhere else. Re-count on run 124.
   - (d) CI2 still needs its own list and the across-the-street reading (33.910) if its `site_specific_limitation` cap ever lifts (guard tests). On hold.
   - (e) Troutdale's 5 ft side against HDR is unread -- at most 13 MU lots, only relaxes, needs a fourth neighbour fact; parked as recommended.
