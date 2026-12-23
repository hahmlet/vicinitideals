"""Every set of numbers the OM prints, on the review page and in the deal
(FOLLOWUPS 268 slice 3).

Steph picks one set on the review page (Claude's recommendation preselected);
the deal is built on it and every other set becomes an alternate scenario on
the same deal (Steph 12-13: "keep them as alternate scenarios on the deal").
Old readings, with no sets stored, show and build as before.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.models.deal import Deal, IncomeStream, OperatingExpenseLine, Scenario
from app.models.email_ingest import EmailDealSuggestion, InboundEmail
from app.models.opportunity import Opportunity
from app.models.project import Project
from tests.api.test_email_om_review import TASK, _call, _seed
from tests.api.test_om_build import OFFER, _form, _template

_TOTALS_1 = {"gross_rent": 417600.0, "other_income": None, "vacancy_loss": None,
             "effective_gross_income": None, "operating_expenses": 35798.0, "noi": 153125.0,
             "cap_rate": 6.25}
_TOTALS_2 = {"gross_rent": 450000.0, "other_income": None, "vacancy_loss": 22500.0,
             "effective_gross_income": None, "operating_expenses": 40000.0, "noi": 180000.0,
             "cap_rate": 7.35}


def _checks(tied=True):
    return {"version": 4, "second_look": False, "missing": [], "checks": [
        {"key": "expenses", "label": "Expense lines add up to total expenses",
         "outcome": "ties" if tied else "off", "severity": "ask", "detail": "", "fixed": False}]}


async def _seed_models(session, *, recommended=2, m2_expenses=True):
    org, user, row = await _seed(session)
    row_id = row.id
    row.om_models = {"recommended": recommended, "reason": "The pro forma's rents are already signed.",
                     "picked": None, "models": [
                         {"n": 1, "name": "Current", "kind": "current", "totals": _TOTALS_1,
                          "checks": _checks(), "notes": []},
                         {"n": 2, "name": "Pro-Forma", "kind": "pro forma", "totals": _TOTALS_2,
                          "checks": _checks(tied=False), "notes": ["Each unit's rent is raised 7.8%."]},
                     ]}

    def sug(path, value, printed=None):
        session.add(EmailDealSuggestion(
            inbound_email_id=row.id, field_path=path, suggested_value=value, source_type="om_reader",
            printed_value=printed or value, source_state="boxed", source_task_id=TASK, source_page=5,
            source_boxes=[{"x0": 0.1, "y0": 0.1, "x1": 0.2, "y1": 0.12}]))

    sug("m2.noi", "180000", "$180,000")
    sug("m2.operating_expenses", "40000", "$40,000")
    sug("m2.gross_rent", "450000", "$450,000")
    unit = json.dumps({"name": "2BR/1BA", "count": 24, "sqft": 890.0, "rent": 1562.5,
                       "basis": "today's $1,450, raised 7.8%", "printed_rent": 1450.0})
    taxes = json.dumps({"label": "Real Estate Taxes", "amount": 32000.0, "category": "Real Estate Taxes"})
    sug("m2.om_unit_1", unit)
    if m2_expenses:
        sug("m2.om_expense_1", taxes)
    await session.commit()
    return org, user, row


def _pick2(**extra) -> dict:
    """The review form as posted with the pro forma picked: both sets' boxes
    are on the page; only the pro forma's are used."""
    return _form(**{
        "om_model": "2",
        "field_noi": "$153,125",
        "field_m2.noi": "$180,000", "field_m2.gross_rent": "$450,000",
        "m2.om_unit_1__on": "1", "m2.om_unit_1__name": "2BR/1BA", "m2.om_unit_1__count": "24",
        "m2.om_unit_1__sqft": "890", "m2.om_unit_1__rent": "$1,563",
        "m2.om_expense_1__on": "1", "m2.om_expense_1__label": "Real Estate Taxes",
        "m2.om_expense_1__amount": "$32,000", "m2.om_expense_1__category": "Real Estate Taxes",
        **extra,
    })


@pytest.mark.asyncio
async def test_review_page_shows_each_set_with_the_recommended_one_picked(session):
    _org, user, row = await _seed_models(session)
    row_id = row.id
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    html = resp.text
    assert 'data-testid="om-sets"' in html
    assert 'value="2" data-testid="om-set-pick-2"\n                     checked' in html
    assert 'data-testid="om-set-pick-1"\n                     ' in html and "$153,125" in html
    assert "$180,000" in html and "7.35%" in html
    assert "Claude recommends Pro-Forma: The pro forma&#39;s rents are already signed." in html
    assert "✗ Expense lines add up to total expenses" in html  # the pro forma's miss
    # Each set's boxes are on the page; the current set's are hidden while the pro forma is picked.
    assert 'id="om-row-noi" data-om-model="1" hidden' in html
    assert 'name="field_m2.noi" value="$180,000"' in html
    assert 'id="om-row-m2.noi" data-om-model="2">' in html
    assert 'name="m2.om_expense_1__amount" value="$32,000"' in html
    assert 'id="om-expenses-m2"' in html and 'id="om-expenses"' in html
    assert "today&#39;s $1,450, raised 7.8%" in html
    assert "Each unit&#39;s rent is raised 7.8%." in html


@pytest.mark.asyncio
async def test_an_old_reading_shows_as_before(session):
    _org, user, row = await _seed(session)
    row_id = row.id
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    assert 'data-testid="om-sets"' not in resp.text
    assert 'data-om-model="' not in resp.text
    assert '<tr id="om-row-noi">' in resp.text


async def _deal_scenarios(session, row_id):
    row = await session.get(InboundEmail, row_id)
    await session.refresh(row)
    project = (await session.execute(
        select(Project).where(Project.opportunity_id == row.opportunity_id)
        .order_by(Project.created_at))).scalars().first()
    main = await session.get(Scenario, project.scenario_id)
    scenarios = list((await session.execute(
        select(Scenario).where(Scenario.deal_id == main.deal_id).order_by(Scenario.created_at)
    )).scalars())
    return row, main, scenarios


async def _lines(session, scenario_id):
    project = (await session.execute(select(Project).where(Project.scenario_id == scenario_id))).scalar_one()
    rent = [(s.label, s.unit_count, float(s.amount_per_unit_monthly)) for s in (await session.execute(
        select(IncomeStream).where(IncomeStream.project_id == project.id))).scalars()]
    taxes = [float(e.annual_amount) for e in (await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project.id,
                                           OperatingExpenseLine.label == "Real Estate Taxes"))).scalars()]
    return project, rent, taxes


@pytest.mark.asyncio
async def test_build_uses_the_picked_set_and_keeps_the_other_as_an_alternate(session):
    org, user, row = await _seed_models(session)
    row_id = row.id
    template = await _template(session, org, user)
    compute = AsyncMock()
    with patch("app.api.routers.models.compute_model_cashflows", compute):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_pick2(build="1", template_id=str(template.id), offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    session.expire_all()
    row, main, scenarios = await _deal_scenarios(session, row_id)
    assert resp.headers["location"] == f"/models/{main.id}/builder"
    assert row.om_models["picked"] == 2

    # The deal: the pro forma's rent and taxes, its NOI on the property.
    _project, rent, taxes = await _lines(session, main.id)
    assert rent == [("2BR/1BA Rent", 24, 1563.0)]
    assert taxes == [32000.0]
    opp = await session.get(Opportunity, row.opportunity_id)
    assert float(opp.noi) == 180000.0
    assert opp.cap_rate is None  # the current set's 6.25% is not the pro forma's

    # The current set: an alternate scenario on the same deal, a copy of
    # the built one with the current set's own lines.
    assert len(scenarios) == 2 and scenarios[0].id == main.id
    alt = scenarios[1]
    assert alt.name == "Current (OM)" and alt.is_active is False
    alt_project, alt_rent, alt_taxes = await _lines(session, alt.id)
    assert alt_rent == [("2BR/1BA Rent", 24, 1450.0)]
    assert alt_taxes == [31200.0]  # as typed on the page for the current set
    assert alt_project.opportunity_id == row.opportunity_id  # shows as a variant tab
    assert alt_project.timeline_approved is True
    # Both are calculated.
    assert {c.args[0] for c in compute.await_args_list} == {main.id, alt.id}
    deal = await session.get(Deal, main.deal_id)
    assert deal.name == "Brittany Place"


@pytest.mark.asyncio
async def test_picking_the_current_set_keeps_todays_build_and_adds_the_pro_forma(session):
    org, user, row = await _seed_models(session, recommended=1)
    row_id = row.id
    template = await _template(session, org, user)
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_pick2(om_model="1", build="1", template_id=str(template.id), offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    session.expire_all()
    _row, main, scenarios = await _deal_scenarios(session, row_id)
    assert (await _lines(session, main.id))[1] == [("2BR/1BA Rent", 24, 1450.0)]
    assert [s.name for s in scenarios[1:]] == ["Pro-Forma (OM)"]
    assert (await _lines(session, scenarios[1].id))[2] == [32000.0]


@pytest.mark.asyncio
async def test_step_by_step_parks_the_other_sets_until_setup_finishes(session):
    from app.api.routers.ui_wizards import _om_alternates_after_setup

    _org, user, row = await _seed_models(session)
    row_id, user_id = row.id, user.id
    store: dict = {}
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store,
                       data=_pick2())
    assert resp.status_code == 303, resp.text
    assert resp.headers["location"].endswith("?module=timeline&wizard=1")
    om_result = json.loads(store[f"proforma:{TASK}:om_result"])
    assert om_result["unit_types"][0]["avg_monthly_rent"] == 1563.0  # the picked pro forma
    session.expire_all()
    _row, main, scenarios = await _deal_scenarios(session, row_id)
    assert len(scenarios) == 1  # nothing copied before setup is done
    parked = json.loads(store[f"proforma:scenario:{main.id}:om_alternates"])
    assert [a["name"] for a in parked] == ["Current"]
    assert parked[0]["result"]["unit_types"][0]["avg_monthly_rent"] == 1450.0

    # Deal Setup finished: the parked set becomes an alternate, once.
    from tests.api.test_email_om_review import _FakeRedis

    def _from_url(url, **kwargs):
        return _FakeRedis(store, decode_responses=kwargs.get("decode_responses", False))

    from app.models.org import User

    main, user = await session.get(Scenario, main.id), await session.get(User, user_id)
    with patch("redis.from_url", _from_url), patch.object(
            __import__("app.api.routers.ui_wizards", fromlist=["logger"]).logger, "warning") as warned:
        await _om_alternates_after_setup(session, main, user)
        await _om_alternates_after_setup(session, main, user)
    assert not warned.called, warned.call_args
    await session.commit()
    _row, _main, scenarios = await _deal_scenarios(session, row_id)
    assert [s.name for s in scenarios] == [main.name, "Current (OM)"]
    assert (await _lines(session, scenarios[1].id))[1] == [("2BR/1BA Rent", 24, 1450.0)]


@pytest.mark.asyncio
async def test_joining_an_existing_deal_uses_the_picked_set_and_notes_the_others(session):
    from tests.api.test_om_build import _alder_form, _another_om

    org, user, row = await _seed(session)
    row_id = row.id
    org_id, user_id = org.id, user.id
    template = await _template(session, org, user)
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_form(build="1", template_id=str(template.id), offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    session.expire_all()
    _row, main, _ = await _deal_scenarios(session, row_id)
    main_id, deal_id = main.id, main.deal_id

    second = await _another_om(session, org_id)
    second_id = second.id
    second.om_models = {"recommended": 1, "reason": "", "picked": None, "models": [
        {"n": 1, "name": "Current", "kind": "current", "totals": _TOTALS_1, "checks": _checks(), "notes": []},
        {"n": 2, "name": "Pro-Forma", "kind": "pro forma", "totals": _TOTALS_2, "checks": _checks(), "notes": []},
    ]}
    await session.commit()
    from app.models.org import User

    user = await session.get(User, user_id)
    form = _alder_form(join_deal_id=str(main_id), om_model="1", **{
        "m2.om_unit_1__on": "1", "m2.om_unit_1__name": "1BR/1BA", "m2.om_unit_1__count": "12",
        "m2.om_unit_1__rent": "1400"})
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{second_id}/create-deals", {}, data=form)
    assert resp.status_code == 303, resp.text
    session.expire_all()
    scenarios = list((await session.execute(
        select(Scenario).where(Scenario.deal_id == deal_id))).scalars())
    assert len(scenarios) == 1  # no copy of the whole existing deal
    second = await session.get(InboundEmail, second_id)
    opp = await session.get(Opportunity, second.opportunity_id)
    assert "Other sets of numbers in the OM (not used for this property):" in (opp.notes or "")
    assert "- Pro-Forma: rent $450,000, expenses $40,000, NOI $180,000" in opp.notes


@pytest.mark.asyncio
async def test_the_inbox_board_marks_an_om_with_several_sets(session):
    _org, user, _row = await _seed_models(session)
    resp = await _call(session, user, "GET", "/ui/email-inbox", {})
    assert resp.status_code == 200, resp.text
    assert 'class="job-sub job-sets"' in resp.text and "2 sets" in resp.text


# --- a set that prints only its totals (no expense lines) -------------------


def _totals_only_form(**extra) -> dict:
    """The pro forma prints its total expenses but no expense lines."""
    form = _pick2(**{"field_m2.operating_expenses": "$40,000", **extra})
    for key in [k for k in form if k.startswith("m2.om_expense_")]:
        form.pop(key)
    return form


async def _opex(session, scenario_id):
    from app.models.deal import is_percent_of_income

    project = (await session.execute(select(Project).where(Project.scenario_id == scenario_id))).scalar_one()
    rows = list((await session.execute(
        select(OperatingExpenseLine).where(OperatingExpenseLine.project_id == project.id))).scalars())
    dollars = sum(float(e.annual_amount or 0) for e in rows if not is_percent_of_income(e))
    return rows, dollars, [e for e in rows if is_percent_of_income(e)]


@pytest.mark.asyncio
async def test_a_set_with_only_a_total_goes_in_as_that_total_on_its_alternate(session):
    """Picking the current set: the pro forma, which prints only a total, is
    an alternate whose expenses are that total, not ~$0, and no standard
    management percent is added beside it (the total holds it)."""
    from app.services.proforma_lines import OM_TOTAL_LABEL

    org, user, row = await _seed_models(session, recommended=1, m2_expenses=False)
    row_id = row.id
    template = await _template(session, org, user)
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_totals_only_form(om_model="1", build="1", template_id=str(template.id),
                                                  offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    session.expire_all()
    _row, main, scenarios = await _deal_scenarios(session, row_id)
    assert [s.name for s in scenarios[1:]] == ["Pro-Forma (OM)"]
    rows, dollars, percent = await _opex(session, scenarios[1].id)
    assert dollars == 40000.0 and not percent
    assert [e.notes for e in rows if float(e.annual_amount or 0)] == [OM_TOTAL_LABEL]
    # The current set, with its own line, keeps its line and the standard percent.
    _rows, main_dollars, main_percent = await _opex(session, main.id)
    assert main_dollars == 31200.0 and len(main_percent) == 1


@pytest.mark.asyncio
async def test_picking_a_set_with_only_a_total_puts_that_total_on_the_deal(session):
    org, user, row = await _seed_models(session, m2_expenses=False)
    row_id = row.id
    template = await _template(session, org, user)
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {},
                           data=_totals_only_form(build="1", template_id=str(template.id), offer_date=OFFER))
    assert resp.status_code == 303, resp.text
    session.expire_all()
    _row, main, scenarios = await _deal_scenarios(session, row_id)
    _rows, dollars, percent = await _opex(session, main.id)
    assert dollars == 40000.0 and not percent
    # The current set's alternate has its own line.
    assert (await _opex(session, scenarios[1].id))[1] == 31200.0


@pytest.mark.asyncio
async def test_a_set_with_no_lines_and_no_total_keeps_the_copied_expenses(session):
    """Nothing to go on: the alternate keeps the picked set's expenses
    rather than losing them all."""
    org, user, row = await _seed_models(session, recommended=1, m2_expenses=False)
    row_id = row.id
    template = await _template(session, org, user)
    form = _totals_only_form(om_model="1", build="1", template_id=str(template.id), offer_date=OFFER)
    form.pop("field_m2.operating_expenses")
    with patch("app.api.routers.models.compute_model_cashflows", AsyncMock()):
        resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {}, data=form)
    assert resp.status_code == 303, resp.text
    session.expire_all()
    _row, _main, scenarios = await _deal_scenarios(session, row_id)
    assert (await _lines(session, scenarios[1].id))[2] == [31200.0]


def test_unticking_every_line_is_not_the_same_as_having_none():
    from app.api.routers.email_ingest import _om_line_result

    units = {"m2.om_unit_1__on": "1", "m2.om_unit_1__name": "2BR", "m2.om_unit_1__count": "4",
             "m2.om_unit_1__rent": "1500", "field_m2.operating_expenses": "$40,000"}
    unticked = _om_line_result({**units, "m2.om_expense_1__label": "Taxes",
                                "m2.om_expense_1__amount": "9000"}, "m2.")
    assert unticked["expense_lines"] == []
    total_only = _om_line_result(units, "m2.")
    assert [(e["original_label"], e["annual_amount"]) for e in total_only["expense_lines"]] == [
        ("Total operating expenses (as the OM prints it)", 40000.0)]
    nothing = _om_line_result({k: v for k, v in units.items() if not k.startswith("field_")}, "m2.")
    assert nothing["expense_lines"] is None


@pytest.mark.asyncio
async def test_the_review_page_says_a_set_prints_only_a_total(session):
    _org, user, row = await _seed_models(session, m2_expenses=False)
    resp = await _call(session, user, "GET", f"/ui/deals/email/{row.id}/review", {})
    assert resp.status_code == 200, resp.text
    assert ("This set prints only a total, $40,000, and no expense lines. The deal takes that "
            "total as one expense line, so its NOI is the set&#39;s.") in resp.text
    # The ticked count can be told which rows are the shown set's.
    assert '<span id="om-ticked-of">' in resp.text


# --- a parked set that fails to copy stays parked ---------------------------


@pytest.mark.asyncio
async def test_a_failed_copy_keeps_the_parked_sets_and_says_so(session):
    from app.api.routers.ui_wizards import _om_alternates_after_setup
    from app.models.org import User
    from tests.api.test_email_om_review import _FakeRedis

    _org, user, row = await _seed_models(session)
    row_id, user_id = row.id, user.id
    store: dict = {}
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", store, data=_pick2())
    assert resp.status_code == 303, resp.text
    session.expire_all()
    _row, main, _ = await _deal_scenarios(session, row_id)
    key = f"proforma:scenario:{main.id}:om_alternates"
    assert key in store

    def _from_url(url, **kwargs):
        return _FakeRedis(store, decode_responses=kwargs.get("decode_responses", False))

    main, user = await session.get(Scenario, main.id), await session.get(User, user_id)
    with patch("redis.from_url", _from_url), patch(
            "app.services.om_build.make_alternates", AsyncMock(side_effect=RuntimeError("boom"))):
        assert await _om_alternates_after_setup(session, main, user) is False
    assert key in store  # not lost: the next Deal Setup tries again
    await session.commit()
    _row, _main, scenarios = await _deal_scenarios(session, row_id)
    assert len(scenarios) == 1

    with patch("redis.from_url", _from_url):
        assert await _om_alternates_after_setup(session, main, user) is True
    assert key not in store
    await session.commit()
    _row, _main, scenarios = await _deal_scenarios(session, row_id)
    assert [s.name for s in scenarios[1:]] == ["Current (OM)"]


@pytest.mark.asyncio
async def test_the_builder_says_when_the_other_sets_were_not_made(session):
    from app.models.org import User

    _org, user, row = await _seed_models(session)
    row_id, user_id = row.id, user.id
    resp = await _call(session, user, "POST", f"/ui/deals/email/{row.id}/create-deals", {}, data=_pick2())
    assert resp.status_code == 303, resp.text
    session.expire_all()
    _row, main, _ = await _deal_scenarios(session, row_id)
    user = await session.get(User, user_id)
    project = (await session.execute(select(Project).where(Project.scenario_id == main.id))).scalar_one()
    # The note survives the builder adding the property to the address.
    resp = await _call(session, user, "GET", f"/models/{main.id}/builder?module=property&om_alternates=failed", {})
    assert resp.status_code == 302 and resp.headers["location"].endswith("&om_alternates=failed")
    resp = await _call(session, user, "GET",
                       f"/models/{main.id}/builder?module=timeline&project={project.id}&om_alternates=failed", {})
    assert resp.status_code == 200, resp.text
    assert 'data-testid="om-alternates-failed"' in resp.text
    resp = await _call(session, user, "GET", f"/models/{main.id}/builder?module=timeline&project={project.id}", {})
    assert 'data-testid="om-alternates-failed"' not in resp.text
