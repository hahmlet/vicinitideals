"""Portland's multi-dwelling maximum front setback, held only on a transit
street or in a Pedestrian District (FOLLOWUPS 205 item 1).

Table 120-4 prints "Maximum Setbacks / Transit Street or Pedestrian District"
(RM1-RM3 20 ft, RM4 and RX 10 ft; 33.120.206.txt#L58-L61), and 33.120.220.C.1
holds it on the transit street frontages outside a district and on every
street frontage inside one (#L76-L117). Until 2026-11-27 no screen held it, and 49
GREEN RM lots of run 134 stood their drawn building past it on a mapped
transit street.

* a lot no transit street and no district reaches owes nothing;
* a reached street within the maximum passes;
* beyond it is held out of GREEN, never failed: the porch counted with the
  facade (C.1.a(3)) and the applicant's pick of street can still clear it;
* a lot line nothing calls a street line that may be a transit street, or a
  lot off the maps, is held.
"""

from __future__ import annotations

import dataclasses as _dc
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, box

from flats.geom import pdx_transit as pt
from flats.ingest import quadfit
from flats.rules.loader import AREAS_ROOT, load_rules
from flats.rules.resolver import RuleSet
from flats.score.flags import Colour
from flats.score.screen import FRONT_MAX, TRANSIT_OR_DISTRICT, TRANSIT_OR_DISTRICT_SETTLED, front_max_owed
from flats.score.slack import Verdict
from flats.tests.test_pdx_transit import _map
from flats.tests.test_round2_rulings import SS, F, R, S, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

PDX = "or/multnomah/portland"
RULE = {
    "setback_front_max_ft": 20,
    "setback_front_max_facade_pct": 50,
    "setback_front_max_streets": TRANSIT_OR_DISTRICT,
}


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def _run(streets, reach, *, hidden: bool = False):
    lot = facts(
        front_max_streets=streets,
        front_max_tried=True,
        front_max_reach=reach,
        front_max_reach_hidden=hidden,
    )
    return run(lot, rules(**RULE))


# --- the encoding -------------------------------------------------------------


@pytest.mark.parametrize(("zone", "cap"), [("RM1", 20), ("RM2", 20), ("RM3", 20), ("RM4", 10), ("RX", 10), ("CI1", 20)])
def test_table_120_4_maximum_is_held_on_transit_streets_and_districts(zone: str, cap: int) -> None:
    got = RuleSet(load_rules()).resolve(PDX, zone)
    assert got.get("setback_front_max_ft") == cap
    assert got.get("setback_front_max_facade_pct") == 50
    # A miss on a street the code settles fails (pdx-corner-reads 2026-12-19).
    assert got.get("setback_front_max_streets") == TRANSIT_OR_DISTRICT_SETTLED


@pytest.mark.parametrize("zone", ["EX", "CI2"])
def test_ex_and_ci2_hold_their_maximum_on_transit_streets_and_districts(zone: str) -> None:
    # 33.140.215.C.1 ("Building setbacks on a transit street or in a
    # Pedestrian District") and 33.150.215.C.1 ("within 100 feet a transit
    # street or street lot line within a pedestrian district"); holds-pdx
    # 2026-12-05. No facade share is stored: the whole facade is the strict
    # reading (EX Standard 2).
    got = RuleSet(load_rules()).resolve(PDX, zone)
    assert got.get("setback_front_max_ft") == 10
    assert got.get("setback_front_max_facade_pct") is None
    assert got.get("setback_front_max_streets") == TRANSIT_OR_DISTRICT


@pytest.mark.parametrize("zone", ["EX", "CI2"])
def test_ex_and_ci2_owe_nothing_off_transit_streets_and_hold_a_miss_on_one(zone: str) -> None:
    rule = RuleSet(load_rules()).resolve(PDX, zone)
    off = run(facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True,
                    front_max_reach=(False,)), rule)
    assert check(off, FRONT_MAX) is None and FRONT_MAX not in off.unchecked
    on = run(facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_tried=True,
                   front_max_reach=(True,)), rule)
    assert check(on, FRONT_MAX) is None and FRONT_MAX in on.unchecked
    assert on.colour is not Colour.green
    # Half the facade within the maximum is not the whole of it: held.
    half = run(facts(front_max_streets=((True, 2.0, 18.0, 0.0),), front_max_tried=True,
                     front_max_reach=(True,)), rule)
    assert check(half, FRONT_MAX) is None
    whole = run(facts(front_max_streets=((True, 2.0, 9.0, 0.0),), front_max_tried=True,
                      front_max_reach=(True,)), rule)
    assert check(whole, FRONT_MAX).verdict is Verdict.passes


def test_rmp_prints_no_maximum() -> None:
    assert RuleSet(load_rules()).resolve(PDX, "RMP").get("setback_front_max_ft") is None


# --- the screen ---------------------------------------------------------------


def test_a_lot_no_transit_street_or_district_reaches_owes_nothing() -> None:
    got = _run(((True, 60.0, 60.0, 0.0),), (False,))
    assert front_max_owed(rules(**RULE), facts(front_max_streets=((True, 60.0, 60.0, 0.0),), front_max_reach=(False,)))[0] == "none"
    assert check(got, FRONT_MAX) is None
    assert FRONT_MAX not in got.unchecked
    assert got.colour is Colour.green


def test_nothing_drawn_on_a_lot_no_street_reaches_is_not_held() -> None:
    lot = facts(front_max_streets=None, front_max_tried=True, front_max_reach=(False, False))
    got = run(lot, rules(**RULE))
    assert FRONT_MAX not in got.unchecked
    assert got.colour is Colour.green


def test_nothing_drawn_on_a_reached_lot_is_held() -> None:
    lot = facts(front_max_streets=None, front_max_tried=True, front_max_reach=(True,))
    got = run(lot, rules(**RULE))
    assert "MEASURE-FRONT-MAX-DRAWN" in codes(got)
    assert got.colour is Colour.yellow


def test_a_transit_street_within_the_maximum_passes() -> None:
    # Half the facade within 20 ft: near 15, far 25 -> 20.
    got = _run(((True, 15.0, 25.0, 0.0),), (True,))
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert got.colour is Colour.green


@pytest.mark.parametrize("near", [22.5, 60.0])
def test_beyond_it_on_a_transit_street_is_held_never_failed(near: float) -> None:
    got = _run(((True, near, near, 0.0),), (True,))
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)
    assert not got.binds
    assert got.colour is Colour.yellow


def test_only_the_reached_street_is_measured() -> None:
    # A corner: the transit street within the maximum, the quiet street 60 ft off.
    got = _run(((True, 10.0, 10.0, 0.0), (False, 60.0, 60.0, 0.0)), (True, False))
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert got.colour is Colour.green
    # Both reached (a Pedestrian District): the quiet street is held.
    both = _run(((True, 10.0, 10.0, 0.0), (False, 60.0, 60.0, 0.0)), (True, True))
    assert both.colour is Colour.yellow


def test_a_hidden_transit_line_holds_even_a_clear_lot() -> None:
    got = _run(((True, 60.0, 60.0, 0.0),), (False,), hidden=True)
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)
    assert got.colour is Colour.yellow


def test_off_the_maps_every_street_is_held() -> None:
    got = _run(((True, 60.0, 60.0, 0.0),), None)
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)
    assert not got.binds
    assert got.colour is Colour.yellow
    assert _run(((True, 10.0, 10.0, 0.0),), None).colour is Colour.green


# --- the maps -----------------------------------------------------------------


def test_the_held_districts_are_the_whole_layer() -> None:
    import json

    data = json.loads((AREAS_ROOT / pt.PEDESTRIAN).read_text(encoding="utf-8"))
    assert len(data["features"]) == data["source"]["count"] == 43
    d = pt.load_districts()
    assert len(d.names) == 43
    assert {"Hollywood", "Gateway Regional Center", "St. Johns"} <= set(d.names)


LOT = box(0, 0, 80, 120)
INTERIOR = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0])
CORNER = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0, 90.0])
NO_DISTRICT = pt.Districts((), ())
DISTRICT = pt.Districts(("Hollywood",), (box(70, 100, 500, 500),))
DIVISION = (LineString([(-200, -30), (300, -30)]), "SE DIVISION ST", "TA")


def _chains(edges):
    return quadfit._front_max_chains(edges)


def test_the_reach_reads_each_street_on_the_map() -> None:
    tm = _map(DIVISION)
    assert pt.front_max_reach(tm, NO_DISTRICT, LOT, _chains(INTERIOR), INTERIOR) == ((True,), False)
    assert pt.front_max_reach(_map(), NO_DISTRICT, LOT, _chains(INTERIOR), INTERIOR) == ((False,), False)
    # A corner: Division reaches the front only.
    reach, hidden = pt.front_max_reach(tm, NO_DISTRICT, LOT, _chains(CORNER), CORNER)
    assert sorted(reach) == [False, True] and not hidden


def test_a_lot_touching_a_district_owes_it_on_every_street() -> None:
    reach, _ = pt.front_max_reach(_map(), DISTRICT, LOT, _chains(CORNER), CORNER)
    assert reach == (True, True)


def test_a_transit_street_behind_a_line_nothing_calls_a_street_is_hidden() -> None:
    # Division runs 30 ft past the rear line of a deep lot, beyond the front
    # line's reach: the rear may be its frontage.
    deep = box(0, 0, 80, 200)
    edges = _edges([(0, 0, 80, 0, F), (80, 0, 80, 200, S), (80, 200, 0, 200, R), (0, 200, 0, 0, S)], [0.0])
    behind = (LineString([(-200, 230), (300, 230)]), "SE DIVISION ST", "TA")
    assert pt.front_max_reach(_map(behind), NO_DISTRICT, deep, _chains(edges), edges) == ((False,), True)


def test_off_the_map_nothing_is_read() -> None:
    far = box(9000, 9000, 9080, 9120)
    assert pt.front_max_reach(_map(), NO_DISTRICT, far, _chains(INTERIOR), INTERIOR) == (None, False)
    assert pt.front_max_reach(None, NO_DISTRICT, LOT, _chains(INTERIOR), INTERIOR) == (None, False)


# --- the bridge ---------------------------------------------------------------


def _screened(rule: dict, jurisdiction: str = "portland"):
    return SimpleNamespace(
        rules=rules(**rule),
        lot=SimpleNamespace(jurisdiction=jurisdiction, lot_geom=LOT, edges=INTERIOR, zone="RM1"),
        street_edges=None,
        envelope=None,
    )


def test_the_bridge_reads_the_reach_only_for_this_rule(monkeypatch) -> None:
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(DIVISION) if j == "portland" else None)
    monkeypatch.setattr(pt, "load_districts", lambda: NO_DISTRICT)
    assert quadfit.front_max_reach(_screened(RULE)) == ((True,), False)
    # Another city, or another reading of which streets: nothing read.
    assert quadfit.front_max_reach(_screened(RULE, "gresham")) == (None, False)
    other = {**RULE, "setback_front_max_streets": "every"}
    assert quadfit.front_max_reach(_screened(other)) == (None, False)


def test_the_flatter_search_is_capped_only_where_a_street_is_reached(monkeypatch) -> None:
    from flats.ingest import flatter

    s = SimpleNamespace(rules=rules(**RULE), drawing={"building": [list(p) for p in box(10, 30, 66, 66).exterior.coords]})
    street = ((0.0, 0.0, 80.0, 0.0),)
    monkeypatch.setattr(quadfit, "front_max_reach", lambda s: ((True,), False))
    assert flatter._max_front_ft(s, street) == pytest.approx(30.0)
    monkeypatch.setattr(quadfit, "front_max_reach", lambda s: ((False,), True))
    assert flatter._max_front_ft(s, street) == pytest.approx(30.0)
    monkeypatch.setattr(quadfit, "front_max_reach", lambda s: ((False,), False))
    assert flatter._max_front_ft(s, street) is None


# --- the commercial maximum's highest-classed street (holds-pdx 2026-12-05) ---
#
# PCC 33.130.215.C.2.c (CR, CM1, CM2, CM3, CX): on a through lot the maximum
# "only applies to the street with the highest transit street classification";
# on three or more streets, to the two highest. A street the map reads TRANSIT
# outranks one it reads CLEAR; anything else (a tie, a MAYBE) stays unheld.

CM = {"setback_front_max_ft": 10, "setback_front_max_facade_pct": 50, "setback_front_max_streets": "corner_every"}
THROUGH = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, S), (80, 120, 0, 120, F), (0, 120, 0, 0, S)], [0.0])


def _cm(streets, highest):
    return run(facts(front_max_streets=streets, front_max_tried=True, front_max_highest=highest), rules(**CM))


def test_a_through_lot_owes_only_its_transit_street() -> None:
    # Within on the transit street, 60 ft off the quiet one: passes.
    got = _cm(((True, 4.0, 8.0, 0.0), (True, 60.0, 60.0, 0.0)), (True, False))
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    # Beyond on the transit street, within on the quiet one: held, not failed
    # (the drawing faces the other street; another placement may not).
    held = _cm(((True, 60.0, 60.0, 0.0), (True, 4.0, 8.0, 0.0)), (True, False))
    assert check(held, FRONT_MAX) is None and "MEASURE-FRONT-MAX-STREET" in codes(held)
    # Beyond on both: fails, as before.
    both = _cm(((True, 60.0, 60.0, 0.0), (True, 70.0, 70.0, 0.0)), (True, False))
    assert check(both, FRONT_MAX).verdict is Verdict.fails
    # Unsettled: unheld, as before.
    open_ = _cm(((True, 4.0, 8.0, 0.0), (True, 60.0, 60.0, 0.0)), None)
    assert check(open_, FRONT_MAX) is None


def test_a_corner_lot_still_owes_both_streets() -> None:
    corner = run(facts(corner=True, front_max_corner=True, front_max_tried=True,
                       front_max_streets=((True, 4.0, 8.0, 0.0), (False, 60.0, 60.0, 0.0)),
                       front_max_highest=(True, False)), rules(**CM))
    assert check(corner, FRONT_MAX).verdict is Verdict.fails


def test_the_map_reads_each_street_class() -> None:
    tm = _map(DIVISION)
    assert pt.front_max_classes(tm, LOT, _chains(THROUGH)) == (pt.TRANSIT, pt.CLEAR)
    assert pt.front_max_classes(_map(), LOT, _chains(THROUGH)) == (pt.CLEAR, pt.CLEAR)
    assert pt.front_max_classes(tm, box(9e6, 9e6, 9e6 + 80, 9e6 + 120), _chains(THROUGH)) is None


def _cm_screened(edges, jurisdiction: str = "portland", rule=CM):
    return SimpleNamespace(
        rules=rules(**rule),
        lot=SimpleNamespace(jurisdiction=jurisdiction, lot_geom=LOT, edges=edges, zone="CM2"),
        street_edges=None,
        envelope=None,
    )


def test_the_bridge_settles_a_through_lot_and_never_a_corner(monkeypatch) -> None:
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(DIVISION) if j == "portland" else None)
    monkeypatch.setattr(pt, "load_districts", lambda: NO_DISTRICT)
    got = quadfit.front_max_highest(_cm_screened(THROUGH))
    assert got is not None and sorted(got) == [False, True]
    # Two streets meeting at a corner are not a through lot.
    assert quadfit.front_max_highest(_cm_screened(CORNER)) is None
    # No transit street (a tie): unsettled.
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map())
    assert quadfit.front_max_highest(_cm_screened(THROUGH)) is None
    # Another reading of which streets, or another city: not read.
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(DIVISION) if j == "portland" else None)
    assert quadfit.front_max_highest(_cm_screened(THROUGH, rule=RULE)) is None
    assert quadfit.front_max_highest(_cm_screened(THROUGH, "gresham")) is None


def test_a_far_street_near_another_line_is_not_cleared() -> None:
    # The lot stands between the rear street and Division: CLEAR.
    assert pt.front_max_classes(_map(DIVISION), LOT, _chains(THROUGH))[1] == pt.CLEAR
    # An unclassified segment along the rear street: MAYBE stays.
    rear = LineString([(-200, 150), (300, 150)])
    got = pt.front_max_classes(_map(DIVISION, unclassified=[rear]), LOT, _chains(THROUGH))
    assert got == (pt.TRANSIT, pt.MAYBE)
    # A second transit street along the rear: both TRANSIT, a tie to settle.
    both = pt.front_max_classes(_map(DIVISION, (rear, "NE REAR ST", "TA")), LOT, _chains(THROUGH))
    assert both == (pt.TRANSIT, pt.TRANSIT)


def test_a_through_lots_far_street_behind_the_lot_is_not_reached() -> None:
    """pdx-measure-leftovers 2026-12-09: the RM maximum (33.120.220.C.1.b) is
    met on the transit street frontages. A through lot's far street read
    MAYBE only because Division, which its near street fronts, runs within
    reach with the lot itself between is no transit street: the reach is the
    near street alone, as front_max_classes reads it."""
    tm = _map(DIVISION)
    # Before: the far street (150 ft off Division, parallel) read MAYBE.
    assert pt.front_max_classes(tm, LOT, _chains(THROUGH)) == (pt.TRANSIT, pt.CLEAR)
    assert pt.front_max_reach(tm, NO_DISTRICT, LOT, _chains(THROUGH), THROUGH) == ((True, False), False)
    # An unclassified segment along the far street keeps it reached.
    rear = LineString([(-200, 150), (300, 150)])
    got = pt.front_max_reach(_map(DIVISION, unclassified=[rear]), NO_DISTRICT, LOT, _chains(THROUGH), THROUGH)
    assert got == ((True, True), False)
    # Inside a district every street is reached, as before.
    assert pt.front_max_reach(tm, DISTRICT, LOT, _chains(THROUGH), THROUGH)[0] == (True, True)


def test_in_a_district_a_through_lot_owes_only_its_transit_street(monkeypatch) -> None:
    """pdx-measure-leftovers 2026-12-09: in a Pedestrian District the RM
    maximum applies to all street frontages, except that a through lot owes
    only its street of the highest transit classification (33.120.220.C.1.c(1),
    #L111-L113). Where the map settles it (one TRANSIT, one CLEAR), only that
    street is reached; a corner, or a tie, still owes every street."""
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(DIVISION) if j == "portland" else None)
    monkeypatch.setattr(pt, "load_districts", lambda: DISTRICT)
    got, hidden = quadfit.front_max_reach(_cm_screened(THROUGH, rule=RULE))
    assert not hidden and got is not None and sorted(got) == [False, True]
    # A corner in the district: every street, as before.
    assert quadfit.front_max_reach(_cm_screened(CORNER, rule=RULE))[0] == (True, True)
    # No transit street on the map (a tie the map cannot rank): every street.
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map())
    assert quadfit.front_max_reach(_cm_screened(THROUGH, rule=RULE))[0] == (True, True)
    # Outside the district the map's reach stands (Division's street only).
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(DIVISION) if j == "portland" else None)
    monkeypatch.setattr(pt, "load_districts", lambda: NO_DISTRICT)
    got, _ = quadfit.front_max_reach(_cm_screened(THROUGH, rule=RULE))
    assert sorted(got) == [False, True]


# --- a miss on a street the code settles fails (pdx-corner-reads 2026-12-19) ---
#
# 33.120.220.C.1 leaves no choice of street on a lot with one transit street
# outside a Pedestrian District (b(1), #L99-L100), two meeting at a corner
# (b(3), #L106-L107), or every street of a one-street or corner lot inside one
# (c, #L109-L110); the open porch (a(3)) is one the pod lacks
# (2026-11-08-no-porch-end-door). RM1-RM4 and RX read
# ``transit_or_district_settled``: a miss there fails.

SETTLED = {**RULE, "setback_front_max_streets": TRANSIT_OR_DISTRICT_SETTLED}
INSIDE = pt.Districts(("Hollywood",), (box(-500, -500, 500, 500),))
CROSS = (LineString([(110, -300), (110, 400)]), "NE CROSS AVE", "TA")


#: The corner with its two streets named, as s4 names them: a corner is two
#: named streets meeting in one run (``quadfit._front_max_reading``).
NAMED_CORNER = _dc.replace(
    CORNER,
    edges=tuple(
        _dc.replace(e, street_name={0: "SE DIVISION ST", 1: "NE CROSS AVE"}.get(i))
        for i, e in enumerate(CORNER.edges)
    ),
)


def _settled_run(rule: dict, settled: bool, near: float = 60.0):
    lot = facts(
        front_max_streets=((True, near, near, 0.0),),
        front_max_tried=True,
        front_max_reach=(True,),
        front_max_settled=settled,
    )
    return run(lot, rules(**rule))


def test_a_settled_miss_fails() -> None:
    got = _settled_run(SETTLED, True)
    assert check(got, FRONT_MAX).verdict is Verdict.fails
    assert got.colour is Colour.red


def test_an_unsettled_miss_is_still_held() -> None:
    for rule, settled in ((SETTLED, False), (RULE, True)):
        got = _settled_run(rule, settled)
        assert check(got, FRONT_MAX) is None
        assert "MEASURE-FRONT-MAX-STREET" in codes(got)
        assert got.colour is Colour.yellow


def test_a_settled_lot_within_the_maximum_passes() -> None:
    got = _settled_run(SETTLED, True, near=10.0)
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert got.colour is Colour.green


def _rm(edges, rule=SETTLED, flag=False):
    observed = {} if flag is None else {"pdx_flag_lot": flag}
    return SimpleNamespace(
        rules=rules(**rule),
        lot=SimpleNamespace(jurisdiction="portland", lot_geom=LOT, edges=edges, zone="RM1", observed=observed),
        street_edges=None,
        envelope=None,
    )


def _maps(monkeypatch, *streets, districts=NO_DISTRICT, unclassified=()):
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(*streets, unclassified=list(unclassified)))
    monkeypatch.setattr(pt, "load_districts", lambda: districts)


def test_one_transit_street_outside_a_district_is_settled(monkeypatch) -> None:
    _maps(monkeypatch, DIVISION)
    assert quadfit.front_max_settled(_rm(INTERIOR)) is True
    # A corner whose cross street the map reads clear: still the one.
    assert quadfit.front_max_settled(_rm(NAMED_CORNER)) is True
    # Two transit streets meeting at the corner: both owed (b(3)); two
    # streets nothing names as meeting may not intersect (b(2)).
    _maps(monkeypatch, DIVISION, CROSS)
    assert quadfit.front_max_settled(_rm(NAMED_CORNER)) is True
    assert quadfit.front_max_settled(_rm(CORNER)) is False


def test_a_maybe_street_a_regional_transitway_alone_or_a_flag_lot_is_not_settled(monkeypatch) -> None:
    # An unclassified segment along the cross street may be a transit street.
    _maps(monkeypatch, DIVISION, unclassified=[LineString([(110, -300), (110, 400)])])
    assert quadfit.front_max_settled(_rm(NAMED_CORNER)) is False
    # A Regional Transitway may also be a Regional Trafficway (33.910.030).
    _maps(monkeypatch, (DIVISION[0], DIVISION[1], "RT"))
    assert quadfit.front_max_settled(_rm(INTERIOR)) is False
    _maps(monkeypatch, DIVISION)
    # A flag lot is exempt (C.2.a); a lot no one read is not settled either.
    assert quadfit.front_max_settled(_rm(INTERIOR, flag=True)) is False
    assert quadfit.front_max_settled(_rm(INTERIOR, flag=None)) is False
    # The reading that never fails.
    assert quadfit.front_max_settled(_rm(INTERIOR, rule=RULE)) is False


def test_inside_a_district_every_street_of_a_corner_is_settled(monkeypatch) -> None:
    _maps(monkeypatch, districts=INSIDE)
    assert quadfit.front_max_settled(_rm(NAMED_CORNER)) is True
    assert quadfit.front_max_settled(_rm(INTERIOR)) is True
    # Touching a district is not lying in it: the lot may be outside.
    _maps(monkeypatch, districts=DISTRICT)
    assert quadfit.front_max_settled(_rm(NAMED_CORNER)) is False


def test_the_district_reads_a_sliver_outside_as_inside() -> None:
    assert INSIDE.inside(LOT)
    assert not DISTRICT.inside(LOT)
    edge = pt.Districts(("Hollywood",), (box(0, 0.4, 500, 500),))
    assert edge.inside(LOT)


# --- Portland CE: the same settled reading (33.130.215.C.2.c-d) ---------------

CE = {**RULE, "setback_front_max_ft": 10, "setback_front_max_streets": "transit_else_one"}


def test_ce_fails_a_miss_on_a_settled_transit_street_and_holds_it_otherwise() -> None:
    streets = ((True, 30.0, 30.0, 0.0), (True, 5.0, 5.0, 0.0))
    for settled, colour in ((True, Colour.red), (False, Colour.yellow)):
        lot = facts(front_max_streets=streets, front_max_tried=True,
                    front_max_reach=(True, False), front_max_settled=settled)
        got = run(lot, rules(**CE))
        assert got.colour is colour
    lot = facts(front_max_streets=streets, front_max_tried=True,
                front_max_reach=(True, False), front_max_settled=True)
    c = check(run(lot, rules(**CE)), FRONT_MAX)
    # The figure is the owed street's, not the clear one's.
    assert c.verdict is Verdict.fails and c.observed > 10


def test_ce_settles_one_or_two_transit_streets_outside_a_district(monkeypatch) -> None:
    _maps(monkeypatch, DIVISION)
    assert quadfit.front_max_settled(_rm(INTERIOR, rule=CE, flag=None)) is True
    # Two transit streets: both owed on C.2.d, corner or not.
    _maps(monkeypatch, DIVISION, CROSS)
    assert quadfit.front_max_settled(_rm(CORNER, rule=CE, flag=None)) is True
    # No transit street: one street of the applicant's choosing, never settled.
    _maps(monkeypatch)
    assert quadfit.front_max_settled(_rm(INTERIOR, rule=CE, flag=None)) is False
