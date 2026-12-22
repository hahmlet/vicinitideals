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

A tax escrow held with a loan (FOLLOWUPS 285, Steph 2026-12-19) sits in
the same family: ``CapitalModule.source["tax_escrow"]``, read by
``read_tax_escrow`` below.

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


TAX_ESCROW_SUFFIX = " — Tax Escrow"
TAX_ESCROW_RELEASE_SUFFIX = " — Tax Escrow handed back"
MAX_TAX_RATE_PCT = Decimal("10")
MAX_RELEASE_MONTH = 600


@dataclass(frozen=True)
class TaxEscrow:
    """Property tax set aside at closing until the property's tax exemption
    is granted (FOLLOWUPS 285; Steph 2026-12-19). In all four Freddie
    precedents the nonprofit exemption was still pending at closing and the
    bonds raised a Tax Escrow covering a few months of full taxes; what it
    holds comes back to the borrower once the exemption is granted (it is
    expected to reach back to the closing date).

    Settings live on the loan whose proceeds raise it,
    ``CapitalModule.source["tax_escrow"]``::

        {"months": 6, "tax_rate_pct": 1.0, "released_month": 12, "no_tax": true}
        {"amount": 49517}          # a set dollar amount (wins when given)

    * ``months``: months of the yearly property tax the property would pay
      without the exemption. That yearly tax is the lender's own figure when
      the loan's lender settings carry one (``underwriting.
      property_tax_annual``), else the property's own property tax lines
      (what the OM says it pays today), else ``tax_rate_pct`` percent of the
      purchase price.
    * ``released_month``: months after the loan starts when the exemption is
      granted and the escrow comes back. Blank: when the loan is paid off
      (sale or refinance), which is also the latest it can come back.
    * ``no_tax``: the exemption reaches back to closing, so the property
      pays no property tax (Steph's ruling: these deals carry it at $0). Its
      property tax lines stay on the deal, as what it would pay, but are
      left out of the cash flow and every NOI the loans are sized on. Off
      (the default): the tax stays as the deal carries it.
    * ``exempt_share_pct`` (with ``no_tax``; Steph 12-20): the exemption covers
      only this percent of the tax, the share of homes rented to qualifying
      households (Crenshaw OS p.32: pro rata to tenants at or below 80% of
      area median income; 71.2% at closing). The rest is charged. Blank or
      100: the whole tax is exempt (today's behaviour).

    No block = no escrow. The escrow pays nothing out and comes back whole.
    """
    months: Decimal | None = None
    tax_rate_pct: Decimal | None = None
    amount: Decimal | None = None
    released_month: int | None = None
    no_tax: bool = False
    exempt_share_pct: Decimal | None = None

    @property
    def exempt_share(self) -> Decimal:
        """The fraction of the property tax the exemption covers (1 = all)."""
        if not self.no_tax:
            return ZERO
        return self.exempt_share_pct / Decimal("100") if self.exempt_share_pct is not None else Decimal("1")

    def as_dict(self) -> dict:
        """The set keys only, as plain numbers (what the loan stores)."""
        out: dict = {k: float(v) for k in ("months", "tax_rate_pct", "amount")
                     if (v := getattr(self, k)) is not None}
        if (out or self.no_tax) and self.released_month is not None:
            out["released_month"] = self.released_month
        if self.no_tax:
            out["no_tax"] = True
            if self.exempt_share_pct is not None:
                out["exempt_share_pct"] = float(self.exempt_share_pct)
        return out

    @property
    def sized(self) -> bool:
        """True when it can hold something: a set amount, or months."""
        return self.amount is not None or self.months is not None

    def size(self, *, yearly_tax: Decimal) -> Decimal:
        """Dollars to hold: the set amount, else months of the yearly tax."""
        if self.amount is not None:
            return self.amount
        if self.months is None or yearly_tax <= ZERO:
            return ZERO
        return yearly_tax * self.months / Decimal("12")


def read_tax_escrow(source: dict | None) -> TaxEscrow | None:
    """Read ``source["tax_escrow"]``; None when nothing usable is set."""
    raw = (source or {}).get("tax_escrow")
    if not isinstance(raw, dict):
        return None
    months, rate, amount = _dec(raw.get("months")), _dec(raw.get("tax_rate_pct")), _dec(raw.get("amount"))
    released = _dec(raw.get("released_month"))
    share = _dec(raw.get("exempt_share_pct"))
    escrow = TaxEscrow(
        months=months if months is not None and ZERO < months <= MAX_MONTHS else None,
        tax_rate_pct=rate if rate is not None and ZERO < rate <= MAX_TAX_RATE_PCT else None,
        amount=amount if amount is not None and amount > ZERO else None,
        released_month=(int(released) if released is not None and released == released.to_integral_value()
                        and 0 < released <= MAX_RELEASE_MONTH else None),
        no_tax=raw.get("no_tax") in (True, 1, "1", "true", "on", "yes"),
        exempt_share_pct=share if share is not None and ZERO <= share < Decimal("100") else None,
    )
    return escrow if escrow.sized or escrow.no_tax else None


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
