"""Loan payment schedule — payment calendar and amortization shape per loan.

Generic payment terms any debt Source can carry (bonds, bank loans, seller
notes, term notes). They live on ``CapitalModule.carry["payments"]``:

    {
      "interest_every_months":  1 | 3 | 6 | 12,   # how often interest is paid
      "principal_every_months": 1 | 3 | 6 | 12,   # how often principal is paid
      "amortization": "level" | "equal_principal" | "custom",
      "principal_schedule_pct": [1.0, 1.1, ...],  # custom: % of the balance at
                                                  #   amortization start, one
                                                  #   entry per principal payment
      "principal_round_to": 5000,                 # round each principal payment
                                                  #   (last payment clears the rest)
      "linked_issue": "2027 bonds",               # loans sharing a name are planned
      "payoff_order": 1,                          #   together (FOLLOWUPS 250 E):
                                                  #   one level combined payment,
                                                  #   principal to payoff_order 1 first
    }

Every key is optional. With no ``payments`` block (or all defaults) the loan is
paid exactly as before — monthly mortgage-style P&I — and the cashflow engine
never routes it through this module, so existing deals do not move.

Conventions (match the rest of the engine):

* Interest accrues monthly at ``rate / 12`` on the outstanding balance
  (30/360 equivalent — the same accrual ``_monthly_io`` / ``_monthly_pmt`` use).
* Payments fall at the END of a payment interval, counted from the loan's
  first month: with interest every 6 months, interest is paid in loan months
  5, 11, 17, … (0-based). Principal intervals count from the first month of
  the amortizing (``pi``) phase.
* ``level`` keeps the total payment per principal interval level: the payment
  ``D`` is the standard annuity on the balance at amortization start, with the
  per-interval rate ``rate × every / 12`` and ``amort_years × 12 / every``
  intervals. Each principal payment is ``D − interest for the interval``.
  Monthly/monthly reproduces the engine's monthly PMT exactly; annual
  principal with semi-annual interest gives the level annual debt service a
  bond sizing uses.
* ``equal_principal`` pays the same principal each interval (straight-line).
* ``custom`` pays the listed percentages; anything left after the list is due
  with the final scheduled interval (a balloon).
* Pre-funded carry phases (interest reserve, capitalized interest) produce no
  payments here — their interest is funded up front exactly as today.
* A phase may replace the loan (FOLLOWUPS 285, the loan refinanced when its
  lender's commitment ends). ``pay_down_to`` on a resolved phase pays the
  balance down to that figure in the phase's first month, outside debt
  service (``ScheduleRow.paid_down``); ``plain_payments`` pays that phase as
  a plain monthly mortgage whatever the loan's own payment terms are. No
  phase carries either key unless the cash flow engine adds it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
TWELVE = Decimal("12")
MONEY_PLACES = Decimal("0.000001")

VALID_FREQUENCIES = (1, 3, 6, 12)
#: Guard rails on user-entered terms: amortization longer than this, or a
#: custom schedule with more entries, is clamped (keeps loops bounded).
MAX_AMORT_YEARS = 100
MAX_SCHEDULE_ENTRIES = MAX_AMORT_YEARS * 12
AMORTIZATION_STYLES = ("level", "equal_principal", "custom")
_PAYING_CARRY = ("io_only", "pi")


def _q(value: Decimal) -> Decimal:
    return value.quantize(MONEY_PLACES)


def _dec(value: object, default: Decimal = ZERO) -> Decimal:
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except Exception:  # noqa: BLE001 — bad input reads as the default
        return default


def _amort(value: object, default: int = 30) -> int:
    """Amortization years, clamped to 1..MAX_AMORT_YEARS (bad input → default)."""
    try:
        n = int(value) if value not in (None, "") else default  # type: ignore[arg-type]
    except (TypeError, ValueError):
        n = default
    return max(1, min(n, MAX_AMORT_YEARS))


def _freq(value: object) -> int:
    try:
        n = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 1
    return n if n in VALID_FREQUENCIES else 1


@dataclass(frozen=True)
class PaymentTerms:
    """Normalised ``carry["payments"]`` block."""

    interest_every_months: int = 1
    principal_every_months: int = 1
    amortization: str = "level"
    principal_schedule_pct: tuple[Decimal, ...] = ()
    principal_round_to: Decimal = ZERO
    linked_issue: str = ""
    payoff_order: int = 1

    @property
    def is_default(self) -> bool:
        return self == PaymentTerms()


def payment_terms_from_carry(carry: dict | None) -> PaymentTerms:
    """Read and normalise ``carry["payments"]``. Missing/invalid → defaults."""
    raw = (carry or {}).get("payments") or {}
    if not isinstance(raw, dict):
        return PaymentTerms()
    style = str(raw.get("amortization") or "level")
    if style not in AMORTIZATION_STYLES:
        style = "level"
    # Zero entries hold their place (a year with no principal); a list with
    # nothing above zero is no schedule at all.
    pcts = tuple(
        max(ZERO, _dec(x)) for x in list(raw.get("principal_schedule_pct") or [])[:MAX_SCHEDULE_ENTRIES]
    )
    if not any(p > ZERO for p in pcts):
        pcts = ()
    if style == "custom" and not pcts:
        style = "level"  # nothing typed → behave like the default shape
    round_to = _dec(raw.get("principal_round_to"))
    linked = str(raw.get("linked_issue") or "").strip()[:80]
    return PaymentTerms(
        interest_every_months=_freq(raw.get("interest_every_months")),
        principal_every_months=_freq(raw.get("principal_every_months")),
        amortization=style,
        principal_schedule_pct=pcts if style == "custom" else (),
        principal_round_to=round_to if round_to > ZERO else ZERO,
        linked_issue=linked,
        # Payoff order only means something inside a linked issue.
        payoff_order=_order(raw.get("payoff_order")) if linked else 1,
    )


def _order(value: object) -> int:
    try:
        n = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 1
    return max(1, min(n, 99))


def has_custom_payments(carry: dict | None) -> bool:
    """True when the loan carries non-default payment terms."""
    return not payment_terms_from_carry(carry).is_default


@dataclass
class ScheduleRow:
    loan_month: int
    interest_paid: Decimal = ZERO
    principal_paid: Decimal = ZERO
    balance_end: Decimal = ZERO
    # Monthly set-aside toward the payments: the interest that accrued this
    # month (paying phases only) plus this month's share of the next
    # principal payment. Sums to the payments over the loan's life.
    interest_accrued: Decimal = ZERO
    principal_set_aside: Decimal = ZERO
    # Principal repaid in one sum when a phase replaces the loan with a
    # smaller one. Not debt service: a capital event in that month.
    paid_down: Decimal = ZERO

    @property
    def debt_service(self) -> Decimal:
        return self.interest_paid + self.principal_paid

    @property
    def set_aside(self) -> Decimal:
        return self.interest_accrued + self.principal_set_aside


@dataclass
class LoanSchedule:
    rows: list[ScheduleRow] = field(default_factory=list)

    def debt_service_by_month(self) -> dict[int, Decimal]:
        """Payments on their due dates (lumpy for non-monthly calendars)."""
        return {r.loan_month: r.debt_service for r in self.rows if r.debt_service}

    def set_aside_by_month(self) -> dict[int, Decimal]:
        """Monthly set-aside toward the next payment (what the cash flow books).

        The way a bond trustee or lender collects it: interest as it accrues,
        principal in equal monthly parts across its payment interval. For a
        monthly-pay loan this equals ``debt_service_by_month``.
        """
        return {r.loan_month: _q(r.set_aside) for r in self.rows if r.set_aside}

    def balance_after(self, loan_month: int, original: Decimal) -> Decimal:
        """Balance after the payments of ``loan_month`` (``original`` before any)."""
        if loan_month < 0 or not self.rows:
            return original
        idx = min(loan_month, len(self.rows) - 1)
        return self.rows[idx].balance_end


def _round_to(value: Decimal, step: Decimal) -> Decimal:
    if step <= ZERO:
        return value
    return (value / step).quantize(ONE, rounding=ROUND_HALF_UP) * step


def level_payment(balance: Decimal, rate_pct: Decimal, amort_years: int, every: int) -> Decimal:
    """Level payment per principal interval (annuity on ``balance``)."""
    n = (amort_years * 12) // every if amort_years > 0 else 0
    if n <= 0 or balance <= ZERO:
        return ZERO
    i = rate_pct / HUNDRED * Decimal(every) / TWELVE
    if i == ZERO:
        return balance / Decimal(n)
    return balance * i / (ONE - (ONE + i) ** (-n))


def principal_plan(
    balance: Decimal, rate_pct: Decimal, amort_years: int, every: int, terms: PaymentTerms,
) -> list[Decimal]:
    """Exact (unrounded) principal per installment over the amortizing phase."""
    amort_years = _amort(amort_years)
    n = max(1, (amort_years * 12) // every) if amort_years > 0 else 1
    if terms.amortization == "equal_principal":
        return [balance / Decimal(n)] * n
    if terms.amortization == "custom":
        plan = [balance * p / HUNDRED for p in terms.principal_schedule_pct[:n]]
        plan += [ZERO] * (n - len(plan))
        return plan  # the final installment clears whatever the list left
    pay = level_payment(balance, rate_pct, amort_years, every)
    i = rate_pct / HUNDRED * Decimal(every) / TWELVE
    plan: list[Decimal] = []
    bal = balance
    for _ in range(n):
        prin = pay - bal * i
        plan.append(prin)
        bal -= prin
    return plan


def build_loan_schedule(
    *,
    principal: Decimal,
    phases: list[dict],
    n_months: int,
    base_rate_pct: object,
    base_amort_years: object,
    terms: PaymentTerms,
    apply_rounding: bool = True,
    rate_shift=None,
) -> LoanSchedule:
    """Month-by-month payments for one loan.

    ``phases`` is the resolved carry schedule (``start_loan_month``,
    ``end_loan_month`` (None = remainder), ``carry_type``, ``rate_pct``,
    ``amort_term_years``) as produced by ``cashflow._resolve_carry_schedule``.
    ``n_months`` is how many loan months to lay out. ``rate_shift(loan
    month)`` gives points to add to the rate interest accrues at in that
    month (a variable-rate loan whose index moves, app/engines/
    variable_rate.py); the principal payments stay as planned on the
    unshifted rate.
    """
    sched = LoanSchedule()
    n_months = min(int(n_months), MAX_AMORT_YEARS * 12 * 2)  # loan life is bounded
    balance = _dec(principal)
    if balance <= ZERO or n_months <= 0:
        return sched

    accrued = ZERO
    pi_start: int | None = None
    pi_plan: list[Decimal] = []      # exact (unrounded) principal per installment
    pi_cum_exact = ZERO
    pi_cum_paid = ZERO
    loan_terms = terms
    plain_terms = PaymentTerms()

    def _phase_for(m: int) -> dict:
        for ph in phases:
            end = ph.get("end_loan_month")
            if end is None or m < end:
                return ph
        return phases[-1] if phases else {"carry_type": "none"}

    for m in range(n_months):
        row = ScheduleRow(loan_month=m)
        ph = _phase_for(m)
        ct = str(ph.get("carry_type") or "none")
        rate = _dec(ph.get("rate_pct")) or _dec(base_rate_pct)
        terms = plain_terms if ph.get("plain_payments") else loan_terms
        p_every = terms.principal_every_months
        i_every = terms.interest_every_months
        if ph.get("pay_down_to") is not None and m == ph.get("start_loan_month"):
            target = max(ZERO, _dec(ph.get("pay_down_to")))
            if balance > target:
                row.paid_down = _q(balance - target)
                balance = target

        if ct in _PAYING_CARRY and balance > ZERO and rate > ZERO:
            _accrual_rate = max(ZERO, rate + _dec(rate_shift(m))) if rate_shift is not None else rate
            _month_interest = balance * _accrual_rate / HUNDRED / TWELVE
            accrued += _month_interest
            row.interest_accrued = _month_interest

            if ct == "pi":
                if pi_start is None or ph.get("start_loan_month") != pi_start:
                    pi_start = int(ph.get("start_loan_month") or 0)
                    amort = _amort(ph.get("amort_term_years") or base_amort_years)
                    pi_plan = principal_plan(balance, rate, amort, p_every, terms)
                    pi_cum_exact = ZERO
                    pi_cum_paid = ZERO
                k_num = m - pi_start + 1
                if k_num % p_every == 0:
                    k = k_num // p_every
                    if k <= len(pi_plan):
                        final = k == len(pi_plan)
                        pi_cum_exact += pi_plan[k - 1]
                        if apply_rounding and terms.principal_round_to > ZERO and not final:
                            # Round the cumulative target, not each payment, so
                            # rounding never drifts the balance off the plan
                            # (the final payment stays level too).
                            prin = _round_to(pi_cum_exact, terms.principal_round_to) - pi_cum_paid
                        else:
                            prin = pi_plan[k - 1]
                        prin = max(ZERO, prin)
                        if final or prin >= balance:
                            prin = balance
                        prin = _q(prin)
                        row.principal_paid = prin
                        pi_cum_paid += prin
                        balance = _q(balance - prin)
            # Interest is paid on its own calendar, and always when the loan
            # retires so no accrued interest is stranded.
            if (m + 1) % i_every == 0 or balance <= ZERO:
                row.interest_paid = _q(accrued)
                accrued = ZERO
        else:
            # Pre-funded / no-carry month: interest is funded elsewhere.
            if accrued > ZERO:
                row.interest_paid = _q(accrued)
                accrued = ZERO
        row.balance_end = balance
        sched.rows.append(row)
        if row.principal_paid > ZERO and pi_start is not None:
            # Spread this principal payment over the months it covers.
            first = max(pi_start, m - p_every + 1)
            share = row.principal_paid / Decimal(m - first + 1)
            for r in sched.rows[first:m + 1]:
                r.principal_set_aside += share
    return sched


def monthly_equivalent_ds_per_dollar(
    *,
    rate_pct: object,
    amort_years: object,
    terms: PaymentTerms,
) -> Decimal:
    """Highest 12-month debt service of the amortizing phase, per $1, ÷ 12.

    The sizer's "monthly payment factor" for a loan with custom payment
    terms. Debt service is linear in principal (rounding aside), so the
    largest year's payment on $1,000,000 scales to any principal. For the
    default monthly/level shape this equals the standard monthly PMT factor.
    """
    rate = _dec(rate_pct)
    amort = _amort(amort_years)
    if rate <= ZERO:
        return ZERO
    unit = Decimal("1000000")
    months = amort * 12
    sched = build_loan_schedule(
        principal=unit,
        phases=[{"start_loan_month": 0, "end_loan_month": None,
                 "carry_type": "pi", "rate_pct": rate, "amort_term_years": amort}],
        n_months=months,
        base_rate_pct=rate,
        base_amort_years=amort,
        terms=terms,
        apply_rounding=False,
    )
    best = ZERO
    for start in range(0, months, 12):
        year = sum((r.debt_service for r in sched.rows[start:start + 12]), ZERO)
        best = max(best, year)
    return best / unit / TWELVE


def schedule_from_legacy_carry(carry: dict | None, source: dict | None) -> list[dict]:
    """Translate a flat / two-phase carry into an N-phase schedule.

    Only used for loans that carry custom payment terms but were set up in
    the simple (non-schedule) form, so they can be laid out month by month.
    Construction phase runs until lease-up starts; operation is the rest.
    """
    carry = carry or {}
    source = source or {}
    rate = source.get("interest_rate_pct") or carry.get("io_rate_pct")
    amort = source.get("amort_term_years")
    phases = carry.get("phases") or []
    if phases:
        constr = next((p for p in phases if p.get("name") == "construction"), {}) or {}
        op = next((p for p in phases if p.get("name") == "operation"), {}) or {}
        out: list[dict] = []
        c_ct = str(constr.get("carry_type") or "none").replace("accruing", "capitalized_interest")
        if c_ct not in ("none", "converts_to_permanent"):
            out.append({
                "label": "Construction", "carry_type": c_ct,
                "duration": {"type": "milestone", "milestone_key": "operation_lease_up"},
                "rate_pct": constr.get("io_rate_pct") or rate,
            })
        o_ct = str(op.get("carry_type") or "pi")
        out.append({
            "label": "Operation", "carry_type": o_ct if o_ct != "none" else "pi",
            "duration": {"type": "remainder"},
            "rate_pct": op.get("io_rate_pct") or rate,
            "amort_term_years": op.get("amort_term_years") or amort,
        })
        return out
    ct = str(carry.get("carry_type") or "pi").replace("accruing", "capitalized_interest")
    io_months = int(carry.get("io_period_months") or 0)
    out = []
    if io_months > 0:
        out.append({"label": "IO", "carry_type": "io_only",
                    "duration": {"type": "months", "months": io_months}, "rate_pct": rate})
    out.append({"label": "PI", "carry_type": ct if ct in ("io_only", "pi") else "pi",
                "duration": {"type": "remainder"}, "rate_pct": rate,
                "amort_term_years": amort})
    return out


# ── Linked loans (FOLLOWUPS 250 E) ───────────────────────────────────────────


@dataclass(frozen=True)
class LinkedMember:
    """One loan of a linked issue, as the group plan sees it."""

    key: object
    principal: Decimal
    rate_pct: Decimal
    #: Months from the group's amortization start to this loan's own
    #: amortization start; it takes no principal before then.
    start_offset: int = 0
    payoff_order: int = 1
    #: Principal installments the loan's own term allows (its final
    #: maturity): whatever is left is due with the last one. 0 = no limit.
    n_installments: int = 0


def _simulate_linked(
    members: list[LinkedMember], payment: Decimal, every: int, n_intervals: int,
    round_to: Decimal = ZERO,
) -> tuple[dict[object, list[Decimal]], Decimal]:
    bal = {m.key: m.principal for m in members}
    per = {m.key: m.rate_pct / HUNDRED * Decimal(every) / TWELVE for m in members}
    order = sorted(members, key=lambda m: m.payoff_order)
    plans: dict[object, list[Decimal]] = {m.key: [] for m in members}
    short = ZERO  # principal a final maturity forced beyond the level payment
    for k in range(n_intervals):
        interest = sum((bal[m.key] * per[m.key] for m in members), ZERO)
        avail = max(ZERO, payment - interest)
        if round_to > ZERO:
            # Round the issue's principal for the interval, after the interest
            # on the balances actually left: every payment stays within half
            # a step of the level payment (how a bond's serial maturities are
            # set), and a rounding never carries into later years.
            avail = _round_to(avail, round_to)
        for m in order:
            if m.start_offset > k * every:
                continue  # not amortizing yet: no plan entry for this interval
            if m.n_installments and len(plans[m.key]) >= m.n_installments:
                continue  # past its own final maturity (already cleared)
            take = min(avail, bal[m.key])
            if m.n_installments and len(plans[m.key]) == m.n_installments - 1:
                short += bal[m.key] - take
                take = bal[m.key]  # final maturity: the rest is due now
            plans[m.key].append(take)
            bal[m.key] -= take
            avail = max(ZERO, avail - take)
    # Left unpaid at the end counts the same as a forced final payment.
    return plans, short + sum(bal.values(), ZERO)


def linked_principal_plans(
    members: list[LinkedMember], every: int, n_intervals: int,
    round_to: Decimal = ZERO,
) -> tuple[dict[object, list[Decimal]], Decimal]:
    """Principal per installment for each loan of a linked issue.

    The loans are paid as one: a level total payment ``D`` per principal
    interval covers every member's interest, and what is left goes to
    principal in ``payoff_order`` (1 first; e.g. a taxable series retired
    ahead of the tax-exempt one). ``D`` is the payment that retires the whole
    issue in ``n_intervals``. A member's list starts at its own first
    principal interval. With ``round_to`` each interval's principal for the
    issue is rounded to that step (bonds: $5,000), so every payment is within
    half a step of ``D``. Returns ``(plans, D)``.
    """
    total = sum((m.principal for m in members), ZERO)
    if total <= ZERO or n_intervals <= 0:
        return {m.key: [] for m in members}, ZERO
    lo = ZERO
    hi = total + sum(
        (m.principal * m.rate_pct / HUNDRED * Decimal(every) / TWELVE for m in members), ZERO
    )
    tol = Decimal("0.01")
    for _ in range(200):
        mid = (lo + hi) / 2
        _, left = _simulate_linked(members, mid, every, n_intervals)
        if left > tol:
            lo = mid
        else:
            hi = mid
        if hi - lo < Decimal("0.0000001"):
            break
    plans, _ = _simulate_linked(members, hi, every, n_intervals, round_to)
    return plans, hi


def linked_largest_payment(
    members: list[LinkedMember], plans: dict[object, list[Decimal]], every: int,
) -> Decimal:
    """The issue's largest interval payment (interest on every member plus
    the principal ``plans`` retire) once principal is being paid. With
    rounded plans this is what a bond quote calls maximum annual debt
    service: the level payment ``D`` plus up to half a rounding step."""
    bal = {m.key: m.principal for m in members}
    per = {m.key: m.rate_pct / HUNDRED * Decimal(every) / TWELVE for m in members}
    idx = {m.key: 0 for m in members}
    n = max((-(-m.start_offset // every) + len(plans.get(m.key, []))) for m in members)
    largest = ZERO
    for k in range(n):
        pay = sum((bal[m.key] * per[m.key] for m in members), ZERO)
        for m in members:
            if m.start_offset > k * every or idx[m.key] >= len(plans.get(m.key, [])):
                continue
            p = plans[m.key][idx[m.key]]
            idx[m.key] += 1
            pay += p
            bal[m.key] -= p
        largest = max(largest, pay)
    return largest
