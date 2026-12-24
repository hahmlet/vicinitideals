"""Deals list and portfolios show returns as stored (memo round 3, FOLLOWUPS 371).

A deal with no equity in shows "No equity in", never 0.00%, and a small return
is never multiplied by 100 (0.8% once showed as 80%). Looks only.

Each figure is compared with the stored one, not with a fixed limit: a deal
its loan nearly pays for in full really can return 272% (CI, 2026-12-24:
$17,441 of equity in a $1.07M deal).

Run:
    E2E_BASE_URL=https://viciniti.deals uv run pytest tests/e2e/test_deals_list_irr.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.e2e

_MODEL_HREF = re.compile(r"/models/([0-9a-f-]{36})/builder")


def _pct(text: str) -> float | None:
    """The figure in "12.34%"; None for "No equity in" or a dash."""
    text = text.strip()
    return float(text[:-1].replace(",", "")) if text.endswith("%") else None


def _check_rows(page, base_url: str, rows: list[dict]) -> list[float]:
    """Each row's return equals its model's stored one; the figures shown."""
    shown = []
    for row in rows:
        irr = _pct(row["irr"])
        if irr is None:
            assert row["irr"] in ("No equity in", "—"), f"{row['name']}: {row['irr']!r}"
            continue
        shown.append(irr)
        match = _MODEL_HREF.search(row["href"])
        assert match, f"{row['name']} shows a return but names no model"
        api = f"{base_url}/api/models/{match.group(1)}"
        resp = page.request.get(f"{api}/outputs")
        assert resp.status == 200, f"{row['name']}: outputs {resp.status}"
        value = (resp.json() or {}).get("project_irr_levered")
        if value is not None and irr == pytest.approx(float(value), abs=0.0051):
            continue
        # A deal with several properties stores a return for each; the API
        # gives the first one's and the page may show another's.
        properties = page.request.get(f"{api}/project-opportunities").json()
        assert len(properties) > 1, f"{row['name']}: shows {irr}%, stored {value}"
    return shown


# Column position from the header, so a new column does not move the check.
_ROWS_JS = """([header, body, model]) => {
    const th = [...document.querySelectorAll('th')].find(h => h.matches(header)
        || h.textContent.trim() === header);
    const col = [...th.parentElement.children].indexOf(th);
    return [...document.querySelectorAll(body)]
        .filter(tr => tr.children.length > col)
        .map(tr => ({
            name: tr.children[0].innerText.trim(),
            href: tr.querySelector(model)?.getAttribute('href') || '',
            irr: tr.children[col].innerText.trim(),
        }));
}"""


def _open(page, url: str) -> None:
    resp = page.goto(url, wait_until="domcontentloaded")
    assert resp is not None and resp.status < 400
    assert "internal_server_error" not in page.locator("body").inner_text()


def test_deals_list_returns_read_as_stored(logged_in_page, base_url):
    page = logged_in_page
    _open(page, f"{base_url}/deals")
    rows = page.evaluate(
        _ROWS_JS, ['[data-col="irr"]', "#deals-tbody tr", "a.primary-model"]
    )
    average = _pct(
        page.locator(".stat-card", has_text="Avg Levered IRR").locator(".stat-value").inner_text()
    )
    shown = _check_rows(page, base_url, rows)
    if shown:
        assert average == pytest.approx(sum(shown) / len(shown), abs=0.011)
    else:
        assert average is None


def test_portfolio_returns_read_as_stored(logged_in_page, base_url):
    """Each deal's return as stored, and the card's average is their average."""
    page = logged_in_page
    _open(page, f"{base_url}/portfolios")
    cards = page.evaluate(
        """() => [...document.querySelectorAll('a[href^="/portfolios/"]')]
            .filter(a => a.querySelector('.portfolio-card'))
            .map(a => ({href: a.getAttribute('href'), text: a.innerText}))"""
    )
    for card in cards:
        _open(page, f"{base_url}{card['href']}")
        rows = []
        if page.locator('a[href^="/models/"]').count():
            rows = page.evaluate(_ROWS_JS, ["IRR", "tbody tr", 'a[href^="/models/"]'])
        shown = _check_rows(page, base_url, rows)
        match = re.search(r"avg irr\s+(-?[\d.]+)%", card["text"], re.I)
        assert bool(match) == bool(shown), f"{card['text']!r}: deals show {shown}"
        if match:
            assert float(match.group(1)) == pytest.approx(sum(shown) / len(shown), abs=0.056)
