# 320. Keep every scan slot working (half the pool sits idle on memory)

[Claude] [scan: NO -- speed only; every answer must stay identical]

LIVE (run 150): pool-busy-320 721f5a013 (not 6777eb09a, which could kill a worker); test gate 52 -> 21 min 48e2039f6.

Left: sharing one loaded copy of the inputs (off by default, being checked); runner memory 12 -> 16 GB; `flats/fit/draw.py:_box_distance` speed-up (production, needs a bound).
