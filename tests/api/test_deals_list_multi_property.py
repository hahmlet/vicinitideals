"""The deals list shows the whole deal's figures on a deal with several
properties (FOLLOWUPS 400).

A scenario stores one OperationalOutputs row per property, and the list read
``Scenario.operational_outputs`` (a single-row relationship), so a deal with
two properties showed one property's return, NOI, profit and equity. The
list now shows what the deal's Underwriting tab shows: the Combined Levered
IRR (``rollup_irr``), Σ equity required, Σ NOI, Σ profit.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.deal_figures import (
    deal_figures_by_scenario as _deal_figures_by_scenario,
    levered_profit as _levered_profit,
)
from app.api.routers.ui_helpers import _fmt_currency, _fmt_currency_m, _fmt_irr
from app.engines.cashflow import compute_cash_flows
from app.engines.underwriting_rollup import rollup_irr
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import OperationalOutputs
from app.models.deal import (
    Deal,
    IncomeStream,
    IncomeStreamType,
    OperatingExpenseLine,
    OperationalInputs,
    UseLine,
)
from app.models.project import Project
from tests.conftest import (
    PRODUCTION_ACTIVE_PHASES,
    seed_deal_model_with_financials,
    seed_opportunity,
    seed_org,
    set_client_auth,
)

pytestmark = pytest.mark.integration

D = Decimal


async def _seed_two_properties(session: AsyncSession):
    """One deal, two properties under one loan, priced so their returns differ:
    8 units at $3.0M, 16 units at $4.0M (the second earns twice the rent on a
    third more cost)."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Two Property Deal")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    (await session.get(Deal, dm.deal_id)).name = "Two Property Deal"
    first = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    second = Project(id=uuid.uuid4(), scenario_id=dm.id, opportunity_id=opp.id,
                     name="Second Property")
    session.add(second)
    await session.flush()
    session.add_all([
        OperationalInputs(
            id=uuid.uuid4(), project_id=second.id, unit_count_new=16,
            exit_cap_rate_pct=D("5.5"), expense_growth_rate_pct_annual=D("3.0"),
            opex_per_unit_annual=D("3600"), mgmt_fee_pct=D("8.0"),
            property_tax_annual=D("18000"), insurance_annual=D("9600"),
            capex_reserve_per_unit_annual=D("600"), debt_types=["permanent_debt"]),
        IncomeStream(
            id=uuid.uuid4(), project_id=second.id,
            stream_type=IncomeStreamType.residential_rent, label="1BR Units",
            unit_count=16, amount_per_unit_monthly=D("1450"),
            stabilized_occupancy_pct=D("95"), escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
        OperatingExpenseLine(
            id=uuid.uuid4(), project_id=second.id, label="Property Management",
            annual_amount=D("17280"), escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
    ])
    loan = CapitalModule(
        scenario_id=dm.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "2400000", "interest_rate_pct": 6.0, "amort_term_years": 40,
                "hold_term_years": 30, "auto_size": False},
        carry={"carry_type": "pi"},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    await session.flush()
    for project, amount, price in ((first, "800000", "3000000"),
                                   (second, "1600000", "4000000")):
        session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                         amount=D(amount), auto_size=False))
        session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D(price),
                            phase="acquisition", cost_category="hard"))
    await session.flush()
    dm_id, user_id = dm.id, user.id
    await compute_cash_flows(dm_id, session)
    await compute_waterfall(dm_id, session)
    await session.commit()
    return dm_id, user_id


async def _outputs(session: AsyncSession, dm_id) -> list[OperationalOutputs]:
    return list((await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == dm_id)
    )).scalars())


@pytest.mark.asyncio
async def test_deal_figures_are_the_whole_deals(session: AsyncSession) -> None:
    dm_id, _ = await _seed_two_properties(session)
    rows = await _outputs(session, dm_id)
    assert len(rows) == 2
    per_property = [float(r.project_irr_levered) for r in rows]
    assert per_property[0] != pytest.approx(per_property[1], abs=0.01), per_property

    figures = (await _deal_figures_by_scenario(session, [dm_id]))[dm_id]
    combined = float(await rollup_irr(dm_id, session))
    assert figures["irr"] == pytest.approx(combined)
    assert figures["no_equity"] is False
    for irr in per_property:
        assert figures["irr"] != pytest.approx(irr, abs=0.01), (figures["irr"], per_property)

    assert figures["noi"] == pytest.approx(sum(float(r.noi_stabilized) for r in rows))
    assert figures["equity_required"] == pytest.approx(
        sum(float(r.equity_required) for r in rows))
    assert figures["profit"] == pytest.approx(sum(
        _levered_profit(float(r.noi_stabilized),
                        float(r.dscr) if r.dscr is not None else None)
        for r in rows
    ))


@pytest.mark.asyncio
async def test_deals_list_shows_the_whole_deals_return(
    client: AsyncClient, session: AsyncSession,
) -> None:
    dm_id, user_id = await _seed_two_properties(session)
    # Plain values first: the app's commit expires the session's rows.
    rows = [
        (r.project_irr_levered, float(r.noi_stabilized), float(r.equity_required))
        for r in await _outputs(session, dm_id)
    ]
    combined = await rollup_irr(dm_id, session)
    set_client_auth(client, user_id)

    for path, headers in (("/ui/deals/rows", {"hx-request": "true"}), ("/deals", {})):
        resp = await client.get(path, headers=headers)
        assert resp.status_code == 200, path
        html = resp.text
        assert "Two Property Deal" in html
        assert _fmt_irr(combined) in html, (path, _fmt_irr(combined))
        for irr, _noi, _eq in rows:
            assert _fmt_irr(irr) not in html, (path, irr)
        assert _fmt_currency(sum(noi for _i, noi, _e in rows)) in html, path

    # The page's cards: the average return and pipeline equity are the deal's.
    page = (await client.get("/deals")).text
    cards = dict(re.findall(
        r'class="stat-label">([^<]+)</div>\s*<div class="stat-value"[^>]*>([^<]+)</div>', page))
    assert cards["Avg Levered IRR"].strip() == _fmt_irr(combined), cards
    total_equity = sum(eq for _i, _n, eq in rows)
    assert cards["Pipeline Value"].strip() == _fmt_currency_m(total_equity), cards


@pytest.mark.asyncio
async def test_one_property_deal_keeps_its_own_figures(session: AsyncSession) -> None:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    dm, *_ = await seed_deal_model_with_financials(session, opp, user)
    session.add(OperationalOutputs(
        id=uuid.uuid4(), scenario_id=dm.id, equity_required=D("900000"),
        project_irr_levered=D("14.5"), project_irr_unlevered=D("9.1"),
        noi_stabilized=D("100000"), dscr=D("1.25"),
    ))
    await session.commit()

    figures = (await _deal_figures_by_scenario(session, [dm.id]))[dm.id]
    assert figures == {
        "noi": 100000.0, "profit": pytest.approx(20000.0), "irr": 14.5,
        "no_equity": False, "equity_required": 900000.0,
    }
    assert await _deal_figures_by_scenario(session, []) == {}
