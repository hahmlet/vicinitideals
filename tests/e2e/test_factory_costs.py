"""The Factory tab under FLATS (Factory-Sim, DECISIONS O-pages) in a browser.

From the FLATS nav's Factory entry: the running costs of the plan in force with no warning
from the self-check, the case buttons, and what-ifs (a person added, a line switched off, the
forklift's fuel) swapped in place by HTMX, then back to the plan.

View-only: the tab saves nothing -- its what-ifs live in the page alone, as on the old page --
and this test changes nothing on the server. Skips where no running-cost inputs have been
loaded (``scripts/factory_costs_import.py``).

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_factory_costs.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def _settled(page: Page) -> None:
    """Wait until HTMX has finished swapping and settling the workspace. The new controls only
    listen once settled (~20 ms); a person cannot act that fast, the test can."""
    page.wait_for_function("!document.querySelector('.htmx-request, .htmx-swapping, .htmx-settling')")


def _open(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/flats/plans")
    link = page.locator("#nav-flats-factory")
    expect(link).to_be_visible()
    link.click()
    expect(page).to_have_url(re.compile(r"/flats/factory$"))
    if page.locator("#rc-none").count():
        pytest.skip("no running-cost inputs loaded on this instance")


def test_factory_tab_shows_the_running_costs_and_what_ifs(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    _open(page, base_url)
    expect(page.locator("#rc-ws")).to_be_visible()
    expect(page.locator("#selfcheck")).to_have_count(0)
    expect(page.locator("#figures .stat-card")).to_have_count(4)
    expect(page.locator("#figures")).to_contain_text("A year")
    expect(page.locator("#total-year")).to_contain_text("$")
    expect(page.locator("#changes")).to_contain_text("This is the plan in force")
    plan_year = page.locator("#total-year").inner_text()

    # a more cautious view, then back
    page.click("#case-high")
    expect(page.locator("#case-high")).to_have_attribute("aria-pressed", "true")
    _settled(page)
    expect(page.locator("#totals-notes")).to_contain_text("View: high")
    page.click("#case-likely")
    expect(page.locator("#total-year")).to_have_text(plan_year)

    # what-ifs: add a person, switch a line off, change the forklift's fuel
    people = page.locator("#people .rc-person").count()
    page.click("#add-person")
    expect(page.locator("#people .rc-person")).to_have_count(people + 1)
    _settled(page)
    expect(page.locator("#changes")).to_contain_text("Added New 1")
    switch = page.locator("#lines input[type=checkbox]").first
    switch.uncheck()
    expect(page.locator("#changes")).to_contain_text("left out")
    _settled(page)
    page.select_option("#fork-fuel", "propane")
    expect(page.locator("#changes")).to_contain_text("Forklift propane")
    _settled(page)
    expect(page.locator("#total-year")).not_to_have_text(plan_year)

    # back to the plan
    page.click("#reset")
    expect(page.locator("#changes")).to_contain_text("This is the plan in force")
    expect(page.locator("#total-year")).to_have_text(plan_year)
