"""A lender's own NOI for sizing a loan (FOLLOWUPS 285 slice 2).

A lender sizes on its underwriting of the property: vacancy and management
fee floors, a replacement reserve per unit, property tax at its own figure.
The loan is sized and tested on that NOI; the deal's cash flow and reported
NOI stay on the pro forma. No settings = nothing changes.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import _lender_noi_by_period, compute_cash_flows
from app.engines.underwriting_noi import (
    DealFigures,
    UnderwritingTerms,
    terms_from_source,
    underwrite,
)
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import OperationalOutputs
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal

DEAL = DealFigures(
    rent_potential=D("1000000"), rent_collected=D("970000"),  # 3% vacancy
    other_income=D("50000"), management=D("20000"),
    reserve_in_noi=D("10000"), property_tax=D("0"), units=D("100"),
)


# ── Pure bridge ──────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_settings_are_read_and_nonsense_dropped() -> None:
    assert terms_from_source({}) is None
    assert terms_from_source({"underwriting": {}}) is None
    assert terms_from_source({"underwriting": {"vacancy_floor_pct": 0, "noi_override_annual": -5,
                                               "management_fee_floor_pct": "abc"}}) is None
    terms = terms_from_source({"underwriting": {
        "vacancy_floor_pct": "5", "management_fee_floor_pct": 3.5,
        "replacement_reserve_per_unit": 300, "property_tax_annual": 0,
        "other_deduction_annual": "", "noi_override_annual": None,
    }})
    assert terms == UnderwritingTerms(
        vacancy_floor_pct=D("5"), management_fee_floor_pct=D("3.5"),
        replacement_reserve_per_unit=D("300"), property_tax_annual=D("0"),
    )
    assert terms.as_dict() == {"vacancy_floor_pct": 5.0, "management_fee_floor_pct": 3.5,
                               "replacement_reserve_per_unit": 300.0, "property_tax_annual": 0.0}


@pytest.mark.unit
def test_each_floor_lowers_noi_by_what_the_deal_is_short() -> None:
    terms = UnderwritingTerms(
        vacancy_floor_pct=D("5"), management_fee_floor_pct=D("3"),
        replacement_reserve_per_unit=D("300"), property_tax_annual=D("85000"),
        other_deduction_annual=D("4000"),
    )
    out = underwrite(D("600000"), terms, DEAL)
    rows = {r["label"]: r["amount"] for r in out["rows"]}
    # Vacancy 3% -> 5% of $1,000,000 rent.
    assert rows["Vacancy raised to 5% of rent"] == -20000.0
    # 3% of ($970,000 - $20,000 + $50,000) = $30,000 against $20,000 in the deal.
    assert rows["Management fee raised to 3% of income"] == -10000.0
    # $300 x 100 units against $10,000 already taken.
    assert rows["Replacement reserve at $300 a unit"] == -20000.0
    assert rows["Property tax at the lender's figure"] == -85000.0
    assert rows["Other lender adjustment"] == -4000.0
    assert out["pro_forma_noi"] == 600000.0
    assert out["adjustment_annual"] == -139000.0
    assert out["underwritten_noi"] == 461000.0


@pytest.mark.unit
def test_a_floor_the_deal_already_meets_changes_nothing() -> None:
    terms = UnderwritingTerms(
        vacancy_floor_pct=D("2"), management_fee_floor_pct=D("1"),
        replacement_reserve_per_unit=D("100"), property_tax_annual=D("0"),
    )
    out = underwrite(D("600000"), terms, DEAL)
    assert out["rows"] == [] and out["underwritten_noi"] == 600000.0


@pytest.mark.unit
def test_the_lenders_own_noi_replaces_everything() -> None:
    terms = UnderwritingTerms(vacancy_floor_pct=D("10"), noi_override_annual=D("540000"))
    out = underwrite(D("600000"), terms, DEAL)
    assert out["rows"] == [{"label": "Lender's own NOI used instead", "amount": -60000.0}]
    assert out["underwritten_noi"] == 540000.0


@pytest.mark.unit
def test_projected_noi_moves_by_the_adjustment_grown_like_expenses() -> None:
    class _Inputs:
        expense_growth_rate_pct_annual = D("3")

    noi = [D("10000")] * 25
    moved = _lender_noi_by_period(noi, -12000.0, _Inputs())
    assert moved[0] == D("9000") and moved[1] == D("9000")   # growth starts after month 1
    assert D("8969") < moved[13] < D("8971")      # 3% more deduction a year later
    assert _lender_noi_by_period(noi, 0, _Inputs()) is noi
    assert _lender_noi_by_period(None, -12000.0, _Inputs()) is None


# ── Full compute ─────────────────────────────────────────────────────────────

async def _seed(session: AsyncSession, source_extra: dict, mode: str = "dscr_capped",
                passes: int = 1):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Lender NOI")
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
                "dscr_min": 1.20, **source_extra},
        carry={"schedule": [{"label": "PI", "carry_type": "pi",
                             "duration": {"type": "remainder"}, "rate_pct": 6.0,
                             "amort_term_years": 30}]},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("3000000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                     amount=D("3000000")))
    await session.flush()
    deal_id, loan_id = deal_model.id, loan.id
    for _ in range(passes):
        await compute_cash_flows(deal_id, session)
        await session.commit()
        session.expire_all()
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == deal_id)
    )).scalars().first()
    noi = D(str(out.noi_stabilized))
    return dict((await session.get(CapitalModule, loan_id)).source), noi


UW = {"underwriting": {"vacancy_floor_pct": 10, "replacement_reserve_per_unit": 300,
                       "property_tax_annual": 6000}}
# The seeded deal: 8 units x $1,450 at 95% occupied, no property tax line.


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.parametrize("mode", ["dscr_capped", "dual_constraint"])
async def test_the_loan_is_sized_on_the_lenders_noi(session: AsyncSession, mode: str) -> None:
    extra = {"ltv_pct": 100} if mode == "dual_constraint" else {}
    plain, noi_plain = await _seed(session, dict(extra), mode)
    lender, noi_lender = await _seed(session, {**extra, **UW}, mode)
    assert "underwriting_noi" not in plain
    bridge = lender["underwriting_noi"]
    labels = [r["label"] for r in bridge["rows"]]
    assert labels == ["Vacancy raised to 10% of rent", "Replacement reserve at $300 a unit",
                      "Property tax at the lender's figure"]
    # 139,200 rent x (10% - 5%); 8 units x $300; the lender's $6,000 of tax.
    assert [r["amount"] for r in bridge["rows"]] == [-6960.0, -2400.0, -6000.0]
    assert abs(bridge["pro_forma_noi"] + sum(r["amount"] for r in bridge["rows"])
               - bridge["underwritten_noi"]) < 0.02
    # Same coverage floor on a lower NOI: the loan falls in the same proportion.
    p0, p1 = D(str(plain["amount"])), D(str(lender["amount"]))
    assert 0 < p1 < p0
    ratio = D(str(bridge["underwritten_noi"])) / D(str(bridge["pro_forma_noi"]))
    assert abs(p1 / p0 - ratio) < D("0.0005")
    # The deal's own NOI is untouched: only the loan's sizing moved.
    assert noi_lender == noi_plain


@pytest.mark.asyncio
@pytest.mark.integration
async def test_every_year_test_runs_on_the_lenders_noi(session: AsyncSession) -> None:
    plain, _ = await _seed(session, {"dscr_test": "every_year"})
    lender, _ = await _seed(session, {"dscr_test": "every_year", **UW})
    assert 0 < D(str(lender["amount"])) < D(str(plain["amount"]))
    # The coverage table shows the NOI that was tested: the lender's.
    y_plain = {r["year"]: D(r["noi"]) for r in plain["coverage_by_year"]}
    y_lender = {r["year"]: D(r["noi"]) for r in lender["coverage_by_year"]}
    assert all(y_lender[y] < y_plain[y] for y in y_lender)
    bind = next(r for r in lender["coverage_by_year"] if r["year"] == lender["dscr_binding_year"])
    assert D("1.199") <= D(bind["dscr"]) < D("1.21"), bind


@pytest.mark.asyncio
@pytest.mark.integration
async def test_empty_settings_change_nothing(session: AsyncSession) -> None:
    plain, _ = await _seed(session, {})
    empty, _ = await _seed(session, {"underwriting": {}})
    assert empty["amount"] == plain["amount"] and "underwriting_noi" not in empty


@pytest.mark.asyncio
@pytest.mark.integration
async def test_second_compute_measures_against_the_computed_noi(session: AsyncSession) -> None:
    """The app computes more than once: from the second pass the loan is
    sized on the computed NOI, which already has the deal's own $600-a-unit
    reserve and its $18,000 of property tax taken out."""
    uw = {"underwriting": {"replacement_reserve_per_unit": 300, "property_tax_annual": 30000}}
    lender, noi = await _seed(session, uw, passes=2)
    bridge = lender["underwriting_noi"]
    assert abs(D(str(bridge["pro_forma_noi"])) - noi) < D("1")
    # The deal's reserve already beats the lender's floor: no reserve row.
    # Tax: the lender's $30,000 against the deal's $18,000.
    assert bridge["rows"] == [{"label": "Property tax at the lender's figure", "amount": -12000.0}]
    assert abs(bridge["underwritten_noi"] - (float(noi) - 12000.0)) < 1
