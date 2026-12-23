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


async def _seed(session: AsyncSession, source_extra: dict, *, rate: float = 6.0, legacy: bool = False):
    """One coverage-sized loan paying down over 30 years, stored at ``rate``.
    ``legacy`` = the older carry block with no typed schedule."""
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
        carry=({"carry_type": "pi", "io_rate_pct": rate, "amort_term_years": 30} if legacy else
               {"schedule": [{"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
                              "rate_pct": rate, "amort_term_years": 30}]}),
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


async def _run(session: AsyncSession, source_extra: dict, *, rate: float = 6.0, legacy: bool = False) -> dict:
    ids = await _seed(session, source_extra, rate=rate, legacy=legacy)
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


async def _rows(session: AsyncSession, deal_id):
    from app.models.cashflow import CashFlow

    return list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == deal_id).order_by(CashFlow.period))).scalars())


async def test_an_index_that_moves_changes_the_interest_and_nothing_else(session: AsyncSession) -> None:
    """Year 1 at 4% + 0.5%; year 2 at 5% + 0.5%; year 3 on the index is 9%
    but the cap holds it at 5% + 0.5%. The loan is the same size and pays
    down the same way; from month 13 it pays one more point of interest."""
    from app.engines.loan_schedule import PaymentTerms, build_loan_schedule

    flat = await _run(session, {"variable_rate": CAP})
    b = await _run(session, {"variable_rate": {**CAP, "index_later_years": [5.0, 9.0]}})
    assert b["amount"] == flat["amount"]                      # sized on the first year's rate
    assert b["source"]["interest_rate_pct"] == 4.5
    result = b["source"]["variable_rate_result"]
    assert result["rates_by_year"] == [4.5, 5.5, 5.5]
    assert result["highest_rate_pct"] == 5.5 and result["highest_year"] == 2
    assert "rates_by_year" not in flat["source"]["variable_rate_result"]

    base, moved = await _rows(session, flat["ids"][0]), await _rows(session, b["ids"][0])
    assert len(base) == len(moved)
    paying = [i for i, r in enumerate(base) if D(str(r.debt_service)) > 0]
    first = paying[0]
    # The loan as planned on 4.5% over 30 years: its balance at the start of each month.
    plan = build_loan_schedule(
        principal=b["amount"], n_months=len(base), base_rate_pct=4.5, base_amort_years=30,
        phases=[{"start_loan_month": 0, "end_loan_month": None, "carry_type": "pi",
                 "rate_pct": 4.5, "amort_term_years": 30}], terms=PaymentTerms())
    checked = 0
    for i in paying:
        loan_month = i - first
        if loan_month >= 348:      # this deal is held as long as the loan pays down: stop before its last year
            break
        extra = D(str(moved[i].debt_service)) - D(str(base[i].debt_service))
        if loan_month < 12:
            assert abs(extra) < D("0.02"), (loan_month, extra)
        else:
            opening = plan.rows[loan_month - 1].balance_end
            assert abs(extra - opening * D("0.01") / 12) < D("0.05"), (loan_month, extra)
            checked += 1
    assert checked >= 300


async def test_what_the_cap_escrow_still_holds_comes_back_at_payoff(session: AsyncSession) -> None:
    from app.models.cashflow import PeriodType

    b = await _run(session, {"variable_rate": {**CAP, "cap_escrow_pct": 125}})
    deal_id, amount = b["ids"][0], b["amount"]
    rows = await _rows(session, deal_id)
    sale = next(r for r in rows if r.period_type == PeriodType.exit)
    items = list((await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == deal_id))).scalars())
    paid_in = sum(D(str(i.net_amount)) for i in items
                  if i.label == f"Senior — {ESCROW_FEE_LABEL}" and i.period <= sale.period)
    back = [i for i in items if i.label == "Senior — Rate cap escrow handed back"]
    assert len(back) == 1 and back[0].period == sale.period
    # One cap bought each time five years ran out before the sale; one bought
    # for less than five years costs its share of a full cap (FOLLOWUPS 324).
    first = min(i.period for i in items if i.label == f"Senior — {ESCROW_FEE_LABEL}")
    # The first set-aside is a month after closing (FOLLOWUPS 324 ruling 1);
    # the loan runs months 1 to the sale month.
    caps_bought = (sale.period - 1) // 60
    assert first == 1 and back[0].adjustments["caps_bought"] == caps_bought
    cap_cost = amount * D("0.015")
    months = sum(min(60, sale.period - 60 * k) for k in range(1, caps_bought + 1))
    caps_cost = cap_cost * months / 60
    assert abs(D(back[0].adjustments["caps_cost"]) - caps_cost) < 1
    assert abs(D(str(back[0].net_amount)) - (paid_in - caps_cost)) < 1
    assert D(str(back[0].net_amount)) > 0

    # Set aside only half of each cap's cost: the escrow is spent, nothing comes back.
    spent = await _run(session, {"variable_rate": {**CAP, "cap_escrow_pct": 50}})
    none = (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.scenario_id == spent["ids"][0],
        CashFlowLineItem.label == "Senior — Rate cap escrow handed back"))).scalars().all()
    assert caps_bought >= 1 and not none


async def test_a_loan_with_no_typed_schedule_follows_a_moving_index_too(session: AsyncSession) -> None:
    """The older carry block (no schedule): the same loan, the same first
    year, one more point of interest from month 13."""
    from app.engines.loan_schedule import PaymentTerms, build_loan_schedule

    flat = await _run(session, {"variable_rate": CAP}, legacy=True)
    b = await _run(session, {"variable_rate": {**CAP, "index_later_years": [5.0]}}, legacy=True)
    assert b["amount"] == flat["amount"] and b["carry"]["io_rate_pct"] == 4.5
    base, moved = await _rows(session, flat["ids"][0]), await _rows(session, b["ids"][0])
    paying = [i for i, r in enumerate(base) if D(str(r.debt_service)) > 0]
    plan = build_loan_schedule(
        principal=b["amount"], n_months=len(base), base_rate_pct=4.5, base_amort_years=30,
        phases=[{"start_loan_month": 0, "end_loan_month": None, "carry_type": "pi",
                 "rate_pct": 4.5, "amort_term_years": 30}], terms=PaymentTerms())
    checked = 0
    for i in paying:
        loan_month = i - paying[0]
        if loan_month >= 120:
            break
        extra = D(str(moved[i].debt_service)) - D(str(base[i].debt_service))
        want = D("0") if loan_month < 12 else plan.rows[loan_month - 1].balance_end * D("0.01") / 12
        assert abs(extra - want) < D("0.05"), (loan_month, extra, want)
        checked += 1
    assert checked == 120
