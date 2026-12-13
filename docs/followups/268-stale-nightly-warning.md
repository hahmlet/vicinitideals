# 268. Warn when a FLATS nightly job goes stale

[Claude] [scan: NO]

From 80 (e), lane flag-history-80e (2026-12-13): the nightly flag sync and the nightly check report failed silently
every night from run 124 (mid-November) to 2026-12-13 -- a String(80) column overflow -- and nobody saw it for a month.
Build: a staleness check (last successful flag sync / check report older than ~36 h, or older than the live run) that
surfaces where the coordinator sees it (SessionStart hook line like the daily CI line, and/or the compute dashboard).
Test: a stale timestamp raises the warning; a fresh one does not.
