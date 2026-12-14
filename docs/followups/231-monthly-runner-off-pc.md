# 231. One monthly runner for the monthly credit jobs (run day the 8th), and where it runs

231. [Claude] [scan: NO]
   **DECIDED 12-01 (Steph): it lives on VM 104 `docker-ai`**, the VM meant for AI agents in
   Docker, as its own container. Measured 12-01: Debian 12, 8 cores, 16 GB (14 GB free, load
   ~0.1), disk 99 GB with only 15 GB free (docker 19 GB). No GPU passed through (virtual VGA
   only; the old gpu_test/ollama/qdrant files are leftovers). Running there: a Grafana/Loki/
   Prometheus/Portainer stack, postgres+redis, flower (unhealthy), and `scraper-worker-1`
   (gresham-scraper) crash-looping -- 54,173 restarts, its redis at 192.168.1.183 is gone.
   The VM's root has an ssh key (id_ed25519), so the runner container must NOT mount /root or
   the docker socket; give it its own volume, outbound-only network, the key in a file only it
   reads. Before building: grow the disk (+40 GB, same recipe as VM 114) or sync only the books
   the jobs need (building-codes 377 MB; skip ssurgo 8.3 GB); ask Steph before stopping the
   dead scraper. Target: built and proven before 2027-01-08; Dec 8 runs from this PC.
   12-01: Steph said seal it off (approved), kill and delete the scraper (DONE: container, image,
   folder; 26 GB free after clearing build cache). Disk grow held: the host pool is 92% (item 241).
   Opened 2026-11-28. Steph asked: (1) should the monthly jobs be dedicated agents, and (2) should
   some run off the home PC, e.g. in Claude Duet?

   **Findings (11-28):**
   - **Claude Duet** is not a fit. It is a personal assistant (Gmail, Calendar, Drive, Slack,
     QuickBooks, and a cloud browser) and has no repo, shell or code execution. It bills to the
     subscription's usage, not the API credit, and cannot reach 114/137/138.
     Sources: claude.com/resources/articles/claude-duet,
     support.claude.com/en/articles/17631495, claude.com/resources/articles/claude-duet-safety-privacy-and-security.
   - The monthly jobs need little "agent". Two are already plain scripts with a cited batch
     (item 230): `scripts/code_change_read.py` and `scripts/building_code_watch.py --read`.
     Only the security pass and "do we have everything?" need a worker with tools
     (`credit_worker.py` plus the briefs t3-security-patches.md and t2-template.md).

   **Proposal:** one script, `scripts/monthly_credit.py`, that runs the standing orders in item 217
   in order with a budget for each: security worker -> paced sweep -> code-change read ->
   building-code watch -> completeness for each place. It writes one summary report. The FLATS
   Primary Agent (or Steph) reviews it, and nothing ships without the coordinator.

   **Where it runs (Steph to pick):**
   - (a) **This PC, scheduled** (Windows task on the 8th). Least work. Needs the PC on, and the
     workers keep Steph's Windows user (item 217 isolation note).
   - (b) **Own small LXC on Proxmox** (like ci-runner 138). Runs with the PC off. The key lives
     only there, and a worker that goes wrong can reach nothing on the PC, which closes the 217
     isolation item. One-time setup: repo clone, uv, Playwright, the held building-code PDFs
     synced from data/flats/books (gitignored), and an outbound-only firewall. The code store
     (flats/provenance/docs) is in git, so the sweep needs nothing synced.
   - (c) **Anthropic-hosted (Managed Agents)**. Fully independent of the home network and bills to
     the API credit. Cannot reach 137/138/114 or the gitignored books, so it fits the security
     pass and the sweep only. More rebuild.
   Recommendation: (b).

   **Hand-off to the coordinator (proposed 11-28, for option b):** one direction only; the
   container never gets write access to GitHub, the PC or 114.
   - The runner writes `summary.md` (what ran, cost, findings, a "needs you" list) plus each
     job's full report into `runs/<date>/` on the container.
   - Code changes (the security bumps) are commits on a local branch there. The PC fetches that
     branch over ssh, then the coordinator reviews, runs ci_local, merges and deploys as now.
   - A SessionStart hook (like the daily CI line) prints "Monthly run <date>: done, $X, N to look
     at", so the next session sees it without being told. Optionally, a phone notification.
   - The coordinator triages the findings: fix it, file a FOLLOWUPS item, or ask Steph.
   A script cannot message a Claude session directly; a file plus the hook is the dependable path.

   **Stopgap BUILT 12-01:** `scripts/credit_due.py` + a line in the local SessionStart hook
   (.claude/settings.local.json): from the 8th every session says the month's jobs are due,
   until `python scripts/credit_due.py --done`.

   **Steph 11-28 follow-on: move the whole workspace (VS Code + Claude) to Proxmox and remote in?**
   Measured 11-28. Proxmox host: i5-14600KF, 20 threads, 94 GB, load ~23 (saturated), ~12 GB
   free. This PC: i7-11700F, 16 threads, 32 GB. Findings: (1) nothing here uses a GPU (Claude runs
   at Anthropic; the scan is CPU geometry), so the 3080 vs 3070 doesn't matter. (2) The host has no
   spare room for a coordinator plus test runs without slowing 137/138; it would need RAM/CPU
   reclaimed from other boxes first. (3) Spare laptops as scan workers: not worth it now (copying the
   data, keeping versions identical, merging and tracing results; laptops sleep). If scan wait
   hurts again, try this PC as one extra worker first. Recommendation given: keep coordinating
   on Windows, put only the small monthly runner on Proxmox. No decision from Steph yet.

   **Memory note:** credit workers already run with `--bare`. They get CLAUDE.md plus the rules
   file and none of Steph's memory folder, so moving them loses nothing they use today.

   **LIVE 12-12 (lane runner-231, main 6725d4d82, deployed):** scripts/monthly_credit.py (jobs in item-217 order, $150 monthly cap for the runner, per-job budgets, resumable), ops/monthly-runner/ (non-root container, no /root, no docker socket, egress firewall: internet only, read-only https clone), scripts/monthly_fetch.py (PC pulls runs/<date>/ + any security branch over ssh, books the cost into the PC spending log). Timer fires 2027-01-08 17:00 UTC on main. Coordinator calls: $150 of the $200 for the runner; security audit uses public advisory lists (no GitHub login inside). Next: read the first run after Jan 8.
