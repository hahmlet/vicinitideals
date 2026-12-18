# 289. Where does a lot's scan time go? (profile before any rewrite)

**Status:** offered to Steph 2026-12-18, waiting on a yes. [Claude]

Steph asked about converting the project to Rust (2026-12-18). Coordinator advice: no whole-project conversion. First measure where the
screen's time goes on a sample of costly and typical lots (Python's own loops vs the geometry/raster libraries, which are already
compiled C/C++), using the standing per-lot times (/root/pool/lot_times.parquet, FU286) to pick the sample. If one or two hot spots
dominate (likely candidates: placement searches that re-run the whole screen per position, raster reads), speed those up in place
(better algorithm first, a compiled add-on module only if needed), proving identical answers on the sample. Cost: ~1 hour of one
worker on the PC; no 137 time needed beyond reading files.
