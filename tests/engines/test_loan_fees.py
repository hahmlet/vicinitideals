"""Annual fees charged on a loan's balance (FOLLOWUPS 285 slice 1).

A lender that stands behind a loan charges for it every year as a percent of
the loan: a credit enhancement fee, servicing, a trustee or issuer fee. The
fees are cash the property pays with debt service, and the ones the lender
counts shrink the loan its coverage test allows. No fees = nothing changes.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import (
    _fee_factor,
    _loan_year_ds_per_dollar,
    _sum_fixed_debt_ds_annual,
    compute_cash_flows,
)
from app.engines.loan_fees import (
    LoanFee,
    fees_by_loan_month,
    fees_from_source,
    monthly_rate_per_dollar,
    percent_only,
)
from app.engines.loan_schedule import PaymentTerms, build_loan_schedule
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal
CE = {"label": "Credit enhancement fee", "rate_pct": 0.45}
SERVICING = {"label": "Servicing fee", "rate_pct": 0.22, "basis": "original"}


# ── Pure helpers ─────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_fees_are_read_with_defaults_and_bad_rows_dropped() -> None:
    fees = fees_from_source({"annual_fees": [
        CE, SERVICING,
        {"label": "", "rate_pct": "0.05", "basis": "nonsense", "counts_in_coverage": False},
        {"label": "Zero", "rate_pct": 0}, {"label": "Negative", "rate_pct": -1},
        "not a fee", {"label": "No rate"},
    ]})
    assert [f.label for f in fees] == ["Credit enhancement fee", "Servicing fee", "Annual fee"]
    assert fees[0] == LoanFee("Credit enhancement fee", D("0.45"), "outstanding", True)
    assert fees[1].basis == "original"
    assert fees[2].basis == "outstanding" and fees[2].counts_in_coverage is False
    assert fees_from_source({}) == () and fees_from_source({"annual_fees": "x"}) == ()
    # 0.45% + 0.22% a year count; the third does not.
    assert monthly_rate_per_dollar(fees, counted_only=True) == D("0.67") / 1200
    assert monthly_rate_per_dollar(fees, counted_only=False) == D("0.72") / 1200


@pytest.mark.unit
def test_fee_follows_the_balance_or_the_face_and_skips_prefunded_months() -> None:
    phases = [
        {"start_loan_month": 0, "end_loan_month": 12, "carry_type": "interest_reserve", "rate_pct": 6},
        {"start_loan_month": 12, "end_loan_month": None, "carry_type": "pi", "rate_pct": 6,
         "amort_term_years": 30},
    ]
    sched = build_loan_schedule(
        principal=D("1000000"), phases=phases, n_months=36, base_rate_pct=6,
        base_amort_years=30, terms=PaymentTerms(),
    )
    fees = fees_from_source({"annual_fees": [CE, SERVICING]})
    charges = fees_by_loan_month(
        sched, lambda m: "interest_reserve" if m < 12 else "pi", D("1000000"), fees,
    )
    assert min(charges) == 12  # nothing while the interest is pre-funded
    first = dict((f.label, a) for f, a in charges[12])
    assert first["Credit enhancement fee"] == D("1000000") * D("0.45") / 1200
    last = dict((f.label, a) for f, a in charges[35])
    # On the balance: falls as principal is repaid. On the face: does not.
    assert last["Credit enhancement fee"] == sched.rows[34].balance_end * D("0.45") / 1200
    assert last["Credit enhancement fee"] < first["Credit enhancement fee"]
    assert last["Servicing fee"] == first["Servicing fee"] == D("1000000") * D("0.22") / 1200


@pytest.mark.unit
def test_a_fee_can_have_a_yearly_dollar_floor_and_cap() -> None:
    """FOLLOWUPS 309: an issuer fee of 1.5 bp of the bonds, at least $500
    and at most $10,000 a year, charged a twelfth a month."""
    issuer = {"label": "Issuer fee", "rate_pct": 0.015, "basis": "original"}
    fee, = fees_from_source({"annual_fees": [{**issuer, "min_annual": 500, "max_annual": "10000"}]})
    assert (fee.min_annual, fee.max_annual) == (D("500"), D("10000"))
    # $100M of bonds: $15,000 a year at the rate, held to $10,000.
    assert fee.bounded(D("100000000") * fee.monthly_rate) == D("10000") / 12
    # $2M: $300 a year, raised to $500.
    assert fee.bounded(D("2000000") * fee.monthly_rate) == D("500") / 12
    # $40M: $6,000, inside both.
    assert fee.bounded(D("40000000") * fee.monthly_rate) == D("40000000") * fee.monthly_rate
    # No bounds, blank, zero or a floor above the cap: today's fee.
    plain, = fees_from_source({"annual_fees": [{**issuer, "min_annual": "", "max_annual": 0}]})
    assert (plain.min_annual, plain.max_annual) == (None, None)
    crossed, = fees_from_source({"annual_fees": [{**issuer, "min_annual": 20000, "max_annual": 10000}]})
    assert (crossed.min_annual, crossed.max_annual) == (None, D("10000"))

    sched = build_loan_schedule(
        principal=D("100000000"), phases=[{"start_loan_month": 0, "end_loan_month": None,
                                           "carry_type": "pi", "rate_pct": 6, "amort_term_years": 30}],
        n_months=24, base_rate_pct=6, base_amort_years=30, terms=PaymentTerms(),
    )
    charges = fees_by_loan_month(sched, lambda m: "pi", D("100000000"), (fee,))
    assert sum(a for m in range(12) for _, a in charges[m]) == pytest.approx(D("10000"))


class _Phase:
    def __init__(self, period_type, months):
        self.period_type = period_type
        self.months = months


TRUSTEE = {"label": "Trustee fee", "rate_pct": 0, "min_annual": 4500}


@pytest.mark.unit
def test_a_flat_yearly_fee_is_a_floor_with_no_percent() -> None:
    """FOLLOWUPS 316: a trustee's $4,500 a year (Evergreen OS p.63) is the
    same amount every month the loan pays, whatever the balance."""
    fee, = fees_from_source({"annual_fees": [{**TRUSTEE, "max_annual": 9000}]})
    assert (fee.rate_pct, fee.min_annual, fee.max_annual) == (D("0"), D("4500"), None)
    # No percent and no floor is still no fee.
    assert fees_from_source({"annual_fees": [{"label": "Zero", "rate_pct": 0}]}) == ()
    sched = build_loan_schedule(
        principal=D("50000000"), phases=[{"start_loan_month": 0, "end_loan_month": None,
                                          "carry_type": "pi", "rate_pct": 6, "amort_term_years": 30}],
        n_months=36, base_rate_pct=6, base_amort_years=30, terms=PaymentTerms(),
    )
    charges = fees_by_loan_month(sched, lambda m: "pi", D("50000000"), (fee,))
    assert all(a == D("375") for m in range(36) for _, a in charges[m])
    # Sizing reads the percent alone, so the flat fee leaves the loan as it is.
    assert monthly_rate_per_dollar((fee,), counted_only=True) == 0
    assert percent_only((fee,))[0].min_annual is None


@pytest.mark.unit
def test_a_fee_floor_does_not_reach_the_per_dollar_coverage_layout() -> None:
    """The every-year coverage test lays a loan out on a stand-in $1M: a
    dollar floor there would read as a share of the loan (a $4,500 fee as
    0.45% of every loan, whatever its size). It reads the percent alone."""
    phases = [_Phase(PeriodType.stabilized, 36)]
    plain = _loan_year_ds_per_dollar(_loan(), phases)
    assert _loan_year_ds_per_dollar(_loan(annual_fees=[TRUSTEE]), phases) == plain
    floored = {**CE, "min_annual": 20000, "max_annual": 30000}
    assert (_loan_year_ds_per_dollar(_loan(annual_fees=[floored]), phases)
            == _loan_year_ds_per_dollar(_loan(annual_fees=[CE]), phases))


@pytest.mark.unit
def test_a_fee_on_all_the_bonds_reads_every_loans_face() -> None:
    """FOLLOWUPS 316: an issuer fee of 5 bp of all the bonds, at least
    $5,000, entered on the senior loan (4252 Crenshaw OS p.179)."""
    fee, = fees_from_source({"annual_fees": [
        {"label": "Issuer fee", "rate_pct": 0.05, "basis": "all_bonds", "min_annual": 5000}]})
    assert fee.basis == "all_bonds"
    sched = build_loan_schedule(
        principal=D("21700000"), phases=[{"start_loan_month": 0, "end_loan_month": None,
                                          "carry_type": "io_only", "rate_pct": 3.75}],
        n_months=24, base_rate_pct=3.75, base_amort_years=30, terms=PaymentTerms(),
    )
    # $36,025,000 of bonds for the first year, then (say) only $2M left.
    face = lambda m: D("36025000") if m < 12 else D("2000000")  # noqa: E731
    charges = fees_by_loan_month(sched, lambda m: "io_only", D("21700000"), (fee,),
                                 all_loans_face=face)
    assert sum(a for m in range(12) for _, a in charges[m]) == pytest.approx(D("18012.50"))
    # 5 bp of $2M is $1,000: the $5,000 floor holds.
    assert sum(a for m in range(12, 24) for _, a in charges[m]) == pytest.approx(D("5000"))
    # Without the deal's other loans it reads this loan's own face.
    alone = fees_by_loan_month(sched, lambda m: "io_only", D("21700000"), (fee,))
    assert sum(a for m in range(12) for _, a in alone[m]) == pytest.approx(D("10850"))


def _loan(**source):
    class _M:
        id = uuid.uuid4()
        label = "Senior"
        vehicle_type = "debt"
        active_phase_start = "acquisition"
        carry = {"schedule": [{"label": "PI", "carry_type": "pi",
                               "duration": {"type": "remainder"}, "rate_pct": 6.0,
                               "amort_term_years": 30}]}
    _M.source = {"amount": "1000000", "interest_rate_pct": 6.0, "amort_term_years": 30, **source}
    return _M()


@pytest.mark.unit
def test_counted_fees_join_debt_service_in_the_coverage_tests() -> None:
    plain = _loan()
    counted = _loan(annual_fees=[CE, SERVICING])
    uncounted = _loan(annual_fees=[{**CE, "counts_in_coverage": False}])
    assert _fee_factor(plain) == 0
    assert _fee_factor(counted) == D("0.67") / 1200
    assert _fee_factor(uncounted) == 0
    assert _fee_factor(uncounted, counted_only=False) == D("0.45") / 1200

    base = _sum_fixed_debt_ds_annual([plain])
    assert _sum_fixed_debt_ds_annual([uncounted]) == base
    assert abs(_sum_fixed_debt_ds_annual([counted]) - base - D("6700")) < D("0.001")

    phases = [_Phase(PeriodType.stabilized, 36)]
    y_plain = _loan_year_ds_per_dollar(plain, phases)
    y_fee = _loan_year_ds_per_dollar(counted, phases)
    assert len(y_fee) == 3
    # Year 1: the full 0.22% on the face plus 0.45% on a balance just under it.
    extra = [f - p for f, p in zip(y_fee, y_plain)]
    assert D("0.00665") < extra[0] < D("0.0067")
    assert extra[2] < extra[1] < extra[0]  # the balance-based fee falls


# ── Full compute ─────────────────────────────────────────────────────────────

async def _seed(session: AsyncSession, source_extra: dict, *, custom_payments: bool = False,
                mode: str = "dscr_capped"):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Loan fees")
    deal_model, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == deal_model.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.debt_sizing_mode = mode
    carry: dict = {"schedule": [{"label": "PI", "carry_type": "pi",
                                 "duration": {"type": "remainder"}, "rate_pct": 6.0,
                                 "amort_term_years": 30}]}
    if custom_payments:
        carry["payments"] = {"interest_every_months": 6, "principal_every_months": 12}
    loan = CapitalModule(
        scenario_id=deal_model.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "3000000", "interest_rate_pct": 6.0, "amort_term_years": 30,
                "hold_term_years": 30, "auto_size": True, "binding_constraint": "gap_fill",
                "dscr_min": 1.20, **source_extra},
        carry=carry,
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    # Big enough that coverage, not the gap, decides the loan.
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
    # A plain copy: a later seed in the same test expires the ORM object.
    return deal_id, dict((await session.get(CapitalModule, loan_id)).source)


async def _dscr(session, deal_id) -> Decimal:
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == deal_id)
    )).scalars().first()
    return D(str(out.dscr))


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.parametrize("mode", ["dscr_capped", "dual_constraint"])
async def test_counted_fees_shrink_the_loan_to_the_same_coverage(session: AsyncSession, mode: str) -> None:
    extra = {"ltv_pct": 100} if mode == "dual_constraint" else {}
    plain_id, plain = await _seed(session, dict(extra), mode=mode)
    fee_id, feed = await _seed(session, {**extra, "annual_fees": [CE, SERVICING]}, mode=mode)
    p0, p1 = D(str(plain["amount"])), D(str(feed["amount"]))
    assert 0 < p1 < p0
    # Same coverage floor, a dearer loan: par falls by the payment-factor ratio.
    r = D("0.005")
    pmt = r * (1 + r) ** 360 / ((1 + r) ** 360 - 1)
    assert abs(p1 / p0 - pmt / (pmt + D("0.67") / 1200)) < D("0.0005")
    # Reported coverage counts the fees too: both loans were sized to the
    # same floor, so both deals report the same coverage. (The seeded deal's
    # reported figure is on its realised NOI, not the sizer's estimate.)
    assert abs(await _dscr(session, plain_id) - await _dscr(session, fee_id)) < D("0.0005")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_uncounted_fee_leaves_the_loan_alone_but_is_still_paid(session: AsyncSession) -> None:
    _plain_id, plain = await _seed(session, {})
    deal_id, loan = await _seed(session, {"annual_fees": [{**CE, "counts_in_coverage": False}]})
    assert loan["amount"] == plain["amount"]
    fee_lines = list((await session.execute(
        select(CashFlowLineItem).where(
            CashFlowLineItem.scenario_id == deal_id,
            CashFlowLineItem.label == "Senior — Credit enhancement fee",
        )
    )).scalars())
    assert fee_lines and all(str(getattr(li.category, "value", li.category)) == "debt_service"
                             for li in fee_lines)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_fees_are_paid_with_debt_service_each_month(session: AsyncSession) -> None:
    # Uncounted, so both deals carry the same loan and only the fees differ.
    off = {"counts_in_coverage": False}
    plain_id, plain = await _seed(session, {})
    deal_id, loan = await _seed(session, {"annual_fees": [{**CE, **off}, {**SERVICING, **off}]})
    assert loan["amount"] == plain["amount"]
    par = D(str(loan["amount"]))

    async def rows(scenario_id):
        return list((await session.execute(
            select(CashFlow).where(CashFlow.scenario_id == scenario_id).order_by(CashFlow.period)
        )).scalars())

    base, with_fees = await rows(plain_id), await rows(deal_id)
    assert len(base) == len(with_fees)
    fee_by_period: dict[int, Decimal] = {}
    for li in (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == deal_id)
    )).scalars():
        if (li.adjustments or {}).get("loan_fee"):
            fee_by_period[li.period] = fee_by_period.get(li.period, D(0)) + D(str(li.net_amount))
    assert fee_by_period
    for b, f in zip(base, with_fees):
        fee = fee_by_period.get(f.period, D(0))
        assert abs(D(str(f.debt_service)) - D(str(b.debt_service)) - fee) < D("0.01")
        assert abs(D(str(f.net_cash_flow)) - D(str(b.net_cash_flow)) + fee) < D("0.01")
    # First paying month: 0.67% a year on the full loan.
    first = fee_by_period[min(fee_by_period)]
    assert abs(first - par * D("0.67") / 1200) < D("0.01")
    # A year of fees is a little under 0.67% of the loan (the balance falls).
    year = sum(fee_by_period[p] for p in sorted(fee_by_period)[:12])
    assert par * D("0.0066") < year <= par * D("0.0067")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_every_year_test_counts_the_fees(session: AsyncSession) -> None:
    _id0, plain = await _seed(session, {"dscr_test": "every_year"}, custom_payments=True)
    _id1, feed = await _seed(
        session, {"dscr_test": "every_year", "annual_fees": [CE, SERVICING]}, custom_payments=True,
    )
    assert 0 < D(str(feed["amount"])) < D(str(plain["amount"]))
    table = feed["coverage_by_year"]
    tested = [r for r in table if r["tested"] and r["dscr"] is not None]
    assert tested and min(D(r["dscr"]) for r in tested) >= D("1.199")
    bind = next(r for r in table if r["year"] == feed["dscr_binding_year"])
    assert D("1.199") <= D(bind["dscr"]) < D("1.21"), bind


@pytest.mark.asyncio
@pytest.mark.integration
async def test_an_empty_fee_list_is_no_fees(session: AsyncSession) -> None:
    plain_id, plain = await _seed(session, {})
    empty_id, empty = await _seed(session, {"annual_fees": []})
    assert empty["amount"] == plain["amount"]
    assert await _dscr(session, empty_id) == await _dscr(session, plain_id)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_loan_cost_summary_reports_the_rate_with_fees(session: AsyncSession) -> None:
    _id0, plain = await _seed(session, {})
    _id1, feed = await _seed(session, {"annual_fees": [{**CE, "counts_in_coverage": False}]})
    assert "all_in_with_fees_pct" not in plain["loan_cost"]
    cost = feed["loan_cost"]
    # 0.45% a year on the balance: the all-in rate rises by about that much.
    lift = D(str(cost["all_in_with_fees_pct"])) - D(str(cost["all_in_tic_pct"]))
    assert D("0.40") < lift < D("0.50"), cost
    assert cost["total_annual_fees"] > 0
    assert cost["all_in_tic_pct"] == plain["loan_cost"]["all_in_tic_pct"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_flat_fee_is_paid_but_leaves_the_loan_alone(session: AsyncSession) -> None:
    _plain_id, plain = await _seed(session, {})
    deal_id, loan = await _seed(session, {"annual_fees": [TRUSTEE]})
    assert loan["amount"] == plain["amount"]
    fee_lines = list((await session.execute(
        select(CashFlowLineItem).where(
            CashFlowLineItem.scenario_id == deal_id,
            CashFlowLineItem.label == "Senior — Trustee fee",
        )
    )).scalars())
    assert fee_lines and all(abs(abs(D(str(li.net_amount))) - D("375")) < D("0.01")
                             for li in fee_lines)
    # The loan's cost summary counts it too: $4,500 a year.
    total = D(str(loan["loan_cost"]["total_annual_fees"]))
    years = D(len(fee_lines)) / 12
    assert abs(total / years - D("4500")) < D("5"), (total, years)

