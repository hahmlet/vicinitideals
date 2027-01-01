"""Local CI gate: run the test suites on this PC before anything is pushed to main.

GitHub CI took ~1.5 h per push on its shared runners (FOLLOWUPS 128); the same
suites run in minutes here. So the gate moved: every push to ``main`` must carry
a pass from this script, and GitHub runs the whole workflow once a day from a
clean checkout (it catches what only works on this PC -- an uncommitted file, a
Windows-only path).

Which suites run depends on what the push changes, at FOLDER level only. A FLATS
answer depends on YAML and text files no per-test tracker can see, so a finer
selection could skip the test that would have caught a wrong colour:

* bookkeeping only (follow-ups, ops notes, agent profiles) -> nothing;
* FLATS side (flats/, Lot Analysis/, data/flats/, scripts/flats_*) -> FLATS +
  quadfit suites + every tests/ file that mentions flats;
* app side (app/, tests/, alembic/, other scripts) -> FLATS suite (two of its
  files import app) + the whole tests/ suite, unit and integration;
* anything unclassified -> everything.

E2E is not run here: the app is not served locally, each change already runs its
E2E files against production after deploy, and the daily GitHub run covers the
full E2E suite.

Where: on the ci-runner container (LXC 138, ``ssh ci-runner``) when it answers
-- the commit is pushed to its clone and that commit's scripts/ci_runner.sh runs
the suites beside a throwaway Postgres, app suite 8 workers wide, about 4
minutes -- else on this PC (the app suite serial against VM 114's test database,
over an hour).

Usage::

    python scripts/ci_local.py              # gate HEAD vs origin/main, stamp on pass
    python scripts/ci_local.py --local      # this PC even if the runner is up
    python scripts/ci_local.py --remote     # the runner or fail
    python scripts/ci_local.py --all        # every suite regardless of scope
    python scripts/ci_local.py --rerun      # test again although this content has a pass
    python scripts/ci_local.py daily        # last daily GitHub run, red is loud
    python scripts/ci_local.py nightly      # FLATS nightly jobs: ok / STALE / unknown
    python scripts/ci_local.py check-push   # git pre-push hook (reads stdin)
    python scripts/ci_local.py install-hook # write .git/hooks/pre-push

Stamps live in the shared git dir (``<git-common-dir>/ci_local/``), so every
worktree sees them. Stdlib only: the hook runs with whatever ``python`` is on PATH.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ZERO = "0" * 40

#: Paths no test reads. A push touching only these needs no gate.
BOOKKEEPING_PREFIXES: tuple[str, ...] = (
    ".claude/",
    ".github/skills/",
    "docs/",
)
#: docs/ files that tests DO read (tests/docs/, tests/engines/, tests/exporters/).
DOCS_READ_BY_TESTS: tuple[str, ...] = (
    "docs/DATA_MODEL.md",
    "docs/FINANCIAL_MODEL.md",
    "docs/feature-plans/",
)
BOOKKEEPING_FILES: tuple[str, ...] = (".gitignore", "LICENSE")

FLATS_SIDE: tuple[str, ...] = (
    "flats/",
    "Lot Analysis/",
    "data/flats/",
    "scripts/flats_",
    "scripts/check_flats_firewall.py",
)
APP_SIDE: tuple[str, ...] = (
    "app/",
    "tests/",
    "alembic/",
    "alembic.ini",
    "scripts/",
) + DOCS_READ_BY_TESTS

SUITES = ("ruff", "firewall", "flats", "quadfit", "app_flats", "app_all")

#: The ci-runner container's clone (LXC 138, reached by the ssh alias in CI_RUNNER,
#: default "ci-runner"). Commits under test are pushed to its refs/ci/<sha>.
RUNNER_REPO = "/root/ci/repo"
#: One run at a time on the runner (FOLLOWUPS 262): 12 GB and no swap, so two runs crash
#: each other's workers, and two runs of one commit share /root/ci/wt/<sha>. The lock is
#: held by the remote shell for the whole run (an orphaned run keeps holding it).
RUNNER_LOCK = "/root/ci/runner.lock"
LOCK_WAIT_S = 5400


def git(*args: str, check: bool = True) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=check
    ).stdout.strip()


def repo_root() -> Path:
    return Path(git("rev-parse", "--show-toplevel"))


def stamp_dir() -> Path:
    common = Path(git("rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = (Path.cwd() / common).resolve()
    d = common / "ci_local"
    (d / "logs").mkdir(parents=True, exist_ok=True)
    return d


def _norm(p: str) -> str:
    return p.replace("\\", "/").strip().strip('"')


def side(path: str) -> str:
    """'book', 'flats', 'app' or 'shared' for one changed path."""
    p = _norm(path)
    if any(p.startswith(d) for d in DOCS_READ_BY_TESTS):
        return "app"
    if p in BOOKKEEPING_FILES or any(p.startswith(b) for b in BOOKKEEPING_PREFIXES):
        return "book"
    if "/" not in p and p.endswith(".md"):
        return "book"
    if any(p.startswith(f) for f in FLATS_SIDE):
        return "flats"
    if any(p.startswith(a) for a in APP_SIDE):
        return "app"
    return "shared"


def suites_for(files: list[str]) -> set[str]:
    sides = {side(f) for f in files}
    sides.discard("book")
    if not sides:
        return set()
    need = {"ruff", "firewall"}
    if "shared" in sides:
        return set(SUITES) - {"app_flats"}
    if "flats" in sides:
        need |= {"flats", "quadfit", "app_flats"}
    if "app" in sides:
        need |= {"flats", "app_all"}
        need.discard("app_flats")
    return need


def covers(have: set[str], need: set[str]) -> bool:
    """True if a stamp's suites satisfy what a push needs."""
    if "app_all" in have:
        have = have | {"app_flats"}
    return need <= have


def _diff_names(*revs: str) -> list[str] | None:
    """Paths ``git diff`` names for these revisions; None when git could not answer.

    ``--no-renames``: a code file moved under ``docs/`` must show its old path too, or
    the move reads as bookkeeping.
    """
    got = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", *revs],
                         capture_output=True)
    if got.returncode != 0:
        return None
    return [_norm(x) for x in got.stdout.decode("utf-8", "surrogateescape").split("\0") if x.strip()]


def changed(base: str, head: str = "HEAD") -> list[str]:
    files = _diff_names(f"{base}...{head}") or _diff_names(base, head)
    if files is None:
        # Never "no files changed": an unanswered diff would read as nothing to test.
        raise SystemExit(f"ci_local: git cannot compare {base} with {head} -- run git fetch, then try again.")
    return files


def tested_content(rev: str) -> str:
    """One hash over every file of ``rev`` that is not bookkeeping: path, mode and blob.

    Two commits with the same hash give every suite the same input, whatever their
    history (a branch rebased over docs-only commits keeps its hash).
    """
    out = subprocess.run(["git", "ls-tree", "-r", "-z", "--full-tree", rev],
                         capture_output=True, check=True).stdout
    h = hashlib.sha256()
    for entry in out.split(b"\0"):
        if entry and side(entry.partition(b"\t")[2].decode("utf-8", "surrogateescape")) != "book":
            h.update(entry + b"\0")
    return h.hexdigest()


def code_files(files: list[str]) -> list[str]:
    return sorted({f for f in files if side(f) != "book"})


def carried(content: str, files: list[str], need: set[str]) -> dict | None:
    """The newest pass that already covers this exact content, or None.

    ``files`` is what the push changes. The suites see only the content, but the firewall
    also reads the list of changed files, so the pass must have checked every one of them
    (more is fine: a breach is two files together, and fewer files hold fewer pairs).
    Stamps older than FOLLOWUPS 321 hold neither field and never carry.
    """
    best = None
    for path in stamp_dir().glob("*.json"):
        st = load_stamp(path.stem)
        if (
            st is not None
            and st.get("content") == content
            and isinstance(st.get("code_files"), list)
            and set(code_files(files)) <= set(st["code_files"])
            and covers(set(st.get("suites", [])), need)
            and (best is None or st.get("at", "") > best.get("at", ""))
        ):
            best = st
    return best


def flats_test_files(root: Path) -> list[str]:
    """tests/ files (not e2e) that mention flats -- the app tests a FLATS change can reach."""
    hits = []
    for path in sorted((root / "tests").rglob("test_*.py")):
        rel = path.relative_to(root).as_posix()
        if rel.startswith("tests/e2e/"):
            continue
        if "flats" in path.read_text(encoding="utf-8", errors="ignore"):
            hits.append(rel)
    return hits


#: An idle worker takes tests off a busy one. xdist's default hands each worker long
#: runs of neighbouring tests up front, so one that drew a file of slow tests kept the
#: whole suite waiting on it for 9 minutes (FOLLOWUPS 321).
SPREAD = ["--dist", "worksteal"]


def commands(root: Path, base: str, need: set[str]) -> dict[str, list[str]]:
    uv = ["uv", "run", "--no-sync"]
    cmds = {
        "ruff": uv + ["ruff", "check", "app/", "tests/", "flats/", "scripts/"],
        "firewall": uv + ["python", "scripts/check_flats_firewall.py", "--base", base],
        # 7 workers, not one a core: 12 beside app_all filled the runner's 12 GB, and the
        # kernel killed the workers one batch test starts (2026-12-24, two gates in a row).
        # 9 filled it again as the suite grew (2027-01-01, two gates, two workers killed in each).
        "flats": uv + ["pytest", "flats/tests", "-q", "-n", "7", *SPREAD, "-p", "no:cacheprovider"],
        "quadfit": uv + ["pytest", "Lot Analysis/quadfit/tests", "-q", "-n", "auto",
                         *SPREAD, "-p", "no:cacheprovider"],
        "app_all": uv + ["pytest", "tests/", "-q", "-rs", "--timeout=300",
                         "--ignore=tests/e2e", "-p", "no:cacheprovider"],
    }
    if "app_flats" in need:
        cmds["app_flats"] = uv + ["pytest", "-q", "-rs", "--timeout=300",
                                  "-p", "no:cacheprovider", *flats_test_files(root)]
    # Each pytest process makes its own throwaway database (tests/conftest.py,
    # uuid-named), so the app suite can be sharded where the database sits beside
    # the tests (the ci-runner). Over the network to VM 114 it stays serial.
    workers = os.environ.get("CI_LOCAL_APP_WORKERS")
    if workers:
        for name in ("app_all", "app_flats"):
            if name in cmds:
                cmds[name] += ["-n", workers, *SPREAD]
    return {k: v for k, v in cmds.items() if k in need}


def porcelain_paths(text: str) -> list[str]:
    """Paths from `git status --porcelain` output. Unstripped: the first column may be a space."""
    return [_norm(line[3:].split(" -> ")[-1]) for line in text.splitlines() if len(line) > 3]


def dirty_code(root: Path) -> list[str]:
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                         capture_output=True, text=True).stdout
    return [f for f in porcelain_paths(out) if side(f) != "book"]


def runner_reachable(runner: str) -> bool:
    try:
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", runner, "true"],
                              capture_output=True, timeout=15).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def locked(command: str, head: str) -> str:
    """Wrap a runner command in the runner lock: wait (saying so) while another run holds
    it, give up after LOCK_WAIT_S, and record who holds it."""
    return (f"exec 9>>{RUNNER_LOCK}; "
            f"if ! flock -n 9; then echo \"ci_local: runner busy ($(cat {RUNNER_LOCK}.who 2>/dev/null)); waiting\"; "
            f"flock -w {LOCK_WAIT_S} 9 || {{ echo 'ci_local: runner still busy, gave up'; exit 75; }}; fi; "
            f"echo \"{head[:12]} since $(date -u +%H:%MZ)\" > {RUNNER_LOCK}.who; "
            f"{command}")


def run_remote(runner: str, head: str, base_sha: str, need: set[str]) -> int:
    """Test HEAD on the ci-runner container: push the commit there, run
    scripts/ci_runner.sh from that commit, stream its output back."""
    push = subprocess.run(["git", "push", "-q", "--no-verify", f"{runner}:{RUNNER_REPO}",
                           f"+{head}:refs/ci/{head}"], capture_output=True, text=True)
    # --no-verify is safe here: it skips this script's own pre-push check, which
    # only guards refs/heads/main, for a push to the runner's private refs/ci/.
    if push.returncode != 0:
        print(f"ci_local: could not push to {runner}: {push.stderr.strip()[:300]}")
        return 3
    remote = locked(f"git -C {RUNNER_REPO} show {head}:scripts/ci_runner.sh | "
                    f"bash -s {head} {base_sha} {','.join(sorted(need))}", head)
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30",
                           runner, remote]).returncode


def run_gate(args: argparse.Namespace) -> int:
    root = repo_root()
    os.chdir(root)
    if args.here:
        return run_suites(root, args.base, set(args.suites.split(",")) - {""}, "HEAD")
    dirty = dirty_code(root)
    if dirty:
        print("ci_local: uncommitted code changes -- commit them first, the stamp is for HEAD:")
        print("  " + "\n  ".join(dirty[:20]))
        return 2
    git("fetch", "-q", "origin", "main", check=False)
    base = args.base
    head = git("rev-parse", "HEAD")
    files = changed(base)
    need = set(SUITES) - {"app_flats"} if args.all else suites_for(files)
    if not need:
        print(f"ci_local: {len(files)} changed file(s) vs {base}, all bookkeeping -- nothing to run.")
        write_stamp(head, need, {}, base, files)
        return 0
    if not args.rerun:
        st = carried(tested_content(head), files, need)
        if st is not None:
            if st["sha"] != head:
                write_stamp(head, set(st["suites"]), {}, base, files, where=st.get("where", "pc"),
                            carried_from=st.get("carried_from") or st["sha"])
            print(f"ci_local: {head[:8]} is covered by the pass on {st['sha'][:8]} (identical outside "
                  "bookkeeping) -- nothing to run; safe to push. (--rerun tests it again.)")
            return 0
    runner = os.environ.get("CI_RUNNER", "ci-runner")
    if not args.local and runner_reachable(runner):
        print(f"ci_local: {head[:8]} vs {base} -- {len(files)} file(s); testing on {runner}: "
              f"{', '.join(sorted(need))}")
        t0 = time.time()
        rc = run_remote(runner, head, git("rev-parse", base), need)
        if rc != 0:
            print(f"ci_local: FAILED on {runner} (exit {rc}) -- no stamp written; do not push.")
            return 1
        write_stamp(head, need, {"total": round(time.time() - t0)}, base, files, where=runner)
        print(f"ci_local: PASSED on {runner} in {time.time() - t0:.0f}s -- stamp written for "
              f"{head[:8]}; safe to push.")
        return 0
    if args.remote:
        print(f"ci_local: {runner} is not reachable and --remote was given.")
        return 3
    print(f"ci_local: {runner} not reachable -- testing on this PC.")
    rc = run_suites(root, base, need, head)
    if rc == 0:
        write_stamp(head, need, LAST_SECS, base, files)
        print(f"ci_local: PASSED -- stamp written for {head[:8]}; safe to push.")
    return rc


LAST_SECS: dict = {}


def run_suites(root: Path, base: str, need: set[str], head: str) -> int:
    """Run the named suites here and print a summary. 0 = all passed."""
    head = git("rev-parse", head)
    cmds = commands(root, base, need)
    logs = stamp_dir() / "logs"
    print(f"ci_local: {head[:8]} vs {base[:12]} -- running {', '.join(sorted(cmds))}", flush=True)

    # Serial, the app suite is DB-bound and the FLATS suites CPU-bound and
    # sharded: run it alongside the rest instead of after it. Sharded (the
    # runner) it is CPU-bound too, and alongside them its slowest tests passed
    # the 120 s timeout -- so there it runs after them, on the whole machine. The
    # timeout is 300 s: the runner shares a host with 137, whose bridge runs can
    # push the word-card tests past 120 s (2026-11-08, three gates in a row).
    results: dict[str, dict] = {}
    procs: dict[str, tuple[subprocess.Popen, float, Path]] = {}
    app = [n for n in ("app_all", "app_flats") if n in cmds]
    sharded = bool(os.environ.get("CI_LOCAL_APP_WORKERS"))
    for name in [] if sharded else app:
        log = logs / f"{head[:8]}-{name}.log"
        procs[name] = (subprocess.Popen(cmds[name], stdout=log.open("w", encoding="utf-8"),
                                        stderr=subprocess.STDOUT), time.time(), log)
    for name in ("ruff", "firewall", "flats", "quadfit", *(app if sharded else [])):
        if name not in cmds:
            continue
        log = logs / f"{head[:8]}-{name}.log"
        t0 = time.time()
        with log.open("w", encoding="utf-8") as fh:
            rc = subprocess.run(cmds[name], stdout=fh, stderr=subprocess.STDOUT).returncode
        results[name] = report(name, rc, time.time() - t0, log)
    for name, (proc, t0, log) in procs.items():
        rc = proc.wait()
        results[name] = report(name, rc, time.time() - t0, log)

    failed = [n for n, r in results.items() if r["rc"] != 0]
    if failed:
        print(f"ci_local: FAILED {', '.join(failed)} -- no stamp written; do not push.")
        for n in failed:
            tail = results[n]["log"].read_text(encoding="utf-8", errors="ignore").splitlines()[-30:]
            print(f"--- {n} (last 30 lines of {results[n]['log']}) ---")
            print("\n".join(tail))
        return 1
    LAST_SECS.update({n: round(r["secs"]) for n, r in results.items()})
    return 0


def report(name: str, rc: int, secs: float, log: Path) -> dict:
    last = ""
    lines = log.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
    if lines:
        last = lines[-1][:110]
    print(f"  {'ok  ' if rc == 0 else 'FAIL'} {name:<9} {secs:6.0f}s  {last}")
    return {"rc": rc, "secs": secs, "log": log}


def write_stamp(head: str, suites: set[str], secs: dict, base: str, files: list[str],
                where: str = "pc", carried_from: str | None = None) -> None:
    rec = {
        "sha": head,
        "where": where,
        "suites": sorted(suites),
        "seconds": secs,
        "base": base,
        "base_sha": git("rev-parse", base, check=False),
        "files": len(files),
        # What a rebased twin of this commit is matched on (see carried()).
        "content": tested_content(head),
        "code_files": code_files(files),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if carried_from:
        rec["carried_from"] = carried_from
    (stamp_dir() / f"{head}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")


def load_stamp(sha: str) -> dict | None:
    p = stamp_dir() / f"{sha}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None


def check_push(_: argparse.Namespace) -> int:
    """pre-push hook: a push to main needs a passing stamp covering its changes."""
    blocked = False
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        _local_ref, local_sha, remote_ref, remote_sha = parts
        if remote_ref != "refs/heads/main" or local_sha == ZERO:
            continue
        base = remote_sha if remote_sha != ZERO else "origin/main"
        pushed = changed(base, local_sha)
        need = suites_for(pushed)
        if not need:
            print("ci_local: push is bookkeeping only -- no tests needed.")
            continue
        # The newest stamped commit on the pushed line, with only bookkeeping after it.
        stamped = None
        for sha in git("rev-list", "--max-count=40", local_sha).splitlines():
            st = load_stamp(sha)
            if st is not None:
                stamped = st
                break
        ok = False
        if stamped is not None:
            after = code_files(changed(stamped["sha"], local_sha))
            before = suites_for(changed(base, stamped["sha"]))
            ok = not after and covers(set(stamped["suites"]), before)
        if not ok:
            # A rebase over bookkeeping-only commits leaves the pass on the old commit,
            # off this line: take it only for exactly the same tested content.
            twin = carried(tested_content(local_sha), pushed, need)
            if twin is not None:
                stamped, ok = twin, True
        if ok:
            print(f"ci_local: push covered by the local pass on {stamped['sha'][:8]} "
                  f"({', '.join(stamped['suites']) or 'bookkeeping'}).")
        else:
            blocked = True
            print("ci_local: PUSH TO MAIN BLOCKED -- no local test pass covers it.")
            print(f"  needs: {', '.join(sorted(need))}")
            print("  run:   uv run python scripts/ci_local.py   (then push again)")
    daily(argparse.Namespace(session=False), quiet_green=True)
    return 1 if blocked else 0


def daily(args: argparse.Namespace, quiet_green: bool = False) -> int:
    """Report the newest finished daily (or manual) GitHub run. Red is loud."""
    if shutil.which("gh") is None:
        print("Daily GitHub CI: status unknown (gh not installed).")
        return 0
    try:
        out = subprocess.run(
            ["gh", "run", "list", "--workflow", "ci.yml", "--limit", "20", "--json",
             "databaseId,event,status,conclusion,headSha,createdAt,url"],
            capture_output=True, text=True, timeout=12,
        ).stdout
        runs = json.loads(out or "[]")
    except (subprocess.TimeoutExpired, ValueError, OSError):
        print("Daily GitHub CI: status unknown (gh did not answer).")
        return 0
    runs = [r for r in runs if r.get("event") in ("schedule", "workflow_dispatch")]
    done = [r for r in runs if r.get("status") == "completed"]
    if not done:
        print("Daily GitHub CI: no daily run has finished yet.")
        return 0
    r = done[0]
    when = datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))
    age_h = (datetime.now(timezone.utc) - when).total_seconds() / 3600
    stamp = f"{r['headSha'][:8]}, {when:%Y-%m-%d %H:%M} UTC"
    if r.get("conclusion") != "success":
        jobs = ""
        try:
            j = subprocess.run(["gh", "run", "view", str(r["databaseId"]), "--json", "jobs"],
                               capture_output=True, text=True, timeout=12).stdout
            bad = [x["name"] for x in json.loads(j).get("jobs", [])
                   if x.get("conclusion") not in ("success", "skipped")]
            jobs = "; failed: " + ", ".join(bad) if bad else ""
        except (subprocess.TimeoutExpired, ValueError, OSError):
            pass
        print(f"!!! DAILY GITHUB CI IS RED ({r.get('conclusion')}, {stamp}{jobs}).")
        print(f"!!! Fix it before other work, then re-run: gh workflow run ci.yml. {r['url']}")
        return 0
    if age_h > 30:
        print(f"!!! Daily GitHub CI has not finished a run since {stamp} ({age_h:.0f} h). "
              "Check the schedule: gh workflow view ci.yml")
        return 0
    if not quiet_green:
        print(f"Daily GitHub CI: green ({stamp}).")
    return 0


#: A nightly job older than this has missed at least one night (it runs every 24 h).
NIGHTLY_STALE_HOURS = 36
NIGHTLY_URL = "https://viciniti.deals"  # public site name, overridable below


def _env_file_value(name: str) -> str:
    """``name`` from a .env in this checkout or the main one; "" if absent."""
    roots = [repo_root()]
    common = git("rev-parse", "--git-common-dir", check=False)
    if common:
        roots.append((Path(common) if Path(common).is_absolute() else repo_root() / common).resolve().parent)
    for root in roots:
        try:
            lines = (root / ".env").read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip("\"'")
    return ""


def _parse_when(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def nightly_line(status: dict, now: datetime | None = None) -> str:
    """The session-start line for the FLATS nightly jobs (FOLLOWUPS 268).

    STALE when the flag sync or the check report is missing or older than
    :data:`NIGHTLY_STALE_HOURS`; otherwise ok. ``status`` is the body of
    ``/api/flats/nightly-status``.
    """
    now = now or datetime.now(timezone.utc)
    sync = _parse_when(status.get("last_flag_sync_ok"))
    check = _parse_when(status.get("last_check_report"))
    limit = NIGHTLY_STALE_HOURS * 3600
    stale = any(w is None or (now - w).total_seconds() > limit for w in (sync, check))
    if not stale:
        return "FLATS nightly: ok"
    last = f"{sync:%Y-%m-%d}" if sync is not None else "never"
    return f"FLATS nightly: STALE (flag sync last ok {last})"


def fetch_nightly_status() -> dict:
    """Ask the live site (no key needed); raises on any failure (the caller reports "unknown")."""
    # The route is public; a key, when this PC has one, is still sent.
    key = os.environ.get("VICINITIDEALS_API_KEY") or _env_file_value("VICINITIDEALS_API_KEY")
    base = os.environ.get("VICINITIDEALS_BASE_URL") or os.environ.get("APP_BASE_URL") or NIGHTLY_URL
    req = urllib.request.Request(f"{base.rstrip('/')}/api/flats/nightly-status",
                                 headers={"User-Agent": "vicinitideals-ci-local",
                                          **({"X-API-Key": key} if key else {})})
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - our own site
        return json.loads(resp.read().decode("utf-8"))


def nightly(_: argparse.Namespace | None = None) -> int:
    """Print the FLATS nightly line. Never fails: session start must not break."""
    try:
        print(nightly_line(fetch_nightly_status()))
    except Exception as exc:  # noqa: BLE001 - any failure is "unknown", never a crash
        reason = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        print(f"FLATS nightly: unknown ({reason[:120]})")
    return 0


HOOK = """#!/bin/sh
# Installed by scripts/ci_local.py install-hook (FOLLOWUPS 128): a push to main
# needs a local test pass. Older worktrees without the script use main's copy.
script=scripts/ci_local.py
[ -f "$script" ] || script="$(git rev-parse --git-common-dir)/../scripts/ci_local.py"
exec python "$script" check-push "$@"
"""


def install_hook(_: argparse.Namespace) -> int:
    hooks = git("config", "--get", "core.hooksPath", check=False) or str(
        Path(git("rev-parse", "--git-common-dir")) / "hooks")
    path = Path(hooks) / "pre-push"
    if path.exists() and "ci_local" not in path.read_text(encoding="utf-8", errors="ignore"):
        print(f"ci_local: {path} exists and is not ours -- not overwriting.")
        return 1
    path.write_text(HOOK, encoding="utf-8", newline="\n")
    path.chmod(0o755)
    print(f"ci_local: pre-push hook written to {path}")
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="origin/main", help="What the push is compared against.")
    ap.add_argument("--all", action="store_true", help="Run every suite regardless of scope.")
    ap.add_argument("--local", action="store_true", help="Test on this PC even if the runner is up.")
    ap.add_argument("--remote", action="store_true", help="Test on the runner or fail.")
    ap.add_argument("--rerun", action="store_true",
                    help="Test again even if this exact content already has a pass.")
    ap.add_argument("--here", action="store_true",
                    help="(runner side) run --suites in this checkout; no stamp.")
    ap.add_argument("--suites", default="", help="(with --here) comma-separated suites.")
    sub = ap.add_subparsers(dest="cmd")
    hook = sub.add_parser("check-push")
    # git hands a pre-push hook the remote's name and URL; the refs come on stdin.
    hook.add_argument("remote", nargs="*")
    d = sub.add_parser("daily")
    d.add_argument("--session", action="store_true")
    sub.add_parser("nightly")
    sub.add_parser("install-hook")
    return ap


def main() -> int:
    args = parser().parse_args()
    if args.cmd == "check-push":
        return check_push(args)
    if args.cmd == "daily":
        rc = daily(args)
        nightly()
        return rc
    if args.cmd == "nightly":
        return nightly(args)
    if args.cmd == "install-hook":
        return install_hook(args)
    return run_gate(args)


if __name__ == "__main__":
    sys.exit(main())
