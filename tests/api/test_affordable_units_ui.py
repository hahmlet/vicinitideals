"""Affordable units (FOLLOWUPS 273): the Property-tab form saves the
project's inputs and recomputes; the org settings page edits the bar and
the rule tables, which the engine then reads."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cashflow import OperationalOutputs
from app.models.deal import OperatingExpenseLine, OperationalInputs
from app.models.project import Project
from app.settings.affordable import load_affordable_config
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org, set_client_auth

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]


async def _seed(session: AsyncSession):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Affordable UI")
    dm, inputs, stream, _ = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    project.unit_mix = [{"id": "u1", "label": "1BR Units", "beds": 1, "avg_sqft": 650,
                         "unit_count": 8, "market_rent_per_unit": 1450}]
    stream.amount_per_unit_monthly = Decimal("1600")
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Real Estate Taxes", annual_amount=Decimal("60000"),
        escalation_rate_pct_annual=Decimal("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
    await session.commit()
    return org, user, dm, project


async def test_property_form_saves_and_recomputes(client: AsyncClient, session: AsyncSession) -> None:
    org, user, dm, project = await _seed(session)
    set_client_auth(client, user.id)
    resp = await client.post(f"/ui/models/{dm.id}/affordable", data={
        "project_id": str(project.id), "npl_enabled": "1", "utilities_set": "1",
        "npl_tenant_utilities": ["electric_service", "lights_refrig"],
        "npl_required_fees_monthly": "$25", "npl_water_annual": "12,000",
        "npl_sewer_annual": "30000", "npl_ua_override_1": "",
    })
    assert resp.status_code == 200, resp.text[:500]
    inputs = (await session.execute(select(OperationalInputs).where(
        OperationalInputs.project_id == project.id))).scalar_one()
    await session.refresh(inputs)
    assert inputs.npl_enabled is True
    assert inputs.npl_tenant_utilities == ["electric_service", "lights_refrig"]
    assert inputs.npl_required_fees_monthly == Decimal("25")
    assert inputs.npl_water_annual == Decimal("12000") and inputs.npl_sewer_annual == Decimal("30000")
    out = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm.id))).scalar_one()
    assert out.affordable_analysis["applied"] is True
    assert out.affordable_analysis["exempt_units"] == 8
    assert 'data-testid="affordable-panel"' in resp.text
    assert "Applied to this deal" in resp.text


async def test_org_rule_tables_reach_the_engine(client: AsyncClient, session: AsyncSession) -> None:
    org, user, dm, project = await _seed(session)
    user.is_org_admin = True
    user.is_admin = True
    await session.commit()
    set_client_auth(client, user.id)
    page = await client.get("/settings/organization")
    assert page.status_code == 200
    assert 'data-testid="affordable-settings"' in page.text
    # Eugene's program shows beside Portland's, under its own sources,
    # with no Portland-only RAMP block.
    html = page.text
    assert 'data-rule="eugene_lirhpte"' in html and 'data-rule="portland_nplte"' in html
    eugene_block = html.split('data-rule="eugene_lirhpte"', 1)[1].split('class="aff-rule', 1)[0]
    assert "Homes for Good" in eugene_block and "RAMP" not in eugene_block
    sets, bar = await load_affordable_config(session, org.id)
    assert bar == Decimal("25") and sets["portland_nplte"]["rent_limits"]["1"] == 1444
    sets["portland_nplte"]["rent_limits"]["1"] = 1500
    resp = await client.put("/api/settings/org", json={"values": {
        "affordable_rule_sets": json.dumps(sets), "affordable_min_gain_per_unit_monthly": "40"}})
    assert resp.status_code == 200, resp.text
    sets2, bar2 = await load_affordable_config(session, org.id)
    assert bar2 == Decimal("40") and sets2["portland_nplte"]["rent_limits"]["1"] == 1500
    # Back to the built-in tables.
    await client.put("/api/settings/org", json={"values": {"affordable_rule_sets": ""}})
    sets3, _ = await load_affordable_config(session, org.id)
    assert sets3["portland_nplte"]["rent_limits"]["1"] == 1444


async def test_other_org_cannot_save(client: AsyncClient, session: AsyncSession, monkeypatch) -> None:
    from app.config import settings
    monkeypatch.setattr(settings, "org_isolation_enabled", True)
    org, user, dm, project = await _seed(session)
    _org2, user2 = await seed_org(session)
    set_client_auth(client, user2.id)
    resp = await client.post(f"/ui/models/{dm.id}/affordable", data={
        "project_id": str(project.id), "npl_enabled": "1"})
    assert resp.status_code == 404
    inputs = (await session.execute(select(OperationalInputs).where(
        OperationalInputs.project_id == project.id))).scalar_one()
    await session.refresh(inputs)
    assert inputs.npl_enabled is False
