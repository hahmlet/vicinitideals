"""Deals list and portfolios show returns as stored (memo round 3, FOLLOWUPS 371).

A deal with no equity in shows "No equity in", never 0.00%, and a small return
is never multiplied by 100 (0.8% once showed as 80%). Looks only.

Each figure is compared with the stored one, not with a fixed limit: a deal
its loan nearly pays for in full really can return 272% (CI, 2026-12-24:
$17,441 of equity in a $1.07M deal).

A deal with several properties shows the whole deal's return on the deals
list: the "Combined Levered IRR" its Underwriting tab shows, not one
property's (FOLLOWUPS 400).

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


def _combined_irr(page, base_url: str, model_id: str) -> float | None:
    """The "Combined Levered IRR" on the model's Underwriting tab."""
    _open(page, f"{base_url}/models/{model_id}/builder?view=underwriting")
    kpi = page.locator(".uw-kpi", has_text="Combined Levered IRR").locator(".uw-kpi-value")
    return _pct(kpi.inner_text())


def _check_rows(
    page, base_url: str, rows: list[dict], *, deal_level: bool = False
) -> list[float]:
    """Each row's return equals its model's stored one; the figures shown.

    ``deal_level``: a deal with several properties must show the whole
    deal's return, as its Underwriting tab does (the deals list). Without it
    (portfolio pages) any one property's stored return is accepted there.
    """
    shown = []
    combined_rows = []
    for row in rows:
        irr = _pct(row["irr"])
        if irr is None:
            assert row["irr"] in ("No equity in", "—"), f"{row['name']}: {row['irr']!r}"
            continue
        shown.append(irr)
        match = _MODEL_HREF.search(row["href"])
        assert match, f"{row['name']} shows a return but names no model"
        api = f"{base_url}/api/models/{match.group(1)}"
        # A deal with several properties stores a return for each; the
        # outputs API gives the first one's.
        several = len(page.request.get(f"{api}/project-opportunities").json()) > 1
        if several and deal_level:
            combined_rows.append((row["name"], match.group(1), irr))
            continue
        resp = page.request.get(f"{api}/outputs")
        assert resp.status == 200, f"{row['name']}: outputs {resp.status}"
        value = (resp.json() or {}).get("project_irr_levered")
        if value is not None and irr == pytest.approx(float(value), abs=0.0051):
            continue
        assert several, f"{row['name']}: shows {irr}%, stored {value}"
    # Checked last: it leaves the page the rows were read from.
    for name, model_id, irr in combined_rows:
        combined = _combined_irr(page, base_url, model_id)
        assert combined is not None and irr == pytest.approx(combined, abs=0.0051), (
            f"{name}: the deals list shows {irr}%, the deal's Underwriting tab {combined}%"
        )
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
    shown = _check_rows(page, base_url, rows, deal_level=True)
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
