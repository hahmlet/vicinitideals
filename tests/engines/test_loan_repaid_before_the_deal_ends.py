"""A loan that finishes paying down before the deal ends stops being paid
(Dec 2026). The level-payment constants knew nothing of loan months: a
15-year loan in a 30-year hold went on charging its payment for another 15
years. Found while testing a variable-rate loan against the month-by-month
layout; it never touched a hold shorter than the loan's paydown."""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal
pytestmark = [pytest.mark.asyncio, pytest.mark.integration]


async def _run(session: AsyncSession, *, amort: int, legacy: bool, fee: bool = False):
    """One loan of a typed $1,000,000 at 6%, paying down over ``amort``
    years, in a deal held 30 years."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Long hold")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    source = {"amount": "1000000", "interest_rate_pct": 6.0, "amort_term_years": amort,
              "hold_term_years": 30, "auto_size": False}
    if fee:
        source["annual_fees"] = [{"label": "Servicing fee", "rate_pct": 0.25, "basis": "original"}]
    loan = CapitalModule(
        scenario_id=deal_model.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1, source=source,
        carry=({"carry_type": "pi", "io_rate_pct": 6.0, "amort_term_years": amort} if legacy else
               {"schedule": [{"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
                              "rate_pct": 6.0, "amort_term_years": amort}]}),
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("3000000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                     amount=D("1000000"), auto_size=False))
    await session.flush()
    deal_id = deal_model.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    rows = list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == deal_id).order_by(CashFlow.period))).scalars())
    fees = {i.period: D(str(i.net_amount)) for i in (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == deal_id, CashFlowLineItem.label == "Senior — Servicing fee"))).scalars()}
    return [(r.period, r.period_type, D(str(r.debt_service))) for r in rows], fees


def _level_payment(years: int) -> Decimal:
    r, n = D("0.005"), years * 12
    return D("1000000") * r * (1 + r) ** n / ((1 + r) ** n - 1)


@pytest.mark.parametrize("legacy", [False, True], ids=["typed schedule", "older carry block"])
async def test_a_15_year_loan_stops_being_paid_after_15_years(session: AsyncSession, legacy: bool) -> None:
    rows, _fees = await _run(session, amort=15, legacy=legacy)
    assert len(rows) > 181 + 120 and rows[-1][1] == PeriodType.exit
    payment = _level_payment(15)
    # Nothing in the closing month; 180 level payments from the month after
    # (FOLLOWUPS 324 ruling 1) ...
    assert rows[0][2] == 0
    assert all(abs(ds - payment) < D("0.02") for _p, _t, ds in rows[1:180])
    assert abs(sum(ds for _p, _t, ds in rows[1:181]) - payment * 180) < 1
    # ... and nothing after: not in the years that follow, not in the sale month.
    assert all(ds == 0 for _p, _t, ds in rows[181:])


@pytest.mark.parametrize("legacy", [False, True], ids=["typed schedule", "older carry block"])
async def test_a_loan_still_owed_at_the_sale_pays_every_month_as_before(session: AsyncSession, legacy: bool) -> None:
    """Paying down over 35 years in a 30-year hold: still the level payment
    in every month after closing, the sale month included."""
    rows, _fees = await _run(session, amort=35, legacy=legacy)
    payment = _level_payment(35)
    assert rows[0][2] == 0
    assert all(abs(ds - payment) < D("0.02") for _p, _t, ds in rows[1:])


async def test_a_yearly_fee_on_the_original_amount_ends_with_the_loan(session: AsyncSession) -> None:
    rows, fees = await _run(session, amort=15, legacy=False, fee=True)
    assert set(fees) == set(range(1, 181))
    assert all(abs(v - D("1000000") * D("0.25") / 1200) < D("0.01") for v in fees.values())
