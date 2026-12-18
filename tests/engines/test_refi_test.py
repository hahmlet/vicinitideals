"""Can a loan be refinanced when its lender's commitment ends? (FOLLOWUPS 285)

An output only: the balance owed on the test date against the loan a new
lender would make on that year's NOI, at a stressed rate and with property
tax added. It moves no cash and no loan size. No settings = no test.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.refi_test import RefiTest, read_refi_test, run_refi_test
from app.engines.sizing_tests import level_payment_factor
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure rules ───────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_settings_need_a_year_and_a_rate() -> None:
    assert read_refi_test({}) is None
    assert read_refi_test({"refi_test": {"at_year": 10}}) is None
    assert read_refi_test({"refi_test": {"rate_pct": 7}}) is None
    assert read_refi_test({"refi_test": {"at_year": 0, "rate_pct": 7}}) is None
    test = read_refi_test({"refi_test": {
        "at_year": "10", "rate_pct": 7.0, "amort_years": 35, "dscr_min": 1.3, "ltv_pct": 75,
        "cap_rate_pct": 6, "added_tax_annual": "185000",
    }})
    assert test == RefiTest(
        at_year=10, rate_pct=D("7.0"), amort_years=35, dscr_min=D("1.3"), ltv_pct=D("75"),
        cap_rate_pct=D("6"), added_tax_annual=D("185000"),
    )
    assert test.as_dict() == {
        "at_year": 10, "rate_pct": 7.0, "amort_years": 35, "dscr_min": 1.3, "ltv_pct": 75.0,
        "cap_rate_pct": 6.0, "added_tax_annual": 185000.0,
    }
    # Nonsense in the optional boxes is dropped, not the test.
    assert read_refi_test({"refi_test": {
        "at_year": 10, "rate_pct": 7, "dscr_min": -1, "ltv_pct": 250, "added_tax_annual": 0,
    }}).as_dict() == {"at_year": 10, "rate_pct": 7.0}


@pytest.mark.unit
def test_the_balance_refinances_when_the_new_loan_is_at_least_as_large() -> None:
    test = RefiTest(at_year=10, rate_pct=D("7"), amort_years=30, dscr_min=D("1.25"))
    # $1,000,000 of NOI at 1.25x leaves $66,667 a month for the payment.
    out = run_refi_test(test, balance=D("9000000"), noi=D("1000000"))
    expected = D("1000000") / D("1.25") / D("12") / level_payment_factor(D("7"), 30)
    assert abs(D(out["allowed_dscr"]) - expected) <= 1          # about $10,020,000
    assert out["passes"] is True and out["shortfall"] == "0" and out["binding"] == "dscr"
    assert out["allowed_ltv"] is None and out["value"] is None
    # ... and it would still refinance up to about 8.1%.
    assert 8.0 < out["covers_up_to_rate_pct"] < 8.2

    # Full property tax added to costs: the same balance no longer refinances.
    taxed = run_refi_test(test, balance=D("9000000"), noi=D("1000000"), added_tax=D("185000"))
    assert taxed["noi_tested"] == "815000" and taxed["passes"] is False
    assert D(taxed["shortfall"]) == D("9000000") - D(taxed["allowed"])
    assert taxed["covers_up_to_rate_pct"] < 7.0


@pytest.mark.unit
def test_loan_to_value_can_be_the_test_that_fails() -> None:
    test = RefiTest(at_year=10, rate_pct=D("5"), ltv_pct=D("65"), cap_rate_pct=D("6"))
    out = run_refi_test(test, balance=D("11500000"), noi=D("1000000"), dscr_default=D("1.2"))
    # Value $16,666,667 at a 6% cap; 65% of it is $10,833,334.
    assert out["value"] == "16666667" and out["allowed_ltv"] == "10833334"
    assert out["binding"] == "ltv" and out["passes"] is False
    assert out["shortfall"] == "666666" and out["dscr_min"] == 1.2
    # No cap rate anywhere: the loan-to-value half is skipped.
    bare = run_refi_test(RefiTest(at_year=10, rate_pct=D("5"), ltv_pct=D("65")),
                         balance=D("1"), noi=D("1000000"))
    assert bare["allowed_ltv"] is None and bare["passes"] is True


@pytest.mark.unit
def test_no_income_left_means_no_new_loan() -> None:
    out = run_refi_test(RefiTest(at_year=5, rate_pct=D("6")), balance=D("100"),
                        noi=D("50000"), added_tax=D("80000"))
    assert out["allowed"] == "0" and out["passes"] is False
    assert out["covers_up_to_rate_pct"] is None


# ── Full compute ─────────────────────────────────────────────────────────────

async def _seed(session: AsyncSession, source_extra: dict) -> dict:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Refi test")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = "dscr_capped"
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
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    return dict((await session.get(CapitalModule, loan_id)).source)


def _balance(principal: D, rate: str, years: int, after_months: int) -> D:
    r = D(rate) / D("1200")
    pmt = principal * level_payment_factor(D(rate), years)
    growth = (1 + r) ** after_months
    return principal * growth - pmt * (growth - 1) / r


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_test_is_an_output_and_moves_nothing(session: AsyncSession) -> None:
    plain = await _seed(session, {})
    tested = await _seed(session, {"refi_test": {"at_year": 2, "rate_pct": 6.0}})
    assert "refi_test_result" not in plain
    assert tested["amount"] == plain["amount"]
    out = tested["refi_test_result"]
    par = D(str(tested["amount"]))
    # What a 6% 30-year loan still owes after two years.
    assert abs(D(out["balance"]) - _balance(par, "6", 30, 24)) <= 2
    assert out["year"] == 2 and out["dscr_min"] == 1.2 and out["added_tax"] == "0"
    # (NOI is shown in whole dollars, so the check has a few dollars of slack.)
    expected = D(out["noi_tested"]) / D("1.2") / D("12") / level_payment_factor(D("6"), 30)
    assert abs(D(out["allowed_dscr"]) - expected) <= 8
    assert out["allowed"] == out["allowed_dscr"] and out["noi_from"] == "year_after"
    assert out["passes"] is (D(out["allowed"]) >= D(out["balance"]))
    assert D(out["shortfall"]) == max(D("0"), D(out["balance"]) - D(out["allowed"]))

    # A new lender on easy terms: the same balance refinances.
    easy = await _seed(session, {"refi_test": {"at_year": 2, "rate_pct": 1.0, "dscr_min": 0.5}})
    assert easy["refi_test_result"]["passes"] is True
    assert easy["refi_test_result"]["shortfall"] == "0"
    assert easy["refi_test_result"]["covers_up_to_rate_pct"] > 1.0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_stressed_rate_and_added_tax_can_fail_it(session: AsyncSession) -> None:
    tested = await _seed(session, {"refi_test": {
        "at_year": 2, "rate_pct": 9.5, "added_tax_annual": 12000,
    }})
    out = tested["refi_test_result"]
    assert D(out["added_tax"]) >= 12000           # grown like expenses to that year
    assert D(out["noi_tested"]) == D(out["noi"]) - D(out["added_tax"])
    assert out["passes"] is False
    assert D(out["shortfall"]) == D(out["balance"]) - D(out["allowed"])
    assert out["covers_up_to_rate_pct"] is None or out["covers_up_to_rate_pct"] < 9.5
