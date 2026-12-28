"""The last tries for the steps' room beside the searches that follow them
(rel21: red-leftovers' half foot and slide, ``_foundation_one``;
placement-search's side-street spots and turned building; rel20's other alley
plan and strip read again).

* a YELLOW the last tries find is kept beside the RED
  (:attr:`flats.ingest.quadfit.Screened.spare`), so every search that asks a
  RED plan alone still runs, and the better colour wins;
* it stands where they find nothing (:func:`flats.ingest.quadfit.spared`);
* a GREEN they find stands at once;
* one placement is screened once, whatever step rows it is read by;
* a plan stood on a spot read door by door is not searched for another.
"""

from __future__ import annotations

import dataclasses

import pytest
import shapely

from flats.designs.model import StairRoom
from flats.foundation import cap as caps
from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan as pp
from flats.ingest import quadfit as q
from flats.ingest import stair_slide, turned
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.screen import Triage
from flats.tests.test_passing_plan import HERE, THERE, _held, _moving
from flats.tests.test_passing_plan import green  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit

KW = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None)
HIT = {"door": "back door 2", "risers": 4, "run_ft": 6.0, "hits": fc.COURT, "by_ft": 0.4}
NEED = {"court_ft": 6.25, "flank_ft": 0.0, "lot_ft": 0.0}


def _red(s, check=fc.STAIR_CHECK):
    v = dataclasses.replace(s.signed, triage=Triage.red, binds=(flag_plan.Bind(check, 2.0, 1.0, 1.0),), reasons=(check,))
    return dataclasses.replace(s, signed=v, screening=v)


def _codes(s):
    return {f.code for f in s.signed.flags}


@pytest.fixture
def steps(green, monkeypatch):  # noqa: F811
    """The room search with steps that land until half a foot less is kept,
    the plan there reading ``at``; the placements screened."""

    def run(at, *, rows=()):
        seen = []

        def plain(lot, designs, **kw):
            kept = designs[0].stairs
            seen.append(kept)
            return [dataclasses.replace(at if kept is not None and kept.short_ft else green, design=designs[0])]

        def cap(s, **kw):
            kept = s.design.stairs
            hits = [] if kept is not None and kept.short_ft else [HIT]
            return dataclasses.replace(s, foundation={"state": caps.FITS, "stair_room": {"hits": hits, "need": NEED}})

        monkeypatch.setattr(q, "_screen_lot_plain", plain)
        monkeypatch.setattr(q, "cap_inputs", lambda s: {})
        monkeypatch.setattr(fc, "checked", cap)
        monkeypatch.setattr(q.step_projections, "rows_for", lambda *a, **k: rows)
        monkeypatch.setattr(q, "stair_judged", lambda *a, **k: False)
        (out,) = q.foundation_checked(green.lot, [green.design], [green], terrain=object(), **KW)
        return out, seen

    return run


def test_a_yellow_last_try_is_kept_beside_the_red(green, steps) -> None:  # noqa: F811
    out, seen = steps(_held(green, "MEASURE-COURT-TURNS", reason="COURT_TURNS"))
    assert out.signed.colour is Colour.red and fc.STAIR_ROOM in out.signed.reasons
    assert out.spare.signed.colour is Colour.yellow and out.spare.design.stairs.short_ft == 0.5
    assert [r.short_ft for r in seen] == [0.0, 0.5]
    assert q.spared([out]) == [out.spare]


def test_a_green_last_try_stands_at_once(green, steps) -> None:  # noqa: F811
    out, _ = steps(green)
    assert out.signed.colour is Colour.green and out.spare is None


def test_a_red_on_its_steps_alone_is_told_whatever_is_kept_over_it(green, steps) -> None:  # noqa: F811
    """The floor may be set lower for it (FOLLOWUPS 526: 1N1E09BC  -11600's
    parallel court gave way to the 90-degree court's RED, and was never asked)."""
    told = green.lot.searches.work.on_steps
    told.clear()
    steps(green)
    assert told == {}
    steps(_red(green, "fire_access_ft"))
    assert told == {green.design.id: {green.fit.angle_deg}}
    told.clear()


def test_a_red_last_try_is_nothing(green, steps) -> None:  # noqa: F811
    out, _ = steps(_red(green, "fire_access_ft"))
    assert out.signed.colour is Colour.red and out.spare is None
    assert q.spared([out]) == [out]


def test_one_placement_is_screened_once_for_every_reading_of_the_rows(green, steps) -> None:  # noqa: F811
    """The whole-yards reading asks for the same strips: they were stood."""
    out, seen = steps(_held(green, "MEASURE-COURT-TURNS", reason="COURT_TURNS"), rows=("a row",))
    assert len(seen) == len(set(seen)) == 2
    assert out.spare.signed.colour is Colour.yellow


def test_strips_on_the_yards_are_stood_again_for_each_reading(green, steps, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setitem(NEED, "lot_ft", 3.0)
    monkeypatch.setitem(NEED, fc.YARD_RISERS, 2)
    _, seen = steps(_held(green, "MEASURE-COURT-TURNS", reason="COURT_TURNS"), rows=("a row",))
    assert len(seen) == 4 and len(set(seen)) == 2


def test_the_answers_are_spared_only_where_still_red_and_better(green) -> None:  # noqa: F811
    yellow, red = _held(green, fc.NEAR_FLAG), _red(green)
    with_spare = dataclasses.replace(red, spare=yellow)
    for s, want in (
        (with_spare, yellow),
        (dataclasses.replace(red, spare=_red(green, "fire_access_ft")), None),
        (dataclasses.replace(green, spare=yellow), None),
        (red, None),
    ):
        (got,) = q.spared([s])
        assert got is (want or s)


def _turned_to(monkeypatch, alt):
    """The whole screen of a lot whose plan is RED with a YELLOW spare, the
    building turned the other way round answering ``alt``."""
    monkeypatch.setattr(turned, "worth_turning", lambda s: turned.Orientation.depth_facing if q._red(s) else None)
    monkeypatch.setattr(turned, "turned_kept", lambda plan, a, way, lot: a if not q._red(a) else plan)
    monkeypatch.setattr(q, "_screen_lot_plain", lambda lot, designs, **kw: [alt])


def test_a_green_found_later_wins_over_the_yellow_spare(green, monkeypatch) -> None:  # noqa: F811
    yellow = _held(green, fc.NEAR_FLAG)
    red = dataclasses.replace(_red(green), spare=yellow)
    there = dataclasses.replace(green, drawing=THERE)
    monkeypatch.setattr(q.climb, "read", lambda *a, **k: q.climb.Climb(0.0, 0.0, 0.0))  # a stand-in lot, no ground
    monkeypatch.setattr(q.ground_close, "noted", lambda s, *a: s)
    monkeypatch.setattr(q.lane_in_line, "checked", lambda lot, designs, got, **k: got)  # no rules to read a drive from
    for alt, want in ((there, there), (_red(green, "fire_access_ft"), yellow)):
        _turned_to(monkeypatch, alt)
        monkeypatch.setattr(
            q, "_screen_lot_full",
            lambda lot, designs, **kw: [alt if turned.orientation_held() is not None else red],  # noqa: B023
        )
        (out,) = q.screen_lot(green.lot, [green.design], terrain=object(), **KW)
        assert out is want


def test_the_alleys_other_plan_is_still_tried(green, monkeypatch) -> None:  # noqa: F811
    """rel20's rows on the alley: a column RED on its steps goes on to the
    next kind whatever the last tries found beside it."""
    red = dataclasses.replace(_red(green), spare=_held(green, fc.NEAR_FLAG))
    got = q.alley_next_checked([green.design], [red], (q.ALLEY_ENDWISE,), again=lambda some: [green])
    assert got == [green]


def test_a_spare_held_on_its_doors_is_searched_by_the_rows_it_was_read_by(green, steps, monkeypatch) -> None:  # noqa: F811
    asked = []

    def passing(s, *, again, cap, worse=None, bare=None):
        asked.append((s.signed.colour, q._STEP_ROWS.get()))
        return green if s.signed.colour is Colour.yellow else s

    monkeypatch.setattr(pp, "passing_spot", passing)
    out, _ = steps(_held(green, fc.NEAR_FLAG))
    assert asked == [(Colour.red, "objective"), (Colour.yellow, "objective")]
    assert out.signed.colour is Colour.green


def test_a_plan_stood_on_its_own_spot_is_not_moved_again(green) -> None:  # noqa: F811
    ring = tuple((float(x), float(y)) for x, y in HERE["building"])
    first = _held(green, fc.NEAR_FLAG)
    there = dataclasses.replace(green, drawing=THERE)
    pinned = dataclasses.replace(first, design=first.design.reserving(StairRoom(spot=ring)))
    assert pp.may_clear(pinned)
    assert pp.passing_spot(pinned, again=_moving(there), cap=lambda x: x) is pinned
    assert pp.passing_spot(first, again=_moving(there), cap=lambda x: x).signed.colour is Colour.green


def test_a_plan_whose_drive_is_proven_at_its_spot_is_not_slid(green) -> None:  # noqa: F811
    room = [[0, 0], [80, 0], [80, 64], [0, 64], [0, 0]]
    fit = dataclasses.replace(green.fit, column=True)
    env = dataclasses.replace(green.envelope, geom=shapely.box(-3, 0, 83, 68))
    s = dataclasses.replace(green, fit=fit, envelope=env, drawing={**HERE, "room": room})
    assert stair_slide._slides(s)
    assert not stair_slide._slides(dataclasses.replace(s, drawing={**s.drawing, "drive": room}))
