# 269. Warn when a FLATS nightly job goes stale (renumbered from 268, which was also taken by OMs at volume; the branch keeps the old name)

[Claude] [scan: NO]

STATUS 12-13: LIVE on main de89f8fa3 (anonymous /api/flats/nightly-status + FLATS nightly line at session start and in the daily ci_local print; stale after 36 h) and 7958581a3 (honest User-Agent; the edge refused Python's default). Reads STALE until the 12-14 nightly; close when it reads ok. Root cause (String(80) overflow) fixed on main 1f432c242.

From 80 (e), lane flag-history-80e (2026-12-13): the nightly flag sync and the nightly check report failed silently
every night from run 124 (mid-November) to 2026-12-13 -- a String(80) column overflow -- and nobody saw it for a month.
Build: a staleness check (last successful flag sync / check report older than ~36 h, or older than the live run) that
surfaces where the coordinator sees it (SessionStart hook line like the daily CI line, and/or the compute dashboard).
Test: a stale timestamp raises the warning; a fresh one does not.

2026-12-15: nightly failed again, second cause: 'Future attached to a different loop' -- the Celery worker process had a pooled DB connection from an earlier task. Fix: app/tasks/fresh_pool.py around the nightly and the monthly source probe, regression test tests/tasks/test_flats_tasks_fresh_pool.py.
