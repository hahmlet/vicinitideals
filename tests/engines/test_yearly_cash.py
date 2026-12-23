"""Where each year's cash goes (FOLLOWUPS 285): the yearly table from NOI
down to who was paid. A table of what was computed; no arithmetic changes."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.engines.yearly_cash import MonthCash, Recipient, build_yearly_cash

pytestmark = pytest.mark.unit
D = Decimal


def _month(period, noi, ds, ncf, reserve="0"):
    return MonthCash(period=period, noi=D(noi), reserve=D(reserve),
                     debt_service=D(ds), net_cash_flow=D(ncf))


def test_no_months_is_no_table() -> None:
    assert build_yearly_cash(months=[], recipients=[]) is None


def test_the_top_half_adds_up_to_the_cash_handed_out() -> None:
    months = [
        _month(0, "0", "0", "-1000000"),                       # closing: costs out
        _month(1, "10000", "6000", "4000", reserve="500"),     # an ordinary month
        _month(2, "2000", "6000", "-4000", reserve="500"),     # a short month
        _month(13, "10000", "6000", "4000", reserve="500"),     # year 2 (closing + 1-12 is year 1)
        _month(14, "10000", "6000", "504000", reserve="500"),  # the sale: 500,000 in
    ]
    table = build_yearly_cash(
        months=months,
        recipients=[
            Recipient("Asset management fee", "asset_mgmt_fee", {1: D("40"), 14: D("5040")}),
            Recipient("Junior bonds", "loan", {1: D("2970"), 13: D("3000"), 14: D("300000")}),
            Recipient("Administrator fee", "fee", {13: D("0")}),            # never paid: no row
            Recipient("Owner", "owner", {1: D("990"), 13: D("1000"), 14: D("198960")}),
        ],
        found_money_by_period={13: D("250")},
    )
    assert table["years"] == 2
    rows = {r["kind"]: r for r in table["available"]}
    # The reserve is already inside NOI: shown apart, NOI shown before it.
    assert rows["noi"]["by_year"] == ["13000", "21000"]
    assert rows["reserve"]["by_year"] == ["-1000", "-1000"]
    assert rows["scheduled_loans"]["by_year"] == ["-12000", "-12000"]
    assert rows["one_time"]["by_year"] == ["-1000000", "500000"]
    assert rows["put_in"]["by_year"] == ["1004000", "0"]
    assert rows["found_money"]["by_year"] == ["0", "250"]
    assert table["hand_out_by_year"] == ["4000", "508250"]
    for y in range(2):                                           # the column adds up
        assert sum(int(r["by_year"][y]) for r in table["available"]) == int(table["hand_out_by_year"][y])

    assert [r["label"] for r in table["paid"]] == ["Asset management fee", "Junior bonds", "Owner"]
    assert table["paid"][1]["by_year"] == ["2970", "303000"] and table["paid"][1]["total"] == "305970"
    assert table["left_by_year"] == ["0", "250"] and table["left_total"] == "250"


def test_rows_that_are_nothing_every_year_are_left_out() -> None:
    table = build_yearly_cash(months=[_month(1, "100", "0", "100")], recipients=[])
    assert [r["kind"] for r in table["available"]] == ["noi"]
    assert table["paid"] == [] and table["left_total"] == "100"


def test_coverage_each_year_for_the_scheduled_loans_and_through_each_junior() -> None:
    """The outline's "coverage table by year: senior only and all debt".
    Two full years and a part year: NOI over what the scheduled loans are
    due, then over that plus each leftover-cash loan's interest in turn."""
    months = (
        # Projection years (FOLLOWUPS 324 ruling 2): months 1-12 are year 1.
        [_month(p, "10000", "8000", "2000") for p in range(1, 13)]         # year 1: 120,000 / 96,000
        + [_month(p, "9000", "8000", "1000") for p in range(13, 25)]       # year 2: 108,000 / 96,000
        + [_month(25, "9000", "8000", "501000")]                           # the sale month alone
    )
    table = build_yearly_cash(
        months=months, recipients=[],
        junior_interest=[
            ("Mezzanine bonds", {p: D("1000") for p in range(1, 26)}),      # 12,000 a year
            ("Sponsor piece", {p: D("500") for p in range(1, 13)}),         # year 1 only
            ("Never charged", {}),
        ],
    )
    cov = table["coverage"]
    assert cov["noi_by_year"] == ["120000", "108000", "9000"]
    assert [r["label"] for r in cov["rows"]] == [
        "Loans with scheduled payments", "Through Mezzanine bonds", "Through Sponsor piece"]
    scheduled, mezz, sponsor = cov["rows"]
    assert scheduled["due_by_year"] == ["96000", "96000", "8000"]
    assert scheduled["by_year"] == ["1.25", "1.12", "1.12"]
    assert mezz["due_by_year"] == ["108000", "108000", "9000"]
    assert mezz["by_year"] == ["1.11", "1.00", "1.00"]
    assert sponsor["due_by_year"] == ["114000", "108000", "9000"]
    assert sponsor["by_year"] == ["1.05", "1.00", "1.00"]
    # The lowest year is taken over full years: the sale month alone does not count.
    assert [r["lowest_year"] for r in cov["rows"]] == [2, 2, 2]


def test_no_loan_due_anything_is_no_coverage_block() -> None:
    assert build_yearly_cash(months=[_month(1, "100", "0", "100")], recipients=[])["coverage"] is None
    # A year with nothing due, or no NOI, shows no ratio.
    table = build_yearly_cash(
        months=[_month(0, "0", "500", "-500"), _month(13, "1000", "0", "1000"), _month(25, "1000", "800", "200")],
        recipients=[])
    assert table["coverage"]["rows"][0]["by_year"] == [None, None, "1.25"]
    assert table["coverage"]["rows"][0]["lowest_year"] == 3     # no full year: the lowest there is
