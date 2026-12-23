"""The doors drawn toward a street, and a side-street court stood where it
meets the street (:mod:`flats.ingest.door_spot`; sizer leads 3 and 5).

The contracts:

* a plan whose kept drawing stands the doors off every street, where the code
  makes them face one, is searched for another spot; only a spot whose doors
  face a street is taken, and one whose court's end then misses the side
  street (where the first met it) is not;
* a plan whose doors already face a street, a plan whose entrance standard is
  unread (not this hold), and a RED plan are never searched;
* no spot found leaves the plan as it came, so the hold stays (YELLOW,
  ENTRANCE-DRAWN; never the side-door flag, never RED);
* a side-street court whose end misses the street is searched; only a spot
  with a proven drive whose court's end meets the street is taken, and one
  that turns the doors off every street (where the first did not) is not;
  the plan taken is marked moved, so the end of the chain proves its drive
  again;
* a court that meets the side street, a court with a lane from the front, and
  a court fed off an alley are never searched;
* with the steps off (the foundation's reading of the plan as first drawn)
  nothing is searched; a moved plan not GREEN at the end gives way to the
  first plan where that reads better (1S122CD08900: the door spot RED on the
  six-step cap, the first plan YELLOW on the doors alone).
"""

from __future__ import annotations

import dataclasses

import pytest
import shapely
from shapely import affinity

from flats.ingest import door_spot, side_drive
from flats.ingest import wall_openings
from flats.ingest.quadfit import court_end_source, drawn_door_turned, entrance_drawn_checked, spared
from flats.score.screen import Triage
from flats.tests.test_court_end import (
    BUILDING,
    COURT,
    _box,
    _rules_with,
    _side_fed,
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_court_front_yard import X0, Y0
from flats.tests.test_passing_plan import green  # noqa: F401  (fixture)
from flats.tests.test_rel4_interactions import _plan, _with_building

pytestmark = pytest.mark.unit


class _Search:
    """Stands in for :func:`flats.ingest.wall_openings.stood_elsewhere`:
    offers each drawing in ``offers`` to ``keep`` in turn and returns the
    plan stood on the first one taken, as the real search does once its
    chain finds it no worse."""

    def __init__(self, offers):
        self.offers = offers
        self.calls = 0
        self.asked: list[bool] = []

    def __call__(self, s, lot, fitter, terrain, keep, **kw):
        self.calls += 1
        assert kw.get("side_fed") is True
        for drawn in self.offers:
            took = keep(s, drawn)
            self.asked.append(took)
            if took:
                return dataclasses.replace(s, drawing=drawn)
        return None


def _run(fn, s, monkeypatch, offers):
    search = _Search(offers)
    monkeypatch.setattr(wall_openings, "stood_elsewhere", search)
    got = fn(
        s, s.lot, object(), None, rules=s.rules, policy=None, relief=None, step_deg=1.0, roads=None,
    )
    return got, search


# --- the doors ------------------------------------------------------------


def _required(corpus):  # noqa: F811
    s, policy = _plan(corpus)
    sample = next(iter(s.rules.values.values()))
    values = {
        **s.rules.values,
        "entrance_faces_street": dataclasses.replace(
            sample, name="entrance_faces_street", value="required"
        ),
    }
    return dataclasses.replace(s, rules=dataclasses.replace(s.rules, values=values)), policy


def _buildings(s):
    w, d = s.design.footprint.width_ft, s.design.footprint.depth_ft
    facing = shapely.box(X0 + 2, Y0 + 15, X0 + 2 + w, Y0 + 15 + d)
    return facing, affinity.rotate(facing, 90.0, origin="centroid")


def test_a_turned_drawing_is_stood_where_its_doors_face_a_street(corpus, monkeypatch) -> None:  # noqa: F811
    s, policy = _required(corpus)
    facing, turned = _buildings(s)
    held = _with_building(s, turned)
    assert drawn_door_turned(held)
    good = _with_building(held, facing).drawing
    got, search = _run(door_spot.doors_placed, held, monkeypatch, [held.drawing, good])
    assert search.asked == [False, True]
    assert got.drawing is good and got.door_moved is True
    # The hold read at the end of the chain finds nothing to hold.
    assert not drawn_door_turned(got)
    out = entrance_drawn_checked(got, policy=policy, relief=None)
    assert not (out.facts and out.facts.entrance_drawn_turned)


def test_a_facing_spot_whose_lane_meets_no_street_is_passed_over(corpus, monkeypatch) -> None:  # noqa: F811
    s, _ = _required(corpus)
    facing, turned = _buildings(s)
    held = _with_building(s, turned)
    lane = [[0, 0], [1, 0], [1, 1], [0, 0]]
    stuck = {**_with_building(held, facing).drawing, "lane": lane, "stuck": True}
    clear = {**_with_building(held, facing).drawing, "lane": lane}
    monkeypatch.setattr(
        side_drive, "with_way_in", lambda drawn, at, street, site=None: None if drawn.get("stuck") else drawn
    )
    got, search = _run(door_spot.doors_placed, held, monkeypatch, [stuck, clear])
    assert search.asked == [False, True]
    assert got.drawing is clear


def test_no_facing_spot_keeps_the_plan_and_its_hold(corpus, monkeypatch) -> None:  # noqa: F811
    s, policy = _required(corpus)
    _, turned = _buildings(s)
    held = _with_building(s, turned)
    got, search = _run(door_spot.doors_placed, held, monkeypatch, [held.drawing])
    assert search.calls == 1 and got is held
    out = entrance_drawn_checked(got, policy=policy, relief=None)
    assert out.facts.entrance_drawn_turned
    assert out.screening.triage not in (Triage.green, Triage.red)
    assert out.facts.entrance_side_fit is None  # never the side-door flag


def test_facing_doors_unread_rules_and_red_plans_are_not_searched(corpus, monkeypatch) -> None:  # noqa: F811
    s, _ = _required(corpus)
    facing, turned = _buildings(s)
    already = _with_building(s, facing)
    got, search = _run(door_spot.doors_placed, already, monkeypatch, [])
    assert got is already and search.calls == 0
    # Unread entrance standard: ENTRANCE-TURNED's hold, not this one.
    plain, _ = _plan(corpus)
    unread = _with_building(plain, turned)
    assert plain.rules.get("entrance_faces_street") is None
    got, search = _run(door_spot.doors_placed, unread, monkeypatch, [])
    assert got is unread and search.calls == 0
    # RED both ways (a bind on each reading): nothing to lift.
    red = _with_building(s, turned)
    monkeypatch.setattr(wall_openings, "_red", lambda x: x is red)
    got, search = _run(door_spot.doors_placed, red, monkeypatch, [])
    assert got is red and search.calls == 0


# --- the court's end ------------------------------------------------------


def _moved_court(dy: float, *, drive: bool = True):
    """The building and court slid ``dy`` ft toward the front, the drive
    the side-drive proof would add."""
    out = {
        "fits": True,
        "building": _box(affinity.translate(BUILDING, 0, dy)),
        "court": _box(affinity.translate(COURT, 0, dy)),
    }
    if drive:
        out[side_drive.KEY] = _box(shapely.box(0, 20, 10, 32))
    return out


def test_a_short_side_street_court_is_stood_where_it_meets_the_street(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 60.0)
    assert court_end_source(s) is not None
    # Slid 50 ft forward the court's aisle lies on the side street's 60 ft.
    met = _moved_court(-50.0)
    assert court_end_source(dataclasses.replace(s, drawing=met)) is None
    undriven = _moved_court(-50.0, drive=False)
    got, search = _run(
        door_spot.court_end_placed, s, monkeypatch, [_moved_court(0.0), undriven, met]
    )
    assert search.asked == [False, False, True]
    assert got.drawing is met and got.door_moved is True
    assert got.facts.side_court_moved  # proven again at the chain's end
    assert court_end_source(got) is None


def test_no_spot_leaves_the_short_court_held(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 60.0)
    got, search = _run(door_spot.court_end_placed, s, monkeypatch, [_moved_court(0.0)])
    assert search.calls == 1 and got is s
    assert court_end_source(got) is not None


def test_a_court_that_meets_or_is_not_side_fed_is_not_searched(corpus, policies, monkeypatch) -> None:  # noqa: F811
    met = _side_fed(corpus, policies, 150.0)
    got, search = _run(door_spot.court_end_placed, met, monkeypatch, [])
    assert got is met and search.calls == 0
    short = _side_fed(corpus, policies, 60.0)
    front = dataclasses.replace(short, rules=_rules_with(short, corner_access_street="front"))
    got, search = _run(door_spot.court_end_placed, front, monkeypatch, [])
    assert got is front and search.calls == 0


def test_a_court_spot_that_turns_the_doors_is_passed_over(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s = _side_fed(corpus, policies, 60.0)
    s = dataclasses.replace(s, rules=_rules_with(s, entrance_faces_street="required"))
    calls: list[object] = []

    def turned(at, drawn=None):
        calls.append(drawn)
        return drawn is not None and drawn.get("turned", False)

    monkeypatch.setattr(door_spot, "_doors_turned", turned)
    bad = {**_moved_court(-50.0), "turned": True}
    good = _moved_court(-50.0)
    got, search = _run(door_spot.court_end_placed, s, monkeypatch, [bad, good])
    assert search.asked == [False, True]
    assert got.drawing is good


# --- the plan as first drawn ------------------------------------------------


def test_with_the_steps_off_nothing_is_searched(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s, _ = _required(corpus)
    facing, turned = _buildings(s)
    held = _with_building(s, turned)
    court = _side_fed(corpus, policies, 60.0)
    with door_spot.placing_off():
        got, search = _run(door_spot.doors_placed, held, monkeypatch, [_with_building(held, facing).drawing])
        assert search.calls == 0 and got is held
        got, search = _run(door_spot.court_end_placed, court, monkeypatch, [_moved_court(-50.0)])
        assert search.calls == 0 and got is court
    assert door_spot._PLACING.get() is True


def _first_plan_loop(monkeypatch, moved, first, stood=None):
    """``foundation_checked`` on ``moved`` with the doors' searches passed
    straight through; the whole screen again answers ``first``, noting
    whether the door spot was switched off for it."""
    from flats.ingest import quadfit as q

    asked: list[bool] = []

    def plain(lot, designs, **kw):
        asked.append(door_spot._PLACING.get())
        return [first]

    monkeypatch.setattr(q, "_screen_lot_plain", plain)

    def one(lot, design, s, **kw):
        if stood is not None:
            kw["stood"]["room"] = stood
        return s

    monkeypatch.setattr(q, "_foundation_one", one)
    monkeypatch.setattr(q.passing_plan, "passing_spot", lambda x, **kw: x)
    (out,) = q.foundation_checked(moved.lot, [moved.design], [moved], rules=None, policy=None, relief=None,
                                  step_deg=30.0, roads=None, terrain=object())
    return out, asked


def test_a_moved_plan_red_at_the_end_gives_way_to_the_first_plan(green, monkeypatch) -> None:  # noqa: F811
    """1S122CD08900: the door spot RED on the six-step cap, the first plan
    YELLOW on its doors alone -- the first plan is kept, read with the door
    spot off; a first plan no better leaves the moved one."""
    from flats.score.flags import Colour
    from flats.tests.test_rel21b_read_fixes import _yellow
    from flats.tests.test_shown_green_gates import held_on_its_own

    red = dataclasses.replace(held_on_its_own(green, Triage.red, "", ""), door_moved=True)
    assert red.signed.colour is Colour.red
    first = _yellow(green)
    out, asked = _first_plan_loop(monkeypatch, red, first)
    assert asked == [False] and out is first
    out, asked = _first_plan_loop(monkeypatch, dataclasses.replace(_yellow(green), door_moved=True), first)
    assert asked == [False] and out.signed.colour is Colour.yellow and out is not first


def test_a_placement_for_the_steps_moved_for_its_doors_gives_way_too(green, monkeypatch) -> None:  # noqa: F811
    """32E07CC00100: the first drawing was not moved, the one kept for its
    steps' room was -- 0.7 in over the steps' cap there."""
    from flats.tests.test_rel21b_read_fixes import _yellow

    held = _yellow(green)
    moved = dataclasses.replace(held, door_moved=True)
    out, asked = _first_plan_loop(monkeypatch, held, green, stood=moved)
    assert asked == [False] and out is green
    out, asked = _first_plan_loop(monkeypatch, held, green, stood=held)
    assert asked == [] and out is not green


def test_the_yellow_the_first_plan_kept_beside_its_red_is_carried(green, monkeypatch) -> None:  # noqa: F811
    """12E35AA07600: moved and first plan both RED on their steps' room, and
    the first plan's last try found a spot with room for them."""
    from flats.tests.test_rel21b_read_fixes import _yellow
    from flats.tests.test_shown_green_gates import held_on_its_own

    red = held_on_its_own(green, Triage.red, "", "")
    held = _yellow(green)
    moved = dataclasses.replace(red, door_moved=True)
    out, _ = _first_plan_loop(monkeypatch, moved, dataclasses.replace(red, spare=held))
    assert out.door_moved and out.spare is held and spared([out]) == [held]
    out, _ = _first_plan_loop(monkeypatch, dataclasses.replace(moved, spare=held), red)
    assert out.spare is held


def test_a_plan_not_moved_or_green_is_not_read_again(green, monkeypatch) -> None:  # noqa: F811
    from flats.tests.test_rel21b_read_fixes import _yellow

    out, asked = _first_plan_loop(monkeypatch, _yellow(green), green)
    assert asked == []
    out, asked = _first_plan_loop(monkeypatch, dataclasses.replace(green, door_moved=True), _yellow(green))
    assert asked == [] and out.door_moved is True
