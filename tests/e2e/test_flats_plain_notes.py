"""The lot page reads in plain English: no FOLLOWUPS items, rulings.yaml keys,
coordinator stamps or config paths in a miss, an open question or a "Rests
on:" line; a ruling is named by its day ("our ruling of 24 Dec 2026") with its
id kept in ``data-ruling``. The JSON lot report keeps the full text, less
our file names, ruling key and all.

Read-only. Skips where no run is loaded or the lot no longer carries
GROUND-CLOSE (a re-screen can clear it).

Run (after deploy):
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_flats_plain_notes.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

#: A GREEN lot carrying GROUND-CLOSE on run 158 (the lots list has no flag filter).
LOT = "washington/1S113DA06500"
RULING = "2026-12-24-ground-inside-the-maps-error"

#: An inner reference, written apart from app/services/flats_plain.py.
INNER = re.compile(
    r"(?<![\w-])20\d\d-[01]\d-[0-3]\d-[a-z]"
    r"|FOLLOWUPS|HUMAN_TODO|rulings?\.ya?ml|flats/config|\.ya?ml\b"
    r"|[Cc]oordinator|\bfg\d|\bSteph,? 20\d\d-|\(Steph\)|pending Steph"
)


def test_the_lot_page_shows_no_inner_reference(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots/{LOT}")
    if page.get_by_text("No completed run has been loaded").count():
        pytest.skip("no run loaded on this instance")
    flag = page.locator('li.rule-flag[data-flag="GROUND-CLOSE"]')
    if not flag.count():
        pytest.skip(f"{LOT} does not carry GROUND-CLOSE on the run shown")
    expect(flag.first).to_be_visible()

    shown = page.locator("li.rule-flag, li.rule-bind, .reason-cite")
    assert shown.count()
    for i in range(shown.count()):
        text = shown.nth(i).inner_text()
        assert not INNER.search(text), text

    # The ruling is named by its day; its id stays on the element.
    ruling = flag.first.locator(f'.cite-ruling[data-ruling="{RULING}"]')
    if ruling.count():
        expect(ruling.first).to_have_text("our ruling of 24 Dec 2026")
        assert not INNER.search(ruling.first.get_attribute("title") or "")

    report = page.request.get(f"{base_url}/api/flats/lot/{LOT}").json()
    flags = [f for d in report["designs"] for f in d["flags"] if f["code"] == "GROUND-CLOSE"]
    assert flags
    ids = {r["id"] for f in flags for r in ((f.get("cite") or {}).get("ruling") or [])}
    assert RULING in ids or any(RULING in (f.get("source") or "") for f in flags)
