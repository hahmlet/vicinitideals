# Share compute between FLATS and Factory-Sim

**Status:** LIVE on laptop, predator and treehouse since 2026-12-25. Steph answered yes to (a), (b) and (c), and said
not to wait for Factory's speed-ups (which still go on). How it works: [factory-helpers.md](../ops/factory-helpers.md).
- Proven 12-25: 31 of 31 home sizes byte-identical to the PC on each machine (Factory c23fc823); a fake scan slot
  cleared the laptop within 7 s and the job was requeued and finished right.
- 12-25 evening: treehouse is Factory's full time (`yields` false). Chrome, FreeCAD, Node and matching letters on all
  three (`tools.sh`); all 149 browser and FreeCAD tests pass on treehouse. FLATS trials cleared all three in seconds.
- 12-26: first full scan read in the laptop and predator journals: no overlap. No Factory job started on either after
  12-25 17:35, so a running job being cleared off is proven by the 12-25 trials, not by this scan.
- Left: (2) a timed trial of side-by-side use of the laptops during a scan (slowdown under ~5%); (3) PC to
  Linux only if FLATS should borrow it; (4) drop Factory's work on the PC to almost nothing while gaming (suggested to
  Steph; the yes to 60% did not mention it).

**Goal (Steph):** Factory gets more compute; the PC runs flat out when idle and at X% when used; both projects'
critical work gets done; not one shared queue. Steph also expects Factory to speed up its own code first.

## Facts (2026-12-25)
- PC (i7-11700F, 16 threads, 32 GB, ~14.5 GB free): 75-100% CPU, all Factory. BIOS virtualization is OFF (ASUS
  B560-G), so WSL2 cannot start; no distro installed. Factory already has an idle-aware cap script: 10 of 16 threads
  in use, all 16 after 10 idle minutes. A new setup replaces it.
- Six-day average threads working for FLATS (memlog): laptop 2.6 of 16, predator 2.5 of 20, treehouse 3.4 of 6,
  137 3.7 of 16. heavy.lock held 76% of the time, someone waiting 19%.
- FLATS is short of memory (~1 GB per slot, up to 3.5). Factory is short of CPU (70-160 MB per process; factory tests
  up to 1.3 GB). They fit side by side.
- Factory jobs: home tests ~1 h (6 processes), viewer ~12 min, factory tests ~25 min, one home size 30-56 s, sweeps
  12-60 sizes, year-long runs with no checkpoint. Python 3.13.11 + pyarrow, pyyaml. Never run on Linux; answers must
  match byte for byte. Two config files hold Steph's price data.

- Correction (later 12-25): the PC load above was partly waste. Six stuck `python -` processes used about 6 of 16
  threads (Factory's 5 s sample): three were Factory's, now stopped; three (PIDs 1494988, 1514448, 1999612) are
  attributed to the FLATS coordinator's session, which was asked to check them. So "all Factory" was wrong. Measure
  CPU-hours per job type before sizing any hardware or moving the PC to Linux.
- Factory speed-2 (Factory's measurements; full test run still going, not merged): one home size 40 s -> 10 s for
  today's size, 126 s -> 33 s for the slowest tested, byte-equal at 24 sizes. Factory tests 68+91 min -> 32 min cold,
  13 min warm. Next: a cost-ordered queue and shared homes for the product suite.

## Rules proposed
1. Homes: 137 and 138 are always FLATS's; the PC is always Factory's. Neither can be taken by the other.
2. Helpers (laptop, predator, treehouse) are shared. During a release scan FLATS has first call on the laptops and
   Factory on treehouse (it does ~10% of a scan). With no scan on, Factory may use all three.
3. Two queues, each project ordering its own: urgent, normal, background. Only urgent work has a claim on the other's
   lent machines. Background waiting over a day moves up.
4. Factory work on a laptop runs at the lowest CPU priority under a hard memory cap (~1 GB during a scan), so it can
   fill threads a scan leaves idle. FLATS has so far agreed only to between-scan use: stop and free memory within
   ~5 min of a scan. Side-by-side use needs a timed trial (scan slowdown under ~5%).
5. Own container/user/folder; never the pool's Python, packages, Ray, /root/code, /root/wt or inputs. No reboot or
   WSL change without telling FLATS. Unreadable scan status = do not run.
6. Factory must still run with the helpers off. One comparison = one machine type and one commit. No silent retries.
7. The full scan of about 2027-01-18: helpers all FLATS's, the PC stays Factory's.

## Order
1. Factory speed-up pass (its `speed` worktree is under way): skip unchanged work, run only affected tests, no
   repeated suites across worktrees.
2. Equality test on a laptop's Linux between scans: full suite + 14-size byte comparison at one commit. Stop if it fails.
3. Factory queue (commit + command + output folder) with sweeps and seeds on the helpers; then test suites.
4. Side-by-side trial during a scan.
5. PC to Linux only if FLATS should borrow it, or steps 2-3 show it pays: BIOS setting, WSL2, reboot, idle-aware
   thread count, ~6 GB kept free for Windows, FLATS identical-answers proof (AVX-512 pin).
