security-patches -- fix the locked packages that carry a published advisory (FOLLOWUPS 217, tier 1, run day)

You are in a git worktree on branch `{BRANCH}`, inside the monthly runner container (no GitHub
credentials, no `gh`, no Postgres). Goal: every advisory listed below fixed by upgrading the
locked versions in `uv.lock`, nothing else changed in behaviour.

The runner's audit (pip-audit against the exported lock, this morning) found:

{AUDIT}

Held on purpose, do NOT move: the pypdf pin in pyproject. Our own PDF reader (flats/provenance/pdf_hold.py)
runs on pypdf's parser, so a new minor version can move stored code text. A fix INSIDE the pin: take it. A
fix outside the pin: report it, saying it needs `scripts/flats_pdf_corpus.py check` first.

Steps:
1. `uv lock --upgrade-package <name>` per package above, then `uv sync --all-extras`
   (never plain `uv sync` -- it strips the api/worker/gis extras). Prefer the newest release in
   the same major unless the fix needs a new major.
2. Keep the `mcp>=1.10,<2` pin in pyproject unless fastapi-mcp now has a release that
   supports mcp 2.x; if an mcp advisory needs mcp 2.x and fastapi-mcp does not support
   it, leave mcp and say so (an mcp 2.0 rebuild crash-looped the API in July).
3. Tests: `uv run pytest flats/tests -q -n 2` and
   `uv run pytest tests/ -q -m unit --ignore=tests/e2e`, plus `uv run ruff check app/ tests/ flats/ scripts/`.
   A test that needs a Postgres test database cannot run here: name it and move on.
   Fix only breakage the upgrades caused, the smallest way.
4. Commit on this branch (`git add uv.lock` and any file you had to change, by path) with a
   message listing each package old -> new version. Do not push; the coordinator fetches the
   branch from the runner.

Report: table of package / old / new / advisories it fixes; anything left unfixed and why;
test results with counts; any code you had to change, with path#line.
