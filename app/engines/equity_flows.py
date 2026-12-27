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

Six more, from five real closings' junior papers (FOLLOWUPS 401), each off
by default:

* **several fees behind the loan** (``fee_after`` as a list, paid in order)
  and a **deposit ahead of it** (``deposit_before``, e.g. a capital expense
  account's $50 a unit growing 3%), both from the same share;
* **a target paydown schedule** (``target_balances``): the balance the loan
  should be down to after each payment date; a monthly share of the next
  date's amount is set aside from the loan's share right after its interest,
  carried forward when short, and the balance (and so the interest) drops on
  the date;
* **a current-pay rate** (``current_rate_pct``): cash pays at most this rate
  on principal plus deferred interest; the loan's rate keeps accruing and
  the rest is deferred (paid at the sale);
* **overdue interest at a spread** (``overdue_spread_pct``): unpaid interest
  bears the loan's rate plus the spread;
* **redeemed from surplus** (``redeemed_from_surplus``): what the share has
  left once every loan and fee in the month is paid pays down this loan's
  principal (in stack order), e.g. the excess over a current-pay cap;
* **reserves held with the loan** (``reserves``): their interest earnings
  and their release at payoff are booked in the cash flow
  (``app/engines/cashflow.py``), so they reach this share like rent.

Three more (FOLLOWUPS 405b, Steph 12-27: "Build them as options for how the
deal might work"), each off by default:

* **a fee paid from the owner's part** (a fee's ``from_owner_share``): not
  from the shared slice right behind the loan, but after every junior loan
  and surplus redemption in the month, from whatever cash is left (the
  owner's share), as bond projections often show it (Crenshaw pdf 99);
* **a fee that steps up each calendar year** (a fee's ``steps_on:
  "calendar_year"``): the growth steps each January 1 instead of on the
  loan's anniversary; the first (part) calendar year is year one. The cash
  flow engine writes the loan's first month (``leftover_cash_first_month``,
  "YYYY-MM") from the deal's start date; without a date the fee steps on
  loan anniversaries, as before;
* **reserves counted in the senior coverage** (``reserves.
  counts_in_senior_coverage``): the scheduled loans' coverage figures and
  coverage sizing add the reserves' interest earnings to NOI
  (``app/engines/cashflow.py``).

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
#: Engine output on a junior loan (FOLLOWUPS 405b): its first month, "YYYY-MM",
#: written by the cash flow engine for a fee that steps on calendar years.
FIRST_MONTH_KEY = "leftover_cash_first_month"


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
    #: Paid from the owner's part, after every junior loan in the month,
    #: not from the shared slice behind the loan (FOLLOWUPS 405b).
    from_owner_share: bool = False
    #: The growth steps each January 1, not on the loan's anniversary:
    #: the calendar month (1-12) of the fee's first month, when known.
    calendar_steps: bool = False
    first_calendar_month: int | None = None

    def fee_year(self, months_since_funded: int) -> int:
        """Which year of the fee loan month ``months_since_funded`` (0 = the
        fee's first month) falls in: by the loan's anniversaries, or, with
        ``calendar_steps`` and a known first month, by calendar years (the
        first part year is year 0)."""
        months = max(0, months_since_funded)
        if self.calendar_steps and self.first_calendar_month is not None:
            return (self.first_calendar_month - 1 + months) // 12
        return months // 12

    def due_in_month(self, months_since_funded: int, revenue: Decimal = ZERO) -> Decimal:
        year = self.fee_year(months_since_funded)
        if self.growth_years is not None:
            year = min(year, self.growth_years)
        fixed = _cents(self.annual_amount * (Decimal("1") + self.growth) ** year / _TWELVE)
        return fixed + _cents(max(revenue, ZERO) * self.revenue_share)


@dataclass(frozen=True)
class TargetSchedule:
    """A junior's target paydown (FOLLOWUPS 401): ``balances`` = what the
    loan should owe after each payment date; the dates are loan months
    ``first_month``, ``first_month + every_months``, ... (loan month 1 = its
    first month after funding)."""

    every_months: int
    first_month: int
    balances: tuple[Decimal, ...]

    def date_index(self, month: int) -> int | None:
        """Which payment date loan month ``month`` is, or None."""
        if month < self.first_month or (month - self.first_month) % self.every_months:
            return None
        k = (month - self.first_month) // self.every_months
        return k if k < len(self.balances) else None

    def set_aside_in_month(self, month: int, par: Decimal) -> Decimal:
        """What loan month ``month`` sets aside toward the next date: that
        date's amount (the balance before it less the balance after it)
        spread evenly over the months since the date before, in cents that
        add up to the amount."""
        if month < 1:
            return ZERO
        if month <= self.first_month:
            k, start, length = 0, 0, self.first_month
        else:
            k = -(-(month - self.first_month) // self.every_months)
            start, length = self.first_month + self.every_months * (k - 1), self.every_months
        if k >= len(self.balances):
            return ZERO
        before = par if k == 0 else self.balances[k - 1]
        amount = max(ZERO, before - self.balances[k])
        done = month - start
        return _cents(amount * done / length) - _cents(amount * (done - 1) / length)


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
    #: Fees paid behind the loan after ``fee``, in order (FOLLOWUPS 401).
    more_fees: tuple[LeftoverFee, ...] = ()
    #: A deposit taken from the share ahead of the loan.
    deposit: LeftoverFee | None = None
    #: Balances the loan is paid down to on its payment dates.
    target: TargetSchedule | None = None
    #: The most cash pays a month: this fraction a year on principal plus
    #: deferred interest (None: no cap).
    current_rate: Decimal | None = None
    #: Unpaid interest bears ``annual_rate`` plus this (a fraction).
    overdue_spread: Decimal = ZERO
    #: The share's leftover after every loan and fee pays down principal.
    surplus: bool = False

    @property
    def fees(self) -> tuple[LeftoverFee, ...]:
        """Every fee behind the loan, in the order they are paid."""
        return ((self.fee,) if self.fee is not None else ()) + self.more_fees

    @property
    def owner_fees(self) -> bool:
        """Whether any fee behind the loan is paid from the owner's part."""
        return any(f.from_owner_share for f in self.fees)


def _cents(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def leftover_fee(
    raw: object, default_label: str = "Fee", *, first_calendar_month: int | None = None,
    owner_share_allowed: bool = True,
) -> LeftoverFee | None:
    """Read ``leftover_cash.fee_after`` = ``{"annual_amount", "growth_pct",
    "growth_years", "cumulative", "label", "revenue_pct", "from_owner_share",
    "steps_on"}``; None without a positive amount or percent of income.
    ``first_calendar_month`` = the calendar month of the loan's first month,
    for a fee that steps on calendar years; ``owner_share_allowed`` is
    False for a deposit (always taken ahead of its loan)."""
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
        label=str(raw.get("label") or "").strip()[:120] or default_label,
        revenue_share=share,
        from_owner_share=owner_share_allowed and bool(raw.get("from_owner_share")),
        calendar_steps=str(raw.get("steps_on") or "") == "calendar_year",
        first_calendar_month=first_calendar_month,
    )


def first_calendar_month(source: dict | None) -> int | None:
    """The calendar month (1-12) of a junior loan's first month, as the
    cash flow engine wrote it (``source.leftover_cash_first_month`` =
    "YYYY-MM"); None when unknown."""
    raw = (source or {}).get(FIRST_MONTH_KEY)
    try:
        month = int(str(raw).split("-")[1])
    except (IndexError, ValueError):
        return None
    return month if 1 <= month <= 12 else None


def calendar_step_fees(source: dict | None) -> bool:
    """Whether a loan has a fee or deposit that steps on calendar years."""
    lc = (source or {}).get("leftover_cash")
    if not isinstance(lc, dict):
        return False
    raws = [*fee_after_raw(lc), lc.get("deposit_before")]
    return any(isinstance(r, dict) and str(r.get("steps_on") or "") == "calendar_year" for r in raws)


def fee_after_raw(lc: object) -> list[dict]:
    """The fees behind a loan as stored (``leftover_cash.fee_after``: one
    dict, or a list of them paid in order), dicts only."""
    raw = (lc or {}).get("fee_after") if isinstance(lc, dict) else None
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return [f for f in raw if isinstance(f, dict)]
    return []


def _fraction(raw: object, *, hi: Decimal = Decimal("1")) -> Decimal | None:
    """A percent setting as a fraction in [0, ``hi``]; None when blank or bad."""
    if raw in (None, ""):
        return None
    try:
        value = Decimal(str(raw)) / _HUNDRED
    except (ArithmeticError, ValueError):
        return None
    if not value.is_finite():
        return None
    return min(max(value, ZERO), hi)


def target_schedule(raw: object) -> TargetSchedule | None:
    """Read ``leftover_cash.target_balances`` = ``{"balances": [...],
    "every_months" (default 6), "first_month" (default every_months)}``;
    None without a balance."""
    if not isinstance(raw, dict):
        return None
    try:
        every_raw = raw.get("every_months")
        every = int(Decimal(str(every_raw))) if every_raw not in (None, "") else 6
        first_raw = raw.get("first_month")
        first = int(Decimal(str(first_raw))) if first_raw not in (None, "") else every
        balances = tuple(Decimal(str(b)) for b in (raw.get("balances") or []))
    except (ArithmeticError, ValueError, TypeError):
        return None
    if not balances or not all(b.is_finite() and b >= ZERO for b in balances):
        return None
    if not (1 <= every <= 12) or first < 1:
        return None
    return TargetSchedule(every_months=every, first_month=first, balances=balances)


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
    month0 = first_calendar_month(src)
    fees = [f for f in (leftover_fee(raw, first_calendar_month=month0) for raw in fee_after_raw(lc))
            if f is not None]
    return LeftoverCashTerms(
        annual_rate=max(rate, ZERO),
        share=min(max(share, ZERO), Decimal("1")),
        compounds=bool(lc.get("compounds")),
        pool=str(lc.get("share_of") or "") == "pool",
        interest_only=str(lc.get("pays") or "") == "interest",
        cumulative=lc.get("cumulative") is not False,
        fee=fees[0] if fees else None,
        more_fees=tuple(fees[1:]),
        deposit=leftover_fee(lc.get("deposit_before"), "Deposit", first_calendar_month=month0,
                             owner_share_allowed=False),
        target=target_schedule(lc.get("target_balances")),
        current_rate=_fraction(lc.get("current_rate_pct")),
        overdue_spread=_fraction(lc.get("overdue_spread_pct"), hi=Decimal("0.25")) or ZERO,
        surplus=bool(lc.get("redeemed_from_surplus")),
    )


@dataclass(frozen=True)
class HeldReserves:
    """Reserves held with a junior loan (FOLLOWUPS 401): ``amount`` dollars
    (raised at closing as ordinary cost lines) earning ``earnings_rate`` a
    year (a fraction) until the loan is paid off, and, when
    ``released_at_payoff``, coming back then."""

    amount: Decimal
    earnings_rate: Decimal = ZERO
    released_at_payoff: bool = False
    #: The scheduled loans' coverage counts the earnings (FOLLOWUPS 405b).
    counts_in_coverage: bool = False


def held_reserves(source: dict | None) -> HeldReserves | None:
    """Read ``leftover_cash.reserves`` = ``{"amount", "earnings_rate_pct",
    "released_at_payoff", "counts_in_senior_coverage"}`` on a loan paid from
    leftover cash; None when it has no amount, or neither earns nor comes
    back."""
    if leftover_cash_terms(source) is None:
        return None
    raw = ((source or {}).get("leftover_cash") or {}).get("reserves")
    if not isinstance(raw, dict):
        return None
    try:
        amount = Decimal(str(raw.get("amount") or 0))
    except (ArithmeticError, ValueError):
        return None
    rate = _fraction(raw.get("earnings_rate_pct"), hi=Decimal("0.25")) or ZERO
    released = bool(raw.get("released_at_payoff"))
    if not amount.is_finite() or amount <= ZERO or (rate <= ZERO and not released):
        return None
    return HeldReserves(amount=amount, earnings_rate=rate, released_at_payoff=released,
                        counts_in_coverage=bool(raw.get("counts_in_senior_coverage")) and rate > ZERO)


def leftover_cash_accrue(
    principal: Decimal, interest: Decimal, terms: LeftoverCashTerms,
) -> Decimal:
    """Unpaid interest after one more month. With ``overdue_spread`` the
    unpaid interest bears the loan's rate plus the spread (compounding or
    not); without it, the loan's rate when ``compounds``."""
    if terms.overdue_spread > ZERO:
        overdue = max(interest, ZERO)
        if principal <= ZERO and overdue <= ZERO:
            return interest
        return _cents(interest + principal * terms.annual_rate / _TWELVE
                      + overdue * (terms.annual_rate + terms.overdue_spread) / _TWELVE)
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
class JuniorBook:
    """What a leftover-cash loan's fees, deposit and paydown schedule owe
    as the months go by, kept the same way by the waterfall
    (``ModuleState.book``) and the equity series (``Funder.book``)."""

    #: Unpaid amount of each fee behind the loan, in ``terms.fees`` order.
    fees_owed: list[Decimal] = field(default_factory=list)
    deposit_owed: Decimal = ZERO
    #: Months since the loan funded (the fees' and the schedule's clock).
    months: int = 0
    #: Set aside toward the next target date and not yet paid.
    target_due: Decimal = ZERO
    #: Paid toward the next target date: still bears interest until then.
    target_pending: Decimal = ZERO
    #: What cash may still pay this month under a current-pay rate.
    current_left: Decimal | None = None

    @property
    def fees_total(self) -> Decimal:
        return sum(self.fees_owed, ZERO)


@dataclass(frozen=True)
class JuniorPayment:
    """One month's payments for a leftover-cash loan, in the order made:
    the deposit ahead of it, its interest, its principal (``target`` of it
    toward the paydown schedule), then each fee behind it."""

    deposit: Decimal = ZERO
    interest: Decimal = ZERO
    principal: Decimal = ZERO
    target: Decimal = ZERO
    fees: tuple[Decimal, ...] = ()

    @property
    def to_loan(self) -> Decimal:
        return self.interest + self.principal

    @property
    def fee_total(self) -> Decimal:
        return sum(self.fees, ZERO)

    @property
    def total(self) -> Decimal:
        return self.deposit + self.to_loan + self.fee_total


def junior_accrue(
    book: JuniorBook, terms: LeftoverCashTerms, *, par: Decimal, base: Decimal,
    interest: Decimal, revenue: Decimal = ZERO, funded: bool = True,
) -> Decimal:
    """One more month on a leftover-cash loan: returns the unpaid interest
    after it, and puts this month's fees, deposit and paydown set-aside on
    ``book`` (from the month the loan funds). ``base`` = the principal the
    loan is charged interest on (``interest_base``); principal paid toward
    a target date still bears interest until the date."""
    base = base + book.target_pending
    if terms.current_rate is not None:
        # On principal plus the interest deferred before this month.
        book.current_left = _cents(max(ZERO, base + interest) * terms.current_rate / _TWELVE)
    out = leftover_cash_accrue(base, interest, terms)
    if funded:
        fees = terms.fees
        if len(book.fees_owed) < len(fees):
            book.fees_owed.extend([ZERO] * (len(fees) - len(book.fees_owed)))
        for k, fee in enumerate(fees):
            book.fees_owed[k] += fee.due_in_month(book.months, revenue)
        if terms.deposit is not None:
            book.deposit_owed += terms.deposit.due_in_month(book.months, revenue)
        book.months += 1
        if terms.target is not None:
            book.target_due += terms.target.set_aside_in_month(book.months, par)
    return out


def junior_pay(
    book: JuniorBook, terms: LeftoverCashTerms, *, principal: Decimal, interest: Decimal,
    cash: Decimal, pool_start: Decimal | None = None, taken: Decimal = ZERO,
) -> JuniorPayment:
    """One month's payments before the sale out of ``cash``, each within
    the loan's share (``leftover_cash_budget``): the deposit ahead of the
    loan; then the loan's own budget, worked out once, pays its interest
    (no more than ``book.current_left`` under a current-pay rate), what the
    paydown schedule has set aside, and principal unless the loan pays
    interest only or at a current rate; then each fee in order. Updates
    ``book``; the caller applies the interest and principal."""
    if cash <= ZERO:
        return JuniorPayment(fees=tuple(ZERO for _ in book.fees_owed))
    spent = ZERO

    def budget() -> Decimal:
        return leftover_cash_budget(cash - spent, terms, pool_start, taken + spent)

    deposit = min(book.deposit_owed, budget()) if book.deposit_owed > ZERO else ZERO
    book.deposit_owed -= deposit
    spent += deposit
    room = budget()
    limit = interest if book.current_left is None else min(interest, book.current_left)
    to_interest = max(ZERO, min(room, limit))
    room -= to_interest
    if book.current_left is not None:
        book.current_left -= to_interest
    to_target = max(ZERO, min(room, book.target_due, principal))
    room -= to_target
    book.target_due -= to_target
    book.target_pending += to_target
    to_principal = to_target
    if not terms.interest_only and terms.current_rate is None:
        to_principal += max(ZERO, min(room, principal - to_target))
    spent += to_interest + to_principal
    fees = []
    behind = terms.fees
    for k, owed in enumerate(book.fees_owed):
        # A fee paid from the owner's part waits for ``junior_owner_fees``.
        from_owner = k < len(behind) and behind[k].from_owner_share
        paid = min(owed, budget()) if owed > ZERO and not from_owner else ZERO
        book.fees_owed[k] -= paid
        spent += paid
        fees.append(paid)
    return JuniorPayment(deposit=deposit, interest=to_interest, principal=to_principal,
                         target=to_target, fees=tuple(fees))


def junior_owner_fees(
    book: JuniorBook, terms: LeftoverCashTerms, cash: Decimal,
) -> tuple[Decimal, ...]:
    """The fees behind a loan paid from the owner's part (FOLLOWUPS
    405b), before the sale: after every junior loan and surplus redemption
    in the month, each in order out of ``cash`` (what is left), with no
    share limit. One amount per fee (0 for the others); updates ``book``."""
    out: list[Decimal] = []
    behind = terms.fees
    left = max(cash, ZERO)
    for k, owed in enumerate(book.fees_owed):
        if k < len(behind) and behind[k].from_owner_share and owed > ZERO and left > ZERO:
            paid = min(owed, left)
            book.fees_owed[k] -= paid
            left -= paid
            out.append(paid)
        else:
            out.append(ZERO)
    return tuple(out)


def surplus_redemption(
    terms: LeftoverCashTerms, principal: Decimal, cash: Decimal,
    pool_start: Decimal | None = None, taken: Decimal = ZERO,
) -> Decimal:
    """Principal a loan marked ``redeemed_from_surplus`` is paid from what
    its share has left once every loan and fee in the month is paid."""
    if not terms.surplus or principal <= ZERO:
        return ZERO
    return min(principal, leftover_cash_budget(cash, terms, pool_start, taken))


def junior_month_end(book: JuniorBook, terms: LeftoverCashTerms) -> None:
    """End of a month before the sale: fees and a deposit that do not
    build up lapse; on a target date the principal paid toward it stops
    bearing interest; the current-pay room resets."""
    for k, fee in enumerate(terms.fees):
        if k < len(book.fees_owed) and not fee.cumulative:
            book.fees_owed[k] = ZERO
    if terms.deposit is not None and not terms.deposit.cumulative:
        book.deposit_owed = ZERO
    if terms.target is not None and terms.target.date_index(book.months) is not None:
        book.target_pending = ZERO
    book.current_left = None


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
    # The fees, deposit and paydown schedule behind the loan.
    book: JuniorBook = field(default_factory=JuniorBook)
    # Running totals paid from leftover cash before the sale.
    paid_from_cash: Decimal = field(default=ZERO)
    fee_paid: Decimal = field(default=ZERO)
    # The loan's own fund that pays its interest (reserve_fund.pays_interest):
    # what is left in it, and what it has paid.
    fund_left: Decimal = field(default=ZERO)
    paid_from_fund: Decimal = field(default=ZERO)
    # Bonds issued in full at closing: interest runs on the whole amount.
    issued_in_full: bool = False

    @property
    def fee_owed(self) -> Decimal:
        """What the fees behind the loan are owed, all together."""
        return self.book.fees_total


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
    ``repaid``; a deposit taken ahead of a loan counts here too). ``revenue``,
    when given, is each period's income, for a fee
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
                f.interest_owed = junior_accrue(
                    f.book, f.leftover, par=f.cap,
                    base=interest_base(f.issued_in_full, f.cap, f.funded, f.principal_owed),
                    interest=f.interest_owed,
                    revenue=revenue[idx] if revenue and idx < len(revenue) else ZERO,
                    funded=f.funded > ZERO)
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
                pay = junior_pay(f.book, f.leftover, principal=f.principal_owed,
                                 interest=f.interest_owed, cash=eq, pool_start=pool_start,
                                 taken=taken)
                f.interest_owed -= pay.interest
                f.principal_owed -= pay.principal
                eq -= pay.total
                taken += pay.total
                f.paid_from_cash += pay.to_loan
                # The deposit ahead and the fees behind leave the cash too.
                fee_paid += pay.deposit + pay.fee_total
                f.fee_paid += pay.fee_total
            # What the share has left redeems the loans marked for it.
            for f in funders:
                if f.leftover is None or eq <= ZERO:
                    continue
                extra = surplus_redemption(f.leftover, f.principal_owed, eq, pool_start, taken)
                if extra > ZERO:
                    f.principal_owed -= extra
                    eq -= extra
                    taken += extra
                    f.paid_from_cash += extra
            # Then the fees paid from the owner's part (FOLLOWUPS 405b).
            for f in funders:
                if f.leftover is None or eq <= ZERO or not f.leftover.owner_fees:
                    continue
                paid = sum(junior_owner_fees(f.book, f.leftover, eq), ZERO)
                eq -= paid
                fee_paid += paid
                f.fee_paid += paid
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
                    if f.book.fees_total > ZERO:
                        # Fees still owed are settled at the sale only when
                        # they build up; this month's is due either way.
                        eq -= f.book.fees_total
                        fee_paid += f.book.fees_total
                        f.book.fees_owed = [ZERO] * len(f.book.fees_owed)
                    # A deposit still owed is not taken at the sale.
                    f.book.deposit_owed = ZERO
                elif f.funded > ZERO:
                    eq -= f.funded * f.payoff_fraction
        else:
            for f in funders:
                if f.leftover is None:
                    continue
                if not f.leftover.cumulative:
                    f.interest_owed = ZERO   # unpaid interest lapses
                junior_month_end(f.book, f.leftover)   # unpaid fees lapse, dates pass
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
