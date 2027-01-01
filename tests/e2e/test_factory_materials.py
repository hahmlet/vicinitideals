"""The Materials view under a plan (Factory-Sim, DECISIONS O-pages) in a browser.

From the plan page's Materials link: the order totals, the site container, an
item opened to its buying options and closed again, the "Not needed now" filter,
search, and the Suppliers tab, each swapped in place by HTMX. A plan version
with nothing published says there is nothing to adjust.

Read-only on purpose: the E2E account may be the editor's on some instance, and
these are Steph's real buying choices, so nothing here saves. The one exception,
filling in a first option under "No buying option yet", runs only against an
instance on this computer where the test account is the editor. Skips where the
plan's list has not been loaded (``scripts/factory_materials_import.py``).

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_factory_materials.py -m e2e -v
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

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


def test_an_item_stays_listed_while_its_first_option_is_filled_in(logged_in_page: Page, base_url: str) -> None:
    """Steph: "When I filter by No Buying Option Yet and then click Add option on an item, the item
    disappears from the filter before I can enter it." """
    if urlsplit(base_url).hostname not in ("localhost", "127.0.0.1"):
        pytest.skip("it saves, so it runs only against an instance on this computer")
    page = logged_in_page
    _open(page, base_url)
    if page.locator("#mat-ws").get_attribute("data-can-write") != "yes":
        pytest.skip("the test account may not edit here")
    with page.expect_response(lambda r: "filter=none" in r.url):
        page.select_option("#filter", "none")
    _settled(page)
    codes = page.locator("tr.item").evaluate_all("rows => rows.map(r => r.dataset.code)")
    code = codes[len(codes) // 2]
    row = page.locator(f"tr.item[data-code='{code}']")
    add = row.get_by_role("button", name="Add a buying option for")
    add.scroll_into_view_if_needed()
    top = row.bounding_box()["y"]
    add.click()

    # still listed, open, where it was, with the cursor in the new option's first field
    detail = row.locator("xpath=following-sibling::tr[1][@class='detail']")
    supplier = detail.get_by_label("Supplier", exact=True)
    expect(supplier).to_be_focused()
    _settled(page)
    assert abs(row.bounding_box()["y"] - top) < 3, "the page jumped away from the item"
    try:
        for field, value in (("Supplier", 1), ("Price", "12.5"), ("Supplier's item number or link", "https://example.com/part")):
            box = detail.get_by_label(field, exact=True)
            with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/materials/ws")):
                if field == "Supplier":
                    box.select_option(index=value)
                else:
                    box.click()
                    page.keyboard.type(value)
                    page.keyboard.press("Tab")
            _settled(page)
            expect(row).to_be_visible()
            assert abs(row.bounding_box()["y"] - top) < 3, f"the page moved after {field}"
        expect(detail.get_by_label("Price", exact=True)).to_have_value("12.5")
        expect(detail.get_by_role("link", name="Open the supplier's page")).to_have_attribute("href", "https://example.com/part")
        expect(row.locator(".chip.warn")).to_have_count(0)
        assert page.locator("tr.item").evaluate_all("rows => rows.map(r => r.dataset.code)") == codes
    finally:
        # leave the instance as it was
        if detail.count():
            detail.get_by_role("button", name="Remove", exact=True).click()
            expect(detail).to_contain_text("No buying options yet")
    expect(row).to_be_visible()
