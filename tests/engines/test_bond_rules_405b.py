"""Three more opt-in bond rules (FOLLOWUPS 405b, Steph 12-27: "Build them as
options for how the deal might work. So it's accurate per deal and an option
for the future.").

The five closings' projections differ from their junior papers in three
ways FOLLOWUPS 401 left open. Each is now a setting on a loan paid from
leftover cash (``source.leftover_cash``), off by default:

1. a fee paid from the owner's part (a fee's ``from_owner_share``): after
   every junior loan in the month, from what is left, not from the shared
   slice right behind its loan (Crenshaw's projection pays its fees from the
   borrower's 25%);
2. a fee that steps up each calendar year (a fee's ``steps_on:
   "calendar_year"``), not on the loan's anniversary (Evergreen's "first ten
   fiscal years");
3. reserves whose earnings the senior loans' coverage counts
   (``reserves.counts_in_senior_coverage``), as the projections' senior
   coverage does.

Pure checks on ``app/engines/equity_flows.py``, then full computes: the
waterfall and the levered series pay alike, and with the settings off the
deal computes exactly as before.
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
    held_reserves,
    leftover_cash_terms,
)
from app.engines.waterfall import compute_waterfall
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import CashFlow, OperationalOutputs, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org
from tests.engines.test_junior_rules_401 import _paid

D = Decimal


def _note(terms: LeftoverCashTerms, par: str = "1000000") -> Funder:
    """A junior already funded at closing, repaid at the sale."""
    return Funder(kind="capped", cap=D(par), funded=D(par), principal_owed=D(par),
                  payoff_fraction=D("1"), leftover=terms)


# ── Reading the settings ─────────────────────────────────────────────────────

@pytest.mark.unit
def test_the_three_settings_are_off_by_default() -> None:
    terms = leftover_cash_terms({"interest_rate_pct": 7.5, "leftover_cash": {
        "share_pct": 75, "share_of": "pool",
        "fee_after": {"label": "Administrator fee", "annual_amount": 55000, "growth_pct": 3}}})
    fee = terms.fee
    assert (fee.from_owner_share, fee.calendar_steps, fee.first_calendar_month) == (False, False, None)
    assert terms.owner_fees is False
    held = held_reserves({"leftover_cash": {"reserves": {"amount": 1000, "earnings_rate_pct": 4}}})
    assert held.counts_in_coverage is False


@pytest.mark.unit
def test_the_three_settings_are_read() -> None:
    src = {"interest_rate_pct": 7.5, "leftover_cash_first_month": "2026-10", "leftover_cash": {
        "share_pct": 75, "share_of": "pool",
        "fee_after": [
            {"label": "Asset manager fee", "annual_amount": 75000, "growth_pct": 3,
             "from_owner_share": True},
            {"label": "Administrator fee", "annual_amount": 275000, "growth_pct": 3,
             "steps_on": "calendar_year"},
        ],
        # A deposit is always taken ahead of its loan, never from the owner.
        "deposit_before": {"annual_amount": 100, "from_owner_share": True,
                           "steps_on": "calendar_year"},
        "reserves": {"amount": 764087.22, "earnings_rate_pct": 3.77,
                     "counts_in_senior_coverage": True},
    }}
    terms = leftover_cash_terms(src)
    owner, admin = terms.fees
    assert owner.from_owner_share and not owner.calendar_steps
    assert admin.calendar_steps and not admin.from_owner_share
    assert admin.first_calendar_month == 10 and terms.owner_fees
    assert terms.deposit.from_owner_share is False and terms.deposit.calendar_steps
    assert held_reserves(src).counts_in_coverage is True
    # Earning nothing, there is nothing to count.
    assert held_reserves({"leftover_cash": {"reserves": {
        "amount": 1000, "released_at_payoff": True,
        "counts_in_senior_coverage": True}}}).counts_in_coverage is False
    # A month the engine did not write, or nonsense: unknown.
    for bad in (None, "", "2026", "2026-13", "x-y"):
        assert leftover_cash_terms({**src, "leftover_cash_first_month": bad}).fees[1].first_calendar_month is None


# ── Rule 2: a fee that steps each January 1 ──────────────────────────────────

@pytest.mark.unit
def test_a_calendar_year_fee_steps_each_january() -> None:
    """Evergreen's Project Administrator: $275,000 growing 3% for ten fiscal
    years (LOM pdf 19). Bond year 1 runs October to September: three months
    at $275,000, then nine at $283,250."""
    cal = LeftoverFee(annual_amount=D("275000"), growth=D("0.03"), growth_years=10,
                      calendar_steps=True, first_calendar_month=10)
    anniversary = LeftoverFee(annual_amount=D("275000"), growth=D("0.03"), growth_years=10)
    assert [cal.fee_year(m) for m in (0, 2, 3, 14, 15)] == [0, 0, 1, 1, 2]
    assert [anniversary.fee_year(m) for m in (0, 11, 12, 23, 24)] == [0, 0, 1, 1, 2]
    year1 = sum((cal.due_in_month(m) for m in range(12)), D("0"))
    assert year1 == 3 * D("22916.67") + 9 * D("23604.17")          # 281,187.54
    assert sum((anniversary.due_in_month(m) for m in range(12)), D("0")) == 12 * D("22916.67")
    # The steps stop after ten: the eleventh calendar year on is capped.
    assert cal.due_in_month(12 * 20) == anniversary.due_in_month(12 * 20)
    # A loan whose first month is January steps as on its anniversaries.
    jan = LeftoverFee(annual_amount=D("1200"), growth=D("0.1"), calendar_steps=True,
                      first_calendar_month=1)
    plain = LeftoverFee(annual_amount=D("1200"), growth=D("0.1"))
    assert [jan.due_in_month(m) for m in range(30)] == [plain.due_in_month(m) for m in range(30)]
    # Without a known first month: the loan's anniversaries, as before.
    unknown = LeftoverFee(annual_amount=D("1200"), growth=D("0.1"), calendar_steps=True)
    assert [unknown.due_in_month(m) for m in range(30)] == [plain.due_in_month(m) for m in range(30)]


# ── Rule 1: a fee paid from the owner's part ─────────────────────────────────

def _pair(owner: bool) -> tuple[Funder, Funder]:
    fee = LeftoverFee(annual_amount=D("120000"), cumulative=True, label="Administrator fee",
                      from_owner_share=owner)
    b1 = _note(LeftoverCashTerms(annual_rate=D("0.12"), share=D("0.75"), pool=True,
                                 interest_only=True, fee=fee))
    b2 = _note(LeftoverCashTerms(annual_rate=D("0.12"), share=D("0.75"), pool=True,
                                 interest_only=True))
    return b1, b2


@pytest.mark.unit
def test_a_fee_from_the_owners_part_leaves_the_share_to_the_next_junior() -> None:
    """Crenshaw: the indenture pays the administrator behind B-1 and ahead
    of B-2 from the 75%; the projection pays it from the borrower's 25%."""
    # $24,000 left: 75% = $18,000. B-1 $10,000 interest, the fee $10,000 a month.
    b1, b2 = _pair(owner=False)
    fees: list = []
    eq = equity_series([D("24000")], [b1, b2, Funder(kind="equity")], None, fees=fees)
    # Behind B-1 in the share: the fee takes $8,000, B-2 nothing.
    assert (b1.paid_from_cash, b2.paid_from_cash, fees, eq) == (
        D("10000"), D("0"), [D("8000")], [D("6000")])
    assert b1.book.fees_owed == [D("2000")] and b2.interest_owed == D("10000")
    b1, b2 = _pair(owner=True)
    fees = []
    eq = equity_series([D("24000")], [b1, b2, Funder(kind="equity")], None, fees=fees)
    # From the owner's part: B-2 gets the share's other $8,000, then the fee
    # takes $6,000 of what is left and the owner keeps nothing.
    assert (b1.paid_from_cash, b2.paid_from_cash, fees, eq) == (
        D("10000"), D("8000"), [D("6000")], [D("0")])
    assert b1.book.fees_owed == [D("4000")]
    # A good month pays the fee in full, what was carried included.
    fees = []
    eq = equity_series([D("60000")], [b1, b2, Funder(kind="equity")], None, fees=fees)
    assert b1.book.fees_owed == [0] and fees == [D("14000")]
    assert eq == [D("60000") - D("10000") - D("12000") - D("14000")]


@pytest.mark.unit
def test_a_fee_from_the_owners_part_still_owed_is_settled_at_the_sale() -> None:
    fee = LeftoverFee(annual_amount=D("1200"), cumulative=True, from_owner_share=True)
    a = _note(LeftoverCashTerms(annual_rate=D("0"), share=D("1"), interest_only=True, fee=fee),
              par="1000")
    # The share takes everything for the loan in month 1 (nothing left), the
    # $100 fee waits; the sale pays the par and the fee.
    eq = equity_series([D("0"), D("5000")], [a, Funder(kind="equity")], 1)
    assert eq == [D("0"), D("5000") - D("1000") - D("200")]


# ── Full computes ────────────────────────────────────────────────────────────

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


async def _seed(session: AsyncSession, *, on: bool, start: str | None = "2026-09-15") -> dict:
    """A senior loan tested every year and against the stack, Class A with
    reserves held and a fee behind it, Class B with a fee behind it; with
    ``on`` the three rules are set (the reserves counted in the senior
    coverage, Class A's fee from the owner's part, Class B's on calendar
    years). Computed; returns ids, Equity Required and what the senior
    loan wrote."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Bond rules 405b")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    if start:
        inputs.milestone_dates = {"acquisition_start": start}
    pool = {"share_pct": 75, "share_of": "pool"}
    senior = _debt(dm.id, "Senior", 1, 400000, interest_rate_pct=6.0, dscr_test="every_year",
                   stack_tests={"combined_dscr_min": 1.1, "combined_ltv_max_pct": 90})
    class_a = _debt(dm.id, "Junior Class A", 2, 300000, interest_rate_pct=5.0, leftover_cash={
        **pool, "pays": "interest",
        "reserves": {"amount": 60000, "earnings_rate_pct": 4.5,
                     **({"counts_in_senior_coverage": True} if on else {})},
        "fee_after": {"label": "Asset manager fee", "annual_amount": 6000, "growth_pct": 3,
                      "cumulative": True, **({"from_owner_share": True} if on else {})},
    })
    class_b = _debt(dm.id, "Junior Class B", 3, 200000, interest_rate_pct=10.0, leftover_cash={
        **pool, "compounds": True,
        "fee_after": {"label": "Administrator fee", "annual_amount": 2400, "growth_pct": 10,
                      "cumulative": True, **({"steps_on": "calendar_year"} if on else {})},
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


async def _read(session: AsyncSession, ids: dict) -> dict:
    dm_id = ids["dm"]
    rows = (await session.execute(
        select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
    )).scalars().all()
    modules = (await session.execute(
        select(CapitalModule).where(CapitalModule.scenario_id == dm_id))).scalars().all()
    by_id = {m.id: m for m in modules}
    ncf = [D(str(r.net_cash_flow)) for r in rows]
    paid = {k: await _paid(session, dm_id, ids[k]) for k in ("a", "b")}
    # The waterfall pays what the levered series takes, fees included.
    exit_idx = next(i for i, r in enumerate(rows) if r.period_type == PeriodType.exit)
    funders = funders_in_stack_order(modules, {ids["senior"]: D("1")})
    fees: list = []
    series = equity_series(ncf, funders, exit_idx, equity_first=ids["equity_required"],
                           fees=fees, closing_index=0)
    operating = [i for i, r in enumerate(rows) if i != exit_idx and ncf[i] > 0]
    assert operating
    for i in operating:
        period = rows[i].period
        took = paid["a"].get(period, D("0")) + paid["b"].get(period, D("0")) + fees[i]
        assert took == ncf[i] - series[i], period
    # Class B's fee owed after its first loan year (the cash here never
    # reaches it before the sale, so it all builds up).
    year1 = funders_in_stack_order(modules, {ids["senior"]: D("1")})
    equity_series(ncf[:13], year1, None, equity_first=ids["equity_required"], closing_index=0)
    return {
        "ncf": ncf, "b_fee_owed_year1": year1[2].book.fees_total,
        "senior": dict(by_id[ids["senior"]].source), "a": dict(by_id[ids["a"]].source),
        "b": dict(by_id[ids["b"]].source), "paid": paid,
    }


@pytest.mark.asyncio
@pytest.mark.integration
async def test_the_rules_on_the_waterfall_and_the_levered_series_alike(
    session: AsyncSession,
) -> None:
    off_ids = await _seed(session, on=False)
    off = await _read(session, off_ids)
    on_ids = await _seed(session, on=True)
    on = await _read(session, on_ids)

    # The cash before the juniors is the same: counting the earnings in the
    # coverage moves no cash.
    assert on["ncf"] == off["ncf"]

    # Rule 3: the senior's coverage by year and its stack check count the
    # reserves' earnings, $225 a month (4.5% of $60,000); the value does not.
    cov_on = {r["year"]: r for r in on["senior"]["coverage_by_year"]}
    cov_off = {r["year"]: r for r in off["senior"]["coverage_by_year"]}
    assert cov_on.keys() == cov_off.keys() and cov_on
    for y in cov_on:
        assert D(cov_on[y]["noi"]) - D(cov_off[y]["noi"]) == D("2700"), y
        assert cov_on[y]["debt_service"] == cov_off[y]["debt_service"]
    st_on, st_off = on["senior"]["stack_test_result"], off["senior"]["stack_test_result"]
    assert D(st_on["noi"]) - D(st_off["noi"]) == D("2700")
    assert st_on["reserve_earnings"] == "2700" and "reserve_earnings" not in st_off
    assert st_on["value"] == st_off["value"]
    assert D(st_on["combined_dscr"]) > D(st_off["combined_dscr"])

    # Rule 2: Class B's fee steps each January (the first month, October
    # 2026, written by the engine); without the rule no month is written.
    assert on["b"]["leftover_cash_first_month"] == "2026-10"
    assert "leftover_cash_first_month" not in off["b"]
    assert "leftover_cash_first_month" not in on["a"]

    # Rule 1: Class A's fee is paid after Class B, from what is left: Class B
    # gets more of the share in the first year, and the fee, no longer
    # squeezed by the juniors' 75%, is paid in full from the first year.
    first_year = range(1, 13)
    assert sum((on["paid"]["b"].get(p, D("0")) for p in first_year), D("0")) > sum(
        (off["paid"]["b"].get(p, D("0")) for p in first_year), D("0"))
    assert on["a"]["leftover_cash_fee_paid"]["by_year"][0] == "6000"
    assert D(off["a"]["leftover_cash_fee_paid"]["by_year"][0]) < D("6000")
    # Rule 2: Class B's $2,400 fee growing 10% steps each January from its
    # first month, October 2026: three months at $200, then nine at $220.
    assert off["b_fee_owed_year1"] == D("2400")
    assert on["b_fee_owed_year1"] == 3 * D("200") + 9 * D("220")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_calendar_fee_without_a_start_date_steps_on_the_loan_years(
    session: AsyncSession,
) -> None:
    ids = await _seed(session, on=True, start=None)
    got = await _read(session, ids)
    # No date on the deal: no first month is written, and the fee steps on
    # the loan's anniversaries ($200 a month all the first year).
    assert "leftover_cash_first_month" not in got["b"]
    assert leftover_cash_terms(got["b"]).fees[0].first_calendar_month is None
    assert got["b_fee_owed_year1"] == D("2400")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_counting_the_earnings_lets_a_coverage_sized_senior_borrow_more(
    session: AsyncSession,
) -> None:
    """A senior loan sized by its coverage (1.25x, its loan-to-value far
    off): counting $10,000 a year of reserve earnings lets it carry about
    $10,000 / 1.25 more debt service a year."""
    from tests.engines.test_gap_junior import _debt as gap_debt, _seed as gap_seed

    def stack(counts: bool):
        def make(dm_id):
            return [gap_debt(dm_id, "Mezzanine", 2, auto_size=False, amount="300000",
                             finance_cost_pct=0, leftover_cash={
                                 "share_pct": 75, "share_of": "pool", "pays": "interest",
                                 "reserves": {"amount": 200000, "earnings_rate_pct": 5,
                                              **({"counts_in_senior_coverage": True} if counts else {})}})]
        return make

    senior = {"auto_size": True, "dscr_min": 1.25, "ltv_pct": 500}
    off = (await gap_seed(session, senior=senior, make_others=stack(False)))["second"]
    on = (await gap_seed(session, senior=senior, make_others=stack(True)))["second"]
    assert off["source"]["Senior"]["binding_constraint"] == "dscr"
    assert on["source"]["Senior"]["binding_constraint"] == "dscr"
    more = on["amount"]["Senior"] - off["amount"]["Senior"]
    # 6% over 30 years: $0.0059955 a month per dollar.
    want = D("10000") / D("1.25") / 12 / D("0.0059955")
    assert abs(more - want) <= want * D("0.02"), (more, want)
