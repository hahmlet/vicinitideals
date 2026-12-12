"""Linked loans (FOLLOWUPS 250 E) — several loans paid as one issue.

Loans sharing ``carry.payments.linked_issue`` pay one level total payment per
principal interval; after every member's interest, principal goes to
``payoff_order`` 1 first. Answer key: DBC Finance CDCO quote (11-23-26),
Series 2027A $14,730,000 at 7.5% + Series 2027B (taxable) $430,000 at 9%,
four interest-only bond years, then a level ~$1.27M a year with principal in
$5,000 pieces, taxable first; largest year (MADS, the reserve size)
$1,275,625.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import PAYOFF_LABEL_PREFIX, compute_cash_flows
from app.engines.loan_schedule import (
    LinkedMember,
    PaymentTerms,
    build_loan_schedule,
    linked_largest_payment,
    linked_principal_plans,
    payment_terms_from_carry,
)
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


def _io_then_pi(io_months: int, rate, amort: int) -> list[dict]:
    return [
        {"start_loan_month": 0, "end_loan_month": io_months, "carry_type": "io_only",
         "rate_pct": rate},
        {"start_loan_month": io_months, "end_loan_month": None, "carry_type": "pi",
         "rate_pct": rate, "amort_term_years": amort},
    ]


def _dbc_members(b_term: int = 16) -> list[LinkedMember]:
    return [
        LinkedMember("A", D("14730000"), D("7.5"), payoff_order=2, n_installments=31),
        LinkedMember("B", D("430000"), D("9"), payoff_order=1, n_installments=b_term),
    ]


def _dbc_schedules():
    plans, payment = linked_principal_plans(_dbc_members(), 12, 31, D("5000"))
    out = {}
    for key, principal, rate, term in (("A", D("14730000"), D("7.5"), 31),
                                       ("B", D("430000"), D("9"), 16)):
        terms = PaymentTerms(
            interest_every_months=6, principal_every_months=12, principal_round_to=D("5000"),
            amortization="custom",
            principal_schedule_pct=tuple(x / principal * 100 for x in plans[key]),
        )
        out[key] = build_loan_schedule(
            principal=principal, phases=_io_then_pi(48, rate, term), n_months=420,
            base_rate_pct=rate, base_amort_years=term, terms=terms,
        )
    return out, payment


def _year(sched, y: int, attr: str = "debt_service") -> Decimal:
    return sum((getattr(r, attr) for r in sched.rows[y * 12:(y + 1) * 12]), D("0"))


# ── Planner ──────────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_dbc_issue_is_level_taxable_first_and_matches_mads() -> None:
    sched, payment = _dbc_schedules()
    years = [_year(sched["A"], y) + _year(sched["B"], y) for y in range(35)]
    # Four interest-only bond years: 14.73M x 7.5% + 430K x 9%.
    assert years[:4] == [D("1143450")] * 4
    # Then level: every year but the last within half a $5,000 step of the payment.
    for y in range(4, 34):
        assert abs(years[y] - payment) <= D("2500") + D("1"), y
    # DBC's reserve = largest year = $1,275,625.
    assert max(years) == D("1275625")
    # Taxable first: 2027B takes the principal (130,000 in 2032 per DBC),
    # 2027A none until 2027B is retired.
    assert [_year(sched["B"], y, "principal_paid") for y in range(4, 8)] == [
        D("130000"), D("140000"), D("155000"), D("5000")]
    assert [_year(sched["A"], y, "principal_paid") for y in range(4, 7)] == [0, 0, 0]
    assert _year(sched["A"], 7, "principal_paid") == D("165000")
    assert sched["A"].rows[-1].balance_end == 0 and sched["B"].rows[-1].balance_end == 0
    # DBC page 4, principal 2032-2062. Same in 24 of 31 years; the others one
    # $5,000 piece apart (DBC's rounding choices), the final year absorbing it.
    dbc = [130000, 140000, 155000, 170000, 180000, 195000, 210000, 225000, 240000,
           260000, 280000, 300000, 325000, 345000, 375000, 400000, 430000, 460000,
           495000, 535000, 575000, 615000, 665000, 715000, 765000, 825000, 885000,
           955000, 1025000, 1100000, 1185000]
    ours = [_year(sched["A"], y, "principal_paid") + _year(sched["B"], y, "principal_paid")
            for y in range(4, 35)]
    assert sum(1 for a, b in zip(ours, dbc) if a == b) >= 24
    assert all(abs(a - b) <= 5000 for a, b in zip(ours[:-1], dbc[:-1]))


@pytest.mark.unit
def test_largest_payment_is_the_quotes_mads() -> None:
    # The level payment before rounding is ~$1,273,167; with $5,000 pieces the
    # largest year is DBC's $1,275,625 -- the reserve and sizing basis.
    members = _dbc_members()
    plans, level = linked_principal_plans(members, 12, 31, D("5000"))
    assert level < D("1275625")
    assert linked_largest_payment(members, plans, 12) == D("1275625")
    # No rounding: every payment is the level one.
    plans0, level0 = linked_principal_plans(members, 12, 31)
    assert abs(linked_largest_payment(members, plans0, 12) - level0) < D("0.02")


@pytest.mark.unit
def test_level_payment_covers_interest_then_principal_in_payoff_order() -> None:
    plans, payment = linked_principal_plans(_dbc_members(b_term=31), 12, 31)
    bal = {"A": D("14730000"), "B": D("430000")}
    rate = {"A": D("0.075"), "B": D("0.09")}
    for k in range(30):
        interest = bal["A"] * rate["A"] + bal["B"] * rate["B"]
        principal = plans["A"][k] + plans["B"][k]
        assert abs(interest + principal - payment) < D("0.01"), k
        if bal["B"] > principal:
            assert plans["A"][k] == 0  # nothing to A while B is outstanding
        bal["A"] -= plans["A"][k]
        bal["B"] -= plans["B"][k]
    assert sum(plans["A"]) + sum(plans["B"]) == pytest.approx(D("15160000"), abs=D("0.02"))


@pytest.mark.unit
def test_member_final_maturity_is_met() -> None:
    # B (paid second) must be gone in 2 years: the level payment rises so
    # both fit, rather than leaving B a balloon.
    members = [
        LinkedMember("A", D("1000000"), D("6"), payoff_order=1, n_installments=10),
        LinkedMember("B", D("500000"), D("8"), payoff_order=2, n_installments=2),
    ]
    plans, payment = linked_principal_plans(members, 12, 10)
    assert sum(plans["B"]) == pytest.approx(D("500000"), abs=D("0.02"))
    assert len(plans["B"]) == 2
    # Level while both are outstanding: year 2 total = year 1 total.
    y1 = D("1000000") * D("0.06") + D("500000") * D("0.08") + plans["A"][0] + plans["B"][0]
    assert abs(y1 - payment) < D("0.01")
    # A, first in line, is then repaid before B gets anything in year 1.
    assert plans["B"][0] == 0 or plans["A"][0] == D("1000000")


@pytest.mark.unit
def test_member_starting_later_takes_no_principal_before_it_amortizes() -> None:
    members = [
        LinkedMember("A", D("1000000"), D("6"), start_offset=0, payoff_order=2),
        LinkedMember("B", D("200000"), D("6"), start_offset=24, payoff_order=1),
    ]
    plans, _ = linked_principal_plans(members, 12, 10)
    assert len(plans["B"]) == 8  # no entries for the two years before it amortizes
    assert plans["A"][0] > 0 and plans["A"][1] > 0
    assert plans["B"][0] > 0  # first in line once it amortizes


@pytest.mark.unit
def test_linked_terms_parse() -> None:
    t = payment_terms_from_carry({"payments": {"linked_issue": " 2027 bonds ", "payoff_order": "2"}})
    assert (t.linked_issue, t.payoff_order, t.is_default) == ("2027 bonds", 2, False)
    # Payoff order alone (no issue) means nothing: still the default terms.
    assert payment_terms_from_carry({"payments": {"payoff_order": 3}}).is_default
    # A 0 in a custom schedule holds its place.
    t = payment_terms_from_carry({"payments": {"amortization": "custom",
                                               "principal_schedule_pct": [0, 0, 50]}})
    assert t.principal_schedule_pct == (D("0"), D("0"), D("50"))
    assert payment_terms_from_carry({"payments": {"amortization": "custom",
                                                  "principal_schedule_pct": [0]}}).is_default


# ── Full compute ─────────────────────────────────────────────────────────────

def _loan(dm_id, label, pos, amount, rate, linked: dict | None):
    carry: dict = {"carry_type": "pi"}
    if linked:
        carry["payments"] = linked
    return CapitalModule(
        scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value,
        stack_position=pos,
        source={"amount": str(amount), "amort_term_years": 40, "hold_term_years": 5,
                "interest_rate_pct": rate, "auto_size": False},
        carry=carry,
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


async def _seed(session: AsyncSession, *, linked: bool):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Linked loans")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D("3000000"),
                        phase="acquisition", cost_category="hard"))
    a = _loan(dm.id, "Series A", 1, 800000, 6.0,
              {"linked_issue": "Bonds", "payoff_order": 2} if linked else None)
    b = _loan(dm.id, "Series B", 2, 400000, 8.0,
              {"linked_issue": "bonds", "payoff_order": 1} if linked else None)
    session.add_all([a, b])
    await session.flush()
    for m, amt in ((a, 800000), (b, 400000)):
        session.add(CapitalModuleProject(capital_module_id=m.id, project_id=project.id,
                                         amount=D(amt), auto_size=False))
    await session.flush()
    dm_id = dm.id
    await compute_cash_flows(dm_id, session)
    await session.commit()
    return dm_id


async def _payoff_fractions(session, dm_id) -> dict[str, Decimal]:
    rows = (
        await session.execute(
            select(CashFlowLineItem.label, CashFlowLineItem.adjustments).where(
                CashFlowLineItem.scenario_id == dm_id,
                CashFlowLineItem.label.like(f"{PAYOFF_LABEL_PREFIX}%"))
        )
    ).all()
    return {lbl.removeprefix(PAYOFF_LABEL_PREFIX): D(str(adj["payoff_fraction"]))
            for lbl, adj in rows}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_linked_loans_full_compute(session: AsyncSession) -> None:
    plain_id = await _seed(session, linked=False)
    plain = await _payoff_fractions(session, plain_id)

    dm_id = await _seed(session, linked=True)
    linked = await _payoff_fractions(session, dm_id)
    # Series B (payoff order 1) takes all the principal: Series A owes its
    # full amount at sale, B owes less than when paid on its own.
    assert linked["Series A"] == D("1")
    assert plain["Series A"] < D("1")
    assert linked["Series B"] < plain["Series B"]

    # One level combined payment: monthly debt service is flat while both
    # loans are outstanding (the name match ignores case).
    rows = (
        await session.execute(
            select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
        )
    ).scalars().all()
    ds = [D(str(r.debt_service)) for r in rows
          if r.period_type != PeriodType.exit and D(str(r.debt_service)) > 0]
    assert len(ds) > 12
    assert max(ds) - min(ds) < D("0.01")

    # The stored settings are untouched (the plan is for the run only).
    mods = (
        await session.execute(
            select(CapitalModule).where(CapitalModule.scenario_id == dm_id)
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    by = {m.label: m for m in mods}
    # The issue's cost is measured as a whole and shown on both loans (250 G).
    cost_a, cost_b = by["Series A"].source["loan_cost"], by["Series B"].source["loan_cost"]
    assert cost_a == cost_b and cost_a["issue_par"] == 1200000
    assert cost_a["issue"].lower() == "bonds"
    assert 6.0 < cost_a["average_coupon_pct"] < 8.0
    assert by["Series A"].carry == {"carry_type": "pi",
                                    "payments": {"linked_issue": "Bonds", "payoff_order": 2}}
