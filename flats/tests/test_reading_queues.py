"""The two ledgers no reading queue read, now on cards (coverage wave 2, lane L6).

- prose standards (FOLLOWUPS 222-27): the lines the uncited ledger refuses as
  sentences are cards of their own in the reading worklist, one per section,
  keyed ``<document>#<section>~prose``;
- local definitions (FOLLOWUPS 222-28): each word a section defines again,
  differently from the main glossary, is a ``local`` word card;
- Canby 16.10.020's two lettered terms (232-32b) and the two still-silent
  words (232-32c) are read.

None of this moves a colour: cards are reading work, and nothing the screen
scores reads them.
"""

from __future__ import annotations

from functools import lru_cache

from flats.encode import glossary, words, worklist
from flats.encode.uncited import uncited
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import _parse_readings, load_rules
from flats.rules.model import WORD_ALL, WORD_CLOSED, WORD_OUTCOMES, WORD_WORK

WEST_LINN = "or/clackamas/west-linn"


@lru_cache(maxsize=None)
def _layers():
    return load_rules()


@lru_cache(maxsize=None)
def _west_linn_rows():
    layer = _layers()[WEST_LINN]
    store = ProvenanceStore()
    return (
        tuple(uncited(layer, store)),
        tuple(uncited(layer, store, prose_only=True)),
        tuple(uncited(layer, store, both=True)),
    )


# --- prose cards --------------------------------------------------------------


def test_one_pass_returns_both_ledgers_and_marks_the_prose_half() -> None:
    plain, prose, both = _west_linn_rows()
    assert prose, "West Linn holds prose standards"
    key = lambda r: (r.path, r.line, r.text)  # noqa: E731
    assert {key(r) for r in both if not r.prose} == {key(r) for r in plain}
    assert {key(r) for r in both if r.prose} == {key(r) for r in prose}
    assert all(r.prose and not r.field for r in prose)
    assert not any(r.prose for r in plain)


def test_prose_lines_are_cards_of_their_own_and_leave_the_others_alone() -> None:
    """A section's prose card neither changes nor collides with its other card:
    a decision already made on the measured lines keeps its fingerprint."""
    plain, _, both = _west_linn_rows()
    layer = _layers()[WEST_LINN]
    store = ProvenanceStore()
    before = {c.card_key: c.fingerprint for c in worklist.cards(layer, store, rows=list(plain), lots={})}
    after = worklist.cards(layer, store, rows=list(both), lots={})
    old = {c.card_key: c.fingerprint for c in after if not c.prose}
    assert old == before
    prose = [c for c in after if c.prose]
    assert prose
    for card in prose:
        assert card.card_key.endswith(worklist.PROSE)
        assert card.card_key == worklist.card_key(card.path, card.ruling_section)
        assert card.kind in {"nofield", "chapter"}
        assert not card.fields
        # The inbox stores the section in 60 characters.
        assert len(card.ruling_section) <= 60
    assert len({c.card_key for c in after}) == len(after)


def test_a_prose_card_ruling_is_a_key_the_loader_takes() -> None:
    problems: list[str] = []
    got = _parse_readings(
        {
            "38.030.txt#38.030~prose": {
                "queue": "nofield",
                "outcome": "other_building",
                "note": "x" * 80,
            }
        },
        where="test",
        problems=problems,
    )
    assert not problems
    assert "38.030.txt#38.030~prose" in got


def test_a_prose_card_takes_its_own_ruling_not_the_section_s() -> None:
    _, _, both = _west_linn_rows()
    layer = _layers()[WEST_LINN]
    store = ProvenanceStore()
    made = worklist.cards(layer, store, rows=list(both), lots={})
    card = next(c for c in made if c.prose)
    plain_key = worklist.card_key(card.path, card.section)
    from flats.rules.model import Reading

    # The prose cards have been read (card-readings, 2026-12-10), so the card may
    # carry a ruling of its own; what must hold is that a ruling on the section's
    # plain card neither replaces nor supplies it.
    before = card.ruling
    ruling = Reading(queue="nofield", outcome="design", note="y" * 80)
    again = worklist.cards(layer, store, rows=list(both), lots={}, overrides={plain_key: ruling})
    same = next(c for c in again if c.card_key == card.card_key)
    assert same.ruling == before
    assert same.ruling != ruling


# --- local definitions ----------------------------------------------------------


def test_local_standing_has_its_own_answers() -> None:
    assert "local" in words.STANDINGS
    assert set(WORD_OUTCOMES["local"]) <= set(WORD_ALL)
    assert set(WORD_WORK) == set(WORD_ALL) - WORD_CLOSED


def test_a_local_key_fits_the_inbox_and_survives_the_loader() -> None:
    long_doc = "or/oar.660-046.exhibit-b-large-cities-model-code.2020-12-09.txt"
    for term, doc in (("Driveway", "or/clackamas/milwaukie/19.310.txt"), ("Zoned for residential use", long_doc)):
        key = words.local_key(term, doc, 1234)
        assert len(key) <= words.KEY_MAX
        assert key == key.strip().lower()
        assert " @ " in key


def test_every_differing_local_definition_is_a_card() -> None:
    rows = words._locals()
    assert rows, "the corpus holds local definitions that differ from the glossary"
    layers = _layers()
    for layer_id, found in rows.items():
        if layer_id not in layers:
            continue
        made = words.local_cards(layers[layer_id])
        assert len(made) == len(found)
        for card in made:
            assert card.standing == "local"
            assert len(card.says) == 2
            assert " @ " in card.key


# --- Canby 16.10.020 and the two silent words ------------------------------------


def test_canby_parking_definitions_are_two_entries() -> None:
    got = [
        (e.term, e.line)
        for ch in glossary.chapters("or/clackamas/canby")
        if ch.doc.endswith("cmc.16.10.020.txt")
        for e in ch.entries
    ]
    assert got == [("Floor Area", 3), ("Employees", 5)]


def _card(layer_id: str, term: str) -> words.Card:
    return next(c for c in words.cards(_layers()[layer_id]) if c.term == term)


def test_washington_county_yard_setback_defines_setback() -> None:
    card = _card("or/washington/_unincorporated", "setback")
    assert card.standing == "defined"
    assert card.says[0].term == "Yard (Setback)"


def test_tualatin_yard_setbacks_define_the_yards() -> None:
    for yard, entry in (
        ("front yard", "Front Yard Setback"),
        ("rear yard", "Rear Yard Setback"),
        ("side yard", "Side Yard Setback"),
    ):
        card = _card("or/clackamas/tualatin", yard)
        assert card.standing == "defined", yard
        assert card.says[0].term == entry


def test_a_qualifier_in_parentheses_is_still_not_a_second_name() -> None:
    assert words._alternatives("Ridge line ", ["building"]) == []
    assert words._alternatives("Open space ", ["common/private"]) == []
    assert words._yard_setback("Setback") == []
    assert words._yard_setback("Front Yard Setback") == ["front yard"]
