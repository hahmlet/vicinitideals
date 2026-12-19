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
    {"months": 12, "pays_interest": true}   # the fund pays the loan's interest

No block = no fund, and nothing else changes. The engine then

* writes a cost line "<loan> — Reserve Fund" at the loan's start, so the
  sources are sized to raise it and it is paid in at closing; and
* books the same amount coming back in the month the loan is paid off.

"Months of payments" is measured on the loan's largest year of scheduled
payments; for a loan paid from leftover cash, which has no scheduled
payment, on its interest at the stated rate. The fund earns nothing here
and never covers an operating shortfall (it is restricted cash).

``pays_interest`` (a loan paid from leftover cash only; off by default):
the fund is capitalized interest. It pays the loan's interest as it falls
due, from the loan's first month until the fund is used up, ahead of any
leftover cash; nothing comes back at payoff, and whatever is still in the
fund then counts against what the loan is owed. The waterfall and the
equity series apply it (``fund_paying_interest``); the cash flow engine
books no release for such a fund.

Pure: settings and arithmetic only. The cash flow engine does the writing.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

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
    pays_interest: bool = False

    def as_dict(self) -> dict:
        """The set keys only, as plain numbers (what the loan stores)."""
        out: dict = {k: float(v) for k in ("months", "amount") if (v := getattr(self, k)) is not None}
        if out and self.pays_interest:
            out["pays_interest"] = True
        return out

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
        pays_interest=raw.get("pays_interest") in (True, 1, "1", "true", "on"),
    )
    return fund if fund.as_dict() else None


def fund_paying_interest(source: dict | None, par: Decimal) -> Decimal:
    """Dollars of this loan's fund that pay its own interest, measured on
    ``par`` (the loan's amount, or one property's share of it): zero unless
    the fund is set to pay interest. Whole dollars, as the cost line is.
    The caller checks that the loan is paid from leftover cash."""
    src = source or {}
    fund = read_reserve_fund(src)
    if fund is None or not fund.pays_interest or par <= ZERO:
        return ZERO
    if fund.amount is not None:
        full = _dec(src.get("amount"))
        held = fund.amount * (par / full if full is not None and full > ZERO else Decimal("1"))
    else:
        rate = (_dec(src.get("interest_rate_pct")) or ZERO) / Decimal("100")
        held = fund.size(yearly_payment=par * rate)
    return max(ZERO, held).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
