"""The Materials view under a plan (Factory-Sim, DECISIONS O-pages) in a browser.

From the plan page's Materials link: the order totals, the site container, an
item opened to its buying options and closed again, the "Not needed now" filter,
search, and the Suppliers tab, each swapped in place by HTMX. A plan version
with nothing published says there is nothing to adjust.

Read-only on purpose: the E2E account may be the editor's on some instance, and
these are Steph's real buying choices, so nothing here saves. Skips where the
plan's list has not been loaded (``scripts/factory_materials_import.py``).

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_factory_materials.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

KEY = "pod80x25@3"


def _settled(page: Page) -> None:
    """Wait until HTMX has finished the last swap. A person does not type in the next field within
    milliseconds of choosing a filter; the test would, and race the filter's reply."""
    page.wait_for_function("!document.querySelector('.htmx-request, .htmx-swapping, .htmx-settling')")


def _open(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/flats/plans/{KEY}")
    link = page.locator("#plan-materials")
    expect(link).to_be_visible()
    link.click()
    expect(page).to_have_url(re.compile(rf"/flats/plans/{re.escape(KEY)}/materials$"))
    if page.locator("#mat-none").count():
        pytest.skip("no materials list loaded for this plan on this instance")


def test_materials_view_shows_the_order_and_swaps_in_place(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    _open(page, base_url)
    ws = page.locator("#mat-ws")
    expect(ws).to_be_visible()
    expect(page.locator("#s-total")).to_contain_text("$")
    expect(page.locator("#s-total-l")).to_contain_text("Order total")
    expect(page.locator("#box-stats .stat-card")).to_have_count(4)
    expect(page.locator("#status")).to_contain_text(re.compile("Changes save|can view this page"))

    # open the first item to its buying options, then close it again
    toggle = page.locator("button.toggle[id^='t-']").first
    code = toggle.get_attribute("id")[2:]
    toggle.click()
    expect(page.locator("tr.detail").first).to_be_visible()
    expect(page.locator("tr.detail").first).to_contain_text("How the quantity is counted")
    page.locator(f"[id='t-{code}']").click()
    expect(page.locator("tr.detail")).to_have_count(0)

    # the items no layout needs now
    page.select_option("#filter", "dormant")
    expect(page.locator("#items-view")).to_contain_text("Not needed now")
    page.select_option("#filter", "all")
    _settled(page)

    # search keeps the typed text across the swap
    page.fill("#q", code.lower())
    expect(page.locator(f"tr.item[data-code='{code}']")).to_have_count(1)
    expect(page.locator("#q")).to_have_value(code.lower())
    page.fill("#q", "")

    # suppliers tab
    page.click("#tab-sup")
    expect(page.locator("#sup-view")).to_be_visible()
    expect(page.locator("#sup-body tr").first).to_be_visible()
    page.click("#tab-items")
    expect(page.locator("#items-view")).to_be_visible()


def test_another_plan_version_has_nothing_to_adjust(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/plans/pod80x25@2/materials")
    expect(page.locator("#mat-none")).to_contain_text("Nothing to adjust")
    expect(page.locator("#mat-ws")).to_have_count(0)
