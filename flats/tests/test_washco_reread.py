"""Washington County cards re-read (lane washco-reread, 2026-12-09).

Two condition cards (306-7, 307-7) had moved under their 2026-11-30 rulings:
not because the code text changed (both section files are as cut on
2026-10-31) but because later encoding quoted some of their lines. Both
rulings had left a standard out as "Type II conditioned (YELLOW at most)",
which has been wrong since 2026-10-15: inside the UGB a review that may add
conditions is GREEN with CLEAR-OBJECTIVE. 306-7.2 E's Required Outdoor Area
reaches R-24 NB through 390-11.6 and is now held there, read per dwelling as
NMU and CCMU read 307-7.2 E (rulings.yaml
2026-12-09-washco-outdoor-area-each-dwelling). The 408-9 card is ruled, the
501-8 card is closed as encoded; the 431 card, left open here with its owed
standards named, was encoded and closed by lane washco-transit-431.
"""

from __future__ import annotations

import pytest

from flats.encode.uncited import survey
from flats.encode.worklist import cards
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.model import READING_CLOSED
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

W = "or/washington/_unincorporated"

#: card -> (outcome, closes the card)
RULED = {
    "306-7.txt#306-7": ("never", True),
    "307-7.txt#307-7": ("never", True),
    "408-9.txt#408-9": ("not_here", True),
    "501-8.txt#501-8": ("duplicate", True),
    # cdc.431.transit-design.txt#431 was ("encode", False) here; encoded and
    # closed by washco-transit-431 (2026-12-09), tested in test_washco_transit_431.py.
}


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_rules()


@pytest.fixture(scope="module")
def deck(corpus) -> dict:
    layer = corpus[W]
    store = ProvenanceStore()
    rows = survey([layer], store)
    return {c.card_key: c for c in cards(layer, store, rows=rows, lots={})}


def q(ref: str) -> str:
    return ProvenanceStore().quote(ref)


def test_r24_nb_owes_250_square_feet_of_outdoor_area_for_each_home(corpus) -> None:
    r = RuleSet(corpus).resolve(W, "R-24 NB", set())
    space = r.values["open_space_min_sqft"]
    assert space.value == 1000  # 250 for each of the pod's four homes
    text = q(space.prov.quote)
    assert "E. Required Outdoor Area" in text
    assert "250 square feet" in text and "more than one dwelling" in text
    assert "Dimensional Requirements of Section 306-7" in q(space.prov.via)
    assert r.get("private_open_space_min_dimension_ft") == 10
    assert "no dimension shall be less than" in q(r.values["private_open_space_min_dimension_ft"].prov.quote)


def test_r24_nb_stays_out_of_green_on_the_411_buffer(corpus) -> None:
    zone = corpus[W].zones["R-24 NB"]
    for field in ("setback_side_ft", "setback_rear_ft"):
        assert zone.values[field].qualified_by == "washington_county_411_buffer"


@pytest.mark.parametrize("key", sorted(RULED))
def test_each_card_is_ruled_against_the_text_it_reads_now(corpus, deck, key) -> None:
    outcome, closes = RULED[key]
    ruling = corpus[W].readings[key]
    assert ruling.outcome == outcome
    assert (outcome in READING_CLOSED) is closes
    card = deck[key]
    assert not card.moved, f"{key}: ruled against {ruling.fingerprint}, now {card.fingerprint}"
    assert card.open is not closes
    assert "washco-reread" in ruling.note


def test_the_outdoor_area_lines_left_the_r24_card(deck) -> None:
    lines = {ln.line for ln in deck["306-7.txt#306-7"].lines}
    assert not lines & {152, 153, 154}


def test_501_8_is_closed_because_the_sight_distance_is_held(corpus) -> None:
    drive = corpus[W].clear_vision.driveway
    assert drive is not None and drive.sight_ft == (250.0, 550.0) and drive.eye_back_ft == 15.0


def test_the_431_card_names_what_it_still_owes(corpus) -> None:
    note = corpus[W].readings["cdc.431.transit-design.txt#431"].note
    for owed in ("L764-L767", "L851-L856", "L1032-L1046"):
        assert owed in note
    text = q(f"{W}/cdc.431.transit-design.txt#L764-L767")
    assert "within 40 feet of a street" in text
    assert "not be less than 10% of the total area" in q(f"{W}/cdc.431.transit-design.txt#L851-L856")
    assert "Type #5 screening and buffering" in q(f"{W}/cdc.431.transit-design.txt#L1032-L1046")


def test_the_outdoor_area_reading_is_registered() -> None:
    import yaml
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    entries = {e["id"]: e for e in yaml.safe_load(path.read_text(encoding="utf-8")) if isinstance(e, dict)}
    entry = entries["2026-12-09-washco-outdoor-area-each-dwelling"]
    assert entry["ruling"].startswith("COORDINATOR CALL")
    assert entry["source"].startswith("coordinator call 2026-12-09")
