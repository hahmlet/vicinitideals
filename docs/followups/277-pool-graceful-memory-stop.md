# 277. Pool: set one piece of work aside when a machine stays under its memory reserve

**Tags:** [Claude] [scan: NO -- speed and robustness only; answers unchanged]

**Steph 2026-12-16:** fine with permanently reserving 1 to 2 GB on each machine; short dips into it are
allowed, and if it stays used up too long the pool should shut work down gracefully. (Read as: one
piece of work on that machine, not the whole scan.) Why it came up: slot caps are a blunt stand-in
for memory. With this in place the caps can go up to about the core count and memory decides.

**What exists (flats/rel20, 43beaada, `flats/ingest/pool.py`):**
- `MACHINE_RESERVE_GB = 2.0` is kept free when a chunk is STARTED, beside `batch.reserve_for`.
- `meter()` reports every 5 s what each slot holds, its machine's free memory and its chunk's progress.
- If running chunks grow past the estimate anyway, nothing steps in until Ray kills a worker at 95%
  full (about 0.7 GB left on a laptop). Ray's kill is abrupt, its pick need not be the one that grew,
  and the chunk's finished lots are redone (split in two halves).
- 2026-12-15, pool-laptop2 at 6 slots: 13.04 of 13.65 GB used; the six workers held 4.59, 2.90, 1.59,
  1.26, 0.92 and 0.84 GB, and Ray killed the 1.59 GB one. One big lot beside five others was enough.

**Build:**
1. In the driver, time how long each machine has been under its reserve (from `meter`). A dip shorter
   than a set time (start at 30 s) does nothing; below a hard floor (about 1 GB, above Ray's line) act at once.
2. Then ask ONE slot on that machine to stop between lots, hand back its finished lots, and requeue the
   rest. A lot that is itself the problem must be stopped mid-lot: end that worker and requeue the lot alone.
   Which slot: the one that frees enough for the least lost work; never the only one running.
3. Start nothing new there until the machine is back above the reserve, so it cannot thrash.
4. Log and count each set-aside (`pool.jsonl`, the report), apart from deaths.
5. Then raise the caps toward the core count, one machine at a time, and watch deaths and set-asides.

**Must not change:** answers, or the rule that a lot which fails alone stops the run loudly.

**Tests:** `flats/tests/test_pool.py` with `MeteredPool`: a short dip does nothing; a long one sets aside
exactly one chunk and keeps its finished lots; no restart until above the reserve; records identical to
an unconstrained run. Plus the real-Ray tests (`FLATS_POOL_RAY_TEST=1`).

**When:** between scans. The rel20 full re-screen keeps the code it starts with.
