# Refreshing the county map copy (FLATS)

Last updated: 2026-09-19 (HUMAN_TODO 20, decided A)

## 1. What this is

The FLATS screen reads its own dated copy of the county map — every taxlot in
Multnomah and Clackamas, the zoning layers, the overlays, sewer, streets — and
that copy lives in the app's database as `flats.lots` under a `flats.snapshots`
row. **Nothing updates it by itself.** A refresh is taken by hand, lands beside
the copy in use as a *candidate*, and is shown only after someone says
**promote**. Until then the Lots pages show the copy in use exactly as before,
and the candidate is reachable by `?run=<id>` for comparison.

The one automated piece is a monthly check that *reads* the county's services
and compares them with what the copy in use was taken from. It can only warn.
Every warning is computed from database rows, never from a live request, so a
dead service or a dead analysis box cannot silence it: red on the Lots pages
means "you should know", and the grey footer line that names the copy is always
there so the *absence* of a warning is visible too.

The page for all of this is **County copy** (`/flats/refresh`).

## 2. When

| Trigger | What |
|---|---|
| Each RLIS quarterly release, about two weeks after it lands | Full refresh. Metro's release is named in the footer (`2026_08` today); the next are expected Nov 2026, Feb, May, Aug. Two weeks lets Metro's own corrections land first. |
| The banner turns red or amber | Read §7; a refresh is usually the fix. |
| A rules change that needs re-screening anyway | Refresh on that rules commit, so data and rules move together and the drift report can tell them apart. |
| Steph asks | — |
| 3rd of every month, 09:00 (Celery beat); any later morning if that one did not complete | The probe only. It writes one `flats.probes` row; it downloads nothing and changes nothing. |
| The probe says `new_release` on a `transit_*` layer | Re-measure the distance to transit (§4d). TriMet's stops change a few times a year. |

A copy older than 120 days turns the banner red on its own.

## 3. Who

The agent runs every step below. Steph reads one page (§5) and says promote —
or the agent does, on the standing word:

> **"Me, when clean; you, when warned."** (Steph, 2026-09-19)

A clean gate (every row on the County copy page quiet) may be promoted by the
agent, recorded as `promoted_by = "agent, standing word 2026-09-19"`. Anything
with a warning waits for Steph, who promotes it from the page with a written
reason that the row keeps, or asks for the cause to be fixed first. The first
promotion under this word was the September copy, 2026-09-20 11:29 UTC (snapshot
3, run 10), once every zone code on the map had been ruled.

**Amended 2026-09-22 (HUMAN_TODO 22, Steph: _"when a city invents a zone code,
only those lots sit while the rest go live"_).** One row warns without holding
the copy back: `new_zones`, a zone code nobody has ruled on. The gate reads
clean with it standing, the agent promotes on the standing word and rules on
the code within the week; only that code's lots sit meanwhile, screening
`unknown / ZONE_NOT_ENCODED` — "a new zone code, under evaluation", never green
and never red — and the Lots-page banner names the code, its city and its lot
count in amber until it is ruled. The page prints such a row amber with **warn**
instead of red with **!**; `flats_promote.py status` prints `??` instead of
`!!`; the loader's gate line says `clean (warned, not held: new_zones)`. In
code: `flats.ingest.checks.WARN_ONLY`; `tripped()` reports every finding,
`blocking()` is what the promotion reads. Every other row still waits for
Steph. Registry
fixes (a moved service, a renamed field) are the agent's job; the *meaning* of
a change the agent cannot tell from the data goes to `docs/HUMAN_TODO.md`.

## 4. The steps

Machines: **137** is the analysis box (LXC, `/root/code/vicinitideals`, the
`.venv`; reached by the Proxmox MCP `ssh_exec` only); **114** runs the app
(`/root/stacks/vicinitideals`, the `api` container). Files hop 137 → 114 by
`scp` (137 holds a key for 114). Long jobs on 137 run under
`nohup setsid bash /root/x.sh > /root/x.log 2>&1 < /dev/null &` and are read
back from their log; `PYTHONIOENCODING=utf-8` on every FLATS command there.
Never `git stash -u` on 137: `data/` is untracked and a stash drop discards it.

Durations are from the first real run (2026-09-18/19, 453,782 taxlots).

| # | Step | Where | Command | Takes | Done when |
|---|---|---|---|---|---|
| 1 | Pull the code | 137 | `git pull` (the refresh runs on the rules commit that is live) | 1 min | `git log -1` matches production |
| 2 | Acquire | 137 | `PYTHONIOENCODING=utf-8 .venv/bin/python -m flats.ingest.acquire` (today's date; `--keys …` to re-fetch some) | ~25 min (RLIS ZIP) + ~10 min (ArcGIS) | `data/flats/sources/<date>/manifest.json`; every dataset `acquired`/`present`/`deferred`/`retired`, none `refused`/`failed`, no `unfetched_ids` |
| 3 | Read the manifest | 137 | `.venv/bin/python -m flats.ingest.acquire --show <date>` | — | Any `refused` / `failed` → fix `flats/config/pipeline.yaml` (§8-A), re-run step 2 for those keys |
| 4 | Delta | 137 | `python -m flats.ingest.delta --prev data/flats/sources/<prev>/rlis_taxlots.geojson --new data/flats/sources/<date>/rlis_taxlots.geojson --change-log data/flats/sources/<date>/rlis_taxlot_change.geojson --out data/flats/deltas/<date>` | ~10 s classify after ~5 min load | `changes.csv.gz`, `summary.json`, `report.md`; numbers in the ranges of §5 |
| 5 | Stage quadfit's raw files from the snapshot | 137 | `python scripts/flats_stage_quadfit_raw.py --snapshot <date>` | 1 min | `data/quadfit_<date>/raw/` with `SOURCE.json` |
| 6 | Measure (quadfit s1–s7) | 137 | `QUADFIT_DATA_DIR=data/quadfit_<date> python "Lot Analysis/quadfit/run_all.py" --force` | ~50 min | `EXIT 0`; `data/quadfit_<date>/summary.md` |
| 7 | Normalize every lot | 137 | `python -m flats.ingest.normalize --snapshot <date>` | ~5 min | `data/flats/normalized/<date>/` with `new_zones.json` (unruled codes) and `summary.json` (`ruled_zones` by outcome) |
| 7b | Institutional land (FOLLOWUPS 47) | 137 | `python -m flats.ingest.institutional --lots data/flats/normalized/<date>/lots.parquet --sources data/flats/sources/<date> --out data/flats/institutional/<date>` -- needs `osm_land_use` (an OpenStreetMap extract through Overpass; the public interpreter sheds load and acquire retries a 504 four times -- a dataset `failed` with "cut the answer short" is re-run with `--keys osm_land_use`, never skipped) and `rlis_orca` | ~5 min | `institutional.json`: lots taken by category; schools, parks, hospitals, utilities, rail... are RED and never scanned (Steph 2026-10-06), churches and charities still screened |
| 7c | Cemeteries (FOLLOWUPS 347) | 137 | `python -m flats.ingest.cemetery --orca data/flats/sources/<date>/rlis_orca.geojson --orca-release <Metro's release> --out data/flats/cemeteries/<date>`, then point `layer` of `flats/config/cemetery.yaml` at it and commit both -- assign reads the committed layer on every run | ~1 min | `cemeteries.json`: every source kept some; assign's summary counts the cemetery lots and the ones held |
| 7d | Shop ground (FOLLOWUPS 543) | any | `python -m flats.ingest.retail_land --out data/flats/retail_land/<date>`, then point `layer` and `marks` of `flats/config/retail_land.yaml` at it and commit all of it -- the pull writes the outlines and the single shops, and assign reads both on every run | ~2 min | `retail_land.json`: about 2,100 outlines kept; `shop_marks.json`: about 19,800 marks; assign's summary counts the lots held |
| 7e | Car trades and fuel tanks (FOLLOWUPS 621) | any | `python -m flats.ingest.car_trade --out data/flats/car_trade/<date>`, then point `layer` of `flats/config/car_trade.yaml` at it and commit both -- a GREEN on either list with no row under `looked:` there goes YELLOW at assign, so look at the new ones first, on old aerials too | ~5 s | `car_trade.json`: about 1,500 county car trades, 4,900 tank records, 570 tank sites; assign's summary counts the lots held |
| 8 | Screen (the bridge) | 137 | `python -m flats.ingest.quadfit --s4 data/quadfit_<date>/s4_lots.parquet --s5o data/quadfit_<date>/s5o_lots.parquet --results data/quadfit_<date>/lots_results.csv --institutional data/flats/institutional/<date> --out /root/bridge_<date> --processes 16 --chunk-size 250 --cache /root/bridge_cache` -- `--institutional` leaves those lots out of the scan and assign answers them RED from the path the bridge's `meta.json` names (or `assign --institutional`). Without it the bridge reads the land itself from `--sources` (the lots it screens only); with neither it refuses to run -- those lots are out of EVERY scan, a partial or a test included | **~7 h** for 290k lots on 12 cores (2 counties); 16.3 h for 418k (3 counties). 137 has 16 cores / 32 GB since 2026-10-02. Since FOLLOWUPS 46 the biggest lots run first, so the run no longer ends on a few slow giants. If the run dies, re-launch the same command: the cache keeps every finished chunk, so it resumes (since FOLLOWUPS 48 the bridge keeps one in `bridge_cache` beside `--out` unasked; `--no-cache` turns it off). `timings.parquet` gives seconds and memory per lot | `lots.parquet` + `meta.json` in the run dir |
| 9 | Assign (measured + unmeasured → one run) | 137 | `python -m flats.ingest.assign --normalized data/flats/normalized/<date> --bridge /root/bridge_<date> --quadfit-dir data/quadfit_<date> --occupancy /root/occ_build/occupancy_<date>/occupancy.csv.gz --out /root/assign_<date>` | ~5 min | `summary.md` with the funnel; "measured by quadfit but not land" (condominium units quadfit's s1 keeps -- 2,001 in September) is normal, "measured but not in the snapshot's lot table (kept)" should be 0 -- a number there is a lot normalize lost for no named reason. It stops first when the lot table was not written with today's rules (a city or zone encoded since, FOLLOWUPS 356): run step 7 again into a new folder. Check before a scan with `python -m flats.ingest.lot_table --normalized <dir>` |
| 9b | The city's own lot map (FOLLOWUPS 562) | 137 or any | `python -m flats.ingest.city_outline --assign /root/assign_<date> --normalized data/flats/normalized/<date>`, commit `flats/config/city_outline.csv`, then run step 9 again. Portland's map is ahead of the region's quarterly copy: a lot it has cut or dropped since is held until it is measured again. Run it before every release that turns lots GREEN too, not only at a refresh | ~3 min (75 calls) | the file is rewritten whole; it says how many lots were asked and how many moved; assign's summary counts the ones held |
| 9c | Buildings over two lots (FOLLOWUPS 632), every release | 137 | the FLATS gate of [release-checklist.md](release-checklist.md): run the finder on the new assign, read each new pair, commit, assign again | ~5 min and the reading | the finder's last line: pairs found, in the file already, and the new ones by name |
| 10 | Export the bundle | 137 | `python scripts/flats_load_bridge.py export --run-dir /root/assign_<date> --out /root/bundle_<date>` | ~5 min | `lots.csv.gz`, `results.csv.gz`, `run.json` (`status: candidate`) |
| 11 | Copy to 114 | 137 | `scp -r /root/bundle_<date> root@<vm114>:/root/stacks/vicinitideals/data/flats/bridge/<date>`; also `data/flats/sources/<date>/manifest.json` → `/root/stacks/vicinitideals/data/flats/sources/<date>/` and `data/flats/deltas/<date>/` → `…/data/flats/deltas/<date>/` | 2 min | files present under `/app/data/flats/…` in the container |
| 12 | Register the copy | 114 | `docker compose run --rm api python scripts/flats_snapshot.py register --manifest /app/data/flats/sources/<date>/manifest.json --host 137 --status candidate` | 1 s | `flats_snapshot.py list` shows it `candidate`; note its id `N` |
| 13 | Load the delta | 114 | `docker compose run --rm api python scripts/flats_load_bridge.py load-changes --changes /app/data/flats/deltas/<date>/changes.csv.gz --from <prev id> --to N` then `flats_snapshot.py report --snapshot N --section delta --summary /app/data/flats/deltas/<date>/summary.json` | 1 min | `report.delta` on the row |
| 14 | Load the candidate | 114 | `docker compose run --rm api python scripts/flats_load_bridge.py load --bundle /app/data/flats/bridge/<date> --snapshot N --dry-run`, then without `--dry-run` | ~10 min each | a new `flats.runs` row `candidate`; `checks` written on the snapshot |
| 15 | Vacuum | 114 | `psql … -c "VACUUM (FULL, ANALYZE) flats.lots"` then `psql … -c "VACUUM (FULL, ANALYZE) flats.lot_results"` -- one statement per call: psql runs a multi-statement `-c` as one transaction and VACUUM refuses to run inside one | ~5 min | space back (each copy ≈ 1.2 GB) |
| 16 | Drift | 114 | `docker compose run --rm api python scripts/flats_promote.py drift --from-run <run in use> --to-run <candidate run> --out /app/data/flats/reports/<date>/drift.md` | 1 min | `report.drift` on the row; the County copy page shows it |
| 17 | Read the gate | 114 / browser | `flats_promote.py status`, or `/flats/refresh` | — | every row `ok` or `??` (warn only: a zone code nobody has ruled on) → agent promotes; any `!!` → Steph reads §5 |
| 18 | Promote | 114 or browser | `flats_promote.py promote --snapshot N --by "agent, standing word 2026-09-19"` (clean) / the **Promote** button, or `--by Steph --override "…"` (warned) | 1 s | the Lots pages default to the new run; the previous copy is `retired` and still reachable by `?run=` |
| 19 | Prune, next quarter | 114 | `flats_promote.py prune --dry-run`, then real, then step 15 again | ~5 min | the database holds the copy in use, the one before it, and any candidates |

Steps 5–10 (with transit, §4d) run on 137 as one supervised chain,
`scripts/flats_weekly_chain.py` (FOLLOWUPS 48), so the seven-hour bridge is
not babysat and a crash costs minutes, not the night. Launch it from a plain
shell, never from a script that already holds the lock:

```
cd /root/code/vicinitideals && nohup flock -o /root/heavy.lock   .venv/bin/python scripts/flats_weekly_chain.py --snapshot <date> --sha <the commit>     --dem-from data/quadfit_demw/raw --snapshot-date <ground date>     --transit-reuse data/flats/transit/<last>/distances.parquet     --audit-against /root/bridge_spliced_<tag in use>     --occupancy /root/occ_build/occupancy_<date>/occupancy.csv.gz     --status-to root@<vm114>:/root/weekly137/status.txt --app-host root@<vm114>   > /root/weekly_chain.log 2>&1 < /dev/null &
```

- **It refuses in seconds** when the checkout is not at `--sha` or has
  uncommitted changes, a dataset `pipeline.yaml` names is not in the
  snapshot (it prints the acquire line that fetches them -- the 2026-10-01
  copy lacked 15), the curb or institutional-land datasets or the elevation
  tiles are missing, a street-class map road dedication reads is missing
  or not `acquired`/`present` (`street_class_washington`,
  `street_class_oregon_city`,
  `street_class_milwaukie`, `street_class_tigard` and the `rlis_streets`
  centrelines -- FOLLOWUPS 67/77/81: the bridge does not fail without one, it gives every
  street line that map ranks the deepest distance, a whole city screened
  at the worst case; re-fetch with `--keys <key>`), the elevation tiles leave a measured lot on no model
  (checked against the newest `data/quadfit_*/s4_lots.parquet`, and again
  against the run's own lots before the bridge -- FOLLOWUPS 75: the
  2026-10-12 weekly ran on the July tiles, which stop east of Cornelius,
  and finished clean with 469 Cornelius lots unable to read their slope),
  or 137 has under 10 GB free or 114 under 5 GB (a weekly
  writes ~3.5 GB on 137). `--preflight-only` checks and prints every step's
  command. A dataset fetched under an older `pipeline.yaml` entry is only a
  note: a re-screen reads the ground the copy in use was measured from (the
  10-07 copy, which screened clean, held 71).
- **Re-launch the same line after anything.** Each finished step leaves
  `~/weekly_<tag>/<step>.done` and is skipped; the bridge resumes from
  `/root/bridge_cache`. Steps finished at another commit are refused until
  `--from STEP` says which step the change touches: that step and every
  later one run again, and the earlier ones are kept for the new commit.
- **It checks what a kept step left** before the step that reads it, and
  stops with `REFUSED before <step>` naming the fix: the bridge wants an
  `ovl_<key>` column in `s5o_lots.parquet` for every overlay in quadfit's
  `overlays.yaml` (`--from quadfit`), and the institutional and assign steps
  want every county-roll column FOLLOWUPS 59 reads in the lot table
  (`--from normalize`). A missing column used to read as "nothing here", a
  false GREEN with nothing said: the 10-07 weekly's s5o, and the `/root/zg/Qn`
  splice base cut from it, lack the ten `*_site` water flags (FOLLOWUPS 50).
- **It restarts what died for a passing reason**, up to 3 tries: a step
  killed by a signal (the OOM killer), a bridge lot that killed its worker
  twice (again on half the processes, never under 2), or a step whose
  processes used no CPU for 20 minutes (a hang; a giant lot burns CPU the
  whole time it writes nothing). It ends only the step's own process group.
  Any other failure stops the chain at once: the same code fails the same
  way.
- **Watch it** in `~/weekly_<tag>/status.txt`, copied to 114 every 2 min:
  the step and try, memory, the kernel's OOM-kill count, the bridge's parts
  and the log's tail. Its last line is `WEEKLY CHAIN DONE` or `GAVE UP at
  <step>`. Each step's output is in `~/weekly_<tag>/<step>.log`.
- **Its last step is the splice audit** (§4c; FOLLOWUPS 124): this run
  against `--audit-against`, the spliced bridge in use, written to
  `~/audit_<tag>/audit.md`. `--audit-against` is required; read the report
  before promoting.

Loading, drift and promotion stay by hand (steps 11–18, §4b R3–R7).

### 4b. A re-screen of the copy in use

When the rules or the screen changed and the ground did not -- a zone ruled,
a use gate added, a drawing fixed in s6s -- the copy is not refreshed; it is
screened again, and the result is a **candidate run on the current copy**
that goes through the same gate and can be undone the same way. The run the
Lots pages show is never overwritten in place: the loader refuses to load
onto any run that is not a `candidate`. The weekly full re-screen runs R1–R2
as `scripts/flats_weekly_chain.py` (§4, under the step table).

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| R1 | Re-run what changed | 137 | rules: `normalize` + `assign` (steps 7, 9) into a fresh `/root/assign_<date>_<tag>`; a quadfit drawing only: nothing -- export reads `lots_results.csv` from the quadfit dir the assign dir's `meta.json` names | a fresh assign dir, or the same one with new quadfit columns |
| R1b | Buildings over two lots | 137 | step 9c, on the new assign, before the export | as step 9c |
| R2 | Export as a NEW run | 137 | `python scripts/flats_load_bridge.py export --run-dir /root/assign_<date>_<tag> --out /root/bundle_<date>_<tag>` -- **without** `--source-id`, so `run.json` carries a new source id, and without `--code-version` / `--rules-version` (the bundle names the checkout it was screened on; the exporter also stamps `screen_version`, a hash of the screen's own files) | `run.json` with `status: candidate` and a `screen_version` |
| R3 | Copy to 114 | 137 | as step 11, into `data/flats/bridge/<date>_<tag>` | files under `/app/data/flats/bridge/…` |
| R4 | Load onto the current copy, once | PC | `HOST=<server> TAG=<tag> OLD=<run in use> COLOURS=green=N,yellow=N,red=N bash scripts/flats_release_load.sh <folder with the release's files>` -- disk, checksums, one load with every check inside it, vacuum (see "One load" below the table). By hand, on 114: `docker compose run --rm --name flats-load-once -T api python scripts/flats_load_once.py --help`, then `VACUUM (ANALYZE) flats.lot_results` | `ALL PASSED: run N may be promoted`; run N is a `candidate` on the current snapshot (`flats_promote.py status` shows "re-screen waiting: run N"). `NOTHING LOADED` with the reasons: the database is as it was. The lot rows are upserted in place -- the copy's lot table is one table, so once saved the re-screen's facts show on each lot at once, before the promote |
| R5 | Drift | -- | made inside R4 and stored on the copy; the page is `<folder>/<tag>.ship/drift.md` (on 114 `data/flats/reports/<tag>/`) | `report.drift` on the copy names `to_run: N` (the copy's own promotion report moves to `drift_earlier`); "Both runs read the same copy" in the report: the ground explains nothing, every move is `rules`, `code` (the screen's files changed) or `unexplained` |
| R6 | Read the gate | 114 / browser | `flats_promote.py status`, or the "A re-screen is waiting" section on the copy's card at `/flats/refresh` | eight rows (the six loader checks, `no_drift`, `verdict_drift`; no delta row -- the delta is the copy's) all `ok` → agent promotes; a `??` (warn only, a zone code nobody has ruled on) still lets the agent promote; any `!!` → Steph |
| R7 | Promote the run | 114 or browser | `flats_promote.py promote --run N --by "agent, standing word 2026-09-19"` (clean) / the **Promote — make run N what the Lots pages show** button, or `--by Steph --override "…"` (warned) | run N `complete` and the Lots pages' default; the run it replaced stays `complete`, reachable by `?run=`, and the card offers **Put run M back** |
| R8 | Prune superseded runs | 114 | `flats_promote.py prune-runs` (a dry run by default), then `prune-runs --write`, then VACUUM as step 15, `VACUUM (ANALYZE) flats.lot_works_as, flats.lot_best, flats.lot_flags` | the newest three complete runs keep their results (Steph, 2026-10-01: "keep the last 3" -- a run is ~0.9 GB and 21 of them filled VM 114's disk); older runs are `retired`, gone from `?run=`, their drift reports kept on the copy; the lookup rows ("Works as", best colours and filter flags) of every dropped run are cleared in batches |

**One load (FOLLOWUPS 574, 2026-12-28).** `scripts/flats_load_once.py` writes
the bundle in one transaction and asks everything of the unsaved rows; any miss
undoes all of it. Where each check is made:

| Check | Before | Now |
|---|---|---|
| Disk, bundle checksums | release chain, before the load | same, `flats_release_load.sh` |
| The run in use is the one the moves were counted against | read by a person in `status` | before writing, and again before saving |
| This bundle is not loaded already; no other load is running | nowhere ("never start it twice") | before writing |
| The run is a candidate, the copy the one in use | read by a person | before writing |
| Rows, lots, verdicts and colours equal the export's counts; no result without a lot; outlines sound | both loads | in the transaction |
| Gate: blocks AND warnings empty | release chain, on both loads' reports | in the transaction |
| Fresh statistics on the Lots page's tables | second load | in the transaction, `lot_results` too |
| Drift: unexplained 0 | after the second load was saved | in the transaction |
| Moves: number and fingerprint | after the second load was saved | in the transaction |
| GREEN / YELLOW / RED totals | read by a person after the promote | in the transaction (from the bundle's own count before writing, when it has one design) |
| Hold list: every lot there, none GREEN | after the second load was saved | in the transaction |

- Pages keep working: they read the old rows until the load is saved. It holds
  its own rows of `lots` and `lot_prices` until then, so nothing else may write
  those, and vacuum waits; no reader does. Do not deploy, migrate or prune beside it.
- Killed, or its connection gone: undone within seconds (`docker kill
  flats-load-once` cancels one). The space it wrote is dead until the next
  vacuum, as after a dry run.
- A lot row the bundle repeats byte for byte is not written again, so
  `lots.updated_run_id` names the run that last CHANGED the lot. Prices,
  results and the lookup tables are written for every lot.
  `--rewrite-all-lots` writes every lot row too.
- After a miss the rows are gone; `report.json`, `drift.md` and `moves.csv` in
  the reports folder say what they held. To look at such a run in the database,
  use the old way.
- The old way: `flats_load_bridge.py load --bundle ... --snapshot N --dry-run`,
  the same without `--dry-run`, VACUUM as step 15 **before opening a Lots page**
  (2026-09-28, run 35: pages down ~30 min), then `flats_promote.py drift
  --from-run <run in use> --to-run N`, then the fingerprint and the hold list by
  hand. A new county copy (step 14) is always loaded this way.

First run under this section: run 12, 2026-09-22 (the neighbour-zone
measurement 4b25df09 + the envelope-carve fix cfc8c033, screened over
seven hours on 137): gate clean on the eight rows, 289 of 576,062 answers
moved, all attributed to `rules` (both versions changed; run 10 carried no
`screen_version`, so the split between rules and code was read by hand
from the lots -- every move was the carve fix, +10/+15 ft on tier-C lots
and -5 ft on Wood Village LR), 0 unexplained; promoted by the agent on
the standing word at 10:30 UTC. That is the normal shape of a same-copy
drift: a few hundred moves that the commits between the two runs explain
lot by lot, and none they do not.

### 4c. A partial re-screen (only the lots a change can move)

A full re-screen takes about seven hours. A change that can only move some
lots -- one city, a few zones, a named list of lots -- declares that
**scope** and re-screens only those, spliced into the last run
(`flats/ingest/splice.py`; Steph, 2026-09-25). Everything from assign on is
§4b unchanged: the spliced directory is a whole county.

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| P1 | Screen the scope | 137 | the bridge line from the last full run with `--out /root/bridge_<tag>` plus the scope: `--jurisdiction "Wood Village"`, `--zone "Wood Village:TC"` (the city is part of the name), `--tlid 32E05D  01204` or `--tlid-file lots.txt`, repeatable | `meta.json` names the scope; minutes, not hours |
| P2 | Splice | 137 | `python -m flats.ingest.splice splice --base <bridge of the run in use> --partial /root/bridge_<tag> --out /root/bridge_spliced_<tag> --change "<commit>: <what, and its scope>"` | "spliced N lots into M"; a `FULL RE-SCREEN DUE` line means the next re-screen is a full one |
| P3 | assign → promote | 137 / 114 | §4b R1–R7 with `--bridge /root/bridge_spliced_<tag>` | the drift reads only lots inside the scope |

The spliced directory is the next splice's `--base` (they chain; the
lineage in `meta.json`, carried into the run's `params`, lists every change
since the last full run). The splice refuses a sampled run, a base that is
itself a partial run, or two runs measured from different quadfit files.

**A scope is a claim, so full re-screens stay.** A full re-screen is due
after 10 partial runs or 14 days since the last full one, whichever comes
first -- and never more than ONCE EVERY TWO WEEKS (Steph 2026-10-29,
FOLLOWUPS 124; it was once a week from 2026-10-02 -- a three-county full
run is ~16 h, and two weeks of splices audit cleanly); changes merged in between wait for it or
go out as a partial, and every batch of merged changes that says "all" (geometry, the fit,
the engine) goes into one. The weekly chain's last step audits it (§4, under the step table);
by hand, before promoting it:

`python -m flats.ingest.splice audit --spliced <the spliced bridge in use> --full /root/bridge_<full tag> --out /root/audit_<tag>`

`audit.md` splits every move into **in scope** (a lot a partial run
re-screened: the full run disagrees with it, which only a later change or a
bug explains -- read each) and **out of scope** (a lot no partial run
touched: some change in the batch reached further than it said, e.g. a
Troutdale lot moved by a "Wood Village only" change). Out-of-scope moves are
**accepted as known unknowns**, attributed to the batch of changes the
report lists, and recorded with the promotion -- they do not block it, and
nobody has to name the one change that caused each (Steph, 2026-09-25).

### 4d. Distance to transit (once per transit release)

Every lot's distance to transit -- nearest MAX / Streetcar / WES station,
nearest MAX station, nearest stop, nearest Frequent Service line -- is
measured once and kept in a file the bridge joins on TLID
(`flats/geom/transit.py`, `flats/ingest/transit.py`; Steph, 2026-09-30: _"we
don't need to re-run transit distance every single time"_). It is not a
stage of the screen. It is re-measured when the transit changes: the monthly
probe reports `new_release` on a `transit_*` key when TriMet's data was
edited after the copy was taken.

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| T1 | Acquire the three layers | 137 | `python -m flats.ingest.acquire --snapshot <date> --keys transit_rail_stations transit_stops transit_routes` | all three `acquired` in the manifest, with a `data_edited` date |
| T2 | Measure | 137 | `python -m flats.ingest.transit --lots data/flats/normalized/<date>/lots.parquet --sources data/flats/sources/<date> --out data/flats/transit/<date> --reuse data/flats/transit/<prev>/distances.parquet` | seconds; `distances.json` names the `transit_version` and how many lots were `reused` / `measured`. Same version as `<prev>` = a republish, nothing moved |
| T3 | Screen with it | 137 | every bridge run (step 8, P1) adds `--transit data/flats/transit/<date>/distances.parquet`; assign carries it in `meta.json` and the export reads it from there (or `export --transit …`) | `meta.json` names the file; the bundle's lots carry `facts.transit` |

The normalized table is every lot of the copy, measured by quadfit or not,
so every lot page can show its distances and whether the state parking
reform's transit reach covers it (OAR 660-012-0440: 3/4 mile of rail, 1/2
mile of a frequent line). Shown, not screened (Steph, 2026-09-30: _"show it,
don't screen it"_) -- the pod parks four either way.

A bridge run **without** `--transit` leaves every lot unmeasured, and a
standard banded on a distance (Hillsboro's and Beaverton's station
communities) then screens its lots `unknown`, never green or red. A lot
fabric refresh alone needs T2 only (it re-measures the lots whose shape
changed). The station distance carries 100 ft of doubt (the station is a
point mid-platform), so a lot that close to a band's edge is also `unknown`.

### What stands on the lot (FOLLOWUPS 125) -- a label, never a colour

Each lot's vacant / teardown candidate / house / larger / unclear label comes
from Metro RLIS's Building Footprint Database cut against the copy's lots,
with the roll's building value beside it (`flats/ingest/occupancy.py`). Like
transit it is not a stage of the screen and moves no colour (ruling
2026-10-14-existing-buildings-stay-green); it is rebuilt after each copy is
loaded, or when the footprint layer has moved (the fetch's `data_last_edit`).

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| O1 | Fetch the footprints | anywhere with the internet | `python scripts/flats_lot_occupancy.py fetch --out data/flats/footprints/<date>` (a new, empty directory; ~5 min, ~60 MB) | `meta.json` `written` within a few of `server_count` (features with no geometry are skipped) |
| O2 | Build | 137 (or a laptop with the lot table) | `python scripts/flats_lot_occupancy.py build --footprints data/flats/footprints/<date> --lots data/flats/normalized/<snapshot date>/lots.parquet --out data/flats/occupancy/<snapshot date>` | ~7 min for the three counties; `summary.json` labels and disagreements per county and city; `disagreements.csv.gz` lists the lots |
| O3 | Load | 114 api container | copy the build directory to `/root/stacks/vicinitideals/data/flats/occupancy/<snapshot date>`, then `docker compose run --rm api python scripts/flats_lot_occupancy.py load --build /app/data/flats/occupancy/<snapshot date> --snapshot <flats.snapshots id> [--dry-run]` | `written` equals the snapshot's lot count less `file_rows_without_a_lot`; the Lots page's "What stands there" filter answers |

### New homes on the cities' permits (FOLLOWUPS 635) -- never a colour

Portland and Oregon City publish every building permit on an open map. The copy
in `data/flats/new_homes/permits_<date>.csv.gz` holds the new homes and main
buildings since 2019, and the load puts each on its lot: by the lot number and by
the house number and street, because each alone misses some, with the newest
revision's address first (the first filing keeps the old lot after a division).
It says so on the lot page, takes the lot out of "vacant" once building has begun,
and gives the Lots page its "New homes on permits" filter. No scan is needed.

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| N1 | Copy the permits (monthly, or before a buying round) | anywhere with the internet | `python scripts/flats_new_home_permits.py fetch` (~2 min), then commit the new file | the counts it prints are a little above the last copy's |
| N2 | Load (after N1, and after each new county copy) | 114 api container | `docker compose run --rm api python scripts/flats_new_home_permits.py load --snapshot <flats.snapshots id> [--dry-run] [--matches <file>]` (~1 min) | `written` equals `lots`; the filter answers |
| N3 | Read what is new on GREEN lots | the `--matches` file | the permit's words and the city's newest aerials, then a row in `reads.csv` for one on the wrong lot or no new home | N2 again |

### What each lot costs (FOLLOWUPS 636) -- never a colour

The copy's roll holds one account a lot and lags the county, so the price per home is
filled from the county's newest figures as well (`flats/ingest/county_accounts.py`).
P3 comes last: it reads what O3 and N2 wrote.

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| P1 | Fetch every county account (monthly, and after the October roll is out) | anywhere with the internet | `python scripts/flats_county_accounts.py fetch` (~5 min, 8 MB, into `data/flats/county_accounts/`, not committed) | about 283,000 lots in Multnomah, 164,000 in Clackamas, 201,000 in Washington |
| P2 | Load | 114 api container | copy the file to `/root/stacks/vicinitideals/data/flats/county_accounts/`, then `docker compose run --rm api python scripts/flats_county_accounts.py load --file /app/data/flats/county_accounts/<date>.csv.gz [--dry-run]` (~15 s) | it stops by itself if a county came back short |
| P3 | Work the prices out again | 114 api container | `docker compose run --rm api python scripts/flats_backfill_lot_prices.py --snapshot <flats.snapshots id> [--dry-run]` (~1 to 2 min) | `written` equals `lots`; the counts under `unknown` are near the last run's |

### Church land, sleeping reds and lots on hold (FOLLOWUPS 293) -- never a colour

Church land is a tag read off OpenStreetMap's places of worship
(`flats/ingest/church.py`): worship outlines on at least the institutional
layer's `min_share` of the lot, or a place of worship (a point, or an
outline's own point) standing on it. Churches are not institutional land
(Steph 2026-10-06) and stay screened. Two kinds of lot are left out of the
scan lists (`flats/ingest/sleep.py`), each keeping its last answer through the
splice: a **sleeping red** (every design RED, the fit deciding, missing by
more than 10 ft, no GREEN anywhere), which wakes when a change reaches its
place, zone, a declared list or its own row or input; and a lot **on hold**
(an acre or more, occupancy `larger`, not church land: "On hold: wants a
multi-building plan"), which only the sweep screens. A lot GREEN anywhere is
never left out. The sweep (`--sweep`) ignores both and is owed every 91 days.
With no church reading nothing is put on hold.

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| C1 | Fetch | anywhere with the internet | `python -m flats.ingest.acquire --keys osm_worship --snapshot <date>` into the copy's sources | `osm_worship.geojson` in the manifest |
| C2 | Read | 137 | `python -m flats.ingest.church --lots data/flats/normalized/<snapshot>/lots.parquet --sources <sources dir> --out data/flats/church/<snapshot>` | `church.json` `by_how` and `by_county` |
| C3 | Assign | 137 | the assign's usual command plus `--church data/flats/church/<snapshot>` | `meta.json` `assign.church_lots` |
| C4 | Scan list | 137 | partial: `python -m flats.ingest.reach scope ... [--sweep]`; full: `python -m flats.ingest.reach full --assign <last assign> --out <dir> [--sweep]`, then the bridge with `--asleep <dir>/asleep.txt` | `scope.json` `asleep`: `slept`, `woke`, `on_hold_skipped` |
| C5 | Splice | 137 | `python -m flats.ingest.splice ...` as usual: a bridge run with `--asleep` carries the sleepers' base rows | lineage `asleep_kept` equals the `asleep.txt` lots in the base |
| C6 | Load | 114 api container | copy the reading to `/root/stacks/vicinitideals/data/flats/church/<snapshot>`, then `docker compose run --rm api python scripts/flats_lot_church.py load --church /app/data/flats/church/<snapshot> --snapshot <flats.snapshots id> [--dry-run]` | `written` plus `file_rows_without_a_lot` equals the reading's rows; the Lots page's "Only church land" and "Only on hold" filters answer |

### The type of owner (FOLLOWUPS 620) -- a filter, never a colour

Churches, nonprofits and public owners, off the county's records, by type and
never by name (`flats/config/owner_types.yaml`). Not a stage of the screen.

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| O1 | Redraw | anywhere with the internet, about 5 minutes | `python scripts/flats_owner_types.py fetch`, then set `retrieved` in the config and commit | `lots` near the last count (21,174 on 2026-12-31) |
| O2 | Load | 114 api container, once per county copy | `docker compose run --rm api python scripts/flats_owner_types.py load --snapshot <flats.snapshots id> [--dry-run]` | `written` near `listed`; the Lots page's filter shows no "not loaded" note |

### The soil under the lot (FOLLOWUPS 196) -- a note, never a colour

Each lot's USDA NRCS soil survey (SSURGO) map units, with square feet and share,
their components and the values the note reads (`flats/ingest/soil.py`). Not a
stage of the screen; it moves no colour, adds no reason and holds no flag. The
source is NRCS's state GeoPackage on its public soils share
(https://nrcs.app.box.com/v/soils -> SSURGO -> SQLite SSURGO (Geopackages) ->
States -> `SQLite_SSURGO_OR.7z`, ~820 MB; the October 2026 file was published
2026-10-01 and holds OR051 Multnomah (saverest 09/08/2026), OR610 Clackamas
(09/08/2026), OR067 Washington (09/08/2026) and the three National Forest /
reservation areas at the county edges). Soil Data Access serves the same tables;
the state file lacks the building ratings' limiting reasons and
`nationalmusym`, which the `sda` step fills when that service answers. Rebuild
after each copy is loaded (lot ids are per snapshot), or when NRCS publishes a
new annual refresh (each area's `saverest` in `meta.json`).

| # | Step | Where | Command | Done when |
|---|---|---|---|---|
| S1 | Download | 137 | `curl -L -o data/flats/soil/download_<date>/SQLite_SSURGO_OR.7z "https://nrcs.app.box.com/index.php?rm=box_download_shared_file&vanity_name=soils&file_id=f_2514029586635"` (a new, empty directory), then unpack with `py7zr` (`/root/soil_tools`) | `SQLite_SSURGO_OR.gpkg` (~3 GB) and `_ReadMe.txt` (its publication date) |
| S2 | Extract | 137 | `python scripts/flats_lot_soil.py extract --gpkg <...>/SQLite_SSURGO_OR.gpkg --published <ReadMe date> --out data/flats/soil/extract_<date>` | ~10 s; `meta.json` lists every survey area with `saverest`, 807 map units, 1,926 components, 0 unreadable polygons |
| S2b | Fill from Soil Data Access (optional) | anywhere with the internet | `python scripts/flats_lot_soil.py sda --extract data/flats/soil/extract_<date>` | `meta.json` `sda_fill.reasons_filled` above 0; then reload with `load --tables-only` |
| S3 | Build | 137 | `python scripts/flats_lot_soil.py build --extract data/flats/soil/extract_<date> --lots data/flats/normalized/<snapshot>/lots.parquet --out data/flats/soil/build_<snapshot> --processes 10` | ~20 s for 587,815 lots; `summary.json` `largest_sum_gap_share` under 0.005 |
| S4 | Load | 114 api container | copy the build directory to `/root/stacks/vicinitideals/data/flats/soil/<name>`, then `docker compose run --rm api python scripts/flats_lot_soil.py load --build /app/data/flats/soil/<name> --snapshot <flats.snapshots id> [--colour green] [--dry-run]` | `--colour green`: `lots_written` equals `lots_in_colour`; without it `lots_with_soil_in_snapshot` equals `lots_in_snapshot`; the lot page's "Soil (USDA survey)" block answers |

**Filling the lot pages without a re-screen** (first done 2026-09-30, run
48): copy the assign dir of the run in use under a new name (`cp -a
/root/assign_<tag> /root/assign_<tag>_transit` -- the new path is a new
`source_id`, so the load makes a new run instead of refusing the complete
one), export it with `--transit <distances.parquet>` and the run in use's own
`--code-version` / `--rules-version` / `--screen-version` (from its
`run.json`: the answers ARE that run's), then R4-R7. The drift must read 0
moves with the same three versions on both sides; run 48 did (400,032 lots,
213,011 within the reform's reach). Measuring every lot took ~10 min on 137
(T2 without `--reuse`).

A `code` move in a same-copy drift is read from `screen_version` when both
runs carry one: the screen's own files changed between the exports. Two runs
with the same `screen_version` and a different `code_version` that still
move a verdict are `unexplained` -- a commit outside the screen moved an
answer, which is a bug.

### 4e. Adding a county (Washington, 2026-10-01)

A county joins as a full refresh (§4 steps 2-18) on the commit that switches
it on. What is different:

- **The registry.** Its jurisdictions `true` in `flats/config/pipeline.yaml`,
  its county path added to the `serves` of every regional dataset (RLIS
  taxlots, streets and change list, ORCA, UGB, Metro's three resource layers,
  FEMA with the county's DFIRM id in the where clause, the DEM bbox), and
  one zoning dataset per city. A city publishing its zoning on two layers is
  one dataset with `parts:` (King City: layer 1 plus Kingston Terrace on
  layer 4); acquire writes both into one file with the part's zone name
  copied into the dataset's `zone_field`, and the probe counts across both.
- **quadfit's rows come from the corpus.** quadfit drops a lot whose zone
  rules.yaml does not list, so `python "Lot Analysis/quadfit/port_from_flats.py"
  --write` writes the county's blocks from the corpus (largest limb of every
  yard, unread yards a named PLACEHOLDER, every row `needs_verification`).
  `test_port_from_flats.py` fails when the corpus moves and nobody re-ran it.
- **The DEM.** The 1 m tiles for the wider bbox go into a hard-linked copy of
  the July raw (`cp -al data/quadfit/raw data/quadfit_demw/raw`, then
  `QUADFIT_DATA_DIR=data/quadfit_demw s0_acquire.py --only dem`), and step 5
  stages with `--dem-from data/quadfit_demw/raw` (the chain's default since
  FOLLOWUPS 75). The July tree is never written: every older run's slope
  reads it. **Never clean `data/quadfit_demw`** (nor `data/quadfit`): it
  looks like one more quadfit tree, but it is the only copy of the
  Washington tiles. The 2026-10-10 cleanup deleted it, the next weekly
  staged the July tiles, and every measured Cornelius lot lost its slope
  (FOLLOWUPS 75; rebuilt 2026-10-14, 34 tiles). A cleanup of
  `data/quadfit_<date>` trees keeps both.
- **The delta** leaves the new county out (`first_covered` in its summary) --
  the old copy never held it, so every one of its lots would read "added".
  When the RLIS release is the one the copy before was taken from (the
  manifests' `archives.*.release` match; Washington's copy was 2026_08 both
  times), run it **without** `--change-log`: Metro's list then describes a
  quarter already applied, nothing in it is new, and grading 0 changes
  against it reads 0 % recall and trips `rlis_agreement` for nothing.
- **Transit**: T2 with `--reuse` measures only the new county's lots.
- **The gate**: as any refresh -- clean, the agent promotes; warned, Steph (§3).

### 4f. Code-change watch (every weekly, from the coordinator's PC)

Cities must notify DLCD of proposed and adopted code amendments (ORS
197.610-197.625). An ordinance governs from its effective date whether or not
the city has codified it, and the published code can lag by months: Portland
RICAP 11 (adopted 2026-08-06, effective 2026-11-01) let housing into CI1 while
our stored PCC still said no (FOLLOWUPS 86). Each weekly:

1. `python scripts/flats_dlcd_watch.py` (Playwright; last 21 days by default)
   writes `data/flats/dlcd/<today>/new.md` -- every notice from our
   jurisdictions not yet in `flats/config/dlcd_read.yaml`.
2. An Opus agent reads every notice in `new.md` (not a keyword filter: the
   RICAP 11 summary never mentions CI1 housing), fetches the ordinance from the
   city where the summary is not enough, and records one ledger entry per
   notice: `no_effect`, `watch` (proposed, re-check at adoption) or `encode`
   (with the FOLLOWUPS item that encodes it, effective date included).
3. Commit the ledger with the weekly bookkeeping.

## 5. What Steph reads

The candidate's card on `/flats/refresh`. Four questions, top to bottom:

1. **Did every layer come down whole?** — the first gate row. The 2026-09-18
   copy: 62 datasets, 35 downloaded and 25 unchanged from the copy before,
   896,398 features; `dem_3dep` deferred and `rlis_ugb` retired on purpose.
2. **Did the ground move the way a quarter moves it?** — "What moved on the
   ground". July → September 2026: 453,264 lots before, 453,782 after;
   439,980 unchanged; 14,047 changed — attribute-only 11,395, reshaped 1,291,
   split 946, merged 356, renumbered 46, added 7, deleted 5, vacated 1;
   1,354 of those put an earlier decision in doubt. Metro's own change list
   agreed (lowest recall 0.969). Anything an order of magnitude off — a
   county with thousands added, a city with a fifth of its lots rezoned — is
   the source changing shape, not the ground.
3. **Any zone code nobody has ruled on?** — "Zone codes nobody has ruled
   on", per layer with lot counts. A code the map carries that is neither a
   zone block in the layer's rules nor an entry in its `zone_rulings` ledger
   is new since the map was last read -- a city creating or renaming a
   district (Steph's rule, 2026-09-20: every code is ruled once with the
   reason written down, and only a never-seen code is worth a warning).
   Those lots screen `unknown / ZONE_NOT_ENCODED`, never green or red. Rule
   on it before promoting: read the city's use table and write either a
   zone block (`quadplex_allowed: false` with a quote where the building is
   a forbidden use -- the lots turn RED at the use gate with no
   measurement) or a `zone_rulings` entry (`alias` for the map's spelling
   of a held zone, `pocket` for another jurisdiction's zoning on this
   layer's map, `unencodable` for a district read that asks a measurement
   the model cannot take, `to_read` when the chapter is not encoded yet --
   its use table unread, or the use permitted and the dimensions unread; a
   permitted zone becomes a full zone block only when its dimensions are
   encoded, because a block with a use and no numbers is a gap in every
   coverage ledger). Codes already ruled fold away under "Zone codes already
   ruled on" and never warn again. The row trips on ANY unruled code,
   carried from the earlier copy or not. **It no longer holds the copy back**
   (Steph, 2026-09-22): the copy may be promoted with this row standing and
   the code ruled within the week, because those lots are already safe —
   grey, never green and never red — and the rest of the county is not
   waiting on them. The banner names the code until it is ruled.
4. **Did any verdict move for no reason?** — "Verdicts that moved". Every
   move is put to one cause, tried in this order: the ground (a lot-change
   row or a zone change), the surroundings (a measured fact that differs
   between the two readings beyond float noise -- the streets it fronts, an
   alley, a flood or sewer line, a zoning line; the layers the taxlot delta
   never sees, listed under "What moved around them"), a re-measurement (a
   fact differs only within tolerance -- 0.05 or 2 % -- yet the answer sat
   on a line and flipped: an unstable verdict, not a wrong one), a rules
   change, or a code change; **unexplained** must be 0. Each unexplained lot is linked so
   it can be opened on both runs. Normal range from the first real report
   (July -> September, run 2 -> run 10, 575,478 answers): 178 moves --
   ground 39, surroundings 104, re-measured 35 -- none unexplained.

Then: promote, or say what to fix.

## 6. What promote means, and how to undo it

Promote flips three rows in one transaction: the candidate run → `complete`
(the Lots pages' default is the newest complete run), the copy in use →
`retired`, the candidate copy → `current` with `promoted_at` / `promoted_by`
and, if it went over a warning, the reason in `notes`. Then every active
review decision whose lot the new copy shows split, merged, renumbered,
deleted, vacated, or rezoned is marked *look again*
(`review_decisions.needs_rereview_snapshot_id` + reason); the decision still
stands, and the lot page says why it is in doubt.

Undo: **Roll back to the previous copy** on the promoted card, with a reason,
or `flats_promote.py rollback --by Steph --reason "…"`. The previous copy is
`current` again, the promoted one is a `candidate` again with every run that
was `complete` on it, and the reason is kept on both rows. Rollback refuses
if the previous copy's lot rows were pruned — prune only after the next
quarter has settled.

**A re-screen (§4b) is promoted per run**, not per copy: `flats_promote.py
promote --run N` (or the button on the copy's card) flips one row -- run N
`candidate` → `complete` -- and, being the newest complete run, it is what
the Lots pages show. The run it replaces stays `complete` and reachable by
`?run=`; nothing on the ground moved, so no review decision is marked *look
again* (a decision on a lot whose verdict moved in a re-screen is not
flagged -- the drift report is where those moves are read). Undo: **Put run
M back** on the card, or `flats_promote.py rollback --run N --by Steph
--reason "…"` -- run N is a `candidate` again and run M the default; it
refuses when N is not the run in use or when no earlier complete run exists
on the copy (that is a copy rollback).

## 7. Warnings on the Lots pages

| Banner | Cause | Do |
|---|---|---|
| red — "The county map copy is N days old" | copy in use older than 120 days | §4 |
| red — "The last county download did not complete: N layers failed" | a snapshot with `refused` / `failed` / unfetched | §8-A, then re-acquire those keys |
| red — "A county source changed on its own side (layer X)" | probe found `moved` / `fields_missing` / `count_drift` / `registry_changed` | §8-A; the copy in use is unaffected |
| amber — "Layer X did not answer this month's check" | probe `unreachable` (a site down is not evidence the data changed); two months in a row turns red | nothing yet; check next month or run `scripts/flats_probe.py` by hand |
| amber — "N zone codes on the county map have not been ruled on yet: CX in Gresham (312 lots)…" | the copy in use holds a code nobody has ruled on; those lots screen grey while the rest of the county is live (Steph, 2026-09-22) | read the city's use table, rule on the code (§5 question 3), re-screen under §4b — within the week |
| amber — "A refreshed copy from D is waiting for review" | a candidate older than 14 days | §5 |
| amber — "The monthly source check has not run since D" | no probe row in 45 days | check Celery beat; `docker compose run --rm api python scripts/flats_probe.py` |
| grey footer only | nothing wrong | — |

## 8. Failure modes

**A. The source moved or changed shape** (the downloader and the probe catch these)

| What | Shows as | Handling |
|---|---|---|
| Service URL gone / republished under a new name (Wood Village sewer, 2026-09) | `failed` in the manifest; probe `moved` | Find the new service on the city's open-data portal, repoint `pipeline.yaml` with a note, re-acquire the key. Meaning unclear → HUMAN_TODO. |
| Declared field renamed or dropped | `refused` (no file written) | Read the new schema, fix `fields` / `zone_field`, re-acquire. The zone field itself gone → HUMAN_TODO. |
| ZIP member renamed (ugb.shp, 2026-09) | `failed: member not in archive` | Repoint the member or replace with an ArcGIS source. |
| A layer replaced by a different product (Gladstone = the regional fabric) | count far outside tolerance; `count_drift` | Add or fix the `where` clause; confirm the count is the city's order of magnitude. |
| Flaky service / partial fetch | `unfetched_ids` | Re-acquire the key; `layers_incomplete` blocks promotion until none remain. |
| Rate limit / very slow | long `seconds`, possible `failed` | Re-run the key later. |

**B. The content changed** (expected every quarter; the delta classifies it)

| Change | Normal volume (M+C, a quarter) | Handling |
|---|---|---|
| Attribute-only (assessment, sale, year built, sq ft) | ~11,000 | Adopted into `facts.assessor`; no re-measure; verdict unchanged unless a rule reads the field. |
| Split, parent keeps its number and shrinks | ~950 rows | Parent re-measured and re-screened, its decision marked look again; children screened fresh with a lineage row. |
| Split, parent renumbered | ~50 | Same; the old number's results stay on the old run. |
| Merge | ~350 | New lot screened fresh; each parent's decision marked. |
| Reshape (same number, boundary moved) | ~1,300 | Re-measured; adopted. |
| Deleted / vacated with no successor | a handful | Absent from the new copy; results kept on the old run. |
| Added with no predecessor | a handful | Screened fresh. |
| Rezoned | hundreds of lots a year per city; `zone_changes` trips above 10 % of a city | Re-screened; decisions marked look again. |
| New zone code (never ruled on) | a few a year | Screens `unknown / ZONE_NOT_ENCODED` ("a new zone code, under evaluation"); listed per layer on the card and named on the Lots banner in amber; `new_zones` warns and does **not** block (Steph, 2026-09-22 — HUMAN_TODO 22 A): promote, then read the city's use table and rule on it (zone block or `zone_rulings`) within the week, and re-screen the copy in use under §4b so those lots get their answer. |
| Zone code already ruled (alias / pocket / unencodable / to read) | steady | Screens under the alias's block, or `unknown` with `ZONE_POCKET` / `ZONE_UNENCODABLE` / `ZONE_TO_READ`; folded away on the page; never warns. |
| Zone whose rules forbid the building (`quadplex_allowed: false`) | steady | The assign stage answers RED / `USE_PROHIBITED` at the use gate with no measurement (yellow where a conditional-use path exists); listed on the page by zone. |
| Annexation (`JURIS_CITY` changes) | 5 this quarter | Jurisdiction reassigned → other rules → re-screened; decision marked. |

**C. Our own process failed**

| Failure | Handling |
|---|---|
| Acquire stopped half way | Re-run the same date; `present` datasets are skipped. Check disk first (a snapshot ≈ 1.6 GB). |
| Drift report fails with "could not resize shared memory segment" | Docker's default /dev/shm (64 MB) is too small for the parallel hash join across two copies; the postgres service carries `shm_size: 1g` since 02752a1f -- check `docker inspect re-modeling-postgres --format '{{.HostConfig.ShmSize}}'`. |
| Load failed midway | The load is one transaction; nothing partial lands. Fix, re-run. The first September load stopped twice on real data, both fixed in code: a lot outline longer than the CSV reader's 128 KB default (f8d1147a) and a blank jurisdiction for the 16,963 lots in Canby, Sandy, Molalla, Estacada and Barlow -- on the roll, in no layer the rules hold -- which now carry `juris_city:<name>` and screen `JURISDICTION_NOT_ENCODED` (5512490a). |
| Candidate loaded, measurement was wrong | Never promote; the copy in use is untouched. Leave the candidate for inspection, or replace it. **While the run is a candidate** a re-export from the same assign dir (the same lots, nothing dropped) lands on the same run row in place: the loader finds the run by its `source_id` (the assign dir and its finish time), upserts every lot and result -- `run_created: false`, `lots_updated` = the bundle's count, `checks` recomputed -- and, when the rules changed, `--source-id <the run's params->>'source_id'>` on export makes a fresh assign dir land there too (the row then names the new `code_version` / `rules_version` / `screen_version` and appends a re-loaded line to its notes). Rehearse with `--dry-run`, load, VACUUM, re-run the drift report. When the re-export carries FEWER lots (2,001 condominium unit records dropped, 2026-09-19, 8e596f8b) the upsert would leave the missing lots behind with the old run's results, so first retire the old run in one transaction (rehearse with `ROLLBACK`, then `COMMIT`): `DELETE FROM flats.lot_results WHERE run_id = <old>; DELETE FROM flats.lots WHERE snapshot_id = N; DELETE FROM flats.runs WHERE id = <old>;` -- the whole lot table of the snapshot, so the fresh load writes a truthful `first_seen_run_id` and computes `checks` on exactly the rows it loaded; `lot_changes` is keyed by snapshot and survives. **Once the run is `complete`** (the copy was promoted) none of this applies: the loader refuses to load onto it (`run N is complete; a re-screen of the copy in use is loaded as a NEW run`), because an in-place load would change what the site says with no gate and no way back. A re-screen of the copy in use is §4b. Done in place, while run 10 was still a candidate: quadfit's corner-lot drawing (2026-09-19, 364c360e: 15,741 lots' badge moved, 0 FLATS answers), the side-court / through-lot drawing (2026-09-20, d5181f1a: 400,032 lots updated, badge moved on 6,357, 0 FLATS answers) and the 100 zone codes ruled (2026-09-20, 637c6dca, `--source-id`: 5,328 ZONE_NOT_ENCODED lots became USE_PROHIBITED / ZONE_POCKET 210 / ZONE_TO_READ 679 / ZONE_UNENCODABLE 1,253; the gate came back clean and the copy was promoted the same hour, the first promotion). |
| The wrong copy was promoted | Roll back (§6). |
| No new RLIS release yet | Not a failure: the ArcGIS layers still refresh; RLIS keys report `present`; the footer names the release. |
| Rules changed between the two runs | The drift report attributes moves to `rules`; take the refresh on the rules commit that is live so this is normally 0. |
| "measured but not in the snapshot's lot table (kept)" is not 0 in assign's `summary.md` | quadfit measured a TLID normalize neither kept nor named in `excluded.csv.gz`. Look the TLID up in the snapshot's `rlis_taxlots.geojson`; a lot that is there and is land is a normalize bug, a lot that is not there is a stale quadfit stage file (step 5 not run). |
| Many moves under `code` | When both runs carry a `screen_version` (every export since 2026-09-20), `code` means the screen's own files changed between the exports (`flats/` and `Lot Analysis/quadfit/` -- the .py/.yaml/.json/.csv there, less tests, the jurisdiction rules and the provenance stores) and the drift report prints both hashes; read `git log <from code_version>..<to code_version> -- flats "Lot Analysis/quadfit"` for what. When one run lacks it (run 2 and run 10 were exported before the stamp), `code` falls back to the repo HEAD and says only that a commit landed between the runs; read the same log and, if nothing under the screen changed, the moves are a bug and belong under `unexplained` by hand. Two runs with the SAME `screen_version` that still move a verdict are counted `unexplained` by the report itself. |

## 9. Drift audit

Three kinds, and all three leave rows:

1. **Source drift** — the monthly probe (`flats.probes`): URL answers, fields
   present, count within tolerance, registry spec unchanged, RLIS release
   name unchanged. Warn-only.
2. **Content drift** — every refresh: `flats.lot_changes` between the two
   copies (§5 question 2), cross-checked against Metro's `taxlot_change`
   list; disagreement above 20 % trips `rlis_agreement`.
3. **Verdict drift** — every refresh: `report.drift` on the candidate (§5
   question 4); a move with no cause trips `verdict_drift` and blocks the
   agent.

Once a year, take a snapshot and run steps 2–4 with no intention of promoting,
as a check that nothing moved unseen between quarters.
