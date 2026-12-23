"""Model Settings → Operating Reserve sizing rule / fixed amount / earnings (250 B)."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from starlette.datastructures import FormData

from app.api.routers.ui_model_builder import _apply_reserve_settings

pytestmark = pytest.mark.unit


def _inputs() -> SimpleNamespace:
    return SimpleNamespace(operation_reserve_sizing="months",
                           operation_reserve_fixed_amount=None,
                           operation_reserve_earnings_rate_pct=None)


def test_fields_saved() -> None:
    i = _inputs()
    _apply_reserve_settings(i, FormData([
        ("operation_reserve_sizing", "tax_exempt_lesser_of"),
        ("operation_reserve_fixed_amount", "150,000"),
        ("operation_reserve_earnings_rate_pct", "2.25"),
    ]))
    assert i.operation_reserve_sizing == "tax_exempt_lesser_of"
    assert i.operation_reserve_fixed_amount == Decimal("150000")
    assert i.operation_reserve_earnings_rate_pct == Decimal("2.25")


def test_bad_values_fall_back() -> None:
    i = _inputs()
    _apply_reserve_settings(i, FormData([
        ("operation_reserve_sizing", "whatever"),
        ("operation_reserve_fixed_amount", "-5"),
        ("operation_reserve_earnings_rate_pct", "0"),
    ]))
    assert i.operation_reserve_sizing == "months"
    assert i.operation_reserve_fixed_amount is None
    assert i.operation_reserve_earnings_rate_pct is None


def test_absent_fields_untouched() -> None:
    i = _inputs()
    i.operation_reserve_sizing = "fixed"
    _apply_reserve_settings(i, FormData([("operation_reserve_months", "6")]))
    assert i.operation_reserve_sizing == "fixed"


def test_yield_cap_tick_saved_and_cleared() -> None:
    """250 leftover 3: the "No more than the bonds' yield" box. Its sentinel
    marks it on the form; ticked saves true, unticked saves false, a form
    without it leaves the stored value alone."""
    i = _inputs()
    i.operation_reserve_earnings_yield_capped = False
    _apply_reserve_settings(i, FormData([
        ("operation_reserve_earnings_yield_capped_present", "1"),
        ("operation_reserve_earnings_yield_capped", "1"),
    ]))
    assert i.operation_reserve_earnings_yield_capped is True
    _apply_reserve_settings(i, FormData([("operation_reserve_months", "6")]))
    assert i.operation_reserve_earnings_yield_capped is True
    _apply_reserve_settings(i, FormData([("operation_reserve_earnings_yield_capped_present", "1")]))
    assert i.operation_reserve_earnings_yield_capped is False
