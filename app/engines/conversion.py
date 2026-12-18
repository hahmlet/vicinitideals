"""A loan that converts part-way through its life (FOLLOWUPS 285, outline area 10).

Bonds for a building still to be built stay outstanding while what stands
behind them changes: a bank's letter of credit while it is built and leased,
the permanent lender's backing from then on. That is one loan, with one date
on which its fees change and the permanent lender tests it.

Settings live on the loan, ``CapitalModule.source["conversion"]``:

    {
      "at": "operation_stabilized",  # the milestone it converts at, or
      "after_months": 30,            # that many months after the loan starts
      "dscr_min": 1.25,              # coverage floor for the test
                                     #   (default: this loan's own)
      "ltv_pct": 80,                 # optional: its loan-to-value limit ...
      "cap_rate_pct": 5.5,           # ... on NOI at this cap rate (default:
                                     #     the loan's or the deal's)
      "pay_down": true               # pay the loan down in cash that month
                                     #   to what the test allows
    }

``at`` (or ``after_months``, which wins) switches it on. No block is today's
behaviour: nothing here runs.

What a conversion does:

* It names a month. A yearly fee on the loan (``app/engines/loan_fees.py``)
  can be charged only before it or only from it, and a loan with a conversion
  owes its fees from its first day (the cash flow engine books the ones that
  fall in pre-funded months as a cost at closing).
* **The test** (``run_conversion_test``): what is still owed that month
  against the loan the permanent lender allows on the NOI of the twelve
  months after it. An output; it moves nothing.
* **The pay-down** (``pay_down``): when the test falls short and the date is
  before the sale, the shortfall is paid in cash that month and the loan
  runs on at the smaller balance. ``plan_pay_down`` builds that record and
  ``read_pay_down`` reads it back; the cash flow engine does the rest.

Nothing here is specific to one lender.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
#: Milestones a loan can convert at (keys of the engine's milestone map).
AT_KEYS = ("operation_lease_up", "operation_stabilized")
DEFAULT_AT = "operation_stabilized"
MAX_MONTHS = 600


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        out = Decimal(str(value))
    except Exception:
        return None
    return out if out.is_finite() else None


@dataclass(frozen=True)
class Conversion:
    at: str = DEFAULT_AT
    after_months: int | None = None
    dscr_min: Decimal | None = None
    ltv_pct: Decimal | None = None
    cap_rate_pct: Decimal | None = None
    pay_down: bool = False

    def as_dict(self) -> dict:
        """The settings as stored (only what is set)."""
        out: dict = {"after_months": self.after_months} if self.after_months is not None else {"at": self.at}
        for key in ("dscr_min", "ltv_pct", "cap_rate_pct"):
            value = getattr(self, key)
            if value is not None:
                out[key] = float(value)
        if self.pay_down:
            out["pay_down"] = True
        return out


def read_conversion(source: dict | None) -> Conversion | None:
    """Read and normalise ``source["conversion"]``. None = the loan does not
    convert: no block, or neither a milestone nor a number of months."""
    raw = (source or {}).get("conversion")
    if not isinstance(raw, dict):
        return None
    months = _dec(raw.get("after_months"))
    after = int(months) if months is not None and ONE <= months <= MAX_MONTHS else None
    at = str(raw.get("at") or "")
    if after is None and at not in AT_KEYS:
        return None

    def positive(key: str, ceiling: Decimal) -> Decimal | None:
        value = _dec(raw.get(key))
        return value if value is not None and ZERO < value <= ceiling else None

    return Conversion(
        at=at if at in AT_KEYS else DEFAULT_AT,
        after_months=after,
        dscr_min=positive("dscr_min", Decimal("10")),
        ltv_pct=positive("ltv_pct", Decimal("200")),
        cap_rate_pct=positive("cap_rate_pct", Decimal("50")),
        pay_down=raw.get("pay_down") is True,
    )


def conversion_loan_month(
    conversion: Conversion | None, milestone_month_map: dict, loan_start_abs: int,
) -> int | None:
    """The loan month the loan converts in (0 = its first month), or None:
    no conversion, or its milestone is not on this deal's timeline."""
    if conversion is None:
        return None
    if conversion.after_months is not None:
        return conversion.after_months
    at_abs = milestone_month_map.get(conversion.at)
    if at_abs is None and conversion.at == "operation_lease_up":
        # No lease-up on this timeline: the building is finished when it
        # starts operating.
        at_abs = milestone_month_map.get("operation_stabilized")
    if at_abs is None:
        return None
    return max(0, int(at_abs) - int(loan_start_abs))


def run_conversion_test(
    conversion: Conversion, *, loan_month: int, balance: Decimal, noi: Decimal,
    payment_annual: Decimal, dscr_default: Decimal = Decimal("1.25"),
    cap_rate_default: Decimal | None = None,
) -> dict:
    """The test's answer, as plain values for ``source.conversion_result``.

    ``balance`` = what is owed in the conversion month; ``noi`` = the twelve
    months after it; ``payment_annual`` = a year of the payment the lender
    counts on that balance (fees it counts included). Payments move in step
    with the balance, so coverage allows ``balance × NOI / floor / payment``.
    With a limit set, loan-to-value allows that share of ``NOI / cap rate``."""
    def dollars(v: Decimal) -> Decimal:
        return v.quantize(ONE)

    dscr = conversion.dscr_min or dscr_default
    balance, noi, payment_annual = dollars(balance), dollars(noi), dollars(payment_annual)
    earning = max(ZERO, noi)
    allowed_dscr = None
    coverage = None
    if payment_annual > ZERO and balance > ZERO:
        allowed_dscr = dollars(balance * earning / dscr / payment_annual)
        coverage = float((earning / payment_annual).quantize(Decimal("0.01")))
    cap = conversion.cap_rate_pct or cap_rate_default
    allowed_ltv = value = None
    if conversion.ltv_pct is not None and cap is not None and cap > ZERO:
        value = dollars(earning / (cap / HUNDRED))
        allowed_ltv = dollars(value * conversion.ltv_pct / HUNDRED)
    limits = [v for v in (allowed_dscr, allowed_ltv) if v is not None]
    allowed = min(limits) if limits else balance
    shortfall = max(ZERO, balance - allowed)

    def whole(v: Decimal | None) -> str | None:
        return None if v is None else str(v)

    return {
        "loan_month": int(loan_month), "balance": whole(balance), "noi": whole(noi),
        "payment_annual": whole(payment_annual), "coverage": coverage,
        "dscr_min": float(dscr),
        "allowed_dscr": whole(allowed_dscr), "allowed_ltv": whole(allowed_ltv),
        "value": whole(value),
        "ltv_pct": float(conversion.ltv_pct) if allowed_ltv is not None else None,
        "cap_rate_pct": float(cap) if allowed_ltv is not None else None,
        "allowed": whole(allowed), "shortfall": whole(shortfall),
        "passes": shortfall == ZERO,
        "binding": "ltv" if allowed_ltv is not None and (allowed_dscr is None or allowed_ltv < allowed_dscr) else "dscr",
    }


@dataclass(frozen=True)
class PayDown:
    """A loan paid down in cash in its conversion month."""
    loan_month: int
    pay_down_to: Decimal


def plan_pay_down(conversion: Conversion, result: dict) -> str | None:
    """The cash paid down at conversion (whole dollars, as text), or None:
    not asked for, or the test passes."""
    if not conversion.pay_down:
        return None
    shortfall = _dec(result.get("shortfall")) or ZERO
    return str(shortfall.quantize(ONE)) if shortfall >= ONE else None


def read_pay_down(source: dict | None) -> PayDown | None:
    """The pay-down the last compute planned
    (``source["conversion_result"]["paid_down"]``), or None."""
    result = (source or {}).get("conversion_result")
    if not isinstance(result, dict):
        return None
    paid = _dec(result.get("paid_down"))
    allowed = _dec(result.get("allowed"))
    month = _dec(result.get("loan_month"))
    if paid is None or paid < ONE or allowed is None or month is None or month < ZERO:
        return None
    return PayDown(loan_month=int(month), pay_down_to=max(ZERO, allowed))
