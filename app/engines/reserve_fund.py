"""A reserve fund held for one loan (FOLLOWUPS 290 step 2, Steph 2026-12-17).

A bond issue often carries its own debt service reserve fund: money raised
with the bonds at closing, held by the trustee for that one loan, and
released when the loan is paid off (at the sale or a refinance). Steph:
buildings are bought with no reserves, so a reserve is "built out of debt
proceeds"; the bonds' reserve fund is borrowed money, "usually released
when the bonds are redeemed".

Settings live on the loan, ``CapitalModule.source["reserve_fund"]``:

    {"months": 6}        # this many months of the loan's own payments
    {"amount": 428625}   # or a set dollar amount (wins when both are given)

No block = no fund, and nothing else changes. The engine then

* writes a cost line "<loan> — Reserve Fund" at the loan's start, so the
  sources are sized to raise it and it is paid in at closing; and
* books the same amount coming back in the month the loan is paid off.

"Months of payments" is measured on the loan's largest year of scheduled
payments; for a loan paid from leftover cash, which has no scheduled
payment, on its interest at the stated rate. The fund earns nothing here
and never covers an operating shortfall (it is restricted cash).

Pure: settings and arithmetic only. The cash flow engine does the writing.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

ZERO = Decimal("0")
LABEL_SUFFIX = " — Reserve Fund"
RELEASE_SUFFIX = " — Reserve Fund released"
MAX_MONTHS = Decimal("60")


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


@dataclass(frozen=True)
class ReserveFund:
    months: Decimal | None = None
    amount: Decimal | None = None

    def as_dict(self) -> dict:
        """The set keys only, as plain numbers (what the loan stores)."""
        return {k: float(v) for k in ("months", "amount") if (v := getattr(self, k)) is not None}

    def size(self, *, yearly_payment: Decimal) -> Decimal:
        """Dollars to hold: the set amount, else months of the yearly payment."""
        if self.amount is not None:
            return self.amount
        if self.months is None or yearly_payment <= ZERO:
            return ZERO
        return yearly_payment * self.months / Decimal("12")


def read_reserve_fund(source: dict | None) -> ReserveFund | None:
    """Read ``source["reserve_fund"]``; None when nothing usable is set."""
    raw = (source or {}).get("reserve_fund")
    if not isinstance(raw, dict):
        return None
    months, amount = _dec(raw.get("months")), _dec(raw.get("amount"))
    fund = ReserveFund(
        months=months if months is not None and ZERO < months <= MAX_MONTHS else None,
        amount=amount if amount is not None and amount > ZERO else None,
    )
    return fund if fund.as_dict() else None
