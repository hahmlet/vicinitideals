"""A pre-sized loan's finance costs must count once on every compute (FOLLOWUPS 251).

Guard: on the 2nd+ compute the gap-fill's ``total_uses`` already holds the
fixed loan's auto "Total Finance Costs" row from the previous pass, and the
finance-cost block adds ``P × pct`` for that loan from its known principal.
The block subtracts the prior auto row first (auto AND fixed loans), so the
cost counts once. If that subtraction is ever narrowed to auto-sized loans
only, the auto loan grows by the fixed loan's finance cost on every recompute
and Sources run ahead of Uses — this test catches it.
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


async def _totals(session: AsyncSession, project_id) -> tuple[Decimal, Decimal]:
    uses = (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id)
    )).scalars().all()
    uses_total = sum((D(str(u.amount)) for u in uses if (u.phase or "") != "exit"), D("0"))
    srcs = (await session.execute(
        select(CapitalModuleProject).where(CapitalModuleProject.project_id == project_id)
    )).scalars().all()
    return uses_total, sum((D(str(s.amount)) for s in srcs), D("0"))


async def test_fixed_debt_finance_cost_not_double_counted_on_recompute(
    session: AsyncSession,
) -> None:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Fixed FC recompute")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]

    perm = CapitalModule(
        scenario_id=deal_model.id, label="Senior Perm", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "1500000", "interest_rate_pct": 6.0, "amort_term_years": 30,
                "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill"},
        carry={"phases": [{"name": "construction", "carry_type": "pi"},
                          {"name": "operation", "carry_type": "pi"}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    seller_note = CapitalModule(
        scenario_id=deal_model.id, label="Seller Note", vehicle_type=VehicleType.debt.value,
        stack_position=2,
        source={"amount": "500000", "interest_rate_pct": 5.0, "amort_term_years": 30,
                "hold_term_years": 30},
        carry={"phases": [{"name": "construction", "carry_type": "pi"},
                          {"name": "operation", "carry_type": "pi"}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add_all([perm, seller_note])
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("2000000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add_all([
        CapitalModuleProject(capital_module_id=perm.id, project_id=project.id,
                             amount=D("1500000")),
        CapitalModuleProject(capital_module_id=seller_note.id, project_id=project.id,
                             amount=D("500000"), auto_size=False),
    ])
    await session.flush()
    deal_id, project_id, perm_id = deal_model.id, project.id, perm.id

    amounts: list[Decimal] = []
    for _ in range(3):
        await compute_cash_flows(deal_id, session)
        await session.commit()
        session.expire_all()
        amounts.append(D(str((await session.get(CapitalModule, perm_id)).source["amount"])))
        uses_total, src_total = await _totals(session, project_id)
        assert abs(uses_total - src_total) <= D("2"), (
            f"Sources {src_total} vs Uses {uses_total} after compute {len(amounts)}"
        )

    # The perm must not grow between passes (it grew by 2% × $500k = $10k+).
    assert amounts[0] == amounts[1] == amounts[2], amounts
