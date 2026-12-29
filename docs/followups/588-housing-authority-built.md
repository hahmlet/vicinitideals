# 588. Housing authority land with buildings reads GREEN

**Tags:** [Claude] [scan: NO] For rel39, branch flats/private-lane-fire-587.

Steph 2026-11-18: "housing-authority land is yellow" (rulings.yaml 2026-11-18-housing-authority-land-yellow). The code asks it only of bare, untaxed lots. 8 GREENs in rel38, held by name: 1N1E08BA  -09300, 1N1E08BD  -16500, 1N1E22AB  -08800, 1S2E04AC  -09504, 12E33BB06900, 22E19AC00600, 1N1E27DA  -17100, 1N2E36DD  -02900. Moved here from 397.

**Fix:** with_owner_hold (flats/ingest/quadfit.py about 6069) and flats/config/roll_red.yaml (about L534-544, L609) ask it of every lot a housing authority owns; the 8 holds come off in the same change.
