# 510. The ground under every lot is read about 4 ft from its true place

**Tags:** [Claude] [scan: YES -- false GREEN: 84, of which 70 live]

**Status:** NEW 12-24, confirmed twice (../vicinitideals-worktrees/ground-510.offset.md); 84 GREENs held by flats/rel29c, the fix goes in rel31; lane ground-shift-510 RUNNING.

The lidar tiles are right; the code's step from the lot grid to the tile grid is wrong by 3.7 ft west and 2.0 ft north. Places: flats/fit/slope.py, flats/foundation/terrain.py, flats/ingest/inputs_held.py, scripts/flats_trace_flood_edge.py (so the traced flood edges are 4 ft off too), scripts/flats_west_linn_steep_banks.py, Lot Analysis/quadfit/s5o_overlays.py. Read the tiles as EPSG:3740, then add E 0.24, N 0.49 ft; relabelling to 6339 does not fix it. Falls: ground-510.falls.txt; flood edges: ground-510.edge-falls.txt. Needs slope rebuilt for every lot and about 59,000 lots screened again.
