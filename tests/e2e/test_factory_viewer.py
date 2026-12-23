"""The 3D home viewer's page (Factory-Sim, DECISIONS O-viewer) in a browser.

The Plans page's big button opens the viewer on a page of its own, near full
screen, and the way back leads to Plans; at a computer's width and a phone's.
A plan with nothing published says so. The viewer's script is swapped for the
stand-in (tests/fixtures/factory/home-viewer), so this tests the page and the
data behind it on any instance; Factory-Sim tests the viewer itself.

The button is there only once a home is published; the parts that need one skip
where none is, or where the viewer's files are not on the site.

Read-only on a real instance: it publishes nothing. The one test that sends a
feedback note, with a screenshot taken by the box itself, runs only against an
instance on this computer whose editor is the test account. It runs on the
stand-in's box and again on the installed viewer's own.
scripts/factory_viewer_local.py starts such an instance.

Run:
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_factory_viewer.py -m e2e -v
"""

from __future__ import annotations

import io
import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from PIL import Image, ImageStat
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

STAND_IN = Path(__file__).resolve().parents[1] / "fixtures" / "factory" / "home-viewer" / "home-viewer.stand-in.js"
WIDTHS = {"computer": (1440, 900), "phone": (390, 844)}


def _swap_in_the_stand_in(page: Page) -> None:
    page.route(
        re.compile(r"/static/home-viewer/home-viewer\.[^/]*\.js$"),
        lambda r: r.fulfill(body=STAND_IN.read_text(encoding="utf-8"), content_type="text/javascript"),
    )


@pytest.mark.parametrize("width", WIDTHS)
def test_the_button_opens_the_viewer_near_full_screen_and_back(
    logged_in_page: Page, base_url: str, width: str
) -> None:
    page = logged_in_page
    w, h = WIDTHS[width]
    page.set_viewport_size({"width": w, "height": h})
    _swap_in_the_stand_in(page)
    page.goto(f"{base_url}/flats/plans")
    button = page.locator("#plans-3d")
    if not button.count():
        pytest.skip("no home published on this instance, so no button")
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
        pytest.skip("no viewer files on this instance")

    home = page.locator("#pv-home")
    expect(home).to_contain_text(re.compile(r"Stand-in viewer: \d+ parts"))
    size = home.bounding_box()
    assert size and size["width"] == w and size["height"] >= h * 0.9
    assert page.evaluate("document.documentElement.scrollWidth") <= w
    back.click()
    expect(page).to_have_url(re.compile(r"/flats/plans$"))


@pytest.mark.parametrize("viewer", ["stand-in", "installed"])
def test_a_screenshot_taken_in_the_box_is_sent_and_kept(
    logged_in_page: Page, base_url: str, api_key: str, viewer: str
) -> None:
    if urlsplit(base_url).hostname not in ("127.0.0.1", "localhost"):
        pytest.skip("it sends a note: only on an instance on this computer")
    page = logged_in_page
    page.set_default_timeout(60_000)  # the installed viewer draws the whole home without a graphics card
    refused: list[str] = []
    page.on("console", lambda m: refused.append(m.text) if "Content Security Policy" in m.text else None)
    if viewer == "stand-in":
        _swap_in_the_stand_in(page)
    page.goto(f"{base_url}/flats/plans")
    if not page.locator("#plans-3d").count():
        pytest.skip("no home published on this instance, so no button")
    page.locator("#plans-3d").click()
    page.wait_for_url(re.compile(r"/flats/plans/[^/]+/3d$"))
    home = page.locator("#pv-home")
    if not home.count() or not home.get_attribute("data-hv-send"):
        pytest.skip("no viewer files, or the test account is not this instance's editor")
    if viewer == "installed":
        script = page.request.get(page.locator("script[src*='home-viewer']").evaluate("e => e.src")).text()
        if "hvSend" not in script or "Stand-in" in script:
            pytest.skip("the installed viewer has no feedback box of its own")

    words = f"E2E note {uuid.uuid4().hex}: the hall <b>looks</b> narrow"
    page.get_by_role("button", name="Feedback", exact=True).first.click()
    page.get_by_label("Your feedback").fill(words)
    page.get_by_role("button", name="Take screenshot").click()
    expect(page.get_by_text("Screenshot added.")).to_be_visible(timeout=60_000)
    thumb = page.get_by_role("img", name=re.compile(r"^Screenshot, \d+ KB"))
    expect(thumb).to_be_visible()
    page.wait_for_function(  # the small picture is really drawn, under the page's own policy
        """(c) => new Set(new Uint32Array(c.getContext("2d").getImageData(0, 0, c.width, c.height).data.buffer)).size > 8""",
        arg=thumb.element_handle(),
    )
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_text("Sent.", exact=True)).to_be_visible(timeout=60_000)
    assert refused == []

    key = {"X-API-Key": api_key}
    r = httpx.get(f"{base_url}/api/factory/feedback", params={"unread": "true", "limit": 200}, headers=key, timeout=30)
    assert r.status_code == 200, r.text
    [got] = [n for n in r.json()["notes"] if n["note"]["text"] == words]
    [url] = got["pictures"]
    raw = httpx.get(f"{base_url}{url}", headers=key, timeout=30).content
    with Image.open(io.BytesIO(raw)) as picture:
        assert picture.format == "JPEG"
        sent = got["note"]["pictures"][0]
        assert picture.size == (sent["width"], sent["height"]) and min(picture.size) >= 200
        assert max(ImageStat.Stat(picture.convert("L")).stddev) > 5, "the picture is one flat colour"


def test_a_plan_with_nothing_published_says_so(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/plans/pod80x25@2/3d")
    expect(page.locator("#pv-none")).to_contain_text("Nothing is published yet")
    page.locator("#pv-back").click()
    expect(page).to_have_url(re.compile(r"/flats/plans$"))
