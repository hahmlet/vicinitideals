"""FOLLOWUPS 256: the export's per-year levered rows read the equity series.

After the 12-10 returns fix the engine prices Levered IRR on the equity
series (NCF + loan draws − loan payoffs at sale) and Unlevered IRR on NCF +
DS − loan-driven cash. The export's annual Levered Cash Flow rows, the
per-year matrix (Levered CF, IRR if exit at year Y) and Combined Unlevered
IRR still read NCF, whose sale is gross: leveraged deals were overstated.
"""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import PAYOFF_LABEL_PREFIX, _compute_xirr
from app.engines.underwriting_rollup import (
    equity_by_period,
    load_equity_inputs,
    unlevered_by_period,
)
from app.exporters.investor_export import _by_year, _load_all, export_investor_workbook
from app.models.cashflow import CashFlow, CashFlowLineItem, OperationalOutputs
from tests.engines.test_levered_returns import _seed
from tests.exporters._parity_helpers import monthly_xirr

D = Decimal
pytestmark = [pytest.mark.asyncio, pytest.mark.integration]


def _row(ws, label: str) -> int:
    for r in range(1, ws.max_row + 1):
        if ws.cell(row=r, column=1).value == label:
            return r
    raise AssertionError(f"no row {label!r} on {ws.title}")


def _years(ws, header_row: int) -> dict[int, int]:
    """{year: column} from a header row of 'Y0', 'Y1', …"""
    out = {}
    for c in range(2, ws.max_column + 1):
        v = ws.cell(row=header_row, column=c).value
        if isinstance(v, str) and v.startswith("Y") and v[1:].isdigit():
            out[int(v[1:])] = c
    return out


async def test_payoff_item_carries_year_end_fractions(session: AsyncSession) -> None:
    dm_id, _loan_id = await _seed(session)
    payoff = (
        await session.execute(
            select(CashFlowLineItem).where(
                CashFlowLineItem.scenario_id == dm_id,
                CashFlowLineItem.label == f"{PAYOFF_LABEL_PREFIX}Senior",
            )
        )
    ).scalar_one()
    by_period = {int(k): D(str(v)) for k, v in payoff.adjustments["payoff_fraction_by_period"].items()}
    at_sale = D(str(payoff.adjustments["payoff_fraction"]))
    periods = sorted(by_period)
    assert periods[0] == 12 and all(b - a == 12 for a, b in zip(periods, periods[1:]))
    assert periods[-1] < payoff.period
    values = [by_period[p] for p in periods]
    # A P&I loan amortizes: each year-end balance below the last, all above the sale's.
    assert all(b < a for a, b in zip(values, values[1:])), values[:4]
    assert values[0] < D("1") and values[-1] > at_sale


async def test_equity_parts_and_simulated_sale(session: AsyncSession) -> None:
    dm_id, _loan_id = await _seed(session)
    inp = await load_equity_inputs(dm_id, session)
    assert inp is not None
    (pid,) = list(inp.ncf)
    ncf = dict(inp.ncf[pid])

    parts: dict = {}
    eq = equity_by_period(inp, parts=parts)
    for p, v in eq.items():
        drawn, repaid = parts[p]
        assert v == ncf[p] + drawn - repaid, p
    assert sum(d for d, _ in parts.values()) == D("800000")
    exit_p = inp.exit_period[pid]
    frac = inp.fracs[pid][next(iter(inp.fracs[pid]))]
    assert parts[exit_p][1] == D("800000") * frac

    # A simulated sale at or after the project's own sale changes nothing.
    assert equity_by_period(inp, exit_period=exit_p, sales={pid: D("1")}) == eq

    # A sale at the end of year 5: the series stops at period 60, the sale
    # price arrives there and the loan repays its year-5 balance.
    (mid,) = list(inp.fracs[pid])
    frac60 = inp.fracs_by_period[pid][mid][60]
    sim = equity_by_period(inp, exit_period=60, sales={pid: D("5000000")})
    assert max(sim) == 60
    assert sim[60] == ncf[60] + D("5000000") - D("800000") * frac60
    assert all(sim[p] == eq[p] for p in sim if p < 60)
    unlev = unlevered_by_period(inp, exit_period=60, sales={pid: D("5000000")})
    assert max(unlev) == 60


async def test_export_levered_rows_are_the_equity_series(session: AsyncSession) -> None:
    dm_id, _loan_id = await _seed(session)
    out = (
        await session.execute(
            select(OperationalOutputs).where(OperationalOutputs.scenario_id == dm_id)
        )
    ).scalar_one()
    # The seed runs the waterfall, which rewrites the stored Equity Required;
    # the export prices the series the site's Levered IRR is priced on
    # (Equity Required as the cash flow compute set it, FOLLOWUPS 19).
    inp = (await _load_all(session, dm_id))["equity_inputs"]
    series = equity_by_period(inp)
    assert abs(_compute_xirr([series[p] for p in sorted(series)])
               - D(str(out.project_irr_levered))) < D("0.0001")
    equity_annual = _by_year(series)
    ncf_annual = _by_year({
        r.period: D(str(r.net_cash_flow))
        for r in (
            await session.execute(select(CashFlow).where(CashFlow.scenario_id == dm_id))
        ).scalars()
    })

    wb = load_workbook(BytesIO(await export_investor_workbook(dm_id, session)))

    # Underwriting Cash Flow: the Levered row is a formula over the rows
    # above it; evaluated here from their values it is the equity series.
    ws = wb["Underwriting Cash Flow"]
    years = _years(ws, 2)
    rows = {label: _row(ws, label) for label in (
        "NOI", "Capital Events (acq + exit)", "Loan & Grant Draws", "Debt Service",
    )}

    def val(label: str, col: int) -> D:
        return D(str(ws.cell(row=rows[label], column=col).value or 0))

    lev_formula = ws.cell(row=_row(ws, "Levered Cash Flow"), column=years[0]).value
    assert isinstance(lev_formula, str) and lev_formula.startswith("=")
    differs = False
    for year, col in years.items():
        levered = (val("NOI", col) + val("Capital Events (acq + exit)", col)
                   + val("Loan & Grant Draws", col) - val("Debt Service", col))
        assert abs(levered - equity_annual.get(year, D(0))) < D("1"), year
        differs = differs or abs(levered - ncf_annual.get(year, D(0))) > D("1")
    # The loan goes in at close and is repaid at the sale (year 31).
    assert differs, "the levered row must not be NCF on a leveraged deal"

    # Per-year matrix on Underwriting Summary.
    ws = wb["Underwriting Summary"]
    lev_row = _row(ws, "Levered Cash Flow")
    years = _years(ws, _row(ws, "Metric"))
    assert years and min(years) == 1
    # Years 1-10 here: no loan money moves in them, so they equal NCF; the
    # "if exit at Y" IRRs below repay the loan and so are not NCF's.
    for year, col in years.items():
        cell = D(str(ws.cell(row=lev_row, column=col).value))
        assert abs(cell - equity_annual[year]) < D("0.01"), year

    irr_row = _row(ws, "Levered IRR (if exit at Y)")
    last = max(years)
    (pid,) = list(inp.ncf)
    noi = {
        r.period: D(str(r.noi))
        for r in (
            await session.execute(select(CashFlow).where(CashFlow.scenario_id == dm_id))
        ).scalars()
    }
    from app.models.deal import OperationalInputs
    oi = (
        await session.execute(
            select(OperationalInputs).where(OperationalInputs.project_id == pid)
        )
    ).scalar_one()
    exit_cap = D(str(oi.exit_cap_rate_pct))
    end = last * 12
    sale = sum((noi.get(p, D(0)) for p in range(end - 11, end + 1)), D(0)) * 100 / exit_cap
    sim = equity_by_period(inp, exit_period=end, sales={pid: sale})
    expected = _compute_xirr([sim[p] for p in sorted(sim)]) / 100
    got = D(str(ws.cell(row=irr_row, column=years[last]).value))
    # The cell holds the IRR to 6 places.
    assert abs(got - expected) <= D("0.0000005"), (got, expected)

    # Combined Unlevered IRR = the engine's unlevered IRR (single project, no
    # refi): XIRR over the monthly unlevered column, as on the site.
    row = _row(ws, "Combined Unlevered IRR")
    assert "XIRR(r_uw_cf_monthly_unlevered,r_uw_cf_monthly_dates)" in ws.cell(row=row, column=2).value
    got = D(str(monthly_xirr(wb, "r_uw_cf_monthly_unlevered")))
    assert abs(got * 100 - D(str(out.project_irr_unlevered))) < D("0.0001")
