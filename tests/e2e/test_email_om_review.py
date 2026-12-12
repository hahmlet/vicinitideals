"""OM check review page (FOLLOWUPS 258), in a browser.

What matters most is that the OM page image actually draws and the box lands
on it when a number's source is clicked: a review page whose image is broken
still shows the numbers, and ticking them would be checking nothing.

Nothing is submitted: Create would make a real deal on the live instance.

The inbox test always runs. The review test needs an email the OM reader has
read (it costs an API call and an email, so no test makes one):

    $env:E2E_BASE_URL="https://viciniti.deals"
    $env:E2E_OM_EMAIL_ID="<inbound email id>"   # from /ui/email-inbox
    uv run pytest tests/e2e/test_email_om_review.py -m e2e -v
"""

from __future__ import annotations

import os

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_inbox_loads(logged_in_page: Page) -> None:
    page = logged_in_page
    resp = page.goto("/ui/email-inbox", wait_until="domcontentloaded")
    assert resp is not None and resp.status == 200


def test_review_page_draws_the_om_and_boxes_a_number(logged_in_page: Page) -> None:
    email_id = os.environ.get("E2E_OM_EMAIL_ID")
    if not email_id:
        pytest.skip("E2E_OM_EMAIL_ID not set (needs an email the OM reader has read)")
    page = logged_in_page
    page.goto(f"/ui/deals/email/{email_id}/review", wait_until="domcontentloaded")

    img = page.locator("#om-img")
    expect(img).to_be_visible(timeout=15_000)
    page.wait_for_function(
        "() => { const i = document.getElementById('om-img'); return i && i.complete && i.naturalWidth > 0; }",
        timeout=20_000,
    )

    source = page.locator(".om-src button.boxed").first
    expect(source).to_be_visible()
    source.click()
    page.wait_for_function(
        "() => { const i = document.getElementById('om-img'); return i.complete && i.naturalWidth > 0; }",
        timeout=20_000,
    )
    box = page.locator("#om-page .om-box").first
    expect(box).to_be_visible()
    # The box sits on the page image, not off it.
    img_box, mark = img.bounding_box(), box.bounding_box()
    assert img_box and mark
    assert img_box["x"] <= mark["x"] <= img_box["x"] + img_box["width"]
    assert img_box["y"] <= mark["y"] <= img_box["y"] + img_box["height"]

    # Ticking a number moves the counter (nothing is saved until Create).
    before = int(page.locator("#om-ticked").inner_text())
    tick = page.locator('#om-form input[name^="checked_"]:not(:checked)').first
    tick.check()
    expect(page.locator("#om-ticked")).to_have_text(str(before + 1))
