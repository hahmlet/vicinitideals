"""Junior bonds paid the way the bond documents pay them (FOLLOWUPS 285).

In the Freddie-enhanced 501(c)(3) deals the junior classes and the sponsor's
administration fee share ONE slice of surplus cash ("Available Cash Flow" =
75% of what is left after the senior obligations), in order: first junior
class interest, the administration fee (growing 3% a year), then the
sponsor's unsecured class. The other 25% stays with the owner.

The answer key is the ten-year illustration in the Freddie bible
(fundingoregon ``freddie-ce-bible/10-official-statements.md``, "the same
$1,000,000 of NOI over 10 years"), rebuilt here to the dollar. The levered
series (``app/engines/equity_flows.py``) and the waterfall must pay alike.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.engines.equity_flows import (
    Funder,
    LeftoverCashTerms,
    LeftoverFee,
    equity_series,
    funders_in_stack_order,
    leftover_cash_budget,
    leftover_cash_terms,
)
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType, WaterfallResult
from app.models.cashflow import CashFlow, OperationalOutputs, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal

# The bible's illustration: NOI, and what is left after a flat $655,000
# senior layer (interest, Freddie and other fees, the small taxable loan).
NOI = [1000000, 1030000, 1060900, 1092727, 1125509, 1159274, 1194052, 1229874, 1266770, 1304773]
SENIOR_LAYER = 655000
# Year: (held back for the owner, Class A paid, admin fee paid, Class B paid).
SHARE_75 = [
    (86250, 258750, 0, 0),
    (93750, 281250, 0, 0),
    (101475, 288000, 16425, 0),
    (109432, 288000, 40295, 0),
    (117627, 288000, 56275, 8606),
    (126069, 288000, 57964, 32242),
    (134763, 288000, 59703, 56587),
    (143718, 288000, 61494, 81662),
    (152943, 288000, 63339, 107489),
    (162443, 288000, 65239, 134091),
]


def _stack(share: str):
    """Class A $3.6M at 8% (interest only from cash, $288,000 a year), the
    $50,000 fee growing 3% behind it, then Class B $4.0M: all three paid
    from one ``share`` of surplus cash. Already funded at closing."""
    pool = D(share)
    a = Funder(
        kind="capped", cap=D("3600000"), funded=D("3600000"), principal_owed=D("3600000"),
        payoff_fraction=D("1"),
        leftover=LeftoverCashTerms(
            annual_rate=D("0.08"), share=pool, pool=True, interest_only=True, cumulative=False,
            fee=LeftoverFee(annual_amount=D("50000"), growth=D("0.03"), label="Administrator fee"),
        ),
    )
    b = Funder(
        kind="capped", cap=D("4000000"), funded=D("4000000"), principal_owed=D("4000000"),
        payoff_fraction=D("1"),
        leftover=LeftoverCashTerms(annual_rate=D("0.08"), share=pool, pool=True),
    )
    return a, b, [a, b, Funder(kind="equity")]


def _run_years(funders, a, b):
    """One row per year: (owner keeps, Class A paid, fee paid, Class B paid)."""
    rows = []
    for noi in NOI:
        month = (D(noi) - SENIOR_LAYER) / 12
        before = (a.paid_from_cash, a.fee_paid, b.paid_from_cash)
        owner = sum(equity_series([month] * 12, funders, None), D("0"))
        rows.append((owner, a.paid_from_cash - before[0], a.fee_paid - before[1],
                     b.paid_from_cash - before[2]))
    return rows


# ── Pure series ──────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_the_bibles_ten_year_table_at_a_75_percent_share() -> None:
    a, b, funders = _stack("0.75")
    for year, (got, want) in enumerate(zip(_run_years(funders, a, b), SHARE_75, strict=True), 1):
        for name, g, w in zip(("owner", "class A", "fee", "class B"), got, want, strict=True):
            # Monthly cents against a table in whole dollars.
            assert abs(g - w) <= 2, (year, name, g, w)
    # Class A was paid interest only: every dollar of principal is still owed.
    assert a.principal_owed == D("3600000") and a.interest_owed == 0 and a.fee_owed == 0


@pytest.mark.unit
def test_the_bibles_reading_at_an_85_percent_share() -> None:
    a, b, funders = _stack("0.85")
    rows = _run_years(funders, a, b)
    # "Class A is paid in full from year 1, the administrator fee is paid in
    # full from year 3, and Class B starts in year 3 and reaches about
    # $199,000 in year 10."
    assert all(abs(r[1] - 288000) <= 1 for r in rows)
    assert rows[0][2] < 50000 and rows[1][2] < 51500
    assert abs(rows[2][2] - D("53045")) <= 1
    assert rows[0][3] == 0 and rows[1][3] == 0 and rows[2][3] > 0
    assert abs(rows[9][3] - 199068) <= 2
    # The held-back 15% runs from about $52,000 to $97,000.
    assert abs(rows[0][0] - 51750) <= 1 and abs(rows[9][0] - 97466) <= 1


@pytest.mark.unit
def test_a_pool_share_is_of_the_whole_months_cash_not_of_what_is_left() -> None:
    reaching = LeftoverCashTerms(annual_rate=D("0"), share=D("0.75"))
    pool = LeftoverCashTerms(annual_rate=D("0"), share=D("0.75"), pool=True)
    # $1,000 of leftover cash, $600 already paid to a loan ahead.
    assert leftover_cash_budget(D("400"), reaching, D("1000"), D("600")) == D("300")
    assert leftover_cash_budget(D("400"), pool, D("1000"), D("600")) == D("150")
    # The pool is used up: nothing more, even with cash left.
    assert leftover_cash_budget(D("200"), pool, D("1000"), D("800")) == 0
    # Alone in the order the two mean the same thing.
    assert leftover_cash_budget(D("1000"), pool, D("1000"), D("0")) == D("750")
    assert leftover_cash_budget(D("1000"), reaching, D("1000"), D("0")) == D("750")


@pytest.mark.unit
def test_the_settings_are_read_and_default_to_todays_rules() -> None:
    plain = leftover_cash_terms({"interest_rate_pct": 6, "leftover_cash": {}})
    assert (plain.pool, plain.interest_only, plain.cumulative, plain.fee) == (False, False, True, None)
    terms = leftover_cash_terms({"interest_rate_pct": 7.5, "leftover_cash": {
        "share_pct": 75, "share_of": "pool", "pays": "interest", "cumulative": False,
        "fee_after": {"label": "Project administrator fee", "annual_amount": 55000,
                      "growth_pct": 3, "growth_years": 10, "cumulative": True},
    }})
    assert (terms.pool, terms.interest_only, terms.cumulative) == (True, True, False)
    assert terms.fee == LeftoverFee(
        annual_amount=D("55000"), growth=D("0.03"), growth_years=10, cumulative=True,
        label="Project administrator fee",
    )
    # $55,000 in year one, 3% more each year for ten years, then level.
    assert terms.fee.due_in_month(0) == D("4583.33")
    assert terms.fee.due_in_month(12) == D("4720.83")
    assert terms.fee.due_in_month(10 * 12) == terms.fee.due_in_month(25 * 12)
    # A fee with no amount is no fee.
    assert leftover_cash_terms({"leftover_cash": {"fee_after": {"growth_pct": 3}}}).fee is None


@pytest.mark.unit
def test_a_fee_that_builds_up_is_caught_up_and_settled_at_the_sale() -> None:
    def note(cumulative: bool) -> Funder:
        return Funder(
            kind="capped", cap=D("1000"), funded=D("1000"), principal_owed=D("1000"),
            payoff_fraction=D("1"),
            leftover=LeftoverCashTerms(
                annual_rate=D("0"), interest_only=True,
                fee=LeftoverFee(annual_amount=D("1200"), cumulative=cumulative),
            ),
        )

    # $100 a month due; cash of 40, 40, 500, then a sale.
    ncf = [D("40"), D("40"), D("500"), D("5000")]
    lapsing, building = note(False), note(True)
    fees_a: list = []
    fees_b: list = []
    eq_a = equity_series(ncf, [lapsing, Funder(kind="equity")], 3, fees=fees_a)
    eq_b = equity_series(ncf, [building, Funder(kind="equity")], 3, fees=fees_b)
    # Lapsing: each month pays what it can of that month's $100 only.
    assert fees_a == [D("40"), D("40"), D("100"), D("100")]
    # Building: the $120 missed is caught up in the third month.
    assert fees_b == [D("40"), D("40"), D("220"), D("100")]
    assert eq_a == [D("0"), D("0"), D("400"), D("5000") - D("1000") - D("100")]
    assert eq_b == [D("0"), D("0"), D("280"), D("5000") - D("1000") - D("100")]



@pytest.mark.unit
def test_a_fee_can_be_a_share_of_each_months_income() -> None:
    """FOLLOWUPS 309: a property manager's incentive fee of 1% of income,
    paid from the surplus behind the loan, alone or on top of a fixed fee."""
    share = leftover_cash_terms({"leftover_cash": {"fee_after": {
        "label": "Incentive fee", "revenue_pct": 1}}}).fee
    assert share is not None and share.annual_amount == 0
    assert share.revenue_share == D("0.01")
    assert share.due_in_month(0) == 0  # no income given: nothing
    assert share.due_in_month(0, D("123456.78")) == D("1234.57")
    both = leftover_cash_terms({"leftover_cash": {"fee_after": {
        "annual_amount": 150000, "revenue_pct": 1}}}).fee
    assert both.due_in_month(5, D("100000")) == D("12500") + D("1000")
    # Nonsense is held in: never above a quarter of income, never negative.
    assert leftover_cash_terms({"leftover_cash": {"fee_after": {
        "revenue_pct": 90}}}).fee.revenue_share == D("0.25")
    assert leftover_cash_terms({"leftover_cash": {"fee_after": {"revenue_pct": -2}}}).fee is None

    # In the series: month by month, what is owed follows that month's income.
    note = Funder(
        kind="capped", cap=D("1000"), funded=D("1000"), principal_owed=D("1000"),
        payoff_fraction=D("1"),
        leftover=LeftoverCashTerms(annual_rate=D("0"), interest_only=True, fee=share),
    )
    fees: list = []
    equity_series([D("500"), D("500"), D("5000")], [note, Funder(kind="equity")], 2,
                  fees=fees, revenue=[D("10000"), D("20000"), D("30000")])
    assert fees == [D("100"), D("200"), D("300")]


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


@pytest.mark.asyncio
@pytest.mark.integration
async def test_waterfall_and_levered_series_pay_the_juniors_alike(session: AsyncSession) -> None:
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Junior bonds")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    pool = {"share_pct": 60, "share_of": "pool"}
    senior = _debt(dm.id, "Senior", 1, 400000, interest_rate_pct=6.0)
    class_a = _debt(dm.id, "Junior Class A", 2, 300000, interest_rate_pct=5.0, leftover_cash={
        **pool, "pays": "interest",
        "fee_after": {"label": "Administrator fee", "annual_amount": 6000, "growth_pct": 3},
    })
    class_b = _debt(dm.id, "Junior Class B", 3, 200000, interest_rate_pct=4.0, leftover_cash=pool)
    session.add_all([senior, class_a, class_b])
    session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D("3000000"),
                        phase="acquisition", cost_category="hard"))
    await session.flush()
    for m, amt in ((senior, "400000"), (class_a, "300000"), (class_b, "200000")):
        session.add(CapitalModuleProject(capital_module_id=m.id, project_id=project.id,
                                         amount=D(amt), auto_size=False))
    await session.flush()
    dm_id, a_id, b_id, senior_id = dm.id, class_a.id, class_b.id, senior.id
    await compute_cash_flows(dm_id, session)
    eq_required = D(str((await session.execute(
        select(OperationalOutputs.equity_required).where(OperationalOutputs.scenario_id == dm_id)
    )).scalar_one() or 0))
    await compute_waterfall(dm_id, session)
    await session.commit()
    session.expire_all()

    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    modules = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id)
    )).scalars().all()
    ncf = [D(str(r.net_cash_flow)) for r in rows]
    exit_idx = next(i for i, r in enumerate(rows) if r.period_type == PeriodType.exit)
    funders = funders_in_stack_order(modules, {senior_id: D("1")})
    fees: list = []
    # Row 0 is the closing month: nothing builds up in it (FOLLOWUPS 324 ruling 1).
    series = equity_series(ncf, funders, exit_idx, equity_first=eq_required, fees=fees, closing_index=0)

    paid_a, paid_b = await _paid(session, dm_id, a_id), await _paid(session, dm_id, b_id)
    operating = [i for i, r in enumerate(rows) if i != exit_idx and ncf[i] > 0]
    assert operating and any(fees[i] > 0 for i in operating)
    for i in operating:
        period = rows[i].period
        took = paid_a.get(period, D("0")) + paid_b.get(period, D("0")) + fees[i]
        # Loans and the fee together: what the levered series takes from equity ...
        assert took == ncf[i] - series[i], period
        # ... and never more than the 60% the juniors share.
        assert took <= (ncf[i] * D("0.6")).quantize(D("0.01")) + D("0.01"), period
    # Class A is paid interest only from cash: all $300,000 is still owed at
    # the sale and repaid there.
    assert paid_a[rows[exit_idx].period] >= D("300000")
    a_funder = next(f for f in funders if f.leftover is not None and f.leftover.interest_only)
    assert a_funder.funded == D("300000")

    # The fee's own record on the loan.
    a_src = next(m for m in modules if m.id == a_id).source
    record = a_src["leftover_cash_fee_paid"]
    assert record["label"] == "Administrator fee"
    assert abs(D(record["total"]) - sum(fees, D("0"))) <= 1
    assert abs(sum((D(y) for y in record["by_year"]), D("0")) - D(record["total"])) <= len(record["by_year"])
    assert "leftover_cash_fee_paid" not in next(m for m in modules if m.id == b_id).source
