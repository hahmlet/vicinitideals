# 670. Lots already made by a middle housing split may take only one home

**Tags:** [Claude] [scan: NO -- assign step]

Found 2026-12-31 by Read-46a: 2643 SE 115th (1S2E10AB -02601) is a parcel of a middle housing land division recorded in 2025. Portland allows one home on such a parcel (two only if an old duplex): PCC 33.253.040.A, `flats/provenance/docs/or/multnomah/portland/amended/ord192241.txt#L2952-L2957`. It came out GREEN. `flats/ingest/plats.py` looks for such plats for Washington County only.

**Do:** find every lot made by such a division in all three counties (plats since 2022, small sibling lots, missing county value); read each city's rule; test live GREENs and the new ones of rel45 and rel46; hold the true ones RED or YELLOW as the code says.
