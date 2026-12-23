# 334. Re-measure near misses on a finer grid before calling them RED

[Claude] [scan: YES -- about 9 GREEN, 45 YELLOW] Status: open, lane fine-grid-334 RUNNING.

`flats/fit/raster.py` `GRID_FT = 0.5` overstates a miss by 0.4 to 1.4 ft (its note
says at most 0.5). Where the fit misses by about 1 to 2.5 ft, repeat it on a
0.125 ft grid. Sized from 235 of 707 lots RED on fit alone by under 5 ft: 3 GREEN,
15 YELLOW, times 3. Any lot it opens goes through the full chain.
Report: `../vicinitideals-worktrees/wrong-red-3.report.md` lead 3.
