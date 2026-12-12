"""Bring the monthly credit run home from the runner on VM 104 (FOLLOWUPS 231). PC side.

One direction only: this PC reads from the runner over ssh; the runner has no way
to write to this PC, GitHub or VM 114. It fetches, for one run date:

- ``runs/<date>/`` (summary.md, summary.json, reports/, briefs/, logs) into
  ``../vicinitideals-worktrees/monthly-<date>/``;
- the security branch the run made (``monthly/security-<YYYY-MM>``), if it has
  commits past main, as a local branch with a worktree at
  ``../vicinitideals-worktrees/monthly-<date>/security-branch/`` for review;

and then records the run's cost as one ``spend`` row in this PC's credit ledger (so
the $190 stop line here counts what the runner spent) and marks the month's jobs
done for ``credit_due.py``::

    python scripts/monthly_fetch.py                 # the newest run
    python scripts/monthly_fetch.py --date 2027-01-08
    python scripts/monthly_fetch.py --notice        # one line if a run is waiting (SessionStart)

The runner is reached by the ssh name in ``$MONTHLY_RUNNER_SSH`` (default
``104-docker-ai``, an alias in ~/.ssh/config); its data is the docker volume
``$MONTHLY_RUNNER_VOLUME`` (default ``monthly-runner-data``).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _main_checkout(root: Path) -> Path:
    """The primary checkout, also when this runs from a worktree (the ledger lives there)."""
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=root, capture_output=True, text=True, check=True).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.CalledProcessError):
        return root


MAIN = _main_checkout(ROOT)
WORKTREES = MAIN.parent / "vicinitideals-worktrees"
CREDIT = MAIN / "data" / "flats" / "credit"
FETCHED = CREDIT / "monthly"  # fetched-<date> markers live beside credit_due's <YYYY-MM>.done
HOST = os.environ.get("MONTHLY_RUNNER_SSH", "104-docker-ai")
VOLUME = os.environ.get("MONTHLY_RUNNER_VOLUME", "monthly-runner-data")
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=6"]


# Everything read from the runner is untrusted: the box is sealed off precisely because a
# worker inside it might go wrong. A date or month goes into ssh commands on VM 104 and
# into local paths only after it matches these shapes exactly.
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}(-dry)?")
MONTH_RE = re.compile(r"\d{4}-\d{2}")


def checked(value: object, pattern: re.Pattern[str], what: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise RuntimeError(f"runner gave a bad {what}: {value!r}")
    return value


def ssh(command: str, *, binary: bool = False, timeout: float = 120) -> bytes | str:
    proc = subprocess.run(["ssh", *SSH_OPTS, HOST, command], capture_output=True,
                          text=not binary, timeout=timeout)
    if proc.returncode:
        err = proc.stderr if isinstance(proc.stderr, str) else proc.stderr.decode(errors="replace")
        raise RuntimeError(f"ssh {HOST}: {err.strip()[:300]}")
    return proc.stdout


def mountpoint() -> str:
    path = str(ssh(f"docker volume inspect -f '{{{{.Mountpoint}}}}' {VOLUME}")).strip()
    if not path.startswith("/"):
        raise RuntimeError(f"no volume {VOLUME} on {HOST}")
    return path


def latest(mp: str | None = None) -> dict:
    """The newest real run's one-line state; ``{}`` before the first one. One ssh call."""
    where = mp or f"$(docker volume inspect -f '{{{{.Mountpoint}}}}' {VOLUME})"
    return json.loads(str(ssh(f"cat \"{where}/runs/latest.json\" 2>/dev/null || echo '{{}}'",
                              timeout=15)))


# What a run folder may bring home: plain text reports in the run's own layout. A dot-name
# anywhere (.git, .claude, .envrc ...) or a top-level "security-branch" could make a later
# git or agent session in that folder run code, so it is skipped, not extracted.
TOP_DIRS = {"reports", "briefs"}
TEXT_SUFFIXES = {".md", ".json", ".txt", ".log", ".csv"}


def allowed_member(m: tarfile.TarInfo) -> bool:
    parts = [p for p in Path(m.name).as_posix().split("/") if p not in ("", ".")]
    if not parts or any(p.startswith(".") or p == ".." for p in parts):
        return False
    if m.isdir():
        return len(parts) == 1 and parts[0] in TOP_DIRS
    if not m.isfile() or Path(parts[-1]).suffix.lower() not in TEXT_SUFFIXES:
        return False
    return len(parts) == 1 or (len(parts) == 2 and parts[0] in TOP_DIRS)


def safe_extract(blob: bytes, dest: Path) -> list[str]:
    """Extract only the allowed members; return the names skipped."""
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        members = tar.getmembers()
        keep = [m for m in members if allowed_member(m)]
        tar.extractall(dest, members=keep, filter="data")  # no absolute paths, links out or devices
    return [m.name for m in members if m not in keep and m.name not in (".", "./")]


def already_spent(run_id: str, ledger: Path) -> bool:
    if not ledger.exists():
        return False
    return any(json.loads(line).get("id") == run_id
               for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip())


def ledger_row(summary: dict) -> dict:
    return {"event": "spend", "id": f"monthly-{summary['date']}", "name": f"monthly-{summary['date']}",
            "tier": 0, "cost_usd": round(float(summary.get("spent_usd", 0.0)), 4),
            "at": f"{summary['date']}T00:00:00", "where": "vm104-runner"}


def notice_line(info: dict | None, fetched: set[str], today: date) -> str:
    """The SessionStart line: silent once fetched, loud if the runner cannot be reached on run day."""
    if info is None:
        return ("Monthly runner (VM 104) not reachable -- check it: python scripts/monthly_fetch.py"
                if today.day >= 8 else "")
    if not info or not DAY_RE.fullmatch(str(info.get("date", ""))):
        return "" if not info else "Monthly runner gave an unreadable run date -- check it: python scripts/monthly_fetch.py"
    if info["date"] in fetched:  # already home
        return ""
    state = "running" if not info.get("finished") else info.get("status", "done")
    return (f"Monthly run {info['date']}: {state}, ${float(info.get('spent_usd', 0)):.2f}, "
            f"{info.get('needs', 0)} to look at -- fetch: python scripts/monthly_fetch.py")


def fetch(day: str | None) -> int:
    mp = mountpoint()
    info = latest(mp)
    day = day or info.get("date")
    if not day:
        print("no real run on the runner yet (dry runs are fetched with --date <date>-dry)")
        return 2
    day = checked(day, DAY_RE, "run date")
    run_dir = shlex.quote(f"{mp}/runs/{day}")
    summary = json.loads(str(ssh(f"cat {run_dir}/summary.json")))
    month = checked(summary.get("month"), MONTH_RE, "month")
    if checked(summary.get("date"), DAY_RE, "summary date") != day:
        raise RuntimeError(f"summary date {summary.get('date')!r} is not run {day}")
    if not summary.get("finished"):
        print(f"run {day} is still going ({len(summary.get('steps', []))} step(s) so far); fetch later")
        return 2
    dest = WORKTREES / f"monthly-{day}"
    if dest.resolve().parent != WORKTREES.resolve():
        raise RuntimeError(f"fetch target {dest} is outside {WORKTREES}")
    dest.mkdir(parents=True, exist_ok=True)
    skipped = safe_extract(ssh(f"tar -C {run_dir} -cf - .", binary=True, timeout=600), dest)
    if skipped:
        print(f"skipped {len(skipped)} unexpected file(s) from the runner: {skipped[:10]}")
    print(f"run files -> {dest}")

    branch = f"monthly/security-{month}"
    has = subprocess.run(["ssh", *SSH_OPTS, HOST,
                          f"git -c safe.directory='*' -C {shlex.quote(mp + '/repo')} rev-parse -q --verify refs/heads/{branch}"],
                         capture_output=True, text=True)
    if has.returncode == 0:
        subprocess.run(["git", "fetch", "--upload-pack", "git -c safe.directory=* upload-pack",
                        f"{HOST}:{mp}/repo", f"+refs/heads/{branch}:refs/heads/{branch}"],
                       cwd=ROOT, check=True)
        ahead = subprocess.run(["git", "rev-list", "--count", f"origin/main..{branch}"], cwd=ROOT,
                               capture_output=True, text=True).stdout.strip()
        tree = dest / "security-branch"
        if ahead not in ("", "0") and not tree.exists():
            subprocess.run(["git", "worktree", "add", str(tree), branch], cwd=ROOT, check=True)
        print(f"{branch}: {ahead or '?'} commit(s) past origin/main" + (f" -> {tree}" if tree.exists() else ""))
    else:
        print(f"no {branch} on the runner (no security changes this month)")

    ledger = CREDIT / "ledger.jsonl"
    row = ledger_row(summary)
    if not summary.get("dry_run") and not already_spent(row["id"], ledger):
        CREDIT.mkdir(parents=True, exist_ok=True)
        with ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        print(f"ledger: +${row['cost_usd']:.2f} spend row {row['id']}")
    FETCHED.mkdir(parents=True, exist_ok=True)
    (FETCHED / f"fetched-{day}").write_text(time.strftime("%Y-%m-%dT%H:%M:%S\n"), encoding="utf-8")
    if not summary.get("dry_run"):
        (FETCHED / f"{month}.done").write_text(f"{day} (runner)\n", encoding="utf-8")
    print(f"summary: {dest / 'summary.md'} -- {len(summary.get('needs_steph', []))} item(s) for Steph")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--date", help="run date (default: the newest run)")
    p.add_argument("--notice", action="store_true", help="print one line if a run is waiting")
    a = p.parse_args()
    if a.notice:
        try:
            info = latest()
        except Exception:
            info = None
        fetched = {p.name.removeprefix("fetched-") for p in FETCHED.glob("fetched-*")}
        line = notice_line(info, fetched, date.today())
        if line:
            print(line)
        return 0
    try:
        return fetch(a.date)
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"fetch failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
