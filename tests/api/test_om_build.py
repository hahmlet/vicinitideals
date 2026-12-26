"""One-click "Build the deal" from the OM review page (FOLLOWUPS 268, Steph 12-17).

Steph: "the important part is I need to be able to apply a financing model
(pre-saved config) before creation"; "have user input an offer date and then
have the default settings apply the future steps and their timing".
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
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
from app.services.om_build import fit_seeded_hold, template_hold_years, timeline_specs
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
@pytest.mark.parametrize("amount,monthly", [("$8,061", 671.75), ("-$10,000", -833.33)])
async def test_the_rent_difference_line_reaches_the_deal_as_other_income(session, amount, monthly):
    """Steph 12-23 (Ford Street): the review page shows the made line with
    where it came from, and the build takes it as one other-income line --
    negative when the rent roll comes to more than the statement's rent."""
    import json

    from app.models.email_ingest import EmailDealSuggestion
    from app.services.om_rent import GAP_ABOVE, GAP_BELOW, RENT_GAP

    _org, user, row = await _seed(session)
    label = GAP_BELOW if amount.startswith("-") else GAP_ABOVE
    made = json.dumps({"label": label, "amount": float(amount.replace("$", "").replace(",", "")),
                       "type": "other", "made": RENT_GAP,
                       "basis": "made from the OM: the statement's rent is $539,961 a year"})
    session.add(EmailDealSuggestion(
        inbound_email_id=row.id, field_path="om_income_1", suggested_value=made,
        source_type="om_reader", printed_value=made, source_state="boxed",
    ))
    await session.commit()
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    assert 'name="om_income_1__on" value="1" checked' in resp.text
    assert f'name="om_income_1__amount" value="{amount}"' in resp.text
    assert "made from the OM: the statement&#39;s rent is $539,961 a year" in resp.text
    # The page carries the line's mark to the build.
    assert f'name="om_income_1__made" value="{RENT_GAP}"' in resp.text

    form = _form(build="1", template_id="", offer_date=OFFER, **{
        "om_income_1__on": "1", "om_income_1__label": label, "om_income_1__type": "other",
        "om_income_1__amount": amount, "om_income_1__made": RENT_GAP,
        # A printed other-income line beside it stays whole.
        "om_income_2__on": "1", "om_income_2__label": "Parking", "om_income_2__type": "parking",
        "om_income_2__amount": "$1,200"})
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {}, data=form)
    assert resp.status_code == 303, resp.text
    _row, project = await _built(session, row.id)
    streams = {s.label: s for s in (await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == project.id)
    )).scalars()}
    line = streams[label]
    assert line.stream_type == "other" and float(line.amount_fixed_monthly) == monthly
    # The units keep the rent roll's rent.
    rent = streams["2BR/1BA Rent"]
    assert float(rent.amount_per_unit_monthly) == 1450
    # Steph 12-26 "Yes, take vacancy off it": the line is rent, so it takes
    # the rent's vacancy (the organization's 95% occupancy); other income
    # stays at 100%.
    assert line.stabilized_occupancy_pct == rent.stabilized_occupancy_pct == Decimal("95")
    assert streams["Parking"].stabilized_occupancy_pct == Decimal("100")

    # The deal's income and NOI take the 5% off the line, as off the rent.
    from app.engines.cashflow import compute_cash_flows
    from app.models.cashflow import CashFlow, CashFlowLineItem

    await compute_cash_flows(deal_model_id=project.scenario_id, session=session)
    items = (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.income_stream_id == line.id)
    )).scalars().all()
    stab = [i for i in items if (i.adjustments or {}).get("phase") == "stabilized"]
    assert stab, [(i.adjustments or {}).get("phase") for i in items]
    item = stab[0]
    gross = Decimal(str(item.adjustments["vacancy_loss"])) + Decimal(str(item.net_amount))
    assert abs(gross - Decimal(str(monthly))) < Decimal("0.02")  # month 1 is the OM's figure
    assert Decimal(str(item.adjustments["occupancy_pct"])) == Decimal("95")
    assert abs(Decimal(str(item.net_amount)) - gross * Decimal("0.95")) < Decimal("0.02")
    month = (await session.execute(select(CashFlow).where(
        CashFlow.project_id == project.id, CashFlow.period == item.period))).scalar_one()
    rows = (await session.execute(select(CashFlowLineItem).where(
        CashFlowLineItem.project_id == project.id, CashFlowLineItem.period == item.period,
        CashFlowLineItem.category == "income"))).scalars().all()
    # The month's vacancy is each income line's own; the line's is in it.
    assert Decimal(str(month.vacancy_loss)) == sum(
        (Decimal(str((r.adjustments or {}).get("vacancy_loss") or 0)) for r in rows), Decimal(0))
    assert Decimal(str(month.effective_gross_income)) == sum(
        (Decimal(str(r.net_amount)) for r in rows), Decimal(0))
    assert Decimal(str(month.noi)) == (Decimal(str(month.effective_gross_income))
                                       - Decimal(str(month.operating_expenses))
                                       - Decimal(str(month.capex_reserve)))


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


def test_a_templates_own_hold_sets_the_years_from_closing_to_the_sale():
    """FOLLOWUPS 304: the bond templates sold a 10-year bond deal after five
    years (the organization's usual hold). A template's ``hold_years`` sets
    the time from closing to the sale."""
    specs = timeline_specs({}, "acquisition", dt.date(2027, 3, 1), hold_years=10)
    assert [s.duration_days for s in specs] == [14, 30, 45, 3650, 1]
    # With work between closing and the stabilized years, those take the rest.
    specs = timeline_specs({}, "value_add", dt.date(2027, 3, 1), hold_years=10)
    by = {s.milestone_type.value: s.duration_days for s in specs}
    assert by["operation_stabilized"] == 3650 - by["pre_development"] - by["construction"] - by[
        "operation_lease_up"]
    # No sale in the timeline: nothing to set.
    defaults = {"offer_made": {"included": True}, "close": {"included": True},
                "operation_stabilized": {"included": True}}
    held = timeline_specs(defaults, "acquisition", dt.date(2027, 3, 1), hold_years=10)
    assert held[-1].duration_days == timeline_specs(defaults, "acquisition", dt.date(2027, 3, 1))[-1].duration_days


def test_a_new_construction_hold_counts_from_closing():
    """The new-construction bond template's 12-year bonds are issued at
    closing: pre-development, building and lease-up come out of the 12 years."""
    specs = timeline_specs({}, "new_construction", dt.date(2027, 3, 1), hold_years=12)
    by = {s.milestone_type.value: s.duration_days for s in specs}
    assert by["operation_stabilized"] == 4380 - 180 - 365 - 120 == 3715


def test_a_new_deals_seeded_steps_take_the_templates_hold():
    from types import SimpleNamespace

    from app.models.milestone import DEFAULT_DURATIONS, MilestoneType

    rows = [SimpleNamespace(milestone_type=MilestoneType(k), duration_days=d, sequence_order=i)
            for i, (k, d) in enumerate(DEFAULT_DURATIONS["new_construction"].items(), start=1)]
    fit_seeded_hold(rows, None)
    assert rows[-2].duration_days == 1825
    fit_seeded_hold(list(reversed(rows)), 12)
    assert rows[-2].milestone_type == MilestoneType.operation_stabilized and rows[-2].duration_days == 3715
    # No sale among the steps: nothing to set.
    no_sale = [r for r in rows if r.milestone_type != MilestoneType.divestment]
    no_sale[-1].duration_days = 1825
    fit_seeded_hold(no_sale, 10)
    assert no_sale[-1].duration_days == 1825


@pytest.mark.parametrize("value, years", [
    (10, 10), (10.0, 10), (40, 40), ("10", None), (0, None), (41, None), (10.5, None), (None, None)])
def test_a_templates_hold_is_whole_years_up_to_forty(value, years):
    assert template_hold_years({"hold_years": value}) == years
    assert template_hold_years({}) is None and template_hold_years(None) is None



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


@pytest.mark.asyncio
async def test_a_reserve_stated_apart_and_a_balance_sold_with_the_property_reach_the_deal(session):
    """FOLLOWUPS 290 step 4. A reserve the OM states outside its expense
    lines ($400 a unit here) still sets the per-unit reserve; a reserve
    balance sold with the property starts the reserve account and adds
    nothing to the costs (it is in the price)."""
    _org, user, row = await _seed(session)
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_form(build="1", template_id="", offer_date=OFFER, field_unit_count="24",
                                      field_replacement_reserve_per_unit="$400",
                                      field_reserve_balance="$36,000"))
    assert resp.status_code == 303, resp.text
    _row, project = await _built(session, row.id)
    inputs = (await session.execute(
        select(OperationalInputs).where(OperationalInputs.project_id == project.id)
    )).scalar_one()
    assert float(inputs.capex_reserve_per_unit_annual) == 400
    assert inputs.replacement_reserve_plan == {"transferred": 36000.0}
    labels = {e.label for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project.id))).scalars()}
    assert "CapEx Reserve" not in labels
    from app.models.deal import UseLine

    uses = {u.label for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == project.id))).scalars()}
    assert not any("Replacement Reserve" in label for label in uses)


# --- an OM joins an existing deal as another property (FOLLOWUPS 285 area 11) ---

async def _another_om(session, org_id):
    """A second reviewed OM in the same organization."""
    import uuid

    from app.models.email_ingest import InboundEmail

    row = InboundEmail(
        id=uuid.uuid4(), org_id=org_id, sender_email="steph@example.com", subject="Fwd: Alder Court OM",
        status="pending_review", to_address="valueadd@viciniti.deals", preset="value_add",
        reader_notes=[], proforma_task_ids=["t-alder"],
        attachments_meta=[{"proforma_task_id": "t-alder", "filename": "Alder.pdf", "size_bytes": 2048}],
    )
    session.add(row)
    await session.flush()
    from app.models.email_ingest import EmailDealSuggestion

    for path, value in (("property_name", "Alder Court"), ("acquisition_cost", "1300000")):
        session.add(EmailDealSuggestion(
            inbound_email_id=row.id, field_path=path, suggested_value=value, printed_value=value,
            source_type="om_reader", source_state="quoted", source_task_id="t-alder", source_page=1))
    await session.commit()
    return row


def _alder_form(**extra) -> dict:
    return {
        "field_property_name": "Alder Court",
        "field_acquisition_cost": "1,300,000",
        "deal_type": "acquisition",
        "om_unit_1__on": "1", "om_unit_1__name": "1BR/1BA", "om_unit_1__count": "12",
        "om_unit_1__sqft": "640", "om_unit_1__rent": "1250",
        "om_expense_1__on": "1", "om_expense_1__label": "Property Taxes",
        "om_expense_1__amount": "15,600", "om_expense_1__category": "Real Estate Taxes",
        "task_id_0": "t-alder", "file_kind_0": "doc", "deal_name_0": "Alder Court",
        "build": "1", "offer_date": "2027-03-01",
        **extra,
    }


@pytest.mark.asyncio
async def test_an_om_joins_an_existing_deal_as_another_property(session, caplog):
    from app.models.capital import CapitalModuleProject
    from app.models.cashflow import OperationalOutputs
    from app.models.deal import UseLine

    org, user, row = await _seed(session)
    org_id, user_id = org.id, user.id
    template = await _template(session, org, user)
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_form(build="1", template_id=str(template.id), offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    _row, first = await _built(session, row.id)
    scenario_id, first_id = first.scenario_id, first.id
    loans_before = sorted((await session.execute(
        select(CapitalModule.label).where(CapitalModule.scenario_id == scenario_id))).scalars())

    # The review page of the next OM offers that deal.
    second = await _another_om(session, org_id)
    second_id = second.id
    page = await _call(session, user, "GET", f"/ui/deals/email/{second_id}/review", {})
    assert page.status_code == 200, page.text
    assert 'data-testid="om-join-deal"' in page.text
    assert f'<option value="{scenario_id}">Another property of: Brittany Place (1 property)</option>' in page.text

    # Built into it: the real Calculate runs over both properties.
    with caplog.at_level("WARNING"):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{second_id}/create-deals", {},
                           data=_alder_form(join_deal_id=str(scenario_id), template_id=str(template.id)))
    assert resp.status_code == 303, resp.text
    assert "calculation of" not in caplog.text
    session.expire_all()
    projects = list((await session.execute(
        select(Project).where(Project.scenario_id == scenario_id).order_by(Project.created_at))).scalars())
    assert [p.id for p in projects][0] == first_id and len(projects) == 2
    joined = projects[1]
    assert joined.name == "Alder Court" and joined.opportunity_id != projects[0].opportunity_id
    assert resp.headers["location"] == f"/models/{scenario_id}/builder?project={joined.id}"
    assert joined.timeline_approved is True

    # Its own rent roll, expenses, costs and timeline.
    rent = (await session.execute(select(IncomeStream).where(IncomeStream.project_id == joined.id))).scalars().all()
    assert [(s.label, s.unit_count, float(s.amount_per_unit_monthly)) for s in rent] == [("1BR/1BA Rent", 12, 1250.0)]
    opex = {e.label: float(e.annual_amount) for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == joined.id))).scalars()}
    assert opex["Real Estate Taxes"] == 15600 and "Insurance" in opex
    uses = {u.label: float(u.amount) for u in (await session.execute(
        select(UseLine).where(UseLine.project_id == joined.id))).scalars()}
    assert uses["Alder Court - Acquisition"] == 1_300_000 and "Operating Reserve" in uses
    offer = (await session.execute(select(Milestone).where(
        Milestone.project_id == joined.id, Milestone.milestone_type == MilestoneType.offer_made))).scalar_one()
    assert offer.target_date == dt.date(2027, 3, 1)
    inputs = {i.project_id: i for i in (await session.execute(select(OperationalInputs).where(
        OperationalInputs.project_id.in_([first_id, joined.id])))).scalars()}
    mine, theirs = inputs[joined.id], inputs[first_id]
    assert mine.unit_count_new == 12 and mine.deal_setup_complete is True
    assert mine.debt_sizing_mode == theirs.debt_sizing_mode == "dual_constraint"
    assert mine.exit_cap_rate_pct == theirs.exit_cap_rate_pct
    assert mine.capex_reserve_per_unit_annual == theirs.capex_reserve_per_unit_annual

    # It joined the deal's financing: no loan was copied, every piece now
    # spans both properties, and each loan is the two shares added up.
    modules = list((await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == scenario_id))).scalars())
    assert sorted(m.label for m in modules) == loans_before
    shares = list((await session.execute(select(CapitalModuleProject).where(
        CapitalModuleProject.capital_module_id.in_([m.id for m in modules])))).scalars())
    for m in modules:
        assert {s.project_id for s in shares if s.capital_module_id == m.id} == {first_id, joined.id}, m.label
    loan = next(m for m in modules if "(auto)" in m.label)
    by_property = loan.source["issue_summary"]["properties"]
    assert [r["name"] for r in by_property] == [projects[0].name, "Alder Court"]
    assert all(float(r["amount"]) > 0 for r in by_property)
    assert abs(float(loan.source["amount"]) - sum(float(r["amount"]) for r in by_property)) <= 2
    outputs = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == scenario_id))).scalars().all()
    assert {o.project_id for o in outputs} == {first_id, joined.id}
    assert all(o.noi_stabilized and o.noi_stabilized > 0 for o in outputs)

    # Another organization's deal cannot be joined, and nothing is made.
    from tests.conftest import seed_org as _seed_org

    _other_org, other_user = await _seed_org(session)
    third = await _another_om(session, other_user.org_id)
    third_id = third.id
    resp = await _call(session, other_user, "POST", f"/ui/deals/email/{third_id}/create-deals", {},
                       data=_alder_form(join_deal_id=str(scenario_id)))
    assert resp.status_code == 400 and "not available" in resp.text
    assert len((await session.execute(
        select(Project).where(Project.scenario_id == scenario_id))).scalars().all()) == 2
    assert user_id != other_user.id
