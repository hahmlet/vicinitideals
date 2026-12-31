"""New homes on a lot (FOLLOWUPS 635) in a browser: 4381 NE Prescott, 31 homes
finished in September 2026, says so on its page and leaves the list when asked.

Each lot is looked up by its own number, never hoped for on page one. Read-only.
Skips where no run is loaded or the permits were not
(``scripts/flats_new_home_permits.py load``).

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_flats_new_homes.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

PRESCOTT = "1N2E19BC  -16401"  # 4381 NE Prescott St, Portland


def _find(page: Page, base_url: str) -> None:
    """The Lots page with only the one lot on it."""
    page.goto(f"{base_url}/flats/lots")
    if page.get_by_text("No completed run has been loaded").count():
        pytest.skip("no run loaded on this instance")
    page.locator('input[name="q"]').fill(PRESCOTT)
    page.get_by_role("button", name="Show").click()
    page.wait_for_url(re.compile(r"[?&]q=1N2E19BC"))
    row = page.locator("#lot-table tbody tr", has_text="16401")
    if not row.count():
        pytest.skip("the lot is not on this instance")
    if not row.locator(".lot-new-homes").count():
        pytest.skip("no permits loaded onto the copy in use")


def test_the_lot_says_the_homes_were_built_and_keeps_its_colour(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    _find(page, base_url)
    row = page.locator("#lot-table tbody tr", has_text="16401")
    expect(row.locator(".lot-new-homes")).to_have_text("new homes built")
    row.locator("td a").first.click()

    note = page.locator("#lot-new-homes")
    expect(note).to_be_visible()
    expect(note).to_have_attribute("data-stage", "built")
    expect(note).to_contain_text(re.compile(r"Portland's records show \d+ new homes finished here"))
    expect(note).to_contain_text("may be older than that")
    expect(note).to_contain_text("A note, never a colour")
    expect(page.locator("#lot-verdict")).to_be_visible()
    report = page.request.get(f"{base_url}/api/flats/lot/multnomah/{PRESCOTT}").json()
    assert report["new_homes"]["stage"] == "built" and report["new_homes"]["never_a_colour"] is True
    assert report["occupancy"] is None or report["occupancy"]["label"] not in ("vacant",)


@pytest.mark.parametrize(("choice", "shown"), [("without", False), ("not_started", False), ("only", True)])
def test_the_filter_leaves_the_lot_out_or_keeps_it(
    logged_in_page: Page, base_url: str, choice: str, shown: bool
) -> None:
    page = logged_in_page
    _find(page, base_url)
    page.locator("#newhomes-filter").select_option(choice)
    page.get_by_role("button", name="Show").click()
    page.wait_for_url(re.compile(rf"newhomes={choice}"))
    expect(page.locator("#newhomes-filter")).to_have_value(choice)
    expect(page.locator("#lot-table tbody tr", has_text="16401")).to_have_count(1 if shown else 0)
