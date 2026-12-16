"""Coverage wave 2 lane gresham-pdx-cards, L3 (2026-12-09): Portland cards.

- 33.536.220 Hollywood heights: Map 536-2's lowest printed limit is 45 ft,
  above the pod, so the card closes.
- 33.521.300: re-fingerprinted after L99 (now held) left its unread lines.
- "33.13.230" in 33.595.250.E is a printed typo for 33.130.230: misread.
"""

from __future__ import annotations

import pytest

from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

LAYER = "or/multnomah/portland"
DOCS = "flats/provenance/docs/or/multnomah/portland"


@pytest.fixture(scope="module")
def layer():
    return load_rules()[LAYER]


def _lines(rel: str) -> list[str]:
    return open(f"{DOCS}/{rel}", encoding="utf-8").read().splitlines()


def test_hollywood_height_card_closes_on_the_map_read(layer) -> None:
    got = layer.readings["33.536.220.txt#33.536.220"]
    assert (got.queue, got.outcome, got.fingerprint) == (
        "missed",
        "not_here",
        "763499f80e4776e0",
    )
    assert "45 ft" in got.note and "Map 536-2" in got.note
    assert "Map 536-2" in _lines("33.536/33.536.220.txt")[1]  # L2


def test_122nd_avenue_duplicate_is_on_the_current_card(layer) -> None:
    got = layer.readings["33.521.300.txt#33.521.300"]
    assert (got.queue, got.outcome, got.fingerprint) == (
        "missed",
        "duplicate",
        "656558211de3d2af",
    )
    assert "pdx_ec_122nd_avenue" in got.note
    assert "maximum setback from a street lot line is 20 feet" in _lines(
        "33.521/33.521.300.txt"
    )[98]  # L99


def test_typo_reference_is_ruled_misread(layer) -> None:
    assert layer.crossrefs["33.13.230"].outcome == "misread"
    text = _lines("33.595/33.595.250.txt")
    assert "33.130.230.B.2.a(1)" in text[15]  # L16
    assert "33.13.230.B.2.a(1)" in text[16]  # L17
