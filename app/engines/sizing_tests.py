"""How a lender tests the size of a loan (FOLLOWUPS 285 slice 3).

The engine already sizes a loan to the lesser of the funding gap, a coverage
test and a loan-to-value test. By default the coverage test uses the payment
the loan really makes, and the value is the lender's NOI at a cap rate. A
lender may test differently, and those choices live on the loan,
``CapitalModule.source["sizing_tests"]``:

    {
      "payment": "amortizing",        # test a level paying-down payment even
                                      # while the loan pays interest only
      "amort_years": 35,              # paydown term for that test payment
                                      # (blank = the loan's own)
      "rate_addon_pct": 0.25,         # added to the rate for the test only
      "appraised_value": 41500000,    # a typed value, replaces NOI / cap rate
      "value_cap": "purchase_price",  # value no higher than what was paid:
                                      # "purchase_price" or "all_costs"
      "value_cap_addon_pct": 4        # with "purchase_price": plus this % of
                                      # the price for closing costs and fees
    }

Every key is optional; no block (or nothing set) is today's behaviour.

With ``payment: "amortizing"`` the test rate is the loan's rate, plus the
yearly fees the lender counts in coverage, plus the add-on, and the test
payment is the level payment at that rate over the paydown term. That is the
"sizing rate" method agency lenders use: the fees are inside the rate, not on
top of the payment. The loan still PAYS on its own terms; only the test moves.

Nothing here is specific to one lender.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")

AS_PAID = "as_paid"
AMORTIZING = "amortizing"
VALUE_CAPS = ("purchase_price", "all_costs")


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except Exception:
        return None
    return d if d.is_finite() else None


@dataclass(frozen=True)
class SizingTests:
    payment: str = AS_PAID
    amort_years: int | None = None
    rate_addon_pct: Decimal | None = None
    appraised_value: Decimal | None = None
    value_cap: str = ""
    value_cap_addon_pct: Decimal | None = None

    @property
    def amortizing(self) -> bool:
        return self.payment == AMORTIZING

    @property
    def sets_value(self) -> bool:
        """True when the loan-to-value test uses something other than the
        lender's NOI at a cap rate."""
        return self.appraised_value is not None or bool(self.value_cap)

    def as_dict(self) -> dict:
        """The set keys only, as plain values (what the loan stores)."""
        out: dict = {}
        if self.amortizing:
            out["payment"] = AMORTIZING
            if self.amort_years:
                out["amort_years"] = self.amort_years
            if self.rate_addon_pct is not None:
                out["rate_addon_pct"] = float(self.rate_addon_pct)
        if self.appraised_value is not None:
            out["appraised_value"] = float(self.appraised_value)
        if self.value_cap:
            out["value_cap"] = self.value_cap
            if self.value_cap_addon_pct is not None:
                out["value_cap_addon_pct"] = float(self.value_cap_addon_pct)
        return out


def read_sizing_tests(source: dict | None) -> SizingTests | None:
    """Read ``source["sizing_tests"]``; None when nothing usable is set.

    The paydown term and the rate add-on belong to the amortizing test
    payment and are dropped without it; the cost add-on belongs to the
    purchase-price cap."""
    raw = (source or {}).get("sizing_tests")
    if not isinstance(raw, dict):
        return None
    amortizing = str(raw.get("payment") or "") == AMORTIZING
    years = _dec(raw.get("amort_years"))
    addon = _dec(raw.get("rate_addon_pct"))
    value = _dec(raw.get("appraised_value"))
    cap = str(raw.get("value_cap") or "")
    cap = cap if cap in VALUE_CAPS else ""
    cost_addon = _dec(raw.get("value_cap_addon_pct"))
    tests = SizingTests(
        payment=AMORTIZING if amortizing else AS_PAID,
        amort_years=(
            int(years) if amortizing and years is not None and ONE <= years <= Decimal("60")
            else None
        ),
        rate_addon_pct=(
            addon if amortizing and addon is not None and ZERO < addon <= Decimal("10") else None
        ),
        appraised_value=value if value is not None and value > ZERO else None,
        value_cap=cap,
        value_cap_addon_pct=(
            cost_addon if cap == "purchase_price" and cost_addon is not None
            and ZERO < cost_addon <= Decimal("25") else None
        ),
    )
    return None if tests == SizingTests() else tests


def sizing_rate_pct(tests: SizingTests, rate_pct: object, counted_fee_rate_pct: object) -> Decimal:
    """The yearly rate the amortizing test payment is worked at: the loan's
    rate, plus the yearly fees the lender counts, plus the add-on."""
    return (
        (_dec(rate_pct) or ZERO)
        + (_dec(counted_fee_rate_pct) or ZERO)
        + (tests.rate_addon_pct or ZERO)
    )


def level_payment_factor(rate_pct: Decimal, amort_years: int) -> Decimal:
    """Monthly level payment per $1 borrowed at ``rate_pct`` a year over
    ``amort_years`` (rate 0 = straight-line)."""
    n = max(1, int(amort_years) * 12)
    monthly = rate_pct / HUNDRED / Decimal("12")
    if monthly <= ZERO:
        return ONE / Decimal(n)
    growth = (ONE + monthly) ** n
    return monthly * growth / (growth - ONE)


def property_value(
    tests: SizingTests, *, cap_rate_value: Decimal | None, purchase_price: Decimal,
    all_costs: Decimal,
) -> tuple[Decimal | None, str]:
    """``(value, basis)`` for the loan-to-value test.

    The value is the typed appraisal when there is one, otherwise the cap-rate
    value; with a value cap it is the lesser of that and the cost named (the
    purchase price plus ``value_cap_addon_pct`` of it, or all costs). The
    basis says which figure won: "appraised", "cap_rate", "purchase_price" or
    "all_costs". ``(None, "")`` when there is nothing to value the property on.
    """
    if tests.appraised_value is not None:
        value, basis = tests.appraised_value, "appraised"
    elif cap_rate_value is not None and cap_rate_value > ZERO:
        value, basis = cap_rate_value, "cap_rate"
    else:
        value, basis = None, ""
    if tests.value_cap:
        if tests.value_cap == "purchase_price":
            cost = purchase_price * (ONE + (tests.value_cap_addon_pct or ZERO) / HUNDRED)
        else:
            cost = all_costs
        if cost > ZERO and (value is None or cost < value):
            value, basis = cost, tests.value_cap
    return value, basis
