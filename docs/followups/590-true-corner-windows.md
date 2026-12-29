# 590. Far-end windows offered on lots whose two streets never meet

**Tags:** [Claude] [scan: NO -- assign step] For rel39, branch flats/true-corner-590.

Found 2026-12-28 (Greens-38, reading 582's lots). flats/ingest/quadfit.py (about line 1254) calls a lot a corner when its streets run in two directions, and never asks whether they meet. Portland's corner lot needs frontages that intersect (33.910.030). Steph allowed the five far-end windows on corner lots only.

GREEN live in rel38, by lot lines only, not read on plan or photo: 1N1E22DC  -09400 (lines 150 ft apart), 1N1E14AB  -02000 (166 ft), 1S3E06CA  -08800 (252 ft), 1S1E07DC  -04400 (49 ft; may be a cut-off corner). Also stays YELLOW: 1S2E15AB  -01600.

**Fix:** flats window check offers far-end windows only where the two street lines meet (a cut-off or rounded corner still meets), by each place's own corner definition. Find what else rests on the same loose corner test.
