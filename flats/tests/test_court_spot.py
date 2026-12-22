"""A plan whose parking court is drawn in a front yard, stood at another spot
the fit allows (:mod:`flats.ingest.court_spot`; FOLLOWUPS 142, sizer lead 4).

The contracts:

* a held plan is searched, and only a spot whose court stands clear of every
  front yard is taken; the plan taken is marked moved;
* the front yard a new spot is held to is the full width of the lot
  (Washington County CDC 106-221.1), so a court beside the building and nearer
  the street than it is passed over though the hold reads it clear;
* where the code says building lines (Portland) the hold's own reading, with
  the 3 ft Steph set, stands;
* a spot that turns the doors, or takes the court's end off its street, where
  the first drawing did neither, is passed over;
* no spot found leaves the plan as it came, so the hold stays;
* a through lot, a lot whose through reading is missing, a plan already clear
  and a RED plan are never searched.
"""

from __future__ import annotations

import dataclasses

import pytest
import shapely

from flats.ingest import court_spot, door_spot, wall_openings
from flats.ingest.quadfit import court_in_front_yard
from flats.tests.test_court_front_yard import X0, Y0, _green_plan
from flats.tests.test_court_front_yard import corpus  # noqa: F401  (fixture)
from flats.tests.test_door_spot import _run

pytestmark = pytest.mark.unit

#: ``_green_plan``'s building stands from 15 to 50 ft off the front line.
AHEAD = shapely.box(X0 + 5, Y0 + 2, X0 + 41, Y0 + 12)
BEHIND = shapely.box(X0 + 5, Y0 + 50, X0 + 41, Y0 + 80)
#: Beside the building, 11 ft nearer the front line than it: clear of
#: "between", in the front yard the code draws across the whole lot.
BESIDE_AHEAD = shapely.box(X0 + 45, Y0 + 4, X0 + 90, Y0 + 60)
BESIDE = shapely.box(X0 + 45, Y0 + 15, X0 + 90, Y0 + 60)


def _held(corpus, court=AHEAD, through=False):  # noqa: F811
    s, _ = _green_plan(corpus, court)
    observed = {k: v for k, v in s.lot.observed.items() if k != "through_lot"}
    if through is not None:
        observed["through_lot"] = through
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, observed=observed))


def _at(s, court, **extra):
    return {**s.drawing, "court": [list(p) for p in court.exterior.coords], **extra}


def test_a_court_in_the_front_yard_is_stood_where_it_is_clear(corpus, monkeypatch) -> None:  # noqa: F811
    s = _held(corpus)
    assert court_in_front_yard(s)
    clear = _at(s, BEHIND)
    got, search = _run(court_spot.court_yard_placed, s, monkeypatch, [_at(s, AHEAD), clear])
    assert search.asked == [False, True]
    assert got.drawing is clear and got.door_moved is True
    assert not court_in_front_yard(got)


def test_a_court_beside_the_building_nearer_the_street_is_in_the_front_yard(corpus, monkeypatch) -> None:  # noqa: F811
    """1N128CC02200: the hold's "between" reads it clear; a spot taken here
    may not rest on that."""
    s = _held(corpus)
    nearer = _at(s, BESIDE_AHEAD)
    assert not court_in_front_yard(s, nearer)
    got, search = _run(court_spot.court_yard_placed, s, monkeypatch, [nearer])
    assert search.asked == [False] and got is s
    level = _at(s, BESIDE)
    got, search = _run(court_spot.court_yard_placed, s, monkeypatch, [nearer, level])
    assert search.asked == [False, True] and got.drawing is level


def test_the_front_yard_runs_past_a_front_line_that_stops_short() -> None:
    building = shapely.box(0, 55, 80, 80)
    for line in ((0, 0, 60, 0), (60, 0, 0, 0)):
        assert court_spot.ahead_of_building(building, shapely.box(82, 43, 130, 100), [line])
        assert not court_spot.ahead_of_building(building, shapely.box(82, 55, 130, 100), [line])
        assert not court_spot.ahead_of_building(building, shapely.box(0, 82, 80, 120), [line])
    # Behind the building from one front and before it from the other.
    back = (80, 200, 0, 200)
    assert court_spot.ahead_of_building(building, shapely.box(0, 82, 80, 120), [(0, 0, 80, 0), back])


def test_a_building_line_code_keeps_its_own_reading(corpus, monkeypatch) -> None:  # noqa: F811
    from flats.ingest import quadfit as q

    s = _held(corpus)
    sliver = _at(s, shapely.box(X0 + 45, Y0 + 13, X0 + 90, Y0 + 60))
    got, _ = _run(court_spot.court_yard_placed, s, monkeypatch, [sliver])
    assert got is s
    monkeypatch.setattr(q, "court_behind_lines", q.court_yard_lines)
    got, _ = _run(court_spot.court_yard_placed, s, monkeypatch, [sliver])
    assert got.drawing is sliver
    past = _at(s, BESIDE_AHEAD)
    got, _ = _run(court_spot.court_yard_placed, s, monkeypatch, [past])
    assert got is s


def test_no_clear_spot_leaves_the_plan_held(corpus, monkeypatch) -> None:  # noqa: F811
    s = _held(corpus)
    got, search = _run(court_spot.court_yard_placed, s, monkeypatch, [])
    assert search.calls == 1 and got is s and court_in_front_yard(got)


def test_a_spot_that_trades_one_fault_for_another_is_passed_over(corpus, monkeypatch) -> None:  # noqa: F811
    s = _held(corpus)
    monkeypatch.setattr(door_spot, "_doors_turned", lambda at, d=None: bool(d and d.get("turned")))
    monkeypatch.setattr(door_spot, "_court_end_clear", lambda at, d=None: not (d and d.get("off_end")))
    good = _at(s, BEHIND)
    offers = [_at(s, BEHIND, turned=True), _at(s, BEHIND, off_end=True), good]
    got, search = _run(court_spot.court_yard_placed, s, monkeypatch, offers)
    assert search.asked == [False, False, True] and got.drawing is good


def test_through_lots_clear_plans_and_red_plans_are_not_searched(corpus, monkeypatch) -> None:  # noqa: F811
    red = _held(corpus)
    monkeypatch.setattr(wall_openings, "_red", lambda s: s is red)
    for s in (
        _held(corpus, through=True),
        _held(corpus, through=None),
        _held(corpus, court=BEHIND),
        red,
    ):
        got, search = _run(court_spot.court_yard_placed, s, monkeypatch, [_at(s, BEHIND)])
        assert got is s and search.calls == 0
    held = _held(corpus)
    with door_spot.placing_off():
        got, search = _run(court_spot.court_yard_placed, held, monkeypatch, [_at(held, BEHIND)])
    assert got is held and search.calls == 0
