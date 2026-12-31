"""Price per home in a browser: the Lots-page filter and the lot-page label.

The price is a label, never a screen: nothing here changes a lot's colour.
Nothing is recorded -- the pages are read-only. Where no run is loaded the
tests skip. A lot the test is about is looked up by its own number, never
hoped for on page one; those skip until the county accounts are loaded
(``scripts/flats_county_accounts.py``, then ``flats_backfill_lot_prices.py``).

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_flats_price.py -m e2e -v
"""

from __future__ import annotations

import re
from urllib.parse import quote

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
        assert _per_home(text) is not None or "price unknown" in text or "fewer than 4 homes" in text


def test_the_filter_keeps_only_lots_known_to_be_at_or_under_the_ceiling(
    logged_in_page: Page, base_url: str
) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green")
    _skip_if_empty(page)

    page.locator("#ppu-on").check()
    page.locator("#ppu-max").fill("90000")
    page.get_by_role("button", name="Show").click()
    expect(page).to_have_url(re.compile("ppu_max=90000"))

    expect(page.locator("#ppu-on")).to_be_checked()
    _skip_if_empty(page)
    cells = page.locator("#lot-table tbody tr td.ppu-cell")
    for i in range(cells.count()):
        got = _per_home(cells.nth(i).inner_text())
        assert got is not None and got <= 90_000, cells.nth(i).inner_text()

    # A lower ceiling can only narrow the answer; the colour filter is still green.
    page.locator("#ppu-max").fill("70000")
    page.get_by_role("button", name="Show").click()
    expect(page).to_have_url(re.compile("ppu_max=70000"))
    expect(page.locator("#ppu-max")).to_have_value("70000")
    if not page.get_by_text("No lots match.").count():
        cells = page.locator("#lot-table tbody tr td.ppu-cell")
        for i in range(cells.count()):
            got = _per_home(cells.nth(i).inner_text())
            assert got is not None and got <= 70_000, cells.nth(i).inner_text()
        badges = page.locator("#lot-table tbody tr td .badge-green")
        assert badges.count() >= 1


def test_a_priced_lot_opens_to_a_label_with_its_source_and_as_of(
    logged_in_page: Page, base_url: str
) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=green&ppu=1&ppu_max=90000&sort=ppu")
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
    assert source in (
        "County real market value", "County real market value, newest", "Nearby land sales", "Recent sale of this lot"
    ), source
    dated = "RLIS" if source == "County real market value" else re.compile(r"\d{4}-\d\d")
    expect(page.locator("#lot-price-asof")).to_contain_text(dated)
    # The colour the lot has is still on the page, beside the verdict.
    expect(page.locator("#lot-verdict")).to_contain_text("green")


def _open(page: Page, base_url: str, tlid: str, county: str = "multnomah") -> str:
    """The lot's own page, by number; returns what it says about the price."""
    page.goto(f"{base_url}/flats/lots/{county}/{quote(tlid)}")
    if not page.locator("#lot-price").count():
        pytest.skip("the lot is not on this instance")
    return page.locator("#lot-price").inner_text()


def _listed(page: Page, base_url: str, tlid: str, more: str = "") -> bool:
    """Whether the Lots page, asked for this one lot, lists it."""
    page.goto(f"{base_url}/flats/lots?q={quote(tlid)}{more}")
    expect(page.locator("#ppu-on")).to_be_visible()
    return page.locator("#lot-table tbody tr", has_text=tlid[-5:]).count() == 1


@pytest.mark.parametrize(("tlid", "sold"), [
    ("1S2E20AD  -09900", 520_000),  # 7843 SE Henderson Ct, 2026-03
    ("1S2E18DC  -11300", 550_000),  # 5215 SE Duke St, 2025-10
    ("1S2E11CB  -04600", 500_000),  # 3726 SE 122nd Ave, 2025-05
])
def test_a_lot_is_never_shown_for_less_than_it_just_sold_for(
    logged_in_page: Page, base_url: str, tlid: str, sold: int
) -> None:
    """FOLLOWUPS 620 and 636: a sale of the lot in the two years before the county copy is
    the lowest price shown."""
    page = logged_in_page
    how = _open(page, base_url, tlid)
    used = re.search(r"Price \$([\d,]+) from", how)
    assert used is not None and int(used.group(1).replace(",", "")) >= sold, how
    assert f"Last sale ${sold:,}" in how or int(used.group(1).replace(",", "")) > sold
    assert not _listed(page, base_url, tlid, f"&ppu=1&ppu_max={sold // 4 - 1}")


def test_a_house_on_a_second_county_account_is_in_the_price(logged_in_page: Page, base_url: str) -> None:
    """FOLLOWUPS 636: 2465 SW Scenic Dr read $7,755 a home, its bare-land account alone."""
    page = logged_in_page
    how = _open(page, base_url, "1S111AB01401", "washington")
    if "newest" not in how:
        pytest.skip("the county accounts are not loaded on this instance")
    shown = _per_home(page.locator("#lot-price-text").inner_text())
    assert shown is not None and shown > 150_000
    assert "county accounts on this lot added together" in how
    assert not _listed(page, base_url, "1S111AB01401", "&ppu=1&ppu_max=100000")
    assert _listed(page, base_url, "1S111AB01401")


@pytest.mark.parametrize(("tlid", "why"), [
    ("1N1E16BD  -09200", "low_land"),  # by 2823 N Rosa Parks Way: a church's ground
    ("1N2E23CD  -01402", "no_land"),  # NE Shaver St: farm land
])
def test_a_lot_whose_price_the_county_does_not_hold_says_so_and_leaves_the_filter(
    logged_in_page: Page, base_url: str, tlid: str, why: str
) -> None:
    page = logged_in_page
    _open(page, base_url, tlid)
    unknown = page.locator("#lot-price-unknown")
    if not unknown.count():
        pytest.skip("the county accounts are not loaded on this instance")
    expect(unknown).to_have_attribute("data-why", why)
    expect(page.locator("#lot-price-text")).to_have_text("price unknown, likely higher")
    assert not _listed(page, base_url, tlid, "&ppu=1&ppu_max=100000")
    assert _listed(page, base_url, tlid)
    expect(page.locator("#lot-table tbody tr td.ppu-cell")).to_contain_text("price unknown, likely higher")


def test_an_older_dearer_sale_is_a_dated_note_beside_the_price(logged_in_page: Page, base_url: str) -> None:
    """3848 SE 99th Ave sold for $410,000 in 2021; the county's figure stays the price."""
    page = logged_in_page
    _open(page, base_url, "1S2E09DA  -07100")
    note = page.locator("#lot-price-older-sale")
    if not note.count():
        pytest.skip("the sales are not filled on this instance, or the county has caught up")
    expect(note).to_contain_text("It sold for $410,000 in 2021, about $102,500 a home")
    shown = _per_home(page.locator("#lot-price-text").inner_text())
    assert shown is not None and shown < 102_500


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
