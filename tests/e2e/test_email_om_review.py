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
import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_inbox_loads(logged_in_page: Page) -> None:
    page = logged_in_page
    resp = page.goto("/ui/email-inbox", wait_until="domcontentloaded")
    assert resp is not None and resp.status == 200
    # The OM board (FOLLOWUPS 272): the drop box, and one row per OM job with
    # its status badge. Nothing is dropped: an upload costs a reading.
    expect(page.locator(".topbar-title")).to_have_text("OM Inbox")
    expect(page.locator("#om-drop")).to_be_visible()
    expect(page.locator("#om-board")).to_be_visible()
    rows = page.locator("tr.om-job")
    if rows.count():
        expect(rows.first.locator(".status-badge")).to_be_visible()
        expect(rows.first.locator("a.job-title")).to_have_attribute("href", re.compile(r"/ui/deals/email/.+/review"))


def test_review_page_draws_the_om_and_boxes_a_number(logged_in_page: Page) -> None:
    email_id = os.environ.get("E2E_OM_EMAIL_ID")
    if not email_id:
        pytest.skip("E2E_OM_EMAIL_ID not set (needs an email the OM reader has read)")
    page = logged_in_page
    page.goto(f"/ui/deals/email/{email_id}/review", wait_until="domcontentloaded")

    # The whole OM is laid out, every page labelled with its number.
    labels = page.locator(".om-page-label")
    expect(labels.first).to_be_visible(timeout=15_000)
    count = labels.count()
    assert count >= 2
    expect(labels.nth(count - 1)).to_contain_text(f"Page {count} of {count}")

    source = page.locator(".om-src button.boxed").first
    expect(source).to_be_visible()
    source.click()
    wrap = page.locator(".om-page-wrap.current")
    expect(wrap).to_have_count(1)
    img = wrap.locator("img")
    page.wait_for_function(
        "() => { const i = document.querySelector('.om-page-wrap.current img');"
        " return i && i.complete && i.naturalWidth > 0; }",
        timeout=20_000,
    )
    box = wrap.locator(".om-box").first
    expect(box).to_be_visible()
    # The box sits on the page image, not off it.
    img_box, mark = img.bounding_box(), box.bounding_box()
    assert img_box and mark
    assert img_box["x"] <= mark["x"] <= img_box["x"] + img_box["width"]
    assert img_box["y"] <= mark["y"] <= img_box["y"] + img_box["height"]

    # The OM scrolls freely: the last page draws when scrolled to.
    last = page.locator(".om-page-wrap").last
    last.scroll_into_view_if_needed()
    page.wait_for_function(
        "() => { const w = document.querySelectorAll('.om-page-wrap');"
        " const i = w[w.length - 1].querySelector('img'); return i.complete && i.naturalWidth > 0; }",
        timeout=20_000,
    )

    # Ticking a number moves the counter (nothing is saved until Create).
    before = int(page.locator("#om-ticked").inner_text())
    tick = page.locator('#om-form input[name^="checked_"]:not(:checked):visible').first
    tick.check()
    expect(page.locator("#om-ticked")).to_have_text(str(before + 1))

    # A note with a page button shows that page; keeping it counts it done.
    notes = page.locator(".om-note")
    if notes.count():
        pin = notes.locator(".om-pin").first
        if pin.count():
            pin.click()
            expect(page.locator(".om-page-wrap.current")).to_have_count(1)
        done = int(page.locator("#om-notes-done").inner_text())
        notes.first.locator('input[value="keep"]').check()
        expect(page.locator("#om-notes-done")).to_have_text(str(done + 1) if done == 0 else str(done))

    # Rent roll and expense lines (FOLLOWUPS 264): a line's source shows its
    # page, and unticking an expense line takes it out of the total.
    lines = page.locator("#om-expenses tr[id^='om-row-']")
    if lines.count():
        page.locator("#om-units .om-src button, #om-expenses .om-src button").first.click()
        expect(page.locator(".om-page-wrap.current")).to_have_count(1)
        total = page.locator("#om-exp-total")
        ticked = page.locator("#om-expenses input[name$='__on']:checked")
        if ticked.count():
            before_total = total.inner_text()
            ticked.first.uncheck()
            expect(total).not_to_have_text(before_total)

    # Arithmetic ties (FOLLOWUPS 267): when the email was read with the checks,
    # the box heads the form with a status line and one row per check.
    checks = page.locator("#om-checks")
    if checks.count():
        expect(checks.locator(".om-checks-head")).to_contain_text("checks tie")
        expect(checks.locator("li.om-check").first).to_be_visible()


def test_review_page_zooms_the_om_only(logged_in_page: Page) -> None:
    """Steph 12-14: zoom the OM pages without scaling the whole browser."""
    email_id = os.environ.get("E2E_OM_EMAIL_ID")
    if not email_id:
        pytest.skip("E2E_OM_EMAIL_ID not set (needs an email the OM reader has read)")
    page = logged_in_page
    page.goto(f"/ui/deals/email/{email_id}/review", wait_until="domcontentloaded")
    first = page.locator(".om-page").first
    expect(first).to_be_visible(timeout=15_000)
    before = first.bounding_box()["width"]
    form_width = page.locator("#om-form").bounding_box()["width"]
    page.locator(".om-zoom button[title='Zoom in']").click()
    page.locator(".om-zoom button[title='Zoom in']").click()
    expect(page.locator("#om-zoom-pct")).to_have_text("150%")
    assert first.bounding_box()["width"] > before * 1.4
    assert abs(page.locator("#om-form").bounding_box()["width"] - form_width) < 2  # the rest stays put
    page.locator(".om-zoom button[title='Fit the page to the pane']").click()
    expect(page.locator("#om-zoom-pct")).to_have_text("100%")


def test_merge_page_totals_follow_the_ticks(logged_in_page: Page) -> None:
    """The OM beside its deal (FOLLOWUPS 275). Looks and ticks; never merges."""
    email_id = os.environ.get("E2E_OM_MERGE_ID")
    if not email_id:
        pytest.skip("E2E_OM_MERGE_ID not set (needs a read OM whose property has a deal)")
    page = logged_in_page
    page.goto("/ui/email-inbox", wait_until="domcontentloaded")
    link = page.locator(f'a[href^="/ui/deals/email/{email_id}/merge?opp="]')
    expect(link).to_have_text("Merge into its deal")
    link.click()
    expect(page.locator(".topbar-title")).to_contain_text("Merge into")
    expect(page.locator("#mg-go")).to_be_visible()
    rows = page.locator("#mg-rents tr[data-key], #mg-expenses tr[data-key], #mg-income tr[data-key]")
    if not rows.count():
        return
    expect(page.locator("#mg-t-expenses td").nth(3)).to_contain_text("$")
    before = page.locator("#mg-totals").inner_text()
    rows.first.locator('input[name="take"]').click()
    assert page.locator("#mg-totals").inner_text() != before


def test_an_om_can_be_deleted_and_put_back(logged_in_page: Page) -> None:
    """Delete, then Undo (FOLLOWUPS 283); the row ends as it was."""
    email_id = os.environ.get("E2E_OM_MERGE_ID")
    if not email_id:
        pytest.skip("E2E_OM_MERGE_ID not set (needs an OM on the inbox)")
    page = logged_in_page
    page.goto("/ui/email-inbox", wait_until="domcontentloaded")
    title = page.locator(f'a.job-title[href="/ui/deals/email/{email_id}/review"]')
    expect(title).to_be_visible()
    undo = page.locator("#om-undo button")
    page.locator(f'button.om-delete[hx-post="/ui/deals/email/{email_id}/delete"]').click()
    try:
        expect(undo).to_be_visible()
        expect(title).to_have_count(0)
        expect(page).to_have_url(re.compile(r"/ui/email-inbox$"))  # the row's own link did not fire
    finally:
        undo.click()
    expect(title).to_be_visible()
    expect(page.locator("#om-undo")).to_be_empty()


def test_review_page_offers_one_click_build(logged_in_page: Page) -> None:
    """Financing template, offer date and Build the deal (FOLLOWUPS 268, Steph 12-17).

    Looks only: pressing Build makes a real deal from Steph's OM.
    """
    email_id = os.environ.get("E2E_OM_MERGE_ID")
    if not email_id:
        pytest.skip("E2E_OM_MERGE_ID not set (needs an OM waiting for review)")
    page = logged_in_page
    page.goto(f"/ui/deals/email/{email_id}/review", wait_until="domcontentloaded")
    template = page.locator("#om-template")
    expect(template).to_be_visible(timeout=15_000)
    expect(template.locator("option").first).to_have_text(re.compile("none"))
    offer = page.locator("#om-offer-date")
    expect(offer).to_be_visible()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", offer.input_value())
    expect(page.locator("#om-build")).to_have_text(re.compile("Build the deal"))
    expect(page.get_by_role("button", name="Set up step by step")).to_be_visible()


def test_review_page_offers_joining_an_existing_deal(logged_in_page: Page) -> None:
    """An OM can be built as another property of an existing deal
    (FOLLOWUPS 285 area 11). Looks only: pressing Build changes a real deal."""
    email_id = os.environ.get("E2E_OM_MERGE_ID")
    if not email_id:
        pytest.skip("E2E_OM_MERGE_ID not set (needs an OM waiting for review)")
    page = logged_in_page
    page.goto(f"/ui/deals/email/{email_id}/review", wait_until="domcontentloaded")
    template = page.locator("#om-template")
    expect(template).to_be_visible(timeout=15_000)
    join = page.locator("#om-join-deal")
    if join.count() == 0 or join.locator("option").count() < 2:
        pytest.skip("this organization has no deal to add a property to")
    expect(join.locator("option").first).to_have_text("A new deal")
    note = page.locator("#om-join-note")
    expect(note).to_be_hidden()
    join.select_option(index=1)
    expect(template).to_be_disabled()
    expect(note).to_be_visible()
    join.select_option(index=0)
    expect(template).to_be_enabled()
    expect(note).to_be_hidden()


def test_review_page_shows_the_reserve_note(logged_in_page: Page) -> None:
    """Under the OM's numbers: where the OM puts its replacement reserve and
    what the deal sets aside (FOLLOWUPS 290 step 4). Looks only."""
    email_id = os.environ.get("E2E_OM_MERGE_ID")
    if not email_id:
        pytest.skip("E2E_OM_MERGE_ID not set (needs an OM waiting for review)")
    page = logged_in_page
    page.goto(f"/ui/deals/email/{email_id}/review", wait_until="domcontentloaded")
    note = page.locator('[data-testid="om-reserve-basis"]')
    expect(note).to_be_visible(timeout=15_000)
    expect(note).to_contain_text("Replacement reserve.")
    expect(note).to_contain_text("The deal sets aside")
    # The three reserve facts are rows a person can fill in by hand.
    for name in ("field_replacement_reserve", "field_replacement_reserve_per_unit", "field_reserve_balance"):
        expect(page.locator(f'input[name="{name}"]')).to_have_count(1)


def test_an_om_with_missing_numbers_has_a_note_for_the_broker(logged_in_page: Page) -> None:
    """FOLLOWUPS 268 slice 5: an OM that leaves numbers out shows a note to copy
    to the broker (nothing is sent). Opens the first such OM on the board."""
    page = logged_in_page
    page.goto("/ui/email-inbox", wait_until="domcontentloaded")
    row = page.locator("tr.om-job").filter(has=page.locator("td.job-missing", has_text=re.compile(r"[A-Za-z]")))
    if not row.count():
        pytest.skip("no OM on the board is missing a number")
    href = row.first.locator("a.job-title").get_attribute("href")
    assert href
    page.goto(href, wait_until="domcontentloaded")
    note = page.locator('[data-testid="om-broker-note"]')
    expect(note).to_be_visible(timeout=15_000)
    body = page.locator('[data-testid="om-broker-note-body"]').input_value()
    assert body.startswith("Hi") and "To underwrite it we still need:" in body
    expect(page.locator('[data-testid="om-broker-note-mail"]')).to_have_attribute("href", re.compile(r"^mailto:"))
    expect(page.locator('[data-testid="om-broker-note-copy"]')).to_be_visible()


def test_an_om_with_several_sets_of_numbers_lets_steph_pick_one(logged_in_page: Page) -> None:
    """FOLLOWUPS 268 slice 3: an OM printing several sets of numbers (current,
    T-12, pro forma) shows them side by side, Claude's pick preselected;
    picking another shows that set's own numbers and lines. Nothing is
    submitted. Opens the first such OM on the board."""
    page = logged_in_page
    page.goto("/ui/email-inbox", wait_until="domcontentloaded")
    row = page.locator("tr.om-job").filter(has=page.locator(".job-sets"))
    if not row.count():
        pytest.skip("no OM on the board prints more than one set of numbers")
    href = row.first.locator("a.job-title").get_attribute("href")
    assert href
    page.goto(href, wait_until="domcontentloaded")
    sets = page.locator('[data-testid="om-sets"]')
    expect(sets).to_be_visible(timeout=15_000)
    expect(sets.locator('[data-testid="om-set-recommended"]')).to_have_count(1)
    picks = sets.locator('input[name="om_model"]')
    assert picks.count() >= 2
    checked = sets.locator('input[name="om_model"]:checked')
    expect(checked).to_have_count(1)
    first = checked.get_attribute("value")
    # Pick another set: its own boxes show, the first set's hide.
    other = next(picks.nth(i) for i in range(picks.count()) if picks.nth(i).get_attribute("value") != first)
    value = other.get_attribute("value")
    other.check()
    expect(page.locator(f'[data-om-model="{value}"]').first).to_be_visible()
    expect(page.locator(f'[data-om-model="{first}"]').first).to_be_hidden()
    expect(page.locator(f'th[data-om-set="{value}"]')).to_have_class(re.compile(r"om-set-picked"))
    # The ticked count is the shown set's: never more than its own rows.
    ticked, of = (int(page.locator(sel).inner_text()) for sel in ("#om-ticked", "#om-ticked-of"))
    assert ticked <= of


def test_a_deal_made_from_an_om_links_back_to_it(logged_in_page: Page) -> None:
    """The builder's top-right link returns to the OM import. Looks only."""
    model_id = os.environ.get("E2E_OM_MODEL_ID")
    if not model_id:
        pytest.skip("E2E_OM_MODEL_ID not set (needs a deal made from an OM)")
    page = logged_in_page
    page.goto(f"/models/{model_id}/builder", wait_until="domcontentloaded")
    link = page.locator('.builder-topbar-right [data-testid="om-backlink"]')
    expect(link).to_have_text(re.compile(r"From the OM (email|upload)"))
    link.click()
    expect(page).to_have_url(re.compile(r"/ui/deals/email/[0-9a-f-]+/review$"))
    expect(page.locator(".review-header")).to_be_visible()


def test_county_figures_show_as_the_countys(logged_in_page: Page) -> None:
    """Steph 12-23: a lot size or tax the OM leaves out comes from the
    county's records, marked as theirs, with the record to open. Needs an
    email read (or back-filled) with them, e.g. the Topanga's."""
    email_id = os.environ.get("E2E_OM_COUNTY_EMAIL_ID")
    if not email_id:
        pytest.skip("E2E_OM_COUNTY_EMAIL_ID not set (needs an email with county figures)")
    page = logged_in_page
    page.goto(f"/ui/deals/email/{email_id}/review", wait_until="domcontentloaded")
    marks = page.locator("[data-testid^='om-county-']:not([data-testid^='om-county-info-'])")
    expect(marks.first).to_be_visible(timeout=15_000)
    expect(marks.first).to_contain_text("Not in the OM: from")
    row = page.locator("tr", has=marks.first)
    expect(row.locator(".om-src button.county")).to_have_text("county records")
    expect(row.locator("input[type='text']")).not_to_have_value("")
    tax = page.locator("[data-testid='om-county-assessor_tax']")
    if tax.count():
        expect(tax).to_contain_text("tax billed")
        expect(tax.locator("a")).to_have_attribute("href", re.compile(r"^https://"))
    # An OM that prints its own tax keeps it; the county's shows beside it, unused.
    info = page.locator("[data-testid='om-county-info-assessor_tax']")
    if info.count():
        expect(info).to_contain_text("For information only, not used")
        expect(page.locator("input[name='field_assessor_tax']")).to_have_value("")
