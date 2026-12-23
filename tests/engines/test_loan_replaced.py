"""A loan replaced when its lender's commitment ends (FOLLOWUPS 285).

The refinance check (``test_refi_test.py``) asks whether the balance could be
refinanced on that date. With ``replace`` set, the cash flow also does it: from
that month the loan the check describes takes the old one's place. Its
payments, the cash paid down when it is smaller, what it costs, the yearly
fees that end, the reserves that come back and what the sale repays all
follow. Unset (the default) nothing moves.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.loan_schedule import PaymentTerms, build_loan_schedule
from app.engines.refi_test import (
    RefiTest,
    Replacement,
    plan_replacement,
    read_refi_test,
    read_replacement,
)
from app.engines.sizing_tests import level_payment_factor
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure rules ───────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_the_setting_is_off_unless_ticked() -> None:
    plain = read_refi_test({"refi_test": {"at_year": 10, "rate_pct": 7, "cost_pct": 1.5}})
    assert plain.replace is False and plain.cost_pct is None
    assert plain.as_dict() == {"at_year": 10, "rate_pct": 7.0}
    ticked = read_refi_test({"refi_test": {"at_year": 10, "rate_pct": 7, "replace": "on", "cost_pct": "1.5"}})
    assert ticked.replace is True and ticked.cost_pct == D("1.5")
    assert ticked.as_dict() == {"at_year": 10, "rate_pct": 7.0, "replace": True, "cost_pct": 1.5}
    # A cost outside the guard rail is dropped, not the setting.
    assert read_refi_test({"refi_test": {"at_year": 10, "rate_pct": 7, "replace": True, "cost_pct": 90}}
                          ).as_dict() == {"at_year": 10, "rate_pct": 7.0, "replace": True}


@pytest.mark.unit
def test_the_new_loan_is_the_balance_or_the_most_the_check_allows() -> None:
    test = RefiTest(at_year=10, rate_pct=D("6.5"), amort_years=35, replace=True, cost_pct=D("1"))
    passes = plan_replacement(test, {"balance": "9000000", "allowed": "10200000"})
    assert passes == {"loan_month": 120, "new_loan": "9000000", "paid_down": "0", "cost": "90000",
                      "rate_pct": 6.5, "amort_years": 35}
    assert read_replacement({"refi_test_result": {"replaced": passes}}) == Replacement(
        loan_month=120, new_loan=D("9000000"), rate_pct=D("6.5"), amort_years=35,
        pay_down_to=None, cost=D("90000"))

    short = plan_replacement(test, {"balance": "9000000", "allowed": "8250000"})
    assert short["new_loan"] == "8250000" and short["paid_down"] == "750000" and short["cost"] == "82500"
    assert read_replacement({"refi_test_result": {"replaced": short}}).pay_down_to == D("8250000")

    # Not ticked, nothing owed, or no answer stored: no replacement.
    assert plan_replacement(RefiTest(at_year=10, rate_pct=D("6.5")), {"balance": "9", "allowed": "9"}) is None
    assert plan_replacement(test, {"balance": "0", "allowed": "5"}) is None
    assert read_replacement({}) is None and read_replacement({"refi_test_result": {"passes": True}}) is None


def _phases(pay_down_to=None) -> list[dict]:
    return [
        {"start_loan_month": 0, "end_loan_month": 24, "carry_type": "io_only", "rate_pct": 5.0},
        {"start_loan_month": 24, "end_loan_month": None, "carry_type": "pi", "rate_pct": 7.0,
         "amort_term_years": 30, "plain_payments": True, "pay_down_to": pay_down_to},
    ]


@pytest.mark.unit
def test_the_schedule_pays_the_new_loan_as_a_plain_monthly_mortgage() -> None:
    """Bond-style terms before (interest twice a year), a level monthly
    payment on the balance after, whatever the loan's own terms were."""
    bond = PaymentTerms(interest_every_months=6, principal_every_months=12, principal_round_to=D("5000"))
    sched = build_loan_schedule(principal=D("1000000"), phases=_phases(), n_months=48,
                                base_rate_pct=5.0, base_amort_years=30, terms=bond)
    before, after = sched.rows[:24], sched.rows[24:]
    assert [r.loan_month for r in before if r.interest_paid] == [5, 11, 17, 23]
    assert all(r.interest_paid == D("25000") for r in before if r.interest_paid)
    assert all(r.paid_down == 0 for r in sched.rows)
    payment = D("1000000") * level_payment_factor(D("7"), 30)
    assert all(abs(r.debt_service - payment) < D("0.01") for r in after)
    assert all(abs(r.set_aside - payment) < D("0.01") for r in after)
    assert abs(after[0].interest_paid - D("1000000") * D("7") / D("1200")) < D("0.01")
    assert after[-1].balance_end < after[0].balance_end < D("1000000")


@pytest.mark.unit
def test_a_smaller_new_loan_is_paid_down_to_outside_debt_service() -> None:
    sched = build_loan_schedule(principal=D("1000000"), phases=_phases(pay_down_to=D("800000")),
                                n_months=36, base_rate_pct=5.0, base_amort_years=30, terms=PaymentTerms())
    first = sched.rows[24]
    assert first.paid_down == D("200000") and sched.rows[23].balance_end == D("1000000")
    payment = D("800000") * level_payment_factor(D("7"), 30)
    assert abs(first.debt_service - payment) < D("0.01")          # the lump sum is not debt service
    assert abs(first.balance_end - (D("800000") - (payment - D("800000") * D("7") / D("1200")))) < D("0.01")
    assert sum((r.paid_down for r in sched.rows), D("0")) == D("200000")
    # A new loan at least as large as the balance pays nothing down.
    same = build_loan_schedule(principal=D("1000000"), phases=_phases(pay_down_to=D("1200000")),
                               n_months=36, base_rate_pct=5.0, base_amort_years=30, terms=PaymentTerms())
    assert all(r.paid_down == 0 for r in same.rows)


# ── Full compute ─────────────────────────────────────────────────────────────

async def _run(session: AsyncSession, refi: dict | None, source_extra: dict | None = None) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Loan replaced")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = "dscr_capped"
    source = {"amount": "1500000", "interest_rate_pct": 6.0, "amort_term_years": 30,
              "hold_term_years": 30, "dscr_min": 1.20, **(source_extra or {})}
    if refi is not None:
        source["refi_test"] = refi
    loan = CapitalModule(
        scenario_id=deal_model.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1, source=source,
        carry={"carry_type": "pi", "io_rate_pct": 6.0},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("1500000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                     amount=D("1500000")))
    await session.flush()
    deal_id, loan_id = deal_model.id, loan.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    rows = list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == deal_id).order_by(CashFlow.period)
    )).scalars())
    items = list((await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == deal_id)
    )).scalars())
    return {
        "source": dict((await session.get(CapitalModule, loan_id)).source),
        "ds": [D(str(r.debt_service)) for r in rows],
        "ncf": [D(str(r.net_cash_flow)) for r in rows],
        "sale": next(r.period for r in rows if r.period_type == PeriodType.exit),
        "items": {(i.label, i.period): D(str(i.net_amount)) for i in items
                  if "Senior" in (i.label or "")},
    }


def _owed(principal: D, rate: str, years: int, after_months: int) -> D:
    r = D(rate) / D("1200")
    pmt = principal * level_payment_factor(D(rate), years)
    growth = (1 + r) ** after_months
    return principal * growth - pmt * (growth - 1) / r


@pytest.mark.asyncio
@pytest.mark.integration
async def test_unticked_the_check_still_moves_nothing(session: AsyncSession) -> None:
    plain = await _run(session, None)
    tested = await _run(session, {"at_year": 2, "rate_pct": 4.0, "dscr_min": 0.5})
    assert "replaced" not in tested["source"]["refi_test_result"]
    assert tested["ds"] == plain["ds"] and tested["ncf"] == plain["ncf"]
    assert tested["items"] == plain["items"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_loan_is_replaced_in_the_cash_flow_on_that_date(session: AsyncSession) -> None:
    plain = await _run(session, None)
    out = await _run(session, {"at_year": 2, "rate_pct": 4.0, "dscr_min": 0.5, "replace": True})
    result = out["source"]["refi_test_result"]
    assert result["passes"] is True
    assert result["replaced"] == {
        "loan_month": 24, "new_loan": result["balance"], "paid_down": "0", "cost": "0",
        "rate_pct": 4.0, "amort_years": 30,
    }
    assert out["source"]["amount"] == plain["source"]["amount"]          # sizing does not move
    par = D(str(out["source"]["amount"]))
    owed = _owed(par, "6", 30, 24)

    # The same payments for two years (months 1 to 24: nothing is paid in
    # the closing month, FOLLOWUPS 324 ruling 1), then from loan month 24
    # (month 25) the new loan's level payment.
    old_payment = par * level_payment_factor(D("6"), 30)
    new_payment = owed * level_payment_factor(D("4"), 30)
    assert out["ds"][0] == 0
    assert all(abs(a - b) < D("0.01") for a, b in zip(out["ds"][:25], plain["ds"][:25]))
    assert all(abs(d - old_payment) < D("0.01") for d in out["ds"][1:25])
    sale = out["sale"]
    assert all(abs(d - new_payment) < D("0.02") for d in out["ds"][25:sale])
    assert new_payment < old_payment

    # Nothing paid down and no cost: the month's cash differs only by the payment.
    assert abs((out["ncf"][25] - plain["ncf"][25]) - (old_payment - new_payment)) < D("0.03")
    assert abs(out["items"][("Senior — replaced by a new loan", 25)] - owed) < D("0.02")
    assert not any("paid down" in label or "cost of the new loan" in label for label, _ in out["items"])

    # The sale repays what the new loan still owes.
    payoff = next(v for (label, period), v in out["items"].items()
                  if label.startswith("Loan Payoff") and period == sale)
    assert abs(payoff - _owed(owed, "4", 30, sale - 24)) < D("0.05")   # months 25 to the sale


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_new_loan_too_small_is_paid_down_in_cash_and_its_cost_goes_out(session: AsyncSession) -> None:
    out = await _run(session, {
        "at_year": 2, "rate_pct": 9.5, "added_tax_annual": 12000, "replace": True, "cost_pct": 2,
    })
    result = out["source"]["refi_test_result"]
    assert result["passes"] is False
    replaced = result["replaced"]
    assert replaced["new_loan"] == result["allowed"] and replaced["paid_down"] == result["shortfall"]
    new_loan = D(replaced["new_loan"])
    assert D(replaced["cost"]) == (new_loan * D("0.02")).quantize(D("1"))

    par = D(str(out["source"]["amount"]))
    owed = _owed(par, "6", 30, 24)
    assert abs(out["items"][("Senior — paid down when it was replaced", 25)] - (owed - new_loan)) < D("0.02")
    assert out["items"][("Senior — cost of the new loan", 25)] == D(replaced["cost"])
    assert abs(out["items"][("Senior — replaced by a new loan", 25)] - new_loan) < D("0.02")
    new_payment = new_loan * level_payment_factor(D("9.5"), 30)
    assert all(abs(d - new_payment) < D("0.02") for d in out["ds"][25:out["sale"]])
    # That month's cash carries both sums going out.
    plain = await _run(session, None)
    old_payment = par * level_payment_factor(D("6"), 30)
    moved = plain["ncf"][25] - out["ncf"][25]
    assert abs(moved - ((owed - new_loan) + D(replaced["cost"]) + (new_payment - old_payment))) < D("0.05")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_date_at_or_after_the_sale_replaces_nothing(session: AsyncSession) -> None:
    plain = await _run(session, None)
    out = await _run(session, {"at_year": 40, "rate_pct": 4.0, "dscr_min": 0.5, "replace": True})
    assert "replaced" not in out["source"].get("refi_test_result", {})
    assert out["ds"] == plain["ds"] and out["ncf"] == plain["ncf"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_yearly_fees_end_and_the_reserve_fund_comes_back_that_month(session: AsyncSession) -> None:
    extra = {
        "annual_fees": [{"label": "Servicing", "rate_pct": 0.5, "basis": "outstanding"}],
        "reserve_fund": {"amount": 30000},
    }
    kept = await _run(session, {"at_year": 2, "rate_pct": 4.0, "dscr_min": 0.5}, extra)
    out = await _run(session, {"at_year": 2, "rate_pct": 4.0, "dscr_min": 0.5, "replace": True}, extra)

    def fee_months(run: dict) -> list[int]:
        return sorted(p for (label, p) in run["items"] if label == "Senior — Servicing")

    assert fee_months(kept)[-1] >= 25 and fee_months(out) == [m for m in fee_months(kept) if m < 25]
    released = "Senior — Reserve Fund released"
    assert kept["items"][(released, kept["sale"])] == D("30000")
    assert out["items"][(released, 25)] == D("30000")
    assert (released, out["sale"]) not in out["items"]
