"""Operating Reserve sizing rules + reserve earnings (FOLLOWUPS 250 slice B).

A bond's debt service reserve fund is the existing Operating Reserve with a
different sizing rule: one year's largest debt service, or the federal
tax-exempt limit (least of 10% of the loan, the largest year, 125% of the
average year). DBC's CDCO quote sizes its DSRF at the largest year
($1,275,625), which is below both 10% of par ($1,516,000) and 125% of the
average year (~$1.57M).
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import (
    _avg_annual_ds_per_dollar,
    _custom_ds_factor,
    _or_amount_for_rule,
    _or_coef_per_dollar,
    compute_cash_flows,
)
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlowLineItem
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal

_BOND_SCHEDULE = [
    {"label": "IO", "carry_type": "io_only", "duration": {"type": "months", "months": 48},
     "rate_pct": 7.5},
    {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
     "rate_pct": 7.5, "amort_term_years": 31},
]
_BOND_PAYMENTS = {"interest_every_months": 6, "principal_every_months": 12,
                  "principal_round_to": 5000}


class _Mod:
    def __init__(self, amount: str) -> None:
        self.id = uuid.uuid4()
        self.label = "Bond"
        self.vehicle_type = "debt"
        self.active_phase_start = "acquisition"
        self.carry = {"schedule": _BOND_SCHEDULE, "payments": _BOND_PAYMENTS}
        self.source = {"amount": amount, "interest_rate_pct": 7.5, "amort_term_years": 31}


# ── Pure sizing math ─────────────────────────────────────────────────────────

@pytest.mark.unit
def test_coef_rules() -> None:
    f = D("0.007")  # monthly-equivalent DS per $ → 8.4% a year
    assert _or_coef_per_dollar("max_annual_ds", f, D("0")) == D("0.084")
    assert _or_coef_per_dollar("tax_exempt_lesser_of", f, D("0.08")) == D("0.084")
    assert _or_coef_per_dollar("tax_exempt_lesser_of", D("0.009"), D("0.10")) == D("0.10")
    assert _or_coef_per_dollar("tax_exempt_lesser_of", D("0.009"), D("0.07")) == D("0.0875")
    assert _or_coef_per_dollar("fixed", f, D("0")) == 0


@pytest.mark.unit
def test_average_year_includes_interest_only_years() -> None:
    m = _Mod("14730000")
    avg = _avg_annual_ds_per_dollar(m, {"_total": 0}, [])
    max_year = _custom_ds_factor(m) * 12
    # Four interest-only years at 7.5% pull the average below the level year.
    assert D("0.075") < avg < max_year
    # 35 paying years: (4 × 7.5% + 31 × level) / 35
    expected = (4 * D("0.075") + 31 * max_year) / 35
    assert abs(avg - expected) < D("0.0002")


@pytest.mark.unit
def test_dbc_dsrf_lands_on_largest_year() -> None:
    """DBC CDCO shape: the largest year binds, below 10% of par and 125% avg."""
    m = _Mod("15160000")
    ds_monthly = D("15160000") * _custom_ds_factor(m)
    amount, note = _or_amount_for_rule(
        "tax_exempt_lesser_of", [m], ds_monthly, D("0"), {"_total": 0}, [])
    assert amount == (ds_monthly * 12).quantize(D("0.000001"))
    assert "largest year's debt service" in note.split("->")[-1]
    assert amount < D("1516000")


@pytest.mark.unit
def test_fixed_rule_amount() -> None:
    amount, note = _or_amount_for_rule("fixed", [], D("0"), D("250000"), {}, [])
    assert amount == D("250000") and "Fixed" in note


# ── Full compute ─────────────────────────────────────────────────────────────

async def _seed(session: AsyncSession, **reserve) -> tuple:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Reserve rules")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    for k, v in reserve.items():
        setattr(inputs, k, v)
    bond = CapitalModule(
        scenario_id=deal_model.id, label="Bond", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "1500000", "interest_rate_pct": 6.0, "amort_term_years": 30,
                "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill"},
        carry={"schedule": [
            {"label": "IO", "carry_type": "io_only",
             "duration": {"type": "months", "months": 24}, "rate_pct": 6.0},
            {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
             "rate_pct": 6.0, "amort_term_years": 30}],
            "payments": {"interest_every_months": 6, "principal_every_months": 12}},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(bond)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=D("1500000"), phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=bond.id, project_id=project.id,
                                     amount=D("1500000")))
    await session.flush()
    deal_id, project_id, bond_id = deal_model.id, project.id, bond.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    return deal_id, project_id, bond_id


async def _reserve_and_balance(session, project_id) -> tuple[Decimal, Decimal, Decimal]:
    uses = (await session.execute(
        select(UseLine).where(UseLine.project_id == project_id)
    )).scalars().all()
    reserve = next(D(str(u.amount)) for u in uses if u.label == "Operating Reserve")
    uses_total = sum((D(str(u.amount)) for u in uses if (u.phase or "") != "exit"), D("0"))
    srcs = (await session.execute(
        select(CapitalModuleProject).where(CapitalModuleProject.project_id == project_id)
    )).scalars().all()
    return reserve, uses_total, sum((D(str(s.amount)) for s in srcs), D("0"))


@pytest.mark.asyncio
@pytest.mark.integration
async def test_max_annual_ds_reserve_equals_largest_year(session: AsyncSession) -> None:
    deal_id, project_id, bond_id = await _seed(
        session, operation_reserve_sizing="max_annual_ds")
    bond = await session.get(CapitalModule, bond_id)
    par = D(str(bond.source["amount"]))
    reserve, uses_total, src_total = await _reserve_and_balance(session, project_id)
    largest_year = par * _custom_ds_factor(bond) * 12
    assert abs(reserve - largest_year) < D("2"), (reserve, largest_year)
    assert abs(uses_total - src_total) <= D("2"), (uses_total, src_total)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_tax_exempt_rule_and_fixed_rule_balance(session: AsyncSession) -> None:
    _, project_id, bond_id = await _seed(session, operation_reserve_sizing="tax_exempt_lesser_of")
    bond = await session.get(CapitalModule, bond_id)
    par = D(str(bond.source["amount"]))
    reserve, uses_total, src_total = await _reserve_and_balance(session, project_id)
    assert reserve <= par * D("0.10") + 1
    assert reserve <= par * _custom_ds_factor(bond) * 12 + 1
    assert abs(uses_total - src_total) <= D("2")

    _, project_id2, _ = await _seed(
        session, operation_reserve_sizing="fixed", operation_reserve_fixed_amount=D("200000"))
    reserve2, uses2, src2 = await _reserve_and_balance(session, project_id2)
    assert reserve2 == D("200000")
    assert abs(uses2 - src2) <= D("2")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_reserve_earnings_paid_into_cash_flow(session: AsyncSession) -> None:
    deal_id, project_id, _ = await _seed(
        session, operation_reserve_sizing="max_annual_ds",
        operation_reserve_earnings_rate_pct=D("2.0"))
    reserve, _, _ = await _reserve_and_balance(session, project_id)
    items = (await session.execute(
        select(CashFlowLineItem).where(
            CashFlowLineItem.scenario_id == deal_id,
            CashFlowLineItem.label == "Reserve Interest Earnings",
        )
    )).scalars().all()
    assert items, "reserve earnings must appear in the cash flow"
    monthly = (reserve * D("0.02") / 12).quantize(D("0.000001"))
    # Full-reserve months earn exactly 2%/12 of the reserve.
    assert max(D(str(i.net_amount)) for i in items) == monthly


async def _earnings_items(session, deal_id) -> list:
    return list((await session.execute(
        select(CashFlowLineItem).where(
            CashFlowLineItem.scenario_id == deal_id,
            CashFlowLineItem.label == "Reserve Interest Earnings",
        )
    )).scalars().all())


@pytest.mark.asyncio
@pytest.mark.integration
async def test_reserve_earnings_capped_at_bond_yield(session: AsyncSession) -> None:
    """FOLLOWUPS 250 leftover 3: ticked, an 8% reserve rate earns at most the
    bond's arbitrage yield (~6% here); unticked, the 8% stands."""
    deal_id, project_id, bond_id = await _seed(
        session, operation_reserve_sizing="max_annual_ds",
        operation_reserve_earnings_rate_pct=D("8.0"),
        operation_reserve_earnings_yield_capped=True)
    bond = await session.get(CapitalModule, bond_id)
    bond_yield = D(str(bond.source["loan_cost"]["arbitrage_yield_pct"]))
    assert D("5.5") < bond_yield < D("6.5"), bond_yield
    reserve, _, _ = await _reserve_and_balance(session, project_id)
    items = await _earnings_items(session, deal_id)
    assert items
    assert {round(i.adjustments["earnings_rate_pct"], 6) for i in items} == {
        round(float(bond_yield), 6)}
    assert round(items[0].adjustments["yield_cap_pct"], 6) == round(float(bond_yield), 6)
    capped_month = max(D(str(i.net_amount)) for i in items)
    assert abs(capped_month - reserve * bond_yield / 100 / 12) < D("0.01")

    deal2, project2, _ = await _seed(
        session, operation_reserve_sizing="max_annual_ds",
        operation_reserve_earnings_rate_pct=D("8.0"))
    reserve2, _, _ = await _reserve_and_balance(session, project2)
    items2 = await _earnings_items(session, deal2)
    assert {i.adjustments["earnings_rate_pct"] for i in items2} == {8.0}
    assert "yield_cap_pct" not in items2[0].adjustments
    assert max(D(str(i.net_amount)) for i in items2) == (
        reserve2 * D("0.08") / 12).quantize(D("0.000001"))


@pytest.mark.unit
def test_yield_cap_prefers_tax_exempt_loans() -> None:
    from types import SimpleNamespace as NS

    from app.engines.cashflow import _reserve_earnings_yield_cap

    def loan(amount, y, status=None):
        src = {"amount": amount, "loan_cost": {"arbitrage_yield_pct": y}}
        if status:
            src["tax_status"] = status
        return NS(id=uuid.uuid4(), vehicle_type="debt", source=src, carry={})

    a = loan("3000000", 5.0, "tax_exempt")
    b = loan("1000000", 6.0, "tax_exempt")
    taxable = loan("2000000", 9.0)
    assert _reserve_earnings_yield_cap([a, b, taxable]) == D("5.25")
    # None marked tax-exempt: every loan with a yield.
    assert _reserve_earnings_yield_cap([taxable]) == D("9.0")
    # Nothing has a yield: nothing to cap by.
    assert _reserve_earnings_yield_cap([NS(id=1, vehicle_type="debt", source={"amount": "1"}, carry={})]) is None


@pytest.mark.unit
def test_yield_cap_ignores_taxable_loans_when_exempt_loan_has_no_yield() -> None:
    """FOLLOWUPS 341 item 1: a tax-exempt loan whose loan-cost summary is
    missing is not capped by the taxable loans' yield; nothing to cap by."""
    from types import SimpleNamespace as NS

    from app.engines.cashflow import _reserve_earnings_yield_cap

    exempt_no_yield = NS(id=uuid.uuid4(), vehicle_type="debt",
                         source={"amount": "3000000", "tax_status": "tax_exempt"}, carry={})
    taxable = NS(id=uuid.uuid4(), vehicle_type="debt",
                 source={"amount": "2000000", "loan_cost": {"arbitrage_yield_pct": 9.0}}, carry={})
    assert _reserve_earnings_yield_cap([exempt_no_yield, taxable]) is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_months_rule_unchanged_without_settings(session: AsyncSession) -> None:
    """No reserve settings → no earnings lines; months rule as before."""
    deal_id, _, _ = await _seed(session)
    items = (await session.execute(
        select(CashFlowLineItem).where(
            CashFlowLineItem.scenario_id == deal_id,
            CashFlowLineItem.label == "Reserve Interest Earnings",
        )
    )).scalars().all()
    assert not items


@pytest.mark.unit
def test_capitalized_interest_fund_is_an_interest_reserve_of_n_payments() -> None:
    """A bond's capitalized interest fund = an interest-reserve carry phase
    of N months on a fully drawn loan (already in the engine). DBC: six
    months on Series A $14.73M at 7.5% = $552,375 (+ Series B $430K at 9% =
    $19,350; together the quote's $571,725 first coupon)."""
    from app.engines.cashflow import _compute_preop_carry_cost

    schedule = [
        {"label": "Cap I", "carry_type": "interest_reserve",
         "duration": {"type": "months", "months": 6}, "rate_pct": 7.5},
        {"label": "IO", "carry_type": "io_only", "duration": {"type": "remainder"},
         "rate_pct": 7.5},
    ]
    cost_a = _compute_preop_carry_cost(
        schedule, D("14730000"), 6, D("7.5"), {"_total": 420}, 0, draw_type="fully_drawn")
    assert cost_a == D("552375")
    schedule_b = [dict(schedule[0], rate_pct=9.0), dict(schedule[1], rate_pct=9.0)]
    cost_b = _compute_preop_carry_cost(
        schedule_b, D("430000"), 6, D("9.0"), {"_total": 420}, 0, draw_type="fully_drawn")
    assert cost_a + cost_b == D("571725")
