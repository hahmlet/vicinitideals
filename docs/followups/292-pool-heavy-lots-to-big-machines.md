# 292. Pool: the heaviest lots go to the machines with the most memory

**Tags:** [Claude] [scan: NO -- speed and robustness only; answers unchanged] (offered 2026-12-18, Steph's idea)

**Status:** LIVE on main b49879860 (merged 323ddc2a6, deployed 2026-12-18): `pool.HOG_GB` 3.5, `--pool-hogs` (default the driver), and the pool's chunks cut for its offered slots (rel21b's 23-h first chunk; relaunched with --processes 29 at 13:56Z). Next: at the next pool launch Primary raises the laptops' slots (137 stays 7); read that run's busy slots and memory lows per machine, then close. Baseline (rel21b relaunch, first 2h19m, before 292): busy server 6.9/7, laptop 4.6/8, predator 2.45/8 (low 1.2 GB free, 7.3 GB-peak lots), treehouse 4.6/6. Was: APPROVED (Steph 2026-12-18: go if Primary agrees; Primary agreed 12-18). Build after rel21b's
first hours under 287. Version: memory-heavy lots (last peak > ~3 GB, or area estimate when unbooked) ONLY on
the main server (137, lends 7 -- Steph's standing number, unchanged); 137 joins the small lots when they
are done; then raise the laptops' slots.

**After Steph's 12-18 scan scope (Primary, measured on rel20's table; lane sleep-grey-293):** a full scan
drops to ~166,500 lots / 326 work-h. Over 3 GB: 65 lots / 6 h (1.8%); over 2 GB: 364 / 18 h; over 4 GB:
20 / 2 h. The 16-h lot (2N1E33D-00101) sleeps; the longest left is ~1.6 h. So the speed gain is small;
the value is reliability (rel20: 13 worker deaths) and more laptop slots. The 3-monthly sweep and big
wake-up scans still carry every hog -- 137 can lend more for those runs.

**Steph's question (2026-12-18):** big lots are memory-bound and small lots CPU-bound -- should the big
lots go to the main server and the small machines keep a balance that suits them?

**Today:** `flats/ingest/pool.py` `dispatch()` gives an idle slot on ANY machine the first waiting chunk
that `batch.choose` says fits that machine's free memory now. A heavy chunk therefore lands on whichever
idle machine has room at that moment, often a 16 GB laptop. Giants grow after they start, so this is where
rel20's 7 pool kills came from (all on laptops, early, heavy stretch), and it is why the laptops are lent
fewer slots than their cores (they must keep room free for a giant).

**Steph's version (2026-12-18):** big lots go ONLY to the main server; once it has finished them it
joins the small lots. Workable if "big" means memory-heavy, not slow. From the standing table (rel20,
443,786 lots, 715 work-h; peak includes the worker's ~1 GB base): peak > 2 GB = 1,141 lots, 81 h (11%);
peak > 3 GB = 247 lots, 42 h (6%); > 4 GB = 68 lots, 25 h (3%). The slowest 1% by time (4,438 lots, 38% of
work) are mostly NOT memory-heavy (529 over 2 GB), so they need no server. At ~a third of the pool's
slots the server clears the > 3 GB set early and joins the rest. One lot ran 959 min (16 h) -- it starts
first wherever it goes. Lots with no history fall back to the area estimate for the same test.

**Earlier sketch:** a soft preference, not a hard split. Chunks whose lots' last peak (287's `peak_mb`) is above a
threshold are offered first to the machines with the most memory (137, a future R720); a small machine
takes one only when it has clear room AND the big machines have a queue of heavy work. Then raise the
laptops' slots toward their core counts for the light lots.

**Why the split must be by memory, not time:** the slowest ~1% of lots are ~a third of a scan's work (FOLLOWUPS 46). If only 137
may take them, 137 must do a third of the work; at rel20b's 6 server slots of ~18 it cannot, and the run
would end waiting on 137 alone.

**Measure before building:** from rel21b's book and the run log -- how many heavy chunks ran on laptops,
how many kills, and how long the heavy stretch kept laptop cores idle. Pick the threshold from the
`peak_mb` distribution.

**Test:** a pool test with a fake two-machine backend (one big, one small): heavy chunks start on the big
machine while it has room; a heavy chunk goes to the small one only when the big one is full and the
small one has room; light chunks fill the small machine's slots.
