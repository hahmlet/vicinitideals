"""Price per home in a browser: the Lots-page filter and the lot-page label.

The price is a label, never a screen: nothing here changes a lot's colour.
Nothing is recorded -- the pages are read-only. Where no run is loaded the
tests skip.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_flats_price.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

_DOLLARS = re.compile(r"\$([\d,]+)")


def _skip_if_empty(page: Page) -> None:
    if page.get_by_text("No completed run has been loaded").count():
        pytest.skip("no run loaded on this instance")
    if page.get_by_text("No lots match.").count():
        pytest.skip("no lots match on this instance")


def _per_home(cell_text: str) -> int | None:
    found = _DOLLARS.search(cell_text)
    return int(found.group(1).replace(",", "")) if found else None


def test_every_lot_row_carries_a_price_per_home_and_the_filter_defaults_to_100000(
    logged_in_page: Page, base_url: str
) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green")
    _skip_if_empty(page)

    expect(page.get_by_role("columnheader", name="Price per home")).to_be_visible()
    expect(page.locator("#ppu-max")).to_have_value("100000")
    expect(page.locator("#ppu-on")).not_to_be_checked()
    expect(page.get_by_role("columnheader", name="Last sale")).to_be_visible()
    assert page.locator("#lot-table tbody tr td.sale-cell").count() == page.locator("#lot-table tbody tr").count()
    cells = page.locator("#lot-table tbody tr td.ppu-cell")
    assert cells.count() == page.locator("#lot-table tbody tr").count()
    for i in range(cells.count()):
        text = cells.nth(i).inner_text()
        assert _per_home(text) is not None or "no price" in text or "fewer than 4 homes" in text


def test_the_filter_keeps_only_lots_at_or_under_the_ceiling_and_never_hides_no_price(
    logged_in_page: Page, base_url: str
) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green")
    _skip_if_empty(page)

    page.locator("#ppu-on").check()
    page.locator("#ppu-max").fill("30000")
    page.get_by_role("button", name="Show").click()
    expect(page).to_have_url(re.compile("ppu_max=30000"))

    expect(page.locator("#ppu-on")).to_be_checked()
    _skip_if_empty(page)
    cells = page.locator("#lot-table tbody tr td.ppu-cell")
    for i in range(cells.count()):
        got = _per_home(cells.nth(i).inner_text())
        assert got is None or got <= 30_000, cells.nth(i).inner_text()

    # A lower ceiling can only narrow the answer; the colour filter is still green.
    page.locator("#ppu-max").fill("15000")
    page.get_by_role("button", name="Show").click()
    expect(page).to_have_url(re.compile("ppu_max=15000"))
    expect(page.locator("#ppu-max")).to_have_value("15000")
    if not page.get_by_text("No lots match.").count():
        cells = page.locator("#lot-table tbody tr td.ppu-cell")
        for i in range(cells.count()):
            got = _per_home(cells.nth(i).inner_text())
            assert got is None or got <= 15_000, cells.nth(i).inner_text()
        badges = page.locator("#lot-table tbody tr td .badge-green")
        assert badges.count() >= 1


def test_a_priced_lot_opens_to_a_label_with_its_source_and_as_of(
    logged_in_page: Page, base_url: str
) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green&ppu=1&ppu_max=30000&sort=ppu")
    _skip_if_empty(page)

    cells = page.locator("#lot-table tbody tr td.ppu-cell")
    target = None
    for i in range(cells.count()):
        if _per_home(cells.nth(i).inner_text()) is not None:
            target = i
            break
    if target is None:
        pytest.skip("no priced green lot at or under the default on this instance")
    shown = _per_home(cells.nth(target).inner_text())
    page.locator("#lot-table tbody tr").nth(target).locator("td a").first.click()

    block = page.locator("#lot-price")
    expect(block).to_be_visible()
    expect(page.locator("#lot-price-text")).to_contain_text(f"${shown:,}")
    source = page.locator("#lot-price-source").inner_text()
    assert source in ("County real market value", "Nearby land sales", "Recent sale of this lot"), source
    expect(page.locator("#lot-price-asof")).to_contain_text("RLIS" if source.startswith("County") else re.compile(r"\d{4}-\d\d"))
    # The colour the lot has is still on the page, beside the verdict.
    expect(page.locator("#lot-verdict")).to_contain_text("green")


def test_a_lot_is_never_shown_for_less_than_it_just_sold_for(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 620: a sale of the lot in the two years before the county copy is the lowest
    price shown. A lot sold with others carries its share, so only a lone sale is compared."""
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green&ppu=1&ppu_max=100000")
    _skip_if_empty(page)
    rows = page.locator("#lot-table tbody tr").filter(has_text="Recent sale of this lot")
    if not rows.count():
        pytest.skip("no green lot on the first page is priced by its own recent sale")
    shown = _per_home(rows.first.locator("td.ppu-cell").inner_text())
    rows.first.locator("td a").first.click()

    expect(page.locator("#lot-price-source")).to_have_text("Recent sale of this lot")
    said = page.locator("#lot-price-sale").inner_text()
    assert "It sold for that lately" in said
    how = page.locator("#lot-price-how").inner_text()
    used = re.search(r"Price \$([\d,]+) from", how)
    county = re.search(r"more than the county's \$([\d,]+)", said)
    assert used is not None and county is not None and shown is not None
    price = int(used.group(1).replace(",", ""))
    assert price > int(county.group(1).replace(",", ""))
    if "its share" not in said:
        assert f"Last sale ${price:,}" in how
    expect(page.locator("#lot-verdict")).to_contain_text("green")


def test_a_big_green_lot_is_priced_over_the_homes_shown_to_fit(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 561: the price is over one building of four, or over
    eight homes only where a second building was placed beside it."""
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green")
    _skip_if_empty(page)
    expect(page.locator("#ppu-pod")).to_have_count(0)

    rows = page.locator("#lot-table tbody tr")
    size = page.get_by_role("columnheader", name="Lot size").evaluate("th => th.cellIndex")
    for i in range(rows.count()):
        area = re.sub(r"[^\d]", "", rows.nth(i).locator("td").nth(size).inner_text())
        shown = _per_home(rows.nth(i).locator("td.ppu-cell").inner_text())
        if area and int(area) >= 9_000 and shown is not None:
            words = rows.nth(i).locator(".ppu-homes").inner_text()
            rows.nth(i).locator("td a").first.click()
            break
    else:
        pytest.skip("no priced green lot of 9,000 sq ft or more on the first page")

    said = re.fullmatch(r"best estimate, over the (4|8) homes shown to fit", words.strip())
    assert said is not None, words
    homes = int(said.group(1))
    expect(page.locator("#lot-price-homes")).to_have_text(words.strip())
    expect(page.locator("#lot-second-building")).to_contain_text(
        "Two buildings of four were placed here together" if homes == 8 else "building"
    )
    total = re.search(r"Price \$([\d,]+) from", page.locator("#lot-price-how").inner_text())
    assert total is not None
    assert abs(int(total.group(1).replace(",", "")) / homes - shown) <= 1
    expect(page.locator("#lot-verdict")).to_contain_text("green")


def test_the_theoretical_maximum_is_the_lower_number_and_says_it_is_not_checked(
    logged_in_page: Page, base_url: str
) -> None:
    """Steph 2026-12-27: the higher number is the best estimate, the lower one the theoretical maximum."""
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green")
    _skip_if_empty(page)
    cells = page.locator("#lot-table tbody tr").filter(has=page.locator(".ppu-maximum"))
    if not cells.count():
        pytest.skip("no green lot on the first page could hold more than four homes")
    row = cells.first
    note = row.locator(".ppu-maximum").inner_text()
    best, most = _per_home(row.locator("td.ppu-cell").inner_text()), _per_home(note)
    assert best is not None and most is not None and most < best
    assert note.startswith("theoretical maximum") and "not checked" in note

    row.locator("td a").first.click()
    expect(page.locator("#lot-price-text")).to_have_text(f"${best:,}")
    expect(page.locator("#lot-price-maximum")).to_contain_text(f"${most:,}")
    expect(page.locator("#lot-price-maximum")).to_contain_text("not checked")


def test_a_yellow_lot_says_the_price_holds_only_if_four_homes_work(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=yellow")
    _skip_if_empty(page)
    words = page.locator("#lot-table .ppu-homes")
    if not words.count():
        pytest.skip("no priced yellow lot on the first page")
    for i in range(words.count()):
        expect(words.nth(i)).to_have_text("if 4 homes work here")
