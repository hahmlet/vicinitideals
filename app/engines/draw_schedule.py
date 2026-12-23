"""Construction draw schedule engine.

Models Sources as a Gantt of funding periods tied to deal milestones.
Each source draws every N months; each draw auto-sizes to cover:
  1. Uses (costs) falling in that draw window
  2. Carry (interest on cumulative outstanding balance for that period)
     — solved self-referentially so the draw itself is fully funded
  3. Minimum cash reserve floor (construction or operational)

When a source's active period ends, the next source's opening draw
includes the payoff of the prior source's outstanding balance.

Loans that close together (a stack: senior, taxable, mezzanine, subordinate
all funded at closing) are marked ``funds_alongside``. They fund side by side
instead: each draws at most its fixed Sources & Uses amount against the Uses
as they fall, in stack order, and none pays off another. Without this every
later loan of the stack was read as a takeout of the one before it, and the
stack's debt came out as a running sum many times the real amount.

Draw self-referential formula (debt sources):
  D = (uses + B × (F-1)) / (2 - F)   where F = (1 + r)^n
  Compound interest version via period_engine.compound_draw_sizing().
  For monthly draws (n=1) this is identical to the classic simple-interest form.
  Carry = (B + D) × (F - 1).

After calculating draws, a month-by-month simulation validates that the
cash balance never drops below the configured reserve. Violations are
reported on the DrawSchedule; the schedule is flagged invalid.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from app.engines.period_engine import compound_draw_sizing


# ---------------------------------------------------------------------------
# Input dataclasses
# ---------------------------------------------------------------------------

@dataclass
class DealMilestone:
    """A named event on the deal timeline."""
    key: str            # e.g. "offer_made", "close", "co"
    label: str          # display name
    date: datetime      # must be set before passing to calculator


@dataclass
class UseLineItem:
    """A cost item in the Sources & Uses, tied to a milestone."""
    key: str
    label: str
    category: Literal[
        "land", "closing_costs", "hard_costs", "soft_costs",
        "contingency", "fees", "reserves", "other"
    ]
    total_amount: Decimal
    milestone_key: str   # cost is incurred at/after this milestone
    spread_months: int = 1  # fallback: distribute evenly across this many months
    spread_to_date: datetime | None = None  # if set, use day-level spreading from milestone.date to this date
    # True for a reserve kept in the bank (the Operating Reserve, raised at
    # closing in Sources & Uses): the cash balance counts it as held from the
    # first draw, so the operating floor it sets is met by the reserve itself
    # (FOLLOWUPS 341). Draws and the Uses paid each month are unchanged (the
    # bank-account proof reads those and counts the reserve as opening cash
    # itself). Ignored when a lone first loan's draw already carries the
    # reserve floor as its buffer.
    held: bool = False


@dataclass
class SourceDef:
    """A funding source with a draw schedule.

    Draws are auto-sized using the self-referential formula so the draw
    fully covers uses + carry (including carry on the draw itself).
    total_commitment=None means auto-calculated from the draw schedule.

    Routing — single_draw sources (grants/equity) allocate up to
    total_commitment against uses whose category is in
    eligible_use_categories. Lower stack_position fills first; remainder
    cascades to higher positions. Sequentially-drawn debt sources still
    process in Gantt start order and inherit uses left after single_draw
    allocations. eligible_use_categories empty = any category.
    """
    key: str
    label: str
    source_type: Literal["equity", "debt"]
    draw_every_n_months: int            # draw frequency; 1 = monthly
    annual_interest_rate: Decimal       # 0.0 for equity
    active_from_milestone: str          # source activates at this milestone
    active_to_milestone: str            # source is repaid/closed at this milestone
    active_from_offset_days: int = 0    # offset from milestone date (e.g. +30)
    active_to_offset_days: int = 0      # offset from milestone date
    total_commitment: Decimal | None = None  # None = auto-sized; required for single_draw
    # Non-exit-vehicle sources (grants, equity, tax credits, owner_investment)
    # fund as a single lump-sum draw at `active_from` and have no repayment
    # cadence.  When True, the engine emits exactly one DrawEvent regardless
    # of the milestone window.
    single_draw: bool = False
    stack_position: int = 0             # routing priority; lower fills first
    eligible_use_categories: list[str] = field(default_factory=list)  # empty = any
    # True when the loan's construction-period interest is pre-funded by a
    # separate Interest Reserve UseLine (carry_type=="interest_reserve" on
    # the underlying CapitalModule). In that mode the IR pool drains
    # monthly to pay the lender, so the draw must NOT self-capitalize
    # carry on top of the uses_in_window — otherwise the engine double-
    # counts interest (once via the IR UseLine, again via the self-
    # referential carry term). With funded_carry=True, each draw funds
    # only uses + payoff; carry_cost is recorded as 0.
    funded_carry: bool = False
    # True for a debt source that closes together with other debt sources
    # (same start month) and funds side by side with them, not as a takeout.
    # Such a source draws at most total_commitment (its Sources & Uses amount,
    # sized by the cash-flow engine) against the Uses as they fall in its
    # window, in stack_position order within its group; it capitalizes no
    # carry (its interest is paid as it falls due, in the cash flow). The
    # group's first draw takes out any loan outstanding before it. A member
    # with total_commitment=None is the group's gap filler: it draws last,
    # whatever the capped members leave (nothing, once Sources & Uses
    # balance; the rest of the Uses before the first Calculate has sized
    # the stack).
    funds_alongside: bool = False


@dataclass
class DrawScheduleConfig:
    """Reserve floors used to validate the cash balance simulation."""
    min_reserve_construction: Decimal = Decimal("0")  # cash floor during construction
    min_reserve_operational: Decimal = Decimal("0")   # cash floor during operations
    # Milestone key that marks the transition from construction to operational
    operational_start_milestone: str = "co"
    # Milestone key marking the end of lease-up (start of stabilized ops). The
    # bank-account proof window is Close → stabilization_start_milestone.
    stabilization_start_milestone: str = "operation_stabilized"


@dataclass
class OperatingMonth:
    """One month of operating cash activity (lease-up + stabilized).

    Supplied by the caller (cashflow.py) from already-computed monthly
    streams. The bank-account simulation adds income, subtracts opex
    and perm DS to the running cash balance for every month at or
    after operational_start_milestone.
    """
    date: datetime
    income: Decimal = Decimal("0")     # gross collected income this month
    opex: Decimal = Decimal("0")       # operating expense this month
    perm_ds: Decimal = Decimal("0")    # perm-loan debt service this month


@dataclass
class DrawScheduleInputs:
    """Full input set for the draw schedule calculator."""
    milestones: list[DealMilestone]     # ordered chronologically
    uses: list[UseLineItem]
    sources: list[SourceDef]            # ordered by start milestone (Gantt order)
    config: DrawScheduleConfig = field(default_factory=DrawScheduleConfig)
    # Pre-funded reserves seeded into the bank account at the first draw
    # (Close). When provided, simulation starts cash_balance at this value
    # so the OR/IR/LUR pools are visible in MonthlyCashFlow output.
    opening_cash_balance: Decimal = Decimal("0")
    # Operating cash flows during lease-up + stabilized (post-CO). Empty
    # list means no operating phase modeled; the simulation collapses to
    # the construction-only behavior.
    monthly_operating: list[OperatingMonth] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Output dataclasses
# ---------------------------------------------------------------------------

@dataclass
class DrawEvent:
    """A single draw from one source."""
    source_key: str
    source_label: str
    draw_number: int                    # 1-based within this source
    draw_date: datetime

    uses_funded: Decimal                # cost Uses covered by this draw
    prior_source_payoff: Decimal        # payoff of the previous source (first draw only)
    carry_cost: Decimal                 # interest on full outstanding balance this period
    total_draw: Decimal                 # = uses_funded + prior_source_payoff + carry_cost

    balance_before: Decimal             # outstanding balance entering this period
    balance_after: Decimal              # balance after this draw


@dataclass
class MonthlyCashFlow:
    """One month in the intra-period cash simulation."""
    date: datetime
    draw_received: Decimal      # draw received this month (at draw dates only)
    uses_paid: Decimal          # costs paid out this month
    interest_paid: Decimal      # interest on outstanding balance
    net: Decimal                # draw_received - uses_paid - interest_paid
    cash_balance: Decimal       # cumulative running balance (+ reserve_held)
    required_reserve: Decimal   # floor that applies this month
    is_violation: bool          # True if cash_balance < required_reserve
    reserve_held: Decimal = Decimal("0")  # held reserves in cash_balance (UseLineItem.held)


@dataclass
class BalanceViolation:
    """A month where cash balance fell below the required reserve."""
    date: datetime
    cash_balance: Decimal
    required_reserve: Decimal
    shortfall: Decimal          # required_reserve - cash_balance
    phase: str                  # "construction" or "operational"


@dataclass
class SourceSummary:
    """Aggregate stats for one source."""
    source_key: str
    source_label: str
    source_type: str
    active_from: datetime
    active_to: datetime
    total_drawn: Decimal
    total_carry_cost: Decimal
    total_commitment: Decimal           # user-set or auto-calculated
    draw_count: int


@dataclass
class UsesSummary:
    """Aggregate by category for the traditional S&U table."""
    category: str
    total_amount: Decimal


@dataclass
class DrawSchedule:
    """Full output of the draw schedule calculator."""
    events: list[DrawEvent]                     # all draws, chronological
    by_source: dict[str, list[DrawEvent]]       # source_key → draws
    monthly_cash_flows: list[MonthlyCashFlow]   # month-by-month simulation
    source_summaries: list[SourceSummary]
    uses_by_category: list[UsesSummary]

    total_uses: Decimal
    total_carry_cost: Decimal
    total_sources_required: Decimal             # total of all draws

    total_equity: Decimal
    total_debt: Decimal

    violations: list[BalanceViolation]          # months below reserve floor
    is_valid: bool                              # True if no violations


# ---------------------------------------------------------------------------
# Calculator
# ---------------------------------------------------------------------------

class DrawScheduleCalculator:
    """Compute draw schedule from milestones, uses, and source definitions."""

    def __init__(self, inputs: DrawScheduleInputs):
        self.inputs = inputs
        self._milestone_map: dict[str, DealMilestone] = {
            m.key: m for m in inputs.milestones
        }

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def calculate(self) -> DrawSchedule:
        # 1. Build category-aware monthly Use cash flows for routing
        monthly_uses_by_cat = self._spread_uses_by_category()

        # 2. Determine the initial reserve buffer the first draw must cover.
        #    The construction reserve floor must be funded from the very first draw.
        config = self.inputs.config
        initial_reserve = max(
            config.min_reserve_construction,
            config.min_reserve_operational,
        )

        all_events: list[DrawEvent] = []

        # 3. Allocate single_draw sources first (grants, equity, tax credits).
        #    Routed in stack_position order so senior grants/equity fill before
        #    junior tranches; each source allocates up to total_commitment
        #    against uses matching eligible_use_categories (empty = any),
        #    front-loaded by date. Allocations are subtracted from
        #    monthly_uses_by_cat so the debt pass sees only the residual uses.
        single_draw_sources = sorted(
            [s for s in self.inputs.sources if s.single_draw],
            key=lambda s: (s.stack_position, s.key),
        )
        for source in single_draw_sources:
            allocated, draw_date = self._allocate_single_draw(source, monthly_uses_by_cat)
            if allocated <= 0 or draw_date is None:
                continue
            all_events.append(DrawEvent(
                source_key=source.key,
                source_label=source.label,
                draw_number=1,
                draw_date=draw_date,
                uses_funded=allocated,
                prior_source_payoff=Decimal("0"),
                carry_cost=Decimal("0"),
                total_draw=allocated,
                balance_before=Decimal("0"),
                balance_after=Decimal("0"),
            ))

        # 4. Flatten reduced uses for the sequential debt pass
        monthly_uses = self._flatten_by_category(monthly_uses_by_cat)

        # 5. Sequential debt loop on the residual uses (existing algorithm).
        #    A run of funds_alongside sources starting in the same month is
        #    one group: it draws its fixed amounts side by side (step 5a) and
        #    hands its outstanding balance on as the next takeout's payoff.
        #    Groups consume the Uses they fund from ``residual_uses`` so a
        #    later source does not fund them again; ``monthly_uses`` (what is
        #    paid out each month) stays whole for the cash simulation.
        residual_uses = dict(monthly_uses)
        debt_sources = [s for s in self.inputs.sources if not s.single_draw]
        prior_balance = Decimal("0")
        is_first_debt_source = True
        i = 0
        while i < len(debt_sources):
            source = debt_sources[i]
            if source.funds_alongside:
                group_start = self._source_start(source)
                j = i + 1
                while (
                    j < len(debt_sources)
                    and debt_sources[j].funds_alongside
                    and self._source_start(debt_sources[j]) == group_start
                ):
                    j += 1
                group_events, prior_balance = self._calc_alongside_group(
                    debt_sources[i:j], residual_uses, prior_balance,
                )
                all_events.extend(group_events)
                is_first_debt_source = False
                i = j
                continue
            reserve_buffer = initial_reserve if is_first_debt_source else Decimal("0")
            source_events, new_balance = self._calc_source_draws(
                source, residual_uses, prior_balance, reserve_buffer=reserve_buffer,
            )
            all_events.extend(source_events)
            is_first_debt_source = False
            prior_balance = new_balance  # debt-only by construction
            i += 1

        # 6. Sort chronologically
        all_events.sort(key=lambda e: (e.draw_date, e.source_key))

        # 7. Month-by-month cash simulation + reserve check. Without a
        #    buffer from a lone first loan, held reserves are the cash that
        #    keeps the floor.
        _debt = [s for s in self.inputs.sources if not s.single_draw]
        buffer_drawn = bool(_debt) and not _debt[0].funds_alongside and initial_reserve > 0
        held = Decimal("0") if buffer_drawn else sum(
            (u.total_amount for u in self.inputs.uses if u.held), Decimal("0"))
        monthly_cash_flows, violations = self._simulate_cash_balance(
            all_events, monthly_uses, held=held,
        )

        # 8. Aggregate summaries
        return self._build_summary(all_events, monthly_cash_flows, violations)

    # ------------------------------------------------------------------
    # Internal: spread Uses into monthly buckets
    # ------------------------------------------------------------------

    def _spread_uses(self) -> dict[datetime, Decimal]:
        """Return {month_date: amount} flattened across all categories."""
        return self._flatten_by_category(self._spread_uses_by_category())

    def _spread_uses_by_category(self) -> dict[datetime, dict[str, Decimal]]:
        """Return {month_date: {category: amount}} for routing-aware allocation.

        When spread_to_date is set, uses day-level precision:
          daily_cost = total / total_days
          each month bucket gets daily_cost × days_in_that_month_within_range
        Otherwise falls back to equal monthly amounts via spread_months.
        """
        monthly: dict[datetime, dict[str, Decimal]] = {}

        def _add(bucket: datetime, category: str, amount: Decimal) -> None:
            slot = monthly.setdefault(bucket, {})
            slot[category] = slot.get(category, Decimal("0")) + amount

        for use in self.inputs.uses:
            milestone = self._milestone_map.get(use.milestone_key)
            if not milestone:
                continue
            cat = use.category

            if use.spread_to_date is not None and use.spread_to_date > milestone.date:
                from_dt: datetime = milestone.date
                to_dt: datetime = use.spread_to_date
                total_days = (to_dt - from_dt).days
                if total_days <= 0:
                    total_days = 1
                daily_amount = use.total_amount / Decimal(total_days)

                cur = from_dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                end_month = to_dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                while cur <= end_month:
                    days_in_month = calendar.monthrange(cur.year, cur.month)[1]
                    month_end_dt = cur.replace(day=days_in_month)
                    range_start = max(cur, from_dt)
                    range_end = min(month_end_dt, to_dt)
                    days_active = max(0, (range_end - range_start).days)
                    if days_active > 0:
                        _add(cur, cat, daily_amount * Decimal(days_active))
                    if cur.month == 12:
                        cur = cur.replace(year=cur.year + 1, month=1)
                    else:
                        cur = cur.replace(month=cur.month + 1)
            else:
                months = max(1, use.spread_months)
                monthly_amount = use.total_amount / Decimal(months)
                for m in range(months):
                    bucket = _month_start(_add_months(milestone.date, m))
                    _add(bucket, cat, monthly_amount)

        return monthly

    def _flatten_by_category(
        self, by_cat: dict[datetime, dict[str, Decimal]]
    ) -> dict[datetime, Decimal]:
        """Collapse a category-aware spread back to {month: total}."""
        return {month: sum(buckets.values()) for month, buckets in by_cat.items()}

    def _allocate_single_draw(
        self,
        source: SourceDef,
        monthly_uses_by_cat: dict[datetime, dict[str, Decimal]],
    ) -> tuple[Decimal, datetime | None]:
        """Allocate this single_draw source's commitment against eligible Uses.

        Walks months in chronological order, consuming amounts from each
        eligible category bucket until either the source's total_commitment
        cap is reached or no eligible uses remain. Mutates monthly_uses_by_cat
        in place (subtracts the allocated amounts).

        Returns (allocated_amount, activation_date). Activation date is the
        source's `active_from_milestone` + offset; falls back to the first
        eligible month if that milestone is undated. Returns (0, None) if no
        allocation possible.
        """
        cap = source.total_commitment
        if cap is None or cap <= 0:
            return Decimal("0"), None

        eligible_cats = set(source.eligible_use_categories or [])

        def _is_eligible(category: str) -> bool:
            return not eligible_cats or category in eligible_cats

        allocated = Decimal("0")
        remaining = cap
        for month in sorted(monthly_uses_by_cat.keys()):
            if remaining <= 0:
                break
            slot = monthly_uses_by_cat[month]
            for cat in list(slot.keys()):
                if not _is_eligible(cat):
                    continue
                available = slot[cat]
                if available <= 0:
                    continue
                take = min(available, remaining)
                slot[cat] = available - take
                allocated += take
                remaining -= take
                if remaining <= 0:
                    break

        if allocated <= 0:
            return Decimal("0"), None

        from_milestone = self._milestone_map.get(source.active_from_milestone)
        if from_milestone:
            activation = _month_start(from_milestone.date + timedelta(days=source.active_from_offset_days))
        else:
            activation = min(monthly_uses_by_cat.keys())
        return allocated, activation

    # ------------------------------------------------------------------
    # Internal: a stack of loans closing together (funds_alongside)
    # ------------------------------------------------------------------

    def _source_start(self, source: SourceDef) -> datetime | None:
        """First-of-month start of a source's window, or None if undated."""
        m = self._milestone_map.get(source.active_from_milestone)
        if m is None:
            return None
        return _month_start(m.date + timedelta(days=source.active_from_offset_days))

    def _source_end(self, source: SourceDef) -> datetime | None:
        """First-of-month end of a source's window, or None if undated."""
        m = self._milestone_map.get(source.active_to_milestone)
        if m is None:
            return None
        return _month_start(m.date + timedelta(days=source.active_to_offset_days))

    def _calc_alongside_group(
        self,
        group: list[SourceDef],
        residual_uses: dict[datetime, Decimal],
        prior_outstanding: Decimal,
    ) -> tuple[list[DrawEvent], Decimal]:
        """Draw a group of loans that close together, side by side.

        Each loan's draws are capped at its total_commitment (its Sources &
        Uses amount); a loan with none is the gap filler and draws last,
        uncapped. In stack_position order the group first takes out any
        loan outstanding before it (at the group's start month), then funds
        the Uses month by month within each loan's own window. No carry is
        capitalized. Mutates ``residual_uses`` (subtracts what it funds).

        Returns (events, group outstanding balance after its draws).
        """
        # Capped members in stack order, then any gap filler (uncapped).
        ordered = sorted(
            group, key=lambda s: (s.total_commitment is None, s.stack_position, s.key)
        )
        remaining: dict[str, Decimal | None] = {
            s.key: None if s.total_commitment is None else max(Decimal("0"), s.total_commitment)
            for s in ordered
        }

        def _take(key: str, want: Decimal) -> Decimal:
            room = remaining[key]
            take = want if room is None else min(want, room)
            if take > 0 and room is not None:
                remaining[key] = room - take
            return take
        windows: dict[str, tuple[datetime | None, datetime | None]] = {
            s.key: (self._source_start(s), self._source_end(s)) for s in ordered
        }
        # (source_key, month) -> [uses_funded, payoff]
        draws: dict[tuple[str, datetime], list[Decimal]] = {}

        group_start = windows[ordered[0].key][0]
        payoff_left = prior_outstanding
        if payoff_left > 0 and group_start is not None:
            for s in ordered:
                take = _take(s.key, payoff_left)
                if take <= 0:
                    continue
                draws.setdefault((s.key, group_start), [Decimal("0"), Decimal("0")])[1] += take
                payoff_left -= take
                if payoff_left <= 0:
                    break

        for month in sorted(residual_uses.keys()):
            need = residual_uses[month]
            if need <= 0:
                continue
            for s in ordered:
                start, end = windows[s.key]
                if start is None or end is None or not (start <= month <= end):
                    continue
                take = _take(s.key, need)
                if take <= 0:
                    continue
                draws.setdefault((s.key, month), [Decimal("0"), Decimal("0")])[0] += take
                need -= take
                if need <= 0:
                    break
            residual_uses[month] = need

        events: list[DrawEvent] = []
        group_balance = Decimal("0")
        for s in ordered:
            balance = Decimal("0")
            months = sorted(m for (k, m) in draws if k == s.key)
            for n, month in enumerate(months, start=1):
                uses_funded, payoff = draws[(s.key, month)]
                total = uses_funded + payoff
                events.append(DrawEvent(
                    source_key=s.key,
                    source_label=s.label,
                    draw_number=n,
                    draw_date=month,
                    uses_funded=uses_funded,
                    prior_source_payoff=payoff,
                    carry_cost=Decimal("0"),
                    total_draw=total,
                    balance_before=balance,
                    balance_after=balance + total,
                ))
                balance += total
            group_balance += balance
        return events, group_balance

    # ------------------------------------------------------------------
    # Internal: generate draws for one source
    # ------------------------------------------------------------------

    def _calc_source_draws(
        self,
        source: SourceDef,
        monthly_uses: dict[datetime, Decimal],
        prior_outstanding: Decimal,
        reserve_buffer: Decimal = Decimal("0"),
    ) -> tuple[list[DrawEvent], Decimal]:
        """
        Generate draw events for a source using the self-referential formula.

        For debt: D = (uses + B × r × n) / (1 - r × n)
        This ensures the draw fully covers carry on its own balance.

        reserve_buffer: extra amount added to the first draw to maintain the
        cash reserve floor (only non-zero for the first source).

        Returns (events, ending_balance) — ending balance is passed to next source.
        """
        from_milestone = self._milestone_map.get(source.active_from_milestone)
        to_milestone = self._milestone_map.get(source.active_to_milestone)
        if not from_milestone or not to_milestone:
            return [], prior_outstanding

        start_date = _month_start(from_milestone.date + timedelta(days=source.active_from_offset_days))
        if source.single_draw:
            # Non-exit-vehicle sources (grants, equity, etc.) fund a single
            # lump-sum draw at activation and have no end / repayment cadence.
            end_date = start_date
        else:
            end_date = _month_start(to_milestone.date + timedelta(days=source.active_to_offset_days))
        freq = source.draw_every_n_months
        # Historical data is stored inconsistently — some rows as a fraction
        # (0.065 = 6.5%), some as a percentage (5.0 = 5%).  Normalise by
        # treating any value >= 1 as a percentage and dividing by 100.  Without
        # this guard, a 12% stored-as-12 rate with monthly freq produces
        # monthly_rate*n >= 1 → denominator falls back to 0.0001 and the
        # self-referential draw formula overflows NUMERIC(18,6).
        _rate_raw = Decimal(str(source.annual_interest_rate or 0))
        _rate_frac = (_rate_raw / Decimal("100")) if _rate_raw >= Decimal("1") else _rate_raw
        monthly_rate = _rate_frac / Decimal("12")

        # Generate draw dates at the specified frequency (normalized to 1st of month)
        draw_dates: list[datetime] = []
        d = start_date
        while d <= end_date:
            draw_dates.append(d)
            d = _add_months(d, freq)
        if not draw_dates or draw_dates[-1] < end_date:
            draw_dates.append(end_date)

        events: list[DrawEvent] = []
        balance = Decimal("0")

        for i, draw_date in enumerate(draw_dates):
            draw_number = i + 1

            # Prospective windowing: this draw pre-funds uses from now until
            # just before the next draw. Cash is on hand before uses fall due.
            if i + 1 < len(draw_dates):
                next_draw = draw_dates[i + 1]
            else:
                next_draw = _add_months(end_date, 1)

            uses_in_window = self._uses_in_window(
                monthly_uses, draw_date, next_draw, inclusive_start=True, exclusive_end=True
            )

            # First draw of first source includes the reserve buffer so cash
            # balance stays above the reserve floor from day one.
            if i == 0 and reserve_buffer > 0:
                uses_in_window += reserve_buffer

            payoff = prior_outstanding if i == 0 else Decimal("0")

            # Self-referential draw sizing for debt — compound interest via
            # period_engine.compound_draw_sizing(). For monthly draws (n=1)
            # this is algebraically identical to the prior simple-interest form.
            existing_balance = balance

            if monthly_rate > 0 and not source.funded_carry:
                total_draw, carry_cost = compound_draw_sizing(
                    uses_and_payoff=uses_in_window + payoff,
                    opening_balance=existing_balance,
                    monthly_rate=monthly_rate,
                    n_months=freq,
                )
            else:
                # funded_carry: IR UseLine already in uses_in_window; don't
                # capitalize interest on top (double-count). Or: equity / zero-rate.
                carry_cost = Decimal("0")
                total_draw = uses_in_window + payoff

            balance_before = balance
            balance += total_draw

            events.append(DrawEvent(
                source_key=source.key,
                source_label=source.label,
                draw_number=draw_number,
                draw_date=draw_date,
                uses_funded=uses_in_window,
                prior_source_payoff=payoff,
                carry_cost=carry_cost,
                total_draw=total_draw,
                balance_before=balance_before,
                balance_after=balance,
            ))

        return events, balance

    # ------------------------------------------------------------------
    # Internal: month-by-month cash balance simulation
    # ------------------------------------------------------------------

    def _simulate_cash_balance(
        self,
        events: list[DrawEvent],
        monthly_uses: dict[datetime, Decimal],
        held: Decimal = Decimal("0"),
    ) -> tuple[list[MonthlyCashFlow], list[BalanceViolation]]:
        """
        Simulate cash balance month by month from first milestone to last.

        Draws are received on their draw_date. Uses are paid each month.
        Interest accrues monthly on the cumulative outstanding debt balance.

        When opening_cash_balance > 0 (pre-funded reserves), the simulation
        seeds cash at the first draw month. When monthly_operating is
        provided, post-CO months also add operating income and subtract
        opex + perm DS — the bank-account proof window Close →
        Stabilization Start. ``held`` (reserves kept in the bank) is in the
        balance from the first draw; it is not a draw or a Use paid.
        """
        if not self.inputs.milestones:
            return [], []

        config = self.inputs.config
        op_start_milestone = self._milestone_map.get(config.operational_start_milestone)
        op_start_date = _month_start(op_start_milestone.date) if op_start_milestone else datetime.max
        stab_milestone = self._milestone_map.get(config.stabilization_start_milestone)
        stab_date = _month_start(stab_milestone.date) if stab_milestone else datetime.max

        # Index draws by month (already normalized to 1st in _calc_source_draws)
        draws_by_month: dict[datetime, list[DrawEvent]] = {}
        for e in events:
            draws_by_month.setdefault(e.draw_date, []).append(e)

        # Index operating cash flows by month (1st-of-month aligned)
        op_by_month: dict[datetime, OperatingMonth] = {
            _month_start(op.date): op for op in self.inputs.monthly_operating
        }

        # Earliest draw date — don't enforce reserve floor before any source is active
        first_draw_date = min(e.draw_date for e in events) if events else datetime.max

        # Determine simulation range (normalized to 1st of month)
        first_date = _month_start(self.inputs.milestones[0].date)
        last_date = _month_start(self.inputs.milestones[-1].date)

        # Build list of all months to simulate
        months: list[datetime] = []
        d = first_date
        while d <= last_date:
            months.append(d)
            d = _add_months(d, 1)

        cash_balance = Decimal("0")
        opening = self.inputs.opening_cash_balance or Decimal("0")
        opening_seeded = False
        monthly_flows: list[MonthlyCashFlow] = []
        violations: list[BalanceViolation] = []

        for month in months:
            # Seed pre-funded reserves at the first draw month (Close).
            # Treated as part of draw_received so the row's net stays
            # internally consistent (net + prior_balance == new_balance).
            seed = Decimal("0")
            if not opening_seeded and opening > 0 and month >= first_draw_date:
                seed = opening
                opening_seeded = True

            # Draws received this month (already include pre-funded carry)
            month_draws = draws_by_month.get(month, [])
            draw_received = sum(e.total_draw for e in month_draws) + seed

            # Uses paid this month
            uses_paid = monthly_uses.get(month, Decimal("0"))

            # Operating cash flow (post-CO). Income inflow, opex+perm_ds outflow.
            op = op_by_month.get(month)
            op_income = op.income if op else Decimal("0")
            op_outflow = (op.opex + op.perm_ds) if op else Decimal("0")

            # Interest is capitalized into the loan balance via carry_cost in each draw —
            # it is NOT a separate cash outflow. The self-referential draw formula ensures
            # the draw pre-funds the carry for the entire window.
            interest_paid = Decimal("0")

            net = draw_received + op_income - uses_paid - op_outflow
            cash_balance += net
            reserve_held = held if month >= first_draw_date else Decimal("0")
            balance = cash_balance + reserve_held

            # Reserve floor — only enforced once the first source starts drawing
            if month < first_draw_date:
                required_reserve = Decimal("0")
                phase = "construction"
            elif month >= op_start_date:
                phase = "operational"
                required_reserve = config.min_reserve_operational
            else:
                phase = "construction"
                required_reserve = config.min_reserve_construction
            is_violation = balance < required_reserve

            flow = MonthlyCashFlow(
                date=month,
                draw_received=draw_received,
                uses_paid=uses_paid + op_outflow,
                interest_paid=interest_paid,
                net=net,
                cash_balance=balance,
                required_reserve=required_reserve,
                is_violation=is_violation,
                reserve_held=reserve_held,
            )
            monthly_flows.append(flow)

            if is_violation:
                violations.append(BalanceViolation(
                    date=month,
                    cash_balance=balance,
                    required_reserve=required_reserve,
                    shortfall=required_reserve - balance,
                    phase=phase,
                ))

            # Stop the proof window at Stabilization Start — operating-phase
            # months past stabilization aren't part of the reserve proof.
            if stab_milestone and month >= stab_date:
                break

        return monthly_flows, violations

    # ------------------------------------------------------------------
    # Internal: sum Uses in a date window
    # ------------------------------------------------------------------

    def _uses_in_window(
        self,
        monthly_uses: dict[datetime, Decimal],
        window_start: datetime,
        window_end: datetime,
        inclusive_start: bool = True,
        exclusive_end: bool = False,
    ) -> Decimal:
        total = Decimal("0")
        for bucket_date, amount in monthly_uses.items():
            start_ok = bucket_date >= window_start if inclusive_start else bucket_date > window_start
            end_ok = bucket_date < window_end if exclusive_end else bucket_date <= window_end
            if start_ok and end_ok:
                total += amount
        return total

    # ------------------------------------------------------------------
    # Internal: build DrawSchedule summary
    # ------------------------------------------------------------------

    def _build_summary(
        self,
        events: list[DrawEvent],
        monthly_flows: list[MonthlyCashFlow],
        violations: list[BalanceViolation],
    ) -> DrawSchedule:
        by_source: dict[str, list[DrawEvent]] = {}
        for e in events:
            by_source.setdefault(e.source_key, []).append(e)

        source_summaries: list[SourceSummary] = []
        total_equity = Decimal("0")
        total_debt = Decimal("0")

        for source in self.inputs.sources:
            src_events = by_source.get(source.key, [])
            total_drawn = sum(e.total_draw for e in src_events)
            total_carry = sum(e.carry_cost for e in src_events)
            commitment = source.total_commitment if source.total_commitment is not None else total_drawn

            from_m = self._milestone_map.get(source.active_from_milestone)
            to_m = self._milestone_map.get(source.active_to_milestone)

            source_summaries.append(SourceSummary(
                source_key=source.key,
                source_label=source.label,
                source_type=source.source_type,
                active_from=from_m.date if from_m else datetime.min,
                active_to=to_m.date if to_m else datetime.max,
                total_drawn=total_drawn,
                total_carry_cost=total_carry,
                total_commitment=commitment,
                draw_count=len(src_events),
            ))

            if source.source_type == "equity":
                total_equity += total_drawn
            else:
                total_debt += total_drawn

        category_totals: dict[str, Decimal] = {}
        for use in self.inputs.uses:
            category_totals[use.category] = (
                category_totals.get(use.category, Decimal("0")) + use.total_amount
            )
        uses_by_category = [
            UsesSummary(category=cat, total_amount=amt)
            for cat, amt in category_totals.items()
        ]

        total_uses = sum(u.total_amount for u in self.inputs.uses)
        total_carry = sum(e.carry_cost for e in events)
        total_sources = sum(ss.total_drawn for ss in source_summaries)

        return DrawSchedule(
            events=events,
            by_source=by_source,
            monthly_cash_flows=monthly_flows,
            source_summaries=source_summaries,
            uses_by_category=uses_by_category,
            total_uses=total_uses,
            total_carry_cost=total_carry,
            total_sources_required=total_sources,
            total_equity=total_equity,
            total_debt=total_debt,
            violations=violations,
            is_valid=len(violations) == 0,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _month_start(dt: datetime) -> datetime:
    """Normalize a datetime to the 1st of its month (midnight)."""
    return dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _add_months(dt: datetime, months: int) -> datetime:
    """Add N months to a datetime, clamping to end of month."""
    month = dt.month - 1 + months
    year = dt.year + month // 12
    month = month % 12 + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)
