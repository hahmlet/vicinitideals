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
