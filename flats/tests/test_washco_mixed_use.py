"""Washington County NMU and CCMU interior yards and outdoor area (lane washco-mixed-use, 2026-12-08).

Before this lane neither Pedestrian-Oriented Mixed-Use district held a side
or rear yard, so every lot in them was RULE_UNVERIFIED. 392-8 prints "Zero
feet (3)", and note (3) makes the yard no less than the abutting residential
district's, with Section 411's buffer on top (inclusive of the mixed-use
setback, 411-1.1). The figures ride on the layer's ``neighbours`` block
(any line decides); an unknown neighbour leaves the fact unstated and the lot
held. 392-7 note (1) owes 307-7's Required Outdoor Area, read as 250 sq ft
for each dwelling. Both districts stay YELLOW at best on ``review_discretion``.
"""

from __future__ import annotations

import pytest

from flats.geom.neighbour import Line, observed_neighbours
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

W = "or/washington/_unincorporated"
J = "washington_unincorporated"
RES = "abuts_residential_zone"
LOW = "abuts_lower_density_zone"
NONRES = "abuts_nonresidential_zone"
ZONES = ("NMU", "CCMU")

#: (zone, held facts) -> (side, rear), from 392-8 (3), the abutting yards and
#: the 411-5 matrix's developed column with the 411-6 narrowest widths.
YARDS = {
    ("NMU", ()): (10, 10),
    ("NMU", (NONRES,)): (0, 0),
    ("NMU", (RES,)): (10, 12),
    ("NMU", (RES, LOW)): (15, 15),
    ("CCMU", ()): (5, 5),
    ("CCMU", (NONRES,)): (0, 0),
    ("CCMU", (RES,)): (15, 15),
    ("CCMU", (RES, LOW)): (25, 25),
}


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_rules()


@pytest.fixture(scope="module")
def rules(corpus) -> RuleSet:
    return RuleSet(corpus)


def q(ref: str) -> str:
    return ProvenanceStore().quote(ref)


def test_the_neighbour_lists_read_the_districts_392_8_and_411_name(corpus) -> None:
    n = corpus[W].neighbours
    res = set(n[RES].true_for)
    assert {"R-5", "R-6", "R-9", "R-15", "R-24", "R-25+"} <= res
    assert set(n[LOW].true_for) == {"R-5", "R-6", "R-9", "R-15", "TO:R9-12"}
    assert set(n[NONRES].true_for) == {"NC", "OC", "NMU", "CBD", "GC", "CCMU", "TO:BUS", "TO:RC"}
    # A district 411-5 sends to the Review Authority, or one it does not
    # name, is on no list: its line leaves the facts unstated.
    for name in (RES, LOW, NONRES):
        listed = set(n[name].true_for) | set(n[name].false_for)
        assert not {"INST", "INST NB", "R-24 NB", "FD-20"} & listed, name
        assert not set(n[name].true_for) & set(n[name].false_for), name
    text = q(n[RES].quote)
    assert "Zero feet (3)" in text and "abutting a residential district" in text


def test_a_shared_line_settles_the_facts_and_an_unlisted_one_holds_them(corpus) -> None:
    n = corpus[W].neighbours

    def got(*codes: str, unresolved: int = 0) -> dict:
        lines = [Line(zones=((J, c),), unresolved=0) for c in codes]
        if unresolved:
            lines.append(Line(zones=(), unresolved=unresolved))
        # Only this lane's three facts; the 411-5 column facts are
        # washco-transit-431's (test_washco_transit_431.py).
        return {k: v for k, v in observed_neighbours(lines, n, J).items() if k in (RES, LOW, NONRES)}

    assert got("NMU", "R-24") == {RES: True, LOW: False, NONRES: False}
    assert got("CCMU", "R-5") == {RES: True, LOW: True, NONRES: False}
    assert got("CCMU", "NMU") == {RES: False, LOW: False, NONRES: True}
    assert got("NMU", "IND") == {RES: False, LOW: False, NONRES: False}
    # INST and an untraced line: nothing settled, the lot is held.
    assert got("NMU", "INST") == {}
    assert got("CCMU", unresolved=2) == {}
    # A residential line still decides beside an unknown one; the lower-
    # density question stays open and holds the lot.
    assert got("R-24", "INST") == {RES: True, NONRES: False}


@pytest.mark.parametrize(("key", "want"), sorted(YARDS.items()))
def test_side_and_rear_yards_per_neighbour(rules, key, want) -> None:
    zone, held = key
    r = rules.resolve(W, zone, set(held))
    assert (r.get("setback_side_ft"), r.get("setback_rear_ft")) == want
    assert not r.missing_required and not r.ambiguous


@pytest.mark.parametrize("zone", ZONES)
def test_the_yards_lean_on_every_neighbour_fact(rules, zone) -> None:
    r = rules.resolve(W, zone, set())
    for field in ("setback_side_ft", "setback_rear_ft"):
        assert {RES, LOW, NONRES} <= r.values[field].levers, (zone, field)


@pytest.mark.parametrize("zone", ZONES)
def test_each_yard_quotes_its_own_words(corpus, zone) -> None:
    held = corpus[W].zones[zone].values["setback_side_ft"]
    by = {tuple(v.when): v for v in held.variants}
    assert "Zero feet" in q(by[(NONRES,)].prov.quote)
    low = q(by[(RES, LOW)].prov.quote)
    assert ("15.0" in low) if zone == "NMU" else ("25.0" in low)
    if zone == "NMU":
        assert "10-foot minimum" in q(by[(RES,)].prov.quote)
        rear = {tuple(v.when): v for v in corpus[W].zones[zone].values["setback_rear_ft"].variants}
        assert "Twelve-foot rear yard" in q(rear[(RES,)].prov.quote)
    assert "inclusive of the setback requirements" in q(f"{W}/411/411-1.txt#L2")


@pytest.mark.parametrize("zone", ZONES)
def test_250_square_feet_of_outdoor_area_for_each_home(rules, zone) -> None:
    r = rules.resolve(W, zone, set())
    space = r.values["open_space_min_sqft"]
    assert space.value == 1000  # 250 for each of the pod's four homes
    text = q(space.prov.quote)
    assert "250 square feet" in text and "more than one dwelling" in text
    assert "307-7.5" in q(space.prov.via)
    assert r.get("private_open_space_min_dimension_ft") == 10


@pytest.mark.parametrize("zone", ZONES)
def test_landscape_buffer_parking_and_the_review_cap(rules, zone) -> None:
    r = rules.resolve(W, zone, set())
    assert r.get("min_landscaped_pct") == 25
    assert "All other residential development" in q(r.values["min_landscaped_pct"].prov.quote)
    assert r.get("parking_required_yard_prohibited") is True
    assert "void of buildings" in q(r.values["parking_required_yard_prohibited"].prov.quote)
    # Type II with conditions: never GREEN, whatever the yards say.
    assert r.get("review_discretion") == "conditions"


@pytest.mark.parametrize("zone", ZONES)
def test_the_408_street_is_owed_in_a_district_or_on_a_stub_and_held_off_the_traced_lands(rules, corpus, zone) -> None:
    for held in ("washington_local_street_connectivity", "washington_pedestrian_bicycle_district", "abuts_stub_street"):
        assert rules.resolve(W, zone, {held}).get("parking_lot_street_required") is True, held
    r = rules.resolve(W, zone, set())
    assert r.get("parking_lot_street_required") is None
    assert "washington_local_street_connectivity" in r.gate_levers
    areas = corpus[W].drawn_areas
    assert zone in areas["washington_pedestrian_bicycle_district"].zones
    # The connectivity lands and the accessway file were traced for the R
    # districts only: unasked here, so the lot is held, never cleared.
    assert zone not in areas["washington_local_street_connectivity"].zones
    assert zone not in areas["washington_408_accessway"].zones
    assert corpus[W].zones[zone].values["min_lot_sqft"].qualified_by == "washington_408_accessway"
