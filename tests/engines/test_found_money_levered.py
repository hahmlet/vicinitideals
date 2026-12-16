"""Found Money (interest earned on bond proceeds held during construction)
counts in the levered return.

The float-earnings engine books it below NOI as an informational line item
at its waterfall milestone; the waterfall pays it to equity there. Before
2026-12-13 the deal's Levered IRR, the Underwriting rollup and the investor
export's Levered rows left it out (it is outside NCF), so a deal with Found
Money showed a lower levered return than its own waterfall paid.
"""

from __future__ import annotations

import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.engines.debt_paydown as debt_paydown
import app.engines.float_earnings as float_earnings
from app.engines.cashflow import _compute_xirr, compute_cash_flows
from app.engines.equity_flows import Funder, LeftoverCashTerms, equity_series
from app.engines.underwriting_rollup import (
    equity_by_period,
    load_equity_inputs,
    rollup_equity_series,
)
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs
from tests.engines.test_levered_returns import _seed

FOUND = D("50000")
FOUND_PERIOD = 18


def test_extra_reaches_equity_and_parts_still_add_up() -> None:
    ncf = [D("-1000"), D("100"), D("100"), D("2000")]
    base = equity_series(list(ncf), [Funder(kind="equity")], 3)
    parts: list = []
    got = equity_series(
        list(ncf), [Funder(kind="equity")], 3, parts=parts, extra={1: D("500")},
    )
    assert got[1] == base[1] + D("500")
    assert [g for i, g in enumerate(got) if i != 1] == [b for i, b in enumerate(base) if i != 1]
    for i, (amount, (drawn, repaid)) in enumerate(zip(ncf, parts)):
        extra = D("500") if i == 1 else D("0")
        assert got[i] == amount + extra + drawn - repaid


def test_extra_pays_a_leftover_cash_loan_first() -> None:
    """Like the waterfall's debt tiers, a loan paid from leftover cash takes
    its share of Found Money before equity does."""
    ncf = [D("-1000"), D("0"), D("0")]
    loan = Funder(kind="capped", cap=D("1000"), payoff_fraction=D("1"),
                  leftover=LeftoverCashTerms(annual_rate=D("0")))
    got = equity_series(list(ncf), [loan, Funder(kind="equity")], 2,
                        extra={1: D("400")})
    # Equity put nothing in (the loan funded the shortfall); the 400 repays
    # the loan; the sale repays the remaining 600.
    assert got == [D("0"), D("0"), D("-600")]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_found_money_in_levered_irr_and_rollup(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch,
) -> None:
    dm_id, _loan_id = await _seed(session)
    # The baseline is a re-compute too (the seed's first compute, run
    # before its waterfall, can differ from a later one).
    await compute_cash_flows(dm_id, session)
    await session.commit()
    before = (
        await session.execute(
            select(OperationalOutputs.project_irr_levered)
            .where(OperationalOutputs.scenario_id == dm_id)
        )
    ).scalar_one()
    series_before = await rollup_equity_series(dm_id, session)
    ncf_before = (
        await session.execute(
            select(CashFlow.net_cash_flow).where(CashFlow.scenario_id == dm_id,
                                                 CashFlow.period == FOUND_PERIOD)
        )
    ).scalar_one()

    # A float source that earned FOUND and pays it at FOUND_PERIOD. The
    # balance schedule and milestone walk are float_earnings' own tests.
    ms_id = uuid.uuid4()
    fm_id = uuid.uuid4()

    def fake_float(**_kw):
        return [float_earnings.FloatEarningsResult(
            float_source_id=fm_id, parent_module_id=None,
            total_earnings=FOUND, waterfall_milestone_id=ms_id,
        )]

    monkeypatch.setattr(float_earnings, "compute_scenario_float_earnings", fake_float)
    monkeypatch.setattr(
        debt_paydown, "resolve_milestone_period", lambda **_kw: FOUND_PERIOD,
    )
    await compute_cash_flows(dm_id, session)
    await session.commit()

    item = (
        await session.execute(
            select(CashFlowLineItem).where(
                CashFlowLineItem.scenario_id == dm_id,
                CashFlowLineItem.label.like("Found Money → Waterfall%"),
            )
        )
    ).scalar_one()
    assert item.period == FOUND_PERIOD
    assert D(str(item.net_amount)) == FOUND
    # Below the line: not NOI, not in NCF.
    row = (
        await session.execute(
            select(CashFlow).where(CashFlow.scenario_id == dm_id,
                                   CashFlow.period == FOUND_PERIOD)
        )
    ).scalar_one()
    assert D(str(row.net_cash_flow)) == D(str(ncf_before))

    inp = await load_equity_inputs(dm_id, session)
    assert inp is not None
    pid = next(iter(inp.ncf))
    assert inp.found_money[pid] == {FOUND_PERIOD: FOUND}
    eq = equity_by_period(inp)
    periods = sorted(eq)
    after = [eq[p] for p in periods]
    # Only the milestone period moves, by exactly the Found Money.
    for i, p in enumerate(periods):
        delta = after[i] - series_before[i]
        assert delta == (FOUND if p == FOUND_PERIOD else D("0")), (p, delta)

    out_irr = (
        await session.execute(
            select(OperationalOutputs.project_irr_levered)
            .where(OperationalOutputs.scenario_id == dm_id)
        )
    ).scalar_one()
    assert D(str(out_irr)) == _compute_xirr(after)
    assert D(str(out_irr)) > D(str(before))
