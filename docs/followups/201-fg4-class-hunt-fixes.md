# 201. False-green round 4 class hunt: what is still open

Shipped in rel11 (run 131, ee8baaba) 2026-11-21: condo common ground RED, Cornelius split zone, drawn lane/court off the lot, short street line, Beaverton S12, wide-road corner, Portland FEMA / 1996 flood / river 'e'.
Hunts run since (report ../vicinitideals-worktrees/fg4-class-hunt.md; scripts on 137 /root/fg4_hunt/):
- hunts-201-203 (in rel17): Beaverton S12 corner relief 26f00f09 (old item 3); footnote-scope fixes f49fc605 (Milwaukie NMU/SMU, Troutdale HDR/MU-1/MU-2, Happy Valley MUR-A).
- hunts-201-58 (flats/hunts-201-58, 2026-12-05): narrow-frontage flag lots -- run 142 has only 2 greens under 30 ft of frontage (Washington County 1S107BC09100, 1S103BC01400; the Portland ones are no longer green); CDC 430-46 read (governs creating a flag lot; middle housing only owes the 15 ft pole, both lots have 25-30 ft): no false GREEN. Commercial / mixed-use greens outside Portland (34 lots, 10 zones) re-read: fixes in 9cca4ccb (Troutdale MU-2/MU-3 townhouse 25/acre, Cornelius 100 ft entrance-from-intersection in A-2/C-2/CR/GMU/LI/M-1, Happy Valley MUR-A minimum density). Portland scenic 's' already held (RESOURCE-PERMIT pdx_scenic). Lots banner (old item 4): amber, not red ("monthly source check has not run since 2026-09-20"); no RLIS promote needed for it.

Open:
1. 3,405 landlocked lots on open right-of-way were left out of the wide-road corner fix (toward green; its own change).
2. Overlays in the five cities with no independent layer (item 204).
3. Washington County CDC 430 (special use standards, incl. 430-46 flag lot) is not stored in flats/provenance/docs (read from the Municode PDF, publication 3090, 2026-12-05); store and cut it when Washington County is next fetched.
4. Portland CR is not in plan_district_unmeasured's zone list (portland.yaml ~L12537); no CR lot sits in a plan district today, so latent only.
