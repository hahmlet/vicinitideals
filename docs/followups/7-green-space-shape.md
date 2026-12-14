# 7. Green and outdoor space: charge the SHAPE, not just the amount.

7. [Claude] [Steph: HUMAN_TODO 27] [scan: YES] **Green and outdoor space: charge the SHAPE, not just the amount.**
   DONE and live (main, run 124): (a) open space / landscaping read lot - building - pavement
   (`paper.paved`); (b) Portland 33.110.240's 12x12 square (10x10 R2.5) on the lot's own ground
   7bd2d1e4..674208b6 (3,056 Portland lots green->yellow on the square alone); Milwaukie's 96 sq ft /
   5 ft patio; Fairview VA paper minimum fixed 2026-11-08 on flats/green-space-shape (VA now 6,228 sq ft;
   planning page only; 38 zone x design pairs gain the stated fit, GREEN->YELLOW only). Ruled NOT
   owed: Troutdale 8.120.B.1.b (balcony), Oregon City 17.62.057 (multi-family), Wilsonville Villebois
   25 % (communal), Gladstone / Tualatin / West Linn / Clackamas county state none.

STILL OPEN:
- WAITS ON STEPH: whether to chase the Portland square's near misses (HUMAN_TODO 27: A pull the
  near-miss list, a few hours; B leave them yellow).
- A side-street court standing as a long side strip stays unmeasured (`outdoor_square` returns None
  for a side-fed column). 2026-11-08 census: 3 Portland lots held yellow on it alone (R2.5 1N1W12AA
  -07400; R5 1S2E17CC -09900, 1N1E08BD -13900). Measuring it means drawing the column in
  flats/fit/draw.py (placement); left until that lane is clear.
- (c) for the county map only: landscaping share (Happy Valley 20 %, Portland RM 15-30 %, Oregon City
  R-2 15 %, Fairview 20-25 %, Wilsonville 15 %) -- s6s holds no landscaping reserve.
- (d) what the leftover is FOR (sheds, ADUs, a second pod) is product direction; belongs with item 6's
  "least ground under pavement".

STEPH 2026-12-12 (Duet question 2.3, HUMAN_TODO 27): **A -- pull the fresh near-miss list** on the current run (80 x 25 ft building), measure how far short each lot is of the 12 x 12 (10 x 10 R2.5) square, and report the ones within a few feet with whether re-arranging the layout would rescue them. A few hours. Not a colour change by itself.

DONE 2026-12-12 (lane near-miss-7, report ../vicinitideals-worktrees/near-miss-7.report.md + .csv): on run 144 the square is a RED miss (variance path, 10-02 ruling); 5,489 Portland lots miss it, 5,437 of them also miss the building+parking fit by >20 ft, so the square alone holds only 4. None could reach GREEN (each keeps other flags). Fitter slide fix would rescue 1 (5030 NE Roselawn), +2 if Portland 33.266 lets the parking area touch the side line (unread) -- not worth building for the square alone. Bigger lever (not this item): the parking court behind the 80 ft building blocks ~5,437 Portland lots; a more compact court could save ~15 ft of plan length.
