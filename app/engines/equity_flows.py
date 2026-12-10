"""Equity (levered) and unlevered cash flow series for the return metrics.

The cash flow engine's ``net_cash_flow`` is a hybrid: it charges every
Use as a cost when it fires and subtracts debt service, but loan proceeds
never arrive in it and loans are never repaid at sale (the sale shows up
gross). An IRR on that series is neither levered nor unlevered.

This module turns the series into the two the metrics name:

* **Unlevered** = NCF + debt service, with refinance cash and exit prepay
  penalties taken back out — the property's own cash flow, no loans.
* **Levered (equity)** = NCF + the part of each month's shortfall that
  outside capital (loans, grants) funds − loan payoffs at sale. Equity goes
  in first, up to the deal's Equity Required (Uses − loans, the lender's
  usual order); after that shortfalls are funded by each loan or grant up
  to its amount (in stack order), and equity takes everything left — equity
  is always the last funder, whatever its stack position. ``waterfall._allocate_capital_calls`` funds capital calls the same way.

Pure functions, no ORM: ``cashflow.py`` builds the inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

ZERO = Decimal("0")
PAYOFF_LABEL_PREFIX = "Loan Payoff Balance — "
# Sources that fund shortfalls up to their amount ahead of equity; the
# waterfall's capital calls fund the same ones (deferred developer fee and
# float earnings are not cash at close, so equity carries those dollars).
CAPPED_FUNDER_TYPES = {"debt", "grant", "forgivable_loan"}


@dataclass
class Funder:
    """One source in funding order.

    ``kind`` "capped" = a loan or grant that funds shortfalls up to ``cap``;
    "equity" = absorbs whatever is left (stops the walk). ``payoff_fraction``
    = payoff balance at sale ÷ principal (0 for grants, forgiven loans and
    bridges retired before the sale).
    """

    kind: str
    cap: Decimal = ZERO
    payoff_fraction: Decimal = ZERO
    funded: Decimal = field(default=ZERO)


def equity_series(
    ncf: list[Decimal], funders: list[Funder], exit_index: int | None,
    equity_first: Decimal = ZERO,
) -> list[Decimal]:
    """Equity's cash flow by period (negative = equity puts money in).

    ``equity_first`` = equity's share that goes in before any loan draws
    (the deal's Equity Required)."""
    out: list[Decimal] = []
    quota = max(ZERO, equity_first)
    for idx, amount in enumerate(ncf):
        eq = amount
        if amount < ZERO:
            need = -amount
            own = min(need, quota)
            quota -= own
            need -= own
            for f in funders:
                if need <= ZERO:
                    break
                if f.kind == "equity":
                    break
                room = f.cap - f.funded
                if room <= ZERO:
                    continue
                take = min(need, room)
                f.funded += take
                need -= take
                eq += take
        if exit_index is not None and idx == exit_index:
            for f in funders:
                if f.kind != "equity" and f.funded > ZERO:
                    eq -= f.funded * f.payoff_fraction
        out.append(eq)
    return out


def unlevered_series(
    ncf: list[Decimal], debt_service: list[Decimal], financing: list[Decimal],
) -> list[Decimal]:
    """NCF + debt service − loan-driven cash already in NCF (``financing``:
    refinance net proceeds positive, exit prepay penalties negative)."""
    return [
        n + d - f
        for n, d, f in zip(ncf, debt_service, financing, strict=True)
    ]


def _vt(module) -> str:
    return str(getattr(module, "vehicle_type", None) or "").replace("VehicleType.", "")


def funders_in_stack_order(
    capital_modules: list, payoff_fractions: dict, caps: dict | None = None,
) -> list[Funder]:
    """Funding order — mirrors the waterfall's capital calls: loans/grants
    in stack order up to their amount (``caps`` overrides ``source.amount``,
    e.g. a project's share of a shared loan), then equity takes the rest
    (equity last even when its stack position is lower). A takeout loan is left out: its proceeds
    arrive through the refinance event already in the cash flow."""
    funders: list[Funder] = []
    for m in sorted(capital_modules, key=lambda m: (
        _vt(m) == "equity",
        getattr(m, "stack_position", 0) or 0, str(getattr(m, "label", "")).lower()
    )):
        vt = _vt(m)
        src = getattr(m, "source", None) or {}
        if vt == "equity":
            funders.append(Funder(kind="equity"))
            continue
        if vt not in CAPPED_FUNDER_TYPES or src.get("construction_retirement"):
            continue
        cap = (caps or {}).get(m.id)
        if cap is None:
            try:
                cap = Decimal(str(src.get("amount") or 0))
            except ArithmeticError:
                cap = ZERO
        if cap <= ZERO:
            continue
        funders.append(Funder(
            kind="capped", cap=cap,
            payoff_fraction=payoff_fractions.get(m.id, ZERO),
        ))
    return funders
