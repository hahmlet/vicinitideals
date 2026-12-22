"""scripts/ci_local.py: which suites a push needs (FOLLOWUPS 128).

The selection is folder-level on purpose; the dangerous mistake is a change that
reaches a test while its suite is skipped, so most cases here pin "runs".
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "ci_local", Path(__file__).resolve().parents[2] / "scripts" / "ci_local.py"
)
ci = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci)


def test_bookkeeping_only_runs_nothing():
    assert ci.suites_for([
        "docs/FOLLOWUPS.md", "docs/followups/128-ci-speed.md", ".claude/agents/x.md",
        "CLAUDE.md", ".gitignore", "docs/ops/parallel-agents.md",
    ]) == set()


def test_docs_that_tests_read_are_not_bookkeeping():
    for f in ("docs/DATA_MODEL.md", "docs/FINANCIAL_MODEL.md", "docs/feature-plans/a.md"):
        assert "app_all" in ci.suites_for([f]), f


def test_flats_change_runs_flats_quadfit_and_app_tests_that_mention_flats():
    need = ci.suites_for(["flats/config/jurisdictions/or/multnomah/portland.yaml"])
    assert {"ruff", "firewall", "flats", "quadfit", "app_flats"} <= need
    assert "app_all" not in need


def test_quadfit_data_and_flats_scripts_are_flats_side():
    for f in ("Lot Analysis/quadfit/rules.yaml", "data/flats/carry/x.json", "scripts/flats_promote.py"):
        assert "quadfit" in ci.suites_for([f]), f


def test_app_change_runs_whole_app_suite_and_flats_suite():
    need = ci.suites_for(["app/api/routers/ui_flats.py"])
    assert {"flats", "app_all"} <= need
    assert "quadfit" not in need


def test_unknown_or_shared_file_runs_everything():
    for f in ("pyproject.toml", "uv.lock", ".github/workflows/ci.yml", "docker-compose.yml"):
        need = ci.suites_for([f])
        assert {"flats", "quadfit", "app_all"} <= need, f


def test_a_bookkeeping_file_does_not_hide_a_code_file():
    assert "flats" in ci.suites_for(["docs/FOLLOWUPS.md", "flats/score/screen.py"])


def test_whole_app_suite_covers_the_flats_subset():
    assert ci.covers({"ruff", "firewall", "flats", "app_all", "quadfit"},
                     {"ruff", "firewall", "flats", "quadfit", "app_flats"})
    assert not ci.covers({"ruff", "firewall", "flats", "app_all"},
                         {"ruff", "firewall", "flats", "quadfit", "app_flats"})


def test_porcelain_keeps_the_first_character_of_the_first_path():
    out = " M .claude/settings.json\nM  flats/a.py\nR  old.py -> app/new.py\n"
    assert ci.porcelain_paths(out) == [".claude/settings.json", "flats/a.py", "app/new.py"]


def test_the_hook_accepts_the_remote_git_passes():
    args = ci.parser().parse_args(["check-push", "origin", "https://github.com/x/y.git"])
    assert args.cmd == "check-push"


def test_the_remote_run_holds_the_runner_lock() -> None:
    """FOLLOWUPS 262: one run at a time on LXC 138 -- the lock wraps the whole command,
    a busy runner is waited on (and named), and a long wait gives up instead of piling on."""
    got = ci.locked("echo RUN", "0123456789abcdef")
    assert got.startswith(f"exec 9>>{ci.RUNNER_LOCK}; ")
    assert "flock -n 9" in got and f"flock -w {ci.LOCK_WAIT_S} 9" in got and "exit 75" in got
    assert got.endswith("echo RUN")
    assert "0123456789ab since" in got


# ---- FLATS nightly staleness line (FOLLOWUPS 268) ----

from datetime import datetime, timedelta, timezone  # noqa: E402

_NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def _status(sync_age_h, check_age_h=None):
    def at(h):
        return None if h is None else (_NOW - timedelta(hours=h)).isoformat()

    return {"last_flag_sync_ok": at(sync_age_h),
            "last_check_report": at(sync_age_h if check_age_h is None else check_age_h)}


def test_a_fresh_nightly_is_ok():
    assert ci.nightly_line(_status(14), _NOW) == "FLATS nightly: ok"


def test_a_stale_flag_sync_warns_with_its_date():
    line = ci.nightly_line(_status(24 * 31), _NOW)
    assert line == "FLATS nightly: STALE (flag sync last ok 2026-11-13)"


def test_a_stale_check_report_alone_warns():
    assert ci.nightly_line(_status(10, 40), _NOW).startswith("FLATS nightly: STALE")


def test_the_line_flips_at_36_hours():
    assert ci.nightly_line(_status(35.9), _NOW) == "FLATS nightly: ok"
    assert ci.nightly_line(_status(36.1), _NOW).startswith("FLATS nightly: STALE")


def test_no_report_ever_is_stale_not_ok():
    assert ci.nightly_line(_status(None), _NOW) == "FLATS nightly: STALE (flag sync last ok never)"


def test_a_failed_call_says_unknown_and_does_not_raise(monkeypatch, capsys):
    def boom():
        raise OSError("connection refused")

    monkeypatch.setattr(ci, "fetch_nightly_status", boom)
    assert ci.nightly() == 0
    assert capsys.readouterr().out.strip() == "FLATS nightly: unknown (connection refused)"


def test_the_call_goes_out_without_a_key_when_none_is_set(monkeypatch):
    seen = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"last_flag_sync_ok": null}'

    def fake_open(req, timeout):
        seen["headers"] = dict(req.header_items())
        seen["url"] = req.full_url
        return _Resp()

    monkeypatch.delenv("VICINITIDEALS_API_KEY", raising=False)
    monkeypatch.setattr(ci, "_env_file_value", lambda name: "")
    monkeypatch.setattr(ci.urllib.request, "urlopen", fake_open)
    assert ci.fetch_nightly_status() == {"last_flag_sync_ok": None}
    assert "X-api-key" not in seen["headers"] and seen["url"].endswith("/api/flats/nightly-status")

    monkeypatch.setenv("VICINITIDEALS_API_KEY", "k")
    ci.fetch_nightly_status()
    assert seen["headers"]["X-api-key"] == "k"
    # an honest client name: the site's edge refuses Python's default one (403)
    assert seen["headers"]["User-agent"] == "vicinitideals-ci-local"


# ---- a pass carries over a bookkeeping-only rebase (FOLLOWUPS 321) ----

import io  # noqa: E402
import json  # noqa: E402
import subprocess  # noqa: E402

import pytest  # noqa: E402

CODE = "flats/score/screen.py"
SUITES = {"ruff", "firewall", "flats", "quadfit", "app_flats"}


class _Repo:
    """A throwaway repo: ``main`` at one commit, a branch with one tested code change."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q", "-b", "main")
        for key, value in (("user.email", "t@example.com"), ("user.name", "t"),
                           ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
            self.git("config", key, value)
        self.base = self.commit({CODE: "a = 1\n", "app/x.py": "x = 1\n", "docs/FOLLOWUPS.md": "one\n"})
        self.git("checkout", "-q", "-b", "work")
        self.tested = self.commit({CODE: "a = 2\n"})

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True,
                              check=True).stdout.strip()

    def commit(self, files: dict[str, str | None]) -> str:
        for name, text in files.items():
            path = self.root / name
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def move_main(self, files: dict[str, str | None]) -> str:
        self.git("checkout", "-q", "main")
        sha = self.commit(files)
        self.git("checkout", "-q", "work")
        return sha

    def rebase(self) -> str:
        self.git("rebase", "-q", "main")
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch) -> _Repo:
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)
    made = _Repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ci, "daily", lambda *a, **k: 0)
    ci.write_stamp(made.tested, SUITES, {}, made.base, ci.changed(made.base, made.tested))
    return made


def _push(monkeypatch, local: str, remote: str) -> int:
    line = f"refs/heads/work {local} refs/heads/main {remote}\n"
    monkeypatch.setattr(ci.sys, "stdin", io.StringIO(line))
    return ci.check_push(None)


def test_a_pass_survives_a_rebase_over_bookkeeping(repo, monkeypatch):
    main = repo.move_main({"docs/FOLLOWUPS.md": "two\n", "docs/followups/9-x.md": "new\n"})
    head = repo.rebase()
    assert head != repo.tested and ci.load_stamp(head) is None
    assert _push(monkeypatch, head, main) == 0


def test_the_gate_itself_reuses_the_pass_after_such_a_rebase(repo, monkeypatch, capsys):
    main = repo.move_main({"docs/FOLLOWUPS.md": "two\n"})
    head = repo.rebase()
    monkeypatch.setattr(ci, "run_remote", lambda *a: pytest.fail("ran the suites again"))
    monkeypatch.setattr(ci, "run_suites", lambda *a: pytest.fail("ran the suites again"))
    assert ci.run_gate(ci.parser().parse_args(["--base", main])) == 0
    st = ci.load_stamp(head)
    assert st["carried_from"] == repo.tested and set(st["suites"]) == SUITES
    assert "nothing to run" in capsys.readouterr().out


@pytest.mark.parametrize("files", [
    {"app/x.py": "x = 2\n"},                              # main's code moved
    {"flats/config/jurisdictions/or/x.yaml": "a: 1\n"},   # a new rule file
    {"docs/DATA_MODEL.md": "new\n"},                      # a doc that tests read
    {"pyproject.toml": "[project]\n"},                    # shared
    {"docs/FOLLOWUPS.md": "two\n", "app/x.py": None},     # code deleted under a docs edit
])
def test_a_rebase_over_anything_tested_is_refused(repo, monkeypatch, files):
    main = repo.move_main(files)
    assert _push(monkeypatch, repo.rebase(), main) == 1


def test_a_code_change_after_the_rebase_is_refused(repo, monkeypatch):
    main = repo.move_main({"docs/FOLLOWUPS.md": "two\n"})
    repo.rebase()
    head = repo.commit({CODE: "a = 3\n"})
    assert _push(monkeypatch, head, main) == 1


def test_code_moved_into_docs_is_not_bookkeeping(repo, monkeypatch):
    """Rename detection names only the new path, which would hide the deleted code file."""
    repo.git("mv", "app/x.py", "docs/x.py")
    head = repo.commit({})
    assert "app/x.py" in ci.changed(repo.tested, head)
    assert _push(monkeypatch, head, repo.base) == 1


def test_a_file_mode_change_is_a_content_change(repo):
    before = ci.tested_content("HEAD")
    repo.git("update-index", "--chmod=+x", CODE)
    repo.git("commit", "-q", "-m", "mode")
    assert ci.tested_content("HEAD") != before


def test_a_pass_with_too_few_suites_does_not_carry(repo, monkeypatch):
    ci.write_stamp(repo.tested, {"ruff", "firewall"}, {}, repo.base,
                   ci.changed(repo.base, repo.tested))
    main = repo.move_main({"docs/FOLLOWUPS.md": "two\n"})
    assert _push(monkeypatch, repo.rebase(), main) == 1


def test_a_file_the_firewall_never_saw_does_not_carry(repo, monkeypatch):
    """Main undoes a code change the branch then puts back: the content is the tested one,
    but the push now changes a file the tested diff did not hold."""
    main = repo.move_main({"docs/FOLLOWUPS.md": "two\n", "app/x.py": "x = 0\n"})
    repo.rebase()
    head = repo.commit({"app/x.py": "x = 1\n"})
    assert ci.tested_content(head) == ci.tested_content(repo.tested)
    assert _push(monkeypatch, head, main) == 1


@pytest.mark.parametrize("drop", ["content", "code_files"])
def test_an_old_stamp_without_the_content_record_never_carries(repo, monkeypatch, drop):
    path = ci.stamp_dir() / f"{repo.tested}.json"
    rec = json.loads(path.read_text(encoding="utf-8"))
    del rec[drop]
    path.write_text(json.dumps(rec), encoding="utf-8")
    main = repo.move_main({"docs/FOLLOWUPS.md": "two\n"})
    assert _push(monkeypatch, repo.rebase(), main) == 1


def test_a_diff_git_cannot_answer_blocks_the_push(repo, monkeypatch):
    """An unknown remote commit used to read as "no files changed", so nothing to test."""
    with pytest.raises(SystemExit, match="cannot compare"):
        _push(monkeypatch, repo.tested, "1" * 40)


def test_rerun_tests_content_that_already_passed(repo, monkeypatch):
    ran = []
    monkeypatch.setattr(ci, "runner_reachable", lambda runner: False)
    monkeypatch.setattr(ci, "run_suites", lambda *a: ran.append(a) or 0)
    assert ci.run_gate(ci.parser().parse_args(["--base", repo.base])) == 0
    assert not ran
    assert ci.run_gate(ci.parser().parse_args(["--base", repo.base, "--rerun"])) == 0
    assert len(ran) == 1
