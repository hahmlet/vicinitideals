"""Entering data on the Materials view moves nothing on the screen (Factory-Sim, O-pages).

Steph: "there's a TON of the window jumping up and down vertically as I enter data into fields.
Should be 0.00% of that". With several items open, one item's new option is filled in field by
field, by Tab and by mouse, a bulk price and site stock included, and then removed again. In every
animation frame the page's scroll position, the item's row and the field holding the cursor must be
exactly where they were. Done near the top, in the middle and at the very end of the page, and
again with a slow server and no waiting between fields, where no keystroke may be lost.

It saves, so it runs only against an instance on this computer where the test account is the editor.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

KEY = "pod80x25@3"
OPEN = 9  # items open at once

RECORD = """code => {
  const sc = document.querySelector('.content'), q = s => document.querySelector(s);
  const R = window.rec = {on: true, frames: 0, seen: {}};
  const see = (k, v) => { const s = R.seen[k] = R.seen[k] || [v, v]; s[0] = Math.min(s[0], v); s[1] = Math.max(s[1], v); };
  (function frame() {
    if (!R.on) return;
    R.frames++;
    see('scroll', sc.scrollTop);
    const row = q(`tr.item[data-code='${code}']`), el = document.activeElement;
    see('row', row ? row.getBoundingClientRect().top : 1e6);
    if (el && el.id && el.closest('#items-view')) see(el.id, el.getBoundingClientRect().top);
    requestAnimationFrame(frame);
  })();
}"""


@pytest.fixture
def editor(logged_in_page: Page, base_url: str) -> Page:
    if urlsplit(base_url).hostname not in ("localhost", "127.0.0.1"):
        pytest.skip("it saves, so it runs only against an instance on this computer")
    page = logged_in_page
    page.goto(f"{base_url}/flats/plans/{KEY}/materials")
    if page.locator("#mat-none").count():
        pytest.skip("no materials list loaded for this plan on this instance")
    if page.locator("#mat-ws").get_attribute("data-can-write") != "yes":
        pytest.skip("the test account may not edit here")
    return page


def quiet(page: Page) -> None:
    """Every save has come back and is on the page."""
    page.wait_for_timeout(60)
    page.wait_for_function("!document.querySelector('.htmx-request, .htmx-swapping, .htmx-settling')")
    page.wait_for_timeout(60)


def open_items(page: Page, where: str) -> str:
    """Open several items, scroll to one of them near the top, middle or end, and name it."""
    rows = "tr.item" if where == "top" else "tr.item:has(td.site input)"
    codes = page.locator(rows).evaluate_all("rows => rows.map(r => r.dataset.code)")
    n = len(codes)
    at = {"top": 0, "middle": n // 2, "end": n - 1}[where]
    first = max(0, min(at - OPEN // 2, n - OPEN))
    for code in codes[first : first + OPEN]:
        page.evaluate("code => document.getElementById('t-' + code).click()", code)
        expect(page.locator(f"tr.item[data-code='{code}'] + tr.detail")).to_be_visible()
        quiet(page)
    code = codes[at]
    page.evaluate(
        """([code, where]) => {
          const sc = document.querySelector('.content'), row = document.querySelector(`tr.item[data-code='${code}']`);
          sc.scrollTop = where === 'end' ? sc.scrollHeight : sc.scrollTop + row.getBoundingClientRect().top - 220;
        }""",
        [code, where],
    )
    return code


def enter(page: Page, code: str, *, wait: bool) -> tuple[dict[str, float], dict[str, str]]:
    """Fill in and remove an option and a bulk price. Returns how far each thing moved, and what was kept."""
    def then() -> None:
        if wait:
            quiet(page)

    detail = page.locator(f"tr.item[data-code='{code}'] + tr.detail")
    page.evaluate(RECORD, code)
    was = detail.locator("tr[data-opt]").evaluate_all("rs => rs.map(r => r.dataset.opt)")
    detail.get_by_role("button", name="Add a buying option").click()
    expect(detail.locator("tr[data-opt]")).to_have_count(len(was) + 1)
    oid = next(o for o in detail.locator("tr[data-opt]").evaluate_all("rs => rs.map(r => r.dataset.opt)") if o not in was)
    expect(page.locator(f"#o-{oid}-supplier")).to_be_focused()
    quiet(page)

    # by keyboard, field to field
    page.locator(f"#o-{oid}-supplier").select_option(index=1)
    page.keyboard.press("Tab")
    then()
    page.locator(f"#o-{oid}-kind").select_option("pack")
    page.keyboard.press("Tab")
    then()
    page.locator(f"#o-{oid}-pack").focus()
    for text in ("12", "34.56", "https://example.com/a/long/part-number-123456", "a note typed at speed"):
        page.keyboard.type(text, delay=15)
        page.keyboard.press("Tab")
        then()
    # by mouse
    for f, text in (("price", "29.75"), ("notes", "second thoughts"), ("sku", "PN-77")):
        page.locator(f"#o-{oid}-{f}").click(click_count=3)
        page.keyboard.type(text, delay=15)
        then()
    site = page.locator(f"[id='ss-{code}']")
    has_site = site.count() == 1
    if has_site:
        site.click(click_count=3)
        page.keyboard.type("7", delay=15)
        page.keyboard.press("Tab")
    quiet(page)
    page.locator(f"tr[data-opt='{oid}']").get_by_role("button", name="+ Bulk price").click()
    expect(page.locator("input[id$='-bulkQty']:focus")).to_have_count(1)
    bid = page.evaluate("document.activeElement.id").split("-")[1]
    page.keyboard.type("5", delay=15)
    page.keyboard.press("Tab")
    then()
    page.keyboard.type("21.5", delay=15)
    page.keyboard.press("Tab")
    quiet(page)

    def kept() -> dict[str, str]:
        out = {f: page.input_value(f"#o-{oid}-{f}") for f in ("kind", "pack", "price", "sku", "notes")}
        out |= {"bulkQty": page.input_value(f"#o-{bid}-bulkQty"), "bulkPrice": page.input_value(f"#o-{bid}-price")}
        return out | {"site": site.input_value() if has_site else "7"}

    shown = kept()
    page.locator(f"tr[data-opt='{bid}']").get_by_role("button", name="Remove").click()
    expect(page.locator(f"tr[data-opt='{bid}']")).to_have_count(0)
    page.locator(f"tr[data-opt='{oid}']").get_by_role("button", name="Remove").click()
    expect(page.locator(f"tr[data-opt='{oid}']")).to_have_count(0)
    if has_site:
        site.click(click_count=3)
        page.keyboard.press("Delete")
        page.keyboard.press("Tab")
    quiet(page)
    rec = page.evaluate("() => { rec.on = false; return rec; }")
    assert rec["frames"] > 20
    return {k: round(hi - lo, 2) for k, (lo, hi) in rec["seen"].items()}, shown


WANT = {
    "kind": "pack", "pack": "12", "price": "29.75", "sku": "PN-77", "notes": "second thoughts",
    "bulkQty": "5", "bulkPrice": "21.5", "site": "7",
}


@pytest.mark.parametrize("width", [1440, 1024])
@pytest.mark.parametrize("where", ["top", "middle", "end"])
def test_nothing_moves_while_data_is_entered(editor: Page, where: str, width: int) -> None:
    editor.set_viewport_size({"width": width, "height": 1000})
    code = open_items(editor, where)
    moved, shown = enter(editor, code, wait=True)
    assert {k: v for k, v in moved.items() if v} == {}
    assert shown == WANT


def test_fast_typing_on_a_slow_server_loses_nothing_and_moves_nothing(editor: Page) -> None:
    editor.set_viewport_size({"width": 1440, "height": 1000})
    code = open_items(editor, "middle")
    editor.evaluate("""() => {
      const late = [900, 100, 700, 50], send = XMLHttpRequest.prototype.send;  // one save slower than the next
      let n = 0;
      XMLHttpRequest.prototype.send = function (body) { setTimeout(() => send.call(this, body), late[n++ % 4]); };
    }""")
    moved, shown = enter(editor, code, wait=False)
    assert {k: v for k, v in moved.items() if v} == {}
    assert shown == WANT


@pytest.mark.parametrize("leave", ["tab", "click"])
def test_a_pasted_home_depot_link_picks_the_supplier_and_moves_nothing(editor: Page, leave: str) -> None:
    page = editor
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.click("#tab-sup")
    expect(page.locator("#sup-view")).to_be_visible()
    site = page.locator("input[id$='-website']").evaluate_all("els => els.filter(e => e.value.split(', ').includes('homedepot.com')).map(e => e.id)")
    if not site:
        pytest.skip("no supplier has homedepot.com on this instance")
    page.click("#tab-items")
    quiet(page)
    code = open_items(page, "middle")
    detail = page.locator(f"tr.item[data-code='{code}'] + tr.detail")
    detail.get_by_role("button", name="Add a buying option").click()
    expect(page.locator("select[id$='-supplier']:focus")).to_have_count(1)
    oid = page.evaluate("document.activeElement.id").split("-")[1]
    quiet(page)
    page.evaluate(RECORD, code)
    page.locator(f"#o-{oid}-sku").click()
    page.keyboard.insert_text("https://www.homedepot.com/p/some-part/100012345")  # as a paste does
    if leave == "tab":
        page.keyboard.press("Tab")
    else:
        page.locator(f"#o-{oid}-price").click()
    expect(page.locator(f"#o-{oid}-supplier")).to_have_value(site[0].split("-")[1])
    quiet(page)
    rec = page.evaluate("() => { rec.on = false; return rec; }")
    assert {k: hi - lo for k, (lo, hi) in rec["seen"].items() if round(hi - lo, 2)} == {}
    page.locator(f"tr[data-opt='{oid}']").get_by_role("button", name="Remove").click()
    expect(page.locator(f"tr[data-opt='{oid}']")).to_have_count(0)


def test_a_filter_chosen_while_typing_waits_for_the_typing(editor: Page) -> None:
    """A reply that would take the row away leaves it while its field is being filled in."""
    page = editor
    page.evaluate("""() => {
      const send = XMLHttpRequest.prototype.send;
      XMLHttpRequest.prototype.send = function (body) { setTimeout(() => send.call(this, body), 700); };
    }""")
    code = page.locator("tr.item:has(.toggle:text('1 option'))").first.get_attribute("data-code")
    page.evaluate("code => document.getElementById('t-' + code).click()", code)
    detail = page.locator(f"tr.item[data-code='{code}'] + tr.detail")
    expect(detail).to_be_visible()
    notes = detail.get_by_label("Notes").first
    old = notes.input_value()
    page.select_option("#filter", "none")  # this item has an option, so the filter drops it
    notes.click()
    page.keyboard.press("End")
    page.keyboard.type(" and more", delay=20)
    quiet(page)
    expect(page.locator("tr.item .buy .sup")).to_have_count(1)  # only the row being typed in
    expect(notes).to_be_focused()
    expect(notes).to_have_value(old + " and more")
    page.keyboard.press("Tab")
    quiet(page)
    expect(notes).to_have_value(old + " and more")
    notes.fill(old)
    page.keyboard.press("Tab")
    quiet(page)
    page.reload()
    page.evaluate("code => document.getElementById('t-' + code).click()", code)
    expect(notes).to_have_value(old)


def test_a_save_that_fails_keeps_what_was_typed_and_says_so(editor: Page) -> None:
    page = editor
    page.locator("tr.item .toggle").first.click()
    notes = page.locator("tr.detail").get_by_label("Notes").first
    old = notes.input_value()
    page.route("**/materials/ws", lambda route: route.abort())
    notes.fill("not lost")
    page.keyboard.press("Tab")
    expect(page.locator("#status")).to_contain_text("did not save")
    expect(notes).to_have_value("not lost")
    page.unroute("**/materials/ws")
    notes.fill(old + " ")
    page.keyboard.press("Tab")
    quiet(page)
    expect(page.locator("#status")).not_to_contain_text("did not save")
    notes.fill(old)
    page.keyboard.press("Tab")
    quiet(page)
