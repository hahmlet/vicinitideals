"""The replacement reserve as an account (FOLLOWUPS 290 step 3): the plan
reader and the month-by-month arithmetic. The engine end to end is in
``test_reserve_account_engine.py``."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.engines.reserve_account import CapitalItem, ReservePlan, read_plan, run_account

D = Decimal
pytestmark = pytest.mark.unit


@pytest.mark.parametrize("raw", [
    None, {}, "plan", {"opening_deposit": 0}, {"opening_deposit": "x"}, {"items": []},
    {"items": [{"label": "Roofs", "year": 3}]},                 # no amount
    {"items": [{"label": "Roofs", "year": 0, "amount": 5}]},    # no such year
    {"items": [{"label": "Roofs", "year": 2.5, "amount": 5}]},
    {"items": [{"label": "Roofs", "year": 51, "amount": 5}]},
    {"items": ["Roofs"]},
])
def test_nothing_usable_is_no_plan(raw) -> None:
    assert read_plan(raw) is None


def test_a_plan_is_read_in_year_order_and_stored_as_plain_numbers() -> None:
    plan = read_plan({"opening_deposit": "50,000", "items": [
        {"label": " Boilers ", "year": "7", "amount": "$80,000"},
        {"label": "", "year": 3, "amount": 120000},
        {"label": "Paving", "year": 3, "amount": 20000},
        {"label": "Dropped", "year": 4, "amount": 0},
    ]})
    assert plan == ReservePlan(D("50000"), (
        CapitalItem("Capital item", 3, D("120000")), CapitalItem("Paving", 3, D("20000")),
        CapitalItem("Boilers", 7, D("80000"))))
    assert plan.as_dict() == {"opening_deposit": 50000.0, "items": [
        {"label": "Capital item", "year": 3, "amount": 120000.0},
        {"label": "Paving", "year": 3, "amount": 20000.0},
        {"label": "Boilers", "year": 7, "amount": 80000.0}]}
    assert read_plan(plan.as_dict()) == plan
    # A balance that comes with the purchase is a plan of its own.
    came = read_plan({"transferred": "30,000"})
    assert came == ReservePlan(transferred=D("30000")) and came.as_dict() == {"transferred": 30000.0}
    many = read_plan({"items": [{"label": str(n), "year": n, "amount": 1} for n in range(1, 20)]})
    assert len(many.items) == 12


def test_the_account_pays_items_from_the_balance_and_returns_what_is_left() -> None:
    """$1,000 a month for four years and a $10,000 opening deposit. A $15,000
    item in year 2 is covered (10,000 + 13 deposits = 23,000); a $30,000 item
    in year 3 is not: the balance pays what it has and the month pays the rest.
    Month 0 is the closing (no deposit); the closing and months 1-12 are
    year 1, and an item is due in its year's first month after closing
    (month 1, 13, 25: FOLLOWUPS 324 ruling 2)."""
    plan = read_plan({"opening_deposit": 10000, "items": [
        {"label": "Roofs", "year": 2, "amount": 15000},
        {"label": "Boilers", "year": 3, "amount": 30000},
        {"label": "Paving", "year": 9, "amount": 5000}]})
    run = run_account(plan, [D("0")] + [D("1000")] * 48)

    assert run.from_reserve == [(13, "Roofs", D("15000")), (25, "Boilers", D("20000"))]
    assert run.beyond == [(25, "Boilers", D("10000"))]
    assert run.returned == D("23000")                      # the 23 deposits after the boilers
    assert run.table["rows"] == [
        {"year": 1, "start": "0", "paid_in": "22000", "spent": "0", "beyond": "0", "end": "22000"},
        {"year": 2, "start": "22000", "paid_in": "12000", "spent": "15000", "beyond": "0", "end": "19000"},
        {"year": 3, "start": "19000", "paid_in": "12000", "spent": "20000", "beyond": "10000", "end": "11000"},
        {"year": 4, "start": "11000", "paid_in": "12000", "spent": "0", "beyond": "0", "end": "23000"},
    ]
    assert run.table["items"] == [
        {"label": "Roofs", "year": 2, "amount": "15000", "from_reserve": "15000", "beyond": "0"},
        {"label": "Boilers", "year": 3, "amount": "30000", "from_reserve": "20000", "beyond": "10000"}]
    # Planned for after the sale: listed, not counted.
    assert run.table["after_sale"] == [{"label": "Paving", "year": 9, "amount": "5000"}]
    assert run.table["returned"] == "23000" and run.table["opening_deposit"] == "10000"
    # Every dollar paid in is spent on an item or returned.
    paid_in = D("10000") + D("48000")
    assert paid_in == sum(a for _m, _l, a in run.from_reserve) + run.returned


def test_a_balance_that_comes_with_the_purchase_starts_the_account() -> None:
    plan = read_plan({"opening_deposit": 1000, "transferred": 4000,
                      "items": [{"label": "Roofs", "year": 1, "amount": 4500}]})
    run = run_account(plan, [D("0")] + [D("100")] * 12)
    assert run.from_reserve == [(1, "Roofs", D("4500"))] and run.beyond == []
    assert run.table["transferred"] == "4000"
    assert run.table["rows"] == [
        {"year": 1, "start": "0", "paid_in": "6200", "spent": "4500", "beyond": "0", "end": "1700"}]
    assert run.returned == D("1700")


def test_a_part_year_at_the_end_is_its_own_row() -> None:
    run = run_account(read_plan({"items": [{"label": "Roofs", "year": 1, "amount": 500}]}),
                      [D("0")] + [D("100")] * 14)
    assert [r["year"] for r in run.table["rows"]] == [1, 2]
    # Due in the first month after closing: only that month's deposit is there.
    assert run.from_reserve == [(1, "Roofs", D("100"))] and run.beyond == [(1, "Roofs", D("400"))]
    assert run.table["rows"][1] == {"year": 2, "start": "1100", "paid_in": "200", "spent": "0",
                                    "beyond": "0", "end": "1300"}
