"""Junior bond rules from five real closings' junior papers (FOLLOWUPS 401).

The memoranda of Elliot Baymeadows, Clipper Cove, Evergreen Heights, Paddock
Club & Fairways and 4252 Crenshaw print six rules the engine could not
represent. Each is an opt-in setting on a loan paid from leftover cash
(``source.leftover_cash``), off by default:

1. reserves held with the loan earn interest, booked in the cash flow so the
   juniors' share counts it (``reserves.earnings_rate_pct``);
2. a target paydown schedule (``target_balances``), interest then on the
   lower balance;
3. a current-pay rate below the accruing rate (``current_rate_pct``), the
   excess going to pay down a loan marked ``redeemed_from_surplus``;
4. overdue interest at the coupon plus a spread (``overdue_spread_pct``);
5. the reserves released at payoff (``reserves.released_at_payoff``);
6. several fees behind a loan (``fee_after`` as a list) and a deposit ahead
   of it (``deposit_before``).

Pure checks on ``app/engines/equity_flows.py``, then one full compute where
the waterfall and the levered series must pay alike.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import (
    HELD_RESERVES_EARNINGS_SUFFIX,
    HELD_RESERVES_RELEASE_SUFFIX,
    compute_cash_flows,
)
from app.engines.equity_flows import (
    Funder,
    LeftoverCashTerms,
    LeftoverFee,
    TargetSchedule,
    equity_series,
    funders_in_stack_order,
    held_reserves,
    leftover_cash_accrue,
    leftover_cash_terms,
)
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType, WaterfallResult
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


def _note(terms: LeftoverCashTerms, par: str = "1000000") -> Funder:
    """A junior already funded at closing, repaid at the sale."""
    return Funder(kind="capped", cap=D(par), funded=D(par), principal_owed=D(par),
                  payoff_fraction=D("1"), leftover=terms)


# ── Reading the settings ─────────────────────────────────────────────────────

@pytest.mark.unit
def test_every_new_setting_is_off_by_default() -> None:
    plain = leftover_cash_terms({"interest_rate_pct": 7.5, "leftover_cash": {
        "share_pct": 75, "share_of": "pool", "pays": "interest",
        "fee_after": {"label": "Administrator fee", "annual_amount": 75000}}})
    assert plain.more_fees == () and plain.deposit is None and plain.target is None
    assert plain.current_rate is None and plain.overdue_spread == 0 and plain.surplus is False
    assert plain.fees == (plain.fee,)
    assert held_reserves({"interest_rate_pct": 7.5, "leftover_cash": {}}) is None


@pytest.mark.unit
def test_the_settings_are_read() -> None:
    terms = leftover_cash_terms({"interest_rate_pct": 10, "leftover_cash": {
        "share_pct": 75, "share_of": "pool",
        "fee_after": [
            {"label": "Managing Member fee", "annual_amount": 55296, "growth_pct": 3,
             "cumulative": True},
            {"label": "Incentive fee", "revenue_pct": 1, "cumulative": True},
            {"label": "Asset manager fee", "annual_amount": 150000, "cumulative": True},
        ],
        "deposit_before": {"label": "Capital expense deposit", "annual_amount": 28800,
                           "growth_pct": 3, "cumulative": True},
        "target_balances": {"every_months": 6, "first_month": 6,
                            "balances": [15250000, 15250000, 15190000]},
        "current_rate_pct": 7, "overdue_spread_pct": 2, "redeemed_from_surplus": True,
    }})
    assert [f.label for f in terms.fees] == [
        "Managing Member fee", "Incentive fee", "Asset manager fee"]
    assert terms.fee.label == "Managing Member fee"
    assert terms.deposit == LeftoverFee(annual_amount=D("28800"), growth=D("0.03"),
                                        cumulative=True, label="Capital expense deposit")
    assert terms.target == TargetSchedule(6, 6, (D("15250000"), D("15250000"), D("15190000")))
    assert (terms.current_rate, terms.overdue_spread, terms.surplus) == (D("0.07"), D("0.02"), True)
    # A deposit without a label is a "Deposit"; nonsense schedules are none.
    assert leftover_cash_terms({"leftover_cash": {"deposit_before": {
        "annual_amount": 100}}}).deposit.label == "Deposit"
    for bad in ({"balances": []}, {"balances": [-1]}, {"balances": [1], "every_months": 0},
                {"balances": ["x"]}):
        assert leftover_cash_terms({"leftover_cash": {"target_balances": bad}}).target is None
    reserves = held_reserves({"leftover_cash": {"reserves": {
        "amount": 1235503.27, "earnings_rate_pct": 4.5, "released_at_payoff": True}}})
    assert (reserves.amount, reserves.earnings_rate, reserves.released_at_payoff) == (
        D("1235503.27"), D("0.045"), True)
    # Neither earning nor coming back: nothing to do. Not on a scheduled loan.
    assert held_reserves({"leftover_cash": {"reserves": {"amount": 1000}}}) is None
    assert held_reserves({"reserves": {"amount": 1000, "earnings_rate_pct": 4}}) is None


# ── Rule 2: a target paydown schedule ────────────────────────────────────────

@pytest.mark.unit
def test_the_schedule_sets_aside_each_dates_amount_evenly_and_exactly() -> None:
    # Evergreen's first dates: 19,175,000 par; 19,155,000 after month 6,
    # 19,125,000 after month 12.
    t = TargetSchedule(6, 6, (D("19155000"), D("19125000")))
    first = [t.set_aside_in_month(m, D("19175000")) for m in range(1, 7)]
    second = [t.set_aside_in_month(m, D("19175000")) for m in range(7, 13)]
    assert sum(first) == D("20000") and sum(second) == D("30000")
    assert max(first) - min(first) <= D("0.01")
    assert t.set_aside_in_month(13, D("19175000")) == 0      # past the last date
    assert [t.date_index(m) for m in (5, 6, 11, 12, 18)] == [None, 0, None, 1, None]


@pytest.mark.unit
def test_interest_falls_on_each_date_to_the_target_balance() -> None:
    """Clipper Cove's Class A (LOM pdf 26-27): 7.5%, paid down from cash to
    the Target Outstanding Balance each May 1 and Nov 1. Year 2's interest
    is 3.75% x (15,250,000 + 15,190,000) = 1,141,500 as printed, not a
    full year on the par."""
    t = TargetSchedule(6, 6, (D("15250000"), D("15250000"), D("15190000"), D("15110000")))
    a = _note(LeftoverCashTerms(annual_rate=D("0.075"), share=D("1"), pool=True,
                                interest_only=True, target=t), par="15250000")
    charged = []
    for _month in range(24):
        owed, principal, paid = a.interest_owed, a.principal_owed, a.paid_from_cash
        equity_series([D("10000000")], [a, Funder(kind="equity")], None)
        interest_paid = (a.paid_from_cash - paid) - (principal - a.principal_owed)
        charged.append(interest_paid + a.interest_owed - owed)
    paid = a.paid_from_cash
    # Interest is paid in full; principal only what the schedule asks.
    assert a.principal_owed == D("15110000")
    assert abs(sum(charged[12:24], D(0)) - D("1141500")) <= D("0.10")
    assert abs(paid - (sum(charged, D(0)) + D("140000"))) <= D("0.01")


@pytest.mark.unit
def test_a_short_month_carries_the_schedule_forward() -> None:
    t = TargetSchedule(2, 2, (D("900"),))
    a = _note(LeftoverCashTerms(annual_rate=D("0"), pool=True, interest_only=True, target=t),
              par="1000")
    # $30 a month: the $100 due by month 2 is paid by month 4.
    equity_series([D("30")] * 4, [a, Funder(kind="equity")], None)
    assert a.principal_owed == D("900")
    assert a.book.target_due == 0


# ── Rule 3: a current-pay rate; the excess redeems Class A ───────────────────

@pytest.mark.unit
def test_class_b_pays_7_percent_and_accrues_10_the_excess_pays_down_class_a() -> None:
    """Class B 10% on its principal, current interest capped at 7% on
    principal plus deferred interest; the share's leftover redeems Class A
    (the Surplus Fund, Clipper LOM pdf 37)."""
    a = _note(LeftoverCashTerms(annual_rate=D("0.06"), share=D("0.75"), pool=True,
                                interest_only=True, surplus=True), par="1200000")
    b = _note(LeftoverCashTerms(annual_rate=D("0.10"), share=D("0.75"), pool=True,
                                compounds=True, current_rate=D("0.07")), par="1200000")
    funders = [a, b, Funder(kind="equity")]
    eq = equity_series([D("40000")], funders, None)
    # Of $30,000: A's $6,000 interest, B's $7,000 (7%), then $17,000 to A's principal.
    assert b.paid_from_cash == D("7000") and b.interest_owed == D("3000")
    assert a.paid_from_cash == D("23000") and a.principal_owed == D("1183000")
    assert eq == [D("10000")]
    # Next month the 7% runs on principal plus the $3,000 deferred.
    equity_series([D("40000")], funders, None)
    assert b.paid_from_cash == D("14000") + D("17.50")
    # Without the mark the excess stays with the owner, as today.
    a2 = _note(LeftoverCashTerms(annual_rate=D("0.06"), share=D("0.75"), pool=True,
                                 interest_only=True), par="1200000")
    b2 = _note(LeftoverCashTerms(annual_rate=D("0.10"), share=D("0.75"), pool=True,
                                 compounds=True, current_rate=D("0.07")), par="1200000")
    assert equity_series([D("40000")], [a2, b2, Funder(kind="equity")], None) == [D("27000")]


@pytest.mark.unit
def test_deferred_interest_is_paid_at_the_sale() -> None:
    b = _note(LeftoverCashTerms(annual_rate=D("0.12"), share=D("1"), current_rate=D("0.06")),
              par="1000")
    eq = equity_series([D("1000"), D("5000")], [b, Funder(kind="equity")], 1)
    # Month 1: $10 interest, $5 paid; month 2 (sale): par + the rest.
    assert eq[0] == D("995")
    assert eq[1] == D("5000") - (D("1000") + D("5") + D("10"))


# ── Rule 4: overdue interest at the coupon plus a spread ─────────────────────

@pytest.mark.unit
def test_overdue_interest_bears_the_coupon_plus_two_percent() -> None:
    at_coupon = LeftoverCashTerms(annual_rate=D("0.075"), compounds=True)
    default_rate = LeftoverCashTerms(annual_rate=D("0.075"), overdue_spread=D("0.02"))
    # $12,000 overdue on $1,000,000: 7.5% on the principal, 9.5% on what is overdue.
    assert leftover_cash_accrue(D("1000000"), D("12000"), at_coupon) == D("18325")
    assert leftover_cash_accrue(D("1000000"), D("12000"), default_rate) == D("18345")
    # Nothing overdue: the coupon alone.
    assert leftover_cash_accrue(D("1000000"), D("0"), default_rate) == D("6250")


# ── Rule 6: several fees behind a loan, a deposit ahead of it ────────────────

@pytest.mark.unit
def test_three_fees_behind_class_b_in_order_and_a_deposit_ahead_of_class_a() -> None:
    """Paddock (LOM pdf 35-36, 120): the $50-a-unit Capital Expense deposit
    first, Class A interest, Class B, then the Managing Member, incentive
    and asset manager fees in that order."""
    a = _note(LeftoverCashTerms(
        annual_rate=D("0.12"), share=D("0.75"), pool=True, interest_only=True,
        deposit=LeftoverFee(annual_amount=D("1200"), label="Capital expense deposit")))
    b = _note(LeftoverCashTerms(
        annual_rate=D("0.06"), share=D("0.75"), pool=True, interest_only=True,
        fee=LeftoverFee(annual_amount=D("1200"), cumulative=True, label="Managing Member"),
        more_fees=(LeftoverFee(annual_amount=D("0"), revenue_share=D("0.01"), label="Incentive"),
                   LeftoverFee(annual_amount=D("2400"), label="Asset manager"))))
    fees: list = []
    eq = equity_series([D("20000")], [a, b, Funder(kind="equity")], None, fees=fees,
                       revenue=[D("50000")])
    # 75% of $20,000 = $15,000: deposit 100, A 10,000, B 5,000 ... nothing left for fees.
    assert a.paid_from_cash == D("10000") and b.paid_from_cash == D("4900")
    assert fees == [D("100")] and eq == [D("5000")]
    assert b.book.fees_owed == [D("100"), D("0"), D("0")]   # only the cumulative one carries
    fees = []
    equity_series([D("30000")], [a, b, Funder(kind="equity")], None, fees=fees,
                  revenue=[D("50000")])
    # $22,500: deposit 100, A 10,000, B 5,100 (its 100 short last month), then
    # the Managing Member's 200 (100 carried), the incentive's 500, the asset manager's 200.
    assert b.book.fees_owed == [0, 0, 0]
    assert fees == [D("100") + D("200") + D("500") + D("200")]



# ── Full compute: the waterfall pays what the levered series takes ───────────

def _debt(dm_id, label, pos, amount, **source):
    return CapitalModule(
        scenario_id=dm_id, label=label, vehicle_type=VehicleType.debt.value,
        stack_position=pos,
        source={"amount": str(amount), "amort_term_years": 40, "hold_term_years": 30,
                "auto_size": False, **source},
        carry={"carry_type": "pi"},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )


async def _paid(session, dm_id, module_id) -> dict[int, Decimal]:
    rows = (await session.execute(
        select(WaterfallResult.period, WaterfallResult.cash_distributed)
        .where(WaterfallResult.scenario_id == dm_id,
               WaterfallResult.capital_module_id == module_id)
    )).all()
    out: dict[int, Decimal] = {}
    for p, c in rows:
        out[p] = out.get(p, D("0")) + D(str(c))
    return out


async def seed_all_rules(session: AsyncSession) -> dict:
    """A deal with every rule on: a senior loan, Class A (interest only,
    a deposit ahead, a target schedule, reserves held that earn and come
    back, overdue at 2% more, redeemed from surplus, a fee behind) and Class
    B (10% paid at 7%, two fees behind, redeemed from surplus), 75% of the
    leftover cash shared. Computed; returns ids and Equity Required."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Junior rules 401")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    pool = {"share_pct": 75, "share_of": "pool"}
    senior = _debt(dm.id, "Senior", 1, 400000, interest_rate_pct=6.0)
    class_a = _debt(dm.id, "Junior Class A", 2, 300000, interest_rate_pct=5.0, leftover_cash={
        **pool, "pays": "interest", "redeemed_from_surplus": True, "overdue_spread_pct": 2,
        "deposit_before": {"label": "Capital expense deposit", "annual_amount": 1200,
                           "growth_pct": 3, "cumulative": True},
        "target_balances": {"every_months": 6, "balances": [295000, 290000, 280000, 270000]},
        "reserves": {"amount": 60000, "earnings_rate_pct": 4.5, "released_at_payoff": True},
        "fee_after": {"label": "Administrator fee", "annual_amount": 3000, "growth_pct": 3},
    })
    class_b = _debt(dm.id, "Junior Class B", 3, 200000, interest_rate_pct=10.0, leftover_cash={
        **pool, "compounds": True, "current_rate_pct": 7, "redeemed_from_surplus": True,
        "fee_after": [{"label": "Managing Member fee", "annual_amount": 1000, "cumulative": True},
                      {"label": "Asset manager fee", "annual_amount": 2000}],
    })
    session.add_all([senior, class_a, class_b])
    session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D("3000000"),
                        phase="acquisition", cost_category="hard"))
    await session.flush()
    for m, amt in ((senior, "400000"), (class_a, "300000"), (class_b, "200000")):
        session.add(CapitalModuleProject(capital_module_id=m.id, project_id=project.id,
                                         amount=D(amt), auto_size=False))
    await session.flush()
    ids = {"dm": dm.id, "a": class_a.id, "b": class_b.id, "senior": senior.id}
    await compute_cash_flows(dm.id, session)
    ids["equity_required"] = D(str((await session.execute(
        select(OperationalOutputs.equity_required).where(OperationalOutputs.scenario_id == dm.id)
    )).scalar_one() or 0))
    await compute_waterfall(dm.id, session)
    await session.commit()
    session.expire_all()
    return ids


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_waterfall_and_the_levered_series_apply_every_rule_alike(
    session: AsyncSession,
) -> None:
    ids = await seed_all_rules(session)
    dm_id, a_id, b_id, senior_id = ids["dm"], ids["a"], ids["b"], ids["senior"]
    eq_required = ids["equity_required"]

    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    items = (await session.execute(
        select(CashFlowLineItem).where(CashFlowLineItem.scenario_id == dm_id))).scalars().all()
    modules = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id)
    )).scalars().all()
    exit_idx = next(i for i, r in enumerate(rows) if r.period_type == PeriodType.exit)
    sale = rows[exit_idx].period

    # Rules 1 and 5: the reserves' earnings each month after closing, and
    # the reserves themselves at the sale, in the cash.
    earned = {i.period: D(str(i.net_amount)) for i in items
              if i.label == f"Junior Class A{HELD_RESERVES_EARNINGS_SUFFIX}"}
    assert sorted(earned) == list(range(1, sale + 1))
    assert set(earned.values()) == {D("225.00")}                    # 4.5% of $60,000 / 12
    released = [i for i in items if i.label == f"Junior Class A{HELD_RESERVES_RELEASE_SUFFIX}"]
    assert [(i.period, D(str(i.net_amount))) for i in released] == [(sale, D("60000.00"))]

    ncf = [D(str(r.net_cash_flow)) for r in rows]
    funders = funders_in_stack_order(modules, {senior_id: D("1")})
    fees: list = []
    series = equity_series(ncf, funders, exit_idx, equity_first=eq_required, fees=fees,
                           closing_index=0)
    paid_a, paid_b = await _paid(session, dm_id, a_id), await _paid(session, dm_id, b_id)
    operating = [i for i, r in enumerate(rows) if i != exit_idx and ncf[i] > 0]
    assert operating
    for i in operating:
        period = rows[i].period
        took = paid_a.get(period, D("0")) + paid_b.get(period, D("0")) + fees[i]
        assert took == ncf[i] - series[i], period
        assert took <= (ncf[i] * D("0.75")).quantize(D("0.01")) + D("0.01"), period
    a_mod = next(m for m in modules if m.id == a_id)
    b_mod = next(m for m in modules if m.id == b_id)
    # Rule 2: by month 24 the schedule has asked $30,000 of Class A; the
    # thin cash here pays part of it, and the rest is carried forward.
    before_sale = funders_in_stack_order(modules, {senior_id: D("1")})
    equity_series(ncf[:25], before_sale, None, equity_first=eq_required, closing_index=0)
    a_then = before_sale[1]
    assert a_then.leftover.target is not None
    assert D("270000") < a_then.principal_owed < D("300000")
    assert abs(D("300000") - a_then.principal_owed + a_then.book.target_due
               + a_then.book.target_pending - D("30000")) < D("0.05")
    # Rule 6: the deposit's own record, and each of Class B's fees.
    assert a_mod.source["leftover_cash_deposit_paid"]["label"] == "Capital expense deposit"
    record = b_mod.source["leftover_cash_fee_paid"]
    assert record["label"] == "Managing Member fee and Asset manager fee"
    assert [f["label"] for f in record["by_fee"]] == ["Managing Member fee", "Asset manager fee"]
    assert abs(sum(D(f["total"]) for f in record["by_fee"]) - D(record["total"])) <= 1
    # Every dollar of both juniors is repaid by the sale, the release in that month's cash.
    assert sum(paid_a.values(), D(0)) > D("300000")
    assert sum(paid_b.values(), D(0)) > D("200000")
