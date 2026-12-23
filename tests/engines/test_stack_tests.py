"""Checks across all of a deal's loans together (FOLLOWUPS 285 slice 6).

An output only: the taxable share of one lender's financing, coverage with
every scheduled loan counted, and those loans against the value. No cash and
no loan size moves. No settings = no checks.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.sizing_tests import level_payment_factor
from app.engines.stack_tests import (
    ROLE_GROUP,
    ROLE_LEFTOVER,
    ROLE_SCHEDULED,
    ROLE_TESTED,
    StackLoan,
    StackTests,
    read_financing_group,
    read_stack_tests,
    read_tax_status,
    run_stack_tests,
)
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure rules ───────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_settings_need_at_least_one_limit() -> None:
    assert read_stack_tests(None) is None
    assert read_stack_tests({"stack_tests": {}}) is None
    assert read_stack_tests({"stack_tests": "25"}) is None
    # Out-of-range figures are dropped, not clamped.
    assert read_stack_tests({"stack_tests": {
        "taxable_share_max_pct": 120, "combined_dscr_min": 0, "combined_ltv_max_pct": -5,
    }}) is None
    tests = read_stack_tests({"stack_tests": {
        "taxable_share_max_pct": "25", "combined_dscr_min": 1.1, "combined_ltv_max_pct": 100,
    }})
    assert tests == StackTests(D("25"), D("1.1"), D("100"))
    assert tests.as_dict() == {
        "taxable_share_max_pct": 25.0, "combined_dscr_min": 1.1, "combined_ltv_max_pct": 100.0,
    }
    assert read_stack_tests({"stack_tests": {"combined_dscr_min": 1.1}}).as_dict() == {
        "combined_dscr_min": 1.1,
    }


@pytest.mark.unit
def test_the_two_marks_on_a_loan() -> None:
    assert read_tax_status({"tax_status": " Taxable "}) == "taxable"
    assert read_tax_status({"tax_status": "tax_exempt"}) == "tax_exempt"
    assert read_tax_status({"tax_status": "municipal"}) is None
    assert read_tax_status(None) is None
    assert read_financing_group({"financing_group": "  Agency  "}) == "Agency"
    assert read_financing_group({"financing_group": "   "}) is None


def _stack() -> list[StackLoan]:
    return [
        StackLoan("Senior", D("9000000"), ROLE_TESTED, D("600000"), D("4"), "tax_exempt"),
        StackLoan("Taxable piece", D("1000000"), ROLE_GROUP, D("80000"), D("6.5"), "taxable"),
        StackLoan("Hard second", D("2000000"), ROLE_SCHEDULED, D("120000"), D("5")),
        StackLoan("Soft third", D("3000000"), ROLE_LEFTOVER, D("0"), D("3")),
    ]


@pytest.mark.unit
def test_each_check_counts_the_right_loans() -> None:
    out = run_stack_tests(
        StackTests(D("25"), D("1.10"), D("100")), loans=_stack(),
        noi=D("1000000"), value=D("15000000"), value_basis="appraised",
    )
    # Taxable share: inside the lender's own financing, not the whole stack.
    assert out["group_amount"] == "10000000" and out["taxable_amount"] == "1000000"
    assert out["taxable_share_pct"] == 10.0 and out["taxable_ok"] is True
    # Coverage and loan-to-value: every loan with a scheduled payment.
    assert out["scheduled_amount"] == "12000000" and out["scheduled_payment"] == "800000"
    assert out["combined_dscr"] == "1.2500" and out["dscr_ok"] is True
    assert out["combined_ltv_pct"] == 80.0 and out["ltv_ok"] is True
    # The lender's own financing alone, and everything owed, for reference.
    assert out["group_dscr"] == "1.4706" and out["group_ltv_pct"] == 66.67
    assert out["leftover_cash_amount"] == "3000000"
    assert out["all_debt_amount"] == "15000000" and out["all_debt_ltv_pct"] == 100.0
    assert out["passes"] is True
    # The table of loans: shares of all debt add to 100.
    rows = out["rows"]
    assert [r["label"] for r in rows] == ["Senior", "Taxable piece", "Hard second", "Soft third"]
    assert [r["share_pct"] for r in rows] == [60.0, 6.67, 13.33, 20.0]
    assert rows[3]["annual_payment"] is None and rows[0]["annual_payment"] == "600000"
    assert rows[1]["tax_status"] == "taxable" and rows[2]["tax_status"] is None


@pytest.mark.unit
def test_a_limit_can_fail_and_an_unset_one_says_nothing() -> None:
    out = run_stack_tests(
        StackTests(D("5"), D("1.30"), D("75")), loans=_stack(),
        noi=D("1000000"), value=D("15000000"), value_basis="cap_rate",
    )
    assert (out["taxable_ok"], out["dscr_ok"], out["ltv_ok"]) == (False, False, False)
    assert out["passes"] is False

    only_ltv = run_stack_tests(
        StackTests(combined_ltv_max_pct=D("80")), loans=_stack(),
        noi=D("1000000"), value=D("15000000"), value_basis="cap_rate",
    )
    assert only_ltv["ltv_ok"] is True and only_ltv["passes"] is True
    assert only_ltv["taxable_ok"] is None and only_ltv["dscr_ok"] is None
    assert only_ltv["taxable_share_pct"] == 10.0   # still shown

    # No value: the loan-to-value check has nothing to measure.
    blind = run_stack_tests(
        StackTests(combined_ltv_max_pct=D("80")), loans=_stack(),
        noi=D("1000000"), value=None, value_basis=None,
    )
    assert blind["ltv_ok"] is None and blind["passes"] is None
    assert blind["combined_ltv_pct"] is None and blind["value"] is None


@pytest.mark.unit
def test_exactly_at_a_limit_passes() -> None:
    loans = [
        StackLoan("Senior", D("7500000"), ROLE_TESTED, D("500000"), None, "tax_exempt"),
        StackLoan("Taxable", D("2500000"), ROLE_GROUP, D("300000"), None, "taxable"),
    ]
    out = run_stack_tests(
        StackTests(D("25"), D("1.25"), D("100")), loans=loans,
        noi=D("1000000"), value=D("10000000"), value_basis="appraised",
    )
    assert (out["taxable_ok"], out["dscr_ok"], out["ltv_ok"]) == (True, True, True)


# ── In the engine ────────────────────────────────────────────────────────────

def _loan(dm_id, label, pos, amount, rate, **source):
    return CapitalModule(
        scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value,
        stack_position=pos,
        source={"amount": str(amount), "interest_rate_pct": rate, "amort_term_years": 30,
                "hold_term_years": 10, "auto_size": False, "finance_cost_pct": 0, **source},
        carry={"schedule": [{"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
                             "rate_pct": rate, "amort_term_years": 30}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


async def _seed(session: AsyncSession, senior_extra: dict) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Stack tests")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    senior = _loan(dm.id, "Senior", 1, 600000, 5.0, tax_status="tax_exempt",
                   financing_group="Agency", **senior_extra)
    taxable = _loan(dm.id, "Taxable piece", 2, 100000, 7.0, tax_status="taxable",
                    financing_group="agency")     # the name matches whatever the case
    second = _loan(dm.id, "Hard second", 3, 200000, 6.0)
    soft = _loan(dm.id, "Soft third", 4, 300000, 3.0, leftover_cash={"share_pct": 50})
    equity = CapitalModule(
        scenario_id=dm.id, label="Owner", vehicle_type=VehicleType.equity.value,
        stack_position=90, source={"auto_size": True, "is_residual": True},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    loans = [senior, taxable, second, soft]
    session.add_all([*loans, equity])
    session.add(UseLine(project_id=project.id, label="Purchase", amount=D("1500000"),
                        phase="acquisition", cost_category="acquisition"))
    await session.flush()
    for m in loans:
        session.add(CapitalModuleProject(capital_module_id=m.id, project_id=project.id,
                                         amount=D(str(m.source["amount"])), auto_size=False))
    session.add(CapitalModuleProject(capital_module_id=equity.id, project_id=project.id,
                                     amount=D("0"), auto_size=True))
    await session.flush()
    dm_id, senior_id, others = dm.id, senior.id, [taxable.id, second.id, soft.id]
    await compute_cash_flows(dm_id, session)
    await session.commit()
    session.expire_all()
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    return {
        "senior": dict((await session.get(CapitalModule, senior_id)).source),
        "others": [dict((await session.get(CapitalModule, i)).source) for i in others],
        "cash": [(str(r.noi), str(r.debt_service), str(r.net_cash_flow)) for r in rows],
    }


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_checks_are_an_output_and_move_nothing(session: AsyncSession) -> None:
    plain = await _seed(session, {})
    tested = await _seed(session, {"stack_tests": {
        "taxable_share_max_pct": 25, "combined_dscr_min": 1.10, "combined_ltv_max_pct": 100,
    }})
    assert "stack_test_result" not in plain["senior"]
    assert tested["cash"] == plain["cash"]                    # not a dollar moved
    assert all("stack_test_result" not in s for s in tested["others"])

    out = tested["senior"]["stack_test_result"]
    assert [(r["label"], r["role"]) for r in out["rows"]] == [
        ("Senior", ROLE_TESTED), ("Taxable piece", ROLE_GROUP),
        ("Hard second", ROLE_SCHEDULED), ("Soft third", ROLE_LEFTOVER),
    ]
    # Taxable share: $100,000 of the $700,000 the two "Agency" loans make.
    assert out["group_amount"] == "700000" and out["taxable_amount"] == "100000"
    assert out["taxable_share_pct"] == 14.29 and out["taxable_ok"] is True
    # Each scheduled loan is counted at its own level yearly payment.
    pay = sum(
        D(amt) * level_payment_factor(D(rate), 30) * 12
        for amt, rate in (("600000", "5"), ("100000", "7"), ("200000", "6"))
    )
    assert abs(D(out["scheduled_payment"]) - pay) <= 2
    assert out["scheduled_amount"] == "900000" and out["leftover_cash_amount"] == "300000"
    assert out["all_debt_amount"] == "1200000"
    # NOI is the first twelve stabilized months the cash flow shows.
    noi = D(out["noi"])
    assert noi > 0
    assert abs(D(out["combined_dscr"]) - noi / D(out["scheduled_payment"])) < D("0.0001")
    assert out["dscr_ok"] is (noi >= D(out["scheduled_payment"]) * D("1.10"))
    # Value: that NOI at the deal's 5.5% cap rate (no appraisal typed).
    assert out["value_basis"] == "cap_rate"
    # (Both are whole dollars: the NOI rounded, then divided by 5.5%.)
    assert abs(D(out["value"]) - noi / D("0.055")) <= D("0.5") / D("0.055") + 1
    assert out["ltv_ok"] is (D("900000") <= D(out["value"]))
    assert out["passes"] is (out["taxable_ok"] and out["dscr_ok"] and out["ltv_ok"])


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_lenders_own_value_and_test_payment_are_used(session: AsyncSession) -> None:
    got = await _seed(session, {
        "stack_tests": {"combined_ltv_max_pct": 50},
        "sizing_tests": {"appraised_value": 1600000, "payment": "amortizing",
                         "amort_years": 25, "rate_addon_pct": 1},
    })
    out = got["senior"]["stack_test_result"]
    assert out["value"] == "1600000" and out["value_basis"] == "appraised"
    assert out["combined_ltv_pct"] == 56.25 and out["ltv_ok"] is False     # 900 / 1,600
    assert out["passes"] is False and out["dscr_ok"] is None
    # The senior is counted at the lender's test payment: 6% over 25 years.
    senior_row = out["rows"][0]
    want = D("600000") * level_payment_factor(D("6"), 25) * 12
    assert abs(D(senior_row["annual_payment"]) - want) <= 1
