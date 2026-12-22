"""A loan whose rate floats on an index, with a rate cap (FOLLOWUPS 285
slice 10, outline area 12).

Variable-rate bonds reset against an index (SIFMA for tax-exempt bonds, SOFR
for a taxable loan). A lender that allows them asks for an interest rate cap,
bought at closing for a term of years, and for money set aside each month to
buy the next one. The settings live on the loan,
``CapitalModule.source["variable_rate"]``:

    {
      "index_pct": 3.25,        # the index the model assumes, % a year
      "index_later_years": [3.5, 4.0],  # loan years 2, 3, ...; the last carries on
      "index_label": "SIFMA",   # words only
      "spread_pct": 0.10,       # added to the index (remarketing and the like)
      "cap_strike_pct": 4.5,    # the cap: the index never counts above this
      "cap_term_years": 5,      # how long one cap lasts
      "cap_cost_pct": 1.5,      # what a cap costs, % of the loan, paid at closing
      "cap_escrow_pct": 125     # set aside over each cap's term: this % of
                                # the next cap's cost
    }

Only ``index_pct`` is needed; no block is today's behaviour (a fixed rate).

What the block does, each through a piece the engine already had:

* **The rate the loan pays** is the index (no higher than the cap) plus the
  spread. Each compute writes the first year's over the loan's own rate fields
  (``apply_rate``), so every path that reads a loan's rate sees it.
* **An index that moves** (``index_later_years``) changes the interest the
  loan pays from its second year on, and nothing else: the cash flow lays the
  loan out month by month and adds ``rate_shift`` (that year's rate less the
  first year's) to the rate interest accrues at. The principal payments stay
  as planned on the first year's rate, as a bond's are fixed when it is
  issued. The lender's tests, the loan's size and the interest set aside at
  closing stay on the first year's rate.
* **The rate the lender tests** is the loan's sizing tests
  (app/engines/sizing_tests.py): a paying-down test payment with a rate
  add-on. Agency lenders test a capped variable-rate loan at the index plus
  the fees plus an add-on; nothing new is needed for it.
* **The cap's cost** is a cost line at closing, "<loan> - Interest Rate Cap"
  (the cash flow engine writes it, on the loan's amount as sized).
* **The money set aside for the next cap** is a yearly fee on the loan's
  original amount (app/engines/loan_fees.py reads it from this block):
  ``cap_cost_pct x cap_escrow_pct / cap_term_years``. It is not counted in
  the lender's coverage test. Each time a cap runs out before the loan is
  paid off the escrow buys the next one (``renewals_before``); what it still
  holds when the loan is paid off comes back to the owner that month (the
  cash flow engine books it).
* **What the cap protects against** is an output, ``source
  ["variable_rate_result"]``: the highest rate the loan can pay, the extra
  interest a year at that rate, and whether the rate the lender tested
  already covers it.

Nothing here is specific to one lender: every number is the loan's own.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0")
HUNDRED = Decimal("100")
SETTINGS_KEY = "variable_rate"
RESULT_KEY = "variable_rate_result"
ESCROW_FEE_LABEL = "Rate cap replacement escrow"
CAP_LINE_SUFFIX = " — Interest Rate Cap"
#: Guard rails on typed figures.
MAX_RATE_PCT = Decimal("25")
MAX_CAP_COST_PCT = Decimal("20")
MAX_ESCROW_PCT = Decimal("300")
MAX_CAP_TERM_YEARS = 40
MAX_INDEX_YEARS = 40


def _dec(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _between(value: Decimal | None, low: Decimal, high: Decimal, *, open_low: bool = True) -> Decimal | None:
    if value is None or value > high:
        return None
    if value < low or (open_low and value == low):
        return None
    return value


@dataclass(frozen=True)
class VariableRate:
    index_pct: Decimal
    spread_pct: Decimal = ZERO
    index_label: str = ""
    cap_strike_pct: Decimal | None = None
    cap_term_years: int | None = None
    cap_cost_pct: Decimal | None = None
    cap_escrow_pct: Decimal | None = None
    #: The index in loan years 2, 3, ...; the last carries on. () = flat.
    index_later_years: tuple[Decimal, ...] = ()

    @property
    def capped(self) -> bool:
        """The assumed index is above the cap, so the cap is what the loan pays on."""
        return self.cap_strike_pct is not None and self.index_pct > self.cap_strike_pct

    @property
    def pay_rate_pct(self) -> Decimal:
        """What the loan pays in its first year: the index, no higher than
        the cap, plus the spread."""
        return self.pay_rate_for_year(1)

    def index_for_year(self, loan_year: int) -> Decimal:
        """The index assumed in a loan year (1 = the loan's first 12 months)."""
        if loan_year <= 1 or not self.index_later_years:
            return self.index_pct
        return self.index_later_years[min(loan_year - 2, len(self.index_later_years) - 1)]

    def pay_rate_for_year(self, loan_year: int) -> Decimal:
        """What the loan pays in a loan year: that year's index, no higher
        than the cap, plus the spread."""
        index = self.index_for_year(loan_year)
        if self.cap_strike_pct is not None and index > self.cap_strike_pct:
            index = self.cap_strike_pct
        return index + self.spread_pct

    @property
    def moves(self) -> bool:
        """Does the rate the loan pays change after its first year?"""
        return any(
            self.pay_rate_for_year(y) != self.pay_rate_pct
            for y in range(2, len(self.index_later_years) + 2)
        )

    def rate_shift(self, loan_month: int) -> Decimal:
        """Points to add to the first year's rate in a loan month (0-based)."""
        return self.pay_rate_for_year(loan_month // 12 + 1) - self.pay_rate_pct

    def renewals_before(self, loan_months: int) -> int:
        """How many times a cap runs out, and the next is bought, before the
        loan is paid off after ``loan_months`` months. A cap that runs out
        the month the loan is paid off is not replaced."""
        if not self.cap_term_years or loan_months <= 0:
            return 0
        return (loan_months - 1) // (self.cap_term_years * 12)

    def replacement_cost(self, amount: Decimal, loan_months: int) -> Decimal:
        """What the caps bought after closing cost, on a loan of ``amount``
        paid off after ``loan_months`` months (``renewals_before`` of them).
        A cap bought for less than a full term, because the loan is paid off
        before it runs out, costs its share of a full cap: the months it
        covers over the cap's term (memo round 2, FOLLOWUPS 324: a five-year
        cap bought for the one month before the sale cost the whole cap)."""
        renewals = self.renewals_before(loan_months)
        if renewals <= 0:
            return ZERO
        term = self.cap_term_years * 12
        full = self.cap_cost(amount)
        months = sum(min(term, loan_months - k * term) for k in range(1, renewals + 1))
        return full * Decimal(months) / Decimal(term)

    @property
    def max_rate_pct(self) -> Decimal | None:
        """The most the loan can pay while a cap is in place; None with no cap."""
        if self.cap_strike_pct is None:
            return None
        return self.cap_strike_pct + self.spread_pct

    @property
    def escrow_fee_rate_pct(self) -> Decimal:
        """The yearly deposit toward the next cap, as a % of the loan's
        original amount. Zero unless the cap's cost, its term and the share
        to set aside are all set."""
        if not (self.cap_cost_pct and self.cap_escrow_pct and self.cap_term_years):
            return ZERO
        return self.cap_cost_pct * self.cap_escrow_pct / HUNDRED / Decimal(self.cap_term_years)

    def cap_cost(self, amount: Decimal) -> Decimal:
        """What the cap costs at closing on a loan of ``amount``."""
        if not self.cap_cost_pct or amount <= ZERO:
            return ZERO
        return amount * self.cap_cost_pct / HUNDRED

    def as_dict(self) -> dict:
        """The set keys only, as plain values (what the loan stores)."""
        out: dict = {"index_pct": float(self.index_pct)}
        if self.index_later_years:
            out["index_later_years"] = [float(v) for v in self.index_later_years]
        if self.index_label:
            out["index_label"] = self.index_label
        if self.spread_pct > ZERO:
            out["spread_pct"] = float(self.spread_pct)
        if self.cap_strike_pct is not None:
            out["cap_strike_pct"] = float(self.cap_strike_pct)
            if self.cap_term_years:
                out["cap_term_years"] = self.cap_term_years
            if self.cap_cost_pct is not None:
                out["cap_cost_pct"] = float(self.cap_cost_pct)
            if self.cap_escrow_pct is not None:
                out["cap_escrow_pct"] = float(self.cap_escrow_pct)
        return out


def _later_years(raw: object) -> tuple[Decimal, ...]:
    """The typed index for loan years 2 on: a list, or figures separated by
    commas. One unusable figure drops the whole list (a silent gap would
    move every later year)."""
    if isinstance(raw, str):
        raw = [part for part in raw.replace("%", "").replace(";", ",").split(",") if part.strip()]
    if not isinstance(raw, (list, tuple)) or not raw:
        return ()
    values = [_between(_dec(str(v).strip()), ZERO, MAX_RATE_PCT, open_low=False) for v in raw[:MAX_INDEX_YEARS]]
    return () if any(v is None for v in values) else tuple(values)


def read_variable_rate(source: dict | None) -> VariableRate | None:
    """Read ``source["variable_rate"]``; None when no usable index is set.

    The cap's term, cost and escrow belong to the cap and are dropped
    without a strike; the escrow needs the cost and the term."""
    raw = (source or {}).get(SETTINGS_KEY)
    if not isinstance(raw, dict):
        return None
    index = _between(_dec(raw.get("index_pct")), ZERO, MAX_RATE_PCT, open_low=False)
    if index is None:
        return None
    spread = _between(_dec(raw.get("spread_pct")), ZERO, MAX_RATE_PCT) or ZERO
    if index + spread <= ZERO:
        return None
    strike = _between(_dec(raw.get("cap_strike_pct")), ZERO, MAX_RATE_PCT)
    term = _between(_dec(raw.get("cap_term_years")), ZERO, Decimal(MAX_CAP_TERM_YEARS))
    cost = _between(_dec(raw.get("cap_cost_pct")), ZERO, MAX_CAP_COST_PCT)
    escrow = _between(_dec(raw.get("cap_escrow_pct")), ZERO, MAX_ESCROW_PCT)
    term_years = int(term) if strike is not None and term is not None and term >= 1 else None
    cost = cost if strike is not None else None
    return VariableRate(
        index_pct=index,
        spread_pct=spread,
        index_label=str(raw.get("index_label") or "").strip()[:40],
        cap_strike_pct=strike,
        cap_term_years=term_years,
        cap_cost_pct=cost,
        cap_escrow_pct=escrow if cost is not None and term_years else None,
        index_later_years=_later_years(raw.get("index_later_years")),
    )


def apply_rate(source: dict | None, carry: dict | None) -> tuple[dict, dict] | None:
    """``(source, carry)`` with the rate the loan pays written over the
    loan's own rate fields, or None when the loan has no variable-rate block
    or already reads that rate everywhere.

    The loan's rate is ``source.interest_rate_pct``; a carry block, a phase
    of its schedule or a legacy phase may carry its own. Each one that holds
    a rate gets the new one; a blank stays blank (it falls back to the
    loan's rate)."""
    terms = read_variable_rate(source)
    if terms is None:
        return None
    rate = float(terms.pay_rate_pct)
    src = dict(source or {})
    car = dict(carry or {})
    changed = src.get("interest_rate_pct") != rate
    src["interest_rate_pct"] = rate

    def over(block: dict, key: str) -> dict:
        nonlocal changed
        if block.get(key) is None or block.get(key) == rate:
            return block
        changed = True
        return {**block, key: rate}

    car = over(car, "io_rate_pct")
    for list_key, rate_keys in (("schedule", ("rate_pct",)), ("phases", ("io_rate_pct", "rate_pct"))):
        rows = car.get(list_key)
        if not isinstance(rows, list):
            continue
        new_rows = []
        for row in rows:
            if isinstance(row, dict):
                for key in rate_keys:
                    row = over(row, key)
            new_rows.append(row)
        car[list_key] = new_rows
    return (src, car) if changed else None


def _dollars(value: Decimal) -> str:
    return str(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _rate(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def build_result(
    terms: VariableRate, *, amount: Decimal, test_rate_pct: Decimal | None = None,
    counted_fee_rate_pct: Decimal = ZERO,
) -> dict:
    """What the loan stores after a compute (``source["variable_rate_result"]``).

    ``amount`` = the loan as sized; ``test_rate_pct`` = the rate the lender's
    paying-down test payment was worked at (fees inside it), when the loan has
    one; ``counted_fee_rate_pct`` = the yearly fees the lender counts.
    """
    out: dict = {
        "index_pct": _rate(terms.index_pct),
        "spread_pct": _rate(terms.spread_pct),
        "pay_rate_pct": _rate(terms.pay_rate_pct),
        "at_the_cap": terms.capped,
        "cap_strike_pct": _rate(terms.cap_strike_pct) if terms.cap_strike_pct is not None else None,
        "cap_term_years": terms.cap_term_years,
        "max_rate_pct": None,
        "extra_interest_at_cap": None,
        "cap_cost": _dollars(terms.cap_cost(amount)),
        "escrow_annual": _dollars(amount * terms.escrow_fee_rate_pct / HUNDRED),
        "test_rate_pct": _rate(test_rate_pct) if test_rate_pct is not None else None,
        "max_rate_with_fees_pct": None,
        "test_covers_cap": None,
    }
    if terms.moves:
        rates = [terms.pay_rate_for_year(y) for y in range(1, len(terms.index_later_years) + 2)]
        out["rates_by_year"] = [_rate(r) for r in rates]
        out["highest_rate_pct"] = _rate(max(rates))
        out["highest_year"] = rates.index(max(rates)) + 1
    max_rate = terms.max_rate_pct
    if max_rate is not None:
        out["max_rate_pct"] = _rate(max_rate)
        out["extra_interest_at_cap"] = _dollars(
            max(ZERO, amount) * max(ZERO, max_rate - terms.pay_rate_pct) / HUNDRED
        )
        with_fees = max_rate + max(ZERO, counted_fee_rate_pct)
        out["max_rate_with_fees_pct"] = _rate(with_fees)
        if test_rate_pct is not None:
            out["test_covers_cap"] = test_rate_pct >= with_fees
    return out
