"""Levered / unlevered returns and the waterfall's loan tiers (fixed 2026-12-10).

Before: both IRRs were taken on net_cash_flow, which charges debt service
but never receives loan money or repays the loan at sale (51 of 83 prod
deals showed Levered IRR == Unlevered IRR); and the waterfall's loan tiers
accrued interest a second time on top of the debt service already in NCF,
taking equity's operating cash.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import PAYOFF_LABEL_PREFIX, _compute_xirr, compute_cash_flows
from app.engines.equity_flows import Funder, equity_series, unlevered_series
from app.engines.waterfall import compute_waterfall
from app.models.capital import (
    CapitalModule,
    CapitalModuleProject,
    VehicleType,
    WaterfallResult,
    WaterfallTier,
)
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs, PeriodType
from app.models.deal import UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure series ──────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_equity_series_loan_funds_shortfall_and_is_repaid_at_sale() -> None:
    loan = Funder(kind="capped", cap=D("600"), payoff_fraction=D("0.9"))
    eq = equity_series([D("-1000"), D("100"), D("100"), D("1100")],
                       [loan, Funder(kind="equity")], exit_index=3)
    assert eq == [D("-400"), D("100"), D("100"), D("1100") - D("540")]
    assert loan.funded == D("600")


@pytest.mark.unit
def test_equity_goes_in_first_up_to_equity_required() -> None:
    """Construction draws: equity's 300 first, then the loan, so the
    unspent loan room (reserves the loan funded) is never charged."""
    loan = Funder(kind="capped", cap=D("800"), payoff_fraction=D("1"))
    eq = equity_series([D("-500"), D("-500"), D("1500")],
                       [loan, Funder(kind="equity")], exit_index=2, equity_first=D("300"))
    assert eq == [D("-300"), D("0"), D("1500") - D("700")]
    assert loan.funded == D("700")


@pytest.mark.unit
def test_equity_is_the_last_funder_whatever_its_stack_position() -> None:
    """Alcove Northwest (prod): Owner Equity at stack 1, loan at stack 2 —
    the loan was never drawn, so its debt service ran with no loan money."""
    from app.engines.equity_flows import funders_in_stack_order

    class _M:
        def __init__(self, vt, pos, amt):
            self.id, self.vehicle_type, self.stack_position = object(), vt, pos
            self.label, self.source = vt, {"amount": amt}
    eq_mod, loan_mod = _M("equity", 1, "0"), _M("debt", 2, "600")
    funders = funders_in_stack_order([eq_mod, loan_mod], {loan_mod.id: D("1")})
    assert [f.kind for f in funders] == ["capped", "equity"]
    eq = equity_series([D("-1000"), D("1200")], funders, exit_index=1)
    assert eq == [D("-400"), D("600")]


@pytest.mark.unit
def test_grant_funds_but_is_never_repaid() -> None:
    grant = Funder(kind="capped", cap=D("300"), payoff_fraction=D("0"))
    assert equity_series([D("-1000"), D("1200")], [grant], exit_index=1) == [D("-700"), D("1200")]


@pytest.mark.unit
def test_unlevered_series_adds_back_debt_service_and_removes_refi_cash() -> None:
    assert unlevered_series(
        [D("-1000"), D("250"), D("900")], [D("0"), D("50"), D("50")], [D("0"), D("200"), D("-10")],
    ) == [D("-1000"), D("100"), D("960")]


# ── Full compute ─────────────────────────────────────────────────────────────

async def _seed(session: AsyncSession):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Levered returns")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    loan = CapitalModule(
        scenario_id=dm.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "800000", "interest_rate_pct": 6.0, "amort_term_years": 40,
                "hold_term_years": 30, "auto_size": False},
        carry={"carry_type": "pi"},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    await session.flush()
    session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                     amount=D("800000"), auto_size=False))
    session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D("3000000"),
                        phase="acquisition", cost_category="hard"))
    await session.flush()
    dm_id, loan_id = dm.id, loan.id
    await compute_cash_flows(dm_id, session)
    await compute_waterfall(dm_id, session)
    await session.commit()
    return dm_id, loan_id


@pytest.mark.asyncio
@pytest.mark.integration
async def test_returns_and_loan_tier_after_fix(session: AsyncSession) -> None:
    dm_id, loan_id = await _seed(session)
    rows = (
        await session.execute(
            select(CashFlow).where(CashFlow.scenario_id == dm_id).order_by(CashFlow.period)
        )
    ).scalars().all()
    exit_period = rows[-1].period
    assert rows[-1].period_type == PeriodType.exit

    payoff = (
        await session.execute(
            select(CashFlowLineItem).where(
                CashFlowLineItem.scenario_id == dm_id,
                CashFlowLineItem.label == f"{PAYOFF_LABEL_PREFIX}Senior",
            )
        )
    ).scalar_one()
    assert payoff.period == exit_period
    assert payoff.adjustments["direction"] == "informational"
    frac = D(str(payoff.adjustments["payoff_fraction"]))
    # The seeded hold is ~30 years on a 40-year amortization: a balance is left.
    assert D("0") < frac < D("1"), frac
    assert D(str(payoff.net_amount)) == (D("800000") * frac).quantize(D("0.000001"))

    out = (
        await session.execute(select(OperationalOutputs).where(OperationalOutputs.scenario_id == dm_id))
    ).scalar_one()
    ncf = [D(str(r.net_cash_flow)) for r in rows]
    ds = [D(str(r.debt_service)) for r in rows]
    assert D(str(out.project_irr_unlevered)) == _compute_xirr([n + d for n, d in zip(ncf, ds)])
    assert out.project_irr_levered != out.project_irr_unlevered
    assert D(str(out.project_irr_levered)) != _compute_xirr(ncf)

    # Waterfall: the loan tier takes nothing while operating, and at sale
    # the amortized balance on what it funded.
    loan_dist = (
        await session.execute(
            select(WaterfallResult.period, WaterfallResult.cash_distributed)
            .join(WaterfallTier, WaterfallTier.id == WaterfallResult.tier_id)
            .where(WaterfallResult.scenario_id == dm_id,
                   WaterfallResult.capital_module_id == loan_id)
        )
    ).all()
    paid = {p: D(str(c)) for p, c in loan_dist if D(str(c)) > 0}
    assert list(paid) == [exit_period], sorted(paid)[:5]
    assert paid[exit_period] == (D("800000") * frac).quantize(D("0.000001"))

    # The Underwriting tab / export / sensitivity grid read the rollup:
    # same number as the project's Levered IRR on a single-project deal.
    from app.engines.underwriting_rollup import rollup_irr
    assert await rollup_irr(dm_id, session) == D(str(out.project_irr_levered))
