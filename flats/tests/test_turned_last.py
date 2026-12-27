"""A lot still RED on its steps alone is turned the other way round last (FOLLOWUPS 369)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flats.fit.rectangle import Orientation, orientation_held
from flats.ingest import foundation_cap as fc
from flats.ingest import steps_elsewhere as se
from flats.ingest import turned, turned_last
from flats.tests.test_steps_elsewhere import (  # noqa: F401 -- the fixtures
    AHEAD, FLAT, LOT, STEEP, _held, _model, _plan, _red, corpus, policies,
)

pytestmark = pytest.mark.unit

END_ON, ALONG = Orientation.depth_facing, Orientation.width_facing


def _round(s, way):
    return dataclasses.replace(s, fit=dataclasses.replace(s.fit, orientation=way))


@pytest.fixture
def red(corpus, policies, monkeypatch):  # noqa: F811
    """RED on its steps, and held for more than a spot answers."""
    monkeypatch.setattr(turned, "other_way", lambda s: END_ON)
    monkeypatch.setattr(turned, "approach_held", lambda s, lot: s)
    s = _held(_red(_plan(corpus, policies, court=AHEAD), fc.CHECK), "PARKING-STRIP-UNCONFIRMED")
    assert se.held_alone(s) and not se.could_be_green(s)
    return _round(s, ALONG)


def _asked(first, answer, *, ground=FLAT):
    ways = []

    def run(lot, designs):
        ways.append(orientation_held())
        return [answer]

    lot = dataclasses.replace(first.lot, lot_geom=LOT)
    (got,) = turned_last.screened(lot, [first.design], [first], run, ground)
    return got, ways


def test_a_red_no_search_turned_is_yellow_the_other_way_round(red, corpus, policies) -> None:  # noqa: F811
    """12E30DA10500: 99 in up along its street, end on to it within the cap."""
    end_on = _round(_held(_plan(corpus, policies), "SLOPE-GRADE"), END_ON)
    got, ways = _asked(red, end_on)
    assert ways == [END_ON] and orientation_held() is None
    assert got.signed.colour.value == "yellow" and got.drawing == end_on.drawing
    said = got.foundation[se.KEY]
    assert said["way"] == turned_last.WAY and said["colour"] == "yellow" and said["first_building"]


def test_the_red_stands_where_the_turned_plan_does_not(red, corpus, policies, monkeypatch) -> None:  # noqa: F811
    good = _held(_plan(corpus, policies), "SLOPE-GRADE")
    end_on = _round(good, END_ON)
    no_room = dataclasses.replace(end_on, foundation={"stair_room": {"hits": [{"door": "x"}]}})
    for answer in (
        _round(_red(good, fc.CHECK), END_ON), _round(_red(good, "fit_ft"), END_ON), no_room,
        _round(good, ALONG),  # a footprint the code lets stand one way alone
        dataclasses.replace(end_on, drawing={**end_on.drawing, "fits": False}),
    ):
        got, ways = _asked(red, answer)
        assert got is red and ways == [END_ON]
    monkeypatch.setattr(turned, "approach_held", lambda s, lot: None)  # its lane reaches no street
    assert _asked(red, end_on)[0] is red


def test_only_a_red_never_turned_on_ground_that_may_hold_it_is_asked(red, corpus, policies, monkeypatch) -> None:  # noqa: F811
    good = _plan(corpus, policies)
    end_on = _round(_held(good, "SLOPE-GRADE"), END_ON)
    # GREEN, YELLOW, RED on more than its steps, or one the step search turned already.
    for first in (good, _held(good, "SLOPE-GRADE"), _red(good, fc.CHECK, "fit_ft"), _red(good, fc.CHECK)):
        got, ways = _asked(first, end_on)
        assert got is first and not ways
    assert _asked(red, end_on, ground=STEEP) == (red, [])
    # A lot whose other design stands.
    lot = SimpleNamespace(lot_geom=LOT, facts=SimpleNamespace(end_door=False))
    assert turned_last.screened(lot, [1, 2], [red, good], None, FLAT) == [red, good]
    monkeypatch.setattr(turned, "other_way", lambda s: None)
    assert _asked(red, end_on) == (red, [])
