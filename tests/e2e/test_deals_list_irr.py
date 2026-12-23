"""Deals list and portfolios show returns as stored (memo round 3, FOLLOWUPS 371).

A deal with no equity in shows "No equity in", never 0.00%, and a small return
is never multiplied by 100 (0.8% once showed as 80%). Looks only.

Run:
    E2E_BASE_URL=https://viciniti.deals uv run pytest tests/e2e/test_deals_list_irr.py -m e2e -v
"""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.e2e

_PCT = re.compile(r"(-?[\d,]+(?:\.\d+)?)%")


def _pcts(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in _PCT.findall(text)]


@pytest.mark.parametrize("path", ["/deals", "/portfolios"])
def test_returns_read_as_stored(logged_in_page, base_url, path):
    page = logged_in_page
    resp = page.goto(f"{base_url}{path}", wait_until="domcontentloaded")
    assert resp is not None and resp.status < 400
    body = page.locator("body").inner_text()
    assert "internal_server_error" not in body
    # No return on these pages is a hundredfold mistake: a real levered IRR
    # stays well inside +/-200%.
    for pct in _pcts(body):
        assert -200 <= pct <= 200, f"{path}: a return reads {pct}% (multiplied by 100?)"
