"""Can a loan be refinanced when its lender's commitment ends? (FOLLOWUPS 285)

Agency bond deals pair long bonds with a shorter lender commitment: at the
end of it (year 10 in the precedents) the bonds are tendered and the balance
must be refinanced. This is the check a careful sponsor runs on that date,
as an output only. It moves no cash and no loan size.

Settings live on the loan, ``CapitalModule.source["refi_test"]``:

    {
      "at_year": 10,             # loan year the commitment ends
      "rate_pct": 7.0,           # the (stressed) rate a new loan would carry
      "amort_years": 30,         # its paydown term (default 30)
      "dscr_min": 1.25,          # its coverage floor (default: this loan's)
      "ltv_pct": 75,             # optional: its loan-to-value limit ...
      "cap_rate_pct": 6.0,       # ... on NOI at this cap rate (default: the
                                 #     loan's or the deal's exit cap rate)
      "added_tax_annual": 185000,# property tax to add to costs for the test,
                                 # today's dollars (e.g. full tax if an
                                 # exemption could end)
      "replace": true,           # also replace the loan in the cash flow on
                                 #     that date (below); default false
      "cost_pct": 1.0            # what the new loan costs to arrange, percent
                                 #     of its amount (only with "replace")
    }

``at_year`` and ``rate_pct`` switch the test on; everything else is optional.
No block = no test, and nothing else changes either way.

**The loan replaced in the cash flow.** With ``replace`` set, and when the
date falls before the sale, the test's answer also carries ``replaced``: the
loan the test describes takes the old one's place from that month on. The new
loan is the balance owed, or the most the test allows when that is less (the
rest is paid down in cash that month). It pays level monthly payments at the
test's rate and term, the old loan's yearly fees end, and the sale repays
what the new loan still owes. ``plan_replacement`` builds that record and
``read_replacement`` reads it back; the cash flow engine does the rest.

Nothing here is specific to one lender.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.engines.sizing_tests import level_payment_factor

ZERO = Decimal("0")
HUNDRED = Decimal("100")
TWELVE = Decimal("12")
_CENT = Decimal("0.01")
#: Guard rail on the typed cost of arranging the new loan.
MAX_COST_PCT = Decimal("20")


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except Exception:
        return None
    return d if d.is_finite() else None


@dataclass(frozen=True)
class RefiTest:
    at_year: int
    rate_pct: Decimal
    amort_years: int = 30
    dscr_min: Decimal | None = None
    ltv_pct: Decimal | None = None
    cap_rate_pct: Decimal | None = None
    added_tax_annual: Decimal | None = None
    replace: bool = False
    cost_pct: Decimal | None = None

    def as_dict(self) -> dict:
        """The set keys only, as plain numbers (what the loan stores)."""
        out: dict = {"at_year": self.at_year, "rate_pct": float(self.rate_pct)}
        if self.amort_years != 30:
            out["amort_years"] = self.amort_years
        for key in ("dscr_min", "ltv_pct", "cap_rate_pct", "added_tax_annual"):
            value = getattr(self, key)
            if value is not None:
                out[key] = float(value)
        if self.replace:
            out["replace"] = True
            if self.cost_pct is not None:
                out["cost_pct"] = float(self.cost_pct)
        return out


def read_refi_test(source: dict | None) -> RefiTest | None:
    """Read ``source["refi_test"]``; None unless a year and a rate are set."""
    raw = (source or {}).get("refi_test")
    if not isinstance(raw, dict):
        return None
    year = _dec(raw.get("at_year"))
    rate = _dec(raw.get("rate_pct"))
    if year is None or not (1 <= year <= 60) or rate is None or not (ZERO < rate <= Decimal("25")):
        return None

    def within(key: str, low: Decimal, high: Decimal) -> Decimal | None:
        v = _dec(raw.get(key))
        return v if v is not None and low < v <= high else None

    amort = _dec(raw.get("amort_years"))
    tax = _dec(raw.get("added_tax_annual"))
    replace = raw.get("replace") is True or str(raw.get("replace") or "").lower() in ("1", "true", "on", "yes")
    return RefiTest(
        at_year=int(year), rate_pct=rate,
        amort_years=int(amort) if amort is not None and 1 <= amort <= 60 else 30,
        dscr_min=within("dscr_min", ZERO, Decimal("10")),
        ltv_pct=within("ltv_pct", ZERO, HUNDRED),
        cap_rate_pct=within("cap_rate_pct", ZERO, Decimal("50")),
        added_tax_annual=tax if tax is not None and tax > ZERO else None,
        replace=replace,
        cost_pct=within("cost_pct", ZERO, MAX_COST_PCT) if replace else None,
    )


@dataclass(frozen=True)
class Replacement:
    """The new loan that takes a loan's place when its lender's commitment
    ends. ``loan_month`` is the old loan's month the new one starts in
    (0-based, so 120 after ten years). ``pay_down_to`` is set only when the
    new loan is smaller than the balance: the balance is paid down to it in
    cash that month."""

    loan_month: int
    new_loan: Decimal
    rate_pct: Decimal
    amort_years: int
    pay_down_to: Decimal | None = None
    cost: Decimal = ZERO


def plan_replacement(test: RefiTest, result: dict) -> dict | None:
    """The ``replaced`` record for a test's answer, or None when the loan is
    not replaced (not asked for, or nothing is owed on that date). Whole
    dollars, as the answer itself."""
    if not test.replace:
        return None
    balance = _dec(result.get("balance"))
    allowed = _dec(result.get("allowed"))
    if balance is None or allowed is None or balance <= ZERO:
        return None
    new_loan = min(balance, max(ZERO, allowed))
    cost = (new_loan * (test.cost_pct or ZERO) / HUNDRED).quantize(Decimal("1"))
    return {
        "loan_month": test.at_year * 12,
        "new_loan": str(new_loan),
        "paid_down": str(balance - new_loan),
        "cost": str(cost),
        "rate_pct": float(test.rate_pct),
        "amort_years": test.amort_years,
    }


def read_replacement(source: dict | None) -> Replacement | None:
    """Read ``source["refi_test_result"]["replaced"]`` (written by the cash
    flow engine after sizing); None when the loan is not replaced."""
    raw = ((source or {}).get("refi_test_result") or {}).get("replaced")
    if not isinstance(raw, dict):
        return None
    month = _dec(raw.get("loan_month"))
    new_loan = _dec(raw.get("new_loan"))
    rate = _dec(raw.get("rate_pct"))
    amort = _dec(raw.get("amort_years"))
    if month is None or month < 1 or new_loan is None or rate is None or rate <= ZERO:
        return None
    paid_down = _dec(raw.get("paid_down")) or ZERO
    return Replacement(
        loan_month=int(month), new_loan=max(ZERO, new_loan), rate_pct=rate,
        amort_years=int(amort) if amort is not None and amort >= 1 else 30,
        pay_down_to=max(ZERO, new_loan) if paid_down > ZERO else None,
        cost=max(ZERO, _dec(raw.get("cost")) or ZERO),
    )


def _highest_rate_that_covers(balance: Decimal, payment_room_monthly: Decimal, amort_years: int) -> Decimal | None:
    """The highest yearly rate (to 0.01%) at which the level payment on
    ``balance`` still fits ``payment_room_monthly``; None when even a 0% loan
    does not fit."""
    if balance <= ZERO:
        return None
    need = payment_room_monthly / balance
    if level_payment_factor(ZERO, amort_years) > need:
        return None
    low, high = ZERO, Decimal("25")
    if level_payment_factor(high, amort_years) <= need:
        return high
    for _ in range(40):
        mid = (low + high) / 2
        if level_payment_factor(mid, amort_years) <= need:
            low = mid
        else:
            high = mid
    return low.quantize(_CENT, rounding="ROUND_FLOOR")


def run_refi_test(
    test: RefiTest, *, balance: Decimal, noi: Decimal, added_tax: Decimal = ZERO,
    dscr_default: Decimal = Decimal("1.25"), cap_rate_default: Decimal | None = None,
) -> dict:
    """The test's answer, as plain values for ``source.refi_test_result``.

    ``balance`` = what is still owed on the test date; ``noi`` = the year
    of NOI a new lender would see; ``added_tax`` = the extra tax in that
    year's dollars. The new loan may be as large as coverage allows at the
    test rate and, when a limit is set, as loan-to-value allows; the balance
    refinances when that is at least the balance."""
    def dollars(v: Decimal) -> Decimal:
        return v.quantize(Decimal("1"))

    # Whole dollars throughout, so the figures shown add up.
    dscr = test.dscr_min or dscr_default
    balance, noi, added_tax = dollars(balance), dollars(noi), dollars(added_tax)
    noi_tested = noi - added_tax
    room = max(ZERO, noi_tested) / dscr / TWELVE
    allowed_dscr = dollars(room / level_payment_factor(test.rate_pct, test.amort_years))
    cap = test.cap_rate_pct or cap_rate_default
    allowed_ltv = value = None
    if test.ltv_pct is not None and cap is not None and cap > ZERO:
        value = dollars(max(ZERO, noi_tested) / (cap / HUNDRED))
        allowed_ltv = dollars(value * test.ltv_pct / HUNDRED)
    allowed = allowed_dscr if allowed_ltv is None else min(allowed_dscr, allowed_ltv)
    shortfall = max(ZERO, balance - allowed)
    breakeven = _highest_rate_that_covers(balance, room, test.amort_years)

    def whole(v: Decimal | None) -> str | None:
        return None if v is None else str(v)

    return {
        "year": test.at_year, "balance": whole(balance), "noi": whole(noi),
        "added_tax": whole(added_tax), "noi_tested": whole(noi_tested),
        "rate_pct": float(test.rate_pct), "amort_years": test.amort_years,
        "dscr_min": float(dscr),
        "allowed_dscr": whole(allowed_dscr), "allowed_ltv": whole(allowed_ltv),
        "value": whole(value),
        "ltv_pct": float(test.ltv_pct) if allowed_ltv is not None else None,
        "cap_rate_pct": float(cap) if allowed_ltv is not None else None,
        "allowed": whole(allowed), "shortfall": whole(shortfall),
        "passes": shortfall == ZERO,
        "binding": "ltv" if allowed_ltv is not None and allowed_ltv < allowed_dscr else "dscr",
        "covers_up_to_rate_pct": float(breakeven) if breakeven is not None else None,
    }
