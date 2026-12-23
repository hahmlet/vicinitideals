"""The sponsor earnings table (FOLLOWUPS 285, outline area 9): what the
sponsor's side receives at closing and each year, by source, and what it
put in. A table of what was paid; it changes no arithmetic."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.engines.sponsor_earnings import HeldLoan, build_sponsor_earnings

pytestmark = pytest.mark.unit
D = Decimal


def test_nothing_paid_is_no_table() -> None:
    assert build_sponsor_earnings(last_period=59) is None
    assert build_sponsor_earnings(last_period=59, fee_at_close=D("0"),
                                  owner_by_period={3: D("0")}) is None


def test_rows_by_source_closing_and_years() -> None:
    table = build_sponsor_earnings(
        # Closing and months 1-12 are year 1 (FOLLOWUPS 324 ruling 2):
        # months 0-25 are three years.
        last_period=25,
        fee_at_close=D("600000"),
        deferred_fee_by_period={5: D("10000"), 14: D("15000.40")},
        asset_mgmt_fee_by_period={1: D("100"), 2: D("100"), 14: D("250")},
        fees_behind_loans=[("Administrator fee", {1: D("4583.33"), 13: D("4720.83")})],
        loans_held=[HeldLoan("Series C", D("6475000"),
                             {6: D("20000"), 25: D("6500000")})],
        owner_by_period={0: D("-250000"), 7: D("30000"), 25: D("1000000")},
    )
    assert table["years"] == 3
    rows = {r["kind"]: r for r in table["received"]}
    assert list(rows) == ["fee_at_close", "deferred_fee", "asset_mgmt_fee",
                          "fee_behind_loan", "loan_held", "owner"]
    assert rows["fee_at_close"]["at_close"] == "600000"
    assert rows["fee_at_close"]["by_year"] == ["0", "0", "0"]
    assert rows["deferred_fee"]["by_year"] == ["10000", "15000", "0"]
    assert rows["asset_mgmt_fee"] == {
        "label": "Asset management fee", "kind": "asset_mgmt_fee", "at_close": "0",
        "by_year": ["200", "250", "0"], "total": "450"}
    assert rows["fee_behind_loan"]["label"] == "Administrator fee"
    assert rows["fee_behind_loan"]["by_year"] == ["4583", "4721", "0"]
    assert rows["loan_held"]["label"] == "Payments on Series C"
    assert rows["loan_held"]["by_year"] == ["20000", "0", "6500000"]
    # The owner's contribution is not a negative receipt: it is "paid in".
    assert rows["owner"]["by_year"] == ["30000", "0", "1000000"]
    paid = {r["kind"]: r for r in table["paid_in"]}
    assert paid["loan_held"]["label"] == "Lent as Series C"
    assert paid["loan_held"]["at_close"] == "6475000"
    assert paid["owner"]["by_year"] == ["250000", "0", "0"]

    assert table["received_at_close"] == "600000"
    assert table["received_by_year"] == ["64783", "19971", "7500000"]
    assert table["received_total"] == "8184755"          # of the exact cents
    assert table["paid_in_total"] == "6725000"
    assert table["net_total"] == "1459755"
    assert table["notes"] == []


def test_a_held_loan_with_scheduled_payments_says_what_is_missing() -> None:
    table = build_sponsor_earnings(
        last_period=11,
        loans_held=[HeldLoan("Seller Note", D("500000"), {11: D("480000")}, leftover_cash=False)],
    )
    assert table["received"][0]["total"] == "480000"
    assert "Seller Note has scheduled payments" in table["notes"][0]


def test_a_deferred_fee_larger_than_the_fee_lines_pays_nothing_at_closing() -> None:
    table = build_sponsor_earnings(last_period=11, fee_at_close=D("-5"),
                                   deferred_fee_by_period={3: D("100")})
    assert [r["kind"] for r in table["received"]] == ["deferred_fee"]
    assert table["paid_in"] == [] and table["net_total"] == "100"


def test_a_held_loan_drawn_for_less_than_its_amount_says_so() -> None:
    """The waterfall draws a loan only for what the cash flow needs; the
    table counts what was drawn and says what was not."""
    table = build_sponsor_earnings(
        last_period=11,
        loans_held=[HeldLoan("Series C", D("692403"), {11: D("750000")}, stated=D("795253"))],
    )
    assert table["paid_in"][0]["total"] == "692403"
    assert "needed $692403 of its $795253" in table["notes"][0]
    # Drawn in full (to the dollar): nothing to say.
    quiet = build_sponsor_earnings(
        last_period=11,
        loans_held=[HeldLoan("Series C", D("795253.40"), {11: D("1")}, stated=D("795253"))],
    )
    assert quiet["notes"] == []
