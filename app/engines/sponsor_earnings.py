"""What the sponsor's side receives from a deal: at closing and in each year.

FOLLOWUPS 285 (outline area 9, "Sponsor earnings: cash at close and each
year, by source"). A table assembled from what the waterfall already paid;
it changes no arithmetic and sizes nothing.

Counted as received:

* the developer and acquisition fee paid in cash at closing (the fee Use
  lines less the part deferred);
* the deferred developer fee as the waterfall pays it down;
* the asset management fee the waterfall takes ahead of its tiers;
* a yearly fee paid behind a junior loan, when that fee is marked as the
  sponsor's (``leftover_cash.fee_after.to_sponsor``);
* what the waterfall pays on a loan the sponsor or its affiliate holds
  (``source.held_by_sponsor``): leftover-cash payments and the payoff;
* the owner's (GP) share of leftover cash and sale proceeds.

Counted as paid in: the owner's cash contributions and what the waterfall
drew on each loan the sponsor holds (a note says so when that is less than
the loan's amount in Sources). Years are projection years (closing month and months 1-12 are year 1;
yearly_cash.year_index)
(the same rule ``leftover_cash_fee_paid`` uses).

Entity relationships: read by ``app/engines/waterfall.py`` at the end of a
run and stored on ``OperationalOutputs.sponsor_earnings``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.engines.yearly_cash import year_count, year_index

ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass
class HeldLoan:
    """A loan the sponsor or its affiliate holds. ``amount`` is what the
    waterfall drew on it (what it pays interest on and repays); ``stated``
    is the loan's amount in Sources, when that differs."""

    label: str
    amount: Decimal
    received_by_period: dict[int, Decimal] = field(default_factory=dict)
    leftover_cash: bool = True
    stated: Decimal | None = None


def _whole(value: Decimal) -> str:
    return str(Decimal(value).quantize(_ONE))


def _by_year(by_period: dict[int, Decimal], years: int, *, sign: int = 1) -> list[Decimal]:
    out = [ZERO] * years
    for period, amount in by_period.items():
        if amount * sign > ZERO and 0 <= year_index(period) < years:
            out[year_index(period)] += amount * sign
    return out


def build_sponsor_earnings(
    *,
    last_period: int,
    fee_at_close: Decimal = ZERO,
    deferred_fee_by_period: dict[int, Decimal] | None = None,
    asset_mgmt_fee_by_period: dict[int, Decimal] | None = None,
    fees_behind_loans: list[tuple[str, dict[int, Decimal]]] | None = None,
    loans_held: list[HeldLoan] | None = None,
    owner_by_period: dict[int, Decimal] | None = None,
) -> dict | None:
    """The sponsor earnings table, or None when there is nothing to show.

    ``owner_by_period`` is signed: negative = cash the owner put in."""
    years = year_count(max(0, int(last_period)))
    received: list[dict] = []
    paid_in: list[dict] = []
    notes: list[str] = []

    def add(rows: list[dict], label: str, kind: str, at_close: Decimal, by_year: list[Decimal]) -> None:
        total = at_close + sum(by_year, ZERO)
        if total <= ZERO:
            return
        rows.append({
            "label": label, "kind": kind, "at_close": _whole(at_close),
            "by_year": [_whole(v) for v in by_year], "total": _whole(total),
            "_at_close": at_close, "_by_year": by_year,
        })

    add(received, "Developer fee paid at closing", "fee_at_close",
        max(ZERO, fee_at_close), [ZERO] * years)
    add(received, "Deferred developer fee", "deferred_fee", ZERO,
        _by_year(deferred_fee_by_period or {}, years))
    add(received, "Asset management fee", "asset_mgmt_fee", ZERO,
        _by_year(asset_mgmt_fee_by_period or {}, years))
    for label, by_period in fees_behind_loans or []:
        add(received, label or "Fee", "fee_behind_loan", ZERO, _by_year(by_period, years))
    for loan in loans_held or []:
        add(received, f"Payments on {loan.label}", "loan_held", ZERO,
            _by_year(loan.received_by_period, years))
        add(paid_in, f"Lent as {loan.label}", "loan_held", max(ZERO, loan.amount), [ZERO] * years)
        if loan.stated is not None and abs(loan.stated - loan.amount) >= _ONE:
            notes.append(
                f"{loan.label}: the cash flow needed ${_whole(loan.amount)} of its "
                f"${_whole(loan.stated)}. The rest covers costs the cash flow never spends "
                "(such as an unused reserve), so it is treated as never drawn: it earns no "
                "interest and is not repaid."
            )
        if not loan.leftover_cash:
            notes.append(
                f"{loan.label} has scheduled payments: only its payoff is counted here, "
                "not the payments made along the way."
            )
    owner = owner_by_period or {}
    add(received, "Owner's share of leftover cash and sale proceeds", "owner", ZERO,
        _by_year(owner, years))
    add(paid_in, "Owner cash put in", "owner", ZERO, _by_year(owner, years, sign=-1))

    if not received and not paid_in:
        return None

    def totals(rows: list[dict]) -> tuple[Decimal, list[Decimal]]:
        at_close = sum((r["_at_close"] for r in rows), ZERO)
        by_year = [sum((r["_by_year"][y] for r in rows), ZERO) for y in range(years)]
        return at_close, by_year

    rec_close, rec_years = totals(received)
    in_close, in_years = totals(paid_in)
    for row in received + paid_in:
        row.pop("_at_close")
        row.pop("_by_year")
    received_total = rec_close + sum(rec_years, ZERO)
    paid_in_total = in_close + sum(in_years, ZERO)
    return {
        "years": years,
        "received": received,
        "paid_in": paid_in,
        "received_at_close": _whole(rec_close),
        "received_by_year": [_whole(v) for v in rec_years],
        "received_total": _whole(received_total),
        "paid_in_at_close": _whole(in_close),
        "paid_in_by_year": [_whole(v) for v in in_years],
        "paid_in_total": _whole(paid_in_total),
        # The difference of the two totals as shown, so the table adds up.
        "net_total": str(int(_whole(received_total)) - int(_whole(paid_in_total))),
        "notes": notes,
    }
