"""What each place lets a low retaining wall do in a yard (FOLLOWUPS 528)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from flats.rules import yard_walls as yw

pytestmark = pytest.mark.unit

PLACES = Path(yw.PATH).parent / "jurisdictions" / "or"


def test_every_place_the_screen_reads_is_in_the_table() -> None:
    read = {f"or/{p.parent.name}/{p.stem}" for p in PLACES.glob("*/*.yaml")}
    assert read == set(yw.load())


@pytest.mark.parametrize("place", sorted(p for p, w in yw.load().items() if w.read))
def test_the_words_a_place_is_read_from_are_in_its_stored_code(place: str) -> None:
    def flat(text: str) -> str:
        return re.sub(r"\s+", " ", text)

    wall = yw.load()[place]
    paths = {c.partition("#")[0]: c for c in wall.cite}
    cited = ""
    for path, cite in paths.items():
        assert "#L" in cite, cite
        cited += flat((yw.DOCS / path).read_text(encoding="utf-8")) + " "
    for quote in wall.quote:
        assert flat(quote) in cited, (place, quote)


def test_a_place_not_read_and_a_place_not_listed_answer_unread() -> None:
    assert not yw.rule_for("or/multnomah/gresham").read and yw.rule_for("or/multnomah/gresham").why
    assert not yw.rule_for("or/clackamas/nowhere").read and not yw.rule_for(None).read


def test_a_wall_is_measured_as_the_place_measures_it() -> None:
    portland, beaverton = yw.rule_for("or/multnomah/portland"), yw.rule_for("or/washington/beaverton")
    tigard, canby = yw.rule_for("or/washington/tigard"), yw.rule_for("or/clackamas/canby")
    # Portland counts from the bottom of the footing, 12 in down.
    assert portland.allows(yw.STREET, 36, 12) and not portland.allows(yw.STREET, 37, 12)
    assert beaverton.allows(yw.STREET, 36, 12) and not beaverton.allows(yw.STREET, 37, 12)
    # Tigard measures from the higher side: a wall below grade is no height.
    assert tigard.allows(yw.STREET, 60, 12)
    # A place that lets no wall into a yard lets a low one in no more than a high one.
    assert not canby.allows(yw.OTHER, 1, 12)
    assert yw.rule_for("or/clackamas/milwaukie").allows(yw.STREET, 90, 12)


def test_troutdale_keeps_the_tighter_of_its_two_limits() -> None:
    """TDC 5.050: 4 and 7 ft on a residential lot, 3 1/2 and 6 on a commercial one."""
    troutdale = yw.rule_for("or/multnomah/troutdale")
    assert troutdale.read
    assert troutdale.allows(yw.STREET, 42, 12) and not troutdale.allows(yw.STREET, 43, 12)
    assert troutdale.allows(yw.OTHER, 72, 12) and not troutdale.allows(yw.OTHER, 73, 12)
