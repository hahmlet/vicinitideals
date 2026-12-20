# 299. Pool: an idle slot holds ~0.95 GB, so extra slots can starve a machine

**Status:** OPEN (found 2026-12-20 on rel23).

**What happened:** on rel23 the laptop (pool-laptop, WSL ~14 GB) was launched at 10 slots
instead of 8, on my recommendation. Each Ray worker holds ~0.93-1.05 GB resident
even when idle (inputs loaded at setup). With 10 workers the laptop had ~9.5 GB held by idle workers
and ~3.6 GB available, so admission (free − 2 GB machine reserve − reserve floor) let
only one chunk run. From 00:35Z it averaged 1.0 of 10 working (22 batches an hour against
predator's 269). Under rel22 at 8 slots it ran ~6 of 8. Predator's Ray offered only 8
slots, so its 10 changed nothing.

**Fix options (decide when built):**
- The pool grows a slot on a machine only while its free memory, after the slots it already
  has, still leaves room for a typical chunk; or it retires idle slots that admission keeps
  holding back for a long time.
- At least: docs/ops/compute-pool.md says laptop slots stay at 8, and why.

**Until then:** laptops at 8 slots (told Primary 2026-12-20).

**Done when:** a test where a machine's idle slots fill its memory shows the pool keeps
working slots, not idle ones; and the next laptop run averages ≥ 6 working.
