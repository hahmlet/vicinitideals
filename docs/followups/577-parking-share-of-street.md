# 577. Parking's share of the street is counted too wide, and some layouts are never tried

**Tags:** [Claude] [scan: YES -- wrong REDs, small]

Found 2026-12-28 (Side-Checks). rel37 turned 16 Forest Grove lots RED on the 50% parking frontage rule (FGDC 17.8.710 F.5.c) or on another plan's failure; none is proven. They keep their YELLOW in rel37: 1S401AA00400, 1S306BB01700, 1N425CB01100, 1N425CB01800, 1S306BB10100, 1S305BA04700, 1S305BD00117, 1N425CC06600, 1N436AC01800, 1N436AC04503, 1N436BD07200, 1S305BD00500, 1N331DB00700, 1N436BC11500, 1S306AB09900, 1S306DB07800.

Fix, flats/ingest/quadfit.py: (1) cap_deferred waits for other layouts on lots with two or more streets; (2) kept_facts counts the parking row plus the drive's own width, the same row that is paved and drawn; (3) try parking turned a quarter turn, opening onto a street; (4) layouts left untried = YELLOW; (5) townhouse-only zones show the townhomes' reason. Test lots: 1S401AA00400 (expect 42%), 1N425CB01100, 1S306BB01700. Same rule elsewhere: 21E12DC02300 (52.2%), 22E19BB03700 (50.5%).
