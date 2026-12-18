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

**FIRST READ, 2026-12-17 (first 11 h of rel20's bridge, the biggest lots; started 2026-12-16 14:44:56Z):**
- Ray killed 12 workers in 6 moments (137 8, laptop 3, predator 1; treehouse none, lowest 2.1 GB).
- 137 at 16:58:28Z, 6 of the 12: just-started workers of 166 MB each; something outside the pool held the memory.
  Not the rule's to solve (2.58 GB free at the last reading).
- The rule would have acted just before 3 moments, by only about 2 to 5 s: laptop 19:53:06, predator 20:00:47,
  137 19:55:59. It would have missed laptop 19:53:23 (1.04 GB, floor 1.0; one lot grew from 5 to 10.5 GB in 60 s)
  and 137 20:17:29 (2.4 GB free at the reading, past Ray's line within the second).
- It would also have acted about 15 more times on the predator in dips (0.95 to 1.7 GB) that passed with no kill;
  most are one stretch, 16:43 to 17:34Z, so fewer in truth.
- Room left idle, mean: 4.5 more workers on 137, 3.3 laptop, 2.7 predator, 1.9 treehouse. The gain is in the caps.
- So before merging: act on the TREND (free memory divided by its rate of fall), read faster once low, and be
  more patient above the floor.
- Trap: a worker's process title says nothing about whether it works (a meter call resets it). The recorder read it
  that way until 2026-12-17 03:53Z, so play earlier records with `--all-working`. From then: CPU use, every second
  (branch 18ac1c420). A copy of the first read's records: 137 `/root/pool_mem_277`.

**FULL READ, 2026-12-17 (the whole bridge, 16:32Z 12-16 to 22:12Z 12-17; records 137 `/root/pool_mem_full`,
results `replay_early.json` / `replay_late.json` there):**
- `worker_deaths` 13: 6 on 137 at 16:58Z from work outside the pool, 7 pool kills, all in the first ~4 h (heavy lots).
- To 03:53Z (5 s readings, 4/4/4 slots on the helpers): the rule would have acted 2 times on 137, 3 on the laptop,
  18 on the predator, catching 3 of the 7 kills by 2 to 5 s; the predator's 18 were dips to 0.95-1.7 GB that passed.
- 03:53Z to the end (1 s readings; 8/8/6 slots from 04:39Z): no dip under 2 GB on any machine (lowest: laptop 3.29,
  predator 3.56, treehouse 6.89, 137 10.61). But memory fell up to 2.09 GB in ONE second (laptop): a rule that reacts
  cannot beat Ray when a big lot loads. The cure is knowing a lot's memory before it starts: FOLLOWUPS 287.
- Idle room after the raise, mean: 137 6.9 more workers (cap 7 of 14), laptop 2.2, predator 2.1, treehouse 0.1.
- Recommendation to Steph (12-17): park this rule (branch kept), do 287, keep the raised helper slots.

**Left, in order (if Steph wants the rule on anyway):**
1. **Read the rel20 scan.** Unit `flats-memlog` on all four machines (started 2026-12-16 09:09Z, before the scan)
   writes `/root/pool_mem/<host>.jsonl`. When `/root/rel20_full/bridge.done` exists: copy the helpers'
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
