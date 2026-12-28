# 585. Lots sent RED on steps when another car park layout was never tried

**Tags:** [Claude] [scan: YES -- wrong REDs, about 700 lots] For rel39, branch flats/steps-court-585.

Found 2026-12-28 (Reds-38, reading rel38's 10 REDs): 9 not proven, 1 wrong. All ten keep their live row in rel38; 1N1W01AC  -03700 is also held, because its live GREEN rests on a car park no car was asked to turn in.

- **A, Portland, 6 lots** (flats/ingest/foundation_cap.py about 443): 573 makes the court longer; the steps check counts the added aisle as paved to full depth. With stalls against the building wall the steps fit. 1N1E07DB  -09200, 1S1E32BA  -02100, 1S2E05AC  -06300, 1N2E20CB  -10600, 1N2E33CD  -11400, 1N1W01AC  -03700.
- **B, Troutdale, 3 lots** (flats/score/screen.py about 5497): the search keeps the first car park that clears, before steps are read. 1S3E01DC  -00800, 1S3E01DC  -00700, 1N3E36BD  -03200.
- **C, 1S118BD01300** (flats/ingest/quadfit.py about 15686, 15708, 22167): 578 keeps steps off the neighbour's road and the yard beside it; Washington County CDC 418-1.3 allows steps that low in a yard.

**Do not re-screen before this is in:** about 692 lots RED live with parking beside the building (573 left them out), and the ten.

**Left over:** whether the 10 ft strip behind 12E29CA07700 and 12E29CA07800 is an improved alley (aerial photo read); YELLOW until then.
