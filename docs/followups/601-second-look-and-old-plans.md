# 601. Two search slips that turn a YELLOW lot RED, and one unlisted private lane

**Tags:** [Claude] [scan: YES -- wrong REDs, 156 Beaverton lots; one wrong GREEN held]

Found 2026-12-29 (Moves-39) reading rel39's moves.

1. **Second look skipped.** Beaverton's 6 ft planted strip beside parking is never RED by itself, so the screen looks again without it, but not when "cars cannot turn" is among the failures. 156 Beaverton REDs have the pattern; of five tried, 1S124AD04300 and 1S128DA02200 become YELLOW, three stay RED. Fix: add the car-turning failure to STRIP_PLACED in flats/ingest/quadfit.py.
2. **Past plan tried again from one street only.** 1S124AC02900: its live plan has 128 ft of hose counting both private roads; the re-try counted one, measured 173 ft and dropped it. Fix: measure from every street the lot touches. Not counted elsewhere; can only make a wrong RED or YELLOW.
3. **SW 75th by 1S101DC04000** is a private lane about 10 ft wide (winter 2024 photo), 400 ft long, not on the private lanes list. The lot went GREEN by mistake (held YELLOW). Add the lane, re-screen its lots.
4. **Three stalls facing one is never tried** on lots like 1N331DB00700: 19 REDs fail on parking share or width alone, at most 14 could pass. Size before building.

Also from rel39: the "alleys nobody has read" count should skip lots whose drive meets a street, but a drawing does not record what its drive meets (text in rel39.handoff.md).

**Built 2026-12-30** (../vicinitideals-worktrees/second-look-601.handoff.md). Of the 156 only 17 are within the second look's 18 ft limit. Item 4: at most 3 of 19 could pass, likely none; not built.

**Left:** 225 more lots are RED on the hose alone beside a road whose width or end is in doubt, with no past plan to try again. By the rulings a doubtful road is YELLOW, not RED: look at a sample first (wrong REDs only, no GREEN at stake).
