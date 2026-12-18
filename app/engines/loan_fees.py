"""Annual fees charged on a loan's balance (FOLLOWUPS 285 slice 1).

Any debt Source can carry ongoing fees that are a percent of the loan itself,
not of the property: a credit enhancement (guaranty) fee, a servicing fee, a
trustee or issuer annual fee, a letter-of-credit fee. They live on
``CapitalModule.source["annual_fees"]``:

    [
      {"label": "Credit enhancement fee", "rate_pct": 0.45,
       "basis": "outstanding",            # or "original" (the face amount)
       "counts_in_coverage": true},       # default true
      ...
    ]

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

Nothing here is specific to one lender: the rates are whatever the loan's
settings say.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.engines.loan_schedule import LoanSchedule

ZERO = Decimal("0")
TWELVE_HUNDRED = Decimal("1200")
BASES = ("outstanding", "original")
#: Guard rails on user-entered fees.
MAX_FEES = 12
MAX_RATE_PCT = Decimal("25")
PAYING_CARRY = ("io_only", "pi")


@dataclass(frozen=True)
class LoanFee:
    label: str
    rate_pct: Decimal
    basis: str = "outstanding"
    counts_in_coverage: bool = True

    @property
    def monthly_rate(self) -> Decimal:
        """Fee per $1 of basis per month."""
        return self.rate_pct / TWELVE_HUNDRED


def _dec(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception:
        return ZERO


def fees_from_source(source: dict | None) -> tuple[LoanFee, ...]:
    """Read and normalise ``source["annual_fees"]``. Missing / invalid → ()."""
    raw = (source or {}).get("annual_fees")
    if not isinstance(raw, list):
        return ()
    out: list[LoanFee] = []
    for item in raw[:MAX_FEES]:
        if not isinstance(item, dict):
            continue
        rate = _dec(item.get("rate_pct"))
        if not rate.is_finite() or rate <= ZERO:
            continue
        basis = str(item.get("basis") or "outstanding")
        out.append(LoanFee(
            label=(str(item.get("label") or "").strip() or "Annual fee")[:80],
            rate_pct=min(rate, MAX_RATE_PCT),
            basis=basis if basis in BASES else "outstanding",
            counts_in_coverage=item.get("counts_in_coverage") is not False,
        ))
    return tuple(out)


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
) -> dict[int, list[tuple[LoanFee, Decimal]]]:
    """Each fee's charge per loan month, on the loan's own balance path.

    ``carry_type_for_month(m)`` is the loan's carry type in loan month ``m``;
    only paying months are charged. Amounts are unrounded.
    """
    out: dict[int, list[tuple[LoanFee, Decimal]]] = {}
    if not fees or principal <= ZERO:
        return out
    balance = principal
    for row in schedule.rows:
        if str(carry_type_for_month(row.loan_month)) in PAYING_CARRY and balance > ZERO:
            charges = [
                (f, (principal if f.basis == "original" else balance) * f.monthly_rate)
                for f in fees
            ]
            out[row.loan_month] = [(f, amt) for f, amt in charges if amt > ZERO]
        balance = row.balance_end
    return out
