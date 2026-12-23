# 311. Portland house-zone lots s4 measured by midpoints: the code measures with a rectangle

[Claude] [scan: YES -- toward yellow/red, possible false GREEN]

## What
holds-batch-6 (12-19, flats/holds-batch-6 17b643e79, now in flats/rel26) added PCC
33.930.100.A's width rectangle (flats/geom/width_rectangle.py) only for Portland RF-R2.5 lots
s4 left unmeasured. Lots s4 DID measure use side midpoints, but the code measures with the
rectangle, which can only read narrower. A measured GREEN near 36 ft may fail the rectangle.

## Built 12-22 (cd4e1e0c5, in flats/rel27b)
2 GREEN to YELLOW (1S2E12DB  -03900, 1N1E21DD  -04900), 1 YELLOW to RED (1S2E02CD  -09300).
Left: Steph's two answers (sent via Duet 12-22), one lot each.
1. Through lot wide on one street only (1N1E13DC  -06400): assumed it passes.
2. Street bending round a lot (1N1E21DD  -04900): bend counted as two streets, measured from the short piece.
Remove this item once rel27 is live and both are answered.
