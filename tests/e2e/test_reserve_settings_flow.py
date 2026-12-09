"""E2E: Model Settings reserve sizing rule + earnings round-trip (FOLLOWUPS 250 B).

User flow: open a deal's builder → ⚙ Settings → "Reserve sized by" =
"Largest year's debt service", reserve earns 2% → Save Settings → reopen →
both persisted. Then switch to "Fixed amount" $150,000 → save → reopen.

Engine behaviour (reserve = largest year's debt service, tax-exempt limit,
fixed, earnings line, Sources = Uses) is covered by
tests/engines/test_reserve_sizing_rules.py.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_reserve_settings_flow.py -m e2e -v
"""

from __future__ import annotations

import uuid

import pytest
from playwright.sync_api import Page

from tests.e2e.helpers import wait_for_htmx
from tests.e2e.seed import create_e2e_scenario

pytestmark = pytest.mark.e2e

_DR = "#model-settings-drawer"


def _open_settings(page: Page, base_url: str, model_id: str) -> None:
    page.goto(f"{base_url}/models/{model_id}/builder")
    wait_for_htmx(page)
    page.evaluate(
        "() => { const w = document.getElementById('timeline-wizard');"
        " if (w) { w.style.display = 'none'; w.remove(); } }"
    )
    page.click('button:has-text("Settings")')
    page.wait_for_selector(f'{_DR} select[name="operation_reserve_sizing"]',
                           state="visible", timeout=8_000)


def _save(page: Page) -> None:
    with page.expect_navigation(timeout=15_000):
        page.click(f'{_DR} button:has-text("Save Settings")')
    wait_for_htmx(page)


def test_reserve_sizing_rule_and_earnings_roundtrip(logged_in_page: Page, base_url: str) -> None:
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        logged_in_page, deal_name=f"E2E ReserveRule {suffix}", deal_type="acquisition"
    )
    page = logged_in_page
    _open_settings(page, base_url, model_id)

    sizing = page.locator(f'{_DR} select[name="operation_reserve_sizing"]')
    assert sizing.input_value() == "months", "new deals keep the months rule"
    assert page.locator(f'{_DR} input[name="operation_reserve_earnings_rate_pct"]').input_value() == ""

    sizing.select_option("max_annual_ds")
    page.fill(f'{_DR} input[name="operation_reserve_earnings_rate_pct"]', "2")
    _save(page)

    _open_settings(page, base_url, model_id)
    assert page.locator(f'{_DR} select[name="operation_reserve_sizing"]').input_value() == "max_annual_ds"
    assert float(page.locator(
        f'{_DR} input[name="operation_reserve_earnings_rate_pct"]').input_value()) == 2.0

    page.locator(f'{_DR} select[name="operation_reserve_sizing"]').select_option("fixed")
    page.fill(f'{_DR} input[name="operation_reserve_fixed_amount"]', "150000")
    _save(page)

    _open_settings(page, base_url, model_id)
    assert page.locator(f'{_DR} select[name="operation_reserve_sizing"]').input_value() == "fixed"
    assert page.locator(f'{_DR} input[name="operation_reserve_fixed_amount"]').input_value() == "150000"
