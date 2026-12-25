"""Front doors that face only the end of a dead-end street (FOLLOWUPS 517).

Hillsboro 12.50.110 D.4 (or/washington/hillsboro/12.50/12.50.110.txt#L35)
takes frontage off a street's end, and its entry rules want a street in front
of the doors. Steph, 2026-12-24: YELLOW with a flag, in Hillsboro alone
(1N235CD02000, 1S204AB01400), and not where a street runs past the doors
(1S206D000800, 1S206D000900).

The plan is test_door_far's W02 carried to Hillsboro: its doors look west at
one street line across its own yard, its end stands to the other, south.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
import shapely

from flats.ingest import door_end, quadfit
from flats.score.flags import Colour, registry
from flats.score.screen import Triage
from flats.tests.test_court_front_yard import _green_plan, corpus  # noqa: F401
from flats.tests.test_door_far import X, Y, _corner

pytestmark = pytest.mark.unit

RULE = door_end.RULE[0]
#: A street coming from the west that stops 10 ft short of the west line, and
#: one coming from the south that stops short of the south line.
WEST = (X + 2.0, Y + 100.0, 1.0, 0.0, True)
SOUTH = (X + 57.0, Y + 8.0, 0.0, 1.0, True)


def _roads(*lines):
    geoms = np.array([shapely.LineString([(X + x, Y + y) for x, y in ln]) for ln in lines], dtype=object)
    return shapely.STRtree(geoms), geoms


#: That west street, end-on; and the same one after it ran along the line.
END_ON = _roads([(-300, 100), (2, 100)])
RUNS_PAST = _roads([(-20, -200), (-12, 200)])


@pytest.fixture()
def plan(corpus):  # noqa: F811
    s, _ = _green_plan(corpus, shapely.box(0, 0, 1, 1))

    def make(*ends, layer="or/washington/hillsboro", zone="R-7"):
        rules = corpus.resolve(layer, zone)
        got = _corner(s, rules)
        values = {**got.rules.values, **({RULE: rules.values[RULE]} if RULE in rules.values else {})}
        lot = dataclasses.replace(got.lot, stub_ends=ends, doors_far=True)
        return dataclasses.replace(got, lot=lot, rules=dataclasses.replace(got.rules, values=values))

    return make


def test_doors_at_a_streets_end_are_seen(plan) -> None:
    assert door_end.end_lines(plan(WEST).lot) == {3}
    assert door_end.at_end(plan(WEST), END_ON)
    assert door_end.at_end(plan(WEST)), "no street map is no proof one runs past"
    # An end nobody is sure of is one all the same: never a guess toward GREEN.
    assert door_end.at_end(plan((*WEST[:4], False)), END_ON)


def test_a_street_that_runs_past_the_doors_is_faced(plan) -> None:
    """1S206D000800: 8th Ave stops at the lot, after running along its front."""
    assert not door_end.at_end(plan(WEST), RUNS_PAST)
    # Past a corner of the wall alone is not past it.
    assert door_end.at_end(plan(WEST), _roads([(-20, -200), (-12, 60)]))


def test_an_end_the_doors_do_not_look_at_changes_nothing(plan) -> None:
    assert not door_end.at_end(plan(SOUTH), END_ON)
    assert not door_end.at_end(plan(), END_ON)


def test_the_rule_is_hillsboros_alone(plan) -> None:
    assert not door_end.at_end(plan(WEST, layer="or/clackamas/_unincorporated", zone="R10"), END_ON)
    assert not door_end.at_end(plan(WEST, layer="or/multnomah/portland", zone="R5"), END_ON)


def test_a_cul_de_sac_lot_keeps_its_street() -> None:
    from flats.tests.test_stub_end import INTO_FRONT
    from flats.tests.test_utility_easement import lot_row

    from flats.encode.load import load_trusted

    layers = load_trusted(strict=False).rules.layers
    row = lot_row(TLID="1N231AA00100", jurisdiction="hillsboro", zone="R-7", stub_ends_json=INTO_FRONT)
    assert len(quadfit.lot_from_row(row, layers).stub_ends) == 1
    assert quadfit.lot_from_row({**row, "fronts_cul_de_sac": True}, layers).stub_ends == ()


def test_shutting_the_end_takes_it_off_every_reading(plan) -> None:
    lot = plan(WEST).lot
    both = door_end.shut(dataclasses.replace(lot, second=lot))
    for one in (both, both.second):
        assert one.door_ends_shut
        assert [e.door_street for e in one.edges.edges].count(False) >= 1 and not one.edges.edges[3].door_street
        assert one.edges.edges[2].door_street == lot.edges.edges[2].door_street


def _checked(s, *found, roads=END_ON):
    asked, left = [], list(found)

    def again(lot, design):
        asked.append(lot)
        return left.pop(0)

    (got,) = door_end.checked(s.lot, [s.design], [s], again=again, roads=roads)
    return got, asked


def test_the_lot_is_held_yellow_with_its_flag(plan) -> None:
    s = plan(WEST)
    assert s.signed.colour is Colour.green
    for found in (None, s):  # nothing else fits; or the same doors again
        got, asked = _checked(s, found)
        assert [x.door_ends_shut for x in asked] == [True]
        for x in (got.screening, got.signed):
            assert x.triage is Triage.yellow and x.colour is Colour.yellow and door_end.REASON in x.reasons
            (flag,) = [f for f in x.flags if f.code == door_end.FLAG]
            assert "end of a dead-end street" in flag.source and "2026-12-24-hillsboro" in flag.source
    assert registry()[door_end.FLAG].severity >= 4


def test_another_plan_with_its_doors_on_a_street_is_taken(plan) -> None:
    good = plan(SOUTH)
    got, _ = _checked(plan(WEST), good)
    assert got is good


def test_nothing_else_is_asked(plan) -> None:
    s = plan(WEST)
    held = door_end.held(s)
    assert _checked(held) == (held, [])  # not GREEN
    assert _checked(s, roads=RUNS_PAST) == (s, [])
    shut = dataclasses.replace(s, lot=door_end.shut(s.lot))
    assert _checked(shut) == (shut, [])  # the second look asks no third
