"""scripts/credit_worker.py: the credit month and the worker seal (FOLLOWUPS 217, 231)."""
from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "credit_worker", Path(__file__).resolve().parents[2] / "scripts" / "credit_worker.py"
)
cw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cw)


def test_the_credit_month_starts_on_the_7th():
    assert cw.cycle_start(date(2026, 12, 6)) == date(2026, 11, 7)
    assert cw.cycle_start(date(2026, 12, 7)) == date(2026, 12, 7)
    assert cw.cycle_start(date(2027, 1, 3)) == date(2026, 12, 7)


def test_last_months_spend_does_not_block_this_month():
    rows = [
        {"event": "start", "id": "a", "budget_usd": 15, "at": "2026-11-28T10:00:00"},
        {"event": "done", "id": "a", "cost_usd": 180.0},
        {"event": "start", "id": "b", "budget_usd": 5, "at": "2026-12-08T09:00:00"},
        {"event": "spend", "cost_usd": 0.5, "at": "2026-12-08T09:30:00"},
    ]
    assert cw.committed(rows[:2], today=date(2026, 12, 1)) == 180.0
    assert cw.committed(rows, today=date(2026, 12, 9)) == 5.5  # b still running: budget held


def test_sealed_env_has_an_empty_home_and_no_hooks(tmp_path):
    base = {"PATH": "p", "USERPROFILE": "C:/Users/me", "HOMEPATH": "/Users/me",
            "GITHUB_TOKEN": "x", "ANTHROPIC_API_KEY": "y", "SSH_AUTH_SOCK": "z"}
    env = cw.sealed_env(base, tmp_path)
    assert env["USERPROFILE"] == env["HOME"] == str(tmp_path)
    assert "HOMEPATH" not in env
    assert not {"GITHUB_TOKEN", "ANTHROPIC_API_KEY", "SSH_AUTH_SOCK"} & env.keys()
    assert env["GIT_CONFIG_KEY_0"] == "core.hooksPath"
    hooks = Path(env["GIT_CONFIG_VALUE_0"])
    assert hooks.is_dir() and not any(hooks.iterdir())


def test_no_worker_may_write_into_git():
    assert {"Write(**/.git/**)", "Edit(**/.git/**)"} <= set(cw.DENY_ALWAYS)


def test_the_system_prompt_tells_the_worker_its_budget_and_tools():
    text = cw.system_prompt("t2-x", 7.5)
    assert "Budget: $7.50" in text and "Bash(uv run pytest:*)" in text
    assert "Harness problems" in text  # the rules ask every worker for the section
    assert "Bash(" not in cw.system_prompt("t2-x", 7.5, read_only=True).split("## This run")[-1]


def test_an_absolute_key_file_is_denied_by_its_own_folder(monkeypatch):
    monkeypatch.setenv("CREDIT_KEY_FILE", "/data/secrets/credit-key")
    assert cw.key_file() == Path("/data/secrets/credit-key")
    assert "Read(//data/secrets/**)" in cw.deny_rules()
    monkeypatch.delenv("CREDIT_KEY_FILE")
    assert cw.deny_rules() == cw.DENY_ALWAYS
