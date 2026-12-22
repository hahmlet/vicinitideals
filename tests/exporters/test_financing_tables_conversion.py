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
def test_the_sheet_says_a_set_amount_passes_on_what_one_property_does_not_need() -> None:
    issue = {"properties": [
        {"project_id": "p4", "name": "P4", "amount": "3049715", "share_pct": 89.7},
        {"project_id": "ah", "name": "Alcove Hollywood", "amount": "350285", "share_pct": 10.3},
    ], "amount": "3400000"}
    note = ("A set amount: P4 keeps what its costs still need and the rest is passed "
            "to the other properties.")
    rows = _rows({"issue_summary": issue, "pass_extra": {"from": "p4"}})
    assert rows["P4"][0] == 3049715 and rows["Alcove Hollywood"][0] == 350285
    assert note in rows
    # The property it starts from is no longer one of the loan's: still said.
    gone = _rows({"issue_summary": issue, "pass_extra": {"from": "elsewhere"}})
    assert ("A set amount: the property it starts from keeps what its costs still need and the "
            "rest is passed to the other properties.") in gone
    assert note not in _rows({"issue_summary": issue})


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


@pytest.mark.unit
def test_the_sheet_states_a_variable_rate() -> None:
    """FOLLOWUPS 285 slice 10: the rate the loan pays, the most it can pay
    under its cap, what the cap costs and whether the lender's test covers it."""
    result = {
        "index_pct": 3.25, "spread_pct": 0.1, "pay_rate_pct": 3.35, "at_the_cap": False,
        "cap_strike_pct": 4.5, "cap_term_years": 5, "max_rate_pct": 4.6,
        "extra_interest_at_cap": "125000", "cap_cost": "150000", "escrow_annual": "37500",
        "test_rate_pct": 5.95, "max_rate_with_fees_pct": 5.2, "test_covers_cap": True,
    }
    rows = _rows({"variable_rate": {"index_pct": 3.25}, "variable_rate_result": result})
    assert "Tower bonds: a variable rate" in rows
    assert rows["Index assumed"][0] == 3.25 and rows["The loan pays"][0] == 3.35
    assert rows["The most the loan can pay under the cap"][0] == 4.6
    assert rows["A year's extra interest at that rate"][0] == 125000
    assert rows["The cap costs, at closing"][0] == 150000
    assert rows["Set aside each year for the next cap"][0] == 37500
    assert rows["Result"][0] == "The lender's test covers the cap"
    assert "The rate by loan year, from year 1 (the last carries on)" not in rows
    moving = _rows({"variable_rate": {"index_pct": 3.25}, "variable_rate_result": {
        **result, "rates_by_year": [3.35, 3.6, 4.6], "highest_rate_pct": 4.6, "highest_year": 3}})
    assert moving["The rate by loan year, from year 1 (the last carries on)"][:3] == [3.35, 3.6, 4.6]

    bare = _rows({"variable_rate": {"index_pct": 3.25}, "variable_rate_result": {
        **result, "cap_strike_pct": None, "max_rate_pct": None, "test_covers_cap": None}})
    assert bare["Rate cap"][0] == "None: nothing limits the rate"
    assert "The cap costs, at closing" not in bare
    # The setting alone gets the loan onto the sheet; nothing variable, no section.
    assert financing_tables.has_tables({"capital_modules": [_loan({"variable_rate": {"index_pct": 3}})],
                                        "outputs": {}})
    assert not any("a variable rate" in label for label in _rows({"conversion": {"at": "operation_stabilized"}}))


@pytest.mark.unit
def test_the_loans_table_shows_each_loans_tax_escrow() -> None:
    """FOLLOWUPS 285 (Steph 12-19): the tax escrow held until the exemption
    is granted, added up over the properties, in its own column; no column
    when no loan holds one."""
    def table(lines: list) -> dict[str, list]:
        ws = Workbook().active
        ctx = {"capital_modules": [_loan({"amount": 1000000, "tax_escrow": {"months": 6, "tax_rate_pct": 1.0}})],
               "outputs": {}, "use_lines": {"p1": lines[:1], "p2": lines[1:]}, "projects": []}
        assert financing_tables.has_tables(ctx)
        financing_tables.build_financing_tables(ws, ctx)
        return {str(r[0]): list(r[1:]) for r in ws.iter_rows(values_only=True) if r[0]}

    rows = table([SimpleNamespace(label="Tower bonds — Tax Escrow", amount=12500, source_capital_module_id="m1"),
                  SimpleNamespace(label="Tower bonds — Tax Escrow", amount=25000, source_capital_module_id="m1")])
    assert rows["Loan"][-1] == "Its tax escrow"
    assert rows["Tower bonds"][6] == 37500
    assert "Its tax escrow" not in table([])["Loan"]
