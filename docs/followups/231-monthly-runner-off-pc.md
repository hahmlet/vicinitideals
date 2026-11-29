# 231. One monthly runner for the 1st-of-month credit jobs, and where it runs

231. [Claude] [Steph: where it runs] [scan: NO]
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
   - (a) **This PC, scheduled** (Windows task on the 1st). Least work. Needs the PC on, and the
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

   **Memory note:** credit workers already run with `--bare`. They get CLAUDE.md plus the rules
   file and none of Steph's memory folder, so moving them loses nothing they use today.
