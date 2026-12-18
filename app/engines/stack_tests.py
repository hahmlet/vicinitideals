"""Checks across all of a deal's loans together (FOLLOWUPS 285 slice 6).

A lender that takes the senior place often limits what may sit beside and
behind its loan: how much of its own financing may be taxable, how thin the
coverage may get once every loan with a scheduled payment is counted, and how
high all of that debt may run against the property's value. These are the
checks, as an output only. They move no cash and no loan size.

Settings live on the loan whose lender sets the limits,
``CapitalModule.source["stack_tests"]``:

    {
      "taxable_share_max_pct": 25,  # taxable part of this lender's financing
      "combined_dscr_min": 1.10,    # NOI over every scheduled payment
      "combined_ltv_max_pct": 100   # every scheduled loan over the value
    }

Any one key switches its check on. No block = no checks, and nothing else
changes either way. Two plain marks on any loan say how it is counted:

    source["tax_status"]      = "taxable" | "tax_exempt"
    source["financing_group"] = a name; loans that share it are one
                                financing from one lender

Loans are counted by how they are paid:

* the tested loan and the scheduled loans in its financing group are "this
  lender's financing" (the taxable share is measured inside it);
* every other loan with a scheduled payment joins them for the combined
  coverage and loan-to-value checks;
* loans paid from leftover cash have no payment to cover, so they are shown
  (and counted in an all-debt loan-to-value figure) but not tested.

Nothing here is specific to one lender.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0")
HUNDRED = Decimal("100")
_ONE = Decimal("1")
_PCT = Decimal("0.01")
_RATIO = Decimal("0.0001")

TAX_STATUSES = ("taxable", "tax_exempt")
#: How a loan is counted in the checks.
ROLE_TESTED = "tested"
ROLE_GROUP = "group"
ROLE_SCHEDULED = "scheduled"
ROLE_LEFTOVER = "leftover_cash"


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except Exception:
        return None
    return d if d.is_finite() else None


def _whole(value: Decimal) -> str:
    return str(value.quantize(_ONE, rounding=ROUND_HALF_UP))


def _pct(part: Decimal, whole: Decimal) -> float | None:
    if whole <= ZERO:
        return None
    return float((part / whole * HUNDRED).quantize(_PCT, rounding=ROUND_HALF_UP))


def read_tax_status(source: dict | None) -> str | None:
    """``source["tax_status"]`` when it is one of the two known marks."""
    raw = str((source or {}).get("tax_status") or "").strip().lower()
    return raw if raw in TAX_STATUSES else None


def read_financing_group(source: dict | None) -> str | None:
    """``source["financing_group"]`` trimmed; None when blank."""
    raw = str((source or {}).get("financing_group") or "").strip()[:60]
    return raw or None


@dataclass(frozen=True)
class StackTests:
    taxable_share_max_pct: Decimal | None = None
    combined_dscr_min: Decimal | None = None
    combined_ltv_max_pct: Decimal | None = None

    def as_dict(self) -> dict:
        """The set keys only, as plain numbers (what the loan stores)."""
        return {
            key: float(value)
            for key in ("taxable_share_max_pct", "combined_dscr_min", "combined_ltv_max_pct")
            if (value := getattr(self, key)) is not None
        }


def read_stack_tests(source: dict | None) -> StackTests | None:
    """Read ``source["stack_tests"]``; None when no check is set."""
    raw = (source or {}).get("stack_tests")
    if not isinstance(raw, dict):
        return None
    share = _dec(raw.get("taxable_share_max_pct"))
    dscr = _dec(raw.get("combined_dscr_min"))
    ltv = _dec(raw.get("combined_ltv_max_pct"))
    tests = StackTests(
        taxable_share_max_pct=share if share is not None and ZERO <= share <= HUNDRED else None,
        combined_dscr_min=dscr if dscr is not None and ZERO < dscr <= Decimal("10") else None,
        combined_ltv_max_pct=ltv if ltv is not None and ZERO < ltv <= Decimal("500") else None,
    )
    return tests if tests.as_dict() else None


@dataclass(frozen=True)
class StackLoan:
    """One loan as the checks see it. ``annual_payment`` is the yearly
    payment counted for coverage (zero for a loan paid from leftover cash)."""

    label: str
    amount: Decimal
    role: str
    annual_payment: Decimal = ZERO
    rate_pct: Decimal | None = None
    tax_status: str | None = None


def run_stack_tests(
    tests: StackTests, *, loans: list[StackLoan], noi: Decimal,
    value: Decimal | None, value_basis: str | None,
) -> dict:
    """Run the set checks over ``loans`` (the tested loan first).

    Money comes back as whole-dollar strings and shares as percents with two
    decimals, so the table a reader sees adds up. A check that is not set, or
    that has nothing to measure (no value, no payment), reports ``None`` for
    its verdict and does not count against ``passes``.
    """
    loans = [ln for ln in loans if ln.amount > ZERO]
    in_group = [ln for ln in loans if ln.role in (ROLE_TESTED, ROLE_GROUP)]
    scheduled = [ln for ln in loans if ln.role != ROLE_LEFTOVER]
    leftover = [ln for ln in loans if ln.role == ROLE_LEFTOVER]

    def total(rows: list[StackLoan]) -> Decimal:
        return sum((ln.amount for ln in rows), ZERO)

    def payments(rows: list[StackLoan]) -> Decimal:
        return sum((ln.annual_payment for ln in rows), ZERO)

    def coverage(rows: list[StackLoan]) -> str | None:
        pay = payments(rows)
        return str((noi / pay).quantize(_RATIO, rounding=ROUND_HALF_UP)) if pay > ZERO else None

    all_debt = total(loans)
    group_amount = total(in_group)
    taxable_amount = total([ln for ln in in_group if ln.tax_status == "taxable"])
    taxable_share = _pct(taxable_amount, group_amount)

    out: dict = {
        "noi": _whole(noi),
        "value": _whole(value) if value is not None and value > ZERO else None,
        "value_basis": value_basis if value is not None and value > ZERO else None,
        "group_amount": _whole(group_amount),
        "group_dscr": coverage(in_group),
        "taxable_amount": _whole(taxable_amount),
        "taxable_share_pct": taxable_share,
        "scheduled_amount": _whole(total(scheduled)),
        "scheduled_payment": _whole(payments(scheduled)),
        "combined_dscr": coverage(scheduled),
        "leftover_cash_amount": _whole(total(leftover)),
        "all_debt_amount": _whole(all_debt),
        "rows": [
            {
                "label": ln.label, "role": ln.role, "amount": _whole(ln.amount),
                "share_pct": _pct(ln.amount, all_debt),
                "rate_pct": float(ln.rate_pct) if ln.rate_pct is not None else None,
                "annual_payment": _whole(ln.annual_payment) if ln.role != ROLE_LEFTOVER else None,
                "tax_status": ln.tax_status,
            }
            for ln in loans
        ],
    }
    have_value = value is not None and value > ZERO
    out["group_ltv_pct"] = _pct(group_amount, value) if have_value else None
    out["combined_ltv_pct"] = _pct(total(scheduled), value) if have_value else None
    out["all_debt_ltv_pct"] = _pct(all_debt, value) if have_value else None

    verdicts: list[bool] = []

    def judge(key: str, limit: Decimal | None, ok: bool | None) -> None:
        out[key] = ok if limit is not None else None
        if limit is not None and ok is not None:
            verdicts.append(ok)

    limit = tests.taxable_share_max_pct
    out["taxable_share_max_pct"] = float(limit) if limit is not None else None
    judge("taxable_ok", limit,
          None if taxable_share is None or limit is None
          else taxable_amount * HUNDRED <= group_amount * limit)

    limit = tests.combined_dscr_min
    out["combined_dscr_min"] = float(limit) if limit is not None else None
    pay = payments(scheduled)
    judge("dscr_ok", limit, None if pay <= ZERO or limit is None else noi >= pay * limit)

    limit = tests.combined_ltv_max_pct
    out["combined_ltv_max_pct"] = float(limit) if limit is not None else None
    judge("ltv_ok", limit,
          None if not have_value or limit is None
          else total(scheduled) * HUNDRED <= value * limit)

    out["passes"] = all(verdicts) if verdicts else None
    return out
