"""Where each year's cash goes: the deal's cash by projection year, from
NOI down to who was paid.

FOLLOWUPS 285 (the outline's "surplus cash waterfall" and "10-year
illustration" outputs). A table of what the cash flow and waterfall engines
already computed in one run; it changes no arithmetic.

Top half, the cash there was (every month of the year added up):

* NOI before the replacement reserve, the reserve, scheduled loan payments
  with their yearly fees (what the cash flow calls debt service);
* one-time items: what a month's net cash flow holds beyond those three
  (closing costs going out, sale proceeds coming in);
* money put in: the months that ran short, covered by loans and owner cash;
* found money the cash flow engine releases into the waterfall.

These add to "cash to hand out": the sum of the months with cash left.

Bottom half, who was paid from it, in the waterfall's order: the asset
management fee, then each loan or owner the waterfall paid (a scheduled
loan appears here only with its payoff), a fee behind a junior loan right
after that loan, the deferred developer fee. "Not handed out" is whatever
the tiers left (zero when the last tier takes the remainder).

Below it, coverage each year (the outline's "coverage table by year:
senior only and all debt"): NOI over what the loans with scheduled
payments are due (their payments and yearly fees), then NOI over that plus
the interest each loan paid from leftover cash is charged, one loan
further down the order at a time. The last row is all the debt. A loan paid
from leftover cash is owed its interest only out of cash that is there, so
these rows show how thin the cash is, not a test anyone failed. The lowest
full year of each row is marked.

Years are projection years: the closing month (period 0) and months 1-12
are year 1, months 13-24 year 2, and so on (``year_index``), so a ten-year
hold that sells at the end of month 120 has ten years (FOLLOWUPS 324
ruling 2).

Entity relationships: built by ``app/engines/waterfall.py`` at the end of a
run and stored on ``OperationalOutputs.yearly_cash``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass
class MonthCash:
    """One cash flow row (a project's month)."""

    period: int
    noi: Decimal
    reserve: Decimal
    debt_service: Decimal
    net_cash_flow: Decimal


@dataclass
class Recipient:
    """Someone the waterfall paid: a loan, an owner, a fee."""

    label: str
    kind: str                       # "loan" | "owner" | "fee" | "deferred_fee" | "asset_mgmt_fee"
    by_period: dict[int, Decimal] = field(default_factory=dict)


def year_index(period: int) -> int:
    """The projection year a period falls in, 0-based: the closing month
    (period 0) and months 1-12 are year 0 (shown as year 1), months 13-24
    year 1, ... (FOLLOWUPS 324 ruling 2, Steph 12-22)."""
    return max(0, int(period) - 1) // 12


def year_count(last_period: int) -> int:
    """How many projection years run to ``last_period``."""
    return year_index(last_period) + 1


def _whole(value: Decimal) -> str:
    return str(Decimal(value).quantize(_ONE))


def _coverage(
    months: list[MonthCash], years: int, junior_interest: list[tuple[str, dict[int, Decimal]]],
) -> dict | None:
    """Coverage each year: scheduled loans alone, then through each loan
    paid from leftover cash in turn. None when no loan is due anything."""
    noi, due = [ZERO] * years, [ZERO] * years
    periods: list[set[int]] = [set() for _ in range(years)]
    for m in months:
        y = year_index(m.period)
        noi[y] += m.noi
        due[y] += m.debt_service
        if m.period > 0:   # a full year is twelve operating months
            periods[y].add(m.period)

    def row(label: str, kind: str, owed: list[Decimal]) -> dict:
        ratios = [
            (noi[y] / owed[y]).quantize(Decimal("0.01")) if owed[y] > ZERO and noi[y] > ZERO else None
            for y in range(years)
        ]
        # A part year (the closing year of a late start, the sale year) can
        # look thin or fat for no reason: the lowest is taken over full years.
        full = [y for y in range(years) if ratios[y] is not None and len(periods[y]) == 12]
        pool = full or [y for y in range(years) if ratios[y] is not None]
        lowest = min(pool, key=lambda y: ratios[y]) if pool else None
        return {
            "label": label, "kind": kind, "due_by_year": [_whole(v) for v in owed],
            "by_year": [str(r) if r is not None else None for r in ratios],
            "lowest_year": lowest + 1 if lowest is not None else None,
        }

    rows: list[dict] = []
    if any(v > ZERO for v in due):
        rows.append(row("Loans with scheduled payments", "scheduled", due))
    owed = list(due)
    for label, by_period in junior_interest:
        added = [ZERO] * years
        for period, amount in by_period.items():
            if 0 <= year_index(period) < years:
                added[year_index(period)] += amount
        if not any(v > ZERO for v in added):
            continue
        owed = [owed[y] + added[y] for y in range(years)]
        rows.append(row(f"Through {label}", "through", owed))
    if not rows:
        return None
    return {"noi_by_year": [_whole(v) for v in noi], "rows": rows}


def build_yearly_cash(
    *,
    months: list[MonthCash],
    recipients: list[Recipient],
    found_money_by_period: dict[int, Decimal] | None = None,
    junior_interest: list[tuple[str, dict[int, Decimal]]] | None = None,
) -> dict | None:
    """The yearly cash table, or None when there are no months."""
    if not months:
        return None
    years = year_count(max(m.period for m in months))

    def blank() -> list[Decimal]:
        return [ZERO] * years

    noi_before, reserve, loans, one_time, put_in, found = (blank() for _ in range(6))
    hand_out = blank()
    for m in months:
        y = year_index(m.period)
        noi_before[y] += m.noi + m.reserve
        reserve[y] -= m.reserve
        loans[y] -= m.debt_service
        one_time[y] += m.net_cash_flow - (m.noi - m.debt_service)
        if m.net_cash_flow < ZERO:
            put_in[y] -= m.net_cash_flow
        else:
            hand_out[y] += m.net_cash_flow
    for period, amount in (found_money_by_period or {}).items():
        if amount > ZERO and 0 <= year_index(period) < years:
            found[year_index(period)] += amount
            hand_out[year_index(period)] += amount

    def row(label: str, kind: str, values: list[Decimal]) -> dict:
        return {"label": label, "kind": kind, "by_year": [_whole(v) for v in values],
                "total": _whole(sum(values, ZERO))}

    available = [
        row("NOI before the replacement reserve", "noi", noi_before),
        row("Replacement reserve set aside", "reserve", reserve),
        row("Scheduled loan payments and yearly fees", "scheduled_loans", loans),
        row("One-time items (closing costs out, sale proceeds in)", "one_time", one_time),
        row("Money put in by loans and the owner", "put_in", put_in),
        row("Found money released", "found_money", found),
    ]
    # Rows that are nothing in every year say nothing: leave them out
    # (NOI always stays, so the table has its top line).
    available = [r for r in available if r["kind"] == "noi" or any(v != "0" for v in r["by_year"])]

    paid: list[dict] = []
    paid_by_year = blank()
    for rec in recipients:
        values = blank()
        for period, amount in rec.by_period.items():
            if 0 <= year_index(period) < years:
                values[year_index(period)] += amount
        if not any(v != ZERO for v in values):
            continue
        paid.append(row(rec.label, rec.kind, values))
        for y in range(years):
            paid_by_year[y] += values[y]
    left = [hand_out[y] - paid_by_year[y] for y in range(years)]
    return {
        "years": years,
        "available": available,
        "hand_out_by_year": [_whole(v) for v in hand_out],
        "hand_out_total": _whole(sum(hand_out, ZERO)),
        "paid": paid,
        "left_by_year": [_whole(v) for v in left],
        "left_total": _whole(sum(left, ZERO)),
        "coverage": _coverage(months, years, junior_interest or []),
    }
