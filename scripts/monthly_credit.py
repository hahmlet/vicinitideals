"""Run the month's standing API-credit jobs in order, each on its own budget (FOLLOWUPS 217, 231).

One entry point for run day (the 8th). It runs the standing orders of item 217 in
this order, never past the monthly total::

    audit            free   which locked packages carry a published advisory (pip-audit)
    security         $20    credit worker on a local branch, only if the audit found any
    sweep            free   the paced code-document sweep (fetch --all --check)
    code-changes     $10    the cited batch read of what the sweep found changed
    building-codes   $3     the building-code watch, plus its read if anything moved
    completeness-*   each   "do we have everything?" for all 30 layers, most greens first

    uv run python scripts/monthly_credit.py              # the real run
    uv run python scripts/monthly_credit.py --dry-run    # spends $0, exercises every step
    uv run python scripts/monthly_credit.py --only security code-changes
    uv run python scripts/monthly_credit.py --ping       # one tiny paid call: the key works

Budget rules: a paid step starts only if what this run has already spent plus that
step's whole budget stays within ``--total``; a step that does not fit is skipped
(listed for Steph) and the run goes on to the cheaper steps after it. Free steps
always run. What a step cost is read from the credit ledger (``credit_worker``),
before and after, so a worker or batch can never be under-counted here.

Once a month: a step that finished is recorded in ``<runs>/month-<YYYY-MM>.json``
and is not run again that credit month (``--force`` overrides), so re-firing after a
crash picks up where the run stopped.

Output: ``<runs>/<date>/summary.md`` (what ran, cost, findings, "needs Steph"),
``summary.json``, ``reports/`` (each job's full report) and ``<runs>/latest.json``.
``<runs>`` is ``$MONTHLY_RUNS_DIR``, else gitignored ``data/flats/credit/runs``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import credit_worker  # noqa: E402

BRIEFS = Path(__file__).with_name("monthly_briefs")
DEFAULT_TOTAL_USD = 150.0  # the standing orders' share; the rest of the $190 line is build work
SECURITY_BUDGET = 20.0
CODE_CHANGES_BUDGET = 10.0
BUILDING_CODES_BUDGET = 3.0
# Locked below a fix on purpose; the audit lists them but they do not wake the worker.
HELD = {"pypdf": "pinned in pyproject under our own PDF reader (FOLLOWUPS 224); a fix outside the pin needs scripts/flats_pdf_corpus.py check first"}
SWEEP_ARGS = ["--all", "--check", "--pace", "60", "--retry-after", "1800", "--retries", "3"]
DRY_SWEEP_PATHS = ["or/ors.197.772.txt", "or/ors.92.031.txt"]  # two small state pages

# slug, place, rules file under flats/config/jurisdictions/, budget USD. Most greens first
# (Nov counts); the store folder is the rules path without ".yaml".
PLACES: list[tuple[str, str, str, float]] = [
    ("portland", "Portland", "or/multnomah/portland.yaml", 22),
    ("wash-uninc", "unincorporated Washington County", "or/washington/_unincorporated.yaml", 10),
    ("clack-uninc", "unincorporated Clackamas County", "or/clackamas/_unincorporated.yaml", 10),
    ("beaverton", "Beaverton", "or/washington/beaverton.yaml", 8),
    ("gresham", "Gresham", "or/multnomah/gresham.yaml", 8),
    ("oregon-city", "Oregon City", "or/clackamas/oregon-city.yaml", 8),
    ("hillsboro", "Hillsboro", "or/washington/hillsboro.yaml", 8),
    ("west-linn", "West Linn", "or/clackamas/west-linn.yaml", 6),
    ("milwaukie", "Milwaukie", "or/clackamas/milwaukie.yaml", 6),
    ("tigard", "Tigard", "or/washington/tigard.yaml", 6),
    ("tualatin", "Tualatin", "or/clackamas/tualatin.yaml", 6),
    ("wilsonville", "Wilsonville", "or/clackamas/wilsonville.yaml", 6),
    ("happy-valley", "Happy Valley", "or/clackamas/happy-valley.yaml", 6),
    ("sherwood", "Sherwood", "or/washington/sherwood.yaml", 5),
    ("mult-uninc", "unincorporated Multnomah County", "or/multnomah/_unincorporated.yaml", 5),
    ("troutdale", "Troutdale", "or/multnomah/troutdale.yaml", 5),
    ("gladstone", "Gladstone", "or/clackamas/gladstone.yaml", 5),
    ("canby", "Canby", "or/clackamas/canby.yaml", 5),
    ("sandy", "Sandy", "or/clackamas/sandy.yaml", 5),
    ("fairview", "Fairview", "or/multnomah/fairview.yaml", 4),
    ("cornelius", "Cornelius", "or/washington/cornelius.yaml", 4),
    ("wood-village", "Wood Village", "or/multnomah/wood-village.yaml", 4),
    ("king-city", "King City", "or/washington/king-city.yaml", 4),
    ("estacada", "Estacada", "or/clackamas/estacada.yaml", 4),
    ("durham", "Durham", "or/washington/durham.yaml", 3),
    ("johnson-city", "Johnson City", "or/clackamas/johnson-city.yaml", 3),
    ("rivergrove", "Rivergrove", "or/clackamas/rivergrove.yaml", 3),
    ("maywood-park", "Maywood Park", "or/multnomah/maywood-park.yaml", 5),
    ("lake-oswego", "Lake Oswego", "or/clackamas/lake-oswego.yaml", 5),
    ("state", "the STATE layer", "or/_state.yaml", 6),
]
STATE_SCOPE = ("the Oregon statutes and rules every place inherits (middle housing OAR 660-046, "
               "ORS 197A, OAR 660-023/-012, OFC/ORSC guides held, Metro 3.07/3.08, CWS "
               "standards, DEQ)")


# --------------------------------------------------------------------------- plan + budget


@dataclass(frozen=True)
class Step:
    name: str
    kind: str  # audit | security | sweep | code-changes | building-codes | completeness
    budget: float = 0.0  # USD; 0 = free
    tier: int = 1
    place: tuple[str, str, str, float] | None = None


@dataclass
class Outcome:
    status: str  # ok | nothing | skipped | error
    cost: float = 0.0
    findings: list[str] = field(default_factory=list)
    needs_steph: list[str] = field(default_factory=list)
    reports: list[str] = field(default_factory=list)


@dataclass
class Result:
    step: Step
    outcome: Outcome
    minutes: float = 0.0


def plan(only: Iterable[str] = ()) -> list[Step]:
    """The standing orders, in the order item 217 fixes."""
    steps = [
        Step("audit", "audit"),
        Step("security", "security", SECURITY_BUDGET, tier=1),
        Step("sweep", "sweep"),
        Step("code-changes", "code-changes", CODE_CHANGES_BUDGET, tier=1),
        Step("building-codes", "building-codes", BUILDING_CODES_BUDGET, tier=1),
    ]
    steps += [Step(f"completeness-{p[0]}", "completeness", float(p[3]), tier=2, place=p)
              for p in PLACES]
    wanted = set(only)
    if not wanted:
        return steps
    unknown = wanted - {s.name for s in steps} - {"completeness"}
    if unknown:
        raise SystemExit(f"unknown step(s): {', '.join(sorted(unknown))}")
    return [s for s in steps if s.name in wanted or (s.kind in wanted)]


class Purse:
    """What this run may still spend. Never lets a step start that could pass the total."""

    def __init__(self, total: float, spent: float = 0.0):
        self.total = total
        self.spent = spent

    @property
    def left(self) -> float:
        return round(self.total - self.spent, 4)

    def can_afford(self, budget: float) -> bool:
        return budget <= 0 or self.spent + budget <= self.total + 1e-9

    def charge(self, cost: float) -> None:
        self.spent = round(self.spent + max(cost, 0.0), 4)


def run_plan(steps: list[Step], purse: Purse, execute: Callable[[Step], Outcome],
             done_before: Iterable[str] = (), clock: Callable[[], float] = time.time,
             on_result: Callable[[Result], None] | None = None) -> list[Result]:
    """Run ``steps`` in order. Pure apart from ``execute``: this is the budget logic."""
    done_before = set(done_before)
    results: list[Result] = []
    for step in steps:
        if step.name in done_before:
            out = Outcome("skipped", findings=["already ran this credit month (--force reruns it)"])
        elif not purse.can_afford(step.budget):
            out = Outcome("skipped", findings=[
                f"not started: budget ${step.budget:.2f} would pass the monthly total "
                f"(${purse.spent:.2f} of ${purse.total:.2f} spent)"],
                needs_steph=[f"{step.name} did not run: the month's total was reached"])
        else:
            started = clock()
            try:
                out = execute(step)
            except Exception as exc:  # one broken step never stops the month
                out = Outcome("error", findings=[f"crashed: {type(exc).__name__}: {exc}"[:400]],
                              needs_steph=[f"{step.name} crashed -- see its section"])
            purse.charge(out.cost)
            results.append(Result(step, out, round((clock() - started) / 60, 1)))
            if on_result:
                on_result(results[-1])
            continue
        results.append(Result(step, out))
        if on_result:
            on_result(results[-1])
    return results


# --------------------------------------------------------------------------- briefs


def completeness_brief(place: tuple[str, str, str, float]) -> str:
    slug, name, rules, _budget = place
    template = (BRIEFS / "completeness.md").read_text(encoding="utf-8")
    if slug == "state":
        scope = f"the state layer only: {STATE_SCOPE}"
        store = "the `flats/provenance/docs/or/*.txt` files and their cut section folders"
    else:
        scope = f"{name} only"
        store = f"`flats/provenance/docs/{rules.removesuffix('.yaml')}/` (whole chapters plus cut section files)"
    return (template.replace("{SLUG}", slug).replace("{PLACE}", name)
            .replace("{SCOPE}", scope).replace("{RULES}", f"flats/config/jurisdictions/{rules}")
            .replace("{STORE}", store))


def security_brief(branch: str, audit_table: str) -> str:
    return ((BRIEFS / "security.md").read_text(encoding="utf-8")
            .replace("{BRANCH}", branch).replace("{AUDIT}", audit_table))


# --------------------------------------------------------------------------- audit parsing


def parse_audit(report: dict) -> list[dict]:
    """pip-audit JSON -> one row per vulnerable package: name, version, ids, fixes, held."""
    rows = []
    for dep in report.get("dependencies", []):
        vulns = dep.get("vulns") or []
        if not vulns:
            continue
        name = dep["name"].lower()
        fixes = sorted({v for x in vulns for v in x.get("fix_versions", [])})
        rows.append({"name": name, "version": dep.get("version", "?"),
                     "ids": [x.get("id", "?") for x in vulns], "fixes": fixes,
                     "held": HELD.get(name, "")})
    return sorted(rows, key=lambda r: r["name"])


def audit_markdown(rows: list[dict]) -> str:
    if not rows:
        return "No locked package carries a published advisory."
    lines = ["| package | locked | advisories | fixed in | note |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['name']} | {r['version']} | {', '.join(r['ids'])} | "
                     f"{', '.join(r['fixes']) or 'no fix yet'} | {r['held'] or ''} |")
    return "\n".join(lines)


_WATCH_STATUSES = ("changed", "new_row", "gone_row", "new_pdf", "failed", "baseline", "unchanged")


def watch_counts(text: str) -> dict[str, int]:
    """The building-code watch report's count line ("2 changed, 40 unchanged")."""
    pattern = re.compile(rf"(\d+) ({'|'.join(_WATCH_STATUSES)})\b")
    for line in text.splitlines():
        found = pattern.findall(line)
        if found and pattern.sub("", line).strip(" ,") == "":
            return {status: int(n) for n, status in found}
    return {}


# --------------------------------------------------------------------------- the runner


def runs_dir() -> Path:
    env = os.environ.get("MONTHLY_RUNS_DIR", "").strip()
    return Path(env) if env else ROOT / "data" / "flats" / "credit" / "runs"


def credit_month(today: date) -> str:
    return f"{credit_worker.cycle_start(today):%Y-%m}"


def _tail(text: str, n: int = 25) -> str:
    return "\n".join(text.strip().splitlines()[-n:])


class Runner:
    """Executes one step. Everything that touches the network, the ledger or git is here."""

    def __init__(self, day: date, out: Path, dry: bool, repo: Path = ROOT):
        self.day, self.out, self.dry, self.repo = day, out, dry, repo
        self.month = credit_month(day)
        self.reports = out / "reports"
        self.reports.mkdir(parents=True, exist_ok=True)
        (out / "briefs").mkdir(exist_ok=True)
        self.audit_rows: list[dict] | None = None
        self.sweep_log: Path | None = None

    # -- helpers
    def _uv(self, *args: str, cwd: Path | None = None, env: dict | None = None,
            log: Path | None = None, timeout: float | None = None) -> subprocess.CompletedProcess:
        proc = subprocess.run(["uv", "run", *args], cwd=cwd or self.repo, env=env,
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout)
        if log:
            log.write_text(proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr else ""),
                           encoding="utf-8")
        return proc

    def _git(self, *args: str, cwd: Path | None = None) -> str:
        return subprocess.run(["git", *args], cwd=cwd or self.repo, capture_output=True,
                              text=True, check=True).stdout.strip()

    def _paid(self, fn: Callable[[], Outcome]) -> Outcome:
        """Run ``fn`` and charge what the credit ledger says it cost."""
        before = credit_worker.committed()
        out = fn()
        out.cost = round(max(credit_worker.committed() - before, 0.0), 4)
        return out

    def _keep(self, src: Path, name: str) -> str:
        if not src.exists():
            return ""
        dst = self.reports / name
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)
        return f"reports/{name}"

    def __call__(self, step: Step) -> Outcome:
        return getattr(self, "do_" + step.kind.replace("-", "_"))(step)

    # -- steps
    def do_audit(self, step: Step) -> Outcome:
        req = self.out / "requirements.txt"
        exp = subprocess.run(["uv", "export", "--all-extras", "--no-hashes", "--no-emit-project",
                              "--format", "requirements-txt", "-o", str(req), "-q"],
                             cwd=self.repo, capture_output=True, text=True)
        if exp.returncode:
            return Outcome("error", findings=[f"uv export failed: {_tail(exp.stderr, 5)}"],
                           needs_steph=["the security audit could not list the locked packages"])
        report = self.out / "pip-audit.json"
        proc = subprocess.run(["uvx", "pip-audit", "-r", str(req), "--no-deps", "--disable-pip",
                               "--progress-spinner", "off", "--format", "json", "-o", str(report)],
                              cwd=self.repo, capture_output=True, text=True, timeout=1800)
        if not report.exists():
            return Outcome("error", findings=[f"pip-audit failed: {_tail(proc.stderr, 5)}"],
                           needs_steph=["the security audit did not run"])
        self.audit_rows = parse_audit(json.loads(report.read_text(encoding="utf-8")))
        (self.reports / "audit.md").write_text(
            f"# Security audit {self.day}\n\n{audit_markdown(self.audit_rows)}\n", encoding="utf-8")
        live = [r for r in self.audit_rows if not r["held"]]
        held = [r for r in self.audit_rows if r["held"]]
        findings = [f"{len(live)} package(s) to fix" + (f": {', '.join(r['name'] for r in live)}" if live else ""),
                    *(f"held on purpose: {r['name']} {r['version']} ({len(r['ids'])} advisories) -- {r['held']}"
                      for r in held)]
        needs = [f"{r['name']} has {len(r['ids'])} advisory(ies) but is held: {r['held']}" for r in held]
        return Outcome("ok" if live else "nothing", findings=findings, needs_steph=needs,
                       reports=["reports/audit.md"])

    def do_security(self, step: Step) -> Outcome:
        live = [r for r in (self.audit_rows or []) if not r["held"]]
        if self.audit_rows is None:
            return Outcome("skipped", findings=["the audit did not run, so there is no list to fix"],
                           needs_steph=["security pass skipped: the audit failed"])
        if not live and not self.dry:
            return Outcome("nothing", findings=["nothing to fix; no worker launched ($0)"])
        branch = f"monthly/security-{self.month}"
        tree = self.repo.parent / "work" / f"security-{self.month}{'-dry' if self.dry else ''}"
        brief = self.out / "briefs" / "security.md"
        brief.write_text(security_brief(branch, audit_markdown(live)), encoding="utf-8")
        if self.dry:
            return self._dry_worker("security", brief, tree)
        if not tree.exists():
            tree.parent.mkdir(parents=True, exist_ok=True)
            exists = subprocess.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
                                    cwd=self.repo, capture_output=True).returncode == 0
            self._git("worktree", "add", str(tree), *((branch,) if exists else ("-b", branch, "HEAD")))
        sync = subprocess.run(["uv", "sync", "--all-extras", "--frozen", "-q"], cwd=tree,
                              capture_output=True, text=True)
        if sync.returncode:
            return Outcome("error", findings=[f"uv sync in the worktree failed: {_tail(sync.stderr, 5)}"],
                           needs_steph=["security worker not launched: its worktree would not install"])

        def work() -> Outcome:
            code = credit_worker.run(f"security-{self.month}", 1, step.budget, brief, tree)
            return Outcome("ok" if code == 0 else "error")

        out = self._paid(work)
        out.reports.append(self._keep(credit_worker.OUT / f"security-{self.month}.md", "security.md"))
        commits = self._git("log", "--oneline", f"HEAD..{branch}").splitlines()
        tip = self._git("rev-parse", "--short", branch)
        out.findings.append(f"branch {branch} at {tip}: {len(commits)} commit(s)")
        if commits:
            out.needs_steph.append(f"review and ship {branch} ({len(commits)} commit(s)) -- "
                                   "fetch it with scripts/monthly_fetch.py")
        if out.status == "error":
            out.needs_steph.append("the security worker ended in error -- read reports/security.md")
        return out

    def do_sweep(self, step: Step) -> Outcome:
        log = self.out / "sweep.log"
        args = list(SWEEP_ARGS)
        if self.dry:
            store = self.repo / "flats" / "provenance" / "docs"
            paths = [p for p in DRY_SWEEP_PATHS if (store / p).exists()] or \
                    [p.relative_to(store).as_posix() for p in sorted((store / "or").glob("*.txt"))[:2]]
            listing = self.out / "dry-sweep-paths.txt"
            listing.write_text("\n".join(paths) + "\n", encoding="utf-8")
            args = ["--all", "--check", "--paths-from", str(listing)]
        proc = self._uv("python", "-m", "flats.provenance.fetch", *args, log=log)
        text = log.read_text(encoding="utf-8")
        self.sweep_log = log
        changed = re.findall(r"^CHANGED (\S+)", text, flags=re.M)
        attention = re.findall(r"^  needs attention: (\S+)", text, flags=re.M)
        current = re.findall(r"^(\d+/\d+) document\(s\) current", text, flags=re.M)
        findings = [f"{current[-1] if current else '?'} document(s) current; {len(changed)} changed; "
                    f"{len(attention)} need attention"]
        needs = []
        refused = sorted(set(attention) - set(changed))
        if refused:
            findings.append("still refused or failing after the retries: " + ", ".join(refused[:20])
                            + (" ..." if len(refused) > 20 else ""))
            needs.append(f"{len(refused)} code document(s) could not be read -- see sweep.log")
        status = "ok" if proc.returncode in (0, 1) and current else "error"
        return Outcome(status, findings=findings, needs_steph=needs,
                       reports=[self._keep(log, "sweep.log")])

    def do_code_changes(self, step: Step) -> Outcome:
        if self.sweep_log is None:
            return Outcome("skipped", findings=["no sweep log this run (run the sweep step first)"])
        args = ["python", "scripts/code_change_read.py", "--log", str(self.sweep_log)]
        if self.dry:
            args.append("--dry-run")
        env = {**os.environ, "CREDIT_BATCH_MAX_USD": str(step.budget)}
        log = self.out / "code-changes.log"
        out = self._paid(lambda: Outcome("ok" if self._uv(*args, env=env, log=log).returncode == 0
                                         else "error"))
        text = log.read_text(encoding="utf-8")
        if "nothing changed" in text:
            out.status = "nothing"
            out.findings.append("no cited document changed")
            return out
        report = re.findall(r"^report: (.+)$", text, flags=re.M)
        if report:
            out.reports.append(self._keep(Path(report[-1].strip()), "code-changes.md"))
            body = Path(report[-1].strip()).read_text(encoding="utf-8")
            verdicts = re.findall(r"\*\*(\w+)\*\*", body)
            for v in ("changed", "removed", "cannot_tell", "unchanged"):
                if verdicts.count(v):
                    out.findings.append(f"{verdicts.count(v)} value(s) {v}")
            if any(v in verdicts for v in ("changed", "removed", "cannot_tell")) or "source broken" in body:
                out.needs_steph.append("code text changed under cited values -- read reports/code-changes.md")
        out.reports.append(self._keep(log, "code-changes.log"))
        if "REFUSED" in text:
            out.status = "skipped"
            out.findings.append(_tail(text, 2))
            out.needs_steph.append("the code-change read was refused by its budget or the stop line")
        return out

    def do_building_codes(self, step: Step) -> Outcome:
        args = ["python", "scripts/building_code_watch.py"]
        if self.dry:  # a throwaway watch folder: the real baseline is not moved
            args += ["--watch-dir", str(Path(tempfile.mkdtemp(prefix="watch-dry-")))]
        else:
            args.append("--read")
        env = {**os.environ, "CREDIT_BATCH_MAX_USD": str(step.budget)}
        log = self.out / "building-codes.log"
        out = self._paid(lambda: Outcome("ok" if self._uv(*args, env=env, log=log).returncode == 0
                                         else "error"))
        text = log.read_text(encoding="utf-8")
        for name, label in (("report", "building-codes.md"), ("reading", "building-codes-reading.md")):
            found = re.findall(rf"^{name}: (.+)$", text, flags=re.M)
            if found:
                out.reports.append(self._keep(Path(found[-1].strip()), label))
        counts = watch_counts(text)
        out.findings.append(", ".join(f"{v} {k}" for k, v in counts.items() if v) or "nothing watched")
        if "state list not read" in text:
            out.findings.append("the state rulings list was not read (browser) -- held PDFs still compared")
        if counts.get("failed"):
            out.needs_steph.append(f"{counts['failed']} building-code page(s) could not be fetched")
        if not self.dry and (counts.get("changed") or counts.get("new_row") or counts.get("new_pdf")):
            out.needs_steph.append("a building-code document moved -- read reports/building-codes*.md")
        out.reports.append(self._keep(log, "building-codes.log"))
        return out

    def do_completeness(self, step: Step) -> Outcome:
        slug = step.place[0]
        brief = self.out / "briefs" / f"completeness-{slug}.md"
        brief.write_text(completeness_brief(step.place), encoding="utf-8")
        rules = self.repo / "flats" / "config" / "jurisdictions" / step.place[2]
        if not rules.exists():
            return Outcome("error", findings=[f"missing: {rules}"],
                           needs_steph=[f"{step.name}: its rules file is gone -- fix PLACES"])
        store = self.repo / "flats" / "provenance" / "docs" / step.place[2].removesuffix(".yaml")
        note = [] if slug == "state" or store.is_dir() else ["no stored code text held for this place"]
        if self.dry:
            out = self._dry_worker(f"completeness-{slug}", brief, self.repo)
            out.findings += note
            return out
        name = f"t2-{slug}-{self.month}"

        def work() -> Outcome:
            return Outcome("ok" if credit_worker.run(name, 2, step.budget, brief, self.repo) == 0
                           else "error")

        out = self._paid(work)
        out.findings += note
        out.reports.append(self._keep(credit_worker.OUT / f"{name}.md", f"completeness-{slug}.md"))
        out.needs_steph.append(f"read reports/completeness-{slug}.md for gaps that could make a GREEN wrong")
        return out

    def _dry_worker(self, name: str, brief: Path, cwd: Path) -> Outcome:
        """Everything a worker launch needs, checked without launching it."""
        problems = []
        claude = shutil.which("claude")
        if not claude:
            problems.append("claude CLI not on PATH")
        else:
            v = subprocess.run([claude, "--version"], capture_output=True, text=True)
            if v.returncode:
                problems.append(f"claude --version failed: {v.stderr.strip()[:200]}")
        try:
            credit_worker._key()  # read, never printed
        except SystemExit as exc:
            problems.append(str(exc))
        if not cwd.exists() and cwd != self.repo:
            problems.append(f"worktree {cwd.name} would be created at launch")
        text = credit_worker.system_prompt(name, 1.0)
        findings = [f"would launch {name}: brief {brief.name} ({len(brief.read_text(encoding='utf-8'))} chars), "
                    f"system prompt {len(text)} chars"]
        hard = [p for p in problems if "would be created" not in p]
        return Outcome("error" if hard else "ok", findings=findings + problems,
                       needs_steph=[f"{name}: {p}" for p in hard])


# --------------------------------------------------------------------------- reporting


def summary_markdown(day: date, month: str, results: list[Result], purse: Purse, dry: bool) -> str:
    head = f"# Monthly credit run {day} (credit month {month}){' -- DRY RUN, $0' if dry else ''}"
    lines = [head, "", f"Spent ${purse.spent:.2f} of the ${purse.total:.2f} monthly total.", "",
             "| step | status | budget | cost | minutes | report |", "|---|---|---|---|---|---|"]
    for r in results:
        rep = ", ".join(x for x in r.outcome.reports if x) or ""
        lines.append(f"| {r.step.name} | {r.outcome.status} | ${r.step.budget:.2f} | "
                     f"${r.outcome.cost:.2f} | {r.minutes} | {rep} |")
    needs = [n for r in results for n in r.outcome.needs_steph]
    lines += ["", "## Needs Steph", ""] + ([f"- {n}" for n in needs] or ["- nothing"])
    lines += ["", "## Findings", ""]
    for r in results:
        if r.outcome.findings:
            lines.append(f"### {r.step.name}")
            lines += [f"- {f}" for f in r.outcome.findings] + [""]
    return "\n".join(lines) + "\n"


def write_summary(out: Path, day: date, month: str, results: list[Result], purse: Purse,
                  dry: bool, finished: bool) -> dict:
    (out / "summary.md").write_text(summary_markdown(day, month, results, purse, dry), encoding="utf-8")
    errors = sum(r.outcome.status == "error" for r in results)
    data = {"date": day.isoformat(), "month": month, "dry_run": dry, "finished": finished,
            "status": ("running" if not finished else "errors" if errors else "done"),
            "spent_usd": purse.spent, "total_usd": purse.total,
            "needs_steph": [n for r in results for n in r.outcome.needs_steph],
            "steps": [{"name": r.step.name, "budget": r.step.budget, "minutes": r.minutes,
                       **asdict(r.outcome)} for r in results]}
    (out / "summary.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    if not dry:
        (out.parent / "latest.json").write_text(json.dumps(
            {k: data[k] for k in ("date", "month", "status", "spent_usd", "finished")}
            | {"needs": len(data["needs_steph"])}), encoding="utf-8")
    return data


def month_state(runs: Path, month: str) -> dict:
    path = runs / f"month-{month}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"done": {}, "spent": 0.0}


def save_month_state(runs: Path, month: str, state: dict) -> None:
    (runs / f"month-{month}.json").write_text(json.dumps(state, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- ping


def ping(max_usd: float = 0.05) -> int:
    """One tiny paid call through the worker path (claude CLI, sealed env, the credit key)."""
    claude = shutil.which("claude")
    if not claude:
        sys.exit("claude CLI not on PATH")
    env = credit_worker.sealed_env(os.environ, Path(tempfile.mkdtemp(prefix="credit-ping-")))
    env["ANTHROPIC_API_KEY"] = credit_worker._key()
    cmd = [claude, "-p", "--bare", "--model", credit_worker.MODEL, "--effort", "low",
           "--system-prompt", "Reply with the single word: ok", "--tools", "",
           "--max-budget-usd", str(max_usd), "--output-format", "json"]
    proc = subprocess.run(cmd, input="ping", env=env, capture_output=True, text=True,
                          encoding="utf-8", cwd=tempfile.gettempdir())
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        print(f"no JSON from claude (exit {proc.returncode}): {proc.stderr[-500:]}")
        return 1
    cost = float(result.get("total_cost_usd", max_usd))
    credit_worker._append({"event": "spend", "id": f"ping-{int(time.time())}", "name": "ping",
                           "tier": 0, "cost_usd": cost, "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    print(f"ping: reply {str(result.get('result', '')).strip()[:40]!r}, ${cost:.4f}, "
          f"error={bool(result.get('is_error'))}")
    return 0 if not result.get("is_error") else 1


# --------------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true", help="spend $0; exercise every step")
    p.add_argument("--total", type=float, default=DEFAULT_TOTAL_USD, help="monthly total, USD")
    p.add_argument("--only", nargs="*", default=[], help="step names (or 'completeness')")
    p.add_argument("--force", action="store_true", help="rerun steps already done this month")
    p.add_argument("--ping", action="store_true", help="one tiny paid call, then exit")
    a = p.parse_args(argv)
    if a.ping:
        return ping()

    day = date.today()
    month = credit_month(day)
    runs = runs_dir()
    out = runs / (day.isoformat() + ("-dry" if a.dry_run else ""))
    out.mkdir(parents=True, exist_ok=True)
    steps = plan(a.only)
    state = month_state(runs, month)
    done_before = () if (a.force or a.dry_run) else state["done"].keys()
    purse = Purse(a.total, 0.0 if a.dry_run else float(state.get("spent", 0.0)))
    runner = Runner(day, out, a.dry_run)
    results: list[Result] = []

    def record(r: Result) -> None:
        results.append(r)
        print(f"{r.step.name}: {r.outcome.status} ${r.outcome.cost:.2f} ({r.minutes} min)", flush=True)
        if not a.dry_run:  # every dollar counts toward the month, finished step or not
            state["spent"] = round(float(state.get("spent", 0.0)) + r.outcome.cost, 4)
            if r.outcome.status in ("ok", "nothing"):
                state["done"][r.step.name] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                              "cost": r.outcome.cost, "run": out.name}
            save_month_state(runs, month, state)
        write_summary(out, day, month, results, purse, a.dry_run, finished=False)

    run_plan(steps, purse, runner, done_before, on_result=record)
    data = write_summary(out, day, month, results, purse, a.dry_run, finished=True)
    print(f"summary: {out / 'summary.md'}  (${purse.spent:.2f} of ${purse.total:.2f}; "
          f"{len(data['needs_steph'])} for Steph)")
    return 1 if data["status"] == "errors" else 0


if __name__ == "__main__":
    raise SystemExit(main())
