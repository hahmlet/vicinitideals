"""FOLLOWUPS 105 item 6 (2026-11-28): the non-binding cross-reference rows,
Washington / Multnomah side.

Rows that stand beside no encoded value, worked most-mentioned first and
ruled from held text only (nothing fetched). Two kinds:

* the target is held in another layer -- Multnomah's Portland-code pockets
  cite Portland chapters (33.920 use categories, 33.930 measurements,
  33.445 historic resources) that are stored under or/multnomah/portland;
* the citing sentence itself says what the target is: a use-list entry for
  another use, a procedure (Beaverton Chapter 50, Tigard 18.710), a figure
  caption whose rule is printed in words beside it, or an ordinance history
  note (Cornelius "Code 2000 § 11.xx.xx").

None of them puts a distance, width or area on the pod's lot, so no lot
moves; these tests pin the shapes and the held text each ruling rests on.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.rules.loader import load_rules

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"

RULED = (
    ("or/multnomah/_unincorporated", "33.705.020", "procedure"),
    ("or/multnomah/_unincorporated", "33.920", "read"),
    ("or/multnomah/_unincorporated", "33.930", "read"),
    ("or/multnomah/_unincorporated", "33.270", "other_path"),
    # 39.9300 (procedure) left 2026-12-03: held since mult-ch39-xref, ruling retired.
    ("or/multnomah/portland", "33.705.020", "procedure"),
    ("or/multnomah/portland", "32", "other_building"),
    ("or/multnomah/portland", "17.102.270", "later"),
    ("or/washington/_unincorporated", "430-105", "other_building"),
    ("or/washington/_unincorporated", "440", "other_path"),
    ("or/washington/_unincorporated", "0.00", "misread"),
    ("or/washington/beaverton", "50.90", "procedure"),
    ("or/washington/beaverton", "40.47", "procedure"),
    ("or/washington/tigard", "18.710.060", "procedure"),
    ("or/washington/tigard", "18.40.6", "misread"),
    ("or/washington/cornelius", "11.10.01", "misread"),
    ("or/washington/cornelius", "11.40.24", "misread"),
    ("or/washington/cornelius", "3.09.045", "other_path"),
    ("or/washington/hillsboro", "12.27.225", "misread"),
    ("or/washington/sherwood", "16.84", "other_path"),
    ("or/washington/king-city", "16.176", "other_building"),
)


@pytest.fixture(scope="module")
def layers():
    return load_rules(strict=True)


def _lines(path: str) -> list[str]:
    return (DOCS / path).read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(("layer", "ref", "outcome"), RULED)
def test_each_reference_is_ruled_with_its_shape(layers, layer: str, ref: str, outcome: str) -> None:
    assert layers[layer].crossrefs[ref].outcome == outcome


def test_multnomah_cites_portland_chapters_portland_holds() -> None:
    mult = _lines("or/multnomah/_unincorporated/33.110.txt")
    assert "The use categories are described in Chapter 33.920." in mult[272]
    assert "Chapter 33.930, Measurements" in mult[572]
    uses = _lines("or/multnomah/portland/33.920.txt")
    assert uses[143].strip() == "33.920.110 Household Living"
    widths = _lines("or/multnomah/portland/33.930.txt")
    assert widths[349].strip() == "33.930.100 Measuring Lot Widths"


def test_neighborhood_contact_starts_at_ten_thousand_square_feet() -> None:
    text = _lines("or/multnomah/_unincorporated/33.110.txt")
    assert "add at least" in text[96]
    assert "10,000 square feet" in text[97]


def test_tigard_height_base_points_are_stated_in_words() -> None:
    text = _lines("or/washington/tigard/18.40/18.40.040.txt")
    assert "Base point 1" in text[30] and "5-foot horizontal distance" in text[30]
    assert "Base point 2" in text[35] and "10 feet higher than the lowest grade" in text[35]


def test_beaverton_chapter_50_rows_are_the_application_tail() -> None:
    text = _lines("or/washington/beaverton/40.21/40.21.15.txt")
    assert text[56] == "Refer to Section 50.60."
    assert text[58] == "Refer to Section 50.90."
    assert text[60] == "Refer to Section 50.93."
