"""Loan cost summary (FOLLOWUPS 250 G).

Answer key: DBC Finance CDCO quote (11-23-26), page 2 "Bond Summary
Statistics", from the page 4 debt service (semi-annual coupons from
07/15/2027, principal each 01/15): Arbitrage Yield 8.085796%, TIC 8.293955%,
All-In TIC 8.556770%, NIC 7.818931%, Average Coupon 7.510202%, Average Life
25.361, Duration 10.663.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.loan_cost import Payment, loan_cost_summary
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal

_DBC_PRINCIPAL = [0] * 4 + [
    130000, 140000, 155000, 170000, 180000, 195000, 210000, 225000, 240000, 260000,
    280000, 300000, 325000, 345000, 375000, 400000, 430000, 460000, 495000, 535000,
    575000, 615000, 665000, 715000, 765000, 825000, 885000, 955000, 1025000, 1100000,
    1185000]


def _dbc_payments() -> list[Payment]:
    """Page 4: interest on the 2027A/2027B balances, half each coupon."""
    bal_a, bal_b = D("14730000"), D("430000")
    out = []
    for k, prin in enumerate(_DBC_PRINCIPAL):
        interest = bal_a * D("0.075") + bal_b * D("0.09")
        out.append(Payment(k + 0.5, interest / 2, D("0")))
        out.append(Payment(k + 1.0, interest / 2, D(prin)))
        to_b = min(D(prin), bal_b)
        bal_b -= to_b
        bal_a -= D(prin) - to_b
    return out


@pytest.mark.unit
def test_dbc_bond_summary_statistics() -> None:
    s = loan_cost_summary(
        _dbc_payments(), par=D("15160000"), issue_discount=D("883800"),
        underwriter_discount=D("303200"), other_costs=D("350000") + D("17676"),
    )
    assert s["total_interest"] == 28875225
    assert s["arbitrage_yield_pct"] == pytest.approx(8.085796, abs=1e-6)
    assert s["tic_pct"] == pytest.approx(8.293955, abs=1e-6)
    assert s["all_in_tic_pct"] == pytest.approx(8.556770, abs=1e-6)
    assert s["nic_pct"] == pytest.approx(7.818931, abs=1e-6)
    assert s["average_coupon_pct"] == pytest.approx(7.510202, abs=1e-6)
    assert s["average_life_years"] == 25.361
    assert s["duration_years"] == 10.663


@pytest.mark.unit
def test_plain_loan_at_par_costs_its_rate() -> None:
    # $1M at 6% paid semi-annually, all principal at 10 years: every yield is
    # 6% when nothing is deducted; finance costs raise only the all-in rate.
    pays = [Payment(0.5 * (k + 1), D("30000"), D("1000000") if k == 19 else D("0"))
            for k in range(20)]
    s = loan_cost_summary(pays, par=D("1000000"), other_costs=D("20000"))
    assert s["arbitrage_yield_pct"] == pytest.approx(6.0, abs=1e-6)
    assert s["tic_pct"] == pytest.approx(6.0, abs=1e-6)
    assert s["all_in_tic_pct"] > 6.2
    assert s["average_life_years"] == 10.0
    assert s["nic_pct"] == pytest.approx(6.0, abs=1e-6)


@pytest.mark.unit
def test_nothing_to_measure() -> None:
    assert loan_cost_summary([], par=D("100")) is None
    assert loan_cost_summary([Payment(1, D("5"), D("0"))], par=D("100")) is None
    assert loan_cost_summary([Payment(1, D("5"), D("100"))], par=D("0")) is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_compute_writes_loan_cost(session: AsyncSession) -> None:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Loan cost")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    loan = CapitalModule(
        scenario_id=dm.id, label="Perm", vehicle_type=VehicleType.debt.value, stack_position=1,
        source={"amount": "1000000", "interest_rate_pct": 6.0, "amort_term_years": 30,
                "hold_term_years": 10, "auto_size": True, "binding_constraint": "gap_fill",
                "issue_price_pct": 98},
        carry={"phases": [{"name": "construction", "carry_type": "pi"},
                          {"name": "operation", "carry_type": "pi"}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D("2000000"),
                        phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                     amount=D("1000000")))
    await session.flush()
    loan_id, project_id = loan.id, project.id
    await compute_cash_flows(dm.id, session)
    await session.commit()
    session.expire_all()
    src = (await session.get(CapitalModule, loan_id)).source
    lc = src["loan_cost"]
    # Monthly 6% mortgage: 6% coupon, a semi-annual-equivalent yield on par of
    # 6.0755%; the 2% issue discount lifts the arbitrage yield above that and
    # the finance costs lift the all-in rate higher still.
    assert lc["average_coupon_pct"] == pytest.approx(6.0, abs=1e-6)
    assert lc["arbitrage_yield_pct"] > 6.1
    assert lc["all_in_tic_pct"] > lc["arbitrage_yield_pct"] + 0.1
    assert 15 < lc["average_life_years"] < 30
    assert lc["final_year"] >= 30.0  # amortization runs its full 30 years
