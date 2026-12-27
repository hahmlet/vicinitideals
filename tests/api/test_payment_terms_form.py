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


def test_leftover_cash_fields() -> None:
    """250 D: "How it's paid" → source.leftover_cash (None = on a schedule)."""
    from app.engines.equity_flows import leftover_cash_terms
    from app.services.model_builder_forms.capital_module import parse_leftover_cash_form

    assert parse_leftover_cash_form(FormData([("source_payment_type", "scheduled"),
                                              ("source_leftover_share_pct", "50")])) is None
    assert parse_leftover_cash_form(FormData([("source_payment_type", "leftover_cash"),
                                              ("source_leftover_share_pct", "")])) == {}
    lc = parse_leftover_cash_form(FormData([("source_payment_type", "leftover_cash"),
                                            ("source_leftover_share_pct", "50"),
                                            ("source_leftover_compounds", "1")]))
    assert lc == {"share_pct": 50.0, "compounds": True}
    terms = leftover_cash_terms({"leftover_cash": lc, "interest_rate_pct": 6})
    assert terms is not None and terms.share == 0.5 and terms.compounds


def test_linked_issue_fields() -> None:
    """250 E: a name links loans into one issue; payoff order only with a name."""
    form = FormData([("payments_linked_issue", "  2027 bonds "),
                     ("payments_payoff_order", "2")])
    pay = parse_payments_form(form)
    assert pay == {"linked_issue": "2027 bonds", "payoff_order": 2}
    terms = payment_terms_from_carry({"payments": pay})
    assert (terms.linked_issue, terms.payoff_order) == ("2027 bonds", 2)
    assert parse_payments_form(FormData([("payments_linked_issue", ""),
                                         ("payments_payoff_order", "3")])) == {}
    assert parse_payments_form(FormData([("payments_linked_issue", "x"),
                                         ("payments_payoff_order", "0")]))["payoff_order"] == 1


def test_custom_schedule_keeps_zero_entries() -> None:
    form = FormData([("payments_amortization", "custom"),
                     ("payments_principal_schedule_pct", "0, 0, 50")])
    assert parse_payments_form(form) == {
        "amortization": "custom", "principal_schedule_pct": [0.0, 0.0, 50.0],
    }
    only_zero = FormData([("payments_amortization", "custom"),
                          ("payments_principal_schedule_pct", "0")])
    assert parse_payments_form(only_zero) == {}


def test_fund_cap_fields() -> None:
    """250 F: one cost group and the most of it the loan may fund."""
    from app.services.model_builder_forms.capital_module import parse_fund_caps_form

    form = FormData([("source_fund_cap_group", "total_finance_costs"),
                     ("source_fund_cap_pct", "2")])
    assert parse_fund_caps_form(form) == [{"buckets": ["total_finance_costs"], "max_pct": 2.0}]
    for group, pct in (("", "2"), ("total_finance_costs", ""), ("nope", "2"),
                       ("total_finance_costs", "100")):
        assert parse_fund_caps_form(FormData([("source_fund_cap_group", group),
                                              ("source_fund_cap_pct", pct)])) == []


def test_annual_fee_rows() -> None:
    """FOLLOWUPS 285: yearly fees on the balance. A row without a rate is
    dropped; an unticked box is a fee that does not count in coverage."""
    from app.engines.loan_fees import fees_from_source
    from app.services.model_builder_forms.capital_module import parse_annual_fees_form

    form = FormData([
        ("source_fee_label_0", "Credit enhancement fee"), ("source_fee_rate_0", "0.45"),
        ("source_fee_basis_0", "outstanding"), ("source_fee_counts_0", "1"),
        ("source_fee_label_1", ""), ("source_fee_rate_1", "0.22"),
        ("source_fee_basis_1", "original"),
        ("source_fee_label_2", "Typed but no rate"), ("source_fee_rate_2", ""),
        ("source_fee_counts_2", "1"),
    ])
    fees = parse_annual_fees_form(form)
    assert fees == [
        {"label": "Credit enhancement fee", "rate_pct": 0.45, "basis": "outstanding",
         "counts_in_coverage": True},
        {"label": "Annual fee", "rate_pct": 0.22, "basis": "original",
         "counts_in_coverage": False},
    ]
    # What is stored is what the engine reads.
    assert [f.label for f in fees_from_source({"annual_fees": fees})] == [
        "Credit enhancement fee", "Annual fee"]
    assert parse_annual_fees_form(FormData([])) == []


def test_annual_fee_dollar_floor_and_cap() -> None:
    """FOLLOWUPS 309: an issuer fee's yearly floor and cap in dollars;
    blank boxes store nothing, so an old fee reads back unchanged."""
    from app.services.model_builder_forms.capital_module import parse_annual_fees_form

    fees = parse_annual_fees_form(FormData([
        ("source_fee_label_0", "Issuer fee"), ("source_fee_rate_0", "0.015"),
        ("source_fee_basis_0", "original"), ("source_fee_counts_0", "1"),
        ("source_fee_min_0", "$500"), ("source_fee_max_0", "10,000"),
        ("source_fee_label_1", "Servicing"), ("source_fee_rate_1", "0.22"),
        ("source_fee_min_1", ""), ("source_fee_max_1", ""),
    ]))
    assert fees[0] == {"label": "Issuer fee", "rate_pct": 0.015, "basis": "original",
                       "counts_in_coverage": True, "min_annual": 500.0, "max_annual": 10000.0}
    assert "min_annual" not in fees[1] and "max_annual" not in fees[1]


def test_annual_fee_flat_dollars() -> None:
    """FOLLOWUPS 316: a blank rate with an "at least" amount is a flat yearly
    fee (a trustee's $4,500); a blank rate alone is still no fee."""
    from app.services.model_builder_forms.capital_module import parse_annual_fees_form

    fees = parse_annual_fees_form(FormData([
        ("source_fee_label_0", "Trustee fee"), ("source_fee_rate_0", ""),
        ("source_fee_counts_0", "1"), ("source_fee_min_0", "$4,500"), ("source_fee_max_0", ""),
        ("source_fee_label_1", "Nothing"), ("source_fee_rate_1", ""), ("source_fee_min_1", ""),
    ]))
    assert fees == [{"label": "Trustee fee", "rate_pct": 0.0, "basis": "outstanding",
                     "counts_in_coverage": True, "min_annual": 4500.0}]


def test_junior_bond_terms_on_a_leftover_cash_loan() -> None:
    """FOLLOWUPS 285 slice 5: the shared slice, interest only, lapsing
    interest and the fee behind the loan; untouched boxes store nothing."""
    from decimal import Decimal

    from app.engines.equity_flows import LeftoverFee, leftover_cash_terms
    from app.services.model_builder_forms.capital_module import parse_leftover_cash_form

    plain = parse_leftover_cash_form(FormData([
        ("source_payment_type", "leftover_cash"), ("source_leftover_share_pct", "75"),
        ("source_leftover_share_of", ""), ("source_leftover_fee_label", "Administrator fee"),
        ("source_leftover_fee_amount", ""), ("source_leftover_fee_growth_pct", "3"),
    ]))
    assert plain == {"share_pct": 75.0}

    lc = parse_leftover_cash_form(FormData([
        ("source_payment_type", "leftover_cash"), ("source_leftover_share_pct", "75"),
        ("source_leftover_share_of", "pool"), ("source_leftover_interest_only", "1"),
        ("source_leftover_lapses", "1"), ("source_leftover_fee_label", "Administrator fee"),
        ("source_leftover_fee_amount", "$55,000"), ("source_leftover_fee_growth_pct", "3"),
        ("source_leftover_fee_growth_years", "10"), ("source_leftover_fee_cumulative", "1"),
    ]))
    assert lc == {
        "share_pct": 75.0, "share_of": "pool", "pays": "interest", "cumulative": False,
        "fee_after": {"label": "Administrator fee", "annual_amount": 55000.0, "growth_pct": 3.0,
                      "growth_years": 10, "cumulative": True},
    }
    terms = leftover_cash_terms({"leftover_cash": lc, "interest_rate_pct": 7.5})
    assert (terms.pool, terms.interest_only, terms.cumulative) == (True, True, False)
    assert terms.fee == LeftoverFee(
        annual_amount=Decimal("55000"), growth=Decimal("0.03"), growth_years=10,
        cumulative=True, label="Administrator fee",
    )
    # A fee that is only a share of income (FOLLOWUPS 309): an incentive fee.
    incentive = parse_leftover_cash_form(FormData([
        ("source_payment_type", "leftover_cash"), ("source_leftover_share_pct", "100"),
        ("source_leftover_fee_label", "Incentive fee"), ("source_leftover_fee_amount", ""),
        ("source_leftover_fee_revenue_pct", "1"),
    ]))
    assert incentive["fee_after"] == {"label": "Incentive fee", "annual_amount": 0.0,
                                      "revenue_pct": 1.0}
    assert leftover_cash_terms({"leftover_cash": incentive}).fee.revenue_share == Decimal("0.01")
    # On a schedule: none of it is kept.
    assert parse_leftover_cash_form(FormData([
        ("source_payment_type", "scheduled"), ("source_leftover_share_of", "pool"),
        ("source_leftover_fee_amount", "55000"),
    ])) is None


def test_underwriting_fields() -> None:
    """FOLLOWUPS 285 slice 2: the lender's own NOI settings. Blank boxes and
    nonsense store nothing; what is stored is what the engine reads."""
    from app.engines.underwriting_noi import terms_from_source
    from app.services.model_builder_forms.capital_module import parse_underwriting_form

    form = FormData([
        ("source_uw_vacancy_floor_pct", "5"), ("source_uw_management_fee_floor_pct", ""),
        ("source_uw_replacement_reserve_per_unit", "300"),
        ("source_uw_property_tax_annual", "$185,000"),
        ("source_uw_other_deduction_annual", "0"), ("source_uw_noi_override_annual", ""),
    ])
    stored = parse_underwriting_form(form)
    assert stored == {"vacancy_floor_pct": 5.0, "replacement_reserve_per_unit": 300.0,
                      "property_tax_annual": 185000.0}
    assert terms_from_source({"underwriting": stored}).as_dict() == stored
    assert parse_underwriting_form(FormData([])) == {}
    assert parse_underwriting_form(FormData([("source_uw_vacancy_floor_pct", "150")])) == {}


def test_sizing_tests_fields() -> None:
    """FOLLOWUPS 285 slice 3: how the lender tests the loan's size. The
    untouched boxes store nothing; what is stored is what the engine reads."""
    from app.engines.sizing_tests import read_sizing_tests
    from app.services.model_builder_forms.capital_module import parse_sizing_tests_form

    form = FormData([
        ("source_st_payment", "amortizing"), ("source_st_amort_years", "35"),
        ("source_st_rate_addon_pct", "0.25"), ("source_st_appraised_value", "$41,500,000"),
        ("source_st_value_cap", "purchase_price"),
    ])
    stored = parse_sizing_tests_form(form)
    assert stored == {"payment": "amortizing", "amort_years": 35, "rate_addon_pct": 0.25,
                      "appraised_value": 41500000.0, "value_cap": "purchase_price"}
    assert read_sizing_tests({"sizing_tests": stored}).as_dict() == stored
    assert parse_sizing_tests_form(FormData([])) == {}
    # The usual payment: the years and the added rate have nothing to apply to.
    assert parse_sizing_tests_form(FormData([
        ("source_st_payment", ""), ("source_st_amort_years", "35"),
        ("source_st_rate_addon_pct", "0.25"), ("source_st_value_cap", ""),
    ])) == {}
    assert parse_sizing_tests_form(FormData([("source_st_appraised_value", "0")])) == {}


def test_refi_test_fields() -> None:
    """FOLLOWUPS 285: the refinance check needs the year and the rate; what
    is stored is what the engine reads."""
    from app.engines.refi_test import read_refi_test
    from app.services.model_builder_forms.capital_module import parse_refi_test_form

    form = FormData([
        ("source_rt_at_year", "10"), ("source_rt_rate_pct", "7"), ("source_rt_amort_years", ""),
        ("source_rt_dscr_min", "1.25"), ("source_rt_ltv_pct", ""), ("source_rt_cap_rate_pct", ""),
        ("source_rt_added_tax_annual", "$185,000"),
    ])
    stored = parse_refi_test_form(form)
    assert stored == {"at_year": 10, "rate_pct": 7.0, "dscr_min": 1.25, "added_tax_annual": 185000.0}
    assert read_refi_test({"refi_test": stored}).as_dict() == stored
    assert parse_refi_test_form(FormData([])) == {}
    # A rate without a year (or the other way round) is no check.
    assert parse_refi_test_form(FormData([("source_rt_rate_pct", "7")])) == {}
    assert parse_refi_test_form(FormData([("source_rt_at_year", "10")])) == {}
    # Replacing the loan on that date is a tick; its cost only counts when ticked.
    base = [("source_rt_at_year", "10"), ("source_rt_rate_pct", "7"), ("source_rt_cost_pct", "1.5")]
    assert parse_refi_test_form(FormData(base)) == {"at_year": 10, "rate_pct": 7.0}
    ticked = parse_refi_test_form(FormData(base + [("source_rt_replace", "1")]))
    assert ticked == {"at_year": 10, "rate_pct": 7.0, "replace": True, "cost_pct": 1.5}
    assert read_refi_test({"refi_test": ticked}).as_dict() == ticked


def test_stack_test_fields() -> None:
    """FOLLOWUPS 285 slice 6: the limits across all the loans, and the two
    marks on a loan (tax status, financing name). Set keys only."""
    from app.engines.stack_tests import read_stack_tests
    from app.services.model_builder_forms.capital_module import parse_stack_tests_form

    form = FormData([
        ("source_tax_status", "taxable"), ("source_financing_group", "  Agency "),
        ("source_sk_taxable_share_max_pct", "25%"), ("source_sk_combined_dscr_min", "1.10"),
        ("source_sk_combined_ltv_max_pct", ""),
    ])
    stored = parse_stack_tests_form(form)
    assert stored == {
        "stack_tests": {"taxable_share_max_pct": 25.0, "combined_dscr_min": 1.1},
        "tax_status": "taxable", "financing_group": "Agency",
    }
    assert read_stack_tests(stored).as_dict() == stored["stack_tests"]
    assert parse_stack_tests_form(FormData([])) == {}
    # A mark without a limit is kept; an unknown status is not.
    assert parse_stack_tests_form(FormData([
        ("source_tax_status", "municipal"), ("source_financing_group", "Agency"),
    ])) == {"financing_group": "Agency"}
    # Slice 10: the two typed facts for the tax warnings. Blank or unknown = not stored.
    assert parse_stack_tests_form(FormData([
        ("source_tx_private_use_amount", "$250,000"), ("source_tx_set_aside", "40_60"),
    ])) == {"tax_checks": {"private_use_amount": 250000.0, "set_aside": "40_60"}}
    assert parse_stack_tests_form(FormData([
        ("source_tx_private_use_amount", "0"), ("source_tx_set_aside", "30_70"),
    ])) == {}


def test_variable_rate_fields() -> None:
    """FOLLOWUPS 285 slice 10: a rate that floats on an index, with a rate
    cap. Set keys only; no index typed = a fixed rate."""
    from app.services.model_builder_forms.capital_module import parse_variable_rate_form

    form = FormData([
        ("source_vr_index_pct", "3.25"), ("source_vr_index_label", " SIFMA "),
        ("source_vr_spread_pct", "0.1"), ("source_vr_cap_strike_pct", "4.5%"),
        ("source_vr_cap_term_years", "5"), ("source_vr_cap_cost_pct", "1.5"),
        ("source_vr_cap_escrow_pct", "125"), ("source_vr_index_later_years", "3.5, 4, 4.5"),
    ])
    assert parse_variable_rate_form(form) == {
        "index_pct": 3.25, "index_later_years": [3.5, 4.0, 4.5], "index_label": "SIFMA",
        "spread_pct": 0.1, "cap_strike_pct": 4.5,
        "cap_term_years": 5, "cap_cost_pct": 1.5, "cap_escrow_pct": 125.0,
    }
    # Later years that cannot be read are dropped whole; the rest still saves.
    assert parse_variable_rate_form(FormData([
        ("source_vr_index_pct", "3"), ("source_vr_index_later_years", "3.5, soon"),
    ])) == {"index_pct": 3.0}
    assert parse_variable_rate_form(FormData([])) == {}
    assert parse_variable_rate_form(FormData([("source_vr_cap_strike_pct", "4.5")])) == {}
    # The cap's own settings need the cap.
    assert parse_variable_rate_form(FormData([
        ("source_vr_index_pct", "3"), ("source_vr_cap_cost_pct", "1.5"),
    ])) == {"index_pct": 3.0}


def test_amount_mode_fields() -> None:
    """FOLLOWUPS 285: how a loan's amount is set. No choice, or a form that
    still holds what the drawer opened with, changes nothing."""
    from app.services.model_builder_forms.capital_module import parse_amount_mode_form

    assert parse_amount_mode_form(FormData([])) is None
    assert parse_amount_mode_form(FormData([("source_amount_mode", "")])) is None
    assert parse_amount_mode_form(FormData([("source_amount_mode", "auto")])) == {"auto_size": True}
    assert parse_amount_mode_form(FormData([
        ("source_amount_mode", "fixed"), ("source_set_amount", "$1,100,000.50"),
    ])) == {"auto_size": False, "amount": 1100000.5}
    assert parse_amount_mode_form(FormData([
        ("source_amount_mode", "pct_price"), ("source_share_of_purchase_pct", "16.5%"),
    ])) == {"auto_size": False, "amount_pct_of_price": 16.5}
    # Nothing usable typed: no choice.
    assert parse_amount_mode_form(FormData([("source_amount_mode", "fixed")])) is None
    assert parse_amount_mode_form(FormData([
        ("source_amount_mode", "pct_price"), ("source_share_of_purchase_pct", "0"),
    ])) is None
    # Opened and saved untouched: nothing to write.
    for fields in (
        [("source_amount_mode", "auto"), ("source_amount_mode_was", "auto")],
        [("source_amount_mode", "fixed"), ("source_amount_mode_was", "fixed"),
         ("source_set_amount", "1100000"), ("source_set_amount_was", "1100000.00")],
        [("source_amount_mode", "pct_price"), ("source_amount_mode_was", "pct_price"),
         ("source_share_of_purchase_pct", "6"), ("source_share_of_purchase_pct_was", "6.0")],
    ):
        assert parse_amount_mode_form(FormData(fields)) is None, fields
    # Changed from what it opened with: written.
    assert parse_amount_mode_form(FormData([
        ("source_amount_mode", "fixed"), ("source_amount_mode_was", "fixed"),
        ("source_set_amount", "1200000"), ("source_set_amount_was", "1100000"),
    ])) == {"auto_size": False, "amount": 1200000.0}
    assert parse_amount_mode_form(FormData([
        ("source_amount_mode", "auto"), ("source_amount_mode_was", "fixed"),
    ])) == {"auto_size": True}


def test_a_fee_behind_a_loan_can_be_marked_as_the_sponsors() -> None:
    """FOLLOWUPS 285: the tick that counts the fee in the sponsor earnings
    table. Unticked stores nothing; the engine's fee reader ignores it."""
    from app.engines.equity_flows import leftover_fee
    from app.services.model_builder_forms.capital_module import _parse_leftover_fee

    fields = [("source_leftover_fee_label", "Administrator fee"),
              ("source_leftover_fee_amount", "55,000"), ("source_leftover_fee_growth_pct", "3")]
    plain = _parse_leftover_fee(FormData(fields))
    assert "to_sponsor" not in plain
    marked = _parse_leftover_fee(FormData(fields + [("source_leftover_fee_to_sponsor", "1")]))
    assert marked == {**plain, "to_sponsor": True}
    assert leftover_fee(marked) == leftover_fee(plain)
    # No fee amount: no fee, whatever is ticked.
    assert _parse_leftover_fee(FormData([("source_leftover_fee_to_sponsor", "1")])) == {}


def test_conversion_fields_and_a_fees_own_start_or_end() -> None:
    """FOLLOWUPS 285 area 10: a loan converts when the form says when; a
    fee's own start or end is stored only when it has one. What is stored is
    what the engine reads."""
    from app.engines.conversion import read_conversion
    from app.services.model_builder_forms.capital_module import (
        parse_annual_fees_form,
        parse_conversion_form,
    )

    assert parse_conversion_form(FormData([])) == {}
    # The test settings alone, with no "when", are no conversion.
    assert parse_conversion_form(FormData([
        ("source_cv_when", ""), ("source_cv_dscr_min", "1.25"), ("source_cv_pay_down", "1"),
    ])) == {}
    stored = parse_conversion_form(FormData([
        ("source_cv_when", "operation_stabilized"), ("source_cv_after_months", "30"),
        ("source_cv_dscr_min", "1.25"), ("source_cv_ltv_pct", "80%"), ("source_cv_cap_rate_pct", ""),
        ("source_cv_pay_down", "1"),
    ]))
    assert stored == {"at": "operation_stabilized", "dscr_min": 1.25, "ltv_pct": 80.0, "pay_down": True}
    assert read_conversion({"conversion": stored}).as_dict() == stored
    # A set number of months needs the number.
    assert parse_conversion_form(FormData([("source_cv_when", "months")])) == {}
    assert parse_conversion_form(FormData([
        ("source_cv_when", "months"), ("source_cv_after_months", "30"),
    ])) == {"after_months": 30}

    fees = parse_annual_fees_form(FormData([
        ("source_fee_label_0", "Letter of credit"), ("source_fee_rate_0", "1.5"),
        ("source_fee_basis_0", "original"), ("source_fee_applies_0", "until_conversion"),
        ("source_fee_label_1", "Guaranty"), ("source_fee_rate_1", "0.5"),
        ("source_fee_counts_1", "1"), ("source_fee_applies_1", "always"),
        ("source_fee_label_2", "Servicing"), ("source_fee_rate_2", "0.2"),
        ("source_fee_counts_2", "1"), ("source_fee_applies_2", "nonsense"),
    ]))
    assert fees == [
        {"label": "Letter of credit", "rate_pct": 1.5, "basis": "original",
         "counts_in_coverage": False, "applies": "until_conversion"},
        {"label": "Guaranty", "rate_pct": 0.5, "basis": "outstanding", "counts_in_coverage": True},
        {"label": "Servicing", "rate_pct": 0.2, "basis": "outstanding", "counts_in_coverage": True},
    ]


@pytest.mark.parametrize("raw,expected", [
    ("94", 94.0), ("104.5", 104.5), ("150", 150.0),
    ("100", None), ("", None), ("0", None), ("151", None),
])
def test_issue_price_discount_and_premium(raw, expected) -> None:
    """Issue price below or above par is kept; par, blank, out of range are not
    (FOLLOWUPS 250 leftover 1: premiums)."""
    from app.services.model_builder_forms.capital_module import parse_issue_price_form

    assert parse_issue_price_form(FormData([("source_issue_price_pct", raw)])) == expected


def test_the_junior_papers_rules_store_nothing_when_blank() -> None:
    """FOLLOWUPS 401: blank or nonsense boxes store nothing; one fee stays a
    single fee (not a list), so a deal saved before keeps its shape."""
    from app.services.model_builder_forms.capital_module import parse_leftover_cash_form

    base = [("source_payment_type", "leftover_cash"), ("source_leftover_share_pct", "75")]
    assert parse_leftover_cash_form(FormData(base + [
        ("source_leftover_fee2_label", "Asset manager fee"), ("source_leftover_fee2_amount", ""),
        ("source_leftover_deposit_label", "Deposit"), ("source_leftover_deposit_amount", "0"),
        ("source_leftover_target_balances", "  "), ("source_leftover_current_rate_pct", "250"),
        ("source_leftover_overdue_spread_pct", ""), ("source_leftover_reserves_amount", "5000"),
    ])) == {"share_pct": 75.0}
    one = parse_leftover_cash_form(FormData(base + [
        ("source_leftover_fee2_label", "Asset manager fee"),
        ("source_leftover_fee2_amount", "150000"),
    ]))
    assert one["fee_after"] == {"label": "Asset manager fee", "annual_amount": 150000.0}


def test_target_balances_typed_any_usual_way() -> None:
    from app.services.model_builder_forms.capital_module import _balance_tokens

    assert _balance_tokens("15,250,000, 15,190,000\n$15,110,000") == ["15250000", "15190000", "15110000"]
    assert _balance_tokens("15250000,15190000;15110000") == ["15250000", "15190000", "15110000"]


def test_the_three_more_rules_need_a_fee_or_reserves_that_earn() -> None:
    """FOLLOWUPS 405b: a tick with no fee, or reserves that earn nothing,
    stores nothing; on a fee the ticks are stored as the engine reads them."""
    from app.services.model_builder_forms.capital_module import parse_leftover_cash_form

    base = [("source_payment_type", "leftover_cash"), ("source_leftover_share_pct", "75")]
    assert parse_leftover_cash_form(FormData(base + [
        ("source_leftover_fee_owner_share", "1"), ("source_leftover_fee_calendar_steps", "1"),
        ("source_leftover_reserves_amount", "5000"), ("source_leftover_reserves_released", "1"),
        ("source_leftover_reserves_in_coverage", "1"),
    ])) == {"share_pct": 75.0, "reserves": {"amount": 5000.0, "released_at_payoff": True}}
    got = parse_leftover_cash_form(FormData(base + [
        ("source_leftover_fee_label", "Asset manager fee"), ("source_leftover_fee_amount", "75000"),
        ("source_leftover_fee_owner_share", "1"), ("source_leftover_fee_calendar_steps", "1"),
    ]))
    assert got["fee_after"] == {"label": "Asset manager fee", "annual_amount": 75000.0,
                                "from_owner_share": True, "steps_on": "calendar_year"}
