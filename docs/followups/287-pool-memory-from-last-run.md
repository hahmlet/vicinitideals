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

**Status:** offered to Steph 2026-12-17 with the 277 result.
