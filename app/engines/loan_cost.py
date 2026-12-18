"""Loan cost summary — what a loan really costs over its full term (FOLLOWUPS 250 G).

The measures a bond pricing report gives (DBC Finance "Bond Summary
Statistics"), for any loan or linked issue:

* **Arbitrage yield** — the rate at which the payments are worth the money
  the loan raised before fees: par less any issue discount.
* **TIC** (true interest cost) — same, after the underwriter's / lender's
  discount too.
* **All-in TIC** — same, after every finance cost.
* **NIC** (net interest cost) — interest plus issue and underwriter's
  discount, per dollar-year borrowed (no time value).
* **Average coupon** — interest per dollar-year borrowed.
* **Average life** — the dollar-weighted average time until principal is
  repaid.
* **Duration** — the Macaulay duration of the payments at the TIC.

Conventions match the bond market's: yields compound semi-annually, time is
counted in 30/360 months from the loan's first month (a payment in loan
month ``m`` falls ``(m + 1) / 12`` years out). With these conventions the
DBC CDCO quote's page 2 reproduces to the last digit
(tests/engines/test_loan_cost.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0")


@dataclass(frozen=True)
class Payment:
    years: float        # time from the loan's start (dated date)
    interest: Decimal
    principal: Decimal


def _pv(flows: list[tuple[float, float]], y: float) -> float:
    return sum(a / (1 + y / 2) ** (2 * t) for t, a in flows)


def _yield(flows: list[tuple[float, float]], target: float) -> float | None:
    """Semi-annual yield at which ``flows`` are worth ``target`` (None if out of range)."""
    if target <= 0 or not flows:
        return None
    lo, hi = -0.99, 5.0
    if not (_pv(flows, hi) <= target <= _pv(flows, lo)):
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if _pv(flows, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return (lo + hi) / 2


def loan_cost_summary(
    payments: list[Payment],
    *,
    par: Decimal,
    issue_discount: Decimal = ZERO,
    underwriter_discount: Decimal = ZERO,
    other_costs: Decimal = ZERO,
    annual_fees: list[tuple[float, Decimal]] | None = None,
) -> dict | None:
    """The cost measures above, as plain numbers (percent / years / dollars).

    ``payments`` must repay ``par``; None when there is nothing to measure.
    ``annual_fees`` are ``(years from start, amount)`` charges on the loan's
    balance (app/engines/loan_fees.py); with any, the summary adds the
    all-in rate that counts them and their total.
    """
    par_f = float(par)
    if par_f <= 0:
        return None
    paying = [p for p in payments if p.interest or p.principal]
    principal = sum((p.principal for p in paying), ZERO)
    if principal <= ZERO:
        return None
    flows = [(p.years, float(p.interest + p.principal)) for p in paying]
    interest = sum((p.interest for p in paying), ZERO)
    bond_years = sum(float(p.principal) * p.years for p in paying)

    disc = float(issue_discount)
    uw = float(underwriter_discount)
    other = float(other_costs)
    arb = _yield(flows, par_f - disc)
    tic = _yield(flows, par_f - disc - uw)
    all_in = _yield(flows, par_f - disc - uw - other)
    duration = None
    if tic is not None:
        pvs = [(t, a / (1 + tic / 2) ** (2 * t)) for t, a in flows]
        total = sum(v for _, v in pvs)
        duration = sum(t * v for t, v in pvs) / total if total else None

    def _pct(v: float | None) -> float | None:
        return round(v * 100, 6) if v is not None else None

    fee_keys: dict = {}
    fee_flows = [(t, float(a)) for t, a in (annual_fees or []) if a]
    if fee_flows:
        # The all-in cost a borrower pays: every payment and every fee,
        # against the cash actually received.
        with_fees = _yield(sorted(flows + fee_flows), par_f - disc - uw - other)
        fee_keys = {
            "all_in_with_fees_pct": _pct(with_fees),
            "total_annual_fees": round(sum(a for _, a in fee_flows), 2),
        }

    return {
        **fee_keys,
        "arbitrage_yield_pct": _pct(arb),
        "tic_pct": _pct(tic),
        "all_in_tic_pct": _pct(all_in),
        "nic_pct": round((float(interest) + disc + uw) / bond_years * 100, 6) if bond_years else None,
        "average_coupon_pct": round(float(interest) / bond_years * 100, 6) if bond_years else None,
        "average_life_years": round(bond_years / float(principal), 3),
        "duration_years": round(duration, 3) if duration is not None else None,
        "total_interest": round(float(interest), 2),
        "total_debt_service": round(float(interest + principal), 2),
        "final_year": round(max(p.years for p in paying), 2),
    }
