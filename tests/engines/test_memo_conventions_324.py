"""Seven conventions Steph ruled on 12-22 after the second round of real
offering memoranda (FOLLOWUPS 324, "Steph's answers").

1. The first loan payment falls one month after closing, not in the closing
   month (which earns no rent): the operating reserve held at closing is
   then its whole target.
2. The sale happens at the end of the hold's last month: a ten-year hold is
   120 operating months, the last of them the sale month, and ten years.
3. Total project cost leaves out what the sale costs.
4. Month 1 equals the offering memorandum: growth starts after month 1.
5. The "months of payment" operating reserve covers everything paid to the
   lenders each month: every loan's payment today and its yearly fees.
6. A deal charged its property tax raises no tax escrow
   (tests/engines/test_tax_escrow.py).
7. Two engine-sized loans where a lender limit holds the first back:
   Sources equal Uses under the default "months" reserve rule too
   (tests/engines/test_reserve_several_loans.py).
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import DEBT_SERVICE_LINE_LABEL, compute_cash_flows
from app.engines.cashflow_compile import _growth_months
from app.engines.waterfall import compute_waterfall
from app.engines.yearly_cash import year_count, year_index
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs, PeriodType
from app.models.deal import ProjectType, UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal
SENIOR_RATE, SENIOR_FEE_PCT = D("4.5"), D("0.75")
TAXABLE, TAXABLE_RATE = D("150000"), D("6.5")
PRICE = D("2000000")
RENT = D("3000")


def _senior(dm_id) -> CapitalModule:
    """An engine-sized senior loan, interest only for seven years, with a
    yearly fee on its balance (the agency bond template's shape)."""
    return CapitalModule(
        scenario_id=dm_id, label="Senior", vehicle_type=VehicleType.debt.value, stack_position=1,
        source={"auto_size": True, "binding_constraint": "gap_fill", "hold_term_years": 10,
                "interest_rate_pct": float(SENIOR_RATE), "amort_term_years": 30,
                "finance_cost_pct": 0, "reserve_returned_at_payoff": True,
                "annual_fees": [{"label": "Servicing", "rate_pct": float(SENIOR_FEE_PCT),
                                 "basis": "outstanding", "counts_in_coverage": True}]},
        carry={"schedule": [
            {"label": "Interest only", "carry_type": "io_only",
             "duration": {"type": "months", "months": 84}, "rate_pct": float(SENIOR_RATE)},
            {"label": "Paying down", "carry_type": "pi", "duration": {"type": "remainder"},
             "rate_pct": float(SENIOR_RATE), "amort_term_years": 30}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


def _taxable(dm_id) -> CapitalModule:
    """A small fixed-amount taxable loan paying down monthly."""
    return CapitalModule(
        scenario_id=dm_id, label="Taxable", vehicle_type=VehicleType.debt.value, stack_position=2,
        source={"amount": str(TAXABLE), "auto_size": False, "hold_term_years": 10,
                "interest_rate_pct": float(TAXABLE_RATE), "amort_term_years": 30,
                "finance_cost_pct": 0},
        carry={"schedule": [{"label": "Paying down", "carry_type": "pi",
                             "duration": {"type": "remainder"},
                             "rate_pct": float(TAXABLE_RATE), "amort_term_years": 30}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale", "vehicle": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


async def _deal(session: AsyncSession) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Memo conventions 324")
    dm, inputs, income, _opex = await seed_deal_model_with_financials(session, opp, user)
    income.amount_per_unit_monthly = RENT   # enough rent that no month runs short
    project = (await session.execute(
        select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    dm.project_type = ProjectType.acquisition
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = "gap_fill"
    inputs.operation_reserve_months = 6
    inputs.selling_costs_pct = D("2")
    # The old flat scalars are charged in every month, the closing month
    # too; a deal built from an OM has its costs as lines that run with
    # operations, so these are left out here.
    inputs.property_tax_annual = D("0")
    inputs.insurance_annual = D("0")
    modules = [_senior(dm.id), _taxable(dm.id)]
    session.add_all(modules)
    session.add(UseLine(project_id=project.id, label="Purchase", amount=PRICE,
                        phase="acquisition", cost_category="acquisition"))
    await session.flush()
    for m in modules:
        session.add(CapitalModuleProject(
            capital_module_id=m.id, project_id=project.id,
            amount=D(str(m.source.get("amount") or 0)), auto_size=bool(m.source.get("auto_size"))))
    await session.flush()
    dm_id, project_id = dm.id, project.id
    for _ in range(2):
        await compute_cash_flows(dm_id, session)
        await session.commit()
    await compute_waterfall(dm_id, session)
    await session.commit()
    session.expire_all()
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period))).scalars().all()
    items = (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == dm_id))).scalars().all()
    uses = (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id))).scalars().all()
    loans = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id))).scalars().all()
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == dm_id))).scalars().first()
    srcs = (await session.execute(
        select(CapitalModuleProject).where(CapitalModuleProject.project_id == project_id))).scalars().all()
    return {"rows": rows, "items": items, "uses": {u.label: D(str(u.amount)) for u in uses},
            "loans": {m.label: m for m in loans}, "out": out,
            "sources": sum((D(str(s.amount)) for s in srcs), D("0"))}


def _series(items, label: str) -> dict[int, Decimal]:
    out: dict[int, Decimal] = {}
    for i in items:
        if i.label == label:
            out[i.period] = out.get(i.period, D("0")) + D(str(i.net_amount))
    return out


def _taxable_payment() -> Decimal:
    i = TAXABLE_RATE / 100 / 12
    return TAXABLE * i / (1 - (1 + i) ** -360)


@pytest.mark.unit
def test_growth_starts_after_month_one_and_years_hold_twelve_months() -> None:
    assert [_growth_months(p) for p in (0, 1, 2, 13)] == [0, 0, 1, 12]
    # The closing month joins year 1; month 120, the sale month, ends year 10.
    assert [year_index(p) for p in (0, 1, 12, 13, 120)] == [0, 0, 0, 1, 9]
    assert year_count(120) == 10


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_seven_conventions_on_one_deal(session: AsyncSession) -> None:
    deal = await _deal(session)
    rows, items = deal["rows"], deal["items"]
    by_period = {r.period: r for r in rows}
    senior = D(str(deal["loans"]["Senior"].source["amount"]))
    assert senior > 0

    # 1. Nothing is paid to a lender in the closing month; the first payment
    #    (interest, the yearly fee, the taxable loan's level payment) a month on.
    assert D(str(by_period[0].debt_service)) == 0
    assert not [i for i in items if i.period == 0 and i.category == "debt_service" and i.net_amount]
    month_one = senior * SENIOR_RATE / 1200 + senior * SENIOR_FEE_PCT / 1200 + _taxable_payment()
    assert abs(D(str(by_period[1].debt_service)) - month_one) < D("0.05")
    # Interest only for 84 payments, months 1 to 84; paying down from month 85.
    senior_ds = _series(items, DEBT_SERVICE_LINE_LABEL)
    assert abs(senior_ds[84] - senior_ds[1]) < D("0.01") and senior_ds[85] > senior_ds[84] + 1

    # 5. The reserve is six months of everything paid to the lenders, and
    #    with no payment at closing the whole of it is held.
    reserve = deal["uses"]["Operating Reserve"]
    assert abs(reserve - 6 * month_one) < D("1"), (reserve, 6 * month_one)
    held = _series(items, "Operating Reserve \u2014 deposit held")
    assert abs(held[0] - reserve) < D("0.01")

    # 2. Ten years: the closing month and 120 operating months, the last of
    #    them the sale month, which earns rent, pays its loans and sells.
    assert [r.period for r in rows] == list(range(121))
    assert [r.period for r in rows if r.period_type == PeriodType.exit] == [120]
    assert D(str(by_period[120].gross_revenue)) > 0 and D(str(by_period[120].debt_service)) > 0
    assert set(_series(items, "Sale Proceeds")) == {120}
    assert deal["out"].total_timeline_months == 121
    assert deal["out"].yearly_cash["years"] == 10

    # 3. Total project cost leaves out the selling costs.
    selling = _series(items, "Selling Costs")[120]
    assert selling > 0
    cost = sum((D(str(i.net_amount)) for i in items
                if i.category == "capital_event" and (i.adjustments or {}).get("direction") == "outflow"
                and (i.adjustments or {}).get("phase") != "exit"
                and "deposit held" not in i.label), D("0"))
    assert abs(D(str(deal["out"].total_project_cost)) - cost) < D("0.01")
    assert abs(D(str(deal["out"].total_project_cost)) - PRICE) < D("0.01")

    # 4. Month 1 is the OM's rent (8 homes at $3,000); month 13 a year of 3% on.
    assert D(str(by_period[1].gross_revenue)) == 8 * RENT
    assert abs(D(str(by_period[13].gross_revenue)) - 8 * RENT * D("1.03")) < D("0.01")

    # Sources equal Uses.
    uses_total = sum(deal["uses"].values(), D("0"))
    assert abs(uses_total - deal["sources"]) <= D("1"), (uses_total, deal["sources"])
