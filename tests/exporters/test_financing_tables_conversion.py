"""The workbook's Financing Tables sheet states a converting loan's test
(FOLLOWUPS 285 area 10)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from app.exporters import financing_tables


def _loan(source: dict) -> SimpleNamespace:
    return SimpleNamespace(label="Tower bonds", vehicle_type="debt", stack_position=1,
                           source=source, carry={}, id="m1")


def _rows(source: dict) -> dict[str, list]:
    ws = Workbook().active
    ctx = {"capital_modules": [_loan(source)], "outputs": {}, "use_lines": [], "projects": []}
    assert financing_tables.has_tables(ctx)
    financing_tables.build_financing_tables(ws, ctx)
    return {str(r[0]): list(r[1:]) for r in ws.iter_rows(values_only=True) if r[0]}


@pytest.mark.unit
def test_the_sheet_states_the_conversion_test_and_the_pay_down() -> None:
    result = {
        "loan_month": 24, "balance": "4000000", "noi": "300000", "payment_annual": "280000",
        "coverage": 1.07, "dscr_min": 1.25, "allowed": "3428571", "shortfall": "571429",
        "passes": False, "paid_down": "571429",
    }
    rows = _rows({"conversion": {"at": "operation_stabilized", "pay_down": True},
                  "conversion_result": result})
    assert "Tower bonds: does it convert in full (loan month 25)?" in rows
    assert rows["Owed when it converts"][0] == 4000000
    assert rows["The lender allows a loan of"][0] == 3428571
    assert rows["Short by"][0] == 571429
    assert rows["Result"][0] == "It is too large to convert in full"
    assert rows["Paid down in cash that month, in the cash flow"][0] == 571429

    fine = _rows({"conversion": {"at": "operation_stabilized"},
                  "conversion_result": {**result, "allowed": "4571429", "shortfall": "0",
                                        "passes": True, "paid_down": None}})
    assert fine["Result"][0] == "It converts in full"
    assert "Paid down in cash that month, in the cash flow" not in fine


@pytest.mark.unit
def test_a_loan_with_only_the_setting_still_gets_the_sheet() -> None:
    ctx = {"capital_modules": [_loan({"conversion": {"at": "operation_stabilized"}})], "outputs": {}}
    assert financing_tables.has_tables(ctx)
    assert not financing_tables.has_tables({"capital_modules": [_loan({"interest_rate_pct": 6})],
                                            "outputs": {}})
