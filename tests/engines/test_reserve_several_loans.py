"""A tax-exempt bond reserve over several engine-sized loans balances
Sources and Uses (FOLLOWUPS 250 leftover 5), and so does the default
"months of payment" reserve (FOLLOWUPS 324 ruling 7, Steph 12-22: for every
reserve rule).

The "tax-exempt bond limit" reserve covers the whole issue: the least of
10% of all the loans, their largest year's debt service, and 125% of their
average year's debt service. With several loans sized by the app, Sources
and Uses must still agree within a dollar.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

D = Decimal


def _bond(dm_id, label, stack, *, rate, io_months, amort, ltv=None, payments=None,
          fixed=None):
    src = {"amount": str(fixed or 1000000), "interest_rate_pct": rate, "amort_term_years": amort,
           "hold_term_years": 35, "auto_size": fixed is None, "binding_constraint": "gap_fill",
           "tax_status": "tax_exempt"}
    if ltv is not None:
        src["ltv_pct"] = ltv
    carry: dict = {"schedule": [
        {"label": "IO", "carry_type": "io_only",
         "duration": {"type": "months", "months": io_months}, "rate_pct": rate},
        {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
         "rate_pct": rate, "amort_term_years": amort}]}
    if payments:
        carry["payments"] = payments
    return CapitalModule(
        scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value,
        stack_position=stack, source=src, carry=carry,
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


async def _seed(session: AsyncSession, rule: str, loans: list[dict],
                senior_extra: dict | None = None):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Reserve over several loans")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.operation_reserve_sizing = rule
    mods = [_bond(dm.id, **kw) for kw in loans]
    if senior_extra:
        mods[0].source = {**mods[0].source, **senior_extra}
    session.add_all(mods)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("4000000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    for m in mods:
        session.add(CapitalModuleProject(
            capital_module_id=m.id, project_id=project.id,
            amount=D(m.source["amount"]), auto_size=bool(m.source["auto_size"])))
    await session.flush()
    dm_id, project_id = dm.id, project.id
    await compute_cash_flows(dm_id, session)
    await session.commit()
    session.expire_all()
    return dm_id, project_id


async def _sources_and_uses(session, dm_id, project_id):
    uses = (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id))).scalars().all()
    uses_total = sum((D(str(u.amount)) for u in uses if (u.phase or "") != "exit"), D("0"))
    srcs = (await session.execute(
        select(CapitalModuleProject).where(CapitalModuleProject.project_id == project_id)
    )).scalars().all()
    reserve = next((D(str(u.amount)) for u in uses if u.label == "Operating Reserve"), D("0"))
    mods = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id))).scalars().all()
    return uses_total, sum((D(str(s.amount)) for s in srcs), D("0")), reserve, mods


_BOND_PAY = {"interest_every_months": 6, "principal_every_months": 12}

# Senior capped by loan-to-value, junior fills the gap; the two have
# different shapes, so on its own the senior's reserve would be its largest
# year and the junior's 10% of the loan.
_TWO = [
    dict(label="Series A", stack=1, rate=4.0, io_months=24, amort=35, ltv=40, payments=_BOND_PAY),
    dict(label="Series B", stack=2, rate=9.0, io_months=60, amort=15, payments=_BOND_PAY),
]


@pytest.mark.parametrize("rule", ["tax_exempt_lesser_of", "max_annual_ds", "months"])
async def test_reserve_over_two_auto_loans_balances(session: AsyncSession, rule) -> None:
    dm_id, project_id = await _seed(session, rule, _TWO)
    uses_total, src_total, reserve, mods = await _sources_and_uses(session, dm_id, project_id)
    amounts = {m.label: D(str(m.source["amount"])) for m in mods}
    assert all(v > 0 for v in amounts.values()), amounts
    assert reserve > 0
    assert abs(uses_total - src_total) <= D("1"), (rule, uses_total, src_total, reserve, amounts)

    # A second compute moves nothing.
    await compute_cash_flows(dm_id, session)
    await session.commit()
    session.expire_all()
    uses2, src2, reserve2, _ = await _sources_and_uses(session, dm_id, project_id)
    assert abs(uses2 - src2) <= D("1"), (uses2, src2)



async def test_fixed_series_beside_a_sized_one_takes_the_issue_wide_least(
    session: AsyncSession,
) -> None:
    """The small residue the 250 file noted: a fixed-amount series beside
    an engine-sized one. On its own the fixed series' least term is its
    largest year, the sized one's is 10% of the loan; the issue's least term
    is 10% of both together. The sizer used to fund the sum of each loan's
    own least, the write-back booked the issue's -- now both use the issue's."""
    loans = [
        dict(label="Series A", stack=1, rate=4.0, io_months=24, amort=35,
             payments=_BOND_PAY, fixed=1500000),
        dict(label="Series B", stack=2, rate=9.0, io_months=60, amort=15, payments=_BOND_PAY),
    ]
    dm_id, project_id = await _seed(session, "tax_exempt_lesser_of", loans)
    uses_total, src_total, reserve, mods = await _sources_and_uses(session, dm_id, project_id)
    amounts = {m.label: D(str(m.source["amount"])) for m in mods}
    assert amounts["Series A"] == D("1500000") and amounts["Series B"] > 0
    assert abs(reserve - (amounts["Series A"] + amounts["Series B"]) * D("0.10")) < D("1")
    assert abs(uses_total - src_total) <= D("1"), (uses_total, src_total, reserve, amounts)


async def test_months_reserve_with_the_first_loan_held_back_and_its_fees(
    session: AsyncSession,
) -> None:
    """FOLLOWUPS 324 ruling 7: the senior held back by its loan-to-value
    limit could not fund its part of the "months of payment" reserve (its
    payment and yearly fee, ruling 5) or its own finance costs; the junior
    sized after it funds them, so Sources equal Uses within a dollar."""
    loans = [dict(_TWO[0]), dict(_TWO[1])]
    dm_id, project_id = await _seed(session, "months", loans, senior_extra={
        "finance_cost_pct": 2.0,
        "annual_fees": [{"label": "Servicing", "rate_pct": 0.5, "basis": "outstanding",
                         "counts_in_coverage": True}]})
    uses_total, src_total, reserve, mods = await _sources_and_uses(session, dm_id, project_id)
    amounts = {m.label: D(str(m.source["amount"])) for m in mods}
    assert all(v > 0 for v in amounts.values()), amounts
    assert amounts["Series A"] <= D("4000000") * D("0.40") + 1
    assert reserve > 0
    assert abs(uses_total - src_total) <= D("1"), (uses_total, src_total, reserve, amounts)

