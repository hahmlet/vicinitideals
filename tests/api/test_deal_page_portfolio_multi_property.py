"""The deal page and the portfolio pages show the whole deal's figures on a
deal with several properties (FOLLOWUPS 403).

A scenario stores one OperationalOutputs row per property, and these pages
read ``Scenario.operational_outputs`` (a single-row relationship), so a deal
with two properties showed one property's return, NOI and equity. They now
show what the deals list and the deal's Underwriting tab show (FOLLOWUPS
400): the Combined Levered IRR (``rollup_irr``), Σ NOI, Σ equity required.
The property-level readers (the project summary API, the JSON export) take
their own property's row. A one-property deal is unchanged everywhere.

Seed: ``_seed_two_properties`` from test_deals_list_multi_property.py.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routers.ui_helpers import _fmt_currency, _fmt_irr
from app.engines.underwriting_rollup import rollup_irr
from app.models.cashflow import OperationalOutputs
from app.models.deal import Deal, Scenario
from app.models.org import Organization, User
from app.models.portfolio import Portfolio, PortfolioProject
from app.models.project import Project
from tests.api.test_deals_list_multi_property import _outputs, _seed_two_properties
from tests.conftest import (
    seed_deal_model_with_financials,
    seed_opportunity,
    seed_org,
    set_client_auth,
)

pytestmark = pytest.mark.integration

D = Decimal


async def _deal_facts(session: AsyncSession, dm_id) -> dict:
    """Plain values (the app's commit expires the session's rows)."""
    scenario = await session.get(Scenario, dm_id)
    deal = await session.get(Deal, scenario.deal_id)
    projects = list((await session.execute(
        select(Project).where(Project.scenario_id == dm_id).order_by(Project.created_at)
    )).scalars())
    rows = await _outputs(session, dm_id)
    by_project = {r.project_id: r for r in rows}
    return {
        "deal_id": deal.id,
        "org_id": deal.org_id,
        "opp_id": projects[0].opportunity_id,
        "project_ids": [p.id for p in projects],
        "rows": [
            {
                "project_id": r.project_id,
                "irr": r.project_irr_levered,
                "noi": float(r.noi_stabilized),
                "equity": float(r.equity_required),
                "tpc": float(r.total_project_cost),
            }
            for r in rows
        ],
        "first_irr": by_project[projects[0].id].project_irr_levered,
        "combined": await rollup_irr(dm_id, session),
    }


async def _portfolio_of(session: AsyncSession, facts: dict, dm_id) -> uuid.UUID:
    portfolio = Portfolio(org_id=facts["org_id"], name="Multi Property Portfolio")
    session.add(portfolio)
    await session.flush()
    session.add(PortfolioProject(
        portfolio_id=portfolio.id, project_id=facts["opp_id"], scenario_id=dm_id,
    ))
    portfolio_id = portfolio.id
    await session.commit()
    session.expunge_all()  # the pages load their own rows, not these
    return portfolio_id


def _assert_deal_level(html: str, facts: dict, where: str) -> None:
    rows = facts["rows"]
    assert len(rows) == 2
    assert _fmt_irr(facts["combined"]) in html, (where, _fmt_irr(facts["combined"]))
    for r in rows:
        assert _fmt_irr(r["irr"]) not in html, (where, r["irr"])
    assert _fmt_currency(sum(r["noi"] for r in rows)) in html, where
    assert _fmt_currency(sum(r["equity"] for r in rows)) in html, where


@pytest.mark.asyncio
async def test_deal_page_models_table_shows_the_whole_deal(
    client: AsyncClient, session: AsyncSession,
) -> None:
    dm_id, user_id = await _seed_two_properties(session)
    facts = await _deal_facts(session, dm_id)
    irrs = [float(r["irr"]) for r in facts["rows"]]
    assert irrs[0] != pytest.approx(irrs[1], abs=0.01), irrs
    set_client_auth(client, user_id)

    resp = await client.get(f"/deals/{facts['deal_id']}")
    assert resp.status_code == 200
    _assert_deal_level(resp.text, facts, "deal page")


@pytest.mark.asyncio
async def test_portfolio_pages_show_the_whole_deal(
    client: AsyncClient, session: AsyncSession,
) -> None:
    dm_id, user_id = await _seed_two_properties(session)
    facts = await _deal_facts(session, dm_id)
    portfolio_id = await _portfolio_of(session, facts, dm_id)
    set_client_auth(client, user_id)

    detail = await client.get(f"/portfolios/{portfolio_id}")
    assert detail.status_code == 200
    _assert_deal_level(detail.text, facts, "portfolio detail")
    # The cards: one deal, so its average return is the deal's.
    assert f"{float(facts['combined']):.1f}%" in detail.text


@pytest.mark.asyncio
async def test_portfolios_list_card_averages_the_whole_deal(
    client: AsyncClient, session: AsyncSession,
) -> None:
    dm_id, user_id = await _seed_two_properties(session)
    facts = await _deal_facts(session, dm_id)
    await _portfolio_of(session, facts, dm_id)
    set_client_auth(client, user_id)

    listing = await client.get("/portfolios")
    assert listing.status_code == 200
    card = re.search(
        r"Multi Property Portfolio.*?(-?[\d.]+)%", listing.text, re.S
    )
    assert card, "the portfolio card shows no average return"
    assert card.group(1) == f"{float(facts['combined']):.1f}", (
        card.group(1), facts["combined"], [r["irr"] for r in facts["rows"]])


@pytest.mark.asyncio
async def test_portfolio_summary_api_adds_up_the_deal(
    client: AsyncClient, session: AsyncSession,
) -> None:
    dm_id, user_id = await _seed_two_properties(session)
    facts = await _deal_facts(session, dm_id)
    portfolio_id = await _portfolio_of(session, facts, dm_id)
    set_client_auth(client, user_id)

    resp = await client.get(f"/api/portfolios/{portfolio_id}/summary")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    rows = facts["rows"]
    (deal,) = body["projects"]
    assert float(deal["project_irr_levered"]) == pytest.approx(float(facts["combined"]))
    for key, field in (("noi_stabilized", "noi"), ("equity_required", "equity"),
                       ("total_project_cost", "tpc")):
        total = sum(r[field] for r in rows)
        assert float(deal[key]) == pytest.approx(total), key
        total_key = key if key == "total_project_cost" else f"total_{key}"
        assert float(body[total_key]) == pytest.approx(total), key


@pytest.mark.asyncio
async def test_project_summary_takes_its_own_property(
    client: AsyncClient, session: AsyncSession,
) -> None:
    """Each opportunity's summary shows its own property's row."""
    dm_id, user_id = await _seed_two_properties(session)
    facts = await _deal_facts(session, dm_id)
    # The seed puts both properties on one opportunity; give the second its own.
    user = await session.get(User, user_id)
    org = await session.get(Organization, facts["org_id"])
    second_opp = await seed_opportunity(session, org, user, name="Second Opportunity")
    (await session.get(Project, facts["project_ids"][1])).opportunity_id = second_opp.id
    second_opp_id = second_opp.id
    await session.commit()
    by_project = {r["project_id"]: r["irr"] for r in facts["rows"]}
    set_client_auth(client, user_id)

    for opp_id, project_id in ((facts["opp_id"], facts["project_ids"][0]),
                               (second_opp_id, facts["project_ids"][1])):
        resp = await client.get(f"/api/projects/{opp_id}/summary")
        assert resp.status_code == 200, resp.text
        shown = resp.json()["outputs"]["project_irr_levered"]
        assert float(shown) == pytest.approx(float(by_project[project_id])), opp_id


@pytest.mark.asyncio
async def test_json_export_takes_the_default_property(
    client: AsyncClient, session: AsyncSession,
) -> None:
    """The export carries the default (first) property's inputs and lines,
    so its outputs are that property's row too."""
    dm_id, user_id = await _seed_two_properties(session)
    facts = await _deal_facts(session, dm_id)
    set_client_auth(client, user_id)

    export = await client.get(f"/api/models/{dm_id}/export/json")
    assert export.status_code == 200, export.text
    assert float(export.json()["operational_outputs"]["project_irr_levered"]) == (
        pytest.approx(float(facts["first_irr"])))


@pytest.mark.asyncio
async def test_one_property_deal_unchanged_on_deal_and_portfolio_pages(
    client: AsyncClient, session: AsyncSession,
) -> None:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="One Property Deal")
    dm, *_ = await seed_deal_model_with_financials(session, opp, user)
    session.add(OperationalOutputs(
        id=uuid.uuid4(), scenario_id=dm.id, equity_required=D("900000"),
        project_irr_levered=D("14.5"), project_irr_unlevered=D("9.1"),
        noi_stabilized=D("100000"), dscr=D("1.25"), total_project_cost=D("3100000"),
    ))
    portfolio = Portfolio(org_id=org.id, name="One Property Portfolio")
    session.add(portfolio)
    await session.flush()
    session.add(PortfolioProject(portfolio_id=portfolio.id, project_id=opp.id,
                                 scenario_id=dm.id))
    deal_id, dm_id, opp_id, portfolio_id, user_id = (
        dm.deal_id, dm.id, opp.id, portfolio.id, user.id)
    await session.commit()
    session.expunge_all()  # the pages load their own rows, not these
    set_client_auth(client, user_id)

    for path in (f"/deals/{deal_id}", f"/portfolios/{portfolio_id}"):
        html = (await client.get(path)).text
        assert "14.50%" in html, path
        assert "$100,000" in html, path
        assert "$900,000" in html, path
    assert "14.5%" in (await client.get("/portfolios")).text

    body = (await client.get(f"/api/portfolios/{portfolio_id}/summary")).json()
    (deal,) = body["projects"]
    assert deal["deal_model_id"] == str(dm_id)
    assert float(deal["project_irr_levered"]) == 14.5
    assert float(deal["noi_stabilized"]) == 100000
    assert float(deal["equity_required"]) == 900000
    assert float(deal["total_project_cost"]) == 3100000
    assert float(body["total_equity_required"]) == 900000

    summary = (await client.get(f"/api/projects/{opp_id}/summary")).json()
    assert float(summary["outputs"]["project_irr_levered"]) == 14.5
    exported = (await client.get(f"/api/models/{dm_id}/export/json")).json()
    assert float(exported["operational_outputs"]["equity_required"]) == 900000
