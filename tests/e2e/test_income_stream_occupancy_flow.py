"""E2E: rent line drawer Occupancy field round-trip (FOLLOWUPS 274).

User flow: add a per-unit rent line with occupancy 90 through the Revenue drawer
-> reopen it -> the typed rent and 90 both read back, and Occupancy stays on
screen when the amount type is switched to flat.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_income_stream_occupancy_flow.py -m e2e -v
"""

from __future__ import annotations

import uuid

import pytest
from playwright.sync_api import Page

from tests.e2e.helpers import wait_for_htmx
from tests.e2e.seed import (
    _extract_project_id,
    add_income_stream,
    create_e2e_scenario,
    submit_timeline_wizard,
)
from tests.e2e.test_eligibility_editors_flow import _open_edit_drawer

pytestmark = pytest.mark.e2e

_D = "#line-item-drawer"


def test_per_unit_rent_line_keeps_occupancy_and_rent(
    logged_in_page: Page, base_url: str
) -> None:
    page = logged_in_page
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(
        page, deal_name=f"E2E RentOccupancy {suffix}", deal_type="acquisition"
    )
    submit_timeline_wizard(page, model_id, _extract_project_id(page))

    label = f"Rent {suffix}"
    add_income_stream(
        page, model_id, label=label, unit_count="4",
        amount_per_unit_monthly="1600", occupancy_pct="90",
    )

    page.goto(f"{base_url}/models/{model_id}/builder?module=revenue")
    wait_for_htmx(page)
    occupancy = f'{_D} input[name="stabilized_occupancy_pct"]'
    _open_edit_drawer(page, label, occupancy)

    assert float(page.locator(occupancy).input_value()) == 90
    assert float(page.locator(f'{_D} input[name="amount_per_unit_monthly"]').input_value()) == 1600

    page.select_option(f'{_D} select[name="amount_type"]', "flat")
    assert page.locator(occupancy).is_visible()
    assert page.locator(occupancy).is_enabled()
