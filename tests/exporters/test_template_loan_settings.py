"""A saved template keeps a loan's lender settings and drops what belongs to
the deal it was saved from (FOLLOWUPS 285): the engine's results, and one
property's own dollar figures inside those settings."""
from __future__ import annotations

import pytest

from app.exporters.template_export import _strip_capital_modules


@pytest.mark.unit
def test_a_template_drops_the_source_deals_results_and_its_propertys_figures() -> None:
    loan = {
        "label": "Senior", "vehicle_type": "debt",
        "source": {
            "amount": "9500000", "interest_rate_pct": 5.4, "auto_size": True,
            "binding_constraint": "gap_fill",
            "annual_fees": [{"label": "Servicing", "rate_pct": 0.22}],
            "underwriting": {"vacancy_floor_pct": 5.0, "property_tax_annual": 185000.0},
            "sizing_tests": {"payment": "amortizing", "appraised_value": 41500000.0},
            "refi_test": {"at_year": 10, "rate_pct": 7.0, "added_tax_annual": 185000.0},
            "stack_tests": {"taxable_share_max_pct": 25.0},
            "tax_status": "tax_exempt", "financing_group": "Agency",
            "tax_checks": {"private_use_amount": 250000.0, "set_aside": "20_50"},
            "tax_check_result": {"warnings": 2},
            "variable_rate": {"index_pct": 3.25, "cap_strike_pct": 4.5},
            "variable_rate_result": {"pay_rate_pct": 3.25},
            # Names one of the source deal's own properties: cannot follow the template.
            "pass_extra": {"from": "5d0c0f6e-0000-0000-0000-000000000001"},
            "leftover_cash": {"share_pct": 75, "share_of": "pool",
                              "fee_after": {"annual_amount": 55000, "growth_pct": 3}},
            "conversion": {"at": "operation_stabilized", "pay_down": True},
            # From the source deal's last compute:
            "conversion_result": {"passes": False, "paid_down": "571429"},
            "sizing_summary": {"binding": "dscr"}, "refi_test_result": {"passes": True},
            "stack_test_result": {"passes": True}, "loan_cost": {"tic_pct": 5.6},
            "coverage_by_year": [{"year": 1}], "underwriting_noi": {"underwritten_noi": 1.0},
            "leftover_cash_fee_paid": {"total": "55000"}, "dscr_binding_year": 3,
            "fund_cap_excess": "12.00",
        },
        "carry": {"carry_type": "pi", "io_rate_pct": 5.4},
    }
    only_value = {"label": "Second", "source": {"sizing_tests": {"appraised_value": 1.0}}}
    untouched = {"label": "Owner", "vehicle_type": "equity", "source": {"is_residual": True}}

    senior, second, owner = _strip_capital_modules([loan, only_value, untouched])
    assert senior["source"] == {
        "amount": None, "interest_rate_pct": None, "auto_size": True,
        "binding_constraint": "gap_fill",
        "annual_fees": [{"label": "Servicing", "rate_pct": 0.22}],
        "underwriting": {"vacancy_floor_pct": 5.0},
        "sizing_tests": {"payment": "amortizing"},
        "refi_test": {"at_year": 10, "rate_pct": 7.0},
        "stack_tests": {"taxable_share_max_pct": 25.0},
        "tax_status": "tax_exempt", "financing_group": "Agency",
        "tax_checks": {"set_aside": "20_50"},
        "variable_rate": {"index_pct": 3.25, "cap_strike_pct": 4.5},
        "leftover_cash": {"share_pct": 75, "share_of": "pool",
                          "fee_after": {"annual_amount": 55000, "growth_pct": 3}},
        "conversion": {"at": "operation_stabilized", "pay_down": True},
    }
    assert senior["carry"] == {"carry_type": "pi", "io_rate_pct": None}
    assert second["source"] == {}           # nothing but the appraisal: no block left
    assert owner["source"] == {"is_residual": True}
    assert "sizing_summary" in loan["source"]   # the input is not changed
