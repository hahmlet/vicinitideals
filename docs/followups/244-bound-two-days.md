# 244. A bound must not take two days

**Status (run 150):** (a), (b) 8dc3bf1c3, (c), (e) bb104a646 are LIVE. Load-speed proof and the reach recorder check both passed (../vicinitideals-worktrees/rel21-run.handoff.md). Left: one traced full scan then `reach collect` (not recorded as done); (d) is item 283.

[Claude] [scan: YES -- proof run, every answer must come out identical] Steph 12-04: "its unacceptable to lose 2 days
due to a scan, we gotta figure that out."

**What happened (rel16, 12-02 to 12-04):**
- The trial died on a flag-key bug, which lost about 5 h. The guard test is now in 49b0f6805.
- The main pass covered 162,557 lots: every live green/yellow lot, the whole rel14 scope, and reds with matching reasons.
  It runs at about 5,000 lots/h on 16 workers, so the pass alone is roughly 30 h.
- **The tail stalled.** From about 01:00Z on 12-04, 21 heavy chunks ran ONE AT A TIME. The parent quadfit process held
  10 GB, 15 idle workers held about 1 GB each, and MemAvailable was about 3 GB, so `batch.choose()` would start no other
  heavy chunk. That pace was about 1 chunk/h, roughly 20 h more. The runner was told to restart from the answer cache
  with fewer workers.

**Causes, by size:**
1. **Scope too wide.** About 160k lots are re-screened when a release's rules can only reach a fraction of them. The
   rel14 scope (140k) is carried forward whole, and the trial moved only 462 of 7,000 lots.
2. **Memory-starved tail.** Idle workers keep their memory, and the parent keeps 10 GB of inputs that it hands out row by
   row.
3. **One machine.** 137 has 16 threads and 32 GB, and 16 workers is one worker per thread at the memory limit.

**Fixes to weigh (proof run for each; answers must be byte-identical):**
- (a) **Tail fix, small.** When no chunk can start for memory, retire idle workers to free their memory, or give the
  last chunks to fewer, bigger workers. Shrink the parent: drop the in-memory frame once rows are dealt, or stream them.
  Likely cuts the tail from hours to minutes.
- (b) **Scope by reach.** Each lane names the fields, zones and places its change can touch, and the bound screens only
  lots where any of those apply, plus a random control sample to catch misses. That needs a reach map per lane. The
  risk is a missed lot, which the control sample and the weekly full re-screen catch.
- (c) **More machines.** FOLLOWUPS 65, the home pool (laptop now, others later). It's already built; it waits for its
  proof run after rel16.
- (d) **Releases smaller and more often**, so each bound is small.

Coordinator recommendation: (a) first, because it's cheap and safe and fixes today's stall. Then (c), whose proof run is
queued right after rel16. Then (b), the big win, which needs design. Start (a) as soon as rel16 releases (it touches
flats/ingest/batch.py; no bound runs while it is built).

**12-04 relaunch (8 workers, from the cache):** reused 157,848 of 159,048 lots, with 1,200 left in 63 chunks. Even with
12 GB available, mostly ONE worker stayed busy (load about 1.7), and a worker was OOM-killed on an 8.6-acre lot.
"0 of them costed from the book": the lot book had no entries for these lots. The book is probably saved only at the
end of a run, so a killed run loses the measured costs, and every estimate falls back to area. Points for (a):
- save the book as each chunk finishes;
- let `choose()`'s reserve shrink when nothing else is in flight;
- log why a chunk is held ("waiting: need X GB, have Y").

**(b) BUILT 2026-12-16** on `flats/scope-by-reach` 8dc3bf1c3 (91108676c + 8dc3bf1c3, off rel21 151672f2e; hand-off
`../vicinitideals-worktrees/scope-by-reach.handoff.md`, proof files `scope-by-reach.proof/`). The tool maps a diff of two commits to lots:
rules and config by place and zone, code by the statements each lot ran (recorder, `FLATS_TRACE=1`, +6% time), inputs by row marks.
Replay on 712 local lots over three real packages: 0 misses. It does NOT shrink a package that edits the screen's main path (rel19,
rel20, rel21's placement-search and red-leftovers all do): it says `full`, correctly, since 65.7% of stored rows differed across rel19.
New for hand-written scopes (`--declared-lots`): every GREEN lot re-screened (6,616), a 3,000/6,000-lot control sample, and
`reach check` exits 2 "SCOPE MISS" on any control move. Waits on: full gate + merge; on 137 after rel20 a recorder check (2,000 lots
with/without trace, lots.parquet identical) and one traced full scan with a fresh cache, then `reach collect`. Steph's three answers
(recorder on, hand scope vs full, two-week full scans) asked 12-16.

**Steph 2026-12-17 answers:** (1) main-path packages: hand scope + safety net (green guard, control sample, `reach check`), not a
full scan; (2) recorder ON for the next full scan; (3) full re-screen stays every two weeks (monthly only after three clean full scans).
Full gate on 8dc3bf1c3 started 12-17 (`../vicinitideals-worktrees/scope-by-reach-gate.log`). Dashboard reads `<scope dir>/scan.txt`
+ scope.json (pool session, flats/dash-scope 292b6c26d): pass the bridge `<scope dir>/scan.txt` directly.
