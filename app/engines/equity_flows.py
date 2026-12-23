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

A loan paid **from leftover cash** (``source.leftover_cash``, FOLLOWUPS 250
D — e.g. a seller note) has no scheduled payments: its interest builds up
every month (on the unpaid interest too when it compounds), it takes its
share of each month's leftover cash (interest first) ahead of equity, in
stack (lien) order, and whatever it is still owed is due at sale. The
waterfall's debt tier pays it the same way.

Junior bonds under a subordinate indenture (FOLLOWUPS 285) are the same
kind of loan with four more settings, each off by default:

* **a common pool** (``share_of: "pool"``): the share is of the month's
  whole leftover cash, and everything paid ahead of this loan that month
  comes out of it first. Several juniors and fees then share one "75% of
  surplus cash" instead of each taking 75% of what the last one left;
* **interest only from cash** (``pays: "interest"``): principal waits for
  the sale;
* **unpaid interest lapses** (``cumulative: false``) instead of building up;
* **a yearly fee paid right behind the loan** (``fee_after``): a fixed
  amount growing each year, paid monthly from the same share, e.g. a
  sponsor's administration fee payable after the first junior class; and/or
  a percent of the month's income (``revenue_pct``), e.g. a property
  manager's incentive fee paid from the surplus (FOLLOWUPS 309).

An **asset management fee** (``OperationalInputs.asset_mgmt_fee_pct``) is
taken the way the waterfall takes it: that percent of each month's positive
net cash flow, before Found Money is added and before any leftover-cash loan
is paid, so the levered series and the waterfall's equity agree (FOLLOWUPS
250 leftover 4).

Pure functions, no ORM: ``cashflow.py`` builds the inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.engines.reserve_fund import fund_paying_interest

ZERO = Decimal("0")
_CENT = Decimal("0.01")
_TWELVE = Decimal("12")
_HUNDRED = Decimal("100")
# The waterfall's money rounding (app/engines/waterfall.py MONEY_PLACES).
_MONEY_PLACES = Decimal("0.000001")
PAYOFF_LABEL_PREFIX = "Loan Payoff Balance — "
# Sources that fund shortfalls up to their amount ahead of equity; the
# waterfall's capital calls fund the same ones (deferred developer fee and
# float earnings are not cash at close, so equity carries those dollars).
CAPPED_FUNDER_TYPES = {"debt", "grant", "forgivable_loan"}
# Exit types under which a leftover-cash loan is repaid at sale.
LEFTOVER_REPAID_EXIT_TYPES = {"full_payoff", "tranche_payoff"}


@dataclass(frozen=True)
class LeftoverFee:
    """A yearly fee paid from leftover cash right behind a loan.

    ``annual_amount`` is the first year's fee; it grows by ``growth`` (a
    fraction) each year for ``growth_years`` years (None = every year). A
    twelfth is due each month from the month the loan funds. Unpaid months
    lapse unless ``cumulative``."""

    annual_amount: Decimal
    growth: Decimal = ZERO
    growth_years: int | None = None
    cumulative: bool = False
    label: str = "Fee"
    #: A fraction of the month's income (effective gross income) due on top.
    revenue_share: Decimal = ZERO

    def due_in_month(self, months_since_funded: int, revenue: Decimal = ZERO) -> Decimal:
        year = max(0, months_since_funded) // 12
        if self.growth_years is not None:
            year = min(year, self.growth_years)
        fixed = _cents(self.annual_amount * (Decimal("1") + self.growth) ** year / _TWELVE)
        return fixed + _cents(max(revenue, ZERO) * self.revenue_share)


@dataclass(frozen=True)
class LeftoverCashTerms:
    """How a loan paid from leftover cash accrues and pays.

    ``annual_rate`` and ``share`` are fractions (0.05 = 5%). ``pool``: the
    share is of the month's whole leftover cash, less what was paid ahead of
    this loan (False: of the cash reaching it). ``interest_only``: principal
    is repaid at sale, not from cash. ``cumulative`` False: interest not paid
    in its month lapses. ``fee``: a yearly fee paid right behind the loan."""

    annual_rate: Decimal
    share: Decimal = Decimal("1")
    compounds: bool = False
    pool: bool = False
    interest_only: bool = False
    cumulative: bool = True
    fee: LeftoverFee | None = None


def _cents(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def leftover_fee(raw: object) -> LeftoverFee | None:
    """Read ``leftover_cash.fee_after`` = ``{"annual_amount", "growth_pct",
    "growth_years", "cumulative", "label", "revenue_pct"}``; None without a
    positive amount or percent of income."""
    if not isinstance(raw, dict):
        return None
    try:
        amount = Decimal(str(raw.get("annual_amount") or 0))
        growth = Decimal(str(raw.get("growth_pct") or 0)) / _HUNDRED
        years_raw = raw.get("growth_years")
        years = int(Decimal(str(years_raw))) if years_raw not in (None, "") else None
        share = Decimal(str(raw.get("revenue_pct") or 0)) / _HUNDRED
    except (ArithmeticError, ValueError):
        return None
    if not (amount.is_finite() and growth.is_finite() and share.is_finite()):
        return None
    amount, share = max(amount, ZERO), min(max(share, ZERO), Decimal("0.25"))
    if amount <= ZERO and share <= ZERO:
        return None
    return LeftoverFee(
        annual_amount=amount, growth=min(max(growth, ZERO), Decimal("1")),
        growth_years=years if years is not None and years >= 0 else None,
        cumulative=bool(raw.get("cumulative")),
        label=str(raw.get("label") or "").strip()[:120] or "Fee",
        revenue_share=share,
    )


def leftover_cash_terms(source: dict | None) -> LeftoverCashTerms | None:
    """The loan's leftover-cash terms, or None when it pays on a schedule.

    ``source.leftover_cash`` = ``{"share_pct" (default 100), "compounds",
    "rate_pct" (default: the loan's ``interest_rate_pct``), "share_of"
    ("pool"), "pays" ("interest"), "cumulative" (default true),
    "fee_after"}``. A bridge is retired at its refinance, so it never pays
    this way."""
    src = source or {}
    lc = src.get("leftover_cash")
    if not isinstance(lc, dict) or src.get("is_bridge"):
        return None
    try:
        rate_pct = lc.get("rate_pct")
        if rate_pct in (None, ""):
            rate_pct = src.get("interest_rate_pct")
        rate = Decimal(str(rate_pct or 0)) / _HUNDRED
        raw_share = lc.get("share_pct")
        share = Decimal(str(100 if raw_share in (None, "") else raw_share)) / _HUNDRED
    except ArithmeticError:
        return None
    return LeftoverCashTerms(
        annual_rate=max(rate, ZERO),
        share=min(max(share, ZERO), Decimal("1")),
        compounds=bool(lc.get("compounds")),
        pool=str(lc.get("share_of") or "") == "pool",
        interest_only=str(lc.get("pays") or "") == "interest",
        cumulative=lc.get("cumulative") is not False,
        fee=leftover_fee(lc.get("fee_after")),
    )


def leftover_cash_accrue(
    principal: Decimal, interest: Decimal, terms: LeftoverCashTerms,
) -> Decimal:
    """Unpaid interest after one more month."""
    base = principal + (interest if terms.compounds else ZERO)
    if base <= ZERO or terms.annual_rate <= ZERO:
        return interest
    return _cents(interest + base * terms.annual_rate / _TWELVE)


def leftover_cash_budget(
    cash: Decimal, terms: LeftoverCashTerms, pool_start: Decimal | None = None,
    taken: Decimal = ZERO,
) -> Decimal:
    """The most this loan (or its fee) may take out of ``cash`` this month.

    By default the loan's share of the cash reaching it. With ``terms.pool``
    its share of ``pool_start`` (the month's leftover cash before anything
    was paid from it) less ``taken`` (what was paid from it ahead of this),
    and never more than the cash that is left."""
    if cash <= ZERO:
        return ZERO
    if terms.pool and pool_start is not None:
        return max(ZERO, min(cash, _cents(pool_start * terms.share) - taken))
    return _cents(cash * terms.share)


def interest_base(issued_in_full: bool, amount: Decimal, funded: Decimal, owed: Decimal) -> Decimal:
    """The principal a leftover-cash loan is charged interest on this month:
    what it has funded and not been repaid (``owed``); for bonds issued in
    full at closing (``source.reserve_returned_at_payoff`` on the loan), its
    whole ``amount`` less what has been repaid, from the first month, drawn
    or not (the proceeds sit in the project fund; the holders are owed
    interest on all of them)."""
    if not issued_in_full:
        return owed
    return max(owed, amount - (funded - owed))


def fund_pays(fund_left: Decimal, owed: Decimal) -> Decimal:
    """What a loan's own interest fund pays toward ``owed`` this month."""
    return max(ZERO, min(fund_left, owed))


def leftover_cash_payment(
    principal: Decimal, interest: Decimal, cash: Decimal, terms: LeftoverCashTerms,
    pool_start: Decimal | None = None, taken: Decimal = ZERO,
) -> tuple[Decimal, Decimal]:
    """(interest paid, principal paid) out of ``cash`` this month: the
    loan's share of the leftover cash, interest first; no principal when the
    loan pays interest only from cash."""
    budget = leftover_cash_budget(cash, terms, pool_start, taken)
    if budget <= ZERO:
        return ZERO, ZERO
    to_interest = min(budget, interest)
    to_principal = ZERO if terms.interest_only else min(budget - to_interest, principal)
    return to_interest, to_principal


@dataclass
class Funder:
    """One source in funding order.

    ``kind`` "capped" = a loan or grant that funds shortfalls up to ``cap``;
    "equity" = absorbs whatever is left (stops the walk). ``payoff_fraction``
    = payoff balance at sale ÷ principal (0 for grants, forgiven loans and
    bridges retired before the sale). A capped funder with ``leftover`` set
    is paid from leftover cash; its ``payoff_fraction`` is 1 when what it is
    owed is repaid at sale, 0 when forgiven.
    """

    kind: str
    cap: Decimal = ZERO
    payoff_fraction: Decimal = ZERO
    funded: Decimal = field(default=ZERO)
    # Leftover-cash loans only: terms, principal still owed, unpaid interest.
    leftover: LeftoverCashTerms | None = None
    principal_owed: Decimal = field(default=ZERO)
    interest_owed: Decimal = field(default=ZERO)
    # The fee behind the loan: unpaid amount, months since the loan funded.
    fee_owed: Decimal = field(default=ZERO)
    fee_months: int = 0
    # Running totals paid from leftover cash before the sale.
    paid_from_cash: Decimal = field(default=ZERO)
    fee_paid: Decimal = field(default=ZERO)
    # The loan's own fund that pays its interest (reserve_fund.pays_interest):
    # what is left in it, and what it has paid.
    fund_left: Decimal = field(default=ZERO)
    paid_from_fund: Decimal = field(default=ZERO)
    # Bonds issued in full at closing: interest runs on the whole amount.
    issued_in_full: bool = False


def equity_series(
    ncf: list[Decimal], funders: list[Funder], exit_index: int | None,
    equity_first: Decimal = ZERO,
    parts: list[tuple[Decimal, Decimal]] | None = None,
    extra: dict[int, Decimal] | None = None,
    fees: list[Decimal] | None = None,
    revenue: list[Decimal] | None = None,
    am_fee_pct: Decimal = ZERO,
    am_fees: list[Decimal] | None = None,
    closing_index: int | None = None,
) -> list[Decimal]:
    """Equity's cash flow by period (negative = equity puts money in).

    ``closing_index`` = the index of the closing month, when the series has
    one: nothing builds up on a leftover-cash loan in it, as in the waterfall
    (FOLLOWUPS 324 ruling 1: the closing month is no loan month).

    ``equity_first`` = equity's share that goes in before any loan draws
    (the deal's Equity Required). ``extra`` {index: amount} = cash outside
    NCF that reaches equity in that period: interest earned on bond
    proceeds held during construction (Found Money), which the waterfall
    distributes at its milestone. It does not fund that period's shortfall
    (the waterfall's capital calls do not see it either) but does pay
    leftover-cash loans first, as the waterfall's debt tiers do.
    ``parts``, when given, receives one ``(drawn, repaid)`` pair per
    period: what loans and grants put in (shortfalls they fund) and what
    loans take out (leftover-cash payments and the fees behind them, payoffs
    at sale), so equity = NCF + extra + drawn − repaid. ``fees``, when
    given, receives each period's fees paid from leftover cash (part of
    ``repaid``). ``revenue``, when given, is each period's income, for a fee
    that is a percent of it (none: that part is 0). ``am_fee_pct`` = the
    asset management fee, a percent of each positive month's NCF taken off
    first, as the waterfall does; ``am_fees``, when given, receives each
    period's fee (not part of ``repaid``: equity = NCF + extra + drawn −
    repaid − fee)."""
    out: list[Decimal] = []
    quota = max(ZERO, equity_first)
    for idx, amount in enumerate(ncf):
        eq = amount
        drawn = ZERO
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
                if f.leftover is not None:
                    f.principal_owed += take
                need -= take
                eq += take
                drawn += take
        am_fee = ZERO
        if am_fee_pct > ZERO and amount > ZERO:
            # The waterfall's pre-tier deduction: on the month's own net
            # cash, before Found Money and before any loan is paid from it.
            am_fee = (amount * am_fee_pct / _HUNDRED).quantize(_MONEY_PLACES, rounding=ROUND_HALF_UP)
            eq -= am_fee
        added = (extra or {}).get(idx, ZERO)
        eq += added
        is_exit = exit_index is not None and idx == exit_index
        fee_paid = ZERO
        for f in funders:
            # The closing month is no loan month: nothing builds up in it
            # (FOLLOWUPS 324 ruling 1), as in the waterfall.
            if f.leftover is not None and idx != closing_index:
                f.interest_owed = leftover_cash_accrue(
                    interest_base(f.issued_in_full, f.cap, f.funded, f.principal_owed),
                    f.interest_owed, f.leftover)
                if f.leftover.fee is not None and f.funded > ZERO:
                    f.fee_owed += f.leftover.fee.due_in_month(
                        f.fee_months, revenue[idx] if revenue and idx < len(revenue) else ZERO)
                    f.fee_months += 1
                # Its own fund pays the interest first, without touching cash.
                from_fund = fund_pays(f.fund_left, f.interest_owed)
                f.interest_owed -= from_fund
                f.fund_left -= from_fund
                f.paid_from_fund += from_fund
        if not is_exit and eq > ZERO:
            # The month's leftover cash, before any loan is paid from it.
            pool_start, taken = eq, ZERO
            for f in funders:
                if f.leftover is None or eq <= ZERO:
                    continue
                paid_i, paid_p = leftover_cash_payment(
                    f.principal_owed, f.interest_owed, eq, f.leftover, pool_start, taken)
                f.interest_owed -= paid_i
                f.principal_owed -= paid_p
                eq -= paid_i + paid_p
                taken += paid_i + paid_p
                f.paid_from_cash += paid_i + paid_p
                if f.fee_owed > ZERO:
                    paid_f = min(
                        f.fee_owed, leftover_cash_budget(eq, f.leftover, pool_start, taken))
                    f.fee_owed -= paid_f
                    eq -= paid_f
                    taken += paid_f
                    fee_paid += paid_f
                    f.fee_paid += paid_f
        if is_exit:
            for f in funders:
                if f.kind == "equity":
                    continue
                if f.leftover is not None:
                    # What is left in its own fund counts against the payoff.
                    owed = f.principal_owed + f.interest_owed
                    credit = fund_pays(f.fund_left, owed)
                    f.fund_left -= credit
                    f.paid_from_fund += credit
                    eq -= (owed - credit) * f.payoff_fraction
                    f.principal_owed = ZERO
                    f.interest_owed = ZERO
                    if f.fee_owed > ZERO and f.leftover.fee is not None:
                        # Fees still owed are settled at the sale only when
                        # they build up; this month's is due either way.
                        eq -= f.fee_owed
                        fee_paid += f.fee_owed
                        f.fee_owed = ZERO
                elif f.funded > ZERO:
                    eq -= f.funded * f.payoff_fraction
        else:
            for f in funders:
                if f.leftover is None:
                    continue
                if not f.leftover.cumulative:
                    f.interest_owed = ZERO   # unpaid interest lapses
                if f.leftover.fee is not None and not f.leftover.fee.cumulative:
                    f.fee_owed = ZERO        # unpaid fee lapses
        out.append(eq)
        if fees is not None:
            fees.append(fee_paid)
        if am_fees is not None:
            am_fees.append(am_fee)
        if parts is not None:
            parts.append((drawn, amount + added + drawn - eq - am_fee))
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
        terms = leftover_cash_terms(src) if vt == "debt" else None
        if terms is not None:
            exit_type = str(((getattr(m, "exit_terms", None) or {}).get("exit_type"))
                            or "full_payoff")
            funders.append(Funder(
                kind="capped", cap=cap, leftover=terms,
                payoff_fraction=Decimal("1") if exit_type in LEFTOVER_REPAID_EXIT_TYPES else ZERO,
                fund_left=fund_paying_interest(src, cap),
                issued_in_full=bool(src.get("reserve_returned_at_payoff")),
            ))
            continue
        funders.append(Funder(
            kind="capped", cap=cap,
            payoff_fraction=payoff_fractions.get(m.id, ZERO),
        ))
    return funders
