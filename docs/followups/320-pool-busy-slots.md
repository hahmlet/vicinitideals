# 320. Keep every scan slot working (half the pool sits idle on memory)

[Claude] [scan: NO -- speed only; every answer must stay identical]

Steph 2026-12-21: optimise the scan so usage can be spent. Widens 299.

## Measured 2026-12-21/22 (UTC)
- Busy slots, average over a run: rel24 19.9 of 29, rel25 13.7 of 29 (its last fifth 3-5), rel26 about 11 of 29
  at 7 h. The laptops ran 2 of 8 each at ~10% of 16 and 20 CPU threads, no swap or memory pressure.
- Every worker holds ~1.1 GB before it screens anything (its own copy of the inputs), so 8 idle slots take
  ~9 of a laptop's 14 GB; admission then has ~1.6 GB to give out.
- Booked against real peak (rel24+rel25, 77,276 lots; peaks include that ~1.1 GB): booked 1.5-2.0 GB -> 1.19 real;
  2.0-2.5 -> 1.23; 2.5-3.5 -> 1.24; 3.5-5 -> 1.28; 5-8 -> 1.50 (p99 6.22); over 8 -> 2.41 (max 10.93).
  A chunk is booked at its worst lot. Two lots in 77,276 passed their booking.
- A heavy chunk that cannot start holds back every heavy chunk behind it; lane trials on 137 make that worse.
- One lot in rel26 took 14.2 h last time, which sets the earliest finish however many slots work.
Stopgap: laptops at 5 slots from rel27.

## Lanes
pool-busy-320 (memory sharing, admission, giant lots); gate-speed-321 (test runner): DONE 48e2039f6, 52 -> 21 min; a pass now survives a bookkeeping rebase. Tests may run
in any order now, so a failure seen only in the gate may be an order dependency. Not done: runner memory 12 -> 16 GB,
`flats/fit/draw.py:_box_distance` speed-up (production, needs a bound).
