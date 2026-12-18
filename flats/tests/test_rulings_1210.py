"""Steph's rulings of 2026-12-10 (question tool; FOLLOWUPS 245), lane rulings-1210.

1. Neighbours' driveways: where a code asks a gap between the pod's new
   driveway and a neighbour's, the lot keeps its colour and carries
   NEIGHBOUR-DRIVEWAY-GAP (flats/config/neighbour_driveways.yaml).
2. Gresham through lots owe the half-frontage rule on the main street only
   (relabelled; the behaviour is front-max-l8's, tested in
   test_building_frontage.py).
3. Beaverton's EDM 210.21.N.4 curb is owed; a curb-only miss stays YELLOW
   (cards-live-wash's behaviour, tested in test_cards_live_wash.py).
4. Washington County TO zones: the 10% parking landscaping is designed in
   (tested in test_washco_transit_431.py).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from flats import rulings as register
from flats.provenance.store import ProvenanceStore
from flats.geom.driveway_spacing import CLEAR
from flats.geom.edges import Tier as GeometryTier
from flats.rules import neighbour_driveways as nd
from flats.score.flags import Colour
from flats.score.screen import NEIGHBOUR_DRIVEWAY_GAP, neighbour_driveway_gap
from flats.tests.test_round2_rulings import facts, rules, run

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]

#: Every place whose held code asks a gap to a neighbour's driveway on a
#: local street (lane rulings-1210's reading), with the printed figure.
LISTED = {
    "or/multnomah/portland": "5 feet",
    "or/clackamas/_unincorporated": "25**",
    "or/clackamas/canby": "10 feet",
    "or/clackamas/estacada": "10 ft",
    # TSP Table 10's local private-drive figure, read for 17-3.3.030 F's
    # spacing between approaches too (lane street-class-figs, 2026-12-13).
    "or/clackamas/molalla": "50",
    "or/clackamas/sandy": "20 feet",
    "or/clackamas/west-linn": "50",
    "or/clackamas/wilsonville": "100 ft. min",
    "or/multnomah/fairview": "50 feet",
    "or/washington/hillsboro": "2 feet",
}

#: Read and not listed: busy-street-only, same-property, exempt, nothing held.
NOT_LISTED = (
    "or/clackamas/oregon-city",
    "or/clackamas/tualatin",
    "or/clackamas/milwaukie",
    "or/clackamas/gladstone",
    "or/clackamas/happy-valley",
    "or/multnomah/gresham",
    "or/washington/_unincorporated",
    "or/washington/sherwood",
    "or/washington/beaverton",
    "or/washington/tigard",
    "or/washington/cornelius",
    "or/washington/durham",
    "or/washington/king-city",
)


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def entry(entry_id: str):
    got = [e for e in register.load() if e.id == entry_id]
    assert len(got) == 1, entry_id
    return got[0]


def place(jurisdiction: str, zone: str = "R5", **over):
    return dataclasses.replace(rules(**over), jurisdiction=jurisdiction, zone=zone)


# --- 1. neighbours' driveways ----------------------------------------------------


def test_the_listed_places_are_the_ones_read() -> None:
    got = nd.load()
    assert {j: g.figure for j, g in got.items()} == LISTED
    for j in NOT_LISTED:
        assert j not in got


@pytest.mark.parametrize("jurisdiction", sorted(LISTED))
def test_every_quote_prints_its_figure(jurisdiction) -> None:
    gap = nd.load()[jurisdiction]
    store = ProvenanceStore()
    text = store.quote(gap.quote)
    assert text.strip(), gap.quote
    number = gap.figure.split()[0].rstrip("*")
    assert number in text, (jurisdiction, number)
    if gap.quote_also:
        assert store.quote(gap.quote_also).strip()
    assert gap.figure_ft == float(number)


def test_portland_quotes_the_five_feet_of_straight_curb() -> None:
    text = ProvenanceStore().quote(nd.load()["or/multnomah/portland"].quote)
    assert "5 feet of straight curb must separate approaches" in text
    assert "property ownership" in text


def test_wilsonville_reaches_the_town_center_only() -> None:
    assert nd.gap_for("or/clackamas/wilsonville", "TC") is not None
    assert nd.gap_for("or/clackamas/wilsonville", "R") is None
    assert nd.gap_for("or/multnomah/portland", "R5") is not None
    assert nd.gap_for("or/clackamas/oregon-city", "R-6") is None
    assert nd.gap_for(None, None) is None


@pytest.mark.parametrize("jurisdiction", ["or/multnomah/portland", "or/washington/hillsboro"])
def test_the_gap_flags_and_keeps_the_colour(jurisdiction, monkeypatch) -> None:
    lot = facts(driveway_spacing=CLEAR, street_lines_ft=(60.0,), street_line_min_ft=60.0, street_line_max_ft=60.0)
    got = run(lot, place(jurisdiction))
    assert neighbour_driveway_gap(place(jurisdiction)) is not None
    assert got.colour is Colour.green
    assert "NEIGHBOUR-DRIVEWAY-GAP" in codes(got)
    assert NEIGHBOUR_DRIVEWAY_GAP not in got.reasons
    # The same lot with the place unlisted: the same colour and reasons,
    # one flag fewer.
    monkeypatch.setattr("flats.score.screen.gap_for", lambda j, z: None)
    plain = run(lot, place(jurisdiction))
    assert plain.colour is got.colour
    assert plain.reasons == got.reasons
    assert codes(got) - codes(plain) == {"NEIGHBOUR-DRIVEWAY-GAP"}
    flag = next(f for f in got.flags if f.code == "NEIGHBOUR-DRIVEWAY-GAP")
    assert "trn-10.40.txt#L208" in flag.source or "dcs.230.6" in flag.source


def test_an_unlisted_place_carries_no_gap_flag() -> None:
    got = run(facts(street_lines_ft=(60.0,), street_line_min_ft=60.0), place("or/clackamas/oregon-city"))
    assert "NEIGHBOUR-DRIVEWAY-GAP" not in codes(got)


def test_a_lot_with_no_measured_street_carries_no_gap_flag() -> None:
    got = run(facts(geometry=GeometryTier.landlocked), place("or/multnomah/portland"))
    assert "NEIGHBOUR-DRIVEWAY-GAP" not in codes(got)
    got = run(facts(driveway_spacing=CLEAR), place("or/multnomah/portland"))
    assert "NEIGHBOUR-DRIVEWAY-GAP" not in codes(got)


def test_the_flag_is_registered_below_the_line_and_said_in_words() -> None:
    from flats.score import flags as flag_plan

    known = flag_plan.registry()
    assert known["NEIGHBOUR-DRIVEWAY-GAP"].severity == known["FRONT-YARD-AVERAGING"].severity
    text = (ROOT / "app" / "api" / "routers" / "ui_flats.py").read_text(encoding="utf-8")
    assert f'"{NEIGHBOUR_DRIVEWAY_GAP}":' in text


# --- the register ----------------------------------------------------------------


@pytest.mark.parametrize(
    "entry_id",
    [
        "2026-12-10-neighbour-driveway-gap-flag",
        "2026-12-10-gresham-through-frontage-main-street",
        "2026-12-10-beaverton-parking-curb-owed",
        "2026-12-10-washco-to-parking-landscaping-designed-in",
    ],
)
def test_each_ruling_is_steph_s_and_names_where_it_is_built(entry_id) -> None:
    e = entry(entry_id)
    assert e.kind == "ruling"
    assert e.source == "Steph 2026-12-10 (question tool; FOLLOWUPS 245)"
    assert e.encoded_in
    for path in e.encoded_in:
        assert (ROOT / path).exists(), path


def test_the_gresham_entry_keeps_its_coordinator_call_history() -> None:
    assert "COORDINATOR CALL" in entry("2026-12-10-gresham-through-frontage-main-street").ruling
