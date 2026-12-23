# 331. A foot-wide strip owned by someone else lies between a lot and the street

[Claude] [scan: YES -- toward yellow/red, up to 8 GREENs] Status: BUILT f1b6d1c3, in flats/rel29 (not live).

**What:** false-green round 8 (Multnomah, 50 lots: 49 right, 1 wrong) found a new
kind. `1N1E15AC  -07700` passes as a corner, but a County-owned lot 0.4 to 1.2 ft
wide lies along its whole Dekum side. `Lot Analysis/quadfit/s4_edges.py`
(`_street_touch`) samples 2 ft outside the line and steps over it.
20 of 6,527 greens touch such a strip; 8 use the line across it.
- Off the plan (4): `1N1E15AC  -07700`, `1S2E11BD  -02400`, `1S2E14DB  -06600`, `1S2E10CB  -05400`.
- Re-screen, probably still green (4): `1N2E25CC  -05800`, `1S2E01BA  -01600`, `1S2E20DA  -05600`, `1S3E06CD  -02800`.

**Until Steph rules:** the cautious side, a line with another owner's land between
it and the street is not a street line (coordinator call).
**Question for Steph (queued):** does the lot count as facing that street, with a
note to clear the strip, or not until it is cleared?

Report: `../vicinitideals-worktrees/fg8-rate-mult.md`.
