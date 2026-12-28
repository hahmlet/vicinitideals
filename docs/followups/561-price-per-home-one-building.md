# 561. Price per home assumes more buildings than we have shown fit

**Tags:** [Claude] [scan: NO]

Found 2026-12-27 while making rel36's reading lists. The Lots page divides the land price by the homes the lot's AREA could hold (one building per 4,500 sq ft, Steph 2026-10-10), so a 15,000 sq ft lot is priced over 8 homes. FLATS proves room for one building of four. Of rel36's 8,820 new GREENs, 5,169 are at or under $100k a home that way, but only 1,240 are at or under $400k for one building.

**Ask Steph:** price on the one building we have shown fits, with the bigger number as a second figure? Pick: yes. If yes: `flats/config/price*.yaml`, `flats/score/price.py`, `app/services/flats_price.py` (the two must agree, tests/api/test_ui_flats_price.py), the lot page and the filter's words. Colour never moves.

**STEPH 2026-12-27:** "Price per home should show the largest unit count that fits pernlot as green." So: over the homes PROVEN to fit. Slice 1, building (flats/price-homes-561): four homes, the only count FLATS has ever placed. Slice 2, being scoped: proving 8 or more on lots whose code allows it (11,760 greens are 9,000 sq ft or more).
