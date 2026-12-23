"""A loan that converts part-way through its life (FOLLOWUPS 285, area 10).

One loan stays outstanding while what stands behind it changes: its fees can
stop or start in the month it converts, the fees of its pre-funded months are
a cost at closing, its permanent lender tests it that month, and (when asked)
a shortfall is paid down in cash. With no conversion block nothing moves.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.conversion import (
    Conversion,
    PayDown,
    conversion_loan_month,
    plan_pay_down,
    read_conversion,
    read_pay_down,
    run_conversion_test,
)
from app.engines.loan_fees import fees_by_loan_month, fees_from_source, permanent, prefunded_fees
from app.engines.loan_schedule import PaymentTerms, build_loan_schedule
from app.engines.sizing_tests import level_payment_factor
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure rules ───────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_a_loan_converts_only_when_told_when() -> None:
    assert read_conversion({}) is None
    assert read_conversion({"conversion": {"dscr_min": 1.25, "pay_down": True}}) is None
    assert read_conversion({"conversion": {"at": "the moon"}}) is None
    at = read_conversion({"conversion": {"at": "operation_lease_up", "dscr_min": "1.25", "ltv_pct": 80}})
    assert at == Conversion(at="operation_lease_up", dscr_min=D("1.25"), ltv_pct=D("80"))
    assert at.as_dict() == {"at": "operation_lease_up", "dscr_min": 1.25, "ltv_pct": 80.0}
    # A number of months wins over the milestone; only a real tick pays down.
    months = read_conversion({"conversion": {"at": "operation_stabilized", "after_months": 30,
                                             "pay_down": True, "dscr_min": -1}})
    assert months.after_months == 30 and months.pay_down is True and months.dscr_min is None
    assert months.as_dict() == {"after_months": 30, "pay_down": True}
    assert read_conversion({"conversion": {"at": "operation_stabilized", "pay_down": "yes"}}).pay_down is False


@pytest.mark.unit
def test_the_month_it_converts_in() -> None:
    timeline = {"close": 0, "operation_lease_up": 14, "operation_stabilized": 20, "_total": 140}
    stabilized = Conversion()
    assert conversion_loan_month(stabilized, timeline, 0) == 20
    assert conversion_loan_month(stabilized, timeline, 2) == 18
    assert conversion_loan_month(stabilized, timeline, 30) == 0          # already past it
    assert conversion_loan_month(Conversion(at="operation_lease_up"), timeline, 0) == 14
    assert conversion_loan_month(Conversion(after_months=30), timeline, 5) == 30
    # No lease-up on the timeline: finished when it starts operating.
    assert conversion_loan_month(Conversion(at="operation_lease_up"),
                                 {"operation_stabilized": 9, "_total": 60}, 0) == 9
    assert conversion_loan_month(Conversion(at="operation_lease_up"), {"_total": 60}, 0) is None
    assert conversion_loan_month(None, timeline, 0) is None


@pytest.mark.unit
def test_the_test_compares_what_is_owed_with_what_the_lender_allows() -> None:
    conv = Conversion(dscr_min=D("1.25"))
    passes = run_conversion_test(conv, loan_month=24, balance=D("4000000"), noi=D("400000"),
                                 payment_annual=D("280000"))
    # 400,000 / 1.25 = 320,000 of payment room; payments move with the balance.
    assert passes["allowed_dscr"] == "4571429" and passes["allowed"] == "4571429"
    assert passes["passes"] is True and passes["shortfall"] == "0" and passes["coverage"] == 1.43
    assert passes["binding"] == "dscr" and passes["allowed_ltv"] is None

    short = run_conversion_test(conv, loan_month=24, balance=D("4000000"), noi=D("300000"),
                                payment_annual=D("280000"))
    assert short["allowed"] == "3428571" and short["shortfall"] == "571429" and short["passes"] is False

    # A loan-to-value limit on NOI at the cap rate; the smaller answer rules.
    ltv = run_conversion_test(Conversion(dscr_min=D("1.25"), ltv_pct=D("80"), cap_rate_pct=D("8")),
                              loan_month=24, balance=D("4000000"), noi=D("400000"),
                              payment_annual=D("280000"))
    assert ltv["value"] == "5000000" and ltv["allowed_ltv"] == "4000000"
    assert ltv["allowed"] == "4000000" and ltv["binding"] == "ltv" and ltv["passes"] is True
    # The loan's own floor and the deal's cap rate stand in when none is typed.
    default = run_conversion_test(Conversion(ltv_pct=D("50")), loan_month=0, balance=D("4000000"),
                                  noi=D("400000"), payment_annual=D("280000"),
                                  dscr_default=D("1.60"), cap_rate_default=D("10"))
    assert default["dscr_min"] == 1.6 and default["allowed_dscr"] == "3571429"
    assert default["allowed_ltv"] == "2000000" and default["shortfall"] == "2000000"


@pytest.mark.unit
def test_the_pay_down_is_planned_only_when_asked_and_short() -> None:
    short = {"loan_month": 24, "allowed": "3428571", "shortfall": "571429"}
    assert plan_pay_down(Conversion(), short) is None
    assert plan_pay_down(Conversion(pay_down=True), {"loan_month": 24, "allowed": "5", "shortfall": "0"}) is None
    assert plan_pay_down(Conversion(pay_down=True), short) == "571429"
    assert read_pay_down({"conversion_result": {**short, "paid_down": "571429"}}) == PayDown(
        loan_month=24, pay_down_to=D("3428571"))
    assert read_pay_down({"conversion_result": short}) is None and read_pay_down({}) is None


def _fees():
    return fees_from_source({"annual_fees": [
        {"label": "Letter of credit", "rate_pct": 1.5, "applies": "until_conversion",
         "counts_in_coverage": False},
        {"label": "Guaranty", "rate_pct": 0.5},
        {"label": "Servicing", "rate_pct": 0.2, "applies": "from_conversion"},
        {"label": "Odd", "rate_pct": 0.1, "applies": "whenever"},
    ]})


def _laid_out(months: int = 36):
    phases = [
        {"start_loan_month": 0, "end_loan_month": 12, "carry_type": "interest_reserve", "rate_pct": 6.0},
        {"start_loan_month": 12, "end_loan_month": 24, "carry_type": "io_only", "rate_pct": 6.0},
        {"start_loan_month": 24, "end_loan_month": None, "carry_type": "pi", "rate_pct": 6.0,
         "amort_term_years": 30},
    ]
    sched = build_loan_schedule(principal=D("1200000"), phases=phases, n_months=months,
                                base_rate_pct=6.0, base_amort_years=30, terms=PaymentTerms())

    def carry(loan_month: int) -> str:
        return next(p["carry_type"] for p in phases
                    if p["end_loan_month"] is None or loan_month < p["end_loan_month"])
    return sched, carry


@pytest.mark.unit
def test_a_fee_can_stop_or_start_when_the_loan_converts() -> None:
    fees = _fees()
    assert [f.applies for f in fees] == ["until_conversion", "always", "from_conversion", "always"]
    assert [f.label for f in permanent(fees)] == ["Guaranty", "Servicing", "Odd"]
    sched, carry = _laid_out()
    par = D("1200000")

    # No conversion: every fee in every paying month, as before the setting existed.
    plain = fees_by_loan_month(sched, carry, par, fees)
    assert sorted(plain) == list(range(12, 36))
    assert [f.label for f, _a in plain[12]] == ["Letter of credit", "Guaranty", "Servicing", "Odd"]

    # Converts in loan month 24: the letter of credit fee stops, servicing starts.
    conv = fees_by_loan_month(sched, carry, par, fees, conversion_month=24)
    assert [f.label for f, _a in conv[12]] == ["Letter of credit", "Guaranty", "Odd"]
    assert [f.label for f, _a in conv[23]] == ["Letter of credit", "Guaranty", "Odd"]
    assert [f.label for f, _a in conv[24]] == ["Guaranty", "Servicing", "Odd"]
    assert dict((f.label, a) for f, a in conv[12])["Letter of credit"] == par * D("1.5") / D("1200")


@pytest.mark.unit
def test_fees_of_the_pre_funded_months_are_added_up_for_a_converting_loan() -> None:
    fees = _fees()
    sched, carry = _laid_out()
    par = D("1200000")
    assert prefunded_fees(sched, carry, par, fees, None) == 0          # not a converting loan
    # Twelve pre-funded months of the fees charged before conversion: 1.5 + 0.5 + 0.1 = 2.1%.
    assert prefunded_fees(sched, carry, par, fees, 24) == par * D("2.1") / D("100")
    # Converting on day one: only what runs after conversion is owed in them.
    assert prefunded_fees(sched, carry, par, fees, 0) == par * D("0.8") / D("100")


@pytest.mark.unit
def test_a_pay_down_at_conversion_restarts_the_payments_on_the_smaller_balance() -> None:
    phases = [
        {"start_loan_month": 0, "end_loan_month": 12, "carry_type": "io_only", "rate_pct": 6.0},
        {"start_loan_month": 12, "end_loan_month": None, "carry_type": "pi", "rate_pct": 6.0,
         "amort_term_years": 30, "pay_down_to": D("900000")},
    ]
    sched = build_loan_schedule(principal=D("1200000"), phases=phases, n_months=24,
                                base_rate_pct=6.0, base_amort_years=30, terms=PaymentTerms())
    assert sched.rows[11].balance_end == D("1200000")
    assert sched.rows[12].paid_down == D("300000")
    payment = D("900000") * level_payment_factor(D("6"), 30)
    assert all(abs(r.debt_service - payment) < D("0.01") for r in sched.rows[12:])


# ── Full compute ─────────────────────────────────────────────────────────────

COST = D("1500000")
FEES = [
    {"label": "Letter of credit", "rate_pct": 1.5, "applies": "until_conversion",
     "counts_in_coverage": False},
    {"label": "Guaranty", "rate_pct": 0.5, "counts_in_coverage": False},
]


async def _run(session: AsyncSession, conversion: dict | None, fees: list | None = None, *,
               lease_up_months: int | None = None, coverage_sized: bool = False) -> dict:
    """One loan that fills the gap on a $1.5M purchase: interest pre-funded
    for a year, interest only for a year, then paying down."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Loan converts")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.lease_up_months = lease_up_months
    source = {"amount": str(COST), "interest_rate_pct": 6.0, "amort_term_years": 30,
              "hold_term_years": 10, "auto_size": False, "dscr_min": 1.20}
    if coverage_sized:
        inputs.debt_sizing_mode = "dscr_capped"
        source["auto_size"] = True
    if conversion is not None:
        source["conversion"] = conversion
    if fees:
        source["annual_fees"] = fees
    schedule = [
        {"label": "Pre-funded", "carry_type": "interest_reserve",
         "duration": {"type": "months", "months": 12}, "rate_pct": 6.0},
        {"label": "Interest only", "carry_type": "io_only",
         "duration": {"type": "months", "months": 12}, "rate_pct": 6.0},
        {"label": "Paying down", "carry_type": "pi", "duration": {"type": "remainder"},
         "rate_pct": 6.0, "amort_term_years": 30},
    ]
    loan = CapitalModule(
        scenario_id=deal_model.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1, source=source, carry={"schedule": schedule},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    session.add(UseLine(project_id=project.id, label="Land Acquisition",
                        amount=COST, phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id, amount=COST))
    await session.flush()
    deal_id, loan_id, project_id = deal_model.id, loan.id, project.id
    await compute_cash_flows(deal_id, session)
    await session.commit()
    session.expire_all()
    rows = list((await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == deal_id).order_by(CashFlow.period)
    )).scalars())
    items = list((await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == deal_id)
    )).scalars())
    uses = list((await session.execute(
        select(UseLine).where(UseLine.project_id == project_id)
    )).scalars())
    source = dict((await session.get(CapitalModule, loan_id)).source)
    return {
        "source": source,
        "par": D(str(source["amount"])),
        "ds": [D(str(r.debt_service)) for r in rows],
        "ncf": [D(str(r.net_cash_flow)) for r in rows],
        "sale": next(r.period for r in rows if r.period_type == PeriodType.exit),
        "first": {t: next((r.period for r in rows if r.period_type == t), None)
                  for t in (PeriodType.lease_up, PeriodType.stabilized)},
        "items": {(i.label, i.period): D(str(i.net_amount)) for i in items
                  if "Senior" in (i.label or "")},
        "uses": {u.label: D(str(u.amount)) for u in uses},
    }


def _fee_months(out: dict, name: str) -> list[int]:
    return sorted(p for (label, p) in out["items"] if label == f"Senior — {name}")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_with_no_conversion_a_fees_own_start_or_end_means_nothing(session: AsyncSession) -> None:
    plain = await _run(session, None, [{**f, "applies": "always"} for f in FEES])
    out = await _run(session, None, FEES)
    assert "conversion_result" not in out["source"]
    assert out["ds"] == plain["ds"] and out["ncf"] == plain["ncf"] and out["items"] == plain["items"]
    assert out["uses"] == plain["uses"]
    assert not any(label.endswith("Fees During Construction") for label in out["uses"])
    # Both fees from the first paying month to the sale, none in the pre-funded year.
    assert _fee_months(out, "Letter of credit") == _fee_months(out, "Guaranty")
    assert _fee_months(out, "Guaranty")[0] == 13   # loan month 12: the month after closing is loan month 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_fees_follow_the_conversion_and_the_pre_funded_months_are_a_cost(session: AsyncSession) -> None:
    plain = await _run(session, None, FEES)
    out = await _run(session, {"after_months": 24, "dscr_min": 0.2}, FEES)
    par = out["par"]
    # The letter of credit fee is paid in cash for the interest-only year, then stops.
    # (Loan month 0 is the month after closing, FOLLOWUPS 324 ruling 1:
    # loan months 12 to 23 are months 13 to 24.)
    assert _fee_months(out, "Letter of credit") == list(range(13, 25))
    assert abs(out["items"][("Senior — Letter of credit", 13)] - par * D("1.5") / D("1200")) < D("0.01")
    assert _fee_months(out, "Guaranty") == _fee_months(plain, "Guaranty")
    # The pre-funded year's fees (1.5% + 0.5% of the loan) are a cost at
    # closing, and the loan that fills the gap is larger to raise them.
    fees_line = out["uses"]["Senior — Fees During Construction"]
    assert abs(fees_line - par * D("2") / D("100")) <= 1
    assert "Senior — Fees During Construction" not in plain["uses"]
    # (One pass sizes it on the fees of the amount it started with; the next
    # pass settles the last few hundred dollars.)
    assert par > plain["par"] + COST * D("2") / D("100")
    # From conversion on the payment is the loan's own plus the guaranty fee alone.
    level = par * level_payment_factor(D("6"), 30)
    assert abs(out["ds"][25] - (level + par * D("0.5") / D("1200"))) < D("0.02")

    result = out["source"]["conversion_result"]
    assert result["loan_month"] == 24 and result["balance"] == str(par)
    assert result["passes"] is True and "paid_down" not in result
    # Counted on the highest year the loan pays from then on: its level
    # payment (neither fee counts in coverage here).
    assert abs(D(result["payment_annual"]) - level * 12) <= 1


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_failed_test_alone_moves_nothing(session: AsyncSession) -> None:
    plain = await _run(session, None)
    out = await _run(session, {"after_months": 24, "dscr_min": 4.0})
    result = out["source"]["conversion_result"]
    assert result["passes"] is False and D(result["shortfall"]) > 0 and "paid_down" not in result
    assert out["ds"] == plain["ds"] and out["ncf"] == plain["ncf"] and out["items"] == plain["items"]
    assert out["uses"] == plain["uses"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_shortfall_is_paid_down_in_the_month_it_converts(session: AsyncSession) -> None:
    plain = await _run(session, {"after_months": 24, "dscr_min": 4.0}, FEES)
    out = await _run(session, {"after_months": 24, "dscr_min": 4.0, "pay_down": True}, FEES)
    result = out["source"]["conversion_result"]
    allowed, short = D(result["allowed"]), D(result["shortfall"])
    assert result["passes"] is False and result["paid_down"] == result["shortfall"]
    assert out["par"] == plain["par"]                                    # the loan as it closes
    assert allowed + short == out["par"] and D("0") < allowed < out["par"]
    assert out["uses"] == plain["uses"]

    # The cash goes out that month, as its own line.
    # (loan month 24: month 25, the closing month being no loan month)
    assert out["items"][("Senior — paid down when it converted", 25)] == short
    # Before it nothing moves; from it the loan pays down from the smaller balance.
    assert out["ds"][:13] == plain["ds"][:13]
    payment = allowed * level_payment_factor(D("6"), 30)
    guaranty = out["items"][("Senior — Guaranty", 25)]
    assert abs(guaranty - allowed * D("0.5") / D("1200")) < D("0.01")   # the fee follows the balance
    assert abs(out["ds"][25] - (payment + guaranty)) < D("0.02")
    # That month's cash is lower by the pay-down, less what the smaller loan saves.
    saved = plain["ds"][25] - out["ds"][25]
    assert abs((plain["ncf"][25] - out["ncf"][25]) - (short - saved)) < D("0.05")
    # And the sale repays less.
    assert out["ncf"][out["sale"]] > plain["ncf"][plain["sale"]]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_conversion_at_or_after_the_sale_is_not_paid_down(session: AsyncSession) -> None:
    out = await _run(session, {"after_months": 200, "dscr_min": 4.0, "pay_down": True})
    result = out["source"]["conversion_result"]
    assert result["passes"] is False and "paid_down" not in result
    assert not any("paid down" in label for (label, _p) in out["items"])


@pytest.mark.asyncio
@pytest.mark.integration
async def test_it_converts_at_the_milestone_on_the_deals_own_timeline(session: AsyncSession) -> None:
    leased = await _run(session, {"at": "operation_stabilized"}, lease_up_months=6)
    built = await _run(session, {"at": "operation_lease_up"}, lease_up_months=6)
    assert leased["first"][PeriodType.lease_up] is not None
    # A loan month counts from the month after closing (FOLLOWUPS 324 ruling 1).
    assert leased["source"]["conversion_result"]["loan_month"] + 1 == leased["first"][PeriodType.stabilized]
    assert built["source"]["conversion_result"]["loan_month"] + 1 == built["first"][PeriodType.lease_up]
    assert built["first"][PeriodType.lease_up] < leased["first"][PeriodType.stabilized]
    # With no lease-up on the timeline the building is finished when it starts operating.
    plain = await _run(session, {"at": "operation_lease_up"})
    assert plain["first"][PeriodType.lease_up] is None
    assert plain["source"]["conversion_result"]["loan_month"] + 1 == plain["first"][PeriodType.stabilized]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_converting_loan_is_sized_on_the_fees_it_keeps(session: AsyncSession) -> None:
    """A fee that stops at conversion is not the permanent lender's concern:
    it does not make the loan smaller."""
    lc = {"label": "Letter of credit", "rate_pct": 1.5, "applies": "until_conversion"}
    guaranty = {"label": "Guaranty", "rate_pct": 0.5}
    kept_only = await _run(session, None, [guaranty], coverage_sized=True)
    both_forever = await _run(session, None, [lc, guaranty], coverage_sized=True)
    converts = await _run(session, {"after_months": 24}, [lc, guaranty], coverage_sized=True)
    assert both_forever["par"] < kept_only["par"]
    assert converts["par"] == kept_only["par"]
    # It still pays the letter of credit fee until it converts.
    assert _fee_months(converts, "Letter of credit") == list(range(13, 25))
    assert _fee_months(kept_only, "Letter of credit") == []
