# 287. Pool: a new scan knows each lot's memory from the last scan

**Tags:** [Claude] [scan: NO -- speed and robustness only; answers unchanged]

**Why (FOLLOWUPS 277 full read, 2026-12-17):** a machine's free memory can fall 1.6 to 2.1 GB in one
second when a big lot loads (rel20, 1 s readings: laptop 2.09 GB/s, predator 1.63). No rule that watches
memory and reacts can beat Ray's kill at that speed. The defence is when a chunk is STARTED: the pool admits
a chunk on its lots' expected peak (`batch.need_gb`), which is the run's own book or else the lot's area.
A new run folder's book is empty, so the first hours of every scan (the biggest lots, dealt first) start on
area guesses. That is when rel20's laptops dipped under 1 GB at only 4 slots (30 and 70 dips) and when all
7 of its pool kills happened. After the heavy lots, at 8/8/6 slots, no machine went under 3.29 GB.

**Build:** the standing lot times (FOLLOWUPS 286, `batch.LotTimes`, `/root/pool/lot_times.parquet`) also
keep each lot's last peak (`peak_mb`, own basis only); `need_gb` falls back to it where the run's book holds
none, before area. Open question: peaks across code versions (rel19 to rel20 seconds moved 1.3x to 2.4x;
peaks not yet compared). Compare rel19's and rel20's books' peaks first; if they move much, take the
standing peak times a margin. Then raise the helper slot caps (laptop 8, predator 8, treehouse 6 ran
rel20's second half with no dips).

**Must not change:** answers; the memory rules themselves (only what they are fed).

**Status:** LIVE on main f8b4c0fcb (2026-12-18; built a43d955ab; 286 landed first as bf30a0ca2). Next: read rel21b's first hours -- worker kills and free-memory dips per machine against rel20 (13 deaths, 7 pool kills) -- then `systemctl stop flats-memlog` on all four machines.
raised slots (helpers lend laptop 14, predator 8, treehouse 6 from 12-17 22:40Z). BUILT a43d955ab on
`flats/lot-memory-287` (branched from flats/lot-times-286): `LotTimes` keeps `peak_mb`; `LotBook.peak_gb` falls
back to it x `STANDING_PEAK_MARGIN` 1.15; a lot timed without a peak keeps its old one. Peaks compared first
(rel19 -> rel20: none grew by half; p99 1.10x over 4 GB, 1.27x under 1 GB). Live `/root/pool/lot_times.parquet`
carries rel20's peaks. Left: gate and merge after 286; then read rel21's first hours (kills, dips) against rel20's.
