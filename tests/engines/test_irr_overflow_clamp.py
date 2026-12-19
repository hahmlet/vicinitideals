"""Regression: waterfall IRR must never overflow the party_irr_pct column.

Production bug (observed): a degenerate cash-flow series (near-zero equity vs
a huge distribution) made pyxirr return an astronomically large IRR
(~1.3e12 %). party_irr_pct is NUMERIC(18, 6) — values must round to abs
< 10^12 — so the bulk INSERT INTO waterfall_results failed with
``asyncpg.exceptions.NumericValueOutOfRangeError`` and 500'd the whole
compute.

Fix: ``_compute_xirr_pct`` drops non-finite and astronomically large IRRs to
None instead of returning a value that overflows the column.

Run:
    uv run pytest tests/engines/test_irr_overflow_clamp.py -m unit -v
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.engines.waterfall import _IRR_PCT_LIMIT, _compute_xirr_pct


@pytest.mark.unit
def test_normal_irr_returns_finite_value() -> None:
    """A sane series still produces a real IRR — the clamp must not over-fire."""
    # -$1.0M at month 0, +$1.2M at month 12 → ~20%/yr.
    pct = _compute_xirr_pct({0: Decimal("-1000000"), 12: Decimal("1200000")})
    assert pct is not None
    assert Decimal("10") < pct < Decimal("30")


@pytest.mark.unit
def test_large_but_in_range_irr_not_clamped() -> None:
    """A high-but-real IRR (a few hundred %) is below the limit → kept."""
    # -$1k at month 0, +$6k at month 12 → ~500%/yr.
    pct = _compute_xirr_pct({0: Decimal("-1000"), 12: Decimal("6000")})
    assert pct is not None
    assert pct < _IRR_PCT_LIMIT


@pytest.mark.unit
def test_degenerate_huge_irr_clamped_to_none() -> None:
    """Near-zero outflow vs a giant inflow → IRR explodes past the column
    limit. Must clamp to None rather than return a value that overflows
    NUMERIC(18, 6) and 500s the compute."""
    pct = _compute_xirr_pct({0: Decimal("-100"), 12: Decimal("100000000000000")})
    assert pct is None


@pytest.mark.unit
def test_all_positive_series_returns_none() -> None:
    """No sign change → no IRR (and certainly no overflow)."""
    assert _compute_xirr_pct({0: Decimal("1000"), 12: Decimal("2000")}) is None


@pytest.mark.unit
def test_empty_series_returns_none() -> None:
    assert _compute_xirr_pct({}) is None


# ── Project IRR (cashflow._compute_xirr → operational_outputs) ───────────────
# Same overflow, other column: daily CI 2026-12-11 (test_phase_b_debt
# perm_only_6mo) — the perm loan funded all but $0.17, the levered IRR came out
# ~1.98e14 %, and INSERT INTO operational_outputs 500'd the compute.


@pytest.mark.unit
def test_project_irr_under_one_dollar_in_is_zero() -> None:
    from app.engines.cashflow import _compute_xirr

    series = [Decimal("-0.17")] + [Decimal("0")] * 30 + [Decimal("5000000")]
    assert _compute_xirr(series) == Decimal("0")


@pytest.mark.unit
def test_project_irr_astronomical_rate_is_zero() -> None:
    from app.engines.cashflow import _compute_xirr

    series = [Decimal("-5"), Decimal("5000000")]  # x1,000,000 in a month
    assert _compute_xirr(series) == Decimal("0")


@pytest.mark.unit
def test_project_irr_normal_series_unchanged() -> None:
    from app.engines.cashflow import _compute_xirr

    series = [Decimal("-1000000")] + [Decimal("0")] * 11 + [Decimal("1200000")]
    pct = _compute_xirr(series)
    assert Decimal("19") < pct < Decimal("21")


@pytest.mark.unit
@pytest.mark.parametrize("payout", ["1000", "100000", "5000000"])
def test_an_irr_too_large_to_round_is_dropped_not_raised(payout: str) -> None:
    """A dollar of equity repaid a month later many times over is an IRR of
    1e35 and up: past what a Decimal can be rounded to, so the size check has
    to come first. Calculate returned an error on such a deal (Dec 2026: a
    loan that covered all but a few dollars of the costs)."""
    assert _compute_xirr_pct({0: Decimal("-1"), 1: Decimal(payout)}) is None
