# 265. Pool: laptops idle at ~50% memory (memory double count in the pool's scheduler)

[Claude] [scan: NO -- speed only, answers unchanged]

**What Steph saw (2026-12-13, rel19 full re-screen):** both laptops sit at about half their memory,
with 2 of their 6 slots screening and the rest waiting. Each laptop still matched the server's
batches per hour.

**Why:** `flats/ingest/pool.py` `run_pool.dispatch()` builds `InFlight(chunk.need, 0.0, ...)` for the
chunks running on a machine: it does not know what each slot already holds, so `choose()` counts each
running chunk's whole estimated need as still to come, on top of `free_gb` (taken after the machine's
last finished chunk), which already excludes what those slots hold. Running memory is counted
twice. On top of that comes the reserve (up to 3 GB with heavy chunks in flight). Early in a
costliest-first scan, every chunk is heavy, so the laptops hold their chunks back. The server
looks fuller in the same way, but it has 32 GB. FOLLOWUPS 244 (merged into rel17) left this fix to
the pool session.

**The fix:** slots report their own RSS, and the driver takes it as `InFlight.rss`, as the local
loop's `dispatch()` already does with `w.rss`. A slot reports it with each `done` and `ready`
event. While a chunk runs, use the last report: either a heartbeat call on the actor, or a small
timed refresh of `free_gb` plus each slot's RSS. Keep `reserve_for()` as it is.

**Must not change:** answers. Only which slot starts which chunk when changes, so the answer cache
and proof are unaffected. Still run `test_pool` with `FLATS_POOL_RAY_TEST=1`, plus a short pool run
on a scope with heavy chunks, and watch the laptops for worker deaths (out of memory): a death
costs time, never an answer.

**When:** between scans. The running scan keeps the code it started with (a code change mid-scan
would make it redo every finished chunk). Steph 2026-12-13: fix it for the next scan.

**Status:** BUILT edd431b85 on flats/pool-rss-265. Pool tests pass, including both real-Ray tests on the
ci-runner (a busy slot answers `meter` before its chunk ends). It packs into the rel20 bound; the
Primary was told. Watch the first pool run for worker deaths on the laptops (none expected:
the reserve is unchanged).
