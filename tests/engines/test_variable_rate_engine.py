"""A variable-rate loan with a rate cap, through the cash flow engine
(FOLLOWUPS 285 slice 10): the rate it pays, the cap's cost at closing, the
money set aside for the next cap, and the stored result. The arithmetic alone
is in tests/engines/test_variable_rate.py."""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.variable_rate import CAP_LINE_SUFFIX, ESCROW_FEE_LABEL
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlowLineItem
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal
pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

INDEX = {"index_pct": 4.0, "index_label": "SIFMA", "spread_pct": 0.5}
CAP = {**INDEX, "cap_strike_pct": 5.0, "cap_term_years": 5, "cap_cost_pct": 1.5}
CAP_LINE = f"Senior{CAP_LINE_SUFFIX}"


async def _seed(session: AsyncSession, source_extra: dict, *, rate: float = 6.0):
    """One coverage-sized loan paying down over 30 years, stored at ``rate``."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Variable rate")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = "dscr_capped"
    loan = CapitalModule(
        scenario_id=deal_model.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "3000000", "interest_rate_pct": rate, "amort_term_years": 30,
                "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill",
                "dscr_min": 1.20, **source_extra},
        carry={"schedule": [{"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
                             "rate_pct": rate, "amort_term_years": 30}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    # Big enough that coverage, not the gap, decides the loan.
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("3000000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                     amount=D("3000000")))
    await session.flush()
    return deal_model.id, loan.id, project.id


async def _compute(session: AsyncSession, deal_id, loan_id, project_id) -> dict:
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    loan = await session.get(CapitalModule, loan_id)
    uses = {u.label: D(str(u.amount or 0)) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id))).scalars()}
    return {"source": dict(loan.source), "carry": dict(loan.carry), "uses": uses,
            "amount": D(str(loan.source["amount"]))}


async def _run(session: AsyncSession, source_extra: dict, *, rate: float = 6.0) -> dict:
    ids = await _seed(session, source_extra, rate=rate)
    return {**await _compute(session, *ids), "ids": ids}


async def test_a_fixed_rate_loan_is_untouched(session: AsyncSession) -> None:
    b = await _run(session, {})
    assert b["source"]["interest_rate_pct"] == 6.0 and b["carry"]["schedule"][0]["rate_pct"] == 6.0
    assert "variable_rate_result" not in b["source"] and CAP_LINE not in b["uses"]


async def test_the_loan_pays_the_index_plus_what_is_added_to_it(session: AsyncSession) -> None:
    fixed_at_6 = await _run(session, {})
    fixed_at_4_5 = await _run(session, {}, rate=4.5)
    b = await _run(session, {"variable_rate": INDEX})       # stored at 6%, floats at 4% + 0.5%

    # The paying rate is written over every rate the loan holds ...
    assert b["source"]["interest_rate_pct"] == 4.5
    assert b["carry"]["schedule"][0]["rate_pct"] == 4.5
    # ... so the whole engine sees a 4.5% loan: coverage allows more of it.
    assert b["amount"] == fixed_at_4_5["amount"] > fixed_at_6["amount"]
    result = b["source"]["variable_rate_result"]
    assert result["pay_rate_pct"] == 4.5 and result["index_pct"] == 4.0 and result["spread_pct"] == 0.5
    # No cap: nothing bounds the rate, nothing is bought, nothing is set aside.
    assert result["max_rate_pct"] is None and result["cap_cost"] == "0" and result["escrow_annual"] == "0"
    assert CAP_LINE not in b["uses"]


async def test_the_cap_is_a_cost_at_closing_and_the_next_one_is_saved_for(session: AsyncSession) -> None:
    no_escrow = await _run(session, {"variable_rate": CAP})
    b = await _run(session, {"variable_rate": {**CAP, "cap_escrow_pct": 125}})
    deal_id = b["ids"][0]
    amount = b["amount"]

    # The cap: 1.5% of the loan as sized, a cost line the sources raise.
    assert abs(b["uses"][CAP_LINE] - amount * D("0.015")) <= 1
    cap_line = (await session.execute(select(UseLine).where(
        UseLine.project_id == b["ids"][2], UseLine.label == CAP_LINE))).scalar_one()
    assert cap_line.source_capital_module_id == b["ids"][1] and cap_line.notes.startswith("Auto-computed")

    # The escrow: 1.5% x 125% over 5 years = 0.375% of the loan a year, paid
    # monthly with the loan's payments, and not counted in coverage (the loan
    # is the same size with or without it).
    assert amount == no_escrow["amount"]
    escrow = sorted((await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == deal_id,
        CashFlowLineItem.label == f"Senior — {ESCROW_FEE_LABEL}",
    ))).scalars(), key=lambda li: li.period)
    assert len(escrow) >= 12
    assert all(abs(D(str(li.net_amount)) - amount * D("0.375") / 1200) < D("0.01") for li in escrow[:24])
    none = (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == no_escrow["ids"][0],
        CashFlowLineItem.label == f"Senior — {ESCROW_FEE_LABEL}",
    ))).scalars().all()
    assert not none

    result = b["source"]["variable_rate_result"]
    assert result["pay_rate_pct"] == 4.5 and result["max_rate_pct"] == 5.5 and result["at_the_cap"] is False
    assert abs(D(result["extra_interest_at_cap"]) - amount * D("0.01")) <= 1
    assert abs(D(result["cap_cost"]) - b["uses"][CAP_LINE]) <= 1
    assert abs(D(result["escrow_annual"]) - amount * D("0.00375")) <= 1
    assert result["test_rate_pct"] is None and result["test_covers_cap"] is None


async def test_the_lenders_test_rate_is_compared_with_the_capped_rate(session: AsyncSession) -> None:
    counted = {"annual_fees": [{"label": "Credit enhancement fee", "rate_pct": 0.5}]}

    def tests(addon: float) -> dict:
        return {"sizing_tests": {"payment": "amortizing", "amort_years": 30, "rate_addon_pct": addon}}

    # Tested at the paying rate + the counted fees + 2 points = 7.00%; the
    # most the loan can pay under its cap, with those fees, is 6.00%.
    strict = await _run(session, {"variable_rate": CAP, **counted, **tests(2.0)})
    result = strict["source"]["variable_rate_result"]
    assert strict["source"]["sizing_summary"]["test_rate_pct"] == 7.0
    assert result["test_rate_pct"] == 7.0 and result["max_rate_with_fees_pct"] == 6.0
    assert result["test_covers_cap"] is True

    # A quarter point over the paying rate does not reach the cap.
    loose = await _run(session, {"variable_rate": CAP, **counted, **tests(0.25)})
    assert loose["source"]["variable_rate_result"]["test_rate_pct"] == 5.25
    assert loose["source"]["variable_rate_result"]["test_covers_cap"] is False
    # The harder test allows the smaller loan.
    assert strict["amount"] < loose["amount"]


async def test_an_index_above_the_cap_pays_the_cap(session: AsyncSession) -> None:
    b = await _run(session, {"variable_rate": {**CAP, "index_pct": 7.0}})
    assert b["source"]["interest_rate_pct"] == 5.5
    result = b["source"]["variable_rate_result"]
    assert result["at_the_cap"] is True and result["pay_rate_pct"] == 5.5 == result["max_rate_pct"]
    assert result["extra_interest_at_cap"] == "0"


async def test_switching_it_off_keeps_the_rate_and_drops_the_rest(session: AsyncSession) -> None:
    b = await _run(session, {"variable_rate": {**CAP, "cap_escrow_pct": 125}})
    deal_id, loan_id, project_id = b["ids"]
    assert CAP_LINE in b["uses"]

    loan = await session.get(CapitalModule, loan_id)
    loan.source = {k: v for k, v in loan.source.items() if k != "variable_rate"}
    await session.commit()
    after = await _compute(session, deal_id, loan_id, project_id)
    assert "variable_rate_result" not in after["source"] and CAP_LINE not in after["uses"]
    # The rate stays where the index left it until someone types another.
    assert after["source"]["interest_rate_pct"] == 4.5
    assert not (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == deal_id,
        CashFlowLineItem.label == f"Senior — {ESCROW_FEE_LABEL}",
    ))).scalars().all()
