"""scripts/monthly_credit.py: the standing orders' order and the monthly budget (FOLLOWUPS 217, 231)."""
from __future__ import annotations

import importlib.util
import sys
import pytest
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


mc = _load("monthly_credit")
mf = _load("monthly_fetch")


def _costs(table: dict[str, float]):
    """An executor that 'spends' a fixed amount per step and remembers the order it ran in."""
    ran: list[str] = []

    def execute(step):
        ran.append(step.name)
        return mc.Outcome("ok", cost=table.get(step.name, 0.0))

    return execute, ran


# -- ordering


def test_the_standing_orders_run_in_item_217_order():
    names = [s.name for s in mc.plan()]
    assert names[:5] == ["audit", "security", "sweep", "code-changes", "building-codes"]
    assert names[5:] == [f"completeness-{p[0]}" for p in mc.PLACES]
    assert len(mc.PLACES) == 30 and names[5] == "completeness-portland"  # most greens first
    assert names[-1] == "completeness-state"


def test_every_paid_step_has_a_budget_and_free_steps_have_none():
    by = {s.name: s for s in mc.plan()}
    assert by["audit"].budget == by["sweep"].budget == 0
    assert all(s.budget > 0 for s in mc.plan() if s.kind in ("security", "code-changes",
                                                            "building-codes", "completeness"))


def test_only_keeps_the_fixed_order_whatever_order_it_is_asked_in():
    names = [s.name for s in mc.plan(["completeness-state", "security", "audit"])]
    assert names == ["audit", "security", "completeness-state"]
    assert len(mc.plan(["completeness"])) == 30


def test_an_unknown_step_is_refused():
    try:
        mc.plan(["securty"])
    except SystemExit as exc:
        assert "securty" in str(exc)
    else:
        raise AssertionError("a misspelt step must not silently run nothing")


def test_run_plan_runs_steps_in_the_order_given():
    execute, ran = _costs({})
    steps = mc.plan()
    mc.run_plan(steps, mc.Purse(1000), execute)
    assert ran == [s.name for s in steps]


# -- budget


def test_a_step_that_would_pass_the_total_is_skipped_and_cheaper_ones_still_run():
    steps = [mc.Step("a", "x", 10), mc.Step("big", "x", 25), mc.Step("c", "x", 5), mc.Step("free", "x", 0)]
    execute, ran = _costs({"a": 9.0, "c": 4.0})
    results = mc.run_plan(steps, mc.Purse(30), execute)
    assert ran == ["a", "c", "free"]
    big = results[1]
    assert big.outcome.status == "skipped" and big.outcome.needs_steph


def test_the_whole_budget_is_reserved_not_the_expected_cost():
    # $9 spent, $21 left: a $22 step may cost far less, but it could cost $22 -- refused.
    execute, ran = _costs({"a": 9.0})
    mc.run_plan([mc.Step("a", "x", 10), mc.Step("b", "x", 22)], mc.Purse(30), execute)
    assert ran == ["a"]


def test_a_step_that_exactly_fits_runs():
    execute, ran = _costs({"a": 10.0})
    mc.run_plan([mc.Step("a", "x", 10), mc.Step("b", "x", 20)], mc.Purse(30), execute)
    assert ran == ["a", "b"]


def test_spend_never_passes_the_total_when_steps_stay_within_their_budgets():
    steps = mc.plan()
    execute, _ = _costs({s.name: s.budget for s in steps})  # every step spends its whole cap
    purse = mc.Purse(mc.DEFAULT_TOTAL_USD)
    mc.run_plan(steps, purse, execute)
    assert purse.spent <= mc.DEFAULT_TOTAL_USD


def test_free_steps_run_even_with_nothing_left():
    execute, ran = _costs({})
    mc.run_plan([mc.Step("audit", "audit"), mc.Step("w", "x", 1)], mc.Purse(5, spent=5), execute)
    assert ran == ["audit"]


def test_earlier_spend_this_month_counts_against_the_total():
    execute, ran = _costs({})
    mc.run_plan([mc.Step("w", "x", 20)], mc.Purse(150, spent=140), execute)
    assert ran == []


def test_a_step_already_done_this_month_is_not_run_again():
    execute, ran = _costs({})
    results = mc.run_plan([mc.Step("security", "security", 20), mc.Step("sweep", "sweep")],
                          mc.Purse(150), execute, done_before={"security"})
    assert ran == ["sweep"]
    assert results[0].outcome.status == "skipped"


def test_a_crashing_step_is_reported_and_the_month_goes_on():
    def execute(step):
        if step.name == "a":
            raise RuntimeError("boom")
        return mc.Outcome("ok", cost=1.0)

    purse = mc.Purse(10)
    results = mc.run_plan([mc.Step("a", "x", 2), mc.Step("b", "x", 2)], purse, execute)
    assert [r.outcome.status for r in results] == ["error", "ok"]
    assert "boom" in results[0].outcome.findings[0] and purse.spent == 1.0


def test_the_default_total_leaves_room_under_the_stop_line():
    assert mc.DEFAULT_TOTAL_USD < mc.credit_worker.STOP_LINE_USD


# -- briefs, audit, summary


def test_completeness_briefs_name_the_place_rules_and_store():
    text = mc.completeness_brief(("tigard", "Tigard", "or/washington/tigard.yaml", 6))
    assert "completeness-tigard" in text and "Tigard only" in text
    assert "flats/config/jurisdictions/or/washington/tigard.yaml" in text
    assert "flats/provenance/docs/or/washington/tigard/" in text
    assert "{" not in text  # every placeholder filled
    state = mc.completeness_brief(mc.PLACES[-1])
    assert "OAR 660-046" in state and "{" not in state


def test_security_brief_carries_the_branch_and_the_audit():
    text = mc.security_brief("monthly/security-2027-01", "| x |")
    assert "monthly/security-2027-01" in text and "| x |" in text and "{" not in text


def test_audit_rows_mark_held_packages():
    rows = mc.parse_audit({"dependencies": [
        {"name": "PyPDF", "version": "6.19.0", "vulns": [{"id": "GHSA-1", "fix_versions": ["6.21"]}]},
        {"name": "pillow", "version": "11.0", "vulns": [{"id": "PYSEC-2", "fix_versions": ["11.3"]}]},
        {"name": "ok", "version": "1", "vulns": []},
    ]})
    assert [r["name"] for r in rows] == ["pillow", "pypdf"]
    assert rows[1]["held"] and not rows[0]["held"]
    assert "pillow" in mc.audit_markdown(rows)


def test_watch_counts_reads_the_report_count_line():
    log = "# Building-code watch, 2027-01-08\n\n1 changed, 2 failed, 40 unchanged\n\n## Changed\n- `x` changed"
    assert mc.watch_counts(log) == {"changed": 1, "failed": 2, "unchanged": 40}
    assert mc.watch_counts("nothing here") == {}


def test_summary_lists_steph_items_and_the_total(tmp_path):
    steps = [mc.Step("a", "x", 5), mc.Step("b", "x", 50)]
    execute, _ = _costs({"a": 2.5})
    purse = mc.Purse(10)
    results = mc.run_plan(steps, purse, execute)
    (tmp_path / "2027-01-08").mkdir()
    data = mc.write_summary(tmp_path / "2027-01-08", date(2027, 1, 8), "2027-01", results, purse,
                            dry=False, finished=True)
    text = (tmp_path / "2027-01-08" / "summary.md").read_text(encoding="utf-8")
    assert "Spent $2.50 of the $10.00" in text and "## Needs Steph" in text
    assert data["needs_steph"] and data["status"] == "done"
    latest = (tmp_path / "latest.json").read_text(encoding="utf-8")
    assert '"needs": 1' in latest


def test_runs_dir_follows_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("MONTHLY_RUNS_DIR", str(tmp_path))
    assert mc.runs_dir() == tmp_path


# -- the PC side


def test_fetch_notice_is_silent_once_fetched_and_before_any_run():
    info = {"date": "2027-01-08", "finished": True, "status": "done", "spent_usd": 61.2, "needs": 4}
    line = mf.notice_line(info, set(), date(2027, 1, 9))
    assert line.startswith("Monthly run 2027-01-08: done, $61.20, 4 to look at")
    assert mf.notice_line(info, {"2027-01-08"}, date(2027, 1, 9)) == ""
    assert mf.notice_line({}, set(), date(2027, 1, 9)) == ""
    assert "not reachable" in mf.notice_line(None, set(), date(2027, 1, 9))
    assert mf.notice_line(None, set(), date(2027, 1, 3)) == ""


def test_fetch_records_the_runner_spend_once(tmp_path):
    row = mf.ledger_row({"date": "2027-01-08", "spent_usd": 61.234567})
    assert row["event"] == "spend" and row["cost_usd"] == 61.2346 and row["id"] == "monthly-2027-01-08"
    ledger = tmp_path / "ledger.jsonl"
    assert not mf.already_spent(row["id"], ledger)
    ledger.write_text('{"event": "spend", "id": "monthly-2027-01-08"}\n', encoding="utf-8")
    assert mf.already_spent(row["id"], ledger)


def test_a_batch_over_its_step_budget_is_refused_before_anything_is_sent(monkeypatch, tmp_path):
    cb = _load("cited_batch")

    class NoClient:
        class messages:  # noqa: N801 - mirrors the SDK's attribute path
            class batches:  # noqa: N801
                @staticmethod
                def create(**_kw):
                    raise AssertionError("nothing may be sent past the step budget")

    request = {"custom_id": "a", "params": {"model": "m", "max_tokens": 64000,
                                            "messages": [{"role": "user", "content": "x" * 3000}]}}
    monkeypatch.setenv("CREDIT_BATCH_MAX_USD", "0.10")
    assert cb.run("t", [request], tmp_path, client=NoClient()) is None


# --- runner data is untrusted (security review 2026-12-12) ------------------------------


@pytest.mark.parametrize("bad", ["2027-01-08; rm -rf /", "../../etc", "2027-1-8", "", None, 20270108,
                                 "2027-01-08-dry\n", "$(id)"])
def test_a_bad_run_date_from_the_runner_is_refused(bad) -> None:
    with pytest.raises(RuntimeError):
        mf.checked(bad, mf.DAY_RE, "run date")


def test_good_dates_and_months_pass() -> None:
    assert mf.checked("2027-01-08", mf.DAY_RE, "run date") == "2027-01-08"
    assert mf.checked("2027-01-08-dry", mf.DAY_RE, "run date") == "2027-01-08-dry"
    assert mf.checked("2027-01", mf.MONTH_RE, "month") == "2027-01"
    with pytest.raises(RuntimeError):
        mf.checked("2027-01;x", mf.MONTH_RE, "month")


def test_the_notice_never_echoes_an_unreadable_date() -> None:
    line = mf.notice_line({"date": "$(touch /tmp/x)", "finished": True}, set(), date(2027, 1, 9))
    assert "$(" not in line and "unreadable" in line


def _tar(entries: dict[str, bytes | None]) -> bytes:
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in entries.items():
            info = tarfile.TarInfo(name)
            if data is None:
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_only_the_run_layout_comes_home(tmp_path) -> None:
    blob = _tar({
        "./summary.md": b"ok", "./summary.json": b"{}", "./reports": None, "./reports/audit.md": b"a",
        "./briefs": None, "./briefs/security.md": b"b", "./sweep.log": b"l",
        "./.git": None, "./.git/config": b"[core]\nfsmonitor = evil", "./.claude/settings.json": b"{}",
        "./security-branch": None, "./security-branch/x.md": b"x", "./reports/run.sh": b"#!",
        "./reports/deep/x.md": b"x", "./.envrc": b"x",
    })
    skipped = mf.safe_extract(blob, tmp_path)
    got = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert got == ["briefs", "briefs/security.md", "reports", "reports/audit.md",
                   "summary.json", "summary.md", "sweep.log"]
    assert "./.git/config" in skipped and "./security-branch/x.md" in skipped
