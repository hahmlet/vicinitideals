"""Steph's two rulings on the Excel export (2026-12-21, FOLLOWUPS 19).

(b) IRR timing, "monthly, like the site": Combined Levered and Combined
    Unlevered IRR are both XIRR over the monthly series on Underwriting
    Cash Flow, so on a deal with debt each is the engine's own figure.
(c) Pro Forma basis, "stabilized year": every Underwriting Pro Forma line is
    a normal stabilized full year on one basis, so a deal still under
    construction in its first calendar year shows a full year of rent *with*
    its vacancy, and Stabilized Y1 NOI is the app's Stabilized NOI.

Both are checked without a recalc backend: pyxirr is Excel's XIRR, and the
Pro Forma's formulas are plain arithmetic (``evaluate_cell``). Where a
backend exists the IRR cells are also recalculated.
"""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.exporters.investor_export import (
    _aggregate_scenario_annual,
    _load_all,
    export_investor_workbook,
)
from app.models.deal import ProjectType
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org
from tests.exporters._parity_helpers import (
    RecalcUnavailableError,
    evaluate_cell,
    find_label_row,
    monthly_xirr,
    read_named_value,
    recalc_workbook,
)
from tests.exporters._parity_seeds import seed_levered_acquisition

pytestmark = pytest.mark.asyncio

PF = "Underwriting Pro Forma"


# ── (b) both IRRs are the site's monthly figures ────────────────────────────


async def test_levered_and_unlevered_irr_are_the_engines_monthly_figures(
    session: AsyncSession, tmp_path: Path,
) -> None:
    scenario = await seed_levered_acquisition(session, name="Monthly IRR")
    ctx = await _load_all(session, scenario.id)
    (outputs,) = ctx["outputs"].values()
    site_levered = float(ctx["rollup_summary"]["totals"]["combined_irr_pct"])
    site_unlevered = float(outputs.project_irr_unlevered)
    # A deal with debt: the two returns differ, and the levered one is the
    # number the site shows (the scenario rollup is the project's own).
    assert site_levered == pytest.approx(float(outputs.project_irr_levered))
    assert site_levered - site_unlevered > 1.0, (site_levered, site_unlevered)

    for profile in ("internal", "lender"):
        blob = await export_investor_workbook(scenario.id, session, profile=profile)
        wb = load_workbook(BytesIO(blob))
        cells = {"s_combined_irr": "levered", "s_combined_unlevered_irr": "unlevered"}
        if profile == "internal":
            cells["s_returns_combined_irr"] = "levered"
        for name, which in cells.items():
            sheet, ref = next(iter(wb.defined_names[name].destinations))
            formula = wb[sheet][ref.replace("$", "")].value
            assert formula.startswith(
                f"=IFERROR(XIRR(r_uw_cf_monthly_{which},r_uw_cf_monthly_dates),"
            ), (profile, name, formula)
        # XIRR over the workbook's own monthly flows gives the site's figures.
        assert monthly_xirr(wb, "r_uw_cf_monthly_levered") * 100 == pytest.approx(
            site_levered, abs=0.0001)
        assert monthly_xirr(wb, "r_uw_cf_monthly_unlevered") * 100 == pytest.approx(
            site_unlevered, abs=0.0001)

    path = tmp_path / "wb.xlsx"
    path.write_bytes(await export_investor_workbook(scenario.id, session))
    try:
        recalc_workbook(path)
    except RecalcUnavailableError as exc:
        pytest.skip(f"no recalc backend: {exc}")
    for name, site in (("s_combined_irr", site_levered),
                       ("s_returns_combined_irr", site_levered),
                       ("s_combined_unlevered_irr", site_unlevered)):
        assert float(read_named_value(path, name)) * 100 == pytest.approx(site, abs=0.01), name


@pytest.mark.parametrize("construction", [False, True], ids=["acquisition", "construction"])
async def test_levered_irr_matches_the_site_after_the_waterfall_runs(
    session: AsyncSession, construction: bool,
) -> None:
    """Calculate runs the waterfall after the cash flow, and on a one-property
    deal it rewrites the stored Equity Required (its LP + GP calls). The site
    keeps showing the compute's own IRR, so the workbook's equity series must
    still be priced on the compute's Equity Required: before the fix the
    Excel IRR was 0.4 bp (acquisition) and 25 bp (construction) low."""
    from app.engines.waterfall import compute_waterfall

    scenario = await seed_levered_acquisition(session, name="IRR after waterfall")
    if construction:
        ctx = await _load_all(session, scenario.id)
        (inputs,) = ctx["operational_inputs"].values()
        scenario.project_type = ProjectType.new_construction
        inputs.entitlement_months, inputs.construction_months, inputs.lease_up_months = 2, 14, 6
        await session.commit()
        await compute_cash_flows(scenario.id, session)
        await session.commit()
    before = (await _load_all(session, scenario.id))["outputs"]
    (equity_before,) = (o.equity_required for o in before.values())
    await compute_waterfall(scenario.id, session)
    await session.commit()

    ctx = await _load_all(session, scenario.id)
    (outputs,) = ctx["outputs"].values()
    assert outputs.equity_required != equity_before, "the waterfall must rewrite it"
    site = float(ctx["rollup_summary"]["totals"]["combined_irr_pct"])
    assert site == pytest.approx(float(outputs.project_irr_levered))
    wb = load_workbook(BytesIO(await export_investor_workbook(scenario.id, session)))
    assert monthly_xirr(wb, "r_uw_cf_monthly_levered") * 100 == pytest.approx(site, abs=0.0001)


# ── (c) the Pro Forma is the stabilized year ────────────────────────────────


async def _construction_deal(session: AsyncSession):
    """The standard seed as new construction: 2 months of entitlement, 14
    of construction and 6 of lease-up, so calendar Y1 is all construction
    and the first stabilized month is month 23. The legacy per-deal tax,
    insurance and cost-per-unit settings are zeroed so every expense is a
    line (test_proforma_matches_app covers the settings). The 8% management
    setting stays on."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Stabilized Pro Forma")
    scenario, inputs, _stream, _opex = await seed_deal_model_with_financials(session, opp, user)
    scenario.project_type = ProjectType.new_construction
    inputs.entitlement_months, inputs.construction_months, inputs.lease_up_months = 2, 14, 6
    inputs.property_tax_annual = inputs.insurance_annual = Decimal(0)
    inputs.opex_per_unit_annual = Decimal(0)
    await session.commit()
    await compute_cash_flows(scenario.id, session)
    await session.commit()
    return scenario


async def test_pro_forma_lines_are_the_stabilized_year(session: AsyncSession) -> None:
    scenario = await _construction_deal(session)
    ctx = await _load_all(session, scenario.id)
    (outputs,) = ctx["outputs"].values()
    (rows,) = ctx["cash_flows"].values()
    first_stab = next(cf for cf in rows if str(getattr(cf.period_type, "value", cf.period_type)) == "stabilized")
    assert first_stab.period == 23
    calendar = _aggregate_scenario_annual(ctx["cash_flows"])
    assert calendar[1]["gross_revenue"] == 0, "calendar Y1 must be all construction"

    wb = load_workbook(BytesIO(await export_investor_workbook(scenario.id, session)))
    ws = wb[PF]
    assert "Stabilized" in ws.cell(1, 1).value
    assert ws.cell(2, 4).value == "Stabilized Y1"

    def y1(label: str) -> float:
        row = find_label_row(ws, label, col=2, exact=True)
        assert row is not None, label
        return float(evaluate_cell(wb, PF, f"D{row}") or 0)

    gross, vacancy = y1("Gross Revenue"), y1("Vacancy Loss")
    egi, opex, capex, noi = (y1(t) for t in (
        "Effective Gross Income", "Operating Expenses", "CapEx Reserve", "NOI"))

    # Every line is the engine's first stabilized month x 12, to the dollar.
    def month(field: str) -> float:
        return float(getattr(first_stab, field)) * 12

    assert gross == pytest.approx(month("gross_revenue"), abs=1)
    assert vacancy < 0, "a full year of rent carries its vacancy"
    assert -vacancy == pytest.approx(month("vacancy_loss"), abs=1)
    assert -vacancy == pytest.approx(0.05 * gross, abs=1)  # 95% occupied
    assert egi == pytest.approx(month("effective_gross_income"), abs=1)
    assert opex == pytest.approx(month("operating_expenses"), abs=1)
    assert capex == pytest.approx(month("capex_reserve"), abs=1)
    assert capex > 0
    # ... so the NOI is the app's Stabilized NOI.
    assert noi == pytest.approx(float(outputs.noi_stabilized), abs=1)
    check = find_label_row(ws, "Check: sheet matches the app", col=2, exact=True)
    assert evaluate_cell(wb, PF, f"D{check}") == "OK"
    # The Underwriting Summary's stabilized NOI reads it.
    assert float(evaluate_cell(wb, "Underwriting Summary", _named_ref(wb, "s_combined_noi"))) == (
        pytest.approx(float(outputs.noi_stabilized), abs=1))

    # Later years are the same lines one stabilized year on.
    row = find_label_row(ws, "NOI", col=2, exact=True)
    y2 = float(evaluate_cell(wb, PF, f"E{row}"))
    y2_month = next(cf for cf in rows if cf.period == 35)
    assert y2 == pytest.approx(float(y2_month.noi) * 12, abs=1)


def _named_ref(wb, name: str) -> str:
    _sheet, ref = next(iter(wb.defined_names[name].destinations))
    return ref.replace("$", "")
