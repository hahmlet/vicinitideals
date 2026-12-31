"""Two Lots-page filters in a browser (Steph 2026-12-31): lots that sold lately for
less than the price shown (FOLLOWUPS 652), and churches, nonprofits and public owners
left out (FOLLOWUPS 620). Neither moves a colour or a price.

Each lot is looked up by its own number, never hoped for on page one. Read-only.
Skips where no run is loaded, where the lot has moved on (its sale is now over two
years old, or the county values it lower), or where the owner types were not loaded
(``scripts/flats_owner_types.py load``).

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_flats_sold_and_owner_filters.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Locator, Page, expect

pytestmark = pytest.mark.e2e

SIMPSON = "1N2E18CC  -04100"  # 4225 NE Simpson St, Portland: sold 2026-07 for $309,742
SISKIYOU = "1N2E26BC  -00900"  # 12318 NE Siskiyou St, Portland: a church owns it


def _show(page: Page) -> None:
    """Press Show and wait for the page it loads, not the one it leaves."""
    with page.expect_navigation(wait_until="load"):
        page.get_by_role("button", name="Show").click()


def _find(page: Page, base_url: str, tlid: str) -> Locator:
    """The Lots page with only the one lot on it; returns its row."""
    page.goto(f"{base_url}/flats/lots")
    if page.get_by_text("No completed run has been loaded").count():
        pytest.skip("no run loaded on this instance")
    page.locator('input[name="q"]').fill(tlid)
    _show(page)
    row = page.locator("#lot-table tbody tr", has_text=tlid[-5:])
    if not row.count():
        pytest.skip("the lot is not on this instance")
    return row


def _dollars(text: str) -> list[int]:
    return [int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", text)]


def test_a_lot_that_sold_for_less_is_found_and_says_when_and_for_how_much(
    logged_in_page: Page, base_url: str
) -> None:
    page = logged_in_page
    row = _find(page, base_url, SIMPSON)
    note = row.locator(".ppu-sold-lower")
    if not note.count() or _dollars(row.locator(".ppu-cell").inner_text())[0] <= 100_000:
        pytest.skip("the lot's sale is no longer both recent and under the price shown")
    colour = row.locator("td").nth(6).inner_text()

    page.locator("#sold-low-filter").check()
    _show(page)
    expect(page.locator("#sold-low-filter")).to_be_checked()
    expect(row).to_have_count(1)
    assert row.locator("td").nth(6).inner_text() == colour
    expect(note).to_contain_text(re.compile(r"sold for less in [A-Z][a-z]+ 20\d\d: \$[\d,]+, \$[\d,]+ a home"))
    sold = _dollars(note.inner_text())
    shown = _dollars(row.locator(".ppu-cell").inner_text())[0]
    assert sold[1] <= 100_000 < shown

    row.locator("td a").first.click()
    said = page.locator("#lot-price-sold-lower")
    expect(said).to_be_visible()
    expect(said).to_contain_text(f"It sold for ${sold[0]:,}")
    expect(page.locator("#lot-price-text")).to_contain_text(f"${shown:,}")


def test_every_lot_in_the_sold_lately_list_belongs_there(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green&soldlow=1")
    if not page.locator("#lot-table").count() or page.get_by_text("No lots match.").count():
        pytest.skip("no such lots on this instance")
    rows = page.locator("#lot-table tbody tr")
    for i in range(rows.count()):
        shown = _dollars(rows.nth(i).locator(".ppu-cell").inner_text())[0]
        sold = _dollars(rows.nth(i).locator(".ppu-sold-lower").inner_text())
        assert sold[1] <= 100_000 < shown, rows.nth(i).inner_text()


def test_the_owner_filter_leaves_a_church_s_lot_out_and_puts_it_back(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    row = _find(page, base_url, SISKIYOU)
    page.locator("#owners-filter").check()
    _show(page)
    expect(page.locator("#owners-filter")).to_be_checked()
    if page.locator("#owners-not-read").count():
        pytest.skip("no owner types loaded onto the copy in use")
    expect(row).to_have_count(0)

    page.locator("#owners-filter").uncheck()
    _show(page)
    expect(row).to_have_count(1)
    row.locator("td a").first.click()
    owner = page.locator("#lot-owner-type")
    expect(owner).to_be_visible()
    expect(owner).to_contain_text("a church or other religious organization owns this lot")
    expect(owner).to_contain_text("A note, never a colour")
