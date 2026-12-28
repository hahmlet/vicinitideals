"""Portland's rules at eight homes on one lot (FOLLOWUPS 561, piece 1)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from flats.score import second_building as sb

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
CFG = sb.load()


def _cited() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            if "cite" in node:
                out.append((node["cite"], node.get("quote", "")))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(CFG)
    return out


@pytest.mark.parametrize(("cite", "quote"), _cited())
def test_every_cite_stands_on_its_lines(cite: str, quote: str) -> None:
    path, spans = cite.split("#")
    lines = (DOCS / path).read_text(encoding="utf-8").splitlines()
    held = []
    for span in spans.split(","):
        a, b = (re.fullmatch(r"L(\d+)(?:-L(\d+))?", span) or pytest.fail(span)).groups()
        assert int(b or a) <= len(lines)
        held += lines[int(a) - 1 : int(b or a)]
    squeeze = lambda t: " ".join(t.split())  # noqa: E731
    assert quote, f"{cite} has no quote"
    assert squeeze(quote) in squeeze(" ".join(held)), cite


def test_every_number_is_cited() -> None:
    for key, row in {**CFG["numbers"], **CFG["fire_truck_drive"]}.items():
        assert row.get("cites"), key
        assert row.get("says"), key


PDX = "or/multnomah/portland"


@pytest.mark.parametrize(
    ("place", "zone", "letters", "districts", "want"),
    [
        (PDX, "RM1", [], [], None),
        (PDX, "RM1", ["h"], ["JC"], None),
        (PDX, "CM2", ["d"], [], "design_review"),
        (PDX, "RX", [], [], "design_review"),
        (PDX, "CX", [], [], "design_review"),
        (PDX, "RM2", ["h", "x"], [], "noise_overlay"),
        (PDX, "CM2", ["m"], [], "main_street"),
        (PDX, "RM2", ["c"], [], "overlay_unread"),
        (PDX, "RM2", [], ["LB"], "plan_district_unread"),
        (PDX, "RM2", None, [], "map_unread"),
        (PDX, "RM2", [], None, "map_unread"),
        (PDX, "R5", [], [], "zone_not_covered"),
        (PDX, None, [], [], "zone_not_covered"),
        ("or/multnomah/gresham", "RM1", [], [], "zone_not_covered"),
    ],
)
def test_which_lots_may_be_tried(place, zone, letters, districts, want) -> None:
    assert sb.blocked(place, zone, letters, districts) == want
    if want:
        assert sb.reason_words(want)


def test_numbers_by_zone_and_size() -> None:
    small, big = sb.numbers("RM3", 20_000), sb.numbers("RM3", 20_001)
    assert (small.outdoor_sqft, big.outdoor_sqft) == (8 * 36, 8 * 48)
    assert (small.common_sqft, big.common_sqft) == (0, pytest.approx(2000.1))
    assert sb.numbers("RM1", 9_000).outdoor_sqft == 8 * 48
    # Shared area is asked in the RM zones only; the 30 percent paving limit too.
    cm = sb.numbers("CM2", 30_000)
    assert (cm.common_sqft, cm.parking_paved_max_pct) == (0, None)
    assert (cm.walk_ft, small.walk_ft) == (6, 4)
    assert (cm.separation_at_street_ft, small.separation_at_street_ft) == (20, None)
    assert small.max_stalls == cm.max_stalls == 10
    with pytest.raises(KeyError):
        sb.numbers("R5", 9_000)
