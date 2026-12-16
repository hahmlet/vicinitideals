"""Coverage wave 2 lane gresham-pdx-cards, L1 (2026-12-09): Gresham's open
reading cards closed or narrowed, each on the line it cites.

- 7.0431(H) side wall articulation is a menu the pod meets (coordinator call
  2026-12-09-gresham-side-wall-articulation-menu); the card closes.
- 7.0512 and 4.1152 are moot under the townhouse offset RED
  (2026-11-30-gresham-townhouse-offset-red), as 4.1252 was re-ruled.
- The Public Works Standards' trail easement is ruled ignore-unless-traced.
- The LDR-5, LDR-7 and TLDR purpose statements hold nothing unheld.
- Appendix 5's dead-end limit does not reach a middle housing land division
  (GDC 6.0503(E), stored this lane); only the ten-unit Minor Access line
  stays open.
- 5.0715 is map procedure.
"""

from __future__ import annotations

import pytest

from flats.rules.loader import load_rules
from flats.rules.model import READING_OUTCOMES
from flats import rulings

pytestmark = pytest.mark.unit

LAYER = "or/multnomah/gresham"
DOCS = "flats/provenance/docs/or/multnomah/gresham"

CLOSED = {
    "7.0431.txt#7.0431": ("missed", "not_here", "7826d058e60f7fcf"),
    "7.0512.txt#7.0512": ("condition", "never", "91e0d0c5995128f3"),
    "4.1152.txt#4.1152": ("condition", "never", "73453f2b96612fcd"),
    "pws.txt#": ("condition", "never", "6c84e92b5b47bc5d"),
    "4.0110.txt#4.0110": ("condition", "never", "a7e3f3f4601181ff"),
    "4.0111.txt#4.0111": ("condition", "never", "7b07916a79dd6f75"),
    "4.0112.txt#4.0112": ("condition", "never", "1f4fb29dcb0440c0"),
    "5.0715.txt#5.0715": ("chapter", "nothing_here", "87bbb79f3dae3bdd"),
}


@pytest.fixture(scope="module")
def readings():
    return load_rules()[LAYER].readings


@pytest.mark.parametrize("key", sorted(CLOSED))
def test_card_is_closed_on_its_current_fingerprint(readings, key: str) -> None:
    queue, outcome, fp = CLOSED[key]
    got = readings[key]
    assert (got.queue, got.outcome, got.fingerprint) == (queue, outcome, fp)
    assert outcome in READING_OUTCOMES[queue]
    assert "2026-12-09" in got.note


def test_side_wall_articulation_rests_on_a_recorded_call(readings) -> None:
    note = readings["7.0431.txt#7.0431"].note
    assert "2026-12-09-gresham-side-wall-articulation-menu" in note
    ids = {r.id for r in rulings.load()}
    assert "2026-12-09-gresham-side-wall-articulation-menu" in ids
    text = open(f"{DOCS}/7/7.0431.txt", encoding="utf-8").read().splitlines()
    assert "Side Wall Articulation" in text[100]  # L101
    assert "a minimum of one of the following" in text[101]  # L102
    assert "35 feet" in text[102]  # L103
    assert "additional 5 feet" in text[106]  # L107


def test_public_facilities_card_stays_open_on_the_ten_unit_line_only(readings) -> None:
    got = readings["a5.000.public-facilities.txt#"]
    assert (got.queue, got.outcome) == ("condition", "cant_tell")
    assert "#L793" in got.note
    assert "2026-12-07-gresham-trails-ignore-unless-traced" in got.note
    assert "6.0500.middle-housing-land-division.txt#L28-L30,L63" in got.note


def test_middle_housing_division_sets_aside_the_land_division_sections() -> None:
    text = open(
        f"{DOCS}/6.0500.middle-housing-land-division.txt", encoding="utf-8"
    ).read().splitlines()
    assert "6.0502" in text[17] and "APPLICABILITY" in text[17]  # L18
    assert "6.0503" in text[27]  # L28
    assert "6.0010-" in text[62] and "6.0412 do not apply" in text[62]  # L63
    assert "A5.402" not in "\n".join(text)
