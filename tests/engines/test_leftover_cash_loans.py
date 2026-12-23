"""Loans paid from leftover cash (FOLLOWUPS 250 D) — e.g. a seller note.

No scheduled payments: interest builds up monthly (on unpaid interest too
when it compounds), the loan takes its share of each month's leftover cash
(interest first) ahead of equity in stack order, and what it is still owed
is repaid at sale. The levered series (``app/engines/equity_flows.py``) and
the waterfall's debt tier must pay it the same way.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import PAYOFF_LABEL_PREFIX, compute_cash_flows
from app.engines.equity_flows import (
    Funder,
    LeftoverCashTerms,
    equity_series,
    funders_in_stack_order,
    leftover_cash_accrue,
    leftover_cash_terms,
)
from app.engines.waterfall import compute_waterfall
from app.models.capital import (
    CapitalModule,
    CapitalModuleProject,
    VehicleType,
    WaterfallResult,
    WaterfallTier,
    WaterfallTierType,
)
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal
_ONE_PCT_MONTH = LeftoverCashTerms(annual_rate=D("0.12"))


# ── Pure series ──────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_leftover_cash_loan_accrues_pays_interest_first_and_is_repaid_at_sale() -> None:
    note = Funder(kind="capped", cap=D("600"), payoff_fraction=D("1"), leftover=_ONE_PCT_MONTH)
    eq = equity_series([D("-1000"), D("100"), D("100"), D("1100")],
                       [note, Funder(kind="equity")], exit_index=3)
    # p0 funds 600, 6.00 interest; p1 owes 12.00 interest, pays it + 88 principal;
    # p2 5.12 interest + 94.88 principal; p3 4.17 interest, 417.12 + 4.17 repaid.
    assert eq == [D("-400"), D("0"), D("0"), D("1100") - D("421.29")]


@pytest.mark.unit
def test_leftover_cash_share_and_compounding() -> None:
    terms = LeftoverCashTerms(annual_rate=D("0.12"), share=D("0.5"), compounds=True)
    note = Funder(kind="capped", cap=D("600"), payoff_fraction=D("1"), leftover=terms)
    eq = equity_series([D("-1000"), D("100"), D("1100")],
                       [note, Funder(kind="equity")], exit_index=2)
    # p1 interest (600 + 6) x 1% = 6.06 -> 12.06 owed; half of 100 pays it + 37.94.
    assert eq == [D("-400"), D("50"), D("1100") - D("567.68")]


@pytest.mark.unit
def test_two_leftover_cash_loans_are_paid_in_stack_order() -> None:
    first = Funder(kind="capped", cap=D("300"), payoff_fraction=D("1"), leftover=_ONE_PCT_MONTH)
    second = Funder(kind="capped", cap=D("300"), payoff_fraction=D("1"), leftover=_ONE_PCT_MONTH)
    equity_series([D("-600"), D("10")], [first, second, Funder(kind="equity")], exit_index=None)
    # Both owe 6.00 of interest at p1; the senior one takes all 10 (its
    # interest, then 4 of principal) before the junior one gets anything.
    assert (first.interest_owed, first.principal_owed) == (D("0"), D("296"))
    assert (second.interest_owed, second.principal_owed) == (D("6"), D("300"))


@pytest.mark.unit
def test_forgiven_leftover_cash_loan_is_not_repaid() -> None:
    note = Funder(kind="capped", cap=D("600"), payoff_fraction=D("0"), leftover=_ONE_PCT_MONTH)
    assert equity_series([D("-1000"), D("1100")], [note], exit_index=1) == [D("-400"), D("1100")]


@pytest.mark.unit
def test_leftover_cash_terms_defaults() -> None:
    assert leftover_cash_terms({"amount": 1}) is None
    assert leftover_cash_terms({"leftover_cash": {}, "is_bridge": True}) is None
    t = leftover_cash_terms({"leftover_cash": {}, "interest_rate_pct": 5})
    assert t == LeftoverCashTerms(annual_rate=D("0.05"), share=D("1"), compounds=False)
    t = leftover_cash_terms({"leftover_cash": {"rate_pct": 3, "share_pct": 25, "compounds": True},
                             "interest_rate_pct": 5})
    assert t == LeftoverCashTerms(annual_rate=D("0.03"), share=D("0.25"), compounds=True)


@pytest.mark.unit
def test_funders_in_stack_order_builds_leftover_cash_funder() -> None:
    class _M:
        def __init__(self, vt, pos, src, exit_type="full_payoff"):
            self.id, self.vehicle_type, self.stack_position = object(), vt, pos
            self.label, self.source = vt, src
            self.exit_terms = {"exit_type": exit_type}
    senior = _M("debt", 1, {"amount": "800"})
    note = _M("debt", 2, {"amount": "300", "interest_rate_pct": 6, "leftover_cash": {}})
    forgiven = _M("debt", 3, {"amount": "100", "leftover_cash": {}}, exit_type="forgiven")
    funders = funders_in_stack_order([note, senior, forgiven, _M("equity", 0, {})],
                                     {senior.id: D("0.9")})
    assert [(f.leftover is not None, f.payoff_fraction) for f in funders[:3]] == [
        (False, D("0.9")), (True, D("1")), (True, D("0"))]
    assert funders[1].leftover.annual_rate == D("0.06")


# ── Full compute ─────────────────────────────────────────────────────────────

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


async def _seed(session: AsyncSession, *, with_note: bool, custom_tiers: bool = False):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Leftover cash loan")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    senior = _debt(dm.id, "Senior", 1, 800000, interest_rate_pct=6.0)
    session.add(senior)
    session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D("3000000"),
                        phase="acquisition", cost_category="hard"))
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=senior.id, project_id=project.id,
                                     amount=D("800000"), auto_size=False))
    if custom_tiers:
        session.add(WaterfallTier(scenario_id=dm.id, capital_module_id=senior.id, priority=1,
                                  tier_type=WaterfallTierType.debt_service,
                                  lp_split_pct=D("0"), gp_split_pct=D("0")))
        session.add(WaterfallTier(scenario_id=dm.id, capital_module_id=None, priority=2,
                                  tier_type=WaterfallTierType.residual,
                                  lp_split_pct=D("0"), gp_split_pct=D("100")))
    note_id = None
    if with_note:
        # Its "pi" carry must be ignored: no scheduled payments.
        # 10% of leftover cash: still owed something at sale.
        note = _debt(dm.id, "Seller Note", 2, 300000, interest_rate_pct=5.0,
                     leftover_cash={"share_pct": 10})
        session.add(note)
        await session.flush()
        session.add(CapitalModuleProject(capital_module_id=note.id, project_id=project.id,
                                         amount=D("300000"), auto_size=False))
        note_id = note.id
    await session.flush()
    dm_id = dm.id
    await compute_cash_flows(dm_id, session)
    eq_required = (
        await session.execute(
            select(OperationalOutputs.equity_required).where(OperationalOutputs.scenario_id == dm_id)
        )
    ).scalar_one()
    await compute_waterfall(dm_id, session)
    await session.commit()
    return dm_id, note_id, D(str(eq_required or 0))


async def _rows(session, dm_id):
    return (
        await session.execute(
            select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
        )
    ).scalars().all()


async def _paid(session, dm_id, module_id) -> dict[int, Decimal]:
    rows = (
        await session.execute(
            select(WaterfallResult.period, WaterfallResult.cash_distributed)
            .where(WaterfallResult.scenario_id == dm_id,
                   WaterfallResult.capital_module_id == module_id)
        )
    ).all()
    out: dict[int, Decimal] = {}
    for p, c in rows:
        out[p] = out.get(p, D("0")) + D(str(c))
    return out


@pytest.mark.asyncio
@pytest.mark.integration
async def test_leftover_cash_loan_full_compute(session: AsyncSession) -> None:
    base_id, _, _ = await _seed(session, with_note=False)
    base_ds = [D(str(r.debt_service)) for r in await _rows(session, base_id)]

    dm_id, note_id, eq_required = await _seed(session, with_note=True)
    rows = await _rows(session, dm_id)
    # No scheduled payments: debt service is the senior loan's alone.
    assert [D(str(r.debt_service)) for r in rows] == base_ds

    # The stored settings are untouched (switching back restores them).
    note = (
        await session.execute(
            select(CapitalModule).where(CapitalModule.id == note_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert note.carry == {"carry_type": "pi"}

    # No amortized payoff item: what it owes comes from the leftover-cash walk.
    labels = (
        await session.execute(
            select(CashFlowLineItem.label).where(
                CashFlowLineItem.scenario_id == dm_id,
                CashFlowLineItem.label.like(f"{PAYOFF_LABEL_PREFIX}%"))
        )
    ).scalars().all()
    assert labels == [f"{PAYOFF_LABEL_PREFIX}Senior"]

    # The waterfall pays it the same amounts the levered series takes out.
    out = (
        await session.execute(select(OperationalOutputs).where(OperationalOutputs.scenario_id == dm_id))
    ).scalar_one()
    modules = (
        await session.execute(select(CapitalModule).where(CapitalModule.scenario_id == dm_id))
    ).scalars().all()
    payoff = (
        await session.execute(
            select(CashFlowLineItem.adjustments).where(
                CashFlowLineItem.scenario_id == dm_id,
                CashFlowLineItem.label == f"{PAYOFF_LABEL_PREFIX}Senior")
        )
    ).scalar_one()
    senior_id = next(m.id for m in modules if m.label == "Senior")
    funders = funders_in_stack_order(modules, {senior_id: D(str(payoff["payoff_fraction"]))})
    ncf = [D(str(r.net_cash_flow)) for r in rows]
    exit_idx = next(i for i, r in enumerate(rows) if r.period_type == PeriodType.exit)
    # Equity Required as the cash flow engine priced it (the waterfall
    # rewrites it afterwards).
    # Row 0 is the closing month: nothing builds up in it (FOLLOWUPS 324 ruling 1).
    series = equity_series(ncf, funders, exit_idx, equity_first=eq_required, closing_index=0)
    note_f = next(f for f in funders if f.leftover is not None)
    assert note_f.funded == D("300000")

    paid = await _paid(session, dm_id, note_id)
    operating = [p for p, amt in paid.items() if amt > 0 and p != rows[exit_idx].period]
    assert operating, "the note should be paid from operating cash"
    for i, r in enumerate(rows):
        if i == exit_idx or ncf[i] <= 0:
            continue
        assert paid.get(r.period, D("0")) == ncf[i] - series[i], r.period
    # At sale it is repaid what is still owed (principal + unpaid interest).
    pre = funders_in_stack_order(modules, {senior_id: D("1")})
    equity_series(ncf[:exit_idx], pre, None, equity_first=eq_required, closing_index=0)
    pre_note = next(f for f in pre if f.leftover is not None)
    owed_at_sale = pre_note.principal_owed + leftover_cash_accrue(
        pre_note.principal_owed, pre_note.interest_owed, pre_note.leftover)
    assert owed_at_sale > 0
    assert paid[rows[exit_idx].period] == owed_at_sale
    assert ncf[exit_idx] - series[exit_idx] == (
        owed_at_sale + D("800000") * D(str(payoff["payoff_fraction"])))
    assert out.project_irr_levered is not None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_leftover_cash_loan_gets_a_tier_in_a_custom_waterfall(session: AsyncSession) -> None:
    dm_id, note_id, _ = await _seed(session, with_note=True, custom_tiers=True)
    tiers = (
        await session.execute(
            select(WaterfallTier).where(WaterfallTier.scenario_id == dm_id)
            .order_by(WaterfallTier.priority)
        )
    ).scalars().all()
    kinds = [(t.priority, str(getattr(t.tier_type, "value", t.tier_type)), t.capital_module_id)
             for t in tiers]
    assert kinds[1] == (2, "debt_service", note_id), kinds
    assert kinds[-1][1] == "residual" and kinds[-1][0] == 3
    assert sum((await _paid(session, dm_id, note_id)).values(), D("0")) > D("300000")
