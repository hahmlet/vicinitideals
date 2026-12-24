"""The plan square to a street, tried where the one kept is RED only on where it
stands (FOLLOWUPS 512)."""

from __future__ import annotations

import dataclasses

import pytest
import shapely

from flats.ingest import foundation_cap as fc
from flats.ingest import quadfit, square_plan
from flats.score import relief, slack
from flats.tests.test_each_reading_302 import green  # noqa: F401 -- the fixture
from flats.tests.test_historic_lists import _corpus
from flats.tests.test_passing_plan import _held, _red_on
from flats.tests.test_quadfit_bridge import pod, row

pytestmark = pytest.mark.unit

HELD = "PARKING-COURT-FRONT-YARD"


@pytest.fixture
def streeted(green):  # noqa: F811
    """The GREEN lot, its street running at 12 degrees."""
    lot = dataclasses.replace(green.lot, front_bearings=(12.0,))
    drawing = {**(green.drawing or {}), "fits": True}
    return dataclasses.replace(green, lot=lot, screened_on=lot, drawing=drawing)


@pytest.fixture(autouse=True)
def _sound(monkeypatch):
    """The three bars a plan stood elsewhere meets have their own tests; here
    each says yes unless a test says otherwise."""
    monkeypatch.setattr(square_plan.turned, "approach_held", lambda s, lot: s)
    monkeypatch.setattr(square_plan.court_spot, "sound", lambda *a: True)
    monkeypatch.setattr(square_plan.all_holds, "walls_near", lambda s: True)


def _red(s, *checks):
    r = _red_on(s, checks[0], checks[0])
    more = [dataclasses.replace(r.signed.binds[0], check=c) for c in checks]
    v = dataclasses.replace(r.signed, binds=tuple(more))
    return dataclasses.replace(r, signed=v, screening=v)


def _run(s, answer, first=None):
    """``checked`` on ``s``: the second screen answers ``answer``, its first
    pass ``first`` (else the same). What each was asked with is noted."""
    asked: list[tuple[str, frozenset[str]]] = []

    def ask(name, gives):
        def run(lot, design):
            asked.append((name, lot.searches_off))
            return gives
        return run

    (out,) = square_plan.checked(s.lot, [s.design], [s], again=ask("again", answer),
                                 first=ask("first", first or answer))
    return out, asked


@pytest.mark.parametrize("check", sorted(square_plan.CHECKS - {square_plan.HOSE}))
def test_a_plan_red_on_where_it_stands_is_tried_square_to_the_street(streeted, check) -> None:
    """32E07A 00300: 45.8 ft of parking along a street that allows 40, and the
    building square to it holds."""
    held = _held(streeted, HELD)
    out, asked = _run(_red(streeted, check), held)
    off = frozenset({square_plan.SLANTED})
    assert asked == [("first", off), ("again", off)]
    assert out.signed is held.signed
    assert out.foundation[square_plan.KEY]["first_failed"] == [check]


def test_the_hose_is_tried_only_beside_another(streeted) -> None:
    """12E34CA00801, RED on its hose and its steps, stands square; RED on the
    hose alone opened 2 lots in 285."""
    held = _held(streeted, HELD)
    assert _run(_red(streeted, square_plan.HOSE, fc.CHECK), held)[0].signed is held.signed
    s = _red(streeted, square_plan.HOSE)
    out, asked = _run(s, held)
    assert asked == [] and out is s


def test_a_red_on_anything_else_is_not_tried(streeted) -> None:
    for s in (
        streeted, _held(streeted, HELD), _red(streeted, "fit_ft"), _red(streeted, fc.CHECK, "steep_ground"),
        dataclasses.replace(_red(streeted, fc.CHECK), drawing={"fits": False}),
    ):
        out, asked = _run(s, streeted)
        assert asked == [] and out is s


def test_a_lot_whose_streets_have_no_direction_is_not_tried(streeted) -> None:
    s = dataclasses.replace(_red(streeted, fc.CHECK), lot=dataclasses.replace(streeted.lot, front_bearings=()))
    out, asked = _run(s, streeted)
    assert asked == [] and out is s


def test_the_second_look_does_not_look_again(streeted) -> None:
    lot = dataclasses.replace(streeted.lot, searches_off=frozenset({square_plan.SLANTED}))
    assert not square_plan.worth_trying(_red(streeted, fc.CHECK), lot)


def test_a_square_plan_red_too_leaves_the_first_answer(streeted) -> None:
    s = _red(streeted, fc.STAIR_CHECK)
    out, asked = _run(s, _red(streeted, fc.CHECK))
    assert out is s and len(asked) == 2


def test_a_first_pass_red_on_anything_else_ends_the_look(streeted) -> None:
    """The whole screen costs some ten times the first pass."""
    s = _red(streeted, fc.STAIR_CHECK)
    out, asked = _run(s, streeted, first=_red(streeted, "fit_ft"))
    assert out is s and [n for n, _ in asked] == ["first"]


def test_either_reading_red_is_not_taken(streeted) -> None:
    s = _red(streeted, fc.CHECK)
    assert _run(s, dataclasses.replace(streeted, screening=_red(streeted, fc.CHECK).screening))[0] is s


def test_steps_with_no_room_are_not_taken(streeted, monkeypatch) -> None:
    s = _red(streeted, fc.CHECK)
    monkeypatch.setattr(square_plan.fc, "stair_hits", lambda s: ["door 1"])
    assert _run(s, streeted)[0] is s


@pytest.mark.parametrize("where,name", [
    (square_plan.court_spot, "sound"), (square_plan.all_holds, "walls_near"),
])
def test_a_green_meets_every_bar_and_a_held_plan_says_what_it_holds(streeted, monkeypatch, where, name) -> None:
    s, held = _red(streeted, fc.CHECK), _held(streeted, HELD)
    assert _run(s, streeted)[0].signed is streeted.signed
    monkeypatch.setattr(where, name, lambda *a: False)
    assert _run(s, streeted)[0] is s
    assert _run(s, held)[0].signed is held.signed


def test_a_lane_that_reaches_no_street_is_not_taken(streeted, monkeypatch) -> None:
    s = _red(streeted, fc.CHECK)
    monkeypatch.setattr(square_plan.turned, "approach_held", lambda s, lot: None)
    assert _run(s, streeted)[0] is s


def test_the_second_look_turns_the_building_square_to_the_street_only(streeted, monkeypatch) -> None:
    """The search asked with the slanted angles off steps through none."""
    asked: list[bool] = []
    real = quadfit.angles_for

    def angles(bearings, *, axis_required, step_deg):
        asked.append(axis_required)
        return real(bearings, axis_required=axis_required, step_deg=step_deg)

    monkeypatch.setattr(quadfit, "angles_for", angles)
    corpus = _corpus()
    side = {"TLID": "1S3E10BC  -99999", "zone": "R-5", "jurisdiction": "gresham", "area_sqft": 100.0 * 150.0}
    r = row(**side, lot_wkb=shapely.to_wkb(shapely.box(0, 0, 100, 150)))
    whole = dataclasses.replace(quadfit.lot_from_row(r, corpus.layers), front_bearings=(12.0,))
    for off, want in ((frozenset(), False), (frozenset({square_plan.SLANTED}), True)):
        asked.clear()
        quadfit._screen_lot_plain(
            dataclasses.replace(whole, searches_off=off), [pod()], rules=corpus, policy=slack.load_policy(),
            relief=relief.load_policy(), step_deg=30.0,
        )
        assert asked and all(asked) is want
