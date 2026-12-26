"""A plan a search moved, read once more without the move (FOLLOWUPS 370, 371)."""

from __future__ import annotations

import dataclasses

import pytest

from flats.ingest import foundation_cap as fc
from flats.ingest import moved_plan, quadfit
from flats.score.flags import Colour
from flats.tests.test_door_spot import _first_plan_loop
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_passing_plan import _held

pytestmark = pytest.mark.unit

EACH = [frozenset({x}) for x in (moved_plan.FLATTER, moved_plan.MAX_FRONT, moved_plan.HOSE)]
EVERY = frozenset().union(*EACH)


def _by(s, searches):
    return dataclasses.replace(s, moved_by=searches)


def _again(s, first):
    """The lot's whole screen answering ``s``, and ``first`` where asked again,
    noting the searches that were off."""
    asked: list[frozenset[str]] = []

    def screen(lot, designs):
        asked.append(lot.searches_off)
        return [first if len(asked) > 1 else s]

    (out,) = moved_plan.settled(s.lot, [s.design], screen)
    assert asked.pop(0) == frozenset()
    return out, asked


@pytest.mark.parametrize("moved_by", [*EACH, EVERY])
def test_a_moved_plan_not_green_is_screened_once_more_with_its_movers_off(green, moved_by) -> None:  # noqa: F811
    """1S124AC00800: RED on its back door's steps at the flatter spot, GREEN
    with that search off. One more screen, whether one search moved it or three."""
    for s in (_red(green), _held(green, fc.NEAR_FLAG)):
        out, asked = _again(_by(s, moved_by), green)
        assert asked == [moved_by] and out is green


def test_the_second_answer_moved_by_another_search_is_not_screened_again(green) -> None:  # noqa: F811
    s = _by(_red(green), EACH[0])
    out, asked = _again(s, _by(_red(green), EACH[1]))
    assert asked == [EACH[0]] and out is s


def test_the_better_colour_is_kept_and_the_moved_plan_on_a_tie(green) -> None:  # noqa: F811
    held = _held(green, fc.NEAR_FLAG)
    red, moved = _by(_red(green), EVERY), _by(held, EVERY)
    for s, first, want in ((red, held, held), (red, _red(green), red), (moved, _red(green), moved), (moved, held, moved)):
        out, asked = _again(s, first)
        assert asked[0] == EVERY and out is want
        # RED both ways, and the hose's search in it: one look more (538).
        assert asked[1:] == ([frozenset({moved_plan.KEEP_REACHED})] if want is red else [])


@pytest.mark.parametrize("last, colour", [("held", Colour.yellow), ("red", Colour.red)])
def test_a_lot_red_with_the_hose_search_on_and_off_is_read_once_keeping_what_it_reached(green, last, colour) -> None:  # noqa: F811
    """Portland 1S2E20AB  -08000 (FOLLOWUPS 538): one reading of the lot needs
    the hose's search, and on the other it moves a plan the hose reaches with a
    question open to one it misses."""
    red = _by(_red(green), EACH[2])
    answers = {frozenset(): red, EACH[2]: _red(green), frozenset({moved_plan.KEEP_REACHED}): (
        _held(green, fc.NEAR_FLAG) if last == "held" else _red(green)
    )}
    asked: list[frozenset[str]] = []

    def screen(lot, designs):
        asked.append(lot.searches_off)
        return [answers[lot.searches_off]]

    (out,) = moved_plan.settled(red.lot, [red.design], screen)
    assert asked == list(answers) and out.signed.colour is colour
    assert out is red or colour is Colour.yellow


def test_a_plan_the_hose_reached_is_kept_over_a_miss_only_on_that_look(green) -> None:  # noqa: F811
    here = dataclasses.replace(_held(green, fc.NEAR_FLAG), drawing={"building": [[0, 0]]})
    over = {"building": [[0, 5]]}
    miss, better = (dataclasses.replace(x, drawing=over) for x in (_red(green), green))
    look = moved_plan.without(here.lot, frozenset({moved_plan.KEEP_REACHED}))
    missed = dataclasses.replace(_red(here), drawing=here.drawing)
    check = missed.signed.binds[0].check

    def got(moved, lot, there=here, search=moved_plan.HOSE, failed=check):
        return moved_plan.searched(here, lot, search, "fitter", lambda f: there if f is None else moved, failed)

    assert got(miss, look) is here
    assert got(miss, here.lot).drawing == over  # as before, on every other look
    assert got(better, look).drawing == over  # a move that passes is taken
    assert got(miss, look, there=missed) is miss  # it misses where it stood too: the shorter miss


def test_a_green_or_unmoved_plan_is_not_screened_again(green) -> None:  # noqa: F811
    for s in (_by(green, EVERY), _red(green), _held(green, fc.NEAR_FLAG)):
        out, asked = _again(s, green)
        assert asked == [] and out is s


def test_only_the_design_whose_plan_was_moved_is_screened_again(green) -> None:  # noqa: F811
    moved, still = _by(_red(green), EACH[1]), _red(green)
    asked: list[list[object]] = []

    def screen(lot, designs):
        asked.append(list(designs))
        return [moved, still] if len(asked) == 1 else [green]

    assert moved_plan.settled(green.lot, ["a", "b"], screen) == [green, still]
    assert asked == [["a", "b"], [moved.design]]


def test_a_lot_is_screened_through_the_second_look(green, monkeypatch) -> None:  # noqa: F811
    """The row the screen writes is the second look's where it is the better."""
    asked: list[frozenset[str]] = []

    def screen(lot, designs, **kw):
        asked.append(lot.searches_off)
        return [green if lot.searches_off else _by(_red(green), EACH[1])]

    monkeypatch.setattr(quadfit, "screen_lot", screen)
    monkeypatch.setattr(quadfit, "lot_from_row", lambda *a: green.lot)
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, terrain: lot)
    monkeypatch.setattr(quadfit, "row_for", lambda s: s)
    keys = ("designs", "policy", "relief", "step_deg", "corridors")
    monkeypatch.setattr(quadfit, "_WORKER", {**dict.fromkeys(keys), "designs": [green.design], "rules": green.lot})
    monkeypatch.setattr(type(green.lot), "layers", None, raising=False)
    assert quadfit._work_chunk([{}]) == [green]
    assert asked == [frozenset(), EACH[1]]


def test_the_searches_are_off_in_both_readings_of_the_lot(green) -> None:  # noqa: F811
    lot = dataclasses.replace(green.lot, second=dataclasses.replace(green.lot, second=None))
    got = moved_plan.without(lot, EACH[2])
    assert got.searches_off == got.second.searches_off == EACH[2]
    assert not lot.searches_off and moved_plan.without(green.lot, EACH[2]).second is None
    assert moved_plan.without(got, EACH[0]).searches_off == EACH[0] | EACH[2]
    assert len({id(x.searches) for x in (lot, got, got.second)}) == 3 and not got.searches.sought


def test_a_search_marks_the_plan_it_draws_elsewhere_and_only_measures_when_off(green) -> None:  # noqa: F811
    here = {"building": [[0, 0]], "lane": None, "court": [[1, 1]], "fits": True}
    s = dataclasses.replace(green, drawing=here)
    fitters: list[object] = []

    def read(to):
        def f(fitter):
            fitters.append(fitter)
            return dataclasses.replace(s, drawing=to)
        return f

    def got(to, lot=s.lot):
        return moved_plan.searched(s, lot, moved_plan.HOSE, "fitter", read(to)).moved_by

    assert got(dict(here)) == got(dict(here, note=1)) == frozenset()
    assert got(dict(here, building=[[0, 5]])) == got(dict(here, court=[[1, 5]])) == {moved_plan.HOSE}
    assert fitters == ["fitter"] * 4
    assert got(here, moved_plan.without(s.lot, EACH[2])) == frozenset() and fitters[-1] is None
    assert got(here, moved_plan.without(s.lot, EACH[0])) == frozenset() and fitters[-1] == "fitter"


def test_a_plan_the_search_took_off_a_measured_miss_is_not_marked(green) -> None:  # noqa: F811
    """RED on the hose where it first stood: the lot screened without the move
    is RED on it again, so the second look is not worth its time. A first plan
    whose hose is only a question is still looked at."""
    s = dataclasses.replace(green, drawing={"building": [[0, 0]]})
    moved = dataclasses.replace(s, drawing={"building": [[0, 5]]})
    missed = dataclasses.replace(_red(s), drawing=s.drawing)
    check = missed.signed.binds[0].check

    def got(here, failed):
        return moved_plan.searched(
            s, s.lot, moved_plan.HOSE, "fitter", lambda f: here if f is None else moved, failed,
        ).moved_by

    assert got(missed, check) == frozenset()
    assert got(missed, "another_check") == got(missed, None) == got(s, check) == {moved_plan.HOSE}


def test_an_unmoved_answer_is_screened_again_where_a_plan_it_was_chosen_from_moved(green, monkeypatch) -> None:  # noqa: F811
    """1N2E19AA  -11200: the answer kept stands where it was first drawn, from a
    pass where nothing moved, but plans another pass compared had been moved,
    and with those searches off the lot is GREEN."""
    held = _held(green, fc.NEAR_FLAG)
    asked: list[frozenset[str]] = []

    def screen(lot, designs):
        asked.append(lot.searches_off)
        if lot.searches_off:
            return [green]
        _first_plan_loop(monkeypatch, _by(dataclasses.replace(held, lot=lot), EACH[1]), held, stood=_by(held, EACH[0]))
        return [held]

    assert moved_plan.settled(held.lot, [held.design], screen) == [green]
    assert asked == [frozenset(), EACH[0] | EACH[1]]


@pytest.mark.parametrize("off", [*EACH, frozenset()])
def test_the_screen_gives_each_search_its_fitter_unless_it_is_off(green, monkeypatch, off) -> None:  # noqa: F811
    """The call sites: the maximum and the hose are still measured with their
    search off, with nothing to stand the plan elsewhere by."""
    from flats.encode.load import load_trusted
    from flats.score import relief, slack
    from flats.tests.test_fire import DESIGN
    from flats.tests.test_flatter import row

    seen: dict[str, set[bool]] = {moved_plan.MAX_FRONT: set(), moved_plan.HOSE: set()}
    front, fire = quadfit.front_max_checked, quadfit.fire_checked

    def front_seen(s, fitter, **kw):
        seen[moved_plan.MAX_FRONT].add(fitter is not None)
        return front(s, fitter, **kw)

    def fire_seen(s, lot, roads, *, fitter=None, **kw):
        seen[moved_plan.HOSE].add(fitter is not None)
        return fire(s, lot, roads, fitter=fitter, **kw)

    monkeypatch.setattr(quadfit, "front_max_checked", front_seen)
    monkeypatch.setattr(quadfit, "fire_checked", fire_seen)
    corpus = load_trusted(strict=False).rules
    lot = moved_plan.without(quadfit.lot_from_row(row(), corpus.layers), off)
    quadfit._screen_lot_plain(
        lot, [DESIGN], rules=corpus, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0,
    )
    for name, got in seen.items():
        assert (True in got) == (name not in off), (name, got)


def test_a_lot_that_has_had_its_searching_is_looked_at_no_more(green, monkeypatch) -> None:  # noqa: F811
    """FOLLOWUPS 526: the plan it stood with by then is the answer, and a search cut short says so."""
    from flats.fit import searches
    from flats.ingest import all_holds, wall_openings

    def lot(done):
        got = dataclasses.replace(green.lot, searches=searches.Searches())
        got.searches.work.done = done
        return got

    s = _by(_red(green), EVERY)
    for done, asks in ((searches.WORK_MAX - 1, [EVERY]), (searches.WORK_MAX, [])):
        out, asked = _again(dataclasses.replace(s, lot=lot(done)), green)
        assert asked == asks and (out is green) == bool(asks)
    spent = dataclasses.replace(green, lot=lot(searches.WORK_MAX))
    assert all_holds.spent(spent.lot) and moved_plan.without(spent.lot, EVERY).searches.spent
    monkeypatch.setattr(wall_openings, "_stood_listed", lambda *_a, **_k: pytest.fail("listed"))
    seen: list = []
    assert wall_openings.stood_elsewhere(
        spent, spent.lot, None, None, lambda *_: True, rules=None, policy=None, relief=None, step_deg=1.0,
        roads=None, seen=seen,
    ) is None and seen == [None]
