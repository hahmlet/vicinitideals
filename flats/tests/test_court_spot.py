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
* a plan YELLOW on this hold alone is screened the other way round, and that
  plan kept only where it is GREEN with its court clear of the whole front
  yard; a plan another flag holds too is not;
* a lot that runs street to street is searched as any other, its spots held
  clear of the front yard at both ends (FOLLOWUPS 357);
* a lot whose through reading is missing, a plan already clear and a RED plan
  are never searched.
"""

from __future__ import annotations

import dataclasses

import pytest
import shapely

from flats.fit.rectangle import orientation_held
from flats.geom.edges import EdgeClass
from flats.ingest import court_spot, door_spot, wall_openings
from flats.ingest import turned as tn
from flats.ingest.quadfit import court_in_front_yard
from flats.score.flags import Colour
from flats.score.screen import Triage
from flats.tests.test_court_end import _box, _rules_with
from flats.tests.test_court_front_yard import X0, Y0, _green_plan
from flats.tests.test_court_front_yard import corpus  # noqa: F401  (fixture)
from flats.tests.test_door_spot import _run
from flats.tests.test_turned import DEEP, _check, _stood, _with
from flats.tests.test_turned import green  # noqa: F401  (fixture)
from flats.tests.test_turned import policies  # noqa: F401  (fixture)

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


def _search(s, monkeypatch, offers):
    with court_spot.searching():
        return _run(court_spot.court_yard_placed, s, monkeypatch, offers)


def _at(s, court, **extra):
    return {**s.drawing, "court": [list(p) for p in court.exterior.coords], **extra}


def test_a_court_in_the_front_yard_is_stood_where_it_is_clear(corpus, monkeypatch) -> None:  # noqa: F811
    s = _held(corpus)
    assert court_in_front_yard(s)
    clear = _at(s, BEHIND)
    got, search = _search(s, monkeypatch, [_at(s, AHEAD), clear])
    assert search.asked == [False, True]
    assert got.drawing is clear and got.door_moved is True
    assert not court_in_front_yard(got)


def test_a_court_beside_the_building_nearer_the_street_is_in_the_front_yard(corpus, monkeypatch) -> None:  # noqa: F811
    """1N128CC02200: the hold's "between" reads it clear; a spot taken here
    may not rest on that."""
    s = _held(corpus)
    nearer = _at(s, BESIDE_AHEAD)
    assert not court_in_front_yard(s, nearer)
    got, search = _search(s, monkeypatch, [nearer])
    assert search.asked == [False] and got is s
    level = _at(s, BESIDE)
    got, search = _search(s, monkeypatch, [nearer, level])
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
    got, _ = _search(s, monkeypatch, [sliver])
    assert got is s
    monkeypatch.setattr(q, "court_behind_lines", q.court_yard_lines)
    got, _ = _search(s, monkeypatch, [sliver])
    assert got.drawing is sliver
    past = _at(s, BESIDE_AHEAD)
    got, _ = _search(s, monkeypatch, [past])
    assert got is s


def test_no_clear_spot_leaves_the_plan_held(corpus, monkeypatch) -> None:  # noqa: F811
    s = _held(corpus)
    got, search = _search(s, monkeypatch, [])
    assert search.calls == 1 and got is s and court_in_front_yard(got)


def test_a_spot_that_trades_one_fault_for_another_is_passed_over(corpus, monkeypatch) -> None:  # noqa: F811
    s = _held(corpus)
    monkeypatch.setattr(door_spot, "_doors_turned", lambda at, d=None: bool(d and d.get("turned")))
    monkeypatch.setattr(door_spot, "_court_end_clear", lambda at, d=None: not (d and d.get("off_end")))
    good = _at(s, BEHIND)
    offers = [_at(s, BEHIND, turned=True), _at(s, BEHIND, off_end=True), good]
    got, search = _search(s, monkeypatch, offers)
    assert search.asked == [False, False, True] and got.drawing is good


def test_unread_lots_clear_plans_and_red_plans_are_not_searched(corpus, monkeypatch) -> None:  # noqa: F811
    red = _held(corpus)
    monkeypatch.setattr(wall_openings, "_red", lambda s: s is red)
    for s in (
        _held(corpus, through=None),
        _held(corpus, court=BEHIND),
        red,
    ):
        got, search = _search(s, monkeypatch, [_at(s, BEHIND)])
        assert got is s and search.calls == 0
    held = _held(corpus)
    with door_spot.placing_off():
        got, search = _search(held, monkeypatch, [_at(held, BEHIND)])
    assert got is held and search.calls == 0
    # Off outside the second screen (court_spot_checked).
    got, search = _run(court_spot.court_yard_placed, held, monkeypatch, [_at(held, BEHIND)])
    assert got is held and search.calls == 0


def test_a_through_lot_is_searched_and_held_clear_at_both_ends(corpus, monkeypatch) -> None:  # noqa: F811
    """FOLLOWUPS 357: a court behind the building from one street and before
    it from the other is still in a front yard; one beside it is in neither."""
    s = _held(corpus, through=True)
    front = next(e for e in s.lot.edges.edges if e.cls is EdgeClass.front)
    far = dataclasses.replace(front, x1=front.x2, y1=Y0 + 130, x2=front.x1, y2=Y0 + 130)
    edges = dataclasses.replace(s.lot.edges, edges=(*(e for e in s.lot.edges.edges if e.cls is EdgeClass.side), front, far))
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, edges=edges))
    beside = _at(s, shapely.box(X0 + 45, Y0 + 15, X0 + 90, Y0 + 50))
    got, search = _search(s, monkeypatch, [_at(s, BEHIND), beside])
    assert search.asked == [False, True] and got.drawing is beside
    got, search = _search(s, monkeypatch, [_at(s, BEHIND)])
    assert got is s and court_in_front_yard(got)


# --- the second screen, and the other way round ----------------------------------------------------


def _yellow(s, *codes, through=False):
    """``s`` YELLOW on ``codes``, its court drawn ahead of its building."""
    from flats.score import flags as flag_plan

    flags = tuple(flag_plan.Flag(c, "", "") for c in codes)
    v = dataclasses.replace(s.signed, triage=Triage.unknown, flags=flags)
    ahead = {**_stood(s, 60.0).drawing, "court": _box(shapely.box(10, 10, 57, 55))}
    lot = dataclasses.replace(s.lot, observed={**s.lot.observed, "through_lot": through})
    return dataclasses.replace(s, lot=lot, signed=v, screening=v, drawing=ahead)


def test_only_a_green_with_its_court_clear_replaces_a_held_plan(green) -> None:  # noqa: F811
    held, good = _yellow(green, court_spot.COURT_FLAG), _stood(green, 10.0)
    asked: list[bool] = []

    def ran(plan):
        def again(designs):
            asked.append(court_spot._SEARCHING.get())
            return [plan]

        (out,) = court_spot.court_spot_checked(held.lot, [held.design], [held], again=again)
        return out

    assert ran(good) is good and asked == [True] and court_spot._SEARCHING.get() is False
    assert ran(None) is held
    assert ran(dataclasses.replace(held, drawing=good.drawing)) is held  # clear, still YELLOW
    beside = {**good.drawing, "court": _box(shapely.box(50, 4, 98, 86)), "lane": None}
    assert ran(dataclasses.replace(good, drawing=beside)) is held


def test_a_plan_not_held_on_its_court_alone_is_not_screened_again(green) -> None:  # noqa: F811
    def never(designs):
        raise AssertionError("screened again")

    for s in (
        green,
        _yellow(green, court_spot.COURT_FLAG, "ENTRANCE-DRAWN"),
        _yellow(green, court_spot.COURT_FLAG, through=None),
    ):
        assert court_spot.court_spot_checked(s.lot, [s.design], [s], again=never) == [s]


def test_a_plan_held_on_its_court_alone_is_screened_the_other_way_round(green) -> None:  # noqa: F811
    held = _yellow(green, court_spot.COURT_FLAG)
    assert held.signed.colour is Colour.yellow and court_in_front_yard(held)
    good, asked = _stood(green, 10.0), []

    def again(designs):
        asked.append(orientation_held())
        return [good]

    (out,) = tn.turned_checked(held.lot, [held.design], [held], again=again)
    assert asked == [DEEP] and out.signed.colour is Colour.green
    # Still in the full-width front yard the other way round: not kept.
    beside = {**good.drawing, "court": _box(shapely.box(50, 4, 98, 86)), "lane": None}
    good = dataclasses.replace(good, drawing=beside)
    assert not court_in_front_yard(good)
    (out,) = tn.turned_checked(held.lot, [held.design], [held], again=again)
    assert out is held


def test_a_plan_held_on_more_or_an_unread_lot_is_not_turned_for_its_court(green) -> None:  # noqa: F811
    def never(designs):
        raise AssertionError("screened again")

    for s in (
        _yellow(green, court_spot.COURT_FLAG, "ENTRANCE-DRAWN"),
        _yellow(green, court_spot.COURT_FLAG, through=None),
        _yellow(green, "ENTRANCE-DRAWN"),
    ):
        assert tn.turned_checked(s.lot, [s.design], [s], again=never) == [s]


def test_a_clear_plan_replaces_one_held_only_on_where_it_is_drawn(green, monkeypatch) -> None:  # noqa: F811
    """With the setback hold off the court alone reads clear, so the plan is
    asked its court's end or its drive's spot and is YELLOW on that; the plan
    drawn with the hold on is GREEN on every check (1N2E30DD-18700,
    1S1E23CD-01500). Taken, but for nothing else held, nor on a lot whose
    streets are unread."""
    from flats.ingest import quadfit as q

    good = _stood(green, 10.0)
    assert good.signed.colour is Colour.green
    for code in ("ACCESS-COURT-END", "ACCESS-DRIVEWAY-SPACING-UNREAD"):
        p = _yellow(green, code)
        assert court_spot.opens(p, good)
        with monkeypatch.context() as m:
            m.setattr(q, "setback_held", lambda s: s is p)
            m.setattr(q, "_court_held", lambda s: "held")
            m.setattr(q, "SPOT_REDRAWN", False)
            run = lambda some: [good if q._COURT_SETBACK.get() else p]  # noqa: E731
            assert q._settled_once([p.design], run)[0] == [good]
            other = _yellow(green, code, "ENTRANCE-DRAWN")
            m.setattr(q, "setback_held", lambda s: s is other)
            run = lambda some: [good if q._COURT_SETBACK.get() else other]  # noqa: E731
            assert q._settled_once([p.design], run)[0] == ["held"]
    p = _yellow(green, "ACCESS-COURT-END")
    assert not court_spot.opens(_yellow(green, "ACCESS-COURT-END", through=None), good)
    assert court_spot.opens(_yellow(green, "ACCESS-COURT-END", through=True), good)
    assert not court_spot.opens(p, None) and not court_spot.opens(p, p)
    beside = {**good.drawing, "court": _box(shapely.box(50, 4, 98, 86)), "lane": None}
    assert not court_spot.opens(p, dataclasses.replace(good, drawing=beside))
    with monkeypatch.context() as m:
        m.setattr(q, "setback_held", lambda s: True)
        assert not court_spot.opens(p, good)


# --- the way in -------------------------------------------------------------


def test_a_court_off_a_rear_alley_moves_only_where_the_alley_still_serves_it(corpus, monkeypatch) -> None:  # noqa: F811
    from flats.ingest import quadfit as q

    s = _held(corpus)
    assert not court_spot.off_rear_alley(s)
    facts = dataclasses.replace(s.lot.facts, alley_at_rear=True)
    s = dataclasses.replace(s, lot=dataclasses.replace(s.lot, facts=facts))
    assert court_spot.off_rear_alley(s)
    drawn = _at(s, BEHIND)
    # The alley the aisle: read on the drawing asked, not on the first one.
    asked: list[object] = []
    monkeypatch.setattr(q, "alley_stretch", lambda *a, **k: object())
    monkeypatch.setattr(q, "court_off_stretch", lambda at: bool(asked.append(at.drawing)) or at.drawing is not drawn)
    assert court_spot.on_rear_alley(s, drawn) and not court_spot.on_rear_alley(s, _at(s, BEHIND))
    assert asked[0] is drawn
    assert not court_spot.on_rear_alley(s, {**drawn, "lane": drawn["court"]})
    # Its own aisle: that aisle has to meet the alley.
    monkeypatch.setattr(q, "alley_stretch", lambda *a, **k: None)
    monkeypatch.setattr(q, "court_end_feed", lambda at: ("rear alley", ()))
    monkeypatch.setattr(q, "court_end_source", lambda at: None if at.drawing is drawn else "short")
    assert court_spot.on_rear_alley(s, drawn) and not court_spot.on_rear_alley(s, _at(s, BEHIND))
    # Fed no way either check reads: never taken as reached.
    monkeypatch.setattr(q, "court_end_feed", lambda at: None)
    assert not court_spot.on_rear_alley(s, drawn)


def test_the_search_asks_for_clear_courts_only_the_lattice_then_every_cell(corpus, monkeypatch) -> None:  # noqa: F811
    s, seen = _held(corpus), []
    monkeypatch.setattr(
        wall_openings, "_stood_listed",
        lambda *a, **k: seen.append((k["court_anywhere"], k["across_sweep"], k["way_in"])),
    )
    kw = dict(rules=None, policy=None, relief=None, step_deg=1.0, roads=None)
    with court_spot.searching():
        got = court_spot.court_yard_placed(s, s.lot, object(), None, **kw)
    assert got is s and seen == [(False, False, None), (False, True, None)]


@pytest.mark.parametrize(("swept", "listed"), [(0.0, 3), (99.0, 3), (150.0, 2), (200.0, 1), (300.0, 0)])
def test_a_lot_past_its_share_of_sweeping_lists_no_more_and_moves_nothing(  # noqa: F811
    corpus, monkeypatch, swept, listed,
) -> None:
    """1S3E20BD  -13100, 2026-12-23: 25 minutes of it. The lattice's own
    listing is never cut, a search cut short says so, and what a search with
    no share asked for is not counted against this one."""
    from flats.ingest import flatter
    from flats.ingest import quadfit as q

    s, asked, seen = _held(corpus), [], []
    s.lot.searches.sought, s.lot.searches.swept = swept, 1e6

    def drawing(at, fitter, *, across_sweep=False, **k):
        asked.append(across_sweep)
        s.lot.searches.swept += 100.0 * across_sweep

    monkeypatch.setattr(q, "drawing_for", drawing)
    monkeypatch.setattr(flatter, "_angles", lambda s, fitter: [0.0, 30.0, 60.0])
    kw = dict(rules=None, policy=None, relief=None, step_deg=1.0, roads=None)
    got = wall_openings.stood_elsewhere(
        s, s.lot, object(), None, lambda at, drawn: True, across=True, way_in=lambda at, drawn: True,
        swept_max=300.0, seen=seen, **kw,
    )
    assert got is None and asked == [False] * 3 + [True] * listed
    assert seen == ([] if listed == 3 else [None])


# --- the ground the way in paves -------------------------------------------


def _off_alley(s, gap, *, far=250.0):
    """``s`` turned, its court ``gap`` ft short of an alley along the rear
    line, no lane."""
    court = _box(shapely.box(10, far - gap - 45, 57, far - gap))
    building = _box(shapely.box(10, far - gap - 45 - 81, 45, far - gap - 50))
    facts = dataclasses.replace(s.lot.facts, alley_at_rear=True)
    lot = dataclasses.replace(s.lot, facts=facts, rear_runs=(((0.0, far, 100.0, far),),))
    return dataclasses.replace(
        s, lot=lot, drawing={"fits": True, "building": building, "court": court, "lane": None}
    )


def test_the_ground_between_a_court_and_its_alley_is_paved(green) -> None:  # noqa: F811
    at_line, back = _off_alley(green, 0.5), _off_alley(green, 20.0)
    assert court_spot.unmeasured_drive(at_line).is_empty
    assert court_spot.unmeasured_drive(back).area == pytest.approx(47 * 20.0)
    # No alley read and no drive drawn: the way in is not found.
    lost = dataclasses.replace(back, lot=dataclasses.replace(back.lot, rear_runs=()))
    assert court_spot.unmeasured_drive(lost) is None
    assert not court_spot.sound(green, lost, green.lot)


def test_a_new_spot_is_no_farther_from_the_alley_and_leaves_what_the_code_asks(green) -> None:  # noqa: F811
    first, here = _off_alley(green, 20.0), _off_alley(green, 20.0)
    assert court_spot.sound(first, here, green.lot)
    assert not court_spot.sound(first, _off_alley(green, 40.0), green.lot)
    # 25,000 sq ft of lot: 940 sq ft more pavement is 3.8 percent of it.
    for slack, want in ((3.0, False), (4.0, True)):
        assert court_spot.sound(first, _with(here, _check("landscaped_pct", slack)), green.lot) is want
    steep = dataclasses.replace(here, lot=dataclasses.replace(here.lot, steep=shapely.box(0, 235, 100, 240)))
    assert not court_spot.sound(first, steep, green.lot)
    square = dataclasses.replace(here, rules=_rules_with(here, open_space_min_dimension_ft=200.0))
    assert not court_spot.sound(first, square, green.lot)


def test_a_side_street_drive_is_paved_ground_too(green) -> None:  # noqa: F811
    from flats.ingest import side_drive

    s = _stood(green, 10.0, lane=False)
    s = dataclasses.replace(s, drawing={**s.drawing, side_drive.KEY: _box(shapely.box(0, 100, 20, 112))})
    assert court_spot.unmeasured_drive(s).area == pytest.approx(120.0)
    assert court_spot.sound(green, s, green.lot)
    assert not court_spot.sound(green, _with(s, _check("open_space_sqft", 100.0)), green.lot)
