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


@pytest.mark.unit
def test_the_sheet_states_the_tax_warnings() -> None:
    """FOLLOWUPS 285 slice 10: each tax check, its figure against its limit,
    and each property under the residential rental rule."""
    result = {
        "tax_exempt_proceeds": "10000000", "other_money": "50000", "warnings": 2, "passes": False,
        "checks": [
            {"key": "issuance_costs", "label": "Costs of issuance paid from tax-exempt bonds",
             "pct": 4.5, "max_pct": 2.0, "ok": False, "note": "$250,000 is over."},
            {"key": "good_use", "label": "Tax-exempt bond money not used for the charity's own purpose",
             "pct": 4.5, "max_pct": 5.0, "ok": True, "note": "Within the 5% allowed."},
            {"key": "residential_rental",
             "label": "Existing rental housing is set aside for low-income residents",
             "ok": False, "note": "Not shown for: The Alcoves."},
            {"key": "earnings", "label": "Earnings on bond money held", "pct": 3.0, "max_pct": None,
             "ok": None, "note": "Cannot be checked."},
        ],
        "properties": [{"property": "The Alcoves", "ok": False, "note": "the deal shows none."},
                       {"property": "The Tower", "ok": True, "note": "Substantially rehabilitated."}],
    }
    rows = _rows({"tax_status": "tax_exempt", "tax_check_result": result})
    assert "Tax rules for the tax-exempt bonds (warnings; bond counsel decides)" in rows
    assert rows["Tax-exempt bond proceeds"][0] == 10000000
    assert rows["Other money in the deal (taxable loans, equity, grants)"][0] == 50000
    costs = rows["Costs of issuance paid from tax-exempt bonds"]
    assert costs[2] == "Warning" and costs[3] == "$250,000 is over."
    assert rows["Tax-exempt bond money not used for the charity's own purpose"][2] == "Meets it"
    assert rows["Earnings on bond money held"][2] in ("", None)
    assert rows["   The Alcoves"][2] == "Warning" and rows["   The Tower"][2] == "Meets it"
    # No result: no section.
    assert not any("Tax rules" in label for label in _rows({"conversion": {"at": "operation_stabilized"}}))
