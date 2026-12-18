"""A reserve fund held for one loan (FOLLOWUPS 290 step 2): the settings
reader and its arithmetic, and the month the fund comes back. The engine
end to end (cost line, sizing, release, several properties) is in
``test_pooled_issue.py``."""
from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.engines.cashflow import _release_reserve_funds
from app.engines.reserve_fund import LABEL_SUFFIX, RELEASE_SUFFIX, ReserveFund, read_reserve_fund
from app.models.cashflow import PeriodType

D = Decimal
pytestmark = pytest.mark.unit


@pytest.mark.parametrize("source", [
    None, {}, {"reserve_fund": None}, {"reserve_fund": "6"}, {"reserve_fund": {}},
    {"reserve_fund": {"months": 0}}, {"reserve_fund": {"months": -3}},
    {"reserve_fund": {"months": 61}}, {"reserve_fund": {"months": "soon"}},
    {"reserve_fund": {"amount": 0}}, {"reserve_fund": {"amount": "nan"}},
])
def test_no_usable_setting_is_no_fund(source) -> None:
    assert read_reserve_fund(source) is None


def test_months_of_the_yearly_payment() -> None:
    fund = read_reserve_fund({"reserve_fund": {"months": "6"}})
    assert fund == ReserveFund(months=D("6")) and fund.as_dict() == {"months": 6.0}
    assert fund.size(yearly_payment=D("240000")) == D("120000")
    assert fund.size(yearly_payment=D("0")) == D("0")


def test_a_set_amount_wins_over_months() -> None:
    fund = read_reserve_fund({"reserve_fund": {"months": 6, "amount": 428625}})
    assert fund.size(yearly_payment=D("240000")) == D("428625")
    assert fund.as_dict() == {"months": 6.0, "amount": 428625.0}
    # A bad months figure next to a good amount is dropped, not fatal.
    assert read_reserve_fund({"reserve_fund": {"months": 99, "amount": 5000}}) == ReserveFund(amount=D("5000"))


def _rows(types: list[PeriodType]) -> list[SimpleNamespace]:
    return [SimpleNamespace(period=i, period_type=t, net_cash_flow=D("100")) for i, t in enumerate(types)]


def _loan(label: str, start: str, vehicle: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(), label=label, vehicle_type="debt", stack_position=1, source={},
        exit_terms={"vehicle": vehicle}, active_phase_start=start, active_phase_end="exit")


def test_the_fund_comes_back_when_the_loan_is_paid_off() -> None:
    """At the sale for a loan the sale retires; in the first month of the
    loan that refinances it otherwise. One inflow, the same dollars."""
    types = [PeriodType.acquisition] * 2 + [PeriodType.lease_up] * 3 + [PeriodType.stabilized] * 4 + [PeriodType.exit]
    phases = [SimpleNamespace(period_type=PeriodType.acquisition, months=2),
              SimpleNamespace(period_type=PeriodType.lease_up, months=3),
              SimpleNamespace(period_type=PeriodType.stabilized, months=4),
              SimpleNamespace(period_type=PeriodType.exit, months=1)]
    takeout = _loan("Takeout", "stabilized", "sale")
    bridge = _loan("Bridge", "acquisition", str(takeout.id))
    lines = [
        SimpleNamespace(source_capital_module_id=bridge.id, label=f"Bridge{LABEL_SUFFIX}", amount=D("40000")),
        SimpleNamespace(source_capital_module_id=takeout.id, label=f"Takeout{LABEL_SUFFIX}", amount=D("90000")),
        SimpleNamespace(source_capital_module_id=takeout.id, label="Takeout — Finance Costs", amount=D("7000")),
    ]
    rows, items = _rows(types), []
    series = [r.net_cash_flow for r in rows]
    total = _release_reserve_funds(uuid.uuid4(), [bridge, takeout], lines, rows, series, items, phases)

    assert total == D("130000")
    assert {(i.label, i.period, D(str(i.net_amount))) for i in items} == {
        (f"Bridge{RELEASE_SUFFIX}", 5, D("40000")),      # the takeout's first month
        (f"Takeout{RELEASE_SUFFIX}", 9, D("90000")),     # the sale
    }
    assert all(i.adjustments["direction"] == "inflow" for i in items)
    assert [r.net_cash_flow for r in rows] == series
    assert series[5] == D("40100") and series[9] == D("90100")
    assert sum(series) == D("1000") + total


def test_no_fund_lines_no_release() -> None:
    rows, items = _rows([PeriodType.acquisition, PeriodType.exit]), []
    series = [r.net_cash_flow for r in rows]
    loan = _loan("Senior", "acquisition", "sale")
    assert _release_reserve_funds(uuid.uuid4(), [loan], [], rows, series, items, []) == D("0")
    assert items == [] and series == [D("100"), D("100")]
