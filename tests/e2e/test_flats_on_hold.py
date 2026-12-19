"""On hold and church land (FOLLOWUPS 293) in a browser: the Lots page's
"Only on hold" filter keeps lots marked ON HOLD, and the lot it opens says
"On hold: wants a multi-building plan" beside a colour it never changes; the
"Only church land" filter opens to a lot tagged CHURCH LAND.

Read-only. Skips where no run is loaded, or no church reading has been loaded
onto the copy in use (``scripts/flats_lot_church.py load``), since without one
nothing is tagged or on hold.

Run (not against production until the branch ships):
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_flats_on_hold.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

HOLD_WORDS = "On hold: wants a multi-building plan"


def _lots(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/flats/lots")
    if page.get_by_text("No completed run has been loaded").count():
        pytest.skip("no run loaded on this instance")


def _first_lot(page: Page) -> str:
    first = page.locator("#lot-table tbody tr").first.locator("td a").first
    href = first.get_attribute("href")
    assert href
    first.click()
    return href.split("/flats/lots/", 1)[1].split("?", 1)[0]


def test_an_on_hold_lot_shows_the_marker_and_keeps_its_colour(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    _lots(page, base_url)

    page.locator("#hold-filter").check()
    page.get_by_role("button", name="Show").click()
    page.wait_for_url(re.compile(r"hold=1"))
    expect(page.locator("#hold-filter")).to_be_checked()
    if page.locator("#church-not-read").count() or page.get_by_text("No lots match.").count():
        pytest.skip("no church reading loaded on the copy in use")
    expect(page.locator("#lot-table tbody tr").first.locator(".lot-on-hold")).to_be_visible()

    county_tlid = _first_lot(page)

    marker = page.locator("#lot-on-hold")
    expect(marker).to_be_visible()
    expect(marker).to_contain_text(HOLD_WORDS)
    # The answer is still there: a marker, never a colour.
    expect(page.locator("#lot-verdict")).to_be_visible()
    expect(page.locator("#lot-church")).to_have_count(0)

    report = page.request.get(f"{base_url}/api/flats/lot/{county_tlid}").json()
    assert report["on_hold"]["words"] == HOLD_WORDS
    assert report["on_hold"]["never_a_colour"] is True
    assert report["church"] is None


def test_a_church_lot_is_tagged_and_never_on_hold(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    _lots(page, base_url)

    page.locator("#church-filter").check()
    page.get_by_role("button", name="Show").click()
    page.wait_for_url(re.compile(r"church=1"))
    if page.locator("#church-not-read").count() or page.get_by_text("No lots match.").count():
        pytest.skip("no church reading loaded on the copy in use")

    county_tlid = _first_lot(page)

    tag = page.locator("#lot-church")
    expect(tag).to_be_visible()
    expect(tag).to_contain_text("CHURCH LAND")
    expect(tag).to_contain_text("never a colour")
    expect(page.locator("#lot-on-hold")).to_have_count(0)
    expect(page.locator("#lot-verdict")).to_be_visible()

    report = page.request.get(f"{base_url}/api/flats/lot/{county_tlid}").json()
    assert report["church"]["never_a_colour"] is True
    assert report["on_hold"] is None
