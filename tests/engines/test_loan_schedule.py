"""Loan payment schedule — payment calendar + amortization shape (FOLLOWUPS 250 A).

The DBC Finance CDCO quote (Series 2027A, 11-23-26) is the reference for the
bond case: $14,730,000 at 7.5%, dated 01/15/2027, semi-annual coupons from
07/15/2027, four interest-only bond years, then annual principal in $5,000
pieces through 01/15/2062 at a level annual payment.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from app.engines.cashflow import (
    _balloon_balance,
    _custom_ds_factor,
    _custom_payment_balance,
    _effective_carry_schedule,
    _monthly_pmt,
    _resolve_oid_rate,
    _scheduled_operation_ds,
    _sum_fixed_debt_ds_annual,
)
from app.engines.loan_schedule import (
    PaymentTerms,
    build_loan_schedule,
    has_custom_payments,
    monthly_equivalent_ds_per_dollar,
    payment_terms_from_carry,
)

pytestmark = pytest.mark.unit

D = Decimal


def _io_then_pi(io_months: int, rate: float, amort: int) -> list[dict]:
    return [
        {"start_loan_month": 0, "end_loan_month": io_months, "carry_type": "io_only",
         "rate_pct": rate},
        {"start_loan_month": io_months, "end_loan_month": None, "carry_type": "pi",
         "rate_pct": rate, "amort_term_years": amort},
    ]


def _bond_terms() -> PaymentTerms:
    return PaymentTerms(
        interest_every_months=6, principal_every_months=12, principal_round_to=D("5000"),
    )


def _yearly(sched, year: int, attr: str = "debt_service") -> Decimal:
    rows = sched.rows[year * 12:(year + 1) * 12]
    return sum((getattr(r, attr) for r in rows), D("0"))


# ── Terms parsing ────────────────────────────────────────────────────────────

def test_missing_or_default_payments_block_is_default() -> None:
    assert payment_terms_from_carry({}).is_default
    assert payment_terms_from_carry({"payments": {}}).is_default
    assert payment_terms_from_carry(
        {"payments": {"interest_every_months": 1, "amortization": "level"}}
    ).is_default
    assert not has_custom_payments({"schedule": [{"carry_type": "pi"}]})


def test_invalid_values_fall_back_to_defaults() -> None:
    t = payment_terms_from_carry({"payments": {
        "interest_every_months": 5, "principal_every_months": "x",
        "amortization": "balloon", "principal_round_to": -10,
    }})
    assert t.is_default


def test_custom_without_percentages_reads_as_level() -> None:
    t = payment_terms_from_carry({"payments": {"amortization": "custom"}})
    assert t.amortization == "level"


# ── Default shape reproduces the engine's monthly P&I exactly ────────────────

def test_monthly_level_matches_monthly_pmt_and_balloon() -> None:
    sched = build_loan_schedule(
        principal=D("1000000"), phases=_io_then_pi(12, 6.0, 30), n_months=120,
        base_rate_pct=6.0, base_amort_years=30, terms=PaymentTerms(),
    )
    assert sched.rows[0].debt_service == D("5000.000000")  # IO month
    pmt = _monthly_pmt(D("1000000"), 6.0, 30)
    assert all(abs(r.debt_service - pmt) < D("0.0001") for r in sched.rows[12:120])
    expected = _balloon_balance(D("1000000"), 6.0, 30, 60, io_months=12)
    assert abs(sched.rows[59].balance_end - expected) < D("0.01")


def test_default_factor_equals_monthly_pmt_factor() -> None:
    f = monthly_equivalent_ds_per_dollar(rate_pct=6.0, amort_years=30, terms=PaymentTerms())
    assert abs(f * D("1000000") - _monthly_pmt(D("1000000"), 6.0, 30)) < D("0.0001")


# ── Bond calendar (DBC Series 2027A shape) ───────────────────────────────────

def test_bond_coupons_semiannual_and_interest_only_years() -> None:
    sched = build_loan_schedule(
        principal=D("14730000"), phases=_io_then_pi(48, 7.5, 31), n_months=420,
        base_rate_pct=7.5, base_amort_years=31, terms=_bond_terms(),
    )
    # First coupon 07/15/2027 = loan month 5; second 01/15/2028 = month 11.
    paying = [r.loan_month for r in sched.rows[:12] if r.debt_service]
    assert paying == [5, 11]
    assert sched.rows[5].interest_paid == D("552375.000000")  # 14.73M × 7.5% / 2
    # Bond years ending 2028-2031: interest only, 14.73M × 7.5% = 1,104,750
    for y in range(4):
        assert _yearly(sched, y, "principal_paid") == 0
        assert _yearly(sched, y) == D("1104750")


def test_bond_principal_annual_rounded_and_level() -> None:
    sched = build_loan_schedule(
        principal=D("14730000"), phases=_io_then_pi(48, 7.5, 31), n_months=420,
        base_rate_pct=7.5, base_amort_years=31, terms=_bond_terms(),
    )
    principal_months = [r.loan_month for r in sched.rows if r.principal_paid]
    # Principal once a year on the bond anniversary, 01/15/2032 → 01/15/2062.
    assert principal_months[0] == 59 and principal_months[-1] == 419
    assert len(principal_months) == 31
    # Every installment but the last is a whole $5,000.
    for r in sched.rows:
        if r.principal_paid and r.loan_month != 419:
            assert r.principal_paid % D("5000") == 0
    assert sched.rows[-1].balance_end == 0
    # Level annual debt service: every amortizing year within one rounding step
    # of the exact annual annuity on 14.73M (7.5%, 31 years).
    exact = D("14730000") * D("0.075") / (1 - (D("1.075") ** -31))
    for y in range(4, 35):
        assert abs(_yearly(sched, y) - exact) < D("10000"), y
    # First amortizing year's principal: 130,000 (matches DBC's 2032 row).
    assert _yearly(sched, 4, "principal_paid") == D("130000")


def test_bond_factor_is_annual_payment_over_twelve() -> None:
    f = monthly_equivalent_ds_per_dollar(rate_pct=7.5, amort_years=31, terms=_bond_terms())
    annual_factor = D("0.075") / (1 - (D("1.075") ** -31))
    assert abs(f * 12 - annual_factor) < D("0.0000001")
    # Annual pay costs more per year than monthly pay at the same rate.
    assert f > monthly_equivalent_ds_per_dollar(
        rate_pct=7.5, amort_years=31, terms=PaymentTerms())


# ── Other shapes ─────────────────────────────────────────────────────────────

def test_equal_principal_quarterly() -> None:
    t = PaymentTerms(interest_every_months=3, principal_every_months=3,
                     amortization="equal_principal")
    sched = build_loan_schedule(
        principal=D("1200000"), phases=_io_then_pi(0, 6.0, 10)[1:], n_months=120,
        base_rate_pct=6.0, base_amort_years=10, terms=t,
    )
    pays = [r for r in sched.rows if r.debt_service]
    assert [r.loan_month for r in pays[:3]] == [2, 5, 8]
    assert all(r.principal_paid == D("30000") for r in pays)  # 1.2M / 40
    assert pays[0].interest_paid == D("18000")  # 1.2M × 6% / 4
    assert pays[1].interest_paid == D("17550")  # 1.17M × 6% / 4
    assert sched.rows[-1].balance_end == 0


def test_custom_schedule_and_balloon_remainder() -> None:
    t = PaymentTerms(principal_every_months=12, interest_every_months=12,
                     amortization="custom",
                     principal_schedule_pct=(D("10"), D("20")))
    sched = build_loan_schedule(
        principal=D("1000000"), phases=_io_then_pi(0, 5.0, 3)[1:], n_months=36,
        base_rate_pct=5.0, base_amort_years=3, terms=t,
    )
    assert sched.rows[11].principal_paid == D("100000")
    assert sched.rows[23].principal_paid == D("200000")
    assert sched.rows[35].principal_paid == D("700000")  # remainder at the end
    assert sched.rows[11].interest_paid == D("50000")


def test_pre_funded_phase_has_no_payments() -> None:
    phases = [
        {"start_loan_month": 0, "end_loan_month": 18, "carry_type": "interest_reserve",
         "rate_pct": 7.0},
        {"start_loan_month": 18, "end_loan_month": None, "carry_type": "pi",
         "rate_pct": 7.0, "amort_term_years": 30},
    ]
    sched = build_loan_schedule(
        principal=D("1000000"), phases=phases, n_months=48, base_rate_pct=7.0,
        base_amort_years=30, terms=_bond_terms(),
    )
    assert all(r.debt_service == 0 for r in sched.rows[:18])
    # First coupon after IR ends lands on the loan's 6-month calendar (month 23).
    assert next(r.loan_month for r in sched.rows if r.debt_service) == 23


# ── Cashflow-engine wiring helpers ───────────────────────────────────────────

class _Mod:
    def __init__(self, *, carry: dict, source: dict, start: str = "acquisition") -> None:
        self.id = uuid.uuid4()
        self.label = "Bond"
        self.vehicle_type = "debt"
        self.carry = carry
        self.source = source
        self.active_phase_start = start


_BOND_CARRY = {
    "schedule": [
        {"label": "IO", "carry_type": "io_only", "duration": {"type": "months", "months": 48},
         "rate_pct": 7.5},
        {"label": "PI", "carry_type": "pi", "duration": {"type": "remainder"},
         "rate_pct": 7.5, "amort_term_years": 31},
    ],
    "payments": {"interest_every_months": 6, "principal_every_months": 12,
                 "principal_round_to": 5000},
}


def test_custom_factor_none_for_default_loans() -> None:
    m = _Mod(carry={"schedule": _BOND_CARRY["schedule"]},
             source={"amount": "1000000", "interest_rate_pct": 7.5})
    assert _custom_ds_factor(m) is None


def test_custom_factor_uses_amortizing_phase_not_io() -> None:
    m = _Mod(carry=_BOND_CARRY, source={"amount": "14730000", "interest_rate_pct": 7.5})
    f = _custom_ds_factor(m)
    assert abs(f * 12 - D("0.075") / (1 - (D("1.075") ** -31))) < D("0.0000001")
    # DSCR denominator and fixed-debt total use the same factor.
    assert _scheduled_operation_ds([m], {m.id}) == (D("14730000") * f).quantize(D("0.000001"))
    m.source["auto_size"] = False
    assert _sum_fixed_debt_ds_annual([m]) == (D("14730000") * f).quantize(D("0.000001")) * 12


def test_simple_form_loan_with_payments_gets_a_schedule() -> None:
    m = _Mod(
        carry={"phases": [{"name": "construction", "carry_type": "io_only"},
                          {"name": "operation", "carry_type": "pi"}],
               "payments": {"principal_every_months": 12, "interest_every_months": 12}},
        source={"amount": "1000000", "interest_rate_pct": 6.0, "amort_term_years": 25},
    )
    sched = _effective_carry_schedule(m)
    assert [p["carry_type"] for p in sched] == ["io_only", "pi"]
    assert sched[-1]["amort_term_years"] == 25
    # Without payments the simple-form loan keeps the two-phase constants.
    m.carry = {"phases": m.carry["phases"]}
    assert _effective_carry_schedule(m) == []


def test_custom_payment_balance_follows_rounded_schedule() -> None:
    m = _Mod(carry=_BOND_CARRY, source={"amount": "14730000", "interest_rate_pct": 7.5})
    assert _custom_payment_balance(m, [], 48) == D("14730000")
    assert _custom_payment_balance(m, [], 60) == D("14600000")  # after 130,000
    default = _Mod(carry={"schedule": _BOND_CARRY["schedule"]},
                   source={"amount": "14730000"})
    assert _custom_payment_balance(default, [], 60) is None


# ── Issue price → original issue discount ───────────────────────────────────

@pytest.mark.parametrize("price,expected", [
    (None, D("0")), ("", D("0")), (100, D("0")), (151, D("0")), (0, D("0")),
    (94, D("0.06")), ("97.5", D("0.025")),
    # Above par: a premium, read as a negative discount (250 leftover 1).
    (120, D("-0.2")), ("103.25", D("-0.0325")),
])
def test_oid_rate(price, expected) -> None:
    m = _Mod(carry={}, source={"issue_price_pct": price})
    assert _resolve_oid_rate(m) == expected


def test_absurd_terms_are_clamped_not_looped() -> None:
    """Guard rail: a typo like 10,000,000-year amortization must not hang compute."""
    f = monthly_equivalent_ds_per_dollar(rate_pct=6.0, amort_years=10_000_000, terms=PaymentTerms())
    assert f > 0
    t = payment_terms_from_carry({"payments": {
        "amortization": "custom", "principal_schedule_pct": [1] * 1_000_000}})
    assert len(t.principal_schedule_pct) == 1200
    sched = build_loan_schedule(
        principal=D("1000"), phases=_io_then_pi(0, 6.0, 30)[1:], n_months=10**9,
        base_rate_pct=6.0, base_amort_years=30, terms=PaymentTerms(),
    )
    assert len(sched.rows) == 2400


def test_set_aside_smooths_payments_and_sums_to_them() -> None:
    """The cash flow books monthly set-asides: interest as it accrues, each
    principal payment in equal parts over its interval. Same total."""
    sched = build_loan_schedule(
        principal=D("14730000"), phases=_io_then_pi(48, 7.5, 31), n_months=420,
        base_rate_pct=7.5, base_amort_years=31, terms=_bond_terms(),
    )
    sa = sched.set_aside_by_month()
    assert set(sa) == set(range(420))  # every month carries a set-aside
    assert sa[0] == D("92062.500000")  # 14.73M × 7.5% / 12
    for y in range(35):
        year_paid = _yearly(sched, y)
        year_set = sum((sa[m] for m in range(y * 12, y * 12 + 12)), D("0"))
        assert abs(year_paid - year_set) < D("0.01"), y
    # Bond year 5: 130,000 principal → 10,833.33 a month on top of interest.
    assert abs(sched.rows[50].principal_set_aside - D("130000") / 12) < D("0.001")


def test_monthly_loan_set_aside_equals_payments() -> None:
    sched = build_loan_schedule(
        principal=D("1000000"), phases=_io_then_pi(12, 6.0, 30), n_months=60,
        base_rate_pct=6.0, base_amort_years=30, terms=PaymentTerms(),
    )
    paid = sched.debt_service_by_month()
    sa = sched.set_aside_by_month()
    assert all(abs(paid[m] - sa[m]) < D("0.000002") for m in paid)
