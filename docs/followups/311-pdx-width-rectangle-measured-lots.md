# 311. Portland house-zone lots s4 measured by midpoints: the code measures with a rectangle

[Claude] [scan: YES -- toward yellow/red, possible false GREEN]

## What
holds-batch-6 (12-19, flats/holds-batch-6 17b643e79, now in flats/rel26) added PCC
33.930.100.A's width rectangle (flats/geom/width_rectangle.py) only for Portland RF-R2.5 lots
s4 left unmeasured. Lots s4 DID measure use side midpoints, but the code measures with the
rectangle, which can only read narrower. A measured GREEN near 36 ft may fail the rectangle.

## Next
Count Portland RF-R2.5 GREENs (and YELLOWs) whose measured width is within a few feet of 36,
run the rectangle on them, and if any fail, apply the rectangle to measured lots too
(down-only for GREEN). Hand-off: ../vicinitideals-worktrees/holds-batch-6.handoff.md.
