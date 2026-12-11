"""Washington County transit-oriented zones, CDC 431 (lane washco-transit-431, 2026-12-09).

The 431 card had been left "YELLOW at most" on the Type II premise, wrong since
2026-10-15 (rulings.yaml 2026-10-15-clear-objective-green-flag). TO:R24-40,
TO:R40-80 and TO:BUS now carry the 411 buffer (431-2 and 375-10 note (H) send
an interior yard there) read per 411-5 column through five new neighbour
facts, the 431-5.2 B(2) street-facing entrance, the 431-6.2 parking-lot
standards, the 431-8.2 E height step-down beside R-5/R-6 and the 431-9.2
landscaping exemption. The 40 ft street-corner setback of 431-6.1 B(3), which
nothing measures, holds every TO lot out of GREEN. The 10% landscaped share of
431-6.2 B(4)(b) held them too until Steph ruled it designed into the plan
(2026-12-10, rulings.yaml 2026-12-10-washco-to-parking-landscaping-designed-in).
"""

from __future__ import annotations

import pytest

from flats.encode.uncited import survey
from flats.encode.worklist import cards
from flats.geom.neighbour import Line, observed_neighbours
from flats.provenance.store import ProvenanceStore
from flats.rules.conditions import CONDITIONS, NEIGHBOUR_ZONE_CONDITIONS
from flats.rules.loader import load_rules
from flats.rules.model import READING_CLOSED
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

W = "or/washington/_unincorporated"
J = "washington_unincorporated"
A = "washington_411_beside_"
R56, RES, C4, C5, C6 = (A + "r5_r6", A + "residential", A + "column_4", A + "column_5", A + "column_6")
FACTS = (R56, RES, C4, C5, C6)
HOLDS = ("washington_to_parking_street_corner_unmeasured",)
#: Steph 2026-12-10: designed in, no longer a hold (rulings-1210).
DESIGNED_IN = "washington_to_parking_landscape_unmeasured"
TO = ("TO:R24-40", "TO:R40-80", "TO:BUS")

#: (held neighbour facts) -> side/rear buffer, per zone (411-5 developed row, 411-6 widths)
BUFFER = {
    "TO:R24-40": {(): 25.0, (R56, RES): 25.0, (RES,): 15.0, (C4,): 0.0, (C5,): 0.0, (C6,): 5.0,
                  (C5, C6): 5.0},
    "TO:BUS": {(): 25.0, (R56, RES): 25.0, (RES,): 15.0, (C4,): 0.0, (C5,): 0.0, (C6,): 5.0,
               (C5, C6): 5.0},
    "TO:R40-80": {(): 40.0, (R56, RES): 40.0, (RES,): 40.0, (C4,): 25.0, (C5,): 15.0, (C6,): 5.0,
                  (C5, C6): 15.0, (C4, C5): 25.0},
}


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_rules()


def q(ref: str) -> str:
    return ProvenanceStore().quote(ref)


def test_the_column_facts_are_neighbour_facts() -> None:
    for f in FACTS:
        assert f in CONDITIONS and f in NEIGHBOUR_ZONE_CONDITIONS
    for f in HOLDS:
        assert f in CONDITIONS and f not in NEIGHBOUR_ZONE_CONDITIONS
    assert DESIGNED_IN not in CONDITIONS


@pytest.mark.parametrize("zone", TO)
def test_the_411_buffer_follows_the_neighbour_column(corpus, zone) -> None:
    rs = RuleSet(corpus)
    for held, want in BUFFER[zone].items():
        r = rs.resolve(W, zone, set(held))
        assert r.missing_required == ()
        assert r.values["setback_side_ft"].value == want, held
        assert r.values["setback_rear_ft"].value == want, held


@pytest.mark.parametrize("zone", TO)
def test_every_to_lot_is_held_on_the_unmeasured_corner_standard_only(corpus, zone) -> None:
    r = RuleSet(corpus).resolve(W, zone, set())
    for f in HOLDS:
        assert f in r.unencoded
    assert DESIGNED_IN not in r.unencoded
    assert r.values["entrance_faces_street"].value == "required"
    assert "entrance_angle_max_deg" in r.exempted
    assert "min_landscaped_pct" in r.exempted
    assert r.values["parking_required_yard_prohibited"].value is True
    assert r.values["parking_street_setback_ft"].value == 5.0
    assert r.values["parking_lot_line_buffer_ft"].value == 5.0


def test_to_r24_40_steps_down_to_35_feet_beside_r5_r6(corpus) -> None:
    rs = RuleSet(corpus)
    assert rs.resolve(W, "TO:R24-40", {R56, RES}).values["max_height_ft"].value == 35.0
    assert rs.resolve(W, "TO:R24-40", set()).values["max_height_ft"].value == 60.0


def test_to_bus_has_no_front_yard(corpus) -> None:
    assert "setback_front_ft" in RuleSet(corpus).resolve(W, "TO:BUS", set()).exempted


def test_the_quotes_print_the_figures() -> None:
    u = f"{W}/411"
    assert "25" in q(f"{u}/411-6.txt#L40-L44")
    assert "40" in q(f"{u}/411-6.txt#L49-L54")
    assert "within 40 feet of a street" in q(f"{W}/cdc.431.transit-design.txt#L764-L767")
    assert "not be less than 10% of the total area" in q(f"{W}/cdc.431.transit-design.txt#L851-L856")
    assert "No minimum landscaping standard" in q(f"{W}/cdc.431.transit-design.txt#L1068-L1072")


def test_the_column_facts_read_the_neighbours(corpus) -> None:
    n = corpus[W].neighbours

    def got(*codes: str, unresolved: int = 0) -> dict[str, bool]:
        lines = [Line(zones=((J, c),), unresolved=0) for c in codes]
        if unresolved:
            lines.append(Line(zones=(), unresolved=unresolved))
        return {k: v for k, v in observed_neighbours(lines, n, J).items() if k in FACTS}

    assert got("TO:R24-40") == {R56: False, RES: False, C4: False, C5: True, C6: False}
    assert got("R-5", "TO:BUS") == {R56: True, RES: True, C4: False, C5: True, C6: False}
    assert got("TO:R9-12") == {R56: False, RES: True, C4: False, C5: False, C6: False}
    assert got("NMU") == {R56: False, RES: False, C4: True, C5: False, C6: False}
    assert got("IND") == {R56: False, RES: False, C4: False, C5: False, C6: True}
    # An untraced line settles only what a traced line already made true.
    assert got("TO:R24-40", unresolved=2) == {C5: True}


def test_the_431_card_is_closed(corpus) -> None:
    layer = corpus[W]
    store = ProvenanceStore()
    deck = {c.card_key: c for c in cards(layer, store, rows=survey([layer], store), lots={})}
    card = deck["cdc.431.transit-design.txt#431"]
    reading = layer.readings["cdc.431.transit-design.txt#431"]
    assert reading.outcome == "duplicate" and reading.outcome in READING_CLOSED
    assert "washco-transit-431" in reading.note
    assert not card.moved and not card.open


def test_the_landscaping_share_is_designed_in_by_steph_ruling() -> None:
    from flats import rulings

    e = {r.id: r for r in rulings.load()}["2026-12-10-washco-to-parking-landscaping-designed-in"]
    assert e.kind == "ruling"
    assert e.source.startswith("Steph 2026-12-10")
