# 243. 137 cleanup: old run copies (Someday)

**12-03: disk grown 120G -> 220G (Steph 12-02), so this is no longer urgent. Steph: "it'd be great to clean up old files, but that isn't a priority." Never while a bound runs. Mind the symlink trap below.**

243. [Claude] [Steph if the disk is grown] [scan: NO -- but a full disk kills a bound mid-run]
   **137 lot-analysis root disk at 7.1 GB free (Steph raised 2026-12-02).**

Measured 2026-12-02 (read-only `du -xsh`, rel16 bound running):

- `/root/code` 43 GB, of which `data/flats` 18 GB, `data/quadfit` 8.2 GB, and six old
  run copies at ~1.9 GB each: `quadfit_rel6`, `quadfit_rel7`, `quadfit_rel8`,
  `quadfit_demw`, `quadfit_2026-10-27_weekly`, `quadfit_rescreen_1110`.
- `/root/wt` 11 GB (worktrees per bound sha), `/root/foundation` 5.6 GB,
  `/root/bridge_cache` 4.4 GB, plus one-off run folders 0.6-2.4 GB each
  (`fd2_pass1`, `size_full`, `th_row3`, `rel14_bound`, `bridge_2026-10-27_weekly`,
  `rel14moves`, `bridge_rescreen_1110`, `bridge_rel7`).

**TRAP before deleting anything:** newer runs link INTO older folders. rel16's
`data/quadfit_rel16/s1_*.parquet` are symlinks to `quadfit_rel8/`, and its `--dem` is
`quadfit_rel11/raw`; `SRC16` links into `rel14_bound/sources/` and
`data/flats/sources/2026-11-10/`. A folder is safe only when no symlink anywhere under
/root resolves into it (`find /root -xtype l` after a dry run; or list every link
target first). Memory: keep `quadfit_demw` (weekly note) and one scan-run snapshot per
promote (137 backups note).

Options for Steph (plain terms):
1. **Clean up old run copies** -- likely 10-15 GB back, no cost; careful work because
   of the links above; never while a bound runs.
2. **Give 137 a bigger disk** -- if the house server's storage pool has room
   (check `zfs list rpool` on the host first); one setting, no downtime.

The compute pool (FOLLOWUPS 65) adds almost nothing on 137: parts and the cache stay
where they are today; the Debian file for the laptop (`/root/poolkey/bookworm.tar`,
121 MB) is deleted once the laptop has it.
