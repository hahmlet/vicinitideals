# 356. Forest Grove and Molalla show "city not encoded" from an old lot table

356. [Claude] [scan: YES -- 2,512 YELLOW to RED]
   Found 2026-12-23 by Yellow-Reader-1. 2,536 live lots read "city not encoded" though both cities' rules are held: colours use the lot table `normalized/rel16`, written before they were encoded (0476fe1b0, 968fccf95). About 2,512 should be RED (zone allows no fourplex 2,454, too narrow 33, sliver 25). Rewrite the lot table with today's rules, and make a release refuse a table older than its rules. Report: ../vicinitideals-worktrees/wrong-yellow-1.md (outside git).
   - Status 2026-12-23: lane lot-table-356 RUNNING.
