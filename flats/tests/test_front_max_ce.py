"""Portland CE's maximum front setback, held on the lot's transit streets or,
on a site fronting none, on one street of the applicant's choosing
(FOLLOWUPS 58, 2026-11-29).

PCC 33.130.215.C.2.d (33.130.215.txt#L88-L92): "In the CE zone outside of
pedestrian districts, the maximum setback standard only applies to transit
streets unless the site does not have a street lot line on a transit street.
If the site does not have a street lot line on a transit street, then the
maximum setback standard applies to one street, and if there is more than one
street, the applicant may choose which street to apply the standard." Until
2026-11-29 nothing said which street, and a CE corner whose building stood
within the maximum on one street and beyond it on the other was a question
(MEASURE-FRONT-MAX-STREET): 20 lots of run 137 were yellow on it alone.

The city's transit map (:mod:`flats.geom.pdx_transit`) reads each street
TRANSIT, CLEAR or MAYBE, and every street of a lot in or touching a
Pedestrian District as reached (C.2.c then governs, the CM-zone reading):

* every street read clear: any one street within the maximum passes;
* a street the map does not read clear must be within it; a quiet street
  beyond it does not matter;
* failing needs every street beyond it (a MAYBE street may be no transit
  street, leaving the applicant a street to pick);
* a lot off the maps, or beside a lot line that may be a transit street
  nothing measured, is read as before: nothing says which.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from shapely.geometry import box

from flats.geom import pdx_transit as pt
from flats.ingest import flatter, quadfit
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score.flags import Colour
from flats.score.screen import FRONT_MAX, TRANSIT_ELSE_ONE, front_max_owed
from flats.score.slack import Verdict
from flats.tests.test_front_max_transit import DIVISION, INTERIOR, LOT, NO_DISTRICT
from flats.tests.test_pdx_transit import _map
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

PDX = "or/multnomah/portland"
RULE = {
    "setback_front_max_ft": 10,
    "setback_front_max_facade_pct": 50,
    "setback_front_max_streets": TRANSIT_ELSE_ONE,
}
# A corner: the front within the maximum, the side street 60 ft off.
WITHIN_BEYOND = ((True, 8.0, 8.0, 0.0), (False, 60.0, 60.0, 0.0))
BOTH_BEYOND = ((True, 30.0, 30.0, 0.0), (False, 60.0, 60.0, 0.0))


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def clear_of_the_maximum(result) -> bool:
    """Nothing about the maximum holds the lot: the fixture's own tight fit
    (FIT-TIGHT) is the only other flag it carries."""
    return codes(result) <= {"FIT-TIGHT"} and result.colour is not Colour.red


def _run(streets, reach, *, hidden: bool = False, corner: bool = False):
    lot = facts(
        corner=corner,
        front_max_streets=streets,
        front_max_tried=True,
        front_max_reach=reach,
        front_max_reach_hidden=hidden,
    )
    return run(lot, rules(**RULE))


def test_ce_holds_the_maximum_on_transit_streets_else_one() -> None:
    got = RuleSet(load_rules()).resolve(PDX, "CE")
    assert got.get("setback_front_max_ft") == 10
    assert got.get("setback_front_max_facade_pct") == 50
    assert got.get("setback_front_max_streets") == TRANSIT_ELSE_ONE


def test_the_cm_zones_keep_their_reading() -> None:
    rs = RuleSet(load_rules())
    for zone in ("CR", "CM1", "CM2", "CM3", "CX"):
        assert rs.resolve(PDX, zone).get("setback_front_max_streets") == "corner_every"


def test_no_transit_street_any_one_street_within_passes() -> None:
    lot = facts(front_max_streets=WITHIN_BEYOND, front_max_reach=(False, False))
    assert front_max_owed(rules(**RULE), lot)[0] == "one"
    got = _run(WITHIN_BEYOND, (False, False))
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert "MEASURE-FRONT-MAX-STREET" not in codes(got)
    assert clear_of_the_maximum(got)


def test_no_transit_street_beyond_on_every_street_fails() -> None:
    assert check(_run(BOTH_BEYOND, (False, False)), FRONT_MAX).verdict is Verdict.fails


def test_the_transit_street_within_passes_whatever_the_quiet_street() -> None:
    got = _run(WITHIN_BEYOND, (True, False))
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert check(got, FRONT_MAX).observed == pytest.approx(8.0)
    assert clear_of_the_maximum(got)


def test_the_transit_street_beyond_is_held_never_failed_while_another_street_is_within() -> None:
    got = _run(WITHIN_BEYOND, (False, True))
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)
    assert not got.binds
    assert got.colour is Colour.yellow


def test_beyond_on_every_street_fails_even_on_transit_streets() -> None:
    assert check(_run(BOTH_BEYOND, (True, False)), FRONT_MAX).verdict is Verdict.fails
    assert check(_run(BOTH_BEYOND, (True, True)), FRONT_MAX).verdict is Verdict.fails


def test_a_district_lot_every_street_marked_must_clear_on_every_street() -> None:
    got = _run(WITHIN_BEYOND, (True, True))
    assert check(got, FRONT_MAX) is None
    assert got.colour is Colour.yellow
    within = ((True, 8.0, 8.0, 0.0), (False, 9.0, 9.0, 0.0))
    assert clear_of_the_maximum(_run(within, (True, True)))


def test_a_hidden_line_or_a_lot_off_the_maps_reads_as_before() -> None:
    # 2026-11-29: a hidden line now also holds a pass out of GREEN
    # (flats/tests/test_front_max_hidden.py); these lots never passed.
    for reach, hidden in (((False, False), True), (None, False), ((False,), False)):
        lot = facts(front_max_streets=WITHIN_BEYOND, front_max_reach=reach, front_max_reach_hidden=hidden)
        assert front_max_owed(rules(**RULE), lot)[0] == "unheld"
        got = _run(WITHIN_BEYOND, reach, hidden=hidden)
        assert "MEASURE-FRONT-MAX-STREET" in codes(got)
        assert got.colour is Colour.yellow
        assert check(_run(BOTH_BEYOND, reach, hidden=hidden), FRONT_MAX).verdict is Verdict.fails


def _screened(rule: dict):
    return SimpleNamespace(
        rules=rules(**rule),
        lot=SimpleNamespace(jurisdiction="portland", lot_geom=LOT, edges=INTERIOR, zone="CE"),
        street_edges=None,
        envelope=None,
    )


def test_the_bridge_reads_the_reach_for_ce(monkeypatch) -> None:
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(DIVISION) if j == "portland" else None)
    monkeypatch.setattr(pt, "load_districts", lambda: NO_DISTRICT)
    assert quadfit.front_max_reach(_screened(RULE)) == ((True,), False)


def test_the_flatter_search_stays_capped_on_a_ce_lot_with_no_transit_street(monkeypatch) -> None:
    # CE owes the maximum on one street even where no transit street reaches.
    s = SimpleNamespace(rules=rules(**RULE), drawing={"building": [list(p) for p in box(10, 30, 66, 66).exterior.coords]})
    street = ((0.0, 0.0, 80.0, 0.0),)
    monkeypatch.setattr(quadfit, "front_max_reach", lambda s: ((False,), False))
    assert flatter._max_front_ft(s, street) == pytest.approx(30.0)
