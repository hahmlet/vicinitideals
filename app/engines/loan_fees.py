"""Annual fees charged on a loan's balance (FOLLOWUPS 285 slice 1).

Any debt Source can carry ongoing fees that are a percent of the loan itself,
not of the property: a credit enhancement (guaranty) fee, a servicing fee, a
trustee or issuer annual fee, a letter-of-credit fee. They live on
``CapitalModule.source["annual_fees"]``:

    [
      {"label": "Credit enhancement fee", "rate_pct": 0.45,
       "basis": "outstanding",            # or "original" (the face amount),
                                          #    or "all_bonds" (below)
       "counts_in_coverage": true,        # default true
       "applies": "always",               # or "until_conversion" /
                                          #    "from_conversion" (below)
       "min_annual": 500, "max_annual": 10000},   # optional $ a year
      ...
    ]

``min_annual`` / ``max_annual`` (FOLLOWUPS 309) bound the fee in dollars a
year, a twelfth a month (an issuer fee of 1.5 bp, at least $500, at most
$10,000). The loan's sizing keeps the plain rate.

**A fee on all the bonds** (FOLLOWUPS 316): ``basis`` ``all_bonds`` charges
the fee on the original amount of every loan in the deal still outstanding
that month and not marked taxable (``source.tax_status``), not this loan's
alone: an issuer fee of 5 bp of the par of all series, at least $5,000, where
the taxable conventional loan is Freddie's, not the issuer's (4252 Crenshaw
OS p.179: $18,012.50 = 5 bp of $36,025,000). It is entered on one loan and
paid with that loan's payments; the floor and cap bound the total. Sizing and the coverage outputs read it as a fee on this loan's own
original amount.

No list (or an empty one) is today's behaviour: nothing is charged and the
cash-flow engine never calls into this module's math.

Conventions (the loan schedule's, ``app/engines/loan_schedule.py``):

* A fee accrues monthly at ``rate / 12``: on the balance outstanding at the
  start of the month (``outstanding``) or on the original principal
  (``original``).
* It is charged in the months the loan makes payments (interest-only or
  amortizing). Months whose interest is pre-funded (interest reserve,
  capitalized interest) carry no fee here.
* ``counts_in_coverage`` says whether the lender counts the fee as debt
  service when it tests coverage and sizes the loan. Either way the fee is
  cash the property pays.

**A fee with its own start or end** (FOLLOWUPS 285 area 10). On a loan that
converts (``source["conversion"]``, app/engines/conversion.py) a fee can be
charged only until that month (a letter-of-credit fee, a standby fee) or
only from it (the permanent lender's fee): ``applies``. Such a loan also owes
its fees from its first day: the ones that fall in months whose interest is
pre-funded are added up by ``prefunded_fees`` and the cash flow engine books
them as a cost at closing, beside the interest. On a loan with no conversion
``applies`` means nothing and every fee is charged as before.

Nothing here is specific to one lender: the rates are whatever the loan's
settings say.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from app.engines.loan_schedule import LoanSchedule
from app.engines.variable_rate import ESCROW_FEE_LABEL, read_variable_rate

ZERO = Decimal("0")
TWELVE_HUNDRED = Decimal("1200")
BASES = ("outstanding", "original", "all_bonds")
APPLIES = ("always", "until_conversion", "from_conversion")
#: Guard rails on user-entered fees.
MAX_FEES = 12
MAX_RATE_PCT = Decimal("25")
PAYING_CARRY = ("io_only", "pi")
#: Months whose interest is paid from money set aside at closing.
PREFUNDED_CARRY = ("interest_reserve", "capitalized_interest")


@dataclass(frozen=True)
class LoanFee:
    """A yearly fee on a loan. ``rate_pct`` 0 with ``min_annual`` set is a
    flat dollar fee: the same amount every year, whatever the balance."""

    label: str
    rate_pct: Decimal
    basis: str = "outstanding"
    counts_in_coverage: bool = True
    applies: str = "always"
    min_annual: Decimal | None = None
    max_annual: Decimal | None = None

    def bounded(self, monthly: Decimal) -> Decimal:
        """A month's charge within the fee's yearly dollar floor and cap."""
        if self.max_annual is not None:
            monthly = min(monthly, self.max_annual / 12)
        if self.min_annual is not None:
            monthly = max(monthly, self.min_annual / 12)
        return monthly

    @property
    def monthly_rate(self) -> Decimal:
        """Fee per $1 of basis per month."""
        return self.rate_pct / TWELVE_HUNDRED

    def charged_in(self, loan_month: int, conversion_month: int | None) -> bool:
        """Is the fee charged in this loan month? Always, on a loan that
        does not convert."""
        if conversion_month is None or self.applies == "always":
            return True
        if self.applies == "until_conversion":
            return loan_month < conversion_month
        return loan_month >= conversion_month


def _dec(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception:
        return ZERO


def _cap_escrow_fee(source: dict | None) -> LoanFee | None:
    """The money a variable-rate loan sets aside each month for its next rate
    cap (``source["variable_rate"]``, app/engines/variable_rate.py), as a
    yearly fee on the loan's original amount the lender does not count in
    coverage. None unless the block sets the cap's cost, term and escrow."""
    terms = read_variable_rate(source)
    if terms is None or terms.escrow_fee_rate_pct <= ZERO:
        return None
    return LoanFee(label=ESCROW_FEE_LABEL, rate_pct=min(terms.escrow_fee_rate_pct, MAX_RATE_PCT),
                   basis="original", counts_in_coverage=False)


def fees_from_source(source: dict | None) -> tuple[LoanFee, ...]:
    """Read and normalise ``source["annual_fees"]``, with the rate cap
    escrow of a variable-rate loan last. Missing / invalid → ()."""
    raw = (source or {}).get("annual_fees")
    out: list[LoanFee] = []
    for item in (raw if isinstance(raw, list) else [])[:MAX_FEES]:
        if not isinstance(item, dict):
            continue
        rate = _dec(item.get("rate_pct"))
        if not rate.is_finite() or rate < ZERO:
            continue
        basis = str(item.get("basis") or "outstanding")
        applies = str(item.get("applies") or "always")
        bounds = {}
        for key in ("min_annual", "max_annual"):
            value = _dec(item.get(key)) if item.get(key) not in (None, "") else ZERO
            if value.is_finite() and value > ZERO:
                bounds[key] = value
        if "min_annual" in bounds and "max_annual" in bounds and bounds["min_annual"] > bounds["max_annual"]:
            bounds.pop("min_annual")
        if rate == ZERO:
            # A flat yearly fee (a trustee's $4,500, FOLLOWUPS 316): no
            # percent, only its "at least" amount. Without one, no fee.
            if "min_annual" not in bounds:
                continue
            bounds.pop("max_annual", None)
        out.append(LoanFee(
            label=(str(item.get("label") or "").strip() or "Annual fee")[:80],
            rate_pct=min(rate, MAX_RATE_PCT),
            basis=basis if basis in BASES else "outstanding",
            counts_in_coverage=item.get("counts_in_coverage") is not False,
            applies=applies if applies in APPLIES else "always",
            **bounds,
        ))
    escrow = _cap_escrow_fee(source)
    if escrow is not None:
        out.append(escrow)
    return tuple(out)


def percent_only(fees: tuple[LoanFee, ...]) -> tuple[LoanFee, ...]:
    """The fees without their yearly dollar floor and cap, for anything laid
    out per dollar of loan (sizing): a dollar bound has no meaning on a
    stand-in principal. A flat fee (rate 0) then counts as nothing."""
    return tuple(
        replace(f, min_annual=None, max_annual=None)
        if f.min_annual is not None or f.max_annual is not None else f
        for f in fees
    )


def permanent(fees: tuple[LoanFee, ...]) -> tuple[LoanFee, ...]:
    """The fees a converting loan still carries once it has converted: what
    its permanent lender sizes and tests it on."""
    return tuple(f for f in fees if f.applies != "until_conversion")


def monthly_rate_per_dollar(fees: tuple[LoanFee, ...], *, counted_only: bool) -> Decimal:
    """Monthly fee per $1 of the full (original) balance: what the loan costs
    in fees in a month before any principal is repaid. The sizer's add-on to
    its monthly payment factor."""
    return sum(
        (f.monthly_rate for f in fees if f.counts_in_coverage or not counted_only), ZERO,
    )


def fees_by_loan_month(
    schedule: LoanSchedule,
    carry_type_for_month,
    principal: Decimal,
    fees: tuple[LoanFee, ...],
    *,
    conversion_month: int | None = None,
    carry_types: tuple[str, ...] = PAYING_CARRY,
    all_loans_face=None,
) -> dict[int, list[tuple[LoanFee, Decimal]]]:
    """Each fee's charge per loan month, on the loan's own balance path.

    ``carry_type_for_month(m)`` is the loan's carry type in loan month ``m``;
    only months of ``carry_types`` are charged (the paying months, unless the
    caller asks for others). ``conversion_month`` is the loan month a
    converting loan converts in: a fee with its own start or end follows it.
    ``all_loans_face(m)`` is the original amount of all the deal's bonds
    outstanding in loan month ``m``, for an ``all_bonds`` fee; without it
    such a fee reads this loan's own original amount. Amounts are unrounded.
    """
    out: dict[int, list[tuple[LoanFee, Decimal]]] = {}
    if not fees or principal <= ZERO:
        return out
    balance = principal
    for row in schedule.rows:
        # A lump sum paid down this month comes off before the month's fee,
        # as it does before the month's interest.
        balance = max(ZERO, balance - row.paid_down)
        if str(carry_type_for_month(row.loan_month)) in carry_types and balance > ZERO:
            charges = [
                (f, f.bounded(_basis_amount(f, row.loan_month, principal, balance, all_loans_face)
                              * f.monthly_rate))
                for f in fees if f.charged_in(row.loan_month, conversion_month)
            ]
            charges = [(f, amt) for f, amt in charges if amt > ZERO]
            if charges:
                out[row.loan_month] = charges
        balance = row.balance_end
    return out


def _basis_amount(fee: LoanFee, loan_month: int, principal: Decimal, balance: Decimal,
                  all_loans_face) -> Decimal:
    """What a fee is a percent of in one loan month."""
    if fee.basis == "outstanding":
        return balance
    if fee.basis == "all_bonds" and all_loans_face is not None:
        return all_loans_face(loan_month)
    return principal


def prefunded_fees(
    schedule: LoanSchedule,
    carry_type_for_month,
    principal: Decimal,
    fees: tuple[LoanFee, ...],
    conversion_month: int | None,
) -> Decimal:
    """The fees a converting loan owes in the months whose interest is
    pre-funded (interest reserve, capitalized interest), added up: a cost at
    closing, like the interest itself. Zero for a loan that does not convert
    (its fees start with its payments, as they always have). Unrounded."""
    if conversion_month is None:
        return ZERO
    charges = fees_by_loan_month(
        schedule, carry_type_for_month, principal, fees,
        conversion_month=conversion_month, carry_types=PREFUNDED_CARRY,
    )
    return sum((amt for items in charges.values() for _f, amt in items), ZERO)
