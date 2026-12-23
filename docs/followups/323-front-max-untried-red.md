# 323. Front maximum: a "settled" miss goes RED with nothing tried

[Claude] [scan: YES -- wrong REDs, then toward green]

## What
rel26 (pdx-corner-reads, a coordinator call) turned 120 Portland lots YELLOW to RED on the front maximum. Reader-26:
73 stand, 38 are probably wrong (a workable placement at the owed street exists; steps and slope not checked), 2 are
wrong, 7 untested. On most of them the search tried no place at the owed street.

## Next
(a) RED only when the search tried places at the owed street and all failed, else YELLOW. Ships with rel27 (flats/rel27d).
(b) Try the placement at the owed street, so lots that can comply open. Ships with rel28.
Also, from the same reading: after a re-placement keep the old plan when the new one is worse (32E07CC00100,
21E12BC06800, 12E35AA07600), and 22E09BB07100 is held where clack-drive-25 expected GREEN.
Report: ../vicinitideals-worktrees/rel26.read.md.

Part A LIVE (run 150): b8bb0df1b.
