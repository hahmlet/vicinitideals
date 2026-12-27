"""A source sized as a share of total cost, on a deal with several properties
(FOLLOWUPS 404).

Each property (Project) stores its own OperationalOutputs row. The waterfall
sized a ``pct_of_total_cost`` source off the scenario's one-row
``operational_outputs`` link, which on a deal with several properties is
whichever property's row loads first. It now takes the properties' costs
added up (as ``underwriting_rollup.rollup_summary`` totals them), or, until
every row has a cost, what every property's cash flow rows run short.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.engines.waterfall as waterfall
from app.models.capital import CapitalModule, VehicleType
from app.models.cashflow import CashFlow, OperationalOutputs, PeriodType
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal

# (period, period type, net cash flow) for each property's rows.
_FIRST_ROWS = [(0, PeriodType.acquisition, "-900000"), (1, PeriodType.stabilized, "50000"),
               (2, PeriodType.exit, "1200000")]
_SECOND_ROWS = [(0, PeriodType.acquisition, "-2500000"), (1, PeriodType.stabilized, "-100000"),
                (2, PeriodType.exit, "3500000")]


async def _seed_two_properties(
    session: AsyncSession, costs: tuple[Decimal | None, Decimal | None], pct: float,
) -> uuid.UUID:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Pct of cost two properties")
    dm, _inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    first = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    second = Project(id=uuid.uuid4(), scenario_id=dm.id, opportunity_id=opp.id,
                     name="Second Property")
    session.add(second)
    await session.flush()
    for project, cost, rows in ((first, costs[0], _FIRST_ROWS), (second, costs[1], _SECOND_ROWS)):
        session.add(OperationalOutputs(scenario_id=dm.id, project_id=project.id,
                                       total_project_cost=cost))
        for period, period_type, ncf in rows:
            session.add(CashFlow(scenario_id=dm.id, project_id=project.id, period=period,
                                 period_type=period_type.value, net_cash_flow=D(ncf)))
    session.add(CapitalModule(
        scenario_id=dm.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"pct_of_total_cost": pct, "interest_rate_pct": 6.0},
        carry={"carry_type": "io_only", "payment_frequency": "monthly", "capitalized": False},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    ))
    await session.flush()
    dm_id = dm.id
    await session.commit()
    return dm_id


async def _senior_commitment(session: AsyncSession, dm_id: uuid.UUID, monkeypatch) -> Decimal:
    seen: dict = {}
    real = waterfall._build_module_states

    def _capture(capital_modules, total_project_cost):
        states = real(capital_modules, total_project_cost)
        seen.update({st.module.label: st.commitment for st in states})
        return states

    monkeypatch.setattr(waterfall, "_build_module_states", _capture)
    await waterfall.compute_waterfall(dm_id, session)
    await session.commit()
    return seen["Senior"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_share_of_total_cost_is_a_share_of_every_propertys_cost(
    session: AsyncSession, monkeypatch,
) -> None:
    dm_id = await _seed_two_properties(session, (D("1000000"), D("3000000")), pct=60)
    commitment = await _senior_commitment(session, dm_id, monkeypatch)
    # 60% of $1,000,000 + $3,000,000, not 60% of either property's own.
    assert commitment == D("2400000.000000")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_until_every_property_has_a_cost_it_is_every_propertys_shortfall(
    session: AsyncSession, monkeypatch,
) -> None:
    dm_id = await _seed_two_properties(session, (D("1000000"), None), pct=50)
    commitment = await _senior_commitment(session, dm_id, monkeypatch)
    # The months both properties run short: 900,000 + 2,500,000 + 100,000.
    assert commitment == D("1750000.000000")


@pytest.mark.unit
def test_one_property_takes_its_own_cost_as_always() -> None:
    row = OperationalOutputs(total_project_cost=D("1234567.890000"))
    cash_flows = [CashFlow(period=0, net_cash_flow=D("-5"))]
    assert waterfall._resolve_total_project_cost([row], cash_flows) == D("1234567.890000")
    assert waterfall._resolve_total_project_cost([], cash_flows) == D("5.000000")
    empty = OperationalOutputs(total_project_cost=None)
    assert waterfall._resolve_total_project_cost([empty], cash_flows) == D("5.000000")
