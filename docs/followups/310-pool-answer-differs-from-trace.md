# 310. Pool scan answer differs from a direct re-run of the same lot

[Claude] [scan: NO -- correctness of scans; false-GREEN risk unknown]

## What
In the rel24 scoped scan (12-20), control lot 1N128CD08400 (Washington County) came back
RED FOUNDATION_STAIR_ROOM from the pool (machine pool-laptop2). Re-running the lot directly
gives YELLOW STREET_RANK_UNKNOWN under both the old code (e30ba863) and the new (f008fc85),
on 137 and on pool-laptop2 itself, alone and after the 60 lots its pool worker ran before it.
History of the lot: GREEN rel1-rel10d, RED rel14-rel20b (live), YELLOW rel21b-rel23, RED in
the rel24 pool run. The reach check called it a scope miss (exit 2); it was not a code move,
so rel24 was spliced by hand with a note (scan-queue.md, 12-21).

## Why it matters
If the same lot can get two answers from the same code, other lots can too, in either
direction -- including toward GREEN. The control sample (6,080 lots) caught 1, so the rate
is low, but the cause is unknown.

## Where to look
- The difference must be in what the pool run handed the worker, not the code: rows built by
  the 37,722-lot run with `--cache /root/rel24/bridge_cache` vs rows built for one lot
  (/root/cm24/prep.py, rows.pkl). Compare the two rows for this lot field by field
  (street rank / corner inputs first -- the lot is a corner lot that works off one street and
  misses off the other, `_rank_unknown` in flats/ingest/quadfit.py).
- Then the worker's earlier lots (it ran 1,952; only the last 60 were replayed).
- Trace kit on 137: /root/cm24/ (prep.py, prep2.py, tr2.py, chunk.txt), /root/rd22fix/tr.py.

## Done when
The cause is named and fixed, or shown to be harmless, with a test.
