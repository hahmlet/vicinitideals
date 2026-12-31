# 641. Five causes of wrong REDs found by reading 31 lots

From Read-42R, 2026-12-30 (`../vicinitideals-worktrees/rel42.reading/sample592.read.csv`): of 31 lots rel42 turns RED, 20 right, 7 wrong (should be YELLOW), 4 unsure. None of the wrong ones is at $100k a home or less.

1. **Sideways plans get no credit for parking in the side yard behind them.** Ruling 2026-11-05-side-yard-parking-silent-codes says YELLOW. Fix: allow one side yard there, then re-screen every RED whose sideways plan is short by no more than its side yard. Lots: 31W23DA00903, 31W24CB04200, 21E34DC02300, 32E07BC03600 (the last by the reader's own placement test).
2. **Frontage share is measured on a bend of one street.** Fix: join touching pieces of the same street. (Miami, Sandy Ct; 32475 SW Estates Post Rd unsure.)
3. **The corner-only vehicle rule uses the lot's shape, not its corner status** (`screen.py`, about line 3490). Fix: use `corner_lot`; skip when False, YELLOW when not settled. (1S1E29CC  -06600)
4. **Rear yard is charged on lines that touch a street, and on through lots.** Wilsonville 4.001(163), West Linn 02.030 and Oregon City 17.08.045.B say otherwise. (31W24CD02100)
5. **A private lane read two ways keeps the worse reading.** Fix: YELLOW when the readings disagree. (11E26DB00500, Milwaukie MMC 19.201)

Not fixed here: a narrower court standing in a yard is never tried (8123 SW Edgewater W, 6851 SW Glenwood Ct, 31735 SW Village Crest Ct).

**Built 12-31 UTC, for the release after rel43:** flats/wrong-red-641 271649e8f. Parking in the side yard behind a sideways building (7,961 REDs asked, 784 at $100k a home or less): about 330 new GREENs expected (170 to 570), nearly all Portland corners, and about 370 YELLOW. Private lane read two ways (8,283), corner-only driveway rule (640), bend in one street (160): YELLOW only. The rear-yard cause was dropped (about 140 lots). Of the 11 named lots, 5 go YELLOW and 6 stay RED. Nine trial GREENs wait for a reader and for 653. 16,773 lots to scan, the likely ones first. Hand-off `wrong-red-641.handoff.md`; parts list `rel44.parts.md`.
