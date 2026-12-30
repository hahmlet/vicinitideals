# 615. Portland business zones: townhome lots each need 10 ft of street

**What.** 38 Portland GREENs in commercial and mixed-use zones pass only as four townhomes on their own lots. PCC 33.613.100 asks 10 ft on a street for each new lot, and the screen never tests it: `portland.yaml` parks 33.613 with "no pod declares plat: unit_lots", out of date since the ruling of 2026-10-15. 33.612 and 33.614 carry the same note. Found by Codes-West, 2026-12-30.

**Started 2026-12-30** on `flats/portland-unit-lots-615` for rel42. The 7 that stand end-on, the likeliest wrong, are held by name in rel41; none is at $100k a home or less.
