"""A plan a search moved, read once more without the move (FOLLOWUPS 370, 371)."""

from __future__ import annotations

import dataclasses

import pytest

from flats.ingest import foundation_cap as fc
from flats.ingest import moved_plan, quadfit
from flats.score.flags import Colour
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_passing_plan import _held

pytestmark = pytest.mark.unit

EACH = [frozenset({x}) for x in (moved_plan.FLATTER, moved_plan.FRONT_MAX, moved_plan.HOSE)]
EVERY = frozenset().union(*EACH)


def _by(s, searches):
    return dataclasses.replace(s, moved_by=searches)


def _again(monkeypatch, s, first, stood=None):
    """``foundation_checked`` on ``s``; the whole screen again answers
    ``first``, noting the searches that were off."""
    asked: list[frozenset[str]] = []

    def plain(lot, designs, **kw):
        asked.append(lot.searches_off)
        return [first]

    def foundation(lot, design, s, *, stood, **kw):
        if placed is not None and not asked:
            stood["room"] = placed
        return s

    placed = stood
    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(quadfit, "_foundation_one", foundation)
    monkeypatch.setattr(quadfit.passing_plan, "passing_spot", lambda x, **kw: x)
    (out,) = quadfit.foundation_checked(
        s.lot, [s.design], [s], rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object(),
    )
    return out, asked


@pytest.mark.parametrize("moved_by", [*EACH, EVERY])
def test_a_moved_plan_not_green_is_read_once_more_with_its_movers_off(green, monkeypatch, moved_by) -> None:  # noqa: F811
    """1S124AC00800: RED on its back door's steps at the flatter spot, GREEN
    with that search off. One more screen, whether one search moved it or three."""
    for s in (_red(green), _held(green, fc.NEAR_FLAG)):
        out, asked = _again(monkeypatch, _by(s, moved_by), green)
        assert asked == [moved_by] and out is green


def test_a_placement_for_the_steps_that_was_moved_counts(green, monkeypatch) -> None:  # noqa: F811
    out, asked = _again(monkeypatch, _by(_red(green), EACH[0]), green, stood=_by(green, EACH[2]))
    assert asked == [EACH[0] | EACH[2]] and out is green


def test_the_second_reading_moved_by_another_search_is_not_read_again(green, monkeypatch) -> None:  # noqa: F811
    s = _by(_red(green), EACH[0])
    out, asked = _again(monkeypatch, s, _by(_red(green), EACH[1]))
    assert asked == [EACH[0]] and out is s


def test_a_yellow_without_the_move_waits_beside_the_red(green, monkeypatch) -> None:  # noqa: F811
    """The searches that ask a RED plan alone (the building turned) still run,
    and the YELLOW shows only where none of them finds better."""
    red = _by(_red(green), EVERY)
    held = _held(green, fc.NEAR_FLAG)
    out, asked = _again(monkeypatch, red, held)
    assert asked == [EVERY] and out.signed.colour is Colour.red and out.spare is held
    assert quadfit.spared([out]) == [held]
    kept = dataclasses.replace(red, spare=dataclasses.replace(held))
    out, _ = _again(monkeypatch, kept, held)
    assert out.spare is kept.spare


def test_the_moved_plan_stands_where_the_first_is_no_better(green, monkeypatch) -> None:  # noqa: F811
    held = _held(green, fc.NEAR_FLAG)
    red, moved = _by(_red(green), EVERY), _by(held, EVERY)
    for s, first in ((red, _red(green)), (moved, _red(green)), (moved, held)):
        out, asked = _again(monkeypatch, s, first)
        assert asked == [EVERY] and out is s


def test_a_green_or_unmoved_plan_is_not_read_again(green, monkeypatch) -> None:  # noqa: F811
    for s in (_by(green, EVERY), _red(green), _held(green, fc.NEAR_FLAG)):
        out, asked = _again(monkeypatch, s, green)
        assert asked == [] and out is s


def test_the_searches_are_off_in_both_readings_of_the_lot(green) -> None:  # noqa: F811
    lot = dataclasses.replace(green.lot, second=dataclasses.replace(green.lot, second=None))
    got = moved_plan.without(lot, EACH[2])
    assert got.searches_off == got.second.searches_off == EACH[2]
    assert not lot.searches_off and moved_plan.without(green.lot, EACH[2]).second is None
    assert moved_plan.without(got, EACH[0]).searches_off == EACH[0] | EACH[2]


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


@pytest.mark.parametrize("off", [*EACH, frozenset()])
def test_the_screen_gives_each_search_its_fitter_unless_it_is_off(green, monkeypatch, off) -> None:  # noqa: F811
    """The call sites: the maximum and the hose are still measured with their
    search off, with nothing to stand the plan elsewhere by."""
    from flats.encode.load import load_trusted
    from flats.score import relief, slack
    from flats.tests.test_fire import DESIGN
    from flats.tests.test_flatter import row

    seen: dict[str, set[bool]] = {moved_plan.FRONT_MAX: set(), moved_plan.HOSE: set()}
    front, fire = quadfit.front_max_checked, quadfit.fire_checked

    def front_seen(s, fitter, **kw):
        seen[moved_plan.FRONT_MAX].add(fitter is not None)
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
