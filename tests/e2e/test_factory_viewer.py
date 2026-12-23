"""The 3D home viewer's page (Factory-Sim, DECISIONS O-viewer) in a browser.

The Plans page's big button opens the viewer on a page of its own, near full
screen, and the way back leads to Plans; at a computer's width and a phone's.
A plan with nothing published says so. The viewer's script is swapped for the
stand-in (tests/fixtures/factory/home-viewer), so this tests the page and the
data behind it on any instance; Factory-Sim tests the viewer itself.

Read-only: it publishes nothing. The published-home part skips where nothing is
published or the viewer's files are not on the site.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_factory_viewer.py -m e2e -v
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

STAND_IN = Path(__file__).resolve().parents[1] / "fixtures" / "factory" / "home-viewer" / "home-viewer.stand-in.js"
WIDTHS = {"computer": (1440, 900), "phone": (390, 844)}


@pytest.mark.parametrize("width", WIDTHS)
def test_the_button_opens_the_viewer_near_full_screen_and_back(
    logged_in_page: Page, base_url: str, width: str
) -> None:
    page = logged_in_page
    w, h = WIDTHS[width]
    page.set_viewport_size({"width": w, "height": h})
    page.route(
        "**/static/home-viewer/*.js",
        lambda r: r.fulfill(body=STAND_IN.read_text(encoding="utf-8"), content_type="text/javascript"),
    )
    page.goto(f"{base_url}/flats/plans")
    button = page.locator("#plans-3d")
    expect(button).to_be_in_viewport()
    expect(button).to_have_text("Open the 3D home viewer")
    box = button.bounding_box()
    assert box and box["height"] >= 44 and box["x"] + box["width"] <= w
    expect(page.locator("[data-hv-data]")).to_have_count(0)
    button.click()
    expect(page).to_have_url(re.compile(r"/flats/plans/[^/]+/3d$"))
    back = page.locator("#pv-back")
    expect(back).to_be_in_viewport()
    if page.locator("#pv-none").count():
        pytest.skip("no home published, or no viewer files, on this instance")

    home = page.locator("#pv-home")
    expect(home).to_contain_text(re.compile(r"Stand-in viewer: \d+ parts"))
    size = home.bounding_box()
    assert size and size["width"] == w and size["height"] >= h * 0.9
    assert page.evaluate("document.documentElement.scrollWidth") <= w
    back.click()
    expect(page).to_have_url(re.compile(r"/flats/plans$"))


def test_a_plan_with_nothing_published_says_so(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/plans/pod80x25@2/3d")
    expect(page.locator("#pv-none")).to_contain_text("Nothing is published yet")
    page.locator("#pv-back").click()
    expect(page).to_have_url(re.compile(r"/flats/plans$"))
