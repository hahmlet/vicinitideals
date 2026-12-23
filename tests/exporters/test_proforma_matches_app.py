"""The Excel Pro Forma's NOI is the app's (FOLLOWUPS 280).

The parity tests ran with the management percent at 0 and no negative line, so
they missed that the sheet left both out. These evaluate the sheet's formulas
here, so they run on machines without LibreOffice.

The sheet is on the stabilized-year basis (Steph 12-21), so its NOI is the
app's stabilized years to the dollar, Stabilized Y1 = the app's Stabilized NOI.
"""

from __future__ import annotations

from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.engines.cashflow import compute_cash_flows
from app.exporters.investor_export import (
    _aggregate_scenario_annual,
    _load_all,
    _stabilized_annual,
    export_investor_workbook,
)
from app.models.deal import IncomeStream, OperatingExpenseLine, OperationalInputs
from app.models.project import Project
from app.services.management_fee import settle
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org
from tests.exporters._parity_helpers import evaluate_cell, find_label_row

pytestmark = pytest.mark.asyncio

PF = "Underwriting Pro Forma"


async def _deal(session):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user)
    scen, inputs, _stream, opex = await seed_deal_model_with_financials(session, opp, user)
    inputs.property_tax_annual = inputs.insurance_annual = inputs.opex_per_unit_annual = Decimal(0)
    project = (await session.execute(select(Project).where(Project.scenario_id == scen.id))).scalar_one()
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Gap Adjustment — OpEx", annual_amount=Decimal(-7000),
        escalation_rate_pct_annual=Decimal(3), active_in_phases=["lease_up", "stabilized"]))
    return scen, project, inputs, opex


async def _check(session, scen):
    await session.commit()
    sid = scen.id
    await compute_cash_flows(sid, session)
    await session.commit()
    ctx = await _load_all(session, sid)
    stab = _stabilized_annual(ctx["cash_flows"], [0, 1, 2, 3, 4])
    wb = load_workbook(BytesIO(await export_investor_workbook(sid, session)))
    ws = wb[PF]
    noi, app, check = (find_label_row(ws, t, col=2, exact=True)
                       for t in ("NOI", "NOI in the app", "Check: sheet matches the app"))
    assert abs(float(evaluate_cell(wb, PF, f"D{noi}"))
               - float(next(iter(ctx["outputs"].values())).noi_stabilized)) < 1
    for col, year in (("D", 1), ("E", 2), ("F", 3), ("G", 4)):
        sheet, engine = float(evaluate_cell(wb, PF, f"{col}{noi}")), float(stab[year]["noi"])
        assert abs(sheet - engine) < 1, (year, sheet, engine)
        assert abs(evaluate_cell(wb, PF, f"{col}{app}") - engine) < 1
        assert evaluate_cell(wb, PF, f"{col}{check}") == "OK"
    assert wb["Cover"].cell(find_label_row(wb["Cover"], "DSCR (combined)", col=1), 2).value == "=s_combined_dscr"
    return wb, ws, noi, check


async def test_standard_percent_line_and_a_negative_line(session):
    scen, project, _inputs, opex = await _deal(session)
    await session.delete(opex)
    await settle(session, project.id, "4.0")
    wb, ws, noi, check = await _check(session, scen)
    fee = find_label_row(ws, "Property Management", col=2)
    egi = find_label_row(ws, "Effective Gross Income", col=2)
    assert evaluate_cell(wb, PF, f"E{fee}") == pytest.approx(0.04 * evaluate_cell(wb, PF, f"E{egi}"))
    assert wb.defined_names["s_opex_property_management_pct"] is not None
    assert find_label_row(ws, "Gap Adjustment — OpEx", col=2)

    # And the check speaks up when the sheet drifts from the app.
    ws[f"E{noi}"].value = evaluate_cell(wb, PF, f"E{noi}") * 1.05
    assert evaluate_cell(wb, PF, f"E{check}", fresh=True) == "CHECK"


async def test_an_older_deal_shows_its_hidden_percent(session):
    scen, _project, inputs, _opex = await _deal(session)
    assert inputs.mgmt_fee_pct == 8  # on top of its own $8,640 line
    _wb, ws, *_ = await _check(session, scen)
    assert find_label_row(ws, "Property Management (% of income, deal setting)", col=2)


async def test_two_projects_each_pay_on_their_own_rent(session):
    scen, project, _inputs, opex = await _deal(session)
    await session.delete(opex)
    await settle(session, project.id, "4.0")
    second = Project(scenario_id=scen.id, opportunity_id=project.opportunity_id, name="Second")
    session.add(second)
    await session.flush()
    session.add_all([
        OperationalInputs(project_id=second.id, unit_count_new=4, expense_growth_rate_pct_annual=Decimal(3)),
        IncomeStream(project_id=second.id, stream_type="residential_rent", label="Cottage", unit_count=4,
                     amount_per_unit_monthly=Decimal(1000), stabilized_occupancy_pct=Decimal(95),
                     escalation_rate_pct_annual=Decimal(3), active_in_phases=["lease_up", "stabilized"])])
    await settle(session, second.id, "10")
    await session.commit()
    sid = scen.id
    await compute_cash_flows(sid, session)
    await session.commit()
    wb = load_workbook(BytesIO(await export_investor_workbook(sid, session)))
    ws = wb[PF]
    fees = [r for r in range(1, 60) if "Property Management" in str(ws.cell(r, 2).value)]
    paid = [evaluate_cell(wb, PF, f"E{r}") for r in fees]
    rent = {1: 8 * 1450 * 12 * 1.03, 2: 4 * 1000 * 12 * 1.03}
    vacancy = evaluate_cell(wb, PF, f"E{find_label_row(ws, 'Effective Gross Income', col=2)}") / sum(rent.values())
    assert paid == pytest.approx([rent[1] * vacancy * 0.04, rent[2] * vacancy * 0.10])


async def test_a_typed_noi_ignores_expense_lines_as_the_app_does(session):
    scen, project, inputs, _opex = await _deal(session)
    scen.income_mode, inputs.noi_stabilized_input = "noi", Decimal(90000)
    await settle(session, project.id, "4.0")
    await session.commit()
    sid = scen.id
    await compute_cash_flows(sid, session)
    await session.commit()
    annual = _aggregate_scenario_annual((await _load_all(session, sid))["cash_flows"])
    ws = load_workbook(BytesIO(await export_investor_workbook(sid, session)))[PF]
    opex = find_label_row(ws, "Operating Expenses", col=2, exact=True)
    assert "Property Management" not in str([ws.cell(r, 2).value for r in range(1, opex)])
    assert float(ws.cell(opex, 4).value or 0) == pytest.approx(float(annual[1]["operating_expenses"]))
