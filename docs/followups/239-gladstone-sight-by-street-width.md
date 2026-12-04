# 239. Gladstone clear-vision corner by street width (11-30, credit t3-glad-sight-row)

[Claude] [Steph: batch question after a measurement check] [scan: YES -- Y/R->G, holds every corner at the 40 ft leg today]

GMC 17.54.020(1) sizes the corner clear-vision leg by right-of-way width: 80 ft ROW -> 20 ft, 60 ft -> 30 ft,
"50' or less" -> 40 ft (data/flats/books/sight-manuals/gladstone/gmc-17.54-clear-vision.txt#L30-L39). The config
holds every corner at 40 ft, which is conservative and correct (gladstone.yaml#L2140-L2160).

To relax it, a lot needs a measured FULL right-of-way width. Today the screen measures only lot line to the mapped
centre line (flats/geom/dedication.py#L1034-L1050), and Gladstone isn't in dedication.LAYERS at all. Doubling
the half-width over-reads the street when the centre line is off-centre away from the lot, which could give a false
GREEN. The gap between lots across the street (flats/fit/fire_roads.py#L216-L242) over-reads where a park or school is
opposite.

Open: (1) which width measure is safe (a candidate is the lesser of the two, after a spot check against county ROW
lines); (2) a tolerance for "80'"/"60'"; (3) widths between rows -> the next narrower row's (larger) leg is the
conservative coordinator default; over 80 -> 20 ft. Build: add Gladstone to the measured layers, add a width->leg
table, pick legs in sight_triangle.corner_areas, then bound. Full report: data/flats/credit/out/t3-glad-sight-row.md.
