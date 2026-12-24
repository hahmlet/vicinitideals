"""One lot's searches, each handed back only for exactly what it was built on
(FOLLOWUPS 289, 2026-12-21)."""

from __future__ import annotations

import copy
import dataclasses
import math
import pickle

import pytest
import shapely

from flats.fit import searches
from flats.fit.draw import StairLot, draw, outline
from flats.fit.searches import Searches
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.geom.envelope import Setbacks, buildable
from flats.ingest.quadfit import QuadfitLot
from flats.score.screen import LotFacts

pytestmark = pytest.mark.unit


def test_a_search_is_shared_only_for_the_same_ground_and_angles():
    held = Searches()
    env, ground, angles = shapely.box(0, 0, 60, 60), shapely.box(0, 0, 60, 80), (0.0, 10.0)
    first = held.fitter(env, angles, ground)
    assert held.fitter(shapely.box(0, 0, 60, 60), list(angles), shapely.box(0, 0, 60, 80)) is first
    hair = shapely.box(0, 0, 60, math.nextafter(60, 61))
    for other in (
        held.fitter(hair, angles, ground),
        held.fitter(env, (0.0,), ground),
        held.fitter(env, angles, None),
        held.fitter(env, angles, hair),
        Searches().fitter(env, angles, ground),
    ):
        assert other is not first
    assert held.fitter(None, angles, None).empty


def test_the_searches_kept_are_bounded(monkeypatch):
    held = Searches()
    a, b = shapely.box(0, 0, 60, 60), shapely.box(0, 0, 70, 60)
    first = held.fitter(a, (0.0,), None)
    monkeypatch.setattr(searches, "KEPT_BYTES", 1)
    second = held.fitter(b, (0.0,), None)
    assert held.fitter(b, (0.0,), None) is second
    assert held.fitter(a, (0.0,), None) is not first


def test_every_reading_of_a_lot_carries_its_searches_and_no_other_lot_does():
    def lot() -> QuadfitLot:
        return QuadfitLot(
            tlid="test",
            jurisdiction="sandy",
            zone="R-1",
            layer_id="or/clackamas/sandy",
            facts=LotFacts(lot_sqft=20_000),
            observed={},
            front_bearings=(0,),
            envelope=None,
        )

    one, other = lot(), lot()
    assert dataclasses.replace(one, zone="R-2").searches is one.searches
    assert other.searches is not one.searches
    assert one == other


def _edges(front: float = 60.0) -> LotEdges:
    sides = (
        ((0.0, 0.0, front, 0.0), EdgeClass.front),
        ((front, 0.0, front, 100.0), EdgeClass.side),
        ((front, 100.0, 0.0, 100.0), EdgeClass.rear),
        ((0.0, 100.0, 0.0, 0.0), EdgeClass.side),
    )
    return LotEdges(
        tier=Tier.clean,
        edges=tuple(Edge(*at, math.dist(at[:2], at[2:]), 0.0, cls) for at, cls in sides),
        front_bearings=(0.0,),
        frontage_ft=front,
        convexity=1.0,
    )


def test_a_cut_ground_is_shared_only_for_exactly_the_same_cut(monkeypatch):
    """Every input the cut reads is in the key: change one by a hair and the
    ground is cut again, and what comes back is what the cut itself says."""
    cuts = []
    monkeypatch.setattr(searches, "buildable", lambda *a, **k: cuts.append(1) or buildable(*a, **k))
    held, lot = Searches(), shapely.box(0, 0, 60, 100)
    asked = {
        "lot": (lot, _edges(), Setbacks(10, 5, 15), {}),
        "a hair wider": (shapely.box(0, 0, math.nextafter(60, 61), 100), _edges(), Setbacks(10, 5, 15), {}),
        "edges": (lot, _edges(59.0), Setbacks(10, 5, 15), {}),
        "setbacks": (lot, _edges(), Setbacks(10, math.nextafter(5, 6), 15), {}),
        "part": (lot, _edges(), Setbacks(10, 5, 15), {"min_part_sqft": 0.0}),
        "less": (lot, _edges(), Setbacks(10, 5, 15), {"less": shapely.box(0, 40, 60, 42)}),
    }
    for _again in range(2):
        for name, (at, edges, setbacks, more) in asked.items():
            got = held.ground(at, edges, setbacks, **more)
            assert shapely.to_wkb(got) == shapely.to_wkb(buildable(at, edges, setbacks, **more)), name
    assert len(cuts) == len(asked)
    Searches().ground(lot, _edges(), Setbacks(10, 5, 15))
    assert len(cuts) == len(asked) + 1


def test_the_cut_grounds_kept_are_bounded(monkeypatch):
    monkeypatch.setattr(searches, "KEPT_GROUNDS", 2)
    held, lot = Searches(), shapely.box(0, 0, 60, 100)
    for side in range(6):
        held.ground(lot, _edges(), Setbacks(10, side, 15))
    assert len(held._grounds) == 2


def test_a_plan_asked_of_a_search_again_is_the_one_already_drawn():
    """FOLLOWUPS 289: the same drawing, or the same windows in the caller's own
    list; another figure, line, search or fit is drawn afresh."""
    held, asked = Searches(), []
    one = Searches().fitter(shapely.box(0, 0, 90, 120), (0.0,), None)
    fit = one.fit(30.0, 60.0)
    street = ((0.0, 0.0, 90.0, 0.0),)

    def draws(*a, **k):
        asked.append(k)
        return draw(*a, **k)

    def ask(fitter=one, fit=fit, listing=None, where=None, **k):
        k = {"width_ft": 30.0, "depth_ft": 60.0, "lane_ft": 0.0, "court_depth_ft": 20.0, "court_beyond_ft": 20.0,
             "street": street, **k}
        return held.drawn(draws, fitter, fit, listing=listing, where=where, **k), draw(fitter, fit, where=where, **k)

    got, plain = ask()
    assert got.fits and got == plain
    assert ask(street=list(street))[0] is got and len(asked) == 1
    listing = ["kept"]
    assert ask(listing=listing)[0] is None and len(asked) == 2
    again: list = []
    ask(listing=again)
    assert len(asked) == 2 and len(again) > 1 and listing == ["kept", *again]
    # A window the caller names is drawn each time here (:meth:`Searches.drawn_at` keeps those).
    assert ask(where=again[-1])[0] == ask(where=again[-1])[1] and len(asked) == 4
    for other in (
        {"court_depth_ft": math.nextafter(20.0, 21)},
        {"street": ((0.0, 120.0, 90.0, 120.0),)},
        {"stair_lot": StairLot(shapely.box(0, 0, 90, 120), 3.0)},
        {"stair_lot": StairLot(shapely.box(0, 0, 90, 121), 3.0)},
        {"fit": dataclasses.replace(fit, across_ft=fit.across_ft + 1)},
        {"fitter": one.only((0.0,))},
        {"listing": [], "max_front_ft": 5.0},
    ):
        before = len(asked)
        ask(**other)
        assert len(asked) == before + 1, other
    assert ask()[0] is got


def test_the_drawings_kept_are_bounded_and_go_with_their_search(monkeypatch):
    monkeypatch.setattr(searches, "KEPT_DRAWINGS", 2)
    held, asked = Searches(), []
    one = Searches().fitter(shapely.box(0, 0, 90, 120), (0.0,), None)
    for street in "abcab":
        held.drawn(lambda *_a, **k: asked.append(k["street"]), one, one.fit(30.0, 60.0), street=street)
    assert "".join(asked) == "abcab"
    assert len(held._drawn[one]) == 2
    del one
    assert not len(held._drawn)


def test_a_sweep_of_every_cell_is_counted_once_by_its_windows_and_its_street():
    """Slow Gresham lots, 2026-12-23: the count is of work and not of time, and
    a listing held is not worked out again. The turned search is one search."""
    held = Searches()
    one = Searches().fitter(shapely.box(0, 0, 90, 120), (0.0, 30.0), None)
    fit = one.fit(30.0, 60.0)

    def ask(fitter, fit, **more):
        held.drawn(
            draw, fitter, fit, listing=[], width_ft=30.0, depth_ft=60.0, lane_ft=0.0, court_depth_ft=20.0,
            court_beyond_ft=20.0, **{"street": ((0.0, 0.0, 90.0, 0.0),), **more},
        )
        return held.swept

    assert ask(one, fit) == 0
    work = ask(one, fit, across_sweep=True)
    assert work > 0 and ask(one, fit, across_sweep=True) == work
    # Twice the street is twice the points, and so the work.
    longer = ask(one, fit, across_sweep=True, street=((0.0, 0.0, 90.0, 0.0), (0.0, 0.0, 90.0, 0.0)))
    assert longer == 3 * work
    # A front the building may not pass: only the windows near it are measured.
    near = ask(one, fit, across_sweep=True, max_front_ft=5.0) - longer
    assert 0 < near < work
    turned = dataclasses.replace(fit, angle_deg=fit.angle_deg + 180.0)
    both = ask(one.turned(), turned, across_sweep=True)
    assert both == longer + near + work == ask(one.turned(), turned, across_sweep=True)
    assert pickle.loads(pickle.dumps(held)).swept == 0


def test_a_fit_of_the_same_room_is_drawn_the_same_and_counted_again():
    """rel29-speed: two fits that share what the drawing reads share the
    drawing, and a sweep counts for each, so how far a capped search goes
    does not rest on what is remembered."""

    class Read:
        def __init__(self, fit):
            self.fit, self.asked = fit, set()

        def __getattr__(self, name):
            self.asked.add(name)
            return getattr(self.fit, name)

    held, drawn = Searches(), []
    one = Searches().fitter(shapely.box(0, 0, 90, 120), (0.0,), None)
    fit = one.fit(30.0, 60.0)
    k = {"width_ft": 30.0, "depth_ft": 60.0, "lane_ft": 0.0, "court_depth_ft": 20.0, "court_beyond_ft": 20.0,
         "street": ((0.0, 0.0, 90.0, 0.0),), "across_sweep": True}
    listing: list = []
    for where in (None, 0):
        read = Read(fit)
        if where is None:
            draw(one, read, listing=listing, **k)
        else:
            draw(one, read, where=listing[0], **{**k, "across_sweep": False})
        assert read.asked <= set(searches.DRAWN_OF_FIT)

    def draws(*a, **k):
        drawn.append(k)
        return draw(*a, **k)

    first: list = []
    held.drawn(draws, one, fit, listing=first, **k)
    swept = held.swept
    assert swept > 0 and len(drawn) == 1
    other: list = []
    held.drawn(draws, one, dataclasses.replace(fit, slack_ft=fit.slack_ft + 1), listing=other, **k)
    assert other == first and len(drawn) == 1 and held.swept == 2 * swept
    held.drawn(draws, one, fit, listing=other, **k)
    assert held.swept == 2 * swept


def test_a_window_is_drawn_once_for_the_same_words_and_handed_out_as_the_callers_own():
    held, drawn = Searches(), []
    one = Searches().fitter(shapely.box(0, 0, 90, 120), (0.0,), None)
    fit = one.fit(30.0, 60.0)
    asked = {"width_ft": 30.0, "depth_ft": 60.0, "lane_ft": 0.0, "court_depth_ft": 20.0, "court_beyond_ft": 20.0,
             "street": ((0.0, 0.0, 90.0, 0.0),)}
    listing: list = []
    draw(one, fit, listing=listing, **asked)

    def draws(*a, **k):
        drawn.append(k)
        return draw(*a, **k)

    def ask(where, fit=fit, **more):
        words = {**asked, **more}
        got = held.drawn_at(draws, one, fit, where=where, how=held.how(fit, words), **words)
        assert got == draw(one, fit, where=where, **words).to_json()
        return got

    ask(listing[0])["building"][0][0] = -1.0
    ask(listing[0])
    assert len(drawn) == 1
    for i, other in enumerate((
        lambda: ask(listing[1]),
        lambda: ask(dataclasses.replace(listing[0], left=not listing[0].left)),
        lambda: ask(listing[0], court_depth_ft=21.0),
        lambda: ask(listing[0], fit=dataclasses.replace(fit, across_ft=fit.across_ft + 1)),
    )):
        other()
        assert len(drawn) == i + 2


def test_an_answer_is_kept_for_exactly_its_question_and_no_more_than_a_few(monkeypatch):
    held, asked = Searches(), []

    def ask(kind, key):
        return held.kept(kind, key, lambda: asked.append((kind, key)))

    for kind, key in (("a", 1), ("a", 1), ("b", 1), ("a", 2), ("a", 1)):
        ask(kind, key)  # an answer of None is an answer
    assert asked == [("a", 1), ("b", 1), ("a", 2)]
    monkeypatch.setattr(searches, "KEPT_ANSWERS", 2)
    ask("a", 3)
    ask("a", 1)
    assert asked[3:] == [("a", 3)]  # the one asked longest ago went: 2
    ask("a", 2)
    assert asked[4:] == [("a", 2)]
    assert searches.kept(object(), "a", 1, lambda: "asked") == "asked"


def test_what_a_plan_says_is_asked_again_of_another_plan():
    held, asked = Searches(), []

    class Plan:
        pass

    one, other = Plan(), Plan()
    for plan, key in ((one, 1), (one, 1), (other, 1), (one, 1), (one, 2)):
        held.told(plan, key, lambda: asked.append(1))
    assert len(asked) == 4


def test_the_hose_ground_is_shared_only_for_the_same_lot_and_streets():
    held, lot = Searches(), shapely.box(0, 0, 60, 90)
    street, side = (0.0, 0.0, 60.0, 0.0), (60.0, 0.0, 60.0, 90.0)
    first = held.hose(lot, (street,))
    assert held.hose(shapely.box(0, 0, 60, 90), [street]) is first
    hair = shapely.box(0, 0, 60, math.nextafter(90, 91))
    for other in (held.hose(hair, (street,)), held.hose(lot, (street, side)), Searches().hose(lot, (street,))):
        assert other is not first
    assert held.hose(None, (street,)) is None and held.hose(lot, ()) is None
    for far in range(20):
        held.hose(lot, ((0.0, 0.0, 60.0, float(far)),))
    assert len(held._hose) == searches.KEPT_HOSE


def test_an_outline_handed_out_is_the_callers_own():
    held, ground = Searches(), shapely.union(shapely.box(0, 0, 60, 60), shapely.box(70, 0, 90, 10))
    first = held.outline(ground)
    assert first == outline(ground) and len(first) == 2
    first[0][0][0] = -1.0
    first.pop()
    assert held.outline(ground) == outline(ground)


@pytest.mark.parametrize("copied", [copy.deepcopy, lambda held: pickle.loads(pickle.dumps(held))])
def test_a_copied_lot_starts_with_nothing_held(copied):
    held = Searches()
    one = held.fitter(shapely.box(0, 0, 90, 120), (0.0,), None)
    held.drawn(lambda *_a, **_k: None, one, one.fit(30.0, 60.0), street=())
    other = copied(held)
    assert other is not held and not other._held and not len(other._drawn)
    assert held.fitter(shapely.box(0, 0, 90, 120), (0.0,), None) is one


def test_a_lots_work_is_counted_over_every_screen_of_it_and_stops_the_looking(monkeypatch):
    """FOLLOWUPS 526: 32E05D 01204 was listed for over two hours, screen after screen of it."""
    held = Searches()
    one = held.fitter(shapely.box(0, 0, 90, 120), (0.0,), None)
    fit = one.fit(30.0, 60.0)
    k = {"width_ft": 30.0, "depth_ft": 60.0, "lane_ft": 0.0, "court_depth_ft": 20.0, "court_beyond_ft": 20.0,
         "street": ((0.0, 0.0, 90.0, 0.0),)}
    cells = sum(g.rows * g.cols for g in one.grids)

    assert held.work.done == cells // searches.SEARCH_SHARE  # its ground, searched
    held.work.done = 0
    held.drawn(draw, one, fit, listing=[], **k)
    once = held.work.done
    assert once == searches.LISTING_WORK + cells > searches.LISTING_WORK
    held.drawn(draw, one, fit, listing=[], **k)  # held already: no work
    assert held.work.done == once

    again = held.afresh()
    assert again.work is held.work and not again._drawn and Searches().work is not held.work
    monkeypatch.setattr(searches, "WORK_MAX", once + 1)
    assert not held.spent
    again.drawn(draw, one, fit, listing=[], **k)
    assert held.spent and again.spent and held.work.done == 2 * once
    again.drawn(draw, one, fit, listing=[], across_sweep=True, **k)  # a sweep counts what it measured too
    assert again.swept > 0 and held.work.done == 3 * once + again.swept
    assert pickle.loads(pickle.dumps(held)).work.done == 0
