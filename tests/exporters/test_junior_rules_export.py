"""The workbook and the junior bond rules of FOLLOWUPS 401.

The rules run month by month in the app. The workbook carries what they
come to: the reserves' earnings and release get their own row on the
Underwriting Cash Flow sheet, inside the Levered and Unlevered formulas, so
those still equal the engine's series; the Financing Tables sheet states
each rule as set and what the fees and the deposit were paid, and says the
workbook has no formula for them.
"""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.underwriting_rollup import (
    equity_by_period,
    load_equity_inputs,
    unlevered_by_period,
)
from app.exporters.investor_export import _by_year, export_investor_workbook
from tests.engines.test_junior_rules_401 import seed_all_rules
from tests.exporters._parity_helpers import evaluate_cell

D = Decimal
pytestmark = [pytest.mark.asyncio, pytest.mark.integration]
HELD_ROW = "Reserves Held for Junior Bonds: Interest Earned & Released"


def _row(ws, label: str) -> int:
    for r in range(1, ws.max_row + 1):
        if ws.cell(row=r, column=1).value == label:
            return r
    raise AssertionError(f"no row {label!r} on {ws.title}")


async def test_the_cash_flow_sheet_carries_the_reserves_and_still_matches_the_engine(
    session: AsyncSession,
) -> None:
    ids = await seed_all_rules(session)
    blob = await export_investor_workbook(ids["dm"], session)
    wb = load_workbook(BytesIO(blob))
    ws = wb["Underwriting Cash Flow"]
    header = 2
    years = {int(str(ws.cell(row=header, column=c).value)[1:]): c
             for c in range(2, ws.max_column + 1)
             if str(ws.cell(row=header, column=c).value or "").startswith("Y")}
    held, lev, unl = _row(ws, HELD_ROW), _row(ws, "Levered Cash Flow"), _row(ws, "Unlevered Cash Flow")
    # $225 a month, twelve months a year (the sale, and the $60,000 coming
    # back, is past the sheet's ten years here).
    for year in range(1, max(years) + 1):
        assert abs(D(str(ws.cell(row=held, column=years[year]).value)) - D("2700")) < 1, year

    inp = await load_equity_inputs(ids["dm"], session)
    levered = _by_year(equity_by_period(inp))
    unlevered = _by_year(unlevered_by_period(inp))
    got_lev: dict[int, Decimal] = {}
    for year, col in years.items():
        letter = ws.cell(row=lev, column=col).column_letter
        assert f"{letter}{held}" in ws.cell(row=lev, column=col).value
        assert f"{letter}{held}" in ws.cell(row=unl, column=col).value
        got_lev[year] = D(str(evaluate_cell(wb, ws.title, f"{letter}{lev}") or 0))
        got = D(str(evaluate_cell(wb, ws.title, f"{letter}{unl}") or 0))
        assert abs(got - unlevered.get(year, D(0))) < 1, (year, got, unlevered.get(year))
        if year >= 2:
            assert abs(got_lev[year] - levered.get(year, D(0))) < 1, (year, got_lev[year])
    # Years 0 and 1 together: the sheet books the loans' first draw in year
    # 0 where the engine's equity goes in first across the closing month and
    # month 1 (as on a deal without these rules).
    assert abs(got_lev[0] + got_lev[1] - levered[0] - levered[1]) < 1


async def test_the_financing_tables_state_each_rule(session: AsyncSession) -> None:
    ids = await seed_all_rules(session)
    blob = await export_investor_workbook(ids["dm"], session)
    ws = load_workbook(BytesIO(blob))["Financing Tables"]
    rows = {str(r[0]): list(r[1:]) for r in ws.iter_rows(values_only=True) if r[0]}
    assert "Junior Class A: junior bond rules" in rows
    assert "Junior Class B: junior bond rules" in rows
    deposit = rows["Taken ahead of it: Capital expense deposit, first year"]
    assert deposit[0] == 1200 and deposit[2] == "paid in all" and deposit[3] > 0
    assert rows["Paid behind it (1): Managing Member fee"][1] == "paid in all"
    assert "Paid behind it (2): Asset manager fee" in rows
    target = rows["Paid down to a target balance on each payment date"]
    assert target[0] == "4 dates, every 6 months from loan month 6"
    assert (target[2], target[4]) == (295000, 270000)
    assert rows["Cash pays it at most (a year, on principal plus deferred interest)"][0] == 7
    assert rows["Overdue interest bears the loan's rate plus"][0] == 2
    reserves = rows["Reserves held with it"]
    assert reserves[0] == 60000 and abs(reserves[2] - 2700) < 0.01
    assert reserves[3] == "handed back at payoff"
    assert any(k.startswith("These rules are applied by the app each month") for k in rows)


async def test_the_financing_tables_state_the_three_more_rules(session: AsyncSession) -> None:
    """FOLLOWUPS 405b: a fee paid from the owner's part, a fee growing each
    January 1 (with the loan's first month), reserve earnings counted in
    the senior coverage; none of them stated when off."""
    from tests.engines.test_bond_rules_405b import _seed

    for on in (False, True):
        ids = await _seed(session, on=on)
        blob = await export_investor_workbook(ids["dm"], session)
        ws = load_workbook(BytesIO(blob))["Financing Tables"]
        rows = {str(r[0]): list(r[1:]) for r in ws.iter_rows(values_only=True) if r[0]}
        owner = "Paid from the owner's part, after every junior (1): Asset manager fee"
        counted = "Its earnings counted in the senior loans' coverage (a year)"
        admin = rows["Paid behind it (1): Administrator fee"]
        if not on:
            assert "Paid behind it (1): Asset manager fee" in rows and owner not in rows
            assert counted not in rows
            assert "January" not in admin[0]
            continue
        assert owner in rows and rows[owner][1] == "paid in all" and rows[owner][2] > 0
        assert "grows each January 1 (first month 2026-10)" in admin[0]
        assert abs(rows[counted][0] - 2700) < 0.01
