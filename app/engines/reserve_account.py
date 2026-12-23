"""The replacement reserve as an account with a balance (FOLLOWUPS 290
step 3, Steph 2026-12-17).

Without a plan the replacement reserve is what it always was: a per-unit
amount set aside every month, below NOI, and treated as spent on the
building (Steph: "assume it is all spent on the building unless capital
items are entered"). Nothing is tracked and nothing comes back.

A plan lives on the property, ``OperationalInputs.replacement_reserve_plan``:

    {"opening_deposit": 50000, "transferred": 30000,
     "items": [{"label": "Roofs", "year": 3, "amount": 120000}, ...]}

* ``opening_deposit``: paid in at closing, a cost the financing raises
  (buildings are bought with no reserves: "it must be built out of debt
  proceeds"). On its own it is just that cost.
* ``transferred``: a reserve balance the seller hands over with the
  building ("If OM does offer reserves acquired as part of purchase price,
  we can use those"). It is in the price already, so it costs nothing
  more; it only starts the account's balance.
* ``items``: planned capital work, each in a projection year (the closing
  month and months 1-12 are year 1: yearly_cash.year_index) and due in that
  year's first operating month (month 1, 13, 25, ...). With at least one item
  the reserve becomes an account: the opening deposit, a transferred
  balance and every month's deposit go in, each item is paid from the balance, the part of an item
  the balance cannot cover is paid from that month's cash, and what is
  left at the end is returned with the sale.

The account never covers an operating shortfall and earns nothing.

Pure: settings and arithmetic only. The cash flow engine books the cash.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.engines.yearly_cash import year_index

ZERO = Decimal("0")
_ONE = Decimal("1")
OPENING_LABEL = "Replacement Reserve — opening deposit"
RETURNED_LABEL = "Replacement Reserve — balance returned"
MAX_ITEMS = 12
MAX_YEAR = 50


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value).replace(",", "").replace("$", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _whole(value: Decimal) -> str:
    return str(Decimal(value).quantize(_ONE))


@dataclass(frozen=True)
class CapitalItem:
    label: str
    year: int
    amount: Decimal


@dataclass(frozen=True)
class ReservePlan:
    opening_deposit: Decimal = ZERO
    items: tuple[CapitalItem, ...] = ()
    transferred: Decimal = ZERO

    def as_dict(self) -> dict:
        """What the property stores: plain numbers, set keys only."""
        out: dict = {}
        if self.opening_deposit > ZERO:
            out["opening_deposit"] = float(self.opening_deposit)
        if self.transferred > ZERO:
            out["transferred"] = float(self.transferred)
        if self.items:
            out["items"] = [
                {"label": i.label, "year": i.year, "amount": float(i.amount)} for i in self.items
            ]
        return out


def read_plan(raw: object) -> ReservePlan | None:
    """Read a stored or typed plan; None when nothing usable is set. Items
    with no amount or a year outside 1..50 are dropped; at most twelve are
    kept, in year order."""
    if not isinstance(raw, dict):
        return None
    opening, transferred = _dec(raw.get("opening_deposit")), _dec(raw.get("transferred"))
    items: list[CapitalItem] = []
    for entry in raw.get("items") or []:
        if not isinstance(entry, dict):
            continue
        amount, year = _dec(entry.get("amount")), _dec(entry.get("year"))
        if amount is None or amount <= ZERO or year is None or year != year.to_integral_value():
            continue
        if not 1 <= int(year) <= MAX_YEAR:
            continue
        label = str(entry.get("label") or "").strip()[:80] or "Capital item"
        items.append(CapitalItem(label, int(year), amount))
    items.sort(key=lambda i: i.year)          # stable: typed order within a year
    plan = ReservePlan(
        opening_deposit=opening if opening is not None and opening > ZERO else ZERO,
        items=tuple(items[:MAX_ITEMS]),
        transferred=transferred if transferred is not None and transferred > ZERO else ZERO,
    )
    return plan if plan.as_dict() else None


@dataclass
class AccountRun:
    """What the account did, month by month (index 0 = the first month)."""

    from_reserve: list[tuple[int, str, Decimal]] = field(default_factory=list)
    beyond: list[tuple[int, str, Decimal]] = field(default_factory=list)
    returned: Decimal = ZERO
    table: dict = field(default_factory=dict)


def run_account(plan: ReservePlan, deposits: list[Decimal]) -> AccountRun:
    """Run the account over the deal's months. ``deposits`` is each month's
    replacement reserve deposit, the first month first."""
    run = AccountRun()
    months = len(deposits)
    due: dict[int, list[CapitalItem]] = {}
    after_sale: list[CapitalItem] = []
    for item in plan.items:
        month = 12 * (item.year - 1) + 1
        if month >= months:
            after_sale.append(item)
        else:
            due.setdefault(month, []).append(item)

    balance = ZERO
    rows: list[dict] = []
    items_out: list[dict] = []
    year: dict[str, Decimal] = {}
    for month, deposit in enumerate(deposits):
        if month == 0 or year_index(month) != year_index(month - 1):
            year = {"start": balance, "paid_in": ZERO, "spent": ZERO, "beyond": ZERO}
        paid_in = deposit + (plan.opening_deposit + plan.transferred if month == 0 else ZERO)
        balance += paid_in
        year["paid_in"] += paid_in
        for item in due.get(month, []):
            covered = min(balance, item.amount)
            short = item.amount - covered
            balance -= covered
            year["spent"] += covered
            year["beyond"] += short
            if covered > ZERO:
                run.from_reserve.append((month, item.label, covered))
            if short > ZERO:
                run.beyond.append((month, item.label, short))
            items_out.append({"label": item.label, "year": item.year, "amount": _whole(item.amount),
                              "from_reserve": _whole(covered), "beyond": _whole(short)})
        if month == months - 1 or year_index(month + 1) != year_index(month):
            rows.append({"year": year_index(month) + 1, **{k: _whole(v) for k, v in year.items()},
                         "end": _whole(balance)})
    run.returned = balance
    run.table = {
        "years": len(rows),
        "opening_deposit": _whole(plan.opening_deposit),
        "transferred": _whole(plan.transferred),
        "rows": rows,
        "items": items_out,
        "after_sale": [{"label": i.label, "year": i.year, "amount": _whole(i.amount)} for i in after_sale],
        "returned": _whole(balance),
    }
    return run
