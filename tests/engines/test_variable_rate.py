"""A loan whose rate floats on an index, with a rate cap (FOLLOWUPS 285
slice 10): the settings, the rate the loan pays, the escrow as a yearly fee
and the stored result. Pure arithmetic; the engine tests are in
tests/engines/test_variable_rate_engine.py."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from app.engines.loan_fees import fees_from_source
from app.engines.variable_rate import (
    ESCROW_FEE_LABEL,
    apply_rate,
    build_result,
    read_variable_rate,
)

pytestmark = pytest.mark.unit

FULL = {"index_pct": 3.25, "index_label": " SIFMA ", "spread_pct": 0.1, "cap_strike_pct": 4.5,
        "cap_term_years": 5, "cap_cost_pct": 1.5, "cap_escrow_pct": 125}


def test_no_block_or_no_index_is_a_fixed_rate_loan() -> None:
    assert read_variable_rate(None) is None
    assert read_variable_rate({"interest_rate_pct": 5}) is None
    assert read_variable_rate({"variable_rate": {"spread_pct": 1.0, "cap_strike_pct": 4}}) is None
    assert read_variable_rate({"variable_rate": {"index_pct": "abc"}}) is None
    assert read_variable_rate({"variable_rate": {"index_pct": 40}}) is None
    assert read_variable_rate({"variable_rate": {"index_pct": 0}}) is None      # a rate of nothing
    assert apply_rate({"interest_rate_pct": 5}, {"io_rate_pct": 5}) is None


def test_the_settings_as_read_and_as_stored() -> None:
    terms = read_variable_rate({"variable_rate": FULL})
    assert terms.as_dict() == {**FULL, "index_label": "SIFMA"}
    assert terms.pay_rate_pct == D("3.35") and terms.max_rate_pct == D("4.6")
    assert not terms.capped
    # 1.5% x 125% over 5 years = 0.375% of the loan a year.
    assert terms.escrow_fee_rate_pct == D("0.375")
    assert terms.cap_cost(D("10000000")) == D("150000")

    # The cap's term, cost and escrow go with the cap; the escrow needs both.
    no_cap = read_variable_rate({"variable_rate": {**FULL, "cap_strike_pct": None}})
    assert no_cap.as_dict() == {"index_pct": 3.25, "index_label": "SIFMA", "spread_pct": 0.1}
    assert no_cap.max_rate_pct is None and no_cap.escrow_fee_rate_pct == 0
    assert no_cap.cap_cost(D("10000000")) == 0
    no_term = read_variable_rate({"variable_rate": {**FULL, "cap_term_years": ""}})
    assert "cap_escrow_pct" not in no_term.as_dict() and no_term.escrow_fee_rate_pct == 0
    # An index of zero with a spread is still a rate.
    assert read_variable_rate({"variable_rate": {"index_pct": 0, "spread_pct": 1.25}}).pay_rate_pct == D("1.25")


def test_an_index_above_the_cap_pays_the_cap() -> None:
    terms = read_variable_rate({"variable_rate": {**FULL, "index_pct": 6.0}})
    assert terms.capped and terms.pay_rate_pct == D("4.6") == terms.max_rate_pct


def test_the_rate_is_written_over_every_rate_the_loan_holds() -> None:
    source = {"interest_rate_pct": 5.4, "amount": "1000000", "variable_rate": FULL}
    carry = {
        "io_rate_pct": 5.4,
        "schedule": [
            {"label": "Budget", "carry_type": "interest_reserve", "rate_pct": 5.4},
            {"label": "IO", "carry_type": "io_only", "rate_pct": None},
            {"label": "PI", "carry_type": "pi", "rate_pct": 6.0, "amort_term_years": 30},
        ],
        "phases": [{"name": "construction", "io_rate_pct": 7.0}, {"name": "operation"}],
        "payments": {"interest_every_months": 6},
    }
    new_source, new_carry = apply_rate(source, carry)
    assert new_source == {**source, "interest_rate_pct": 3.35}
    assert new_carry["io_rate_pct"] == 3.35
    assert [p["rate_pct"] for p in new_carry["schedule"]] == [3.35, None, 3.35]   # a blank stays blank
    assert new_carry["phases"] == [{"name": "construction", "io_rate_pct": 3.35}, {"name": "operation"}]
    assert new_carry["payments"] == {"interest_every_months": 6}
    assert source["interest_rate_pct"] == 5.4 and carry["schedule"][2]["rate_pct"] == 6.0   # inputs untouched
    # Already there: nothing to write.
    assert apply_rate(new_source, new_carry) is None
    # A loan with no carry block at all.
    assert apply_rate({"variable_rate": FULL}, None) == ({"variable_rate": FULL, "interest_rate_pct": 3.35}, {})


def test_the_escrow_is_a_yearly_fee_on_the_original_amount_outside_coverage() -> None:
    fees = fees_from_source({
        "annual_fees": [{"label": "Liquidity fee", "rate_pct": 0.25}],
        "variable_rate": FULL,
    })
    assert [f.label for f in fees] == ["Liquidity fee", ESCROW_FEE_LABEL]
    escrow = fees[-1]
    assert escrow.rate_pct == D("0.375") and escrow.basis == "original"
    assert escrow.counts_in_coverage is False and escrow.applies == "always"
    # No cost or no share to set aside: no fee. No block: as before.
    assert fees_from_source({"variable_rate": {**FULL, "cap_escrow_pct": None}}) == ()
    assert fees_from_source({"variable_rate": {"index_pct": 3}}) == ()
    assert [f.label for f in fees_from_source({"annual_fees": [{"label": "A", "rate_pct": 1}]})] == ["A"]


def test_the_stored_result() -> None:
    terms = read_variable_rate({"variable_rate": FULL})
    result = build_result(terms, amount=D("10000000"), test_rate_pct=D("5.95"),
                          counted_fee_rate_pct=D("0.6"))
    assert result == {
        "index_pct": 3.25, "spread_pct": 0.1, "pay_rate_pct": 3.35, "at_the_cap": False,
        "cap_strike_pct": 4.5, "cap_term_years": 5, "max_rate_pct": 4.6,
        "extra_interest_at_cap": "125000",          # 1.25 points on $10,000,000
        "cap_cost": "150000", "escrow_annual": "37500",
        "test_rate_pct": 5.95, "max_rate_with_fees_pct": 5.2, "test_covers_cap": True,
    }
    # A test below the cap's own rate does not cover it; no test, no verdict.
    assert build_result(terms, amount=D("1"), test_rate_pct=D("5.0"),
                        counted_fee_rate_pct=D("0.6"))["test_covers_cap"] is False
    assert build_result(terms, amount=D("1"))["test_covers_cap"] is None
    # No cap: nothing bounds the rate.
    bare = build_result(read_variable_rate({"variable_rate": {"index_pct": 3.25}}), amount=D("10000000"),
                        test_rate_pct=D("5.25"))
    assert bare["max_rate_pct"] is None and bare["extra_interest_at_cap"] is None
    assert bare["cap_cost"] == "0" and bare["escrow_annual"] == "0" and bare["test_covers_cap"] is None


def test_an_index_that_moves_year_to_year() -> None:
    terms = read_variable_rate({"variable_rate": {**FULL, "index_later_years": [3.5, 4.0, 9.0]}})
    assert terms.as_dict()["index_later_years"] == [3.5, 4.0, 9.0]
    # Year 1 on the first index; later years as typed, never above the cap; the last carries on.
    assert [terms.pay_rate_for_year(y) for y in (1, 2, 3, 4, 5, 30)] == [
        D("3.35"), D("3.6"), D("4.1"), D("4.6"), D("4.6"), D("4.6")]
    assert terms.pay_rate_pct == D("3.35") and terms.moves
    assert [terms.rate_shift(m) for m in (0, 11, 12, 24, 36, 400)] == [
        D("0"), D("0"), D("0.25"), D("0.75"), D("1.25"), D("1.25")]
    result = build_result(terms, amount=D("10000000"))
    assert result["rates_by_year"] == [3.35, 3.6, 4.1, 4.6]
    assert result["highest_rate_pct"] == 4.6 and result["highest_year"] == 4

    # Typed as text; a figure that cannot be read drops the whole list.
    typed = read_variable_rate({"variable_rate": {"index_pct": 3, "index_later_years": " 3.5, 4%; 4.5 "}})
    assert typed.index_later_years == (D("3.5"), D("4"), D("4.5"))
    assert read_variable_rate({"variable_rate": {"index_pct": 3, "index_later_years": "3.5, x"}}).index_later_years == ()
    assert read_variable_rate({"variable_rate": {"index_pct": 3, "index_later_years": [3.5, 99]}}).index_later_years == ()
    # The same index every year does not move the rate; nor does one held at the cap.
    flat = read_variable_rate({"variable_rate": {"index_pct": 3, "index_later_years": [3, 3]}})
    assert not flat.moves and "rates_by_year" not in build_result(flat, amount=D("1"))
    held = read_variable_rate({"variable_rate": {"index_pct": 6, "cap_strike_pct": 4.5,
                                                 "index_later_years": [7, 8]}})
    assert not held.moves
    assert not read_variable_rate({"variable_rate": FULL}).moves


def test_caps_bought_before_the_loan_is_paid_off() -> None:
    terms = read_variable_rate({"variable_rate": FULL})          # a cap lasts 5 years
    assert [terms.renewals_before(m) for m in (0, 1, 60, 61, 120, 121, 180)] == [0, 0, 0, 1, 1, 2, 2]
    assert read_variable_rate({"variable_rate": {"index_pct": 3}}).renewals_before(500) == 0


def test_a_cap_bought_for_less_than_its_term_costs_its_share() -> None:
    """FOLLOWUPS 322 (S2): a ten-year hold whose loan is paid off 121
    months in bought a second five-year cap at month 120 for one month, at
    the whole cap's price. A cap bought for less than a full term costs the
    months it covers over the cap's term."""
    terms = read_variable_rate({"variable_rate": FULL})          # 5 years, 1.5% of the loan
    amount = D("2000000")
    full = terms.cap_cost(amount)
    assert full == D("30000")
    assert terms.replacement_cost(amount, 60) == 0                # runs out at payoff: none bought
    assert terms.replacement_cost(amount, 61) == full / 60        # one month of the next cap
    assert terms.replacement_cost(amount, 120) == full            # a full second term
    assert terms.replacement_cost(amount, 121) == full + full / 60
    assert terms.replacement_cost(amount, 150) == full + full / 2
    assert read_variable_rate({"variable_rate": {"index_pct": 3}}).replacement_cost(amount, 500) == 0


def test_a_moving_rate_changes_the_interest_not_the_principal() -> None:
    from app.engines.loan_schedule import PaymentTerms, build_loan_schedule

    terms = read_variable_rate({"variable_rate": {"index_pct": 4, "index_later_years": [5, 3]}})
    phases = [{"start_loan_month": 0, "end_loan_month": None, "carry_type": "pi",
               "rate_pct": 4.0, "amort_term_years": 30}]

    def lay_out(shift):
        return build_loan_schedule(principal=D("1000000"), phases=phases, n_months=48,
                                   base_rate_pct=4.0, base_amort_years=30, terms=PaymentTerms(),
                                   rate_shift=shift)

    flat, moved = lay_out(None), lay_out(terms.rate_shift)
    assert [r.principal_paid for r in moved.rows] == [r.principal_paid for r in flat.rows]
    assert [r.balance_end for r in moved.rows] == [r.balance_end for r in flat.rows]
    for r_flat, r_moved in zip(flat.rows, moved.rows):
        opening = r_flat.balance_end + r_flat.principal_paid
        points = D("0") if r_flat.loan_month < 12 else D("1") if r_flat.loan_month < 24 else D("-1")
        assert abs(r_moved.interest_paid - r_flat.interest_paid - opening * points / 1200) < D("0.01")
