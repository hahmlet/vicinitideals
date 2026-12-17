# 283. Smaller scans, run around the clock (was: every night, 1 am to 11 am)

[Claude] [scan: NO -- scheduling and tooling]

**Steph 2026-12-16** (after asking why the rel20 full scan still takes ~2 days with three more machines):
"If we get this done well, I'm okay with testing more, but smaller scans. Run scans every night 1am - 11am, something like that."
Also: "add that figure to our compute.ketch.media dashboard: how many lots are being scanned."

Context: rel20 is a full scan (all ~440k lots) because ~30 changes plus a new lake layer reach nearly every lot, and each lot now
costs ~2x rel19 (more placement / parking / stair searches). Scoping today is hand-written per package (e.g. rel21-scope.py).

Plan:
1. 244(b) scope-by-reach first (the tool that works out which lots a change can touch, with a random control sample).
2. Then a nightly window, Pacific time 01:00-11:00: one scoped scan per night of whatever is built and gated; it must finish or
   stop cleanly by 11:00 (resume next night from the answer cache), and leave the laptops free in the day.
3. Full re-screens stay for data refreshes and as the periodic check on scoping (cadence to propose to Steph after a few nights).
4. Dashboard (pool session owns compute.ketch.media): lots in the current scan, done so far, and why (full or scoped, reasons).
   Asked of the pool session 2026-12-16.

Open: which nights the laptops are free (assume every night unless Steph says otherwise).

**Steph 2026-12-16, later the same evening (supersedes the window):** "scanning can run 24/7 ... really it's whatever allows most efficiency in
scanning without blocking other unrelated work." So: no nightly window. Keep the pool busy around the clock; the goal is that no release waits
on a scan that has nothing to do with it. Ideas to weigh once 244(b) is in: small scoped scans per package instead of one big chained one;
build packages off the live run, not off each other, so their scans don't queue behind one another; split the pool so a small urgent scan
is not stuck behind a long one. Dashboard lot count is LIVE (pool session, flats/dash-lots 22064edee); scope.json format agreed:
<out>/scope.json {"lots", "kind", "reasons"}.
