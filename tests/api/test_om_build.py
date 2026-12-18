"""One-click "Build the deal" from the OM review page (FOLLOWUPS 268, Steph 12-17).

Steph: "the important part is I need to be able to apply a financing model
(pre-saved config) before creation"; "have user input an offer date and then
have the default settings apply the future steps and their timing".
"""

from __future__ import annotations

import datetime as dt
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.exporters.template_export import extract_template_json
from app.models.capital import CapitalModule
from app.models.deal import IncomeStream, OperatingExpenseLine, OperationalInputs, Scenario
from app.models.milestone import Milestone, MilestoneType
from app.models.org import User
from app.models.project import Project
from app.models.scenario_template import ScenarioTemplate
from app.services.om_build import timeline_specs
from tests.api.test_email_om_review import TASK, _call, _seed
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

OFFER = "2027-01-15"


async def _template(session, org, user, name="Bond Rollup") -> ScenarioTemplate:
    """A saved template from a deal financed by owner equity and an auto perm loan."""
    opp = await seed_opportunity(session, org, user, name="Template source")
    scenario, inputs, *_ = await seed_deal_model_with_financials(session, opp, user)
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_terms = {"permanent_debt": {"ltv_pct": 75.0, "dscr_min": 1.25, "amort_years": 30}}
    inputs.debt_sizing_mode = "dual_constraint"
    session.add(CapitalModule(
        scenario_id=scenario.id, label="Owner Equity", vehicle_type="equity",
        stack_position=2, equity_role="gp", source={"amount": None},
    ))
    await session.flush()
    template = ScenarioTemplate(
        org_id=org.id, created_by_user_id=user.id, name=name, project_type="acquisition",
        template_json=await extract_template_json(session, scenario.id),
        created_at=dt.datetime.now(dt.UTC),
    )
    session.add(template)
    await session.commit()
    return template


def _form(**extra) -> dict:
    return {
        "field_property_name": "Brittany Place Apartments",
        "field_acquisition_cost": "2,450,000",
        "deal_type": "acquisition",
        "note_0": "keep", "note_1": "dismiss",
        "om_unit_1__on": "1", "om_unit_1__name": "2BR/1BA", "om_unit_1__count": "24",
        "om_unit_1__sqft": "890", "om_unit_1__rent": "1450",
        "om_expense_1__on": "1", "om_expense_1__label": "Property Taxes",
        "om_expense_1__amount": "31,200", "om_expense_1__category": "Real Estate Taxes",
        "task_id_0": TASK, "file_kind_0": "doc", "deal_name_0": "Brittany Place",
        **extra,
    }


async def _built(session, row_id):
    from app.models.email_ingest import InboundEmail

    row = await session.get(InboundEmail, row_id)
    await session.refresh(row)
    project = (await session.execute(
        select(Project).where(Project.opportunity_id == row.opportunity_id)
    )).scalar_one()
    return row, project


@pytest.mark.asyncio
async def test_review_page_offers_templates_with_the_users_default_picked(session):
    org, user, row = await _seed(session)
    await _template(session, org, user, name="Older")
    picked = await _template(session, org, user, name="Bond Rollup")
    (await session.get(User, user.id)).default_template_id = picked.id
    await session.commit()

    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    html = resp.text
    assert f'<option value="{picked.id}" selected>Bond Rollup' in html
    assert ">Older" in html
    assert 'name="offer_date"' in html
    assert 'name="build" value="1"' in html and "Build the deal" in html
    assert "Set up step by step" in html


@pytest.mark.asyncio
async def test_build_applies_the_template_timeline_and_om_lines_then_calculates(session):
    org, user, row = await _seed(session)
    template = await _template(session, org, user)
    store: dict = {}
    compute = AsyncMock()
    with patch("app.api.routers.models.compute_model_cashflows", compute):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store,
                           data=_form(build="1", template_id=str(template.id), offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    row, project = await _built(session, row.id)
    scenario_id = project.scenario_id
    # Straight to the finished deal, not the wizard, and calculated.
    assert resp.headers["location"] == f"/models/{scenario_id}/builder"
    compute.assert_awaited_once()
    assert compute.await_args.args[0] == scenario_id
    assert f"proforma:scenario:{scenario_id}:email_task_id" not in store
    assert row.status == "opportunity_created"

    # Financing from the template: its equity, not the default GP/LP pair,
    # and the auto perm loan rebuilt from its debt terms.
    labels = sorted((await session.execute(
        select(CapitalModule.label).where(CapitalModule.scenario_id == scenario_id)
    )).scalars())
    assert "Owner Equity" in labels
    assert "GP Equity" not in labels and "LP Equity" not in labels
    assert any("(auto)" in lbl for lbl in labels), labels
    inputs = (await session.execute(
        select(OperationalInputs).where(OperationalInputs.project_id == project.id)
    )).scalar_one()
    assert inputs.debt_sizing_mode == "dual_constraint"
    assert inputs.deal_setup_complete is True

    # Timeline: anchored on the offer date, the acquisition defaults after it.
    assert project.timeline_approved is True
    milestones = list((await session.execute(
        select(Milestone).where(Milestone.project_id == project.id)
    )).scalars())
    by_type = {m.milestone_type: m for m in milestones}
    offer = by_type[MilestoneType.offer_made]
    assert offer.target_date == dt.date(2027, 1, 15) and offer.trigger_milestone_id is None
    assert by_type[MilestoneType.under_contract].trigger_milestone_id == offer.id
    assert by_type[MilestoneType.close].duration_days == 45
    assert MilestoneType.construction not in by_type

    # The checked OM lines, as the import step writes them.
    streams = list((await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == project.id)
    )).scalars())
    rent = [s for s in streams if s.label == "2BR/1BA Rent"]
    assert len(rent) == 1 and rent[0].unit_count == 24 and float(rent[0].amount_per_unit_monthly) == 1450
    opex = {e.label: e for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project.id)
    )).scalars()}
    assert float(opex["Real Estate Taxes"].annual_amount) == 31200
    assert opex["Real Estate Taxes"].notes == "Property Taxes"
    assert "Insurance" in opex  # the standard lines Deal Setup adds


@pytest.mark.asyncio
async def test_build_without_a_template_keeps_the_default_equity(session):
    _org, user, row = await _seed(session)
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_form(build="1", template_id="", offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    _row, project = await _built(session, row.id)
    labels = set((await session.execute(
        select(CapitalModule.label).where(CapitalModule.scenario_id == project.scenario_id)
    )).scalars())
    assert {"GP Equity", "LP Equity"} <= labels


@pytest.mark.asyncio
async def test_build_needs_an_offer_date_and_an_own_template(session):
    org, user, row = await _seed(session)
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                       data=_form(build="1", offer_date=""))
    assert resp.status_code == 400 and "offer date" in resp.text

    other_org, other_user = await seed_org(session)
    theirs = await _template(session, other_org, other_user, name="Not yours")
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                       data=_form(build="1", offer_date=OFFER, template_id=str(theirs.id)))
    assert resp.status_code == 400 and "not available" in resp.text
    assert (await session.execute(select(Scenario).where(Scenario.name == "Brittany Place"))).first() is None


@pytest.mark.asyncio
async def test_step_by_step_still_opens_the_wizard(session):
    _org, user, row = await _seed(session)
    store: dict = {}
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store,
                       data=_form())
    assert resp.status_code == 303, resp.text
    assert resp.headers["location"].endswith("?module=timeline&wizard=1")


def test_timeline_follows_the_settings_and_anchors_on_the_offer():
    offer = dt.date(2027, 3, 1)
    # Settings: under contract switched off, close 60 days, value-add steps.
    defaults = {
        "offer_made": {"included": True, "duration_days": 10},
        "under_contract": {"included": False, "duration_days": 30},
        "close": {"included": True, "duration_days": 60},
        "construction": {"included": True, "duration_days": None},
        "operation_stabilized": {"included": True, "duration_days": 1825},
    }
    specs = timeline_specs(defaults, "value_add", offer)
    assert [s.milestone_type.value for s in specs] == [
        "offer_made", "close", "construction", "operation_stabilized"]
    assert specs[0].target_date == offer and all(s.target_date is None for s in specs[1:])
    assert [s.duration_days for s in specs] == [10, 60, 180, 10950]  # no sale: 30 years


def test_timeline_with_no_settings_uses_the_system_defaults():
    specs = timeline_specs({}, "acquisition", dt.date(2027, 3, 1))
    assert [s.milestone_type.value for s in specs] == [
        "offer_made", "under_contract", "close", "operation_stabilized", "divestment"]
    assert [s.duration_days for s in specs] == [14, 30, 45, 1825, 1]



@pytest.mark.asyncio
async def test_a_built_deal_is_calculated(session, caplog):
    """The real Calculate runs after the build and leaves results."""
    from app.models.cashflow import OperationalOutputs

    org, user, row = await _seed(session)
    template = await _template(session, org, user)
    row_id = row.id  # the real Calculate commits: the session's objects expire
    with caplog.at_level("WARNING"):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row_id}/create-deals", {},
                           data=_form(build="1", template_id=str(template.id), offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    assert "calculation of" not in caplog.text
    _row, project = await _built(session, row_id)
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == project.scenario_id)
    )).scalars().first()
    assert out is not None and out.noi_stabilized is not None and out.noi_stabilized > 0
    assert out.total_project_cost is not None and out.total_project_cost >= 2_450_000
    # The replacement reserve reaches the cash flow: 24 units x the standard
    # $250 a year (before this the unit count stayed 0 and so did the reserve).
    from app.models.cashflow import CashFlow

    months = (await session.execute(
        select(CashFlow.capex_reserve).where(CashFlow.scenario_id == project.scenario_id)
    )).scalars().all()
    assert max(months) >= 24 * 250 / 12


@pytest.mark.asyncio
@pytest.mark.parametrize(("printed", "per_unit"), [("9,600", 400), ("2,400", 250)])
async def test_an_om_reserve_line_sets_the_per_unit_reserve_and_is_no_expense(session, printed, per_unit):
    """FOLLOWUPS 290, Steph 12-17: the reserve is taken once, below NOI, at the
    larger of the OM's figure (here over 24 units) and the standard ($250)."""
    _org, user, row = await _seed(session)
    reserve = {"om_expense_2__on": "1", "om_expense_2__label": "Replacement Reserves",
               "om_expense_2__amount": printed, "om_expense_2__category": "CapEx Reserve"}
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_form(build="1", template_id="", offer_date=OFFER, **reserve))
    assert resp.status_code == 303, resp.text
    _row, project = await _built(session, row.id)
    inputs = (await session.execute(
        select(OperationalInputs).where(OperationalInputs.project_id == project.id)
    )).scalar_one()
    assert float(inputs.capex_reserve_per_unit_annual) == per_unit
    # The unit count follows the rent roll, or units x the reserve is zero.
    assert inputs.unit_count_new == 24
    opex = {e.label: e for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project.id)
    )).scalars()}
    assert "CapEx Reserve" not in opex
    assert float(opex["Real Estate Taxes"].annual_amount) == 31200
