# 531. Townhouse doors that see a street only across their own parking

[Claude] [scan: YES -- toward YELLOW]

**Status:** BUILDING 2026-12-25, branch flats/doors-across-court-531, cut from flats/rel32 (8cff4443).

Found reading rel32: 1S113DB01400 and 1S135AD00100 (Washington County R-5) are GREEN though the only door wall with a
street ahead looks at it 58 to 70 ft off, across the lot's own parking court. Ruling (coordinator call)
2026-12-23-doors-face-a-street-across-their-own-yard. Lead: most townhouse rows carry no distance limit in
flats/ingest/quadfit.py, so the ground between is never asked about.

To do: sweep every GREEN for it, hold those in rel32, fix the cause, trial.
