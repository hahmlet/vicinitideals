# 582. The window check misses street lines the screen adds

**Tags:** [Claude] [scan: NO -- assign step] For rel39.

**Found 2026-12-28 (Pack-34, checking rel38's moves).** The window check at the assign step reads the plain lot table. The screen adds street lines to it (jogs, missed streets, unbuilt strips, footpaths), so a wall facing one of those is asked for no windows. Older than rel38.

**Wrong way:** 16 live GREENs have too little window on a wall facing 15 to 50 ft of street line, with no approved option that cures it. Coordinator's call 12-28, from Steph's ruling that a window miss is YELLOW: held in rel38.
- jog of its own street: 1S118DC00201, 1S124DB00400, 1S124DB00900, 1N129AC12100, 1S113CA00600, 1S113CA00900, 1S123DB03501, 1S2E02AA  -11000, 1N2E18CC  -06500, 1N2E24CD  -00800, 1N233CA00403, 1S2E14DD  -02800
- second street: 1S2E15AA  -06800, 1S2E19AA  -00900, 1S2E19AD  -12500
- unbuilt street strip: 21E12AA06000

**Other way:** 11 footpath lots of 572 stay YELLOW because the path is not counted as a street; counted, all pass or get a note. 1S2E15AB  -01600 and 1S2E04CB  -07800 may open too.

**Repair (flats/window-lines-582):** the check reads the lines the screen used; test that fails on today's code; the 16 holds come off in the same change; list every lot that moves, both ways, before merging; look for the same gap in other assign-step checks.

Lot by lot: ../vicinitideals-worktrees/rel38.window-lines.txt.
