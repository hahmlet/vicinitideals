# 533. Big water pipes, the deep sewer tunnel, and places with no pipe map

[Claude] [Steph: one question] [scan: YES -- few lots, toward YELLOW]

**Status:** LIVE 12-26 (run 160, rel33 f1cd1e0b5): parts 1 and 3. Part 2, the deep tunnel under three lots, waits on Steph; held YELLOW.

1. **Pipe size.** `util_water_portland` in flats/config/utility_ground.yaml keeps 1 ft from the centre line at every size.
   1S2E12DA  -04400 stands about 0.8 ft over a 50 inch main. Use half of MAINSIZE plus 1 ft. The reader ran it on all
   4,567 drawn Portland GREENs (water and storm pipes 15 in and up): only this lot fails.
2. **Deep sewer tunnel (Steph).** 1N1E07AC  -06000, 1N1E07CA  -05900 and 1N1E07BD  -04900 stand on a city sewer
   easement (file 2647 on the first). The config leaves it out because the tunnel is 50 ft or more down; no ruling says so, and
   Portland 17.32.030 bars building there without city approval. Asked 12-25: GREEN with a note, or YELLOW until the
   paper is read? Held YELLOW meanwhile (coordinator call).
3. **No pipe map, no note.** The 22 batch lots outside Portland have no water or storm map and 4 Portland lots lie past the water map's
   edge; no flag says so. Add a note (no colour).

**STEPH 2026-12-27 (start-here page):** "Yellow with a note": the three lots over the deep tunnel stay YELLOW, question closed. Building: flats/answers-1227.

**LIVE 12-27 (run 166).**
