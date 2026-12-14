# Weekly re-screen state

STATUS 12-13 (audit): run 144 (rel18, a645a5913) LIVE 2026-12-11; rel17 was skipped (c0c6661eb, one rel18 full re-screen instead); rel19 full re-screen running on 137, then move read + release; rel20 packs the 12-12/13 lanes (item 246). Entries below stop at run 128 / rel9 (11-18); runs 134-144 are recorded in items 246 and 247.

   DONE 2026-11-18: rel9 (main 6b1665c5) loaded as run 128 and PROMOTED; 623 moves vs run 126, md5 16efb06daf56c57e4ac42bfe91fb4c4c matched the bound (g>y 525, r>y 48, y>r 27, y>g 15, r>g 8); drift 825 answers, 0 unexplained; splice base /root/bridge_spliced_rel9_fr, assign /root/assign_rel9_fr; 137 snapshot scan-run128-2026-11-18 (run126 snapshot dropped); E2E 16 passed.

   DONE 2026-10-28: FULL weekly 2026-10-27 (tag 2026-10-27_weekly) loaded as run 87 and PROMOTED on the
   standing word (gate clean: 72 datasets whole, lots drift +0.0%, no blocks/warnings); prune retired run 82
   (runs kept 84, 85, 87; plain VACUUM done, VACUUM FULL of flats.lot_results still owed when disk allows).
   Splice base now /root/bridge_2026-10-27_weekly, assign /root/assign_2026-10-27_weekly. Drift 85->87: 5,431
   answers, 0 unexplained; every shown-colour move read against its bound: Sandy 32 r->g + 85 r->y and Oregon
   City 21 r->g + 3 r->y and WashCo TO:R24-40 11 y->g (109 chunk-3 rulings), Gladstone R-7.2 39 r->g / 11 y->g
   / 35 r->y (Ord. 1545, side 7.5->5; every gain >= 8,640 sq ft vs the new 7,200 minimum), Gresham 51 y->g
   (main-street ruling 4bdfeb29 + CMF corridor) and ~12 CMF y->r (pod80 no longer fits the main street),
   Durham 21 g->y (item 118 flag), King City KTTC 3 r->y (f1057e1f), Sherwood 2 r->y, Happy Valley 3 y->r
   (one suspect, item 120). Portland 4,830 if-signed yellow->red (PDX_DESIGN_REVIEW) -- shown colour was
   already red, no map move. NEXT full re-screen ~2026-11-10 (every two weeks, Steph 2026-10-29; the chain's
   last step now audits the splices it replaces, 072590de); splices in between.
- 2026-11-08 06:30Z OFFERED (Steph to pick): 137 backlog = th_row4 (406,714 lots, FOLLOWUPS 94, started 06:13Z, ~25-30 h) + stall_w (317,020 lots, b5054ecd, ~20-25 h) + the full re-screen on flats/rescreen-1110 (~14 h) -> re-screen lands ~Wed 11-11 if run last. Recommended: stop th_row4, fold 94 (1dc9159f) and stall_w (b5054ecd) into flats/rescreen-1110 and run ONE full re-screen as soon as the package passes (~Mon 11-09), reading all their moves together. rel3 + fire_rp5 done 11-08, move-reads running.
- 2026-11-12: rel7 SHIPPED -- run 124 PROMOTED (full re-screen on 2026-11-10 county data + rescreen-1110 + rel6 + rel7 + add-ons; single design pod80x30@1). Live 122 -> 124: 45,383 moved, md5 1cf6bfe0afbad3443d00f553186505b7, read twice (../vicinitideals-worktrees/rel7-moves.findings.md: 519 gained greens all right; losses mostly pod56x36-only fit + door-faces-street). Main e85825a9/50549742. NOTE: rescreen_1110 was never promoted; run 122 (rel3) was live until today. NEXT: rel8 full bound (pod80x25@3 + six lanes), fix-forwards FOLLOWUPS 189.
