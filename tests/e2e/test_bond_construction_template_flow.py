"""The new-construction bond template picked on the New Deal form (FOLLOWUPS 285).

Runs against an organization that has the ready-made template installed
(``scripts/seed_scenario_template.py --file
scripts/templates/agency_bond_new_construction.json``); skipped where it is
not. Browser all the way: the form, the timeline, Deal Setup, the cost and
income lines, Calculate.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page

from tests.e2e.helpers import read_footer_total, read_sources_total, wait_for_htmx
from tests.e2e.seed import (
    _extract_project_id,
    add_expense_line,
    add_income_stream,
    add_use_line,
    click_compute,
    run_deal_setup_wizard,
    submit_timeline_wizard,
)

pytestmark = pytest.mark.e2e

TEMPLATE = "Agency bond deal, new construction (placeholder numbers)"
SENIOR = "Senior bonds (credit enhanced, forward)"
JUNIOR = "Subordinate bonds"


def _goto(page: Page, base_url: str, model_id: str, module: str) -> None:
    page.goto(f"{base_url}/models/{model_id}/builder?module={module}", wait_until="domcontentloaded")
    page.wait_for_selector("#module-panel-content", timeout=15_000)
    wait_for_htmx(page)


def test_new_deal_from_the_construction_bond_template(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/deals/new", wait_until="domcontentloaded")
    page.wait_for_selector("[name=name]", timeout=10_000)
    option = page.locator('select[name="template_id"] option', has_text=TEMPLATE)
    if option.count() == 0:
        pytest.skip("the new-construction bond template is not installed in this organization")

    page.fill("[name=name]", "E2E Construction bond template")
    page.select_option("[name=deal_type]", "new_construction")
    page.fill('[name="acquisition_cost"]', "600000")
    page.select_option('select[name="template_id"]', option.first.get_attribute("value"))
    page.click("[type=submit]")
    page.wait_for_url("**/models/*/builder**", timeout=15_000)
    match = re.search(r"/models/([0-9a-f-]{36})/builder", page.url)
    assert match, page.url
    model_id = match.group(1)
    project_id = _extract_project_id(page)

    submit_timeline_wizard(
        page, model_id, project_id,
        milestone_types=["close", "construction", "operation_lease_up",
                         "operation_stabilized", "divestment"],
    )

    # Deal Setup says the template's loan takes the automatic loan's place.
    page.goto(f"{base_url}/ui/models/{model_id}/setup?step=2", wait_until="domcontentloaded")
    note = page.locator('[data-testid="stood-in-construction_to_perm"]')
    assert note.count() == 1 and SENIOR in note.inner_text()

    run_deal_setup_wizard(
        page, model_id, debt_types=["construction_to_perm"], debt_sizing_mode="dual_constraint",
    )

    # The template's sources and nothing beside them.
    _goto(page, base_url, model_id, "sources")
    listed = page.locator("#module-panel-content").inner_text()
    for label in (SENIOR, JUNIOR, "Owner Equity"):
        assert label in listed, (label, listed[:800])
    assert "(auto)" not in listed and "GP Equity" not in listed and "LP Equity" not in listed

    add_use_line(page, model_id, "Building", "7000000", milestone_key="construction")
    add_income_stream(page, model_id, unit_count="40", amount_per_unit_monthly="1900")
    add_expense_line(page, model_id, "Insurance", "240000")
    click_compute(page, model_id)

    # Sized by the engine, with the bonds' fees while the building goes up
    # in the budget; sources meet uses.
    _goto(page, base_url, model_id, "uses")
    uses_text = page.locator("#module-panel-content").inner_text()
    assert "Fees During Construction" in uses_text, uses_text[:1200]
    uses_total = read_footer_total(page)
    _goto(page, base_url, model_id, "sources")
    sources_total = read_sources_total(page)
    assert uses_total and sources_total and sources_total > 7_000_000
    assert abs(sources_total - uses_total) <= 1.0, (sources_total, uses_total)

    # Every bond is tax exempt and nothing else pays the costs of issuance
    # over 2%: the senior bonds carry a tax warning on the Sources table.
    senior_row = page.locator("tr[data-module-id]", has_text=SENIOR).first
    assert "1 tax warning" in senior_row.locator('[data-testid="tax-warning-tag"]').inner_text()
    junior_row = page.locator("tr[data-module-id]", has_text=JUNIOR).first
    assert junior_row.locator('[data-testid="tax-warning-tag"]').count() == 0

    # The senior bonds' drawer shows when the loan converts and how it fared.
    senior_row.click()
    page.wait_for_selector('#line-item-drawer [data-testid="conversion-row"]', timeout=10_000)
    drawer = page.locator("#line-item-drawer")
    assert drawer.locator('[data-testid="cv-when"]').input_value() == "operation_stabilized"
    assert drawer.locator('[data-testid="conversion-result"]').count() == 1

    # ... and lists the tax checks: costs of issuance warn, a new building
    # meets the residential rental rule.
    checks = drawer.locator('[data-testid="tax-check-result"]')
    assert checks.count() == 1
    assert "warning" in drawer.locator('[data-testid="tax-check-issuance_costs"]').inner_text()
    assert "meets it" in drawer.locator('[data-testid="tax-check-residential_rental"]').inner_text()
    assert drawer.locator('[data-testid="tx-private-use"]').count() == 1
