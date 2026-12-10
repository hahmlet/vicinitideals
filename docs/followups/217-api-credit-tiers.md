# 217. Spend the monthly Claude API credit in three tiers (Steph 2026-11-27: $200/month now, this month's expires ~2026-11-30)

217. [Claude] [Steph: API key] [scan: NO (nothing written reaches a rule or an answer without the normal lane)]
   **Spend the monthly API credit in three tiers, never over the credit.** Steph 2026-11-27:
   the credit is now $200/month (item 54 assumed $100), this month's expires in 3 days, and
   nothing built for 54/55 was live (no code, no ANTHROPIC key in VM 114 .env -- checked).

   Steph's picks 2026-11-27 (strongest model, claude-opus-5-5, for everything):
   1. **Sure thing -- code-change check (item 54 core).** Free sweep first
      (`fetch --all --check`, started 11-27, log in gitignored data/flats/credit/); only
      documents whose cited lines changed are read by the model: unchanged / changed (new
      number) / removed / cannot_tell with a verbatim quote. Findings -> agent work list.
   2. **Maybe -- "do we have everything?"** Three completeness questions per encoded place,
      most greens first: (a) an overlay / special district / plan district the code or maps
      name that we have not read; (b) a cross-reference inside the code we have not
      followed; (c) a defined word used somewhere we have not found. Start from the existing
      ledgers (crossrefs/uncited/reach, hidden glossaries, overlay inventory) and report only
      what they miss, with path#line.
   3. **Bottomless, but aim $20 short -- development work the coordinator hands off**,
      billed to the API instead of the subscription; the last ~$20 goes to a green
      double-check (lot report + cited code + rulings -> right / wrong / can't tell with a
      quote; quote-backed wrongs read by Claude as a false-GREEN round). Declined for now:
      statewide scouting (item 55) as tier 3.

   **TIER 1, ahead of everything (Steph 2026-11-27: "this should be tier 1 before everything else"; "no one is doing security patches"):** clear the open
   Dependabot alerts -- 123 on 11-27, all in uv.lock, ~12 packages (Pillow/pillow, pypdf,
   aiohttp, PyJWT, tornado, soupsieve, urllib3, mcp, certifi, multidict, Mako); 4 critical
   are Pillow, certifi, PyJWT. Last cleared 2026-07-29 (memory
   project_dependabot_cleanup_2026_07: keep the mcp<2 pin unless fastapi-mcp supports 2.x;
   `uv sync --all-extras`; the image installs from uv.lock). Worker bumps on a branch and
   runs the full suite; the coordinator runs ci_local, deploys, checks smoke. Close stale
   dependabot PR #4. Steph 2026-11-27: this month the security pass has NO cap of its own, only the credit;
   it outranks tiers 2/3 for the money (a capped-out worker is continued, tier 3 waits).
   Standing order every month: security pass first, then the code-change
   check (now tier 1b), then tier 2, then tier 3.

   How it runs (no build needed -- speed): headless Claude Code workers on Steph's PC,
   `claude -p --bare --model claude-opus-5-5 --max-budget-usd N --output-format json`, key
   in the worker's environment only (never global settings, so the subscription session
   is never billed to it and vice versa), no MCP (cannot touch 114/137/production), dev
   work on worktree branches only -- the coordinator reviews, tests and ships. Ledger:
   gitignored data/flats/credit/ledger.jsonl, one row per worker with its reported cost;
   a worker is not launched if spent + its budget > $190. Steph also sets a $200 limit in
   the console. Last launch ~12 h before expiry.
   Status 11-27 night: key in (~/.anthropic-credit-key, this PC only). t1 security worker
   running (worktree security-deps). t1b done -> 218 ($2.77). t2 done -> 222 ($31.0).
   t3 build queue (data/flats/credit/run-t3.sh, $15 cap each, 3 at a time, worktrees
   ../vicinitideals-worktrees/credit-*): milwaukie-vegetation, clack-1009,
   gresham-far-buffer, oregon-city-thimble, hillsboro-stub, west-linn-38030, beaverton-cm;
   each leaves HANDOFF.md in its worktree; the coordinator reviews, merges and bounds them
   as ONE package. Green check (3 x $7): 30 live greens, seed 68, round-5 lots excluded,
   reports dumped read-only from 114 to data/flats/credit/greens/.
   11-28: t1 security SHIPPED -- 0fc9e926 + abd9367b (soupsieve 4.1.3, pypdf capped <6.20 ->
   item 224), ci_local green on 138, deployed, smoke PASS. Open alerts went 123 -> 18, all
   pypdf. PR #4 closed. t3 three branches finished, handed to the FLATS Primary Development
   Agent (item 222). Workers now test at -n 4 at most (13af421d).
   **12-01 SEALED ON THIS PC (Steph: "seal off the security"):** credit_worker.py now gives each
   worker an empty home folder (no ~/.ssh, ~/.gitconfig, ~/.claude), git hooks pointed at an
   empty folder, and refuses Write/Edit into any .git folder; tested with a real $0.01 run. Also:
   the ledger now counts only the current credit month (from the 7th), so November's $194.78
   no longer blocks December. Still open: a worker can run a script it wrote, as Steph's user;
   the container on VM 104 (item 231) closes that.
   **BEFORE NEXT MONTH -- worker isolation (security review 11-28, MEDIUM):** the allowlist
   lets a worker Write a file and then run it (`uv run python scripts/`, `uv run pytest`,
   git hooks via `git commit`), as Steph's Windows user with HOME inherited. A worker
   steered by hostile text in a fetched document could therefore run code on this PC. Fix
   options, cheapest first:
   - HOME/USERPROFILE set to an empty temp directory.
   - `git -c core.hooksPath=` on commits.
   - Deny Write/Edit outside the worktree and to .git/, scripts/, conftest.py.
   - Best: run workers in a container or VM with egress to api.anthropic.com only.
   Not done this month: 2 days left, and only repo-internal briefs remain.
   **STANDING ORDERS (Steph 2026-11-28; these replace the tier list above):**
   0. **RUN DAY = THE 8TH (Steph 12-01):** the credit refreshes on the 7th, not the 1st. Every
      job below runs from the 8th of each month; the first is 2026-12-08 ("trigger everything
      December 8th"). Sessions see a due notice from the 8th (`scripts/credit_due.py`, local
      SessionStart hook) until `python scripts/credit_due.py --done` marks the month finished.
   1. Security pass and code-change check: once each run day, and not again that month.
      **Dec 8 (Steph 12-01): security pass YES, code-change check SKIPPED** (it ran 11-27/28).
      Both run from Jan 8.
   2. The code-change check must read EVERY document. Nov: 89 ecode360 documents refused
      (HTTP 429; Cornelius 26, Tigard 23, Fairview 20, Happy Valley 11, Milwaukie 7, Lake
      Oswego 2). Fix: `fetch --all --check --pace 60 --retry-after 1800 --retries 3`
      (7b739466). `--paths-from` re-checks a refused list.
   3. Green spot-check: CUT. Do not run it.
   3b. Building-code watch (Steph 11-28): `scripts/building_code_watch.py --read`. Runs on the
       8th, with the security pass and the code-change check. Baseline taken 11-28, first
       real run 2026-12-08. Free unless something changed; the read costs well under $1.
   HOW THE TWO READS RUN (item 230, 11-28): as one cited Message Batch each, not a worker.
   Half price, no tools, and every quote is a pointer into the text that was sent.
   - Code-change read: `uv run python scripts/code_change_read.py --log <sweep log>` after the
     paced sweep. Report in data/flats/credit/reads/<date>-code-changes/.
   - Building-code watch: `building_code_watch.py --read`, which writes watch/runs/<date>/reading.md.
   RULE (11-28): any OTHER brief that carries fetched web text runs `credit_worker.py
   --read-only` (Read/Grep/Glob only), with --cwd set to the folder holding that text.
   4. "Do we have everything?" covers ALL places, not a sample: all 30 layers (29 places +
      _state). Done 11-27: Portland, Washington uninc, Clackamas uninc, Beaverton, Gresham,
      Oregon City, Hillsboro, West Linn, Milwaukie. December: the other 21 (~$75 at Nov's
      ~$3.50 a place; Lake Oswego included though switched off). From January: all 30
      each month (~$100) unless Steph trims it.
      12-01 check of the ledger: Nov's waves finished 27 of the 30 (all but Lake Oswego,
      Maywood Park and _state; brief t2-maywood-park.md exists, never run). Dec 8 = those 3
      (~$10); all 30 from Jan 8.
   Nov close (12-01): ledger total $194.78, over the $190 stop line, under the $200 console
   limit. Only one job ran past its own cap ($0.03); the rest is unexplained (a launch made
   outside credit_worker.py?). Harmless now that each month counts on its own.
   The rest of each month's credit goes to build jobs handed out by the FLATS Primary
   Development Agent.
   **Monthly cost estimate (from Nov actuals; green check since cut):**
   - Security ~$5-10 (Nov $7.82 cleared a 4-month backlog).
   - Code-change check ~$5 (Nov $2.77, but ~90 documents hit 429 and went unread).
   - Green check ~$7-15 (30-60 lots).
   - Critical total ~$20-30. Tier 2, rotating 3-5 places, ~$10-20.
   - That leaves ~$150 a month for build jobs, which actually cost $3-6 each against a $15
     cap.
   11-29 (Steph: ~$100 expiring in ~50 h, prioritise spend): wave C launched, 11 jobs, 3 at a time (data/flats/credit/run-t3c.sh; worktrees credit-stair-corner, -pypdf-lift, -ledger-blindspots, -slip-tig-bvt (read-only), -pdx-130215, -back-door-wall, -milwaukie-19700, -oc-r2-rear, -glossary-beyond, -crossref-nonbinding-a/-b). $106.49 spent before it.
   11-29 wave C results (local branches flats/credit-*, HANDOFF.md in each worktree, reports data/flats/credit/out/):
   stair-corner $2.98 (F-A/F-B/F-C built; coordinator: keep the general re-placement rule), pypdf-lift $2.08 (cap kept:
   6.20+ changes plain-mode line breaks -> second pass t3-pypdf-lift2 carries 6.19's line-break logic into the hold, book
   cache linked into the worktree), slip-tig-bvt $0.30, pdx-130215 $2.06 (coordinator: lot = site; lane in the landscaped
   5 ft setback held), back-door-wall $1.39 (whole-wall test kept, conservative; 5 Portland lots), milwaukie-19700 $1.87
   (ended early -- re-check), oc-r2-rear $0.59 (0 moves), glossary-beyond $1.72 (4 reading questions for a reading lane).
   Running: ledger-blindspots, crossref-nonbinding-a/b. Then tier 2 on the 18 places not yet checked (run-t2b.sh).

**Dec 8 run (2026-12-08):** security pass -- 0 open Dependabot alerts, nothing to do. Building-code watch: 1 change (reach-code acronyms renamed), no bearing ($0.01). Tier 2 last three layers: Maywood Park $0.19 (no code held; switched off), Lake Oswego $1.58, state $1.85 -> two possible false-GREEN gaps (state density exemption not scoped to Large Cities; OAR 660-046-0010(3)(a)(A)(iii) 100 ft riparian) -> Claude lane state-gaps. t3: text-bugs-222 $1.35 (branch flats/credit-text-bugs-222 c6b846e23, review at rel18 pack); note-links $1.08 BLOCKED -> Claude lane note-links. **FIXED 12-10 (the cause was the allow pattern, not trust: `Bash(uv run python scripts/:*)` needs a word break after `scripts/`; now `scripts/*`, tested live). Old note: headless credit workers cannot run `uv run python ...` (approval gate; the temp home's .claude.json lacks hasTrustDialogAccepted, so .claude/settings.json allow entries are ignored) -- only pytest runs. Pre-accept trust for the worker's --cwd in credit_worker.py's temp home, keeping the seal.**
