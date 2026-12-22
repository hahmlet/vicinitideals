"""E2E: affordable units for a property tax exemption (FOLLOWUPS 273).

User flow: build a small deal (a 1BR unit type renting above Portland's 60%
MFI limit, its rent line, a property tax line) → ▶ Compute → the Property
tab shows the affordable-units panel as a suggestion → tick "Apply to this
deal", enter water and sewer costs → Save & Compute → the panel says
"Applied", the unit-mix table shows the affordable count, and the inputs
are still there after a reload.

Engine math (limits, allowances, tax share, RAMP tiers, the bar, rent caps
and the tax exemption in the cash flow) is covered by
tests/engines/test_affordable_units.py; the form and settings by
tests/api/test_affordable_units_ui.py.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_affordable_units_flow.py -m e2e -v
"""

from __future__ import annotations

import uuid

import pytest
from playwright.sync_api import Page

from tests.e2e.helpers import wait_for_htmx
from tests.e2e.seed import (
    _extract_project_id,
    _open_overlay_and_fill,
    _safe_goto,
    add_expense_line,
    click_compute,
    create_e2e_scenario,
    run_deal_setup_wizard,
    submit_timeline_wizard,
)

pytestmark = pytest.mark.e2e

_PANEL = '[data-testid="affordable-panel"]'


def _property(page: Page, model_id: str) -> None:
    _safe_goto(page, f"/models/{model_id}/builder?module=property")
    page.evaluate(
        "() => { const w = document.getElementById('timeline-wizard');"
        " if (w) { w.style.display = 'none'; w.remove(); } }"
    )


def test_affordable_units_suggest_then_apply(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    suffix = uuid.uuid4().hex[:6]
    model_id = create_e2e_scenario(page, deal_name=f"E2E Affordable {suffix}", deal_type="acquisition")
    project_id = _extract_project_id(page)
    submit_timeline_wizard(page, model_id, project_id)
    run_deal_setup_wizard(page, model_id, debt_types=["permanent_debt"],
                          debt_terms={"permanent_debt": {"rate_pct": "6.5", "amort_years": "30"}})

    # A 1BR unit type renting above the limit, its rent line, and a tax bill.
    _property(page, model_id)
    add_btn = page.locator('button:has-text("+ Add Unit Type"), button:has-text("+ Add First Unit Type")')
    button_text = "+ Add First Unit Type" if page.locator(
        'button:has-text("+ Add First Unit Type")').count() else "+ Add Unit Type"
    assert add_btn.count() > 0
    _open_overlay_and_fill(page, button_text, "#line-item-drawer", {
        "label": "1BR", "unit_count": "8", "avg_sqft": "650", "beds": "1",
        "market_rent_per_unit": "1600", "in_place_rent_per_unit": "1600",
    })
    # The unit type's rent line, made the way users make it: Property tab →
    # "⟲ Apply to Revenue" (names it "1BR Rent", the link the analysis uses).
    _property(page, model_id)
    page.once("dialog", lambda d: d.accept())
    page.click('button:has-text("Apply to Revenue")')
    wait_for_htmx(page)
    page.wait_for_timeout(500)
    add_expense_line(page, model_id, label="Real Estate Taxes", annual_amount="60000")
    click_compute(page, model_id)

    _property(page, model_id)
    page.wait_for_selector(_PANEL, timeout=10_000)
    status = page.locator(f'{_PANEL} [data-testid="affordable-status"]')
    assert "Not applied" in status.inner_text()
    row = page.locator(f'{_PANEL} [data-testid="affordable-table"] tbody tr', has_text="1BR")
    assert row.count() >= 1

    page.check(f'{_PANEL} [data-testid="affordable-toggle"]')
    page.fill(f'{_PANEL} [data-testid="affordable-water"]', "12000")
    page.fill(f'{_PANEL} [data-testid="affordable-sewer"]', "30000")
    page.click(f'{_PANEL} [data-testid="affordable-save"]')
    page.wait_for_selector(f'{_PANEL} [data-testid="affordable-status"]:has-text("Applied")',
                           timeout=60_000)
    wait_for_htmx(page)
    cell = page.locator('tr:has(td:text-is("1BR")) [data-testid="unit-affordable"]')
    assert "8 of 8" in cell.first.inner_text()

    # Inputs persist across a reload.
    _property(page, model_id)
    page.wait_for_selector(_PANEL, timeout=10_000)
    assert page.locator(f'{_PANEL} [data-testid="affordable-toggle"]').is_checked()
    assert page.locator(f'{_PANEL} [data-testid="affordable-water"]').input_value() == "12000"
    assert "Applied" in page.locator(f'{_PANEL} [data-testid="affordable-status"]').inner_text()


def test_settings_show_eugenes_program_beside_portlands(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 305: Settings → Organization → Affordable Units lists
    Eugene's program (its own sources, no Portland water/sewer discount)
    beside Portland's. Look only; nothing is saved."""
    page = logged_in_page
    page.goto(f"{base_url}/settings/organization", wait_until="domcontentloaded")
    if page.locator("#affordable-settings").count() == 0:
        # The program tables are shown to organization admins only; the
        # API test checks them as an admin.
        pytest.skip("affordable settings are admin-only; test user is not an org admin")
    eugene = page.locator('.aff-rule[data-rule="eugene_lirhpte"]')
    portland = page.locator('.aff-rule[data-rule="portland_nplte"]')
    eugene.wait_for(state="attached", timeout=10_000)
    text = eugene.text_content() or ""
    assert "Eugene" in text and "RAMP" not in text
    assert eugene.locator('[data-testid="aff-limit-2"]').input_value() in ("1329", "1329.0") or (
        "Your organization's values" in text)
    assert "RAMP" in (portland.text_content() or "")
