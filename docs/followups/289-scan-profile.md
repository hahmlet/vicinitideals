# 289. Where does a lot's scan time go? (profile before any rewrite)

**Status:** speed-ups 95b8ce455 and 3dc252402 LIVE (run 150); six more in flats/rel29 (b27e6681f). The profiling targets below are not recorded as done. [Claude]

Steph asked about converting the project to Rust (2026-12-18). Coordinator advice: no whole-project conversion. First measure where the
screen's time goes on a sample of costly and typical lots (Python's own loops vs the geometry/raster libraries, which are already
compiled C/C++), using the standing per-lot times (/root/pool/lot_times.parquet, FU286) to pick the sample. If one or two hot spots
dominate (likely candidates: placement searches that re-run the whole screen per position, raster reads), speed those up in place
(better algorithm first, a compiled add-on module only if needed), proving identical answers on the sample. Cost: ~1 hour of one
worker on the PC; no 137 time needed beyond reading files.

**12-18 measured (rel20 per-lot times, 443,786 lots, 715 CPU-h; script /root/bigl*.py on 137):**
- Slow is not big. The slowest 1% of lots (4,437, over 69 s each) take 37.7% of the time, but their median size is 0.27 acre and 45% are under 0.25 acre. Lots of 3 acres or more are 0.54% of lots and 10.3% of the time. Lots of 1 acre or more are 2.0% of lots and 18.9% of the time.
- Where the time ends up: 80% goes to lots that end RED, 19% YELLOW, 0.8% GREEN. The slowest 1% is 77% red, 22% yellow and 16 green lots. The layout search keeps trying placements on lots that end red.
- Beaverton is 4.9% of lots and 19.4% of the time (4x). Portland is 40% of lots and 50% of the time.
- One lot, 2N1E33D-00101 (1.3 acres), took 16.0 h. A single lot cannot be split, so it sets a floor under any scan's finish. rel21 adds a per-lot cap (1,500 s seen in rel21-run). Check what colour a capped lot gets; it must take the cautious answer.
- Profiling targets, in order:
  1. An early stop for a RED that no placement can change, for example a use not allowed or a lot area under the minimum. It can only cause wrong reds, never a false green, if the reason is truly placement-free. Steph 12-18 wants red lots to carry all their reasons eventually, so the stop must still record every placement-free reason.
  2. Why Beaverton costs 4x.
  3. The 16 h lot.
