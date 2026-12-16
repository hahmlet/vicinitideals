# 65. The Windows PC as an idle-time scan helper (Steph 2026-10-09 asked; offered, not started).

65. [Steph] [scan: YES (a proof run: every answer must come out identical to 137's)] **The Windows PC
   as an idle-time scan helper (Steph 2026-10-09 asked; offered, not started).** Scans are
   CPU-bound (item 46: >14 processes buy nothing on 137; memory only sets how many run at
   once; disk is not a limit -- inputs ~2.5 GB). The Windows PC (i7-11700F, 8 cores / 16
   threads, 32 GB, 355 GB free) is worth ~half of 137. Shape: 137 stays the owner of every
   job; a bound is cut into lot chunks (the bridge already writes per-chunk parts and
   resumes from them); a small helper on Windows, started only when the PC is idle (no
   input for N minutes, low CPU) and stopped the moment it is used, takes chunks, sends
   parts back; a chunk not returned in time goes back to 137. Off/asleep PC = slower, never
   wrong or stuck. Needs: inputs synced to the PC once per snapshot, the same code sha,
   a proof that a chunk scored on Windows equals 137's answer (Windows vs Linux floating
   point), and a cap so the PC never runs hot while in use (item 32). ~2-4 days of agent
   work. Steph to decide; measure the 137 queue first (46(d) lockwatch on 137,
   /root/lockwatch.log, every 5 min since 2026-10-10).
- Steph 2026-11-08 GO in principle: idle check from 1 AM every 10 min, process only if unused, stop at 10 AM; Steph can also message 'available' ad hoc. Research (shared design with rented machines, native vs WSL2) running -> ../vicinitideals-worktrees/compute-research.md; build after it.
- RESEARCH DONE 2026-11-08: run in WSL2 (not native Windows -- memory guard Linux-only, maths libraries differ); ~half of 137 overnight; same job board as 46 (+1.5-2 days). Steph approves: WSL2 install (one reboot), 24 GB/12-14 thread cap, 1 AM scheduled task (+ wake from sleep?), PC awake overnight, 'lend now'/'stop now' shortcuts. [Steph] OFFERED: start with the PC first.
- Steph 2026-11-29: widen to a small home pool -- spare laptop (i7-13620H, 16 threads, 16 GB) and micro PC (i7-8700T,
  12 threads, 16 GB) on Linux, plus a manual "compute mode" toggle on the main PC (kill non-critical loads, take chunks
  in long blocks: overnight / away). Coordinator view: no new cluster manager and no Slurm/Kubernetes; HTCondor is the
  off-the-shelf fit (made for borrowing desktops while the owner is away) but our one job type fits this item's own
  chunk board. Rules: helpers only ever take restartable read-only chunks of a bound (never release/promote/DB);
  every part stamped with machine, code sha and data-snapshot hash, refused on mismatch; a chunk not back in time
  returns to 137; proof run identical to 137 per machine. Micro PC may instead take over the ci-runner (138) job to
  free the host. Memory upgrades declined (RAM ~$500/32 GB). Waits on Steph: go, Linux installs.
- Steph 2026-11-29 (2): compute mode OFF drops to a low rate, never to zero -> design for stragglers: small batches, and
  the boss re-hands a slow machine's unstarted batches to faster ones. Tools asked about: Ray Core (Python-native tasks,
  retries, nodes join/leave; Windows weak -> run in WSL2/Linux), Nomad (general job scheduler, node drain/eligibility
  fits a toggle, but coarse jobs). Coordinator lean: Celery workers on the existing Redis (already in the stack;
  --autoscale min/max and remote pool_grow/pool_shrink map to low rate / spike), Ray second. Pixel 10 Pro XL idea: ARM +
  heavy thermal throttling + Android Linux VM memory cap + ARM-vs-x86 identical-answer proof -> not worth it now.
  Steph checking the micro PC and other machines.
- 2026-11-29 Ray docs read (walkthrough, key concepts, fault tolerance, install): Ray covers things the home-grown board
  would have to build -- runtime_env ships the exact code snapshot to each node (version match by construction), a
  per-node memory monitor kills and retries a task before the machine runs out (our two PC crashes), automatic retry on
  worker/node death, per-node CPU/memory accounting, a dashboard. Gaps: Windows multi-node "experimental and untested"
  (main PC via WSL2), head node costs ~1-2 GB (put it on the micro PC, not the host), per-node CPU count is set at node
  start (low/spike = restart the node or cap our own submissions), no speculative re-run of stragglers (small batches +
  ray.wait), cluster ports LAN-only with token auth (default from 2.61). Revised lean: Ray first, Celery fallback;
  decide on a one-batch trial across 137 + laptop.
- **Steph 2026-12-02: GO on the build.** Steph is installing the laptop now: Debian 12 bookworm (matches 137's
  glibc 2.36), hostname pool-laptop, SSH server, no desktop. Key: this PC ~/.ssh/proxmox-pool-laptop (root login);
  137 serves the public half at :8765/k until ~02:55Z 12-03 (timeout 6h, /root/poolkey). Build lane: worktree
  ../vicinitideals-worktrees/pool-65, branch flats/pool-65. Rule kept: the pool never touches a bound already
  running on 137 (rel16 bound in flight 12-02).
- 12-02 BUILT on flats/pool-65 (ff8deeaf7, 45fcf6dc8; NOT merged): flats/ingest/pool.py (scheduler + RayBackend),
  quadfit --pool/--pool-slots, scripts/pool/{node.sh,sync.py,proof.py}, runbook docs/ops/compute-pool.md, 15 tests
  (+1 opt-in real-Ray test, FLATS_POOL_RAY_TEST=1, passed on this PC). Ray 2.60.1 has cp314 wheels (137 = Python
  3.14.6, uv 0.11.32, Debian 12). Ray adds only ray/msgpack/filelock and moves no pin; those three are kept out of
  the answer-cache key. NEXT: (1) reach the laptop (key not yet installed on it at last check), node.sh prepare/venv;
  (2) when 137 is quiet (no bound): `uv pip install` ray into 137's venv (additive, never uv sync), node.sh head 14 on
  137; (3) proof: 137 driver + laptop slots only (--pool-slots lot-analysis=0) over a finished scope, proof.py SAME;
  (4) merge flats/pool-65 after the proof. Then micro PC, then Steph's PC compute mode (WSL2 + AVX-512 pin).
- 12-03 (UTC) LAPTOP UP: pool-laptop 192.168.1.61 = Debian 12 under WSL2 on the laptop's Windows (Steph chose to keep
  Windows), mirrored networking, scheduled task keeps it up. Same uv 0.11.32 + Python 3.14.6 build as 137; venv = 137's
  exact 56 packages + Ray 2.60.1. rel16 worker inputs mirrored (11.7 GB); input digests identical to 137's. 137 can ssh it
  (~/.ssh/flats_pool); pool scripts in /root/pool on 137. Found: Ray brings 8 packages 137 lacks (not 3) -> all out of the
  cache key, guard test that no screen code imports them (b8ece17e8). Also windows_node.ps1 + compute_mode.ps1 (6871329c9).
  137 disk grown to 220 G by the coordinator (243 closed).
  NEXT (waits for rel16 to release 137, ~a day; ask the coordinator before heavy.lock): uv pip install ray into 137's venv
  (additive), node.sh head 14 on 137, node.sh join on the laptop; proof = small scope screened on 137 alone and on the
  laptop alone (--pool-slots lot-analysis=0), both at flats/pool-65 code, proof.py SAME; then merge.
- 12-04 POOL UP (rel16 release under way; coordinator OK for setup, heavy.lock held back): 137 venv + the 8 pool packages
  (uv pip install, pinned to the laptop's; freezes /root/pool/venv_{before,after}_ray.txt); Ray head on 137 = systemd
  flats-pool with 0 CPUs; laptop joined with 8 (low 8 / spike 14). Stamps 137 vs laptop SAME (code, packages, python,
  inputs), also through Ray. Fixed 00c913621: Ray's vendored psutil/colorama counted in the package key inside a Ray
  worker (every slot would be refused). 696ad0ab7: run_pool saves the cost book per chunk (244 reconciles with it).
  Steph made the pool the priority: pool-65 merges before 244 (244 rebases onto it). NEXT on "rel16 complete":
  rebase flats/pool-65 onto main, worktree /root/wt/<sha8> on 137, `bash /root/pool/proof.sh <sha8>` (flock heavy.lock;
  A = 600 lots of sample16 on 137 alone, B = laptop alone; proof.py SAME), merge if SAME. Release runner told to keep
  rel16_bound/SRC16, quadfit_rel16, quadfit_rel11/raw, foundation/run140_rel16, /root/pool, flats-pool.

- **2026-12-13: pool-laptop2 joined.** Acer Predator (i7-12700H, 16 GB, WSL2 via windows_node.ps1), 192.168.1.51, lends 6. Proof SAME 600/600 run locally (no Ray) because the rel19 scan was running; then rel19 code+inputs synced and `node.sh join 192.168.1.50 6`; the driver picked it up. Steph is preparing a spare PC to wipe for native Debian 12 (137 serves the key at :8765/k until ~15:00Z 12-13). Windows updates on the Predator are paused; do them between scans.
- **2026-12-16: treehouse joined.** Wiped mini-PC (i5-8500T, 16 GB, native Debian 12), 192.168.1.52, lends 4. Proof SAME 600/600 (local, no Ray, 64 min on 5 processes); first pool work was the rel19 alley re-check. Set-up is one command on 137: `/root/pool/newnode.sh IP NAME PROCS`.
