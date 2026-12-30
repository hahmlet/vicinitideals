# The FLATS compute pool (FOLLOWUPS 65)

Spare machines in the house screen chunks of a bound beside 137. 137 stays the
owner of every run: it reads the lots, plans the chunks, keeps the answer cache,
writes `lots.parquet`, and does every release, splice and database step. A pool
machine only ever screens chunks it is handed.

Code: `flats/ingest/pool.py` (scheduling + Ray backend), the `--pool` switch of
`flats.ingest.quadfit`, `scripts/pool/node.sh` (on each machine),
`scripts/pool/sync.py` (on 137), `scripts/pool/proof.py` (identical-answers check).

## Machines

| Machine | Address | CPUs lent | Role | Status |
|---|---|---|---|---|
| 137 lot-analysis | 192.168.1.50 | 14 | head + driver + slots | head up (systemd flats-pool), lends 14 |
| pool-laptop (i7-13620H, 16 GB) | 192.168.1.61 | low 8 / spike 14 | slots | joined; proof SAME 600/600 (2026-12-05) |
| pool-laptop2 (Acer Predator, i7-12700H, 16 GB; WSL2) | 192.168.1.51 | 6 | slots | joined 2026-12-13 mid-rel19; proof SAME 600/600 (local, no Ray) |
| treehouse (mini-PC, i5-8500T, 16 GB; native Debian 12) | 192.168.1.52 | 4 | slots | joined 2026-12-16; proof SAME 600/600 (local, no Ray, 64 min) |
| micro PC (i7-8700T, 16 GB) | - | - | head later, or the ci-runner job | not set up |
| Steph's PC (i7-11700F, 32 GB) | - | - | slots in compute mode (WSL2) | not set up; has AVX-512, needs the numpy pin |

Every machine must run what 137 runs: Debian 12 (glibc 2.36), uv 0.11.32,
Python 3.14.6 (the same build), 137's exact package list, and the same files at
the same absolute paths. Each slot proves this with its stamp before it gets a
chunk (code digest, package list, Python, input digests); a machine that differs
is refused for the run and named in the log and `meta.json` (`batch.pool.refused`).

Between scans the three helpers also run Factory-Sim's jobs, which stop when a scan's slots
appear: [factory-helpers.md](factory-helpers.md).

## Rules

1. **Helpers screen chunks, nothing else.** No cache, parts, DB, release or splice
   step runs anywhere but 137.
2. **A pool bound is a bound.** It takes `/root/heavy.lock` like any other; the
   machines add slots, they do not add runs.
3. **A machine leaving costs time, never an answer.** Its chunks go back in the
   queue whole. A worker that dies on a live machine splits its chunk in halves;
   a lot that kills its worker twice stops the run (as on 137 alone).
4. **Every part is attributable**: `parts/pool.jsonl` (part, machine, code, inputs)
   and the `machine` column of `timings.parquet`; `meta.json` `batch.pool` counts
   lots per machine.
5. **A machine's memory is weighed as the local loop weighs it** (FOLLOWUPS 265).
   Every 5 s each slot says, beside its running chunk (its `meter` concurrency group),
   what it holds of its own, what its machine has free and how many lots of its chunk
   are done. A running chunk counts only what it may still grow into, so a laptop is
   not held to half its memory by counting its running chunks twice. Booked peaks and
   what a slot holds are both the whole resident set (until 2026-12-22 the second left
   out the shared libraries, 0.16 GB a slot booked twice). What is kept free did not
   change: 2 GB a machine, 1 to 3 GB for its chunks, 1.15x on last run's peaks; beside
   hogs in flight, and for one about to start beside other work, 45% of what each may
   reach is now kept as well (`pool.HOG_SPARE`),
   since hogs run side by side.
   How the slots are kept busy (FOLLOWUPS 320; rel22 to rel25 worked 14 to 20 of 29):
   - **Lots are dealt with lots of about their own memory** (`batch.NEED_TIERS_GB`), so
     one big lot no longer books the 49 small ones beside it at its own peak.
   - **A big chunk that does not fit yet no longer stops the ones behind it.** One may
     pass if it is not expected to put the big one off. Once the chunks that were in
     flight when it was first held have ended, nothing more is started there until it
     fits, so it gets its turn however wrong the booked times are.
   - **Idle slots hand their memory back.** A slot idle for a minute is sent home if
     what it holds (about 1 GB) lets a waiting chunk start; one slot always stays. It is
     made again (15 to 35 s) when every slot works and another chunk would fit.
     `meta.json` `batch.pool` has `slots_retired`, `slots_made_again` and
     `busy_slots_by_machine`.
   - **Workers stay small** (FOLLOWUPS 574; rel37 kept 10.1 of 24 at work on lots booked
     at 3.3 GB each, most of it what earlier lots had left in their workers). The elevation
     reader keeps 64 MB of blocks a worker (`dem_window.BLOCKS_MB`; its own rule is a
     twentieth of the machine). A lot is booked at what it takes over a fresh worker,
     and what its worker held before is no room for it. A worker that holds 1.25 GB more
     than when it was new, its chunk done, is started again (`pool.RESTART_GREW_GB`; at most
     every 15 minutes). `meta.json` `batch.pool.workers_started_again` counts them;
     `timings.parquet` has `held_mb` and `fresh_mb`. Peaks booked before this are read
     through `batch.old_peak_mb` until each lot is screened again.
   - **A container has no more free than its host** (`batch.HOST_SPARE_GB`). 137 stands on
     the Proxmox host beside production; its own `MemAvailable` said 17 GB when the host ran
     out on 2026-12-28. What it books on is now at most what the host has free less 4 GB.
     This holds back new lots only: it cannot shrink one that is running, and other jobs on
     137 do not ask it.
   - **Do not lend the 14 GB laptops more than 8 slots** without `--pool-share`: replays
     with 10 were no faster, as each slot holds about 1 GB before its first lot.
   - **`--pool-share` (off unless given)**: each machine loads the inputs once, in a
     process of its own (`flats/ingest/nest.py`), and forks a worker from it for each
     slot, which then holds about 0.4 GB less (0.45 against 0.87 measured on 137). The
     elevation files are opened by each worker after its fork, never shared; the shared
     copy is stamped like a slot; a worker ends with its slot. The two talk through
     `~/.flats-nest`, which only the run's user may enter, and with a key made for the
     run; a folder that is open to others, or a link, is refused and the slot fails set-up. In replays a scan is 5 to
     8% shorter on the same slots and about 10% with the laptops at 10; 12 gained no
     more. How much a laptop slows past 8 slots is assumed there, not measured. Proven
     on 137 only: prove each machine with `proof.py` before its first use (rule 7).
6. **Tail copies are cross-checks.** At the end of a run a chunk running 3x its
   booked cost (and 2+ minutes) is started again on an idle machine; the first
   copy is kept, the second compared, and any difference fails the run.
7. **A new machine is proven before it is used**: a scope 137 already screened,
   screened again on that machine alone, must come back SAME (`proof.py`).
   Again after any OS, Python or hardware change.
8. **Memory hogs go to the main server** (FOLLOWUPS 292, Steph 2026-12-18). A chunk
   that may grow past `pool.HOG_GB` (3.5 GB: a lot that last peaked near 3 GB, with
   287's margin, or about 33+ acres by area when unbooked) is offered only to the
   machines named by `--pool-hogs` (default: the driver, 137). The server joins the
   small lots once its hogs are done; the laptops never get one, so they can be lent
   more slots. If no named machine has a slot ready, any machine may take a hog. A
   hog is never tail-copied to a machine that may not take it. `--pool-hogs any` turns
   the rule off.
9. **Ray is LAN-only with its sign-in token on** (`RAY_AUTH_MODE=token`,
   `~/.ray/auth_token` copied from the head by `sync.py --base`). No router ports.

## The laptop under Windows (WSL2)

pool-laptop keeps Windows: Debian 12 runs in WSL2 as the distro `pool-laptop`,
imported from the official `debian:bookworm` image. `%USERPROFILE%\.wslconfig` sets
`networkingMode=mirrored` (the distro answers on the laptop's own LAN address),
`vmIdleTimeout=-1`, 14 GB (of 16; Windows keeps 2), 16 processors; a Hyper-V firewall rule `FlatsPool` lets
only 192.168.1.0/24 in; `/etc/wsl.conf` turns systemd on; a Windows scheduled task
`FlatsPool` (at startup, S4U) keeps the distro running; Windows never sleeps on AC
and ignores the lid. A Windows update reboot takes the machine out of the pool
until the task brings it back: time lost, never an answer.

Treehouse (Dell OptiPlex 5060, wired `eno1`, MAC b8:85:84:b1:3c:0b, address by DHCP) runs with
no screen or keyboard. BIOS set from Linux on 2026-12-30 (`/sys/class/firmware-attributes/dell-wmi-sysman`):
`AcPwrRcvry` On, `RptKeyErr` Disabled, `WarningsAndErr` ContWrnErr. Proven that night: a restart with no
keyboard, and starting by itself after its power was cut. Not on the network: check its switch port's
network first (a wrong port hid it for 3 h). Slow: `cat /sys/class/net/eno1/speed` should say 1000; it came
up at 10 after a cable move and renegotiating the link fixed it.
Unplugged from power, both laptops went to sleep and left the pool (2026-12-29); plugged in, they rejoined
by themselves. WSL on them does not answer ping, so test them with ssh.

## The dashboard: compute.ketch.media

`scripts/pool/dashboard.py` runs on 137 as the systemd unit `flats-compute-dash`
(system Python, standard library only, port 8766). Every 15 s it probes each machine
in `/root/pool/machines.json` (137 locally, the rest over SSH with the pool key), reads
every bridge running on 137 (chunks done of the total its log announces, chunks per
machine from `parts/pool.jsonl`, pace over the last hour) and lists the scans in
`/root/pool/planned.json` -- a JSON list of `{"name", "when", "notes"}` that whoever
schedules scans keeps current. It reads only; it never starts or stops anything.
`/status.json` gives the same as data.

NGINX Proxy Manager (LXC 109) serves it at https://compute.ketch.media from a
hand-written server block in `/data/nginx/custom/http.conf` (NPM includes that file;
it is not in NPM's database, so the admin UI does not show it). It admits
192.168.1.0/24 only: from home, requests come in from the router (192.168.1.1),
from outside with their own address and are refused. A new machine is added to
`machines.json` (`name` shown on the page, `host` its hostname as the pool's records
name it, `address`, `specs`); the service rereads it every 15 s. The page shows only
what runs on the pool, not the steps 137 does alone.

**Work and the finish (FOLLOWUPS 286).** A scan's headline is work-hours done of its
total, work-hours per hour and the estimated finish with a range. Every 3 minutes the
dashboard runs `scripts/pool/forecast.py` (copied to `/root/pool/`) with the bridge's
own Python; it keeps the parts it has read in `/root/pool/forecast/<out>.json`. A lot's
work-hours are its time in the standing lot times (below) times the cost ratio, read on
the lots done in the last hour (it is not one number across a run: rel20 took 2.4x
rel19's time on its heaviest lots and 1.3x on the cheap ones it ended on). A scan cut
by `--jurisdiction`, `--zone`, `--tlid`, `--sample` or `--limit` has no forecast.

**The standing lot times** (`/root/pool/lot_times.parquet`: TLID, acres, seconds, peak_mb,
run, at) hold what each lot took the last time any run screened it, and the memory its
worker reached. A bridge given `--lot-times PATH` (or `FLATS_LOT_TIMES`) deals a new run's
lots costliest first by it and admits its chunks on those peaks (x1.15, FOLLOWUPS 287)
where its own book is empty, and folds every lot it screened back in as it ends: only
lots screened whole in a chunk that was kept -- not lots the answer cache gave, not a
chunk that died or was lost with its machine, not a tail chunk's second copy. Seeded
2026-12-17 from rel19's book. A run without the flag neither reads nor feeds it: fold
its book in by hand with `batch.LotTimes(path).absorb({tlid: (acres, seconds)}, run=...)`.

## Setting up a machine

On the machine (as root), after a Debian 12 install with only "SSH server" and
"standard system utilities", and 137's pool key in `/root/.ssh/authorized_keys`:

```
# from 137 (or this PC) -- copy the script over and prepare
scp scripts/pool/node.sh root@NODE:/root/node.sh
ssh root@NODE 'bash /root/node.sh prepare'
# from 137: 137's checkout without data, its package list, the Ray token
python scripts/pool/sync.py --node NODE --base
ssh root@NODE 'bash /root/node.sh venv'
ssh root@NODE 'CPUS_LOW=8 CPUS_SPIKE=14 bash /root/node.sh join 192.168.1.50 8'
```

`node.sh mode low|spike|N` changes what a machine lends (it restarts the
machine's Ray: a chunk in flight there goes back to the queue). `node.sh leave`
stops lending; `node.sh status` shows it.

## Running a bound on the pool

1. Mirror the run's code and worker inputs (once per snapshot; rsync sends only
   what changed):

   ```
   python scripts/pool/sync.py --node NODE --code /root/wt/<sha> \
       --s4 <s4_lots.parquet> --sources <SRC dir> --dem <raw dir>
   ```

2. Launch the bridge as always, plus `--pool auto` (and `--pool-slots HOST=N` to
   cap a machine) and `--lot-times /root/pool/lot_times.parquet`. `--processes` is ignored with `--pool`: each machine offers the
   CPUs it joined with, and the chunks are cut for the slots the pool offers at launch
   (until 2026-12-18 they were cut for `--processes`, default 1, so a chunk closed only at
   `--chunk-size`: rel21b's costliest fifty lots were one 23-hour chunk). Keep a small
   `--chunk-size` (50).

The fire roads file is built by the run and sent with the work; nothing else is.

## Proving that a change moves no answer (FOLLOWUPS 300)

For a refactor. Push both commits, then on 137:

```
cd /root/wt/<sha8> && /root/code/vicinitideals/.venv/bin/python scripts/pool/panel_proof.py OLD NEW
```

It screens the panel (`data/flats/panel/panel.csv`, about 2,000 lots, each with why it is there) under both commits on
half the pool, no answer taken from a cache, and compares every column of every lot. Exit 0: no answer moved; 1:
something did, printed by column and lot and written whole beside NEW's answers in `/root/panel_proof/`; 3: no proof
was made. It waits in the trial line like `pool_trial.sh`, in parts of at most 1,000 lots, and makes no proof if a code
copy is removed or changed while it runs. OLD's answers are kept, so later steps against the same OLD screen only NEW; `--fresh` screens both.

- Compare any two runs by hand: `python -m flats.ingest.answers_diff OLD_DIR NEW_DIR`.
- A change to how truck roads are built, in a file other than `flats/fit/fire.py` or `fire_roads.py`: use `--fresh`,
  as the kept roads are filed under those two files only.
- What the panel does not show: `python -m flats.ingest.panel missing --answers DIR --all FULL_DIR`.

## The kept maps (FOLLOWUPS 509)

A run reads the same whole-county maps however short its list. `flats/kept.py` keeps what
those readers make in `<--cache>/maps` (145 MB a set, 3 GB at most, longest unused out first),
and each helper keeps its own at the same path. Rule 1 stands: these are maps, never answers.

- A kept map is used only where the CONTENT of every file it was read from, the code that reads
  it (with everything that code imports), the packages and the arguments are all unchanged.
  Dates and paths do not count, so the folder may be copied between machines.
- Any doubt reads the maps afresh. Deleting the folder is always safe; the next run fills it.
- `FLATS_KEPT_MAPS=<folder>` names another folder; `--no-cache` keeps none; `FLATS_TRACE=1` turns it off.
- A reader that opens a new file must state it where it calls `kept.keep`; `test_kept.py` fails if it does not.

## Traps

- **The answer cache keys on the package list.** Ray and the seven packages it brings
  that 137's venv lacks (`batch.POOL_ONLY_PACKAGES`; measured against 137's own list,
  which no single `uv sync` extra reproduces) are left out of the key, and `test_pool`
  fails if any screen code imports one, so installing the pool does not throw away cached answers. Add
  them to 137's venv with `uv pip install` (additive), never `uv sync` (which
  removes what the sync was not told about), and never while a bound runs.
- **Code path.** Slots import the `flats` package at the driver's path
  (`PYTHONPATH` in Ray's runtime env), so `/root/wt/<sha>/flats` must exist on
  every machine: `sync.py --code`.
- **Symlinked inputs.** `SRC*` dirs are symlinks into older snapshots;
  `sync.py` mirrors the links and every target at the same paths, so the input
  digests (name, size, mtime, path) match.
- **Never `node.sh mode` on 137 (the head) during a bound.** It restarts the head:
  the driver loses the pool and every machine drops out (they rejoin by themselves
  in under a minute). `mode` on a helper machine is safe at any time.
- **Proving a machine while a scan runs.** A machine that joins Ray is taken by the running
  scan's driver at once, before any proof. So prove it WITHOUT Ray: run the bridge on that
  machine alone with `--processes` and compare with `proof.py` (pool-laptop2, 2026-12-13).
  The driver-side inputs (the `quadfit_relN` dir, whose `s1_*` files are symlinks into older
  releases, foundation classes, transit, institutional, scope) must be mirrored with
  `sync.closure` + `sync.push_list`, not plain rsync. Then mirror the running scan's code
  and inputs (`sync.py --code ... --sources ...`) BEFORE `node.sh join`: a slot whose stamp
  differs is refused for the rest of the run.
- **A Windows machine on a Public network drops out.** Its pool service shows active and
  ssh works, but the head cannot health-check it, so it is marked dead ~17 s after each
  rejoin and restarts in a loop (`journalctl -u flats-pool`: "mistakenly been marked as
  dead by the GCS"). Windows filed the Predator's Wi-Fi as Public after a reboot and it sat
  out ~16 h of rel19 (2026-12-13). Fix from 137: `ssh` in and run
  `powershell.exe -Command "Set-NetConnectionProfile -InterfaceAlias Wi-Fi -NetworkCategory Private"`
  (WSL interop); it rejoins within a minute. On the dashboard: online, busy 0.
- **AVX-512** (Steph's PC): numpy may take a different maths path than 137's chip;
  that machine needs `NPY_DISABLE_CPU_FEATURES` and its own proof.
