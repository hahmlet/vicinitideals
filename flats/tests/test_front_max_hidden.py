"""Portland's commercial maximum front setback beside a lot line that may be a
street nothing measured (FOLLOWUPS 58, 2026-11-29).

PCC 33.130.215.C.1 (33.130.215.txt#L74-L77) holds the building within 10 ft
of a street lot line; C.2.c (#L84-L87) narrows that to the two highest transit
classes on three or more streets, or the highest on a through lot, in CR, CM1,
CM2, CM3, CX and CE in a Pedestrian District; C.2.d (#L88-L92) to the transit
streets of a CE site outside one. 33.150.215.C.1 (CI2, ``conditional``) holds
it on a transit street or in a Pedestrian District.

Each reading owes the maximum on the lot's real streets, and on a lot whose
side or rear line has a transit or unclassified segment of the city's map
abreast of it (``front_max_reach_hidden``) that line may be one of them, owed
and never measured. Until 2026-11-29 only the multi-dwelling zones
(``transit_or_district``) held such a lot; the commercial readings passed it
on the measured streets alone. Now a pass there is held out of GREEN
(MEASURE-FRONT-MAX-STREET). A fail on every measured street stands.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, box

from flats.geom import pdx_transit as pt
from flats.ingest import quadfit
from flats.score.flags import Colour
from flats.score.screen import FRONT_MAX, FRONT_MAX_HIDDEN_HELD, TRANSIT_ELSE_ONE
from flats.score.slack import Verdict
from flats.tests.test_front_max_transit import NO_DISTRICT
from flats.tests.test_pdx_transit import _map
from flats.tests.test_round2_rulings import F, R, S, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

CM = {"setback_front_max_ft": 10, "setback_front_max_facade_pct": 50, "setback_front_max_streets": "corner_every"}
CE = {**CM, "setback_front_max_streets": TRANSIT_ELSE_ONE}
CI2 = {"setback_front_max_ft": 10, "setback_front_max_streets": "conditional"}
WITHIN = ((True, 8.0, 8.0, 0.0),)
BEYOND = ((True, 30.0, 30.0, 0.0),)


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def _run(rule, streets, *, hidden: bool, reach=None):
    lot = facts(front_max_streets=streets, front_max_tried=True, front_max_reach=reach, front_max_reach_hidden=hidden)
    return run(lot, rules(**rule))


def test_the_held_readings() -> None:
    assert FRONT_MAX_HIDDEN_HELD == {"corner_every", TRANSIT_ELSE_ONE, "conditional"}


@pytest.mark.parametrize(("rule", "reach"), [(CM, None), (CE, (False,)), (CE, (True,)), (CI2, None)])
def test_within_on_the_measured_street_passes_without_a_hidden_line(rule, reach) -> None:
    got = _run(rule, WITHIN, hidden=False, reach=reach)
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert "MEASURE-FRONT-MAX-STREET" not in codes(got)


@pytest.mark.parametrize(("rule", "reach"), [(CM, None), (CE, (False,)), (CE, (True,)), (CI2, None)])
def test_a_hidden_line_holds_a_pass_out_of_green(rule, reach) -> None:
    got = _run(rule, WITHIN, hidden=True, reach=reach)
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)
    assert got.colour is Colour.yellow


@pytest.mark.parametrize("rule", [CM, CE])
def test_beyond_on_every_measured_street_still_fails(rule) -> None:
    assert check(_run(rule, BEYOND, hidden=True), FRONT_MAX).verdict is Verdict.fails


def test_ci2_is_never_failed() -> None:
    got = _run(CI2, BEYOND, hidden=True)
    assert check(got, FRONT_MAX) is None
    assert got.colour is Colour.yellow


def test_other_cities_readings_ignore_the_flag() -> None:
    # Only Portland's map sets it; an "every" reading elsewhere reads as before.
    rule = {**CM, "setback_front_max_streets": "every"}
    assert check(_run(rule, WITHIN, hidden=True), FRONT_MAX).verdict is Verdict.passes


# --- the bridge ---------------------------------------------------------------

DEEP = box(0, 0, 80, 200)
DEEP_EDGES = _edges([(0, 0, 80, 0, F), (80, 0, 80, 200, S), (80, 200, 0, 200, R), (0, 200, 0, 0, S)], [0.0])
# Division runs 30 ft past the rear line: the rear may be its frontage.
BEHIND = (LineString([(-200, 230), (300, 230)]), "SE DIVISION ST", "TA")


def _screened(rule: dict, jurisdiction: str = "portland"):
    return SimpleNamespace(
        rules=rules(**rule),
        lot=SimpleNamespace(jurisdiction=jurisdiction, lot_geom=DEEP, edges=DEEP_EDGES, zone="CM2"),
        street_edges=None,
        envelope=None,
    )


@pytest.mark.parametrize("rule", [CM, CI2])
def test_the_bridge_reads_the_hidden_line_and_no_reach(monkeypatch, rule) -> None:
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(BEHIND) if j == "portland" else None)
    monkeypatch.setattr(pt, "load_districts", lambda: NO_DISTRICT)
    assert quadfit.front_max_reach(_screened(rule)) == (None, True)
    assert quadfit.front_max_reach(_screened(rule, "gresham")) == (None, False)


def test_the_bridge_reads_nothing_for_an_every_reading(monkeypatch) -> None:
    monkeypatch.setattr(quadfit.pdx, "transit_map", lambda j: _map(BEHIND))
    monkeypatch.setattr(pt, "load_districts", lambda: NO_DISTRICT)
    assert quadfit.front_max_reach(_screened({**CM, "setback_front_max_streets": "every"})) == (None, False)
