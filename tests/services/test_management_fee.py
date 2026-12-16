"""Property management: the deal's own fee, else the standard percent as a line.

Steph 12-16 (FOLLOWUPS 280).
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.engines.cashflow import compute_cash_flows
from app.models.cashflow import CashFlow, CashFlowLineItem
from app.models.deal import Deal, OperatingExpenseLine, OperationalInputs, ProjectType
from app.models.project import Project
from app.models.settings import OrgSetting
from app.services.management_fee import settle, use_own_fee
from app.services.scenario_factory import create_scenario
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

pytestmark = pytest.mark.asyncio


async def _lines(session, project_id):
    return [(e.label, e.per_type, e.per_value, e.annual_amount) for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project_id)
        .order_by(OperatingExpenseLine.label))).scalars()]


async def _seeded(session):
    """8 units at $1,450, 95% occupied; its line is Property Management $8,640."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    scen, inputs, _stream, opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == scen.id))).scalar_one()
    return scen, project, inputs, opex


@pytest.mark.parametrize("setting, pct", [(None, 5), ("4.0", 4), ("0", None)])
async def test_a_new_deal_starts_with_the_standard_fee_as_a_line(session, setting, pct):
    org, user = await seed_org(session)
    if setting:
        session.add(OrgSetting(org_id=org.id, field_key="management_fee_pct", value=setting))
    deal = Deal(id=uuid.uuid4(), org_id=org.id, name="New", created_by_user_id=user.id)
    session.add(deal)
    await session.flush()
    _scen, project, inputs = await create_scenario(
        session=session, deal_id=deal.id, deal_type=ProjectType.value_add, user_id=user.id, org_id=org.id)
    want = [("Property Management", "pct_egi", Decimal(pct), Decimal(0))] if pct else []
    assert await _lines(session, project.id) == want
    assert not inputs.mgmt_fee_pct  # never also charged out of sight


async def test_a_real_fee_stays_and_the_hidden_percent_goes(session):
    _scen, project, inputs, _opex = await _seeded(session)
    assert inputs.mgmt_fee_pct == 8
    await settle(session, project.id, "4.0")
    assert [line[:2] for line in await _lines(session, project.id)] == [("Property Management", None)]
    assert inputs.mgmt_fee_pct == 0


async def test_a_zero_placeholder_is_not_a_fee(session):
    _scen, project, _inputs, opex = await _seeded(session)
    opex.annual_amount = Decimal(0)
    await settle(session, project.id, "4.0")
    # 8 x $1,450 x 12 x 95% x 4%, without waiting for a recalculation.
    assert await _lines(session, project.id) == [
        ("Property Management", "pct_egi", Decimal(4), Decimal("5289.6"))]
    await settle(session, project.id, "4.0")  # again: still one
    assert len(await _lines(session, project.id)) == 1


async def test_typing_a_fee_replaces_the_standard_line(session):
    _scen, project, _inputs, opex = await _seeded(session)
    await session.delete(opex)
    await settle(session, project.id, "4.0")
    session.add(OperatingExpenseLine(project_id=project.id, label="Management Fee", annual_amount=Decimal(9000),
                                     active_in_phases=["lease_up", "stabilized"]))
    await use_own_fee(session, project.id)
    assert [line[0] for line in await _lines(session, project.id)] == ["Management Fee"]


async def test_the_line_is_its_percent_of_each_months_income(session):
    scen, project, _inputs, opex = await _seeded(session)
    await session.delete(opex)
    await settle(session, project.id, "4.0")
    await session.commit()
    sid, pid = scen.id, project.id
    await compute_cash_flows(sid, session)
    await session.commit()

    months = {c.period: c for c in (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == sid))).scalars()}
    items = (await session.execute(select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == sid))).scalars().all()
    assert not [i for i in items if i.label == "Management Fee"]
    fees = {i.period: Decimal(str(i.net_amount)) for i in items if i.label == "Property Management"}
    stabilized = [p for p, c in months.items() if str(getattr(c.period_type, "value", c.period_type)) == "stabilized"]
    assert len(stabilized) > 24
    for p in stabilized:
        assert abs(fees[p] - Decimal(str(months[p].effective_gross_income)) * Decimal("0.04")) < Decimal("0.01")
    assert fees[stabilized[-1]] > fees[stabilized[0]] > 0  # grows with the rent
    for p in stabilized:
        spent = sum(Decimal(str(i.net_amount)) for i in items
                    if i.period == p and str(getattr(i.category, "value", i.category)) == "expense")
        assert abs(spent - Decimal(str(months[p].operating_expenses))) < Decimal("0.01")
    assert (await session.execute(select(OperationalInputs.mgmt_fee_pct).where(
        OperationalInputs.project_id == pid))).scalar_one() == 0
