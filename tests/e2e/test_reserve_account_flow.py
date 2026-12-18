"""The replacement reserve plan in the browser (FOLLOWUPS 290 step 3).

Operating Expenses tab: type an opening deposit and a planned capital item,
save, Calculate, and the account shows year by year with what returns at the
sale. Clearing the rows turns it off again.

Run:
    uv run pytest tests/e2e/test_reserve_account_flow.py -m e2e -v
"""
from __future__ import annotations

import uuid

import pytest
from playwright.sync_api import Page

from tests.e2e.helpers import wait_for_htmx
from tests.e2e.seed import click_compute, create_seeded_deal

pytestmark = pytest.mark.e2e

_BOX = '#module-panel-content [data-testid="reserve-account"]'


def _open_expenses(page: Page, base_url: str, model_id: str) -> None:
    page.goto(f"{base_url}/models/{model_id}/builder?module=opex")
    page.wait_for_selector(_BOX, state="attached", timeout=15_000)


def test_reserve_plan_roundtrip_and_account_table(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    model_id, _project_id = create_seeded_deal(
        page, deal_name=f"E2E Reserve {uuid.uuid4().hex[:6]}", deal_type="acquisition")

    _open_expenses(page, base_url, model_id)
    assert page.locator(_BOX).get_attribute("open") is None          # closed until a plan is set
    page.click(f"{_BOX} summary")
    page.fill(f'{_BOX} [data-testid="rr-opening"]', "5000")
    first = page.locator(f'{_BOX} [data-testid="rr-item-row"]').first
    first.locator('input[name="rr_label"]').fill("Roofs")
    first.locator('input[name="rr_year"]').fill("2")
    first.locator('input[name="rr_amount"]').fill("4000")
    page.click(f'{_BOX} [data-testid="rr-save"]')
    wait_for_htmx(page)

    assert page.locator(_BOX).get_attribute("open") is not None
    assert "(on)" in page.locator(f"{_BOX} summary").inner_text().lower()
    assert page.locator(f'{_BOX} [data-testid="rr-opening"]').input_value() == "5000"
    kept = page.locator(f'{_BOX} [data-testid="rr-item-row"]').first
    assert kept.locator('input[name="rr_label"]').input_value() == "Roofs"
    assert kept.locator('input[name="rr_year"]').input_value() == "2"
    assert kept.locator('input[name="rr_amount"]').input_value().replace(",", "") == "4000"
    assert page.locator(f'{_BOX} [data-testid="reserve-account-pending"]').is_visible()

    click_compute(page, model_id)
    _open_expenses(page, base_url, model_id)
    page.locator(f'{_BOX} [data-testid="reserve-account-table"]').wait_for(state="visible", timeout=10_000)
    assert page.locator(f'{_BOX} [data-testid="reserve-account-year"]').count() >= 2
    year_two = page.locator(f'{_BOX} [data-testid="reserve-account-year"]').nth(1).inner_text()
    assert "Year 2" in year_two and "4,000" in year_two.replace("$", "")
    assert "Returned with the sale" in page.locator(
        f'{_BOX} [data-testid="reserve-account-returned"]').inner_text()

    # Clear the plan: the account goes at the next save.
    page.fill(f'{_BOX} [data-testid="rr-opening"]', "")
    row = page.locator(f'{_BOX} [data-testid="rr-item-row"]').first
    for name in ("rr_label", "rr_year", "rr_amount"):
        row.locator(f'input[name="{name}"]').fill("")
    page.click(f'{_BOX} [data-testid="rr-save"]')
    wait_for_htmx(page)
    assert "(on)" not in page.locator(f"{_BOX} summary").inner_text().lower()
    assert page.locator(_BOX).get_attribute("open") is None
