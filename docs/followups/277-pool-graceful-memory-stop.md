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

**Status 2026-12-16: BUILT 8f14c4c93 on `flats/pool-reserve-277`** (on top of rel20 43beaada; Steph: build
it, then check whether it would have changed the next big scan). `test_pool.py` 45/45 on the ci-runner with
the real-Ray tests on. Not in the rel20 scan, which keeps the code it started with. The rule itself is
rule 6 of `docs/ops/compute-pool.md` on the branch.

**Left, in order:**
1. **Read the rel20 scan.** Unit `flats-memlog` on all four machines (started 2026-12-16 09:09Z, before the scan)
   writes `/root/pool_mem/<host>.jsonl` every 5 s. When `/root/rel20_full/bridge.done` exists: copy the helpers'
   files to 137 and run `scripts/pool/replay_memory.py` from the branch, with `--since` the bridge's start and
   `--cores` per machine. It says: dips let pass, dips acted in, how long before Ray's kill line, kills, the
   fastest fall, and how many more workers would have fitted. Compare with `worker_deaths` in `new/meta.json`.
2. **Tune** the numbers from that (30 s, 2 GB, the floor of about 1 GB). Known weak spot: memory is read every 5 s,
   so a machine falling faster than about 0.07 GB/s from the floor reaches Ray's line first; the replay's
   `fastest_fall_gb_per_s` says whether real lots do that. If so, raise the floor or act on the trend.
3. **Prove** answers with the rule firing: a scope already screened, on the pool with a high reserve so that it
   fires often, must come back SAME (`proof.py`).
4. Full gate, merge, then raise the slot caps toward the core count one machine at a time. Stop the recorder
   (`systemctl stop flats-memlog`) when it is no longer wanted.

**Must not change:** answers, or the rule that a lot which fails alone stops the run loudly.

**When:** steps 2 to 4 between scans.
