"""Debt drawer "Payments" block → carry.payments (FOLLOWUPS 250 slice A)."""
from __future__ import annotations

import pytest
from starlette.datastructures import FormData

from app.engines.loan_schedule import payment_terms_from_carry
from app.services.model_builder_forms.capital_module import parse_payments_form

pytestmark = pytest.mark.unit


def test_all_defaults_store_nothing() -> None:
    form = FormData([
        ("payments_interest_every_months", "1"),
        ("payments_principal_every_months", "1"),
        ("payments_amortization", "level"),
        ("payments_principal_round_to", ""),
    ])
    assert parse_payments_form(form) == {}


def test_bond_settings_round_trip_through_engine_parser() -> None:
    form = FormData([
        ("payments_interest_every_months", "6"),
        ("payments_principal_every_months", "12"),
        ("payments_amortization", "level"),
        ("payments_principal_round_to", "5,000"),
    ])
    pay = parse_payments_form(form)
    assert pay == {"interest_every_months": 6, "principal_every_months": 12,
                   "principal_round_to": 5000.0}
    terms = payment_terms_from_carry({"payments": pay})
    assert terms.interest_every_months == 6 and terms.principal_every_months == 12


def test_custom_schedule_parses_percent_list() -> None:
    form = FormData([
        ("payments_amortization", "custom"),
        ("payments_principal_schedule_pct", "2, 2.5%; 3 ,, x"),
    ])
    assert parse_payments_form(form) == {
        "amortization": "custom", "principal_schedule_pct": [2.0, 2.5, 3.0],
    }


def test_custom_with_empty_list_falls_back_to_level() -> None:
    form = FormData([("payments_amortization", "custom"),
                     ("payments_principal_schedule_pct", "")])
    assert parse_payments_form(form) == {}


def test_unsupported_frequency_ignored() -> None:
    form = FormData([("payments_interest_every_months", "5")])
    assert parse_payments_form(form) == {}


def test_coverage_fields() -> None:
    from app.services.model_builder_forms.capital_module import parse_coverage_form

    assert parse_coverage_form(FormData([
        ("source_dscr_test", "stabilized"), ("source_counts_in_coverage", "1"),
    ])) == {}
    assert parse_coverage_form(FormData([
        ("source_dscr_test", "every_year"), ("source_dscr_test_from_year", "2"),
        ("source_dscr_test_to_year", "20"), ("source_par_round_to", "5,000"),
    ])) == {"dscr_test": "every_year", "dscr_test_from_year": 2, "dscr_test_to_year": 20,
            "counts_in_coverage": False, "par_round_to": 5000.0}
