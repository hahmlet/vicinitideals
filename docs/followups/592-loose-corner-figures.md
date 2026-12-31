# 592. Lots given corner figures though their two streets never meet

**Tags:** [Claude] [scan: YES -- toward green, 132 YELLOW lots]

Found 2026-12-28 building 590. flats/ingest/quadfit.py (about line 1254) calls a lot a corner when its streets run in two directions, without asking whether they meet. 18 GREEN and 963 YELLOW lots pass it although the streets do not meet on the scan's lines. The 18 GREENs were checked for setbacks, driveways and side yards: none wrong. 132 YELLOWs get corner figures they may not be owed: 64 Portland RM, 52 Hillsboro, 16 Milwaukie. REDs not counted: count them first, as this may hide wrong REDs.

Wording and lists: ../vicinitideals-worktrees/true-corner-590.handoff.md. The assign-step test of 590 (two street lines joined, 25 ft each way, each place's own corner words) is the one to reuse.

**All 31 lots read, 12-30:** 20 right, 7 wrong, 4 unsure; causes and fixes are item 641.
