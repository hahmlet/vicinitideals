# 286. Scan finish-time forecast (Steph 2026-12-17: "Do we have a way of better estimating scan run time?")

**Status:** asked of the pool session (owns compute.ketch.media) 2026-12-17.

**Today:** finish times are guessed from parts done per hour, extrapolated. The bridge screens costliest lots first, so
early in a run that guess is far too pessimistic, and it swings when the pool changes size. rel20: "early Friday" said at
04:41Z 12-17; the run will end about 23:00-00:00Z 12-17.

**What already exists:** each run's cost book (`<run>/bridge_cache/book.parquet`: TLID, acres, seconds, peak_mb) holds what
every lot cost. It is per run folder: a new run starts with an empty book, so the book never feeds a forecast.

**Measured 12-17 on rel20 (scripts /root/eta.py, /root/eta2.py on 137):** rel19's book = 387 CPU-h for 443,002 lots;
rel20 costs 1.90x rel19 on the 352,467 lots both screened; the pool delivered a steady ~30 booked CPU-h per hour over the last
3/6/12 h (29 slots). Start-of-run forecast with this method: 734 CPU-h / 30 = ~24 h (actual ~30 h: the pool had fewer slots
for its first ~12 h).

**Build:** forecast = (sum of the previous full run's booked seconds for the lots in this scan's list x cost ratio, measured on
the lots done so far, starting at 1.0 until ~2,000 lots are done; area estimate for lots no book holds) / pool throughput
(booked CPU-h per hour over the last hour, or the slot count x a per-machine rate before that). Show "estimated finish" with a
range on the dashboard, updated as the run goes. Works for scoped scans too (same list). Optional: seed a new run's book from the
previous run's so the bridge's own ordering is right from the first chunk.

**Must not change:** answers, ordering beyond the seed, the pool's memory rules.
