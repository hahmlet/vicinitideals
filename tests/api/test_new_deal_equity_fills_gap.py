"""A deal made through New Deal: the GP Equity fills what the loan leaves.

The New Deal form seeds a GP Equity marked "sized by the app" (the residual
equity) and an LP Equity at $0, each with its property junction row. The
engine reads "sized by the app" off the junction row, so the GP row must say
so too: when it said no, the first Calculate turned the GP's own flag off and
nothing filled what a loan held back by its 70% loan-to-value cap left, so
Sources fell short of Uses (daily CI 2026-12-22, once the E2E rent helper
stopped typing the occupancy onto the end of the rent: $515,859 short).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.capital import CapitalModule, CapitalModuleProject
from app.models.deal import IncomeStream, OperatingExpenseLine, UseLine
from app.models.project import Project
from tests.conftest import seed_org, set_client_auth

D = Decimal
pytestmark = pytest.mark.asyncio


async def _new_deal(client: AsyncClient, session: AsyncSession) -> tuple:
    org, user = await seed_org(session)
    await session.commit()
    set_client_auth(client, user.id)
    resp = await client.post("/ui/deals/create", data={
        "name": "Ten homes", "deal_type": "acquisition", "acquisition_cost": "1000000",
        "org_id": str(org.id)}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    project = (await session.execute(
        select(Project).order_by(Project.created_at.desc()).limit(1))).scalar_one()
    return project.id, project.scenario_id


async def _equity(session: AsyncSession, model_id) -> dict:
    session.expire_all()
    out = {}
    for m in (await session.execute(
            select(CapitalModule).where(CapitalModule.scenario_id == model_id))).scalars():
        j = (await session.execute(select(CapitalModuleProject).where(
            CapitalModuleProject.capital_module_id == m.id))).scalar_one()
        out[m.label] = (m, j)
    return out


async def test_new_deal_gp_equity_junction_is_sized_by_the_app(
    client: AsyncClient, session: AsyncSession,
) -> None:
    _project_id, model_id = await _new_deal(client, session)
    mods = await _equity(session, model_id)
    gp, gp_row = mods["GP Equity"]
    lp, lp_row = mods["LP Equity"]
    assert gp.source.get("auto_size") is True and gp_row.auto_size is True
    assert lp.source.get("auto_size") is False and lp_row.auto_size is False
    assert gp_row.amount == 0 and lp_row.amount == 0


async def test_ltv_capped_loan_leaves_the_rest_to_the_gp_equity(
    client: AsyncClient, session: AsyncSession,
) -> None:
    """New Deal → timeline → Deal Setup (one permanent loan, gap fill, 70%
    loan-to-value) → ten $1,200 homes and $1.865M of cost → Calculate. The
    loan stops at 70% of the value; the GP Equity puts in the rest."""
    project_id, model_id = await _new_deal(client, session)
    resp = await client.post(f"/ui/projects/{project_id}/timeline-wizard", data={
        "anchor_type": "close", "anchor_date": date(2026, 9, 1).isoformat(),
        "anchor_duration_days": "45",
        "milestone_types": ["close", "construction", "operation_stabilized", "divestment"],
        "_wizard": "1"})
    assert resp.status_code == 303, resp.text
    resp = await client.post(f"/ui/projects/{project_id}/approve-timeline", data={"_wizard": "1"})
    assert resp.status_code == 303, resp.text
    client.headers["hx-request"] = "true"
    for data in (
        {"step": "1", "income_mode": "revenue_opex", "debt_sizing_mode": "gap_fill"},
        {"step": "2", "debt_types": ["permanent_debt"]},
        {"step": "3", "permanent_debt_active_from": "close", "permanent_debt_exit_vehicle": "maturity"},
        {"step": "4", "permanent_debt_rate_pct": "6.5", "permanent_debt_amort_years": "30"},
        {"step": "5", "dscr_minimum": "1.25", "permanent_debt_ltv_pct": "70"},
    ):
        resp = await client.post(f"/ui/models/{model_id}/setup/step", data=data)
        assert resp.status_code == 200, (data["step"], resp.text[:300])
    resp = await client.post(f"/ui/models/{model_id}/setup/complete", data={})
    assert resp.status_code == 204, resp.text

    session.add(IncomeStream(
        project_id=project_id, stream_type="residential_rent", label="Residential Rent",
        unit_count=10, amount_per_unit_monthly=D("1200"), stabilized_occupancy_pct=D("95"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["stabilized"]))
    for label, amount in (("Property Management", "14400"), ("Insurance", "6000"),
                          ("Real Estate Taxes", "9600")):
        session.add(OperatingExpenseLine(
            project_id=project_id, label=label, annual_amount=D(amount),
            escalation_rate_pct_annual=D("3"), active_in_phases=["stabilized"]))
    for label, amount, phase in (("Purchase Price", "800000", "acquisition"),
                                 ("Renovation", "50000", "construction"),
                                 ("Closing Costs", "15000", "acquisition")):
        session.add(UseLine(project_id=project_id, label=label, amount=D(amount),
                            phase=phase, cost_category="acquisition"))
    await session.commit()

    resp = await client.post(f"/api/models/{model_id}/compute")
    assert resp.status_code == 200, resp.text

    mods = await _equity(session, model_id)
    loan = mods["Permanent Debt (auto)"][0]
    gp, gp_row = mods["GP Equity"]
    assert loan.source.get("binding_constraint") == "ltv"
    uses = sum(
        (D(str(u.amount or 0)) for u in (await session.execute(
            select(UseLine).where(UseLine.project_id == project_id))).scalars()
         if str(getattr(u.phase, "value", u.phase)) != "exit"),
        D("0"),
    )
    sources = sum((D(str((m.source or {}).get("amount") or 0)) for m, _ in mods.values()), D("0"))
    assert gp.source.get("auto_size") is True
    assert D(str(gp.source["amount"])) > D("500000")
    assert D(str(gp_row.amount)) == D(str(gp.source["amount"]))
    assert abs(sources - uses) <= D("1"), (sources, uses)


async def test_bridge_paid_off_by_the_permanent_loan_is_not_counted_as_a_source(
    client: AsyncClient, session: AsyncSession,
) -> None:
    """A construction loan the permanent loan pays off, and a permanent loan
    held at 70% of value: the GP Equity puts in what the permanent loan does
    not cover. The construction loan is not a source of its own (the Sources
    total leaves it out), so counting it left equity short by its amount
    (E2E phase B ir_12mo: $645,161)."""
    project_id, model_id = await _new_deal(client, session)
    resp = await client.post(f"/ui/projects/{project_id}/timeline-wizard", data={
        "anchor_type": "close", "anchor_date": date(2026, 9, 1).isoformat(),
        "anchor_duration_days": "45",
        "milestone_types": ["close", "construction", "operation_stabilized", "divestment"],
        "duration_construction": "365", "duration_operation_stabilized": "1095",
        "_wizard": "1"})
    assert resp.status_code == 303, resp.text
    resp = await client.post(f"/ui/projects/{project_id}/approve-timeline", data={"_wizard": "1"})
    assert resp.status_code == 303, resp.text
    client.headers["hx-request"] = "true"
    for data in (
        {"step": "1", "income_mode": "revenue_opex", "debt_sizing_mode": "gap_fill"},
        {"step": "2", "debt_types": ["construction_loan", "permanent_debt"]},
        {"step": "3", "construction_loan_active_from": "construction",
         "construction_loan_exit_vehicle": "permanent_debt",
         "permanent_debt_active_from": "operation_stabilized",
         "permanent_debt_exit_vehicle": "maturity"},
        {"step": "4", "construction_loan_loan_type": "interest_reserve",
         "construction_loan_rate_pct": "7.0",
         "permanent_debt_loan_type": "pi", "permanent_debt_rate_pct": "6.5",
         "permanent_debt_amort_years": "30"},
        {"step": "5", "construction_loan_ltv_pct": "100", "permanent_debt_ltv_pct": "70"},
    ):
        resp = await client.post(f"/ui/models/{model_id}/setup/step", data=data)
        assert resp.status_code == 200, (data["step"], resp.text[:300])
    resp = await client.post(f"/ui/models/{model_id}/setup/complete", data={})
    assert resp.status_code == 204, resp.text

    session.add(IncomeStream(
        project_id=project_id, stream_type="residential_rent", label="Residential Rent",
        unit_count=10, amount_per_unit_monthly=D("1200"), stabilized_occupancy_pct=D("95"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["stabilized"]))
    session.add(OperatingExpenseLine(
        project_id=project_id, label="Insurance", annual_amount=D("6000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["stabilized"]))
    session.add(UseLine(project_id=project_id, label="Hard Construction", amount=D("600000"),
                        phase="construction", cost_category="hard"))
    await session.commit()

    resp = await client.post(f"/api/models/{model_id}/compute")
    assert resp.status_code == 200, resp.text

    mods = await _equity(session, model_id)
    bridge = mods["Construction Loan (auto)"][0]
    perm = mods["Permanent Debt (auto)"][0]
    gp = mods["GP Equity"][0]
    assert bridge.source.get("is_bridge") is True
    assert D(str(bridge.source["amount"])) > 0
    assert perm.source.get("binding_constraint") == "ltv"
    uses = sum(
        (D(str(u.amount or 0)) for u in (await session.execute(
            select(UseLine).where(UseLine.project_id == project_id))).scalars()
         if str(getattr(u.phase, "value", u.phase)) != "exit"),
        D("0"),
    )
    # The Sources total as the panel adds it: every source but the bridge.
    sources = sum(
        (D(str((m.source or {}).get("amount") or 0)) for m, _ in mods.values()
         if not (m.source or {}).get("is_bridge")),
        D("0"),
    )
    assert D(str(gp.source["amount"])) > 0
    assert abs(sources - uses) <= D("1"), (sources, uses)
