"""The replacement reserve as an account, through the cash flow engine and
the waterfall (FOLLOWUPS 290 step 3). The arithmetic alone is in
``test_reserve_account.py``."""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.engines.test_pooled_issue import FIRST, _close, _deal

D = Decimal
PER_UNIT = 300        # x 8 units = $2,400 a year, growing with expenses


def _one_time(deal) -> Decimal:
    return D(next(r for r in deal["yearly"]["available"] if r["kind"] == "one_time")["total"])


@pytest.mark.asyncio
@pytest.mark.integration
async def test_without_capital_items_the_reserve_is_spent_as_before(session: AsyncSession) -> None:
    """Steph 12-17: "assume it is all spent on the building unless capital
    items are entered". No plan: nothing tracked, nothing returned. An
    opening deposit on its own is a cost at closing the financing raises."""
    plain = await _deal(session, [FIRST], reserve_per_unit=PER_UNIT)
    assert plain["account"] is None and plain["reserve_events"] == []
    assert "Replacement Reserve — opening deposit" not in plain["lines"][0]

    opened = await _deal(session, [FIRST], reserve_per_unit=PER_UNIT, plan={"opening_deposit": 20000})
    assert opened["lines"][0]["Replacement Reserve — opening deposit"] == D("20000")
    assert opened["account"] is None and opened["reserve_events"] == []
    assert _close(opened["uses"], plain["uses"] + 20000, "1")
    assert opened["amount"]["Senior"] == plain["amount"]["Senior"]            # NOI is untouched
    assert _close(opened["amount"]["Sponsor piece"], plain["amount"]["Sponsor piece"] + 20000, "2")

    # The plan taken away again: the engine's line goes with it.
    assert (await _deal(session, [FIRST], reserve_per_unit=PER_UNIT, plan={}))["lines"][0].get(
        "Replacement Reserve — opening deposit") is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_capital_items_are_paid_from_the_reserve_and_the_rest_comes_back(session: AsyncSession) -> None:
    """With capital items the reserve is an account. A small item in year 2
    is paid from the balance and costs the deal nothing more; a big one in
    year 4 takes the balance and the rest out of that month's cash; what is
    in the account at the end returns with the sale."""
    plain = await _deal(session, [FIRST], reserve_per_unit=PER_UNIT)
    plan = {"opening_deposit": 20000, "items": [
        {"label": "Paving", "year": 2, "amount": 3000},
        {"label": "Roofs", "year": 4, "amount": 90000}]}
    deal = await _deal(session, [FIRST], reserve_per_unit=PER_UNIT, plan=plan)
    table, events = deal["account"], deal["reserve_events"]
    assert table and table["opening_deposit"] == "20000" and table["after_sale"] == []

    by_label = {e["label"]: e for e in events}
    assert set(by_label) == {
        "Paving — from the replacement reserve", "Roofs — from the replacement reserve",
        "Roofs — beyond the replacement reserve", "Replacement Reserve — balance returned"}
    paving = by_label["Paving — from the replacement reserve"]
    covered = by_label["Roofs — from the replacement reserve"]
    beyond = by_label["Roofs — beyond the replacement reserve"]
    back = by_label["Replacement Reserve — balance returned"]
    first = min(e["month"] for e in events) - 12                # Paving is due in month 12
    assert (paving["month"] - first, covered["month"] - first, beyond["month"] - first) == (12, 36, 36)
    assert paving["amount"] == D("3000") and paving["direction"] == "informational"
    assert covered["amount"] + beyond["amount"] == D("90000")
    assert beyond["direction"] == "outflow" and D("50000") < beyond["amount"] < D("70000")
    assert back["direction"] == "inflow" and back["at_sale"] and back["amount"] > 0
    assert _close(back["amount"], D(table["returned"]), "1")

    # Every dollar paid in is spent on an item or returned.
    paid_in = sum(D(r["paid_in"]) for r in table["rows"])
    assert _close(paid_in, paving["amount"] + covered["amount"] + back["amount"], str(len(table["rows"])))
    assert sum(D(r["beyond"]) for r in table["rows"]) == beyond["amount"].quantize(D("1"))
    assert table["rows"][0]["start"] == "0" and D(table["rows"][0]["paid_in"]) > 20000

    # Sizing: only the opening deposit is new. The deal's one-time cash
    # moves by the deposit going out, the part of the roofs the reserve
    # could not pay, and the balance coming back.
    assert deal["amount"]["Senior"] == plain["amount"]["Senior"]
    assert _close(deal["uses"], plain["uses"] + 20000, "1")
    assert _close(_one_time(deal), _one_time(plain) - 20000 - beyond["amount"] + back["amount"], "3")
