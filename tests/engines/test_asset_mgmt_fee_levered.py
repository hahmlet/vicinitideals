"""The asset management fee in the levered series (FOLLOWUPS 250 leftover 4).

The waterfall takes the asset management fee (``asset_mgmt_fee_pct``) off
each positive month's net cash flow before its tiers. The levered series
(app/engines/equity_flows.py: the deal's Levered IRR, the Underwriting
rollup, the investor export) did not, so a deal with the fee showed a
higher levered return than its own waterfall paid. Now both take it the
same way: equity's cash by period agrees with the waterfall's LP + GP cash
on a deal with the fee, and a deal without one is unchanged.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.engines.waterfall as waterfall
from app.engines.cashflow import _compute_xirr, compute_cash_flows
from app.engines.equity_flows import Funder, equity_series
from app.engines.underwriting_rollup import equity_by_period, load_equity_inputs
from app.models.capital import CapitalModule, CapitalModuleProject, VehicleType
from app.models.cashflow import OperationalOutputs
from app.models.deal import OperationalInputs, UseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

D = Decimal


# ── Pure series ──────────────────────────────────────────────────────────────

@pytest.mark.unit
def test_fee_taken_off_positive_months_only_and_parts_add_up() -> None:
    ncf = [D("-1000"), D("100"), D("-5"), D("2000")]
    base = equity_series(list(ncf), [Funder(kind="equity")], 3)
    parts: list = []
    fees: list = []
    got = equity_series(list(ncf), [Funder(kind="equity")], 3, parts=parts,
                        extra={1: D("50")}, am_fee_pct=D("2"), am_fees=fees)
    # 2% of the month's own NCF; none on a shortfall month; none on Found Money.
    assert fees == [D("0"), D("2"), D("0"), D("40")]
    assert got == [base[0], base[1] + D("50") - D("2"), base[2], base[3] - D("40")]
    for i, (amount, (drawn, repaid)) in enumerate(zip(ncf, parts)):
        extra = D("50") if i == 1 else D("0")
        assert got[i] == amount + extra + drawn - repaid - fees[i]
    # No fee: exactly as before.
    assert equity_series(list(ncf), [Funder(kind="equity")], 3, am_fee_pct=D("0")) == base


# ── Full compute: levered series = waterfall equity ─────────────────────────

async def _seed(session: AsyncSession, fee_pct: Decimal | None):
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="AM fee levered")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    project = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.asset_mgmt_fee_pct = fee_pct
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
    dm_id = dm.id
    await compute_cash_flows(dm_id, session)
    await session.commit()
    return dm_id


async def _series_and_waterfall(session, dm_id, monkeypatch):
    """Equity's cash by period from the levered series, read before the
    waterfall (which rewrites Equity Required afterwards), and the
    waterfall's LP + GP cash by period."""
    inp = await load_equity_inputs(dm_id, session)
    fees: dict = {}
    series = equity_by_period(inp, am_fees=fees)
    seen: dict = {}
    real = waterfall._compute_equity_multiple

    def _capture(lp, gp):
        seen["lp"], seen["gp"] = dict(lp), dict(gp)
        return real(lp, gp)

    monkeypatch.setattr(waterfall, "_compute_equity_multiple", _capture)
    await waterfall.compute_waterfall(dm_id, session)
    await session.commit()
    paid: dict = {}
    for flows in (seen["lp"], seen["gp"]):
        for p, v in flows.items():
            paid[p] = paid.get(p, D("0")) + D(str(v))
    return series, paid, fees


@pytest.mark.asyncio
@pytest.mark.integration
async def test_levered_series_and_waterfall_agree_with_a_fee(
    session: AsyncSession, monkeypatch,
) -> None:
    dm_id = await _seed(session, D("1.5"))
    series, paid, fees = await _series_and_waterfall(session, dm_id, monkeypatch)
    assert sum(fees.values()) > D("1000"), "the fee must be taken"
    periods = sorted(set(series) | set(paid))
    gaps = {p: series.get(p, D("0")) - paid.get(p, D("0")) for p in periods}
    assert max(abs(g) for g in gaps.values()) < D("0.01"), {
        p: g for p, g in gaps.items() if abs(g) >= D("0.01")}

    # The deal's Levered IRR is priced on the series with the fee.
    out = (await session.execute(
        select(OperationalOutputs).where(OperationalOutputs.scenario_id == dm_id)
    )).scalar_one()
    assert D(str(out.project_irr_levered)) == _compute_xirr([series[p] for p in sorted(series)])


@pytest.mark.asyncio
@pytest.mark.integration
async def test_no_fee_unchanged_and_still_agrees(session: AsyncSession, monkeypatch) -> None:
    dm_id = await _seed(session, None)
    series, paid, fees = await _series_and_waterfall(session, dm_id, monkeypatch)
    assert not fees
    periods = sorted(set(series) | set(paid))
    assert max(abs(series.get(p, D("0")) - paid.get(p, D("0"))) for p in periods) < D("0.01")

    # Same deal with the fee set to 0: identical levered IRR to none at all.
    oi = (await session.execute(
        select(OperationalInputs).join(Project, Project.id == OperationalInputs.project_id)
        .where(Project.scenario_id == dm_id)
    )).scalar_one()
    before = (await session.execute(
        select(OperationalOutputs.project_irr_levered).where(OperationalOutputs.scenario_id == dm_id)
    )).scalar_one()
    oi.asset_mgmt_fee_pct = D("0")
    await session.commit()
    await compute_cash_flows(dm_id, session)
    await session.commit()
    after = (await session.execute(
        select(OperationalOutputs.project_irr_levered).where(OperationalOutputs.scenario_id == dm_id)
    )).scalar_one()
    assert after == before


# ── Two properties, each with its own fee (FOLLOWUPS 341 item 2) ────────────

async def _seed_two(session: AsyncSession, fees: tuple[Decimal, Decimal]):
    """Two properties under one loan, each with its own asset management fee."""
    import uuid

    from app.models.deal import IncomeStream, IncomeStreamType, OperatingExpenseLine
    from tests.conftest import PRODUCTION_ACTIVE_PHASES

    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="AM fee two properties")
    dm, inputs, _s, _o = await seed_deal_model_with_financials(session, opp, user)
    first = (
        await session.execute(select(Project).where(Project.scenario_id == dm.id))
    ).scalar_one()
    inputs.debt_types = ["permanent_debt"]
    inputs.asset_mgmt_fee_pct = fees[0]
    second = Project(id=uuid.uuid4(), scenario_id=dm.id, opportunity_id=opp.id,
                     name="Second Property")
    session.add(second)
    await session.flush()
    session.add_all([
        OperationalInputs(
            id=uuid.uuid4(), project_id=second.id, unit_count_new=16,
            exit_cap_rate_pct=D("5.5"), expense_growth_rate_pct_annual=D("3.0"),
            opex_per_unit_annual=D("3600"), mgmt_fee_pct=D("8.0"),
            property_tax_annual=D("18000"), insurance_annual=D("9600"),
            capex_reserve_per_unit_annual=D("600"),
            debt_types=["permanent_debt"], asset_mgmt_fee_pct=fees[1]),
        IncomeStream(
            id=uuid.uuid4(), project_id=second.id, stream_type=IncomeStreamType.residential_rent,
            label="1BR Units", unit_count=16, amount_per_unit_monthly=D("1450"),
            stabilized_occupancy_pct=D("95"), escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
        OperatingExpenseLine(
            id=uuid.uuid4(), project_id=second.id, label="Property Management",
            annual_amount=D("17280"), escalation_rate_pct_annual=D("3.0"),
            active_in_phases=list(PRODUCTION_ACTIVE_PHASES)),
    ])
    loan = CapitalModule(
        scenario_id=dm.id, label="Senior", vehicle_type=VehicleType.debt.value,
        stack_position=1,
        source={"amount": "2400000", "interest_rate_pct": 6.0, "amort_term_years": 40,
                "hold_term_years": 30, "auto_size": False},
        carry={"carry_type": "pi"},
        exit_terms={"exit_type": "full_payoff", "trigger": "sale"},
        active_phase_start="acquisition", active_phase_end="exit",
    )
    session.add(loan)
    await session.flush()
    for project, amount, price in ((first, "800000", "3000000"), (second, "1600000", "6000000")):
        session.add(CapitalModuleProject(capital_module_id=loan.id, project_id=project.id,
                                         amount=D(amount), auto_size=False))
        session.add(UseLine(project_id=project.id, label="Land Acquisition", amount=D(price),
                            phase="acquisition", cost_category="hard"))
    await session.flush()
    dm_id = dm.id
    await compute_cash_flows(dm_id, session)
    await session.commit()
    return dm_id


@pytest.mark.asyncio
@pytest.mark.integration
async def test_two_properties_each_pay_their_own_fee_in_series_and_waterfall(
    session: AsyncSession, monkeypatch,
) -> None:
    """The levered series takes each property's own fee percent; the
    waterfall must too, not the first property's on every row."""
    dm_id = await _seed_two(session, (D("1.0"), D("4.0")))
    seen: dict = {}
    real_table = waterfall._sponsor_earnings_table

    def _capture_table(**kwargs):
        seen["am_fees"] = dict(kwargs["am_fees"])
        return real_table(**kwargs)

    monkeypatch.setattr(waterfall, "_sponsor_earnings_table", _capture_table)
    series, paid, fees = await _series_and_waterfall(session, dm_id, monkeypatch)
    wf_fees = seen["am_fees"]
    assert sum(fees.values()) > D("1000"), "the fee must be taken"
    assert abs(sum(fees.values()) - sum(wf_fees.values())) < D("0.05"), (
        sum(fees.values()), sum(wf_fees.values()))
    periods = sorted(set(series) | set(paid))
    gaps = {p: series.get(p, D("0")) - paid.get(p, D("0")) for p in periods}
    assert max(abs(g) for g in gaps.values()) < D("0.05"), {
        p: g for p, g in gaps.items() if abs(g) >= D("0.05")}
