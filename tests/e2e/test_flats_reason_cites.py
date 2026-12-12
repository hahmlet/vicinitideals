"""Each reason on a lot page shows what it rests on (Steph 2026-12-05:
"traceability to its reasoning"): under every miss and every open question
a "Rests on:" line with the code passages (linked into the code library),
the ruling ids and the measurement note; and the JSON lot report carries the
same ``cite`` on each bind and flag. The row stores only each cite's key; the
text is re-read from today's config, and the key says whether it is the run's.

Read-only. Skips where no run is loaded, or the loaded run was written before
reasons carried citations (the first re-screen after this ships fills them).

Run (after deploy):
    $env:E2E_BASE_URL="https://viciniti.deals"
    uv run pytest tests/e2e/test_flats_reason_cites.py -m e2e -v
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_a_red_lots_reasons_each_show_what_they_rest_on(logged_in_page: Page, base_url: str) -> None:
    page = logged_in_page
    page.goto(f"{base_url}/flats/lots?colour=red")
    if page.get_by_text("No completed run has been loaded").count():
        pytest.skip("no run loaded on this instance")
    if page.get_by_text("No lots match.").count():
        pytest.skip("no red lots on the run shown")

    first = page.locator("#lot-table tbody tr").first.locator("td a").first
    href = first.get_attribute("href")
    assert href
    first.click()

    reasons = page.locator("li.rule-bind, li.rule-flag")
    if not reasons.count():
        pytest.skip("the first red lot shows no misses or questions (an unscreened lot)")
    if not page.locator(".reason-cite").count():
        pytest.skip("the loaded run was written before reasons carried citations")

    # Every reason shown carries its "Rests on:" line.
    for i in range(reasons.count()):
        expect(reasons.nth(i).locator(".reason-cite")).to_contain_text("Rests on:")
    # A code passage links into the code library at its line.
    link = page.locator(".reason-cite a.cite-code").first
    if link.count():
        assert link.get_attribute("href").startswith("/flats/code/")

    county_tlid = href.split("/flats/lots/", 1)[1].split("?", 1)[0]
    report = page.request.get(f"{base_url}/api/flats/lot/{county_tlid}").json()
    shown = [r for d in report["designs"] for r in (*d["binds"], *d["flags"])]
    assert shown and all(r.get("cite") for r in shown)
    for r in shown:
        c = r["cite"]
        assert c["code"] or c["ruling"] or c["measure"]
        assert c.get("key") and isinstance(c.get("same_as_run"), bool)
