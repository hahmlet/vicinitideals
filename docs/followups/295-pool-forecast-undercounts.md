# 295. Pool finish forecast undercounted rel21b's work

**Status:** OPEN (offered to Steph 2026-12-18).

**What happened:** on rel21b's relaunch (12,096 lots, 13:56Z 12-18), the compute.ketch.media
forecast showed ~96 work-hours at 16:15Z (finish 11:40 AM PT), ~121 at 19:48Z (2:19 PM),
and ~170 at 00:23Z 12-19 (4:41 PM). The "this run vs last time" ratio moved 1.13× → 1.08× → 1.29×.

**Why it matters:** Steph reads the finish time; it slipped five hours across one run.

**Where:** scripts/pool/forecast.py (work-hours from /root/pool/lot_times.parquet scaled by
a ratio measured on the latest 2,000 lots), scripts/pool/dashboard.py.

**Suspects to check:**
- Lots with no book time fall back to an area estimate that may be far too low.
- The ratio is measured on the most recent lots; the heavy-first order makes it swing.
- The rel21b first run's fold (13,309 lots) may have replaced rel20 times for lots
  that are not in this run.

**Done when:** a replay of rel21b's progress from its parts and pool.jsonl shows the
forecast's total within ~10% of the actual from the first hour on, or the range is
honestly wide enough to hold it.
