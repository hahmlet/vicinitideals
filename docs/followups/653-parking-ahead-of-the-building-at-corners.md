# 653. Parking nearer the second street than the building, on Portland corner lots

Found 2026-12-31 UTC by Red-Fix-641 at 4606 SE 100th Ave (1S2E16AA  -13000, new GREEN on flats/wrong-red-641, not live): the parking court comes 1.7 ft nearer the second street than the building does (10.5 against 12.2 ft). Portland allows spaces "entirely behind the front and side street building lines" (33.266.120, line 17 of the stored text). The screen checks this only in the Gateway and East Corridor districts, so live greens may have the same fault.

**Now (Corner-Check):** read what the code asks in each zone group (33.266.120 for houses to fourplexes, 33.266.130 for the rest), count live greens whose spaces, not only the court outline, stand ahead of the building line on either street, read the cheap ones, hold what is wrong. The fix goes with the release after rel43.

**Answered 12-31 UTC (Corner-Check):** no live green to hold and no code change needed. Full report to come.
