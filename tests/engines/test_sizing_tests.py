"""How a lender tests the size of a loan (FOLLOWUPS 285 slice 3).

A lender may test coverage on a level paying-down payment at its own sizing
rate (the loan's rate plus the yearly fees it counts plus an add-on) even
while the loan pays interest only, and may value the property at a typed
appraisal, no higher than what was paid. Those settings move the TESTS, never
the payments. No settings = nothing changes.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.sizing_tests import (
    SizingTests,
    level_payment_factor,
    property_value,
    sizing_rate_pct,
    read_sizing_tests,
)
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure rules ───────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_settings_are_read_and_nonsense_dropped() -> None:
    assert read_sizing_tests({}) is None
    assert read_sizing_tests({"sizing_tests": {}}) is None
    assert read_sizing_tests({"sizing_tests": {
        "payment": "weekly", "appraised_value": -1, "value_cap": "a guess"}}) is None
    # The paydown years and the rate add-on belong to the test payment.
    assert read_sizing_tests({"sizing_tests": {"amort_years": 35, "rate_addon_pct": 0.5}}) is None
    tests = read_sizing_tests({"sizing_tests": {
        "payment": "amortizing", "amort_years": "35", "rate_addon_pct": 0.25,
        "appraised_value": "41500000", "value_cap": "purchase_price",
    }})
    assert tests == SizingTests(
        payment="amortizing", amort_years=35, rate_addon_pct=D("0.25"),
        appraised_value=D("41500000"), value_cap="purchase_price",
    )
    assert tests.as_dict() == {
        "payment": "amortizing", "amort_years": 35, "rate_addon_pct": 0.25,
        "appraised_value": 41500000.0, "value_cap": "purchase_price",
    }
    assert read_sizing_tests({"sizing_tests": {"appraised_value": 5}}).as_dict() == {
        "appraised_value": 5.0}
    # The cost add-on belongs to the purchase-price cap.
    assert read_sizing_tests({"sizing_tests": {
        "value_cap": "purchase_price", "value_cap_addon_pct": 4}}).as_dict() == {
        "value_cap": "purchase_price", "value_cap_addon_pct": 4.0}
    assert read_sizing_tests({"sizing_tests": {
        "value_cap": "all_costs", "value_cap_addon_pct": 4}}).as_dict() == {"value_cap": "all_costs"}


@pytest.mark.unit
def test_level_payment_and_sizing_rate() -> None:
    # $1 at 6% over 30 years: the familiar 0.5996% a month.
    assert abs(level_payment_factor(D("6"), 30) - D("0.00599550525")) < D("0.0000000001")
    assert level_payment_factor(D("0"), 10) == D("1") / D("120")
    tests = SizingTests(payment="amortizing", rate_addon_pct=D("0.25"))
    # Loan rate + the yearly fees the lender counts + the add-on.
    assert sizing_rate_pct(tests, 5.0, D("0.67")) == D("5.92")
    assert sizing_rate_pct(SizingTests(payment="amortizing"), "5.5", None) == D("5.5")


@pytest.mark.unit
def test_property_value_is_the_appraisal_capped_at_cost() -> None:
    figures = {"cap_rate_value": D("12000000"), "purchase_price": D("9500000"),
               "all_costs": D("11000000")}
    assert property_value(SizingTests(), **figures) == (D("12000000"), "cap_rate")
    assert property_value(SizingTests(appraised_value=D("10000000")), **figures) == (
        D("10000000"), "appraised")
    # Lesser of the appraisal and what was paid.
    assert property_value(
        SizingTests(appraised_value=D("10000000"), value_cap="purchase_price"), **figures
    ) == (D("9500000"), "purchase_price")
    # ... plus closing costs and fees counted at 4% of the price.
    assert property_value(
        SizingTests(appraised_value=D("10000000"), value_cap="purchase_price",
                    value_cap_addon_pct=D("4")), **figures
    ) == (D("9880000"), "purchase_price")
    # The appraisal is already the lower: it stands.
    assert property_value(
        SizingTests(appraised_value=D("9000000"), value_cap="all_costs"), **figures
    ) == (D("9000000"), "appraised")
    # No appraisal: the cap-rate value, no higher than all costs.
    assert property_value(SizingTests(value_cap="all_costs"), **figures) == (
        D("11000000"), "all_costs")
    # Nothing to value on, and no cost entered: no value.
    assert property_value(
        SizingTests(value_cap="purchase_price"), cap_rate_value=None,
        purchase_price=D("0"), all_costs=D("0"),
    ) == (None, "")


# ── Full compute ─────────────────────────────────────────────────────────────

_PI = [{"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
        "rate_pct": 6.0, "amort_term_years": 30}]
_IO = [{"label": "IO", "carry_type": "io_only", "duration": {"type": "remainder"},
        "rate_pct": 6.0}]


async def _seed(session: AsyncSession, source_extra: dict, mode: str = "dual_constraint",
                schedule: list | None = None, purchase: str | None = None) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Sizing tests")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = mode
    loan = CapitalModule(
        scenario_id=deal_model.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "3000000", "interest_rate_pct": 6.0, "amort_term_years": 30,
                "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill",
                "dscr_min": 1.20, "ltv_pct": 100, **source_extra},
        carry={"schedule": schedule or _PI},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("3000000"), phase="acquisition", cost_category="hard"))
    if purchase:
        session.add(UseLine(project_id=project.id, label="Purchase Price",
                            amount=D(purchase), phase="acquisition",
                            cost_category="acquisition"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                     amount=D("3000000")))
    await session.flush()
    deal_id, loan_id = deal_model.id, loan.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    return dict((await session.get(CapitalModule, loan_id)).source)


def _allowed(summary: dict, rate: str, years: int) -> D:
    """What coverage allows on the level payment at ``rate`` over ``years``."""
    return (D(summary["noi"]) / D(str(summary["dscr_min"])) / D("12")
            / level_payment_factor(D(rate), years))


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.parametrize("mode", ["dscr_capped", "dual_constraint"])
async def test_coverage_is_tested_on_the_lenders_payment(session: AsyncSession, mode: str) -> None:
    plain = await _seed(session, {}, mode)
    longer = await _seed(session, {"sizing_tests": {"payment": "amortizing", "amort_years": 35}}, mode)
    assert "sizing_summary" not in plain
    summary = longer["sizing_summary"]
    assert summary["test_payment"] == "amortizing"
    assert summary["test_rate_pct"] == 6.0 and summary["test_amort_years"] == 35
    assert abs(D(summary["dscr"]) - _allowed(summary, "6", 35)) <= 1
    # A 35-year test payment is lighter than the 30-year one: a larger loan.
    assert summary["binding"] == "dscr"
    assert D(str(longer["amount"])) == D(summary["dscr"])
    assert D(str(longer["amount"])) > D(str(plain["amount"])) > 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_counted_fees_and_the_add_on_are_inside_the_test_rate(session: AsyncSession) -> None:
    fees = [{"label": "Guaranty", "rate_pct": 0.5, "basis": "outstanding",
             "counts_in_coverage": True},
            {"label": "Trustee", "rate_pct": 0.1, "basis": "outstanding",
             "counts_in_coverage": False}]
    loan = await _seed(session, {
        "annual_fees": fees,
        "sizing_tests": {"payment": "amortizing", "rate_addon_pct": 0.25},
    })
    summary = loan["sizing_summary"]
    # 6% + the counted 0.5% + 0.25%; the uncounted trustee fee stays out.
    assert summary["test_rate_pct"] == 6.75 and summary["test_amort_years"] == 30
    assert abs(D(summary["dscr"]) - _allowed(summary, "6.75", 30)) <= 1
    assert D(str(loan["amount"])) == D(summary["dscr"])


@pytest.mark.asyncio
@pytest.mark.integration
async def test_an_interest_only_year_is_tested_as_if_it_paid_down(session: AsyncSession) -> None:
    every = {"dscr_test": "every_year"}
    as_paid = await _seed(session, dict(every), schedule=_IO)
    tested = await _seed(
        session, {**every, "sizing_tests": {"payment": "amortizing"}}, schedule=_IO,
    )
    # The loan still pays interest only; only the test is on the larger payment.
    assert 0 < D(str(tested["amount"])) < D(str(as_paid["amount"]))
    bind = next(r for r in tested["coverage_by_year"] if r["year"] == tested["dscr_binding_year"])
    expected = D(bind["noi"]) / D("1.2") / D("12") / level_payment_factor(D("6"), 30)
    assert abs(D(str(tested["amount"])) - expected) < 25
    # Paid coverage in that year is above the floor: the cash payment is lighter.
    assert D(bind["dscr"]) > D("1.25")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_loan_to_value_uses_the_appraisal_capped_at_the_price(session: AsyncSession) -> None:
    appraised = await _seed(session, {
        "ltv_pct": 70, "sizing_tests": {"appraised_value": 1000000},
    }, purchase="900000")
    s = appraised["sizing_summary"]
    assert (s["value"], s["value_basis"], s["ltv"]) == ("1000000", "appraised", "700000")
    assert s["binding"] == "ltv" and appraised["amount"] == "700000"
    assert s["test_payment"] == "as_paid" and "test_rate_pct" not in s

    capped = await _seed(session, {
        "ltv_pct": 70,
        "sizing_tests": {"appraised_value": 1000000, "value_cap": "purchase_price"},
    }, purchase="900000")
    s = capped["sizing_summary"]
    assert (s["value"], s["value_basis"], s["ltv"]) == ("900000", "purchase_price", "630000")
    assert capped["amount"] == "630000" and capped["binding_constraint"] == "ltv"
    assert "value_addon_pct" not in s

    with_costs = await _seed(session, {
        "ltv_pct": 70,
        "sizing_tests": {"appraised_value": 1000000, "value_cap": "purchase_price",
                         "value_cap_addon_pct": 4},
    }, purchase="900000")
    s = with_costs["sizing_summary"]
    # $900,000 plus 4% for closing costs and fees = $936,000; 70% of it.
    assert (s["value"], s["value_basis"], s["value_addon_pct"]) == ("936000", "purchase_price", 4.0)
    assert with_costs["amount"] == "655200"


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.parametrize("mode", ["gap_fill", "dscr_capped", "dual_constraint"])
async def test_empty_settings_change_nothing(session: AsyncSession, mode: str) -> None:
    plain = await _seed(session, {}, mode)
    empty = await _seed(session, {"sizing_tests": {}}, mode)
    assert empty["amount"] == plain["amount"] and "sizing_summary" not in empty
