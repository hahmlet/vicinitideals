"""A near miss, measured again on a finer grid (FOLLOWUPS 334).

:mod:`flats.fit.raster` rounds every length against the lot, and one fit rounds
several of them, so its half-foot grid can call a fit short by more than the
half foot one rounding costs. On the depth of a court behind a building three
of them add up: the grid's lines start at the envelope's own extreme, so the
front line and the rear line each lose up to a cell, and the court's run past
the envelope is rounded up to whole cells again. The width asked for is rounded
up too, which costs depth on a lot that narrows.

So the miss it reports is never too small, and may be a foot and a half too
large. Where a finer grid could turn it into a
fit, the search is made again on one. The finer grid rounds the same way, and
the plan drawn, routed and checked afterwards is the one it found.
"""

from __future__ import annotations

from flats.fit.raster import GRID_FT

#: The finer grid's cell: an inch and a half.
FINE_FT = GRID_FT / 4

#: The largest miss worth measuring again, in feet: the foot at which a miss
#: is RED (rulings.yaml ``2026-10-02-near-miss-one-foot-red``) and the foot and
#: a half three half-foot roundings can add to one. Of 1,600 plans short by up
#: to 8 ft (661 lots, 2026-12-23), the finer grid cured none from further out.
WITHIN_FT = 1.0 + 3 * GRID_FT
