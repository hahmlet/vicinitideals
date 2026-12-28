# 561. Price per home assumes more buildings than we have shown fit

**Tags:** [Claude] [scan: NO]

Found 2026-12-27 while making rel36's reading lists. The Lots page divides the land price by the homes the lot's AREA could hold (one building per 4,500 sq ft, Steph 2026-10-10), so a 15,000 sq ft lot is priced over 8 homes. FLATS proves room for one building of four. Of rel36's 8,820 new GREENs, 5,169 are at or under $100k a home that way, but only 1,240 are at or under $400k for one building.

**Ask Steph:** price on the one building we have shown fits, with the bigger number as a second figure? Pick: yes. If yes: `flats/config/price*.yaml`, `flats/score/price.py`, `app/services/flats_price.py` (the two must agree, tests/api/test_ui_flats_price.py), the lot page and the filter's words. Colour never moves.

**STEPH 2026-12-27:** "Price per home should show the largest unit count that fits pernlot as green." So: over the homes PROVEN to fit. Slice 1, building (flats/price-homes-561): four homes, the only count FLATS has ever placed. Slice 2, being scoped: proving 8 or more on lots whose code allows it (11,760 greens are 9,000 sq ft or more).

**Slice 1 BUILT 12-27** (3de6d89b6): GREENs at or under $100k a home 8,201 to 1,461, YELLOW 15,338 to 2,914. No colour moves.

**Slice 2 SCOPED, asked Steph 12-27: build it?** 1,835 of 11,760 GREENs of 9,000 sq ft and up may hold more than four homes on one lot by the code we hold; 1,740 are in Portland's apartment and commercial zones. Rough trial of 60, geometry only: 8 homes fit on about 400 to 900, 12 on about 200 to 365, each could be off by 200 or more; car turning, slope, trees, easements not tested. Main limit: hose reach to the rear building, so often a 20 ft fire driveway. Three pieces: rules at 5+ homes, placing the second building, storing and pricing the count. Pick: yes, Portland only. ../vicinitideals-worktrees/price-homes-561.handoff.md

**STEPH 2026-12-27, before slice 1 went live:** "The higher number is our current best estimate, the lower number is the theoretical maximum". Both are shown; the filter uses the best estimate. The theoretical maximum gets the zoning limits read in slice 2 (12,656 of 14,971 GREENs had none stored, all of Portland among them).

**STEPH 2026-12-27:** yes to slice 2, Portland only, after the next release. BUILDING on flats/second-building-561; ships after rel37; never changes a colour.
