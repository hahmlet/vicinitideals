"""scripts/credit_due.py: the monthly API-credit notice (FOLLOWUPS 217, 231)."""
from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "credit_due", Path(__file__).resolve().parents[2] / "scripts" / "credit_due.py"
)
cd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cd)


def test_quiet_before_the_first_run_day(tmp_path):
    assert cd.notice(date(2026, 12, 1), tmp_path) == ""
    assert cd.notice(date(2026, 12, 7), tmp_path) == ""


def test_due_from_the_8th_until_marked(tmp_path):
    assert "2026-12" in cd.notice(date(2026, 12, 8), tmp_path)
    assert "2026-12" in cd.notice(date(2027, 1, 5), tmp_path)  # still owed into January
    (tmp_path / "2026-12.done").write_text("x")
    assert cd.notice(date(2027, 1, 5), tmp_path) == ""
    assert "2027-01" in cd.notice(date(2027, 1, 8), tmp_path)


def test_cycle_wraps_the_year():
    assert cd.cycle(date(2027, 1, 7)) == "2026-12"
    assert cd.cycle(date(2027, 1, 8)) == "2027-01"
