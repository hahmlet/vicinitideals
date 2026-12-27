"""E2E: the debt drawer's "More rules from the bond papers" round-trip (FOLLOWUPS 401).

User flow: add a debt Source → open its edit drawer → pay it from leftover
cash → open "Junior bond terms", then "More rules from the bond papers"
(closed until something in it is set) → a current-pay rate of 7% and
overdue interest at the rate plus 2% → save → reopen → the section opens
marked "(on)" with both values kept.

A second flow (FOLLOWUPS 405b): a fee behind the loan and reserves held
with it → tick "paid from the owner's part", "grows each January 1" and
"the senior loans' coverage counts these earnings" → save → reopen → all
three still ticked, the fee and the reserves kept.

Engine behaviour (current-pay cap, Default Rate, and the other rules) is
covered by tests/engines/test_junior_rules_401.py and
tests/engines/test_bond_rules_405b.py; the drawer's other new boxes by
tests/api/test_ui_eligibility_editors.py.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_junior_rules_flow.py -m e2e -v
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


def test_debt_drawer_bond_paper_rules_roundtrip(logged_in_page: Page, base_url: str) -> None:
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E JuniorRules {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Subordinate Class B")

    ready = f'{_D} select[name="source_payment_type"]'
    terms = f'{_D} [data-testid="junior-terms-row"]'
    rules = f'{_D} [data-testid="lc-rules"]'
    current = f'{_D} [data-testid="lc-current-rate"]'
    spread = f'{_D} [data-testid="lc-overdue-spread"]'
    _open_edit_drawer(page, "Subordinate Class B", ready)
    page.select_option(ready, "leftover_cash")
    page.locator(terms).wait_for(state="visible", timeout=3_000)
    page.fill(f'{_D} input[name="source_leftover_share_pct"]', "75")
    page.locator(f"{terms} summary").first.click()
    # The papers' rules: closed and empty on a new loan.
    assert page.locator(rules).get_attribute("open") is None
    page.locator(f"{rules} summary").click()
    page.locator(current).wait_for(state="visible", timeout=3_000)
    assert page.locator(current).input_value() == ""
    assert page.locator(spread).input_value() == ""
    page.fill(current, "7")
    page.fill(spread, "2")
    # Required on the debt edit form; blank silently blocks submit.
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Subordinate Class B", ready)
    assert page.locator(ready).input_value() == "leftover_cash"
    assert page.locator(f"{terms} details").first.get_attribute("open") is not None
    assert page.locator(rules).get_attribute("open") is not None
    # The label is styled in capitals, and inner_text returns it as shown.
    assert "(on)" in page.locator(f"{rules} summary").inner_text().lower()
    assert float(page.locator(current).input_value()) == 7
    assert float(page.locator(spread).input_value()) == 2
    # Nothing else in the section was set.
    assert page.locator(f'{_D} [data-testid="lc-reserves-amount"]').input_value() == ""
    assert not page.locator(f'{_D} [data-testid="lc-surplus"]').is_checked()


def test_debt_drawer_three_more_bond_rules_roundtrip(logged_in_page: Page, base_url: str) -> None:
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E BondRules405b {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_sources_panel(page, base_url, model_id)
    _add_debt(page, "Mezzanine Series B-1")

    ready = f'{_D} select[name="source_payment_type"]'
    terms = f'{_D} [data-testid="junior-terms-row"]'
    rules = f'{_D} [data-testid="lc-rules"]'
    owner = f'{_D} [data-testid="lc-fee-owner-share"]'
    calendar = f'{_D} [data-testid="lc-fee-calendar-steps"]'
    coverage = f'{_D} [data-testid="lc-reserves-in-coverage"]'
    _open_edit_drawer(page, "Mezzanine Series B-1", ready)
    page.select_option(ready, "leftover_cash")
    page.locator(terms).wait_for(state="visible", timeout=3_000)
    page.fill(f'{_D} input[name="source_leftover_share_pct"]', "75")
    page.locator(f"{terms} summary").first.click()
    page.fill(f'{_D} [data-testid="lc-fee-label"]', "Asset manager fee")
    page.fill(f'{_D} [data-testid="lc-fee-amount"]', "75000")
    page.locator(f"{rules} summary").click()
    page.locator(owner).wait_for(state="visible", timeout=3_000)
    # Off on a new loan.
    for box in (owner, calendar, coverage):
        assert not page.locator(box).is_checked()
    page.check(owner)
    page.check(calendar)
    page.fill(f'{_D} [data-testid="lc-reserves-amount"]', "764087.22")
    page.fill(f'{_D} [data-testid="lc-reserves-rate"]', "3.77")
    page.check(coverage)
    # Required on the debt edit form; blank silently blocks submit.
    page.fill(f'{_D} input[name="hold_term_years"]', "35")
    page.click(f'{_D} button[type="submit"]')
    wait_for_htmx(page)

    _open_edit_drawer(page, "Mezzanine Series B-1", ready)
    assert page.locator(ready).input_value() == "leftover_cash"
    assert page.locator(rules).get_attribute("open") is not None
    assert "(on)" in page.locator(f"{rules} summary").inner_text().lower()
    for box in (owner, calendar, coverage):
        assert page.locator(box).is_checked(), box
    assert page.locator(f'{_D} [data-testid="lc-fee-label"]').input_value() == "Asset manager fee"
    assert float(page.locator(f'{_D} [data-testid="lc-reserves-rate"]').input_value()) == 3.77
    # Nothing else in the section was set.
    assert page.locator(f'{_D} [data-testid="lc-current-rate"]').input_value() == ""
    assert not page.locator(f'{_D} [data-testid="lc-surplus"]').is_checked()
