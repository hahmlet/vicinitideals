"""E2E: debt drawer "Payments" block round-trip (FOLLOWUPS 250 slice A).

User flow: add a debt Source → open its edit drawer → set a bond payment
calendar (semi-annual interest, annual principal, $5,000 rounding), a custom
principal schedule and an issue price of 94 → save → reopen → every value
persisted and re-rendered; switching the shape back to Level hides the custom
schedule row.

Engine behaviour (lumpy debt service, Original Issue Discount Use, Sources =
Uses) is covered by tests/engines/test_bond_payments_compute.py.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_loan_payments_flow.py -m e2e -v
"""

from __future__ import annotations

import uuid

import pytest
from playwright.sync_api import Page

from tests.e2e.helpers import wait_for_htmx
from tests.e2e.seed import create_e2e_scenario
from tests.e2e.test_eligibility_editors_flow import (
    _add_debt,
    _open_edit_drawer,
    _open_sources_panel,
)

pytestmark = pytest.mark.e2e

_D = "#line-item-drawer"


def test_debt_drawer_payment_terms_roundtrip(logged_in_page: Page, base_url: str) -> None:
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E LoanPayments {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Bond Series A")

    ready = f'{_D} select[name="payments_interest_every_months"]'
    _open_edit_drawer(page, "Bond Series A", ready)

    # Defaults on a new loan: monthly / monthly / level, no rounding, at par.
    assert page.locator(ready).input_value() == "1"
    assert page.locator(f'{_D} select[name="payments_principal_every_months"]').input_value() == "1"
    assert page.locator(f'{_D} select[name="payments_amortization"]').input_value() == "level"
    assert not page.locator(f"{_D} #payments-custom-row").is_visible()
    assert page.locator(f'{_D} input[name="source_issue_price_pct"]').input_value() == ""

    page.select_option(ready, "6")
    page.select_option(f'{_D} select[name="payments_principal_every_months"]', "12")
    page.select_option(f'{_D} select[name="payments_amortization"]', "custom")
    custom = page.locator(f'{_D} input[name="payments_principal_schedule_pct"]')
    custom.wait_for(state="visible", timeout=3_000)
    custom.fill("2, 2.5, 3")
    page.fill(f'{_D} input[name="payments_principal_round_to"]', "5000")
    page.fill(f'{_D} input[name="source_issue_price_pct"]', "94")
    # Coverage controls: defaults, then every loan year from year 2 to 20.
    assert page.locator(f'{_D} select[name="source_dscr_test"]').input_value() == "stabilized"
    counts = page.locator(f'{_D} input[name="source_counts_in_coverage"]')
    assert counts.is_checked()
    page.select_option(f'{_D} select[name="source_dscr_test"]', "every_year")
    page.fill(f'{_D} input[name="source_dscr_test_from_year"]', "2")
    page.fill(f'{_D} input[name="source_dscr_test_to_year"]', "20")
    page.fill(f'{_D} input[name="source_par_round_to"]', "5000")
    counts.uncheck()
    # Required on the debt edit form; blank silently blocks submit.
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Bond Series A", ready)
    assert page.locator(ready).input_value() == "6"
    assert page.locator(f'{_D} select[name="payments_principal_every_months"]').input_value() == "12"
    assert page.locator(f'{_D} select[name="payments_amortization"]').input_value() == "custom"
    assert page.locator(f"{_D} #payments-custom-row").is_visible()
    assert page.locator(
        f'{_D} input[name="payments_principal_schedule_pct"]'
    ).input_value() == "2.0, 2.5, 3.0"
    assert float(page.locator(f'{_D} input[name="payments_principal_round_to"]').input_value()) == 5000
    assert float(page.locator(f'{_D} input[name="source_issue_price_pct"]').input_value()) == 94
    assert page.locator(f'{_D} select[name="source_dscr_test"]').input_value() == "every_year"
    assert page.locator(f'{_D} input[name="source_dscr_test_from_year"]').input_value() == "2"
    assert page.locator(f'{_D} input[name="source_dscr_test_to_year"]').input_value() == "20"
    assert float(page.locator(f'{_D} input[name="source_par_round_to"]').input_value()) == 5000
    assert not page.locator(f'{_D} input[name="source_counts_in_coverage"]').is_checked()

    # Back to Level hides the custom schedule row and saving drops the list.
    page.select_option(f'{_D} select[name="payments_amortization"]', "level")
    assert not page.locator(f"{_D} #payments-custom-row").is_visible()
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Bond Series A", ready)
    assert page.locator(f'{_D} select[name="payments_amortization"]').input_value() == "level"
    assert page.locator(ready).input_value() == "6"


def test_debt_drawer_leftover_cash_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """250 D: a seller note paid from leftover cash — pick it, set a 50%
    share and compounding, save, reopen; switching back to a payment
    schedule hides the leftover-cash row and saving clears it."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E LeftoverCash {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Seller Note")

    ready = f'{_D} select[name="source_payment_type"]'
    _open_edit_drawer(page, "Seller Note", ready)
    assert page.locator(ready).input_value() == "scheduled"
    row = page.locator(f"{_D} #leftover-cash-row")
    assert not row.is_visible()

    page.select_option(ready, "leftover_cash")
    row.wait_for(state="visible", timeout=3_000)
    page.fill(f'{_D} input[name="source_leftover_share_pct"]', "50")
    page.check(f'{_D} input[name="source_leftover_compounds"]')
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Seller Note", ready)
    assert page.locator(ready).input_value() == "leftover_cash"
    assert page.locator(f"{_D} #leftover-cash-row").is_visible()
    assert float(page.locator(f'{_D} input[name="source_leftover_share_pct"]').input_value()) == 50
    assert page.locator(f'{_D} input[name="source_leftover_compounds"]').is_checked()

    page.select_option(ready, "scheduled")
    assert not page.locator(f"{_D} #leftover-cash-row").is_visible()
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Seller Note", ready)
    assert page.locator(ready).input_value() == "scheduled"


def test_debt_drawer_linked_issue_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """250 E: name a linked issue and a payoff order, save, reopen; clearing
    the name saves the loan back to paying on its own."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E LinkedIssue {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Series B")

    ready = f'{_D} input[name="payments_linked_issue"]'
    _open_edit_drawer(page, "Series B", ready)
    assert page.locator(ready).input_value() == ""
    page.fill(ready, "2027 bonds")
    page.fill(f'{_D} input[name="payments_payoff_order"]', "1")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Series B", ready)
    assert page.locator(ready).input_value() == "2027 bonds"
    assert page.locator(f'{_D} input[name="payments_payoff_order"]').input_value() == "1"

    page.fill(ready, "")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Series B", ready)
    assert page.locator(ready).input_value() == ""


def test_debt_drawer_fund_cap_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """250 F: a loan may fund at most 2% of itself toward finance costs —
    set it, save, reopen; blanking the percent removes the limit."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E FundCap {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Tax-Exempt Bond")

    ready = f'{_D} input[name="source_fund_cap_pct"]'
    group = f'{_D} select[name="source_fund_cap_group"]'
    _open_edit_drawer(page, "Tax-Exempt Bond", ready)
    assert page.locator(ready).input_value() == ""
    page.fill(ready, "2")
    page.select_option(group, "total_finance_costs")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Tax-Exempt Bond", ready)
    assert float(page.locator(ready).input_value()) == 2
    assert page.locator(group).input_value() == "total_finance_costs"

    page.fill(ready, "")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Tax-Exempt Bond", ready)
    assert page.locator(ready).input_value() == ""


def test_debt_drawer_annual_fees_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 285: yearly fees charged on the loan — type a credit
    enhancement fee that counts in coverage and a servicing fee that does not,
    save, reopen; blanking a rate removes that fee."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E LoanFees {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Enhanced Bond")

    row = f'{_D} [data-testid="annual-fees-row"]'
    rate0 = f'{_D} input[name="source_fee_rate_0"]'
    ready = f'{_D} input[name="source_fund_cap_pct"]'
    _open_edit_drawer(page, "Enhanced Bond", ready)
    # No fees yet: the block is folded shut.
    assert page.locator(f"{row} details").get_attribute("open") is None
    page.click(f"{row} summary")
    page.fill(f'{_D} input[name="source_fee_label_0"]', "Credit enhancement fee")
    page.fill(rate0, "0.45")
    page.fill(f'{_D} input[name="source_fee_label_1"]', "Servicing fee")
    page.fill(f'{_D} input[name="source_fee_rate_1"]', "0.22")
    page.select_option(f'{_D} select[name="source_fee_basis_1"]', "original")
    page.uncheck(f'{_D} input[name="source_fee_counts_1"]')
    # FOLLOWUPS 309: a yearly dollar floor and cap on the first fee.
    page.fill(f'{_D} [data-testid="fee-min-0"]', "500")
    page.fill(f'{_D} [data-testid="fee-max-0"]', "10000")
    # FOLLOWUPS 316: a flat yearly fee, no rate, only "at least".
    page.fill(f'{_D} input[name="source_fee_label_2"]', "Trustee fee")
    page.fill(f'{_D} [data-testid="fee-min-2"]', "4500")
    # ...and the first fee charged on all the bonds, not this loan alone.
    page.select_option(f'{_D} select[name="source_fee_basis_0"]', "all_bonds")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Enhanced Bond", ready)
    assert page.locator(f"{row} details").get_attribute("open") is not None
    assert "(3)" in page.locator(f"{row} summary").inner_text()
    assert page.locator(f'{_D} input[name="source_fee_label_2"]').input_value() == "Trustee fee"
    assert page.locator(f'{_D} [data-testid="fee-min-2"]').input_value() == "4500"
    assert page.locator(f'{_D} select[name="source_fee_basis_0"]').input_value() == "all_bonds"
    assert float(page.locator(rate0).input_value()) == 0.45
    assert page.locator(f'{_D} input[name="source_fee_label_1"]').input_value() == "Servicing fee"
    assert page.locator(f'{_D} select[name="source_fee_basis_1"]').input_value() == "original"
    assert page.locator(f'{_D} input[name="source_fee_counts_0"]').is_checked()
    assert not page.locator(f'{_D} input[name="source_fee_counts_1"]').is_checked()
    assert page.locator(f'{_D} [data-testid="fee-min-0"]').input_value() == "500"
    assert page.locator(f'{_D} [data-testid="fee-max-0"]').input_value() == "10000"
    assert page.locator(f'{_D} [data-testid="fee-min-1"]').input_value() == ""

    page.fill(f'{_D} input[name="source_fee_rate_1"]', "")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Enhanced Bond", ready)
    assert "(2)" in page.locator(f"{row} summary").inner_text()
    # The flat fee moves up a row and shows no rate.
    assert page.locator(f'{_D} input[name="source_fee_label_1"]').input_value() == "Trustee fee"
    assert page.locator(f'{_D} input[name="source_fee_rate_1"]').input_value() == ""


def test_debt_drawer_conversion_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 285 area 10: a loan that converts part-way. Say when it
    converts, give a letter of credit fee that stops then, tick the
    pay-down, save, reopen; choosing "It does not convert" turns it off."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E Converts {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Construction Bond")

    row = f'{_D} [data-testid="conversion-row"]'
    when = f'{_D} [data-testid="cv-when"]'
    ready = f'{_D} input[name="source_fund_cap_pct"]'
    _open_edit_drawer(page, "Construction Bond", ready)
    assert page.locator(f"{row} details").get_attribute("open") is None     # off by default
    assert page.locator(when).input_value() == ""
    page.click(f'{_D} [data-testid="annual-fees-row"] summary')
    page.fill(f'{_D} input[name="source_fee_label_0"]', "Letter of credit fee")
    page.fill(f'{_D} input[name="source_fee_rate_0"]', "1.5")
    page.select_option(f'{_D} [data-testid="fee-applies-0"]', "until_conversion")
    page.click(f"{row} summary")
    page.select_option(when, "operation_stabilized")
    page.fill(f'{_D} [data-testid="cv-dscr_min"]', "1.25")
    page.fill(f'{_D} [data-testid="cv-ltv_pct"]', "80")
    page.check(f'{_D} [data-testid="cv-pay_down"]')
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Construction Bond", ready)
    assert page.locator(f"{row} details").get_attribute("open") is not None
    assert "(on)" in page.locator(f"{row} summary").inner_text().lower()
    assert page.locator(when).input_value() == "operation_stabilized"
    assert float(page.locator(f'{_D} [data-testid="cv-dscr_min"]').input_value()) == 1.25
    assert float(page.locator(f'{_D} [data-testid="cv-ltv_pct"]').input_value()) == 80
    assert page.locator(f'{_D} [data-testid="cv-pay_down"]').is_checked()
    assert page.locator(f'{_D} [data-testid="fee-applies-0"]').input_value() == "until_conversion"

    # A set number of months instead of a milestone.
    page.select_option(when, "months")
    page.fill(f'{_D} [data-testid="cv-after_months"]', "30")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Construction Bond", ready)
    assert page.locator(when).input_value() == "months"
    assert float(page.locator(f'{_D} [data-testid="cv-after_months"]').input_value()) == 30

    page.select_option(when, "")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Construction Bond", ready)
    assert "(on)" not in page.locator(f"{row} summary").inner_text().lower()
    assert page.locator(when).input_value() == ""


def test_debt_drawer_lender_noi_and_preset(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 285 slice 2: type the lender's NOI floors on a loan, save,
    reopen; then save the loan as a lender preset from the drawer."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E LenderNOI {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Agency Loan")

    row = f'{_D} [data-testid="underwriting-row"]'
    vac = f'{_D} input[name="source_uw_vacancy_floor_pct"]'
    ready = f'{_D} input[name="source_fund_cap_pct"]'
    _open_edit_drawer(page, "Agency Loan", ready)
    assert page.locator(f"{row} details").get_attribute("open") is None
    page.click(f"{row} summary")
    page.fill(vac, "5")
    page.fill(f'{_D} input[name="source_uw_replacement_reserve_per_unit"]', "300")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Agency Loan", ready)
    # The label is styled in capitals, and inner_text returns it as shown.
    assert "(on)" in page.locator(f"{row} summary").inner_text().lower()
    assert float(page.locator(vac).input_value()) == 5
    assert float(page.locator(
        f'{_D} input[name="source_uw_replacement_reserve_per_unit"]').input_value()) == 300
    assert page.locator(f'{_D} input[name="source_uw_noi_override_annual"]').input_value() == ""

    # Save it as a preset (a per-run name: presets outlive the deal).
    name = f"E2E preset {suffix}"
    try:
        page.fill(f'{_D} [data-testid="save-preset-name"]', name)
        page.click(f'{_D} [data-testid="save-preset-btn"]')
        # The drawer stays open and says what was saved.
        done = page.locator(f'{_D} [data-testid="save-preset-done"]')
        done.wait_for(timeout=10_000)
        assert name in done.inner_text() and "lender's own NOI rules" in done.inner_text()
        assert page.locator(f'{_D} [data-testid="save-preset-name"]').is_visible()
    finally:
        # Presets outlive the deal: remove this run's, and any an earlier
        # failed run left behind, whether or not the checks above passed.
        listed = page.request.get(f"{base_url}/api/settings/source-vehicles")
        assert listed.ok, listed.status
        for preset in listed.json():
            if str(preset.get("name") or "").startswith("E2E preset "):
                gone = page.request.delete(
                    f"{base_url}/api/settings/source-vehicles/{preset['owner']}/{preset['id']}"
                )
                assert gone.status in (200, 204), gone.status


def test_debt_drawer_sizing_tests_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 285 slices 3 + 6: say how the lender tests the loan's size,
    ask for the refinance check, and set limits across all the loans; save,
    reopen: the settings are still there and the sections open themselves."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E SizingTests {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Agency Loan")

    row = f'{_D} [data-testid="sizing-tests-row"]'
    ready = f'{_D} input[name="source_fund_cap_pct"]'
    _open_edit_drawer(page, "Agency Loan", ready)
    assert page.locator(f"{row} details").get_attribute("open") is None
    page.click(f"{row} summary")
    page.select_option(f'{_D} [data-testid="st-payment"]', "amortizing")
    page.fill(f'{_D} [data-testid="st-amort_years"]', "35")
    page.fill(f'{_D} [data-testid="st-rate_addon_pct"]', "0.25")
    page.fill(f'{_D} [data-testid="st-appraised_value"]', "1250000")
    page.select_option(f'{_D} [data-testid="st-value_cap"]', "purchase_price")
    refi = f'{_D} [data-testid="refi-test-row"]'
    assert page.locator(f"{refi} details").get_attribute("open") is None
    page.click(f"{refi} summary")
    page.fill(f'{_D} [data-testid="rt-at_year"]', "10")
    page.fill(f'{_D} [data-testid="rt-rate_pct"]', "7")
    page.fill(f'{_D} [data-testid="rt-added_tax_annual"]', "18500")
    # ... and to replace the loan in the cash flow on that date, at a cost.
    assert not page.locator(f'{_D} [data-testid="rt-replace"]').is_checked()
    page.check(f'{_D} [data-testid="rt-replace"]')
    page.fill(f'{_D} [data-testid="rt-cost_pct"]', "1.5")
    stack = f'{_D} [data-testid="stack-tests-row"]'
    assert page.locator(f"{stack} details").get_attribute("open") is None
    page.click(f"{stack} summary")
    page.select_option(f'{_D} [data-testid="sk-tax-status"]', "tax_exempt")
    page.fill(f'{_D} [data-testid="sk-group"]', "Agency")
    page.fill(f'{_D} [data-testid="sk-taxable_share_max_pct"]', "25")
    page.fill(f'{_D} [data-testid="sk-combined_dscr_min"]', "1.1")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Agency Loan", ready)
    # The label is styled in capitals, and inner_text returns it as shown.
    assert "(on)" in page.locator(f"{row} summary").inner_text().lower()
    assert page.locator(f"{row} details").get_attribute("open") is not None
    assert page.locator(f'{_D} [data-testid="st-payment"]').input_value() == "amortizing"
    assert page.locator(f'{_D} [data-testid="st-amort_years"]').input_value() == "35"
    assert float(page.locator(f'{_D} [data-testid="st-rate_addon_pct"]').input_value()) == 0.25
    # Dollar boxes are shown with thousands separators.
    appraised = page.locator(f'{_D} [data-testid="st-appraised_value"]').input_value()
    assert appraised.replace(",", "") == "1250000"
    assert page.locator(f'{_D} [data-testid="st-value_cap"]').input_value() == "purchase_price"
    assert page.locator(f"{refi} details").get_attribute("open") is not None
    assert page.locator(f'{_D} [data-testid="rt-at_year"]').input_value() == "10"
    assert float(page.locator(f'{_D} [data-testid="rt-rate_pct"]').input_value()) == 7
    added_tax = page.locator(f'{_D} [data-testid="rt-added_tax_annual"]').input_value()
    assert float(added_tax.replace(",", "")) == 18500
    assert page.locator(f'{_D} [data-testid="rt-replace"]').is_checked()
    assert float(page.locator(f'{_D} [data-testid="rt-cost_pct"]').input_value()) == 1.5
    assert "(on)" in page.locator(f"{stack} summary").inner_text().lower()
    assert page.locator(f"{stack} details").get_attribute("open") is not None
    assert page.locator(f'{_D} [data-testid="sk-tax-status"]').input_value() == "tax_exempt"
    assert page.locator(f'{_D} [data-testid="sk-group"]').input_value() == "Agency"
    assert float(page.locator(f'{_D} [data-testid="sk-taxable_share_max_pct"]').input_value()) == 25
    assert float(page.locator(f'{_D} [data-testid="sk-combined_dscr_min"]').input_value()) == 1.1
    assert page.locator(f'{_D} [data-testid="sk-combined_ltv_max_pct"]').input_value() == ""


def test_debt_drawer_variable_rate_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 285 slice 10: type an index, what is added to it and a rate
    cap; save, reopen: the settings are still there, the section opens itself
    and the loan's own rate is the index plus what is added to it."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E VariableRate {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Variable Bonds")

    row = f'{_D} [data-testid="variable-rate-row"]'
    ready = f'{_D} input[name="source_fund_cap_pct"]'
    _open_edit_drawer(page, "Variable Bonds", ready)
    assert page.locator(f"{row} details").get_attribute("open") is None
    page.click(f"{row} summary")
    page.fill(f'{_D} [data-testid="vr-index_pct"]', "4")
    page.fill(f'{_D} [data-testid="vr-index_label"]', "SIFMA")
    page.fill(f'{_D} [data-testid="vr-spread_pct"]', "0.5")
    page.fill(f'{_D} [data-testid="vr-cap_strike_pct"]', "5")
    page.fill(f'{_D} [data-testid="vr-cap_term_years"]', "5")
    page.fill(f'{_D} [data-testid="vr-cap_cost_pct"]', "1.5")
    page.fill(f'{_D} [data-testid="vr-cap_escrow_pct"]', "125")
    page.fill(f'{_D} [data-testid="vr-index_later_years"]', "4.5, 5")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Variable Bonds", ready)
    assert "(on)" in page.locator(f"{row} summary").inner_text().lower()
    assert page.locator(f"{row} details").get_attribute("open") is not None
    assert float(page.locator(f'{_D} [data-testid="vr-index_pct"]').input_value()) == 4
    assert page.locator(f'{_D} [data-testid="vr-index_label"]').input_value() == "SIFMA"
    assert float(page.locator(f'{_D} [data-testid="vr-spread_pct"]').input_value()) == 0.5
    assert float(page.locator(f'{_D} [data-testid="vr-cap_strike_pct"]').input_value()) == 5
    assert float(page.locator(f'{_D} [data-testid="vr-cap_term_years"]').input_value()) == 5
    assert float(page.locator(f'{_D} [data-testid="vr-cap_cost_pct"]').input_value()) == 1.5
    assert float(page.locator(f'{_D} [data-testid="vr-cap_escrow_pct"]').input_value()) == 125
    assert page.locator(f'{_D} [data-testid="vr-index_later_years"]').input_value() == "4.5, 5.0"
    # The loan's own rate is now the index plus what is added to it.
    assert float(page.locator(f'{_D} input[name="source_interest_rate"]').input_value()) == 4.5


def test_debt_drawer_junior_bond_terms_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 285 slice 5: a junior bond paid from a shared 75% of
    leftover cash, interest only, with an administration fee behind it.
    The terms show only for a leftover-cash loan; save, reopen: still there."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E Junior {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Junior Class A")

    ready = f'{_D} select[name="source_payment_type"]'
    terms = f'{_D} [data-testid="junior-terms-row"]'
    _open_edit_drawer(page, "Junior Class A", ready)
    assert not page.locator(terms).is_visible()
    page.select_option(ready, "leftover_cash")
    page.locator(terms).wait_for(state="visible", timeout=3_000)
    # The outer section (the papers' rules nest inside it, FOLLOWUPS 401).
    assert page.locator(f"{terms} details").first.get_attribute("open") is None
    page.fill(f'{_D} input[name="source_leftover_share_pct"]', "75")
    page.locator(f"{terms} summary").first.click()
    page.select_option(f'{_D} [data-testid="lc-share-of"]', "pool")
    page.check(f'{_D} [data-testid="lc-interest-only"]')
    page.fill(f'{_D} [data-testid="lc-fee-label"]', "Administrator fee")
    page.fill(f'{_D} [data-testid="lc-fee-amount"]', "55000")
    page.fill(f'{_D} [data-testid="lc-fee-growth"]', "3")
    page.fill(f'{_D} [data-testid="lc-fee-revenue-pct"]', "1")  # FOLLOWUPS 309
    # The two marks behind the sponsor earnings table.
    assert not page.locator(f'{_D} [data-testid="lc-fee-to-sponsor"]').is_checked()
    assert not page.locator(f'{_D} [data-testid="held-by-sponsor"]').is_checked()
    page.check(f'{_D} [data-testid="lc-fee-to-sponsor"]')
    page.check(f'{_D} [data-testid="held-by-sponsor"]')
    assert not page.locator(f'{_D} [data-testid="reserve-returned"]').is_checked()
    page.check(f'{_D} [data-testid="reserve-returned"]')
    # This loan's own reserve fund: closed until it is set.
    fund = f'{_D} [data-testid="reserve-fund-row"]'
    assert page.locator(fund).get_attribute("open") is None
    page.click(f"{fund} summary")
    page.fill(f'{_D} [data-testid="rf-months"]', "6")
    assert not page.locator(f'{_D} [data-testid="rf-pays-interest"]').is_checked()
    page.check(f'{_D} [data-testid="rf-pays-interest"]')
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Junior Class A", ready)
    assert page.locator(ready).input_value() == "leftover_cash"
    assert page.locator(f"{terms} details").first.get_attribute("open") is not None
    # The label is styled in capitals, and inner_text returns it as shown.
    assert "(on)" in page.locator(f"{terms} summary").first.inner_text().lower()
    assert page.locator(f'{_D} [data-testid="lc-share-of"]').input_value() == "pool"
    assert page.locator(f'{_D} [data-testid="lc-interest-only"]').is_checked()
    assert not page.locator(f'{_D} [data-testid="lc-lapses"]').is_checked()
    assert page.locator(f'{_D} [data-testid="lc-fee-label"]').input_value() == "Administrator fee"
    # Dollar boxes are shown with thousands separators.
    amount = page.locator(f'{_D} [data-testid="lc-fee-amount"]').input_value()
    assert amount.replace(",", "") == "55000"
    assert float(page.locator(f'{_D} [data-testid="lc-fee-growth"]').input_value()) == 3
    assert float(page.locator(f'{_D} [data-testid="lc-fee-revenue-pct"]').input_value()) == 1
    assert not page.locator(f'{_D} [data-testid="lc-fee-cumulative"]').is_checked()
    assert page.locator(f'{_D} [data-testid="lc-fee-to-sponsor"]').is_checked()
    assert page.locator(f'{_D} [data-testid="held-by-sponsor"]').is_checked()
    assert page.locator(f'{_D} [data-testid="reserve-returned"]').is_checked()
    assert page.locator(fund).get_attribute("open") is not None
    assert float(page.locator(f'{_D} [data-testid="rf-months"]').input_value()) == 6
    assert page.locator(f'{_D} [data-testid="rf-amount"]').input_value() == ""
    assert page.locator(f'{_D} [data-testid="rf-pays-interest"]').is_checked()


def test_debt_drawer_amount_mode_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 285: say how a loan's amount is set - a percent of the
    purchase price, then a typed amount; each survives save and reopen, and
    only the box for the chosen way shows."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E AmountMode {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Mezzanine Piece")

    mode = f'{_D} [data-testid="amount-mode"]'
    pct = f'{_D} [data-testid="amount-pct"]'
    fixed = f'{_D} [data-testid="amount-set"]'
    _open_edit_drawer(page, "Mezzanine Piece", mode)
    assert not page.locator(pct).is_visible() and not page.locator(fixed).is_visible()
    page.select_option(mode, "pct_price")
    page.locator(pct).wait_for(state="visible", timeout=3_000)
    assert not page.locator(fixed).is_visible()
    page.fill(pct, "16.5")
    # Leaving a percent box must not round it (the page tidies whole-dollar
    # boxes only): the issue price is a percent with "price" in its name.
    issue = f'{_D} input[name="source_issue_price_pct"]'
    page.fill(issue, "98.225")
    page.fill(f'{_D} input[name="hold_term_years"]', "10")
    assert float(page.locator(pct).input_value()) == 16.5
    assert float(page.locator(issue).input_value()) == 98.225
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Mezzanine Piece", mode)
    assert page.locator(mode).input_value() == "pct_price"
    assert float(page.locator(pct).input_value()) == 16.5
    assert float(page.locator(issue).input_value()) == 98.225
    page.select_option(mode, "fixed")
    page.locator(fixed).wait_for(state="visible", timeout=3_000)
    assert not page.locator(pct).is_visible()
    page.fill(fixed, "400000")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Mezzanine Piece", mode)
    assert page.locator(mode).input_value() == "fixed"
    assert float(page.locator(fixed).input_value()) == 400000


def test_a_loan_shared_by_two_properties_lists_them_in_its_drawer(
    logged_in_page: Page, base_url: str
) -> None:
    """FOLLOWUPS 285 area 11: a second property joins a deal's loan; after
    Calculate the loan's drawer lists each property's share and says its
    result tables are for all the properties together."""
    from tests.e2e.seed import click_compute, create_seeded_deal

    page = logged_in_page
    suffix = uuid.uuid4().hex[:6]
    model_id, _first = create_seeded_deal(
        page, deal_name=f"E2E Shared Loan {suffix}", deal_type="acquisition"
    )
    # The second property joins the loan. The add-project form is posted
    # directly, as test_underwriting_flow's fixture does: its opportunity box
    # is a search-as-you-type picker.
    opps = page.request.get(f"{base_url}/api/models/{model_id}/project-opportunities").json()
    opp_id = next(r["opportunity_id"] for r in opps if r["opportunity_id"])
    modules = page.request.get(f"{base_url}/api/models/{model_id}/capital-modules").json()
    loan = next(m for m in modules if m["vehicle_type"] == "debt")
    added = page.request.post(
        f"{base_url}/ui/deals/{model_id}/new-project",
        form={"name": "Second Property", "deal_type": "acquisition", "opportunity_id": opp_id,
              "acquisition_cost": "600000", "share_source_ids": loan["id"]},
    )
    assert added.ok, added.status
    click_compute(page, model_id)

    _open_sources_panel(page, base_url, model_id)
    table = f'{_D} [data-testid="issue-by-property"]'
    # The loan's own row: after Calculate its cost lines carry its name too,
    # and they come first on the page.
    page.locator(f'tr[data-module-id="{loan["id"]}"]').click()
    page.wait_for_selector(table, state="visible", timeout=10_000)
    assert page.locator(f'{_D} [data-testid="issue-property-row"]').count() == 2
    shown = page.locator(table).inner_text()
    assert "Second Property" in shown and "All properties" in shown
    assert "One loan over 2 properties" in shown


def test_a_variable_rate_loan_shows_its_cap_after_calculate(
    logged_in_page: Page, base_url: str
) -> None:
    """FOLLOWUPS 285 slice 10: a computed deal's loan is switched to a
    variable rate with a rate cap; after Calculate the cap is a cost line and
    the loan's drawer states the most it can pay."""
    from tests.e2e.seed import click_compute, create_seeded_deal

    page = logged_in_page
    suffix = uuid.uuid4().hex[:6]
    model_id, _project = create_seeded_deal(
        page, deal_name=f"E2E Variable Cap {suffix}", deal_type="acquisition"
    )
    modules = page.request.get(f"{base_url}/api/models/{model_id}/capital-modules").json()
    loan = next(m for m in modules if m["vehicle_type"] == "debt")

    row = f'{_D} [data-testid="variable-rate-row"]'
    _open_sources_panel(page, base_url, model_id)
    page.locator(f'tr[data-module-id="{loan["id"]}"]').first.click()
    page.wait_for_selector(row, state="visible", timeout=10_000)
    assert page.locator(f'{_D} [data-testid="variable-rate-result"]').count() == 0
    page.click(f"{row} summary")
    page.fill(f'{_D} [data-testid="vr-index_pct"]', "4")
    page.fill(f'{_D} [data-testid="vr-spread_pct"]', "0.5")
    page.fill(f'{_D} [data-testid="vr-cap_strike_pct"]', "5")
    page.fill(f'{_D} [data-testid="vr-cap_term_years"]', "5")
    page.fill(f'{_D} [data-testid="vr-cap_cost_pct"]', "1.5")
    page.fill(f'{_D} [data-testid="vr-cap_escrow_pct"]', "125")
    page.fill(f'{_D} [data-testid="vr-index_later_years"]', "4.5, 9")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    click_compute(page, model_id)

    _open_sources_panel(page, base_url, model_id)
    assert "Interest Rate Cap" in page.locator("#module-panel-content").inner_text()
    page.locator(f'tr[data-module-id="{loan["id"]}"]').first.click()
    result = f'{_D} [data-testid="variable-rate-result"]'
    page.wait_for_selector(result, state="visible", timeout=10_000)
    shown = page.locator(result).inner_text()
    assert "4.50%" in shown and "5.50%" in shown          # pays 4% + 0.5%; capped at 5% + 0.5%
    assert "The cap costs, at closing" in shown and "Set aside each year for the next cap" in shown
    # Year 2 on an index of 4.5%, year 3 held at the cap: 4.50%, 5.00%, 5.50%.
    by_year = page.locator(f'{_D} [data-testid="vr-rates-by-year"]').inner_text()
    assert "4.50%, 5.00%, 5.50%" in by_year and "year 3" in by_year
    assert float(page.locator(f'{_D} input[name="source_interest_rate"]').input_value()) == 4.5


def test_a_set_amount_loan_passes_on_what_one_property_does_not_need(
    logged_in_page: Page, base_url: str
) -> None:
    """FOLLOWUPS 285: on a deal of two properties, a loan of a set amount
    is marked to pass on what its first property does not need. The choice
    survives save, reopen and Calculate, and the loan's drawer lists both
    properties with parts that add up to the loan.

    How much moves is proven in tests/engines/test_pass_extra.py and the
    four-building rebuild: on this seeded deal each property's permanent
    loan fills its own gap with no lender test, so neither property needs
    money from the other and the whole amount rightly stays at home."""
    from tests.e2e.seed import click_compute, create_seeded_deal

    page = logged_in_page
    suffix = uuid.uuid4().hex[:6]
    model_id, _first = create_seeded_deal(
        page, deal_name=f"E2E Pass Extra {suffix}", deal_type="acquisition"
    )
    # A second property with no loan of its own (the add-project form is
    # posted directly: its opportunity box is a search-as-you-type picker).
    opps = page.request.get(f"{base_url}/api/models/{model_id}/project-opportunities").json()
    opp_id = next(r["opportunity_id"] for r in opps if r["opportunity_id"])
    added = page.request.post(
        f"{base_url}/ui/deals/{model_id}/new-project",
        form={"name": "Second Property", "deal_type": "acquisition", "opportunity_id": opp_id,
              "acquisition_cost": "600000"},
    )
    assert added.ok, added.status

    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Seller Carry")
    mode = f'{_D} [data-testid="amount-mode"]'
    choice = f'{_D} [data-testid="pass-extra-from"]'
    _open_edit_drawer(page, "Seller Carry", mode)
    assert not page.locator(choice).is_visible()          # offered for a set amount only
    page.select_option(mode, "fixed")
    page.locator(choice).wait_for(state="visible", timeout=3_000)
    page.fill(f'{_D} [data-testid="amount-set"]', "1200000")
    assert page.locator(choice).input_value() == ""       # left where it is until chosen
    first = page.locator(f"{choice} option").nth(1)
    home = first.get_attribute("value")
    assert home and "first" in first.inner_text()
    page.select_option(choice, home)
    page.fill(f'{_D} input[name="hold_term_years"]', "10")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Seller Carry", mode)
    assert page.locator(mode).input_value() == "fixed"
    assert page.locator(choice).input_value() == home
    # The open drawer covers the Compute button: close it as the × does.
    page.evaluate(
        "() => { const d = document.getElementById('line-item-drawer');"
        " if (d) d.style.display = 'none'; }"
    )
    click_compute(page, model_id)

    modules = page.request.get(f"{base_url}/api/models/{model_id}/capital-modules").json()
    note = next(m for m in modules if m["label"] == "Seller Carry")
    _open_sources_panel(page, base_url, model_id)
    page.locator(f'tr[data-module-id="{note["id"]}"]').first.click()
    table = f'{_D} [data-testid="issue-by-property"]'
    page.wait_for_selector(table, state="visible", timeout=10_000)
    rows = page.locator(f'{_D} [data-testid="issue-property-row"]')
    assert rows.count() == 2

    def part(row) -> float:
        return float(row.locator("td").nth(1).inner_text().replace("$", "").replace(",", "").strip())

    passed = part(rows.filter(has_text="Second Property"))
    kept = part(rows.filter(has_not_text="Second Property"))
    assert passed >= 0 and kept > 0
    assert abs(passed + kept - 1_200_000) < 2
    assert page.locator(choice).input_value() == home


def test_a_tax_escrow_is_set_on_a_loan_and_shows_as_a_cost_after_calculate(
    logged_in_page: Page, base_url: str
) -> None:
    """FOLLOWUPS 285 (Steph 12-19): property tax held with a loan until the
    tax exemption is granted. Set in the loan's drawer (closed until set),
    kept on reopening, and after Calculate it is a cost line named after the
    loan. FOLLOWUPS 304: the box saying the exemption reaches back to
    closing (no property tax) is ticked and kept."""
    from tests.e2e.seed import click_compute, create_seeded_deal

    page = logged_in_page
    suffix = uuid.uuid4().hex[:6]
    model_id, _project = create_seeded_deal(
        page, deal_name=f"E2E Tax Escrow {suffix}", deal_type="acquisition"
    )
    modules = page.request.get(f"{base_url}/api/models/{model_id}/capital-modules").json()
    loan = next(m for m in modules if m["vehicle_type"] == "debt")

    row = f'{_D} [data-testid="tax-escrow-row"]'

    def open_drawer() -> None:
        _open_sources_panel(page, base_url, model_id)
        page.locator(f'tr[data-module-id="{loan["id"]}"]').first.click()
        page.wait_for_selector(row, state="attached", timeout=10_000)

    open_drawer()
    assert page.locator(row).get_attribute("open") is None
    page.click(f"{row} summary")
    page.fill(f'{_D} [data-testid="te-months"]', "6")
    page.fill(f'{_D} [data-testid="te-tax-rate"]', "1")
    page.fill(f'{_D} [data-testid="te-released-month"]', "12")
    page.check(f'{_D} [data-testid="te-no-tax"]')
    page.fill(f'{_D} [data-testid="te-exempt-share"]', "71.2")   # Steph 12-20
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    open_drawer()
    assert page.locator(row).get_attribute("open") is not None
    assert "(on)" in page.locator(f"{row} summary").inner_text().lower()
    assert float(page.locator(f'{_D} [data-testid="te-months"]').input_value()) == 6
    assert float(page.locator(f'{_D} [data-testid="te-tax-rate"]').input_value()) == 1
    assert page.locator(f'{_D} [data-testid="te-released-month"]').input_value() == "12"
    assert page.locator(f'{_D} [data-testid="te-amount"]').input_value() == ""
    assert page.locator(f'{_D} [data-testid="te-no-tax"]').is_checked()
    assert float(page.locator(f'{_D} [data-testid="te-exempt-share"]').input_value()) == 71.2
    # The open drawer covers the Compute button: close it as the × does.
    page.evaluate(
        "() => { const d = document.getElementById('line-item-drawer');"
        " if (d) d.style.display = 'none'; }"
    )
    click_compute(page, model_id)

    _open_sources_panel(page, base_url, model_id)
    assert "tax escrow" in page.locator("#module-panel-content").inner_text().lower()


def test_debt_drawer_issue_price_premium_roundtrip(logged_in_page: Page, base_url: str) -> None:
    """250 leftover 1: a bond sold above face value — an issue price of 104
    saves and re-renders (the field used to refuse anything above 100); back
    to blank clears it. The negative "Original Issue Premium" Use and
    Sources = Uses are covered by tests/engines/test_bond_payments_compute.py."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E IssuePremium {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Premium Bond")

    price = f'{_D} input[name="source_issue_price_pct"]'
    _open_edit_drawer(page, "Premium Bond", price)
    assert page.locator(price).get_attribute("max") == "150"
    page.fill(price, "104")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Premium Bond", price)
    assert float(page.locator(price).input_value()) == 104
    page.fill(price, "")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Premium Bond", price)
    assert page.locator(price).input_value() == ""


def test_debt_drawer_has_one_payment_frequency_control(logged_in_page: Page, base_url: str) -> None:
    """250 leftover 2: how often a loan pays is set once, in the Payments
    block; the carry phases no longer show their own (unread) "Payment
    Frequency" selects, only a pointer to Payments, and saving keeps working."""
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E OnePayFreq {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Timing Loan")

    ready = f'{_D} select[name="payments_interest_every_months"]'
    _open_edit_drawer(page, "Timing Loan", ready)
    assert page.locator(f'{_D} select[name="construction_payment_frequency"]').count() == 0
    assert page.locator(f'{_D} select[name="operation_payment_frequency"]').count() == 0
    assert page.locator(f'{_D} [data-testid="operation_payment_frequency-hint"]').is_visible()

    page.select_option(ready, "3")
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)
    _open_edit_drawer(page, "Timing Loan", ready)
    assert page.locator(ready).input_value() == "3"
