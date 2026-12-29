"""Steps beside a car park given room to turn are asked every way it can stand
before the lot is RED (FOLLOWUPS 585)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from flats.designs.model import StairRoom  # noqa: E402
from flats.foundation import settings as foundation_settings  # noqa: E402
from flats.foundation.frame import frame  # noqa: E402
from flats.ingest import court_mouth, quadfit as q, side_drive  # noqa: E402
from flats.ingest import foundation_cap as fc  # noqa: E402
from flats.score import drive_mouth as dm  # noqa: E402
from flats.score import paper  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.drive_mouth import Drive  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.score.turns import Fix, Shape  # noqa: E402
from flats.tests.test_side_court_turns import pod4, rules  # noqa: E402
from flats.tests.test_stair_room import _door, green  # noqa: E402,F401  (fixture)

pytestmark = pytest.mark.unit

WIDER, DEAD = Fix(aisle_ft=7.0), Fix(dead_end_ft=14.0)
#: An end-on building 25 across and 80 deep, its street along the west (x = 0),
#: and the court beside it: 36 ft of row, 14 of dead end.
RING = [[10.0, 0.0], [90.0, 0.0], [90.0, 25.0], [10.0, 25.0]]
COURT = [[10.0, 25.0], [60.0, 25.0], [60.0, 68.0], [10.0, 68.0]]
#: The drive with the aisle outside the stalls (y 48 to 68), and with the
#: aisle by the building (y 30 to 50): each widening to the aisle.
OUTSIDE = [[10.0, 48.0], [0.0, 52.0], [0.0, 64.0], [10.0, 68.0]]
INSIDE = [[10.0, 30.0], [0.0, 34.0], [0.0, 46.0], [10.0, 50.0]]


def _needs(by_wall: bool, **over):
    return court_mouth.Needs(**{**dict(
        shape=Shape(4, 9.0, 18.0, 20.0, 0.0, 0.0), pitch_ft=9.0, ends_ft=0.0, fixes=(DEAD,), gap_ft=5.0,
        caps_pct=(None, None, None), side_lines=frozenset(), spare_sqft=9999.0, by_wall=by_wall,
    ), **over})


def _plan(monkeypatch, by_wall: bool = True, **over):
    """A plan whose court beside the building asks for its stalls against it."""
    needs = _needs(by_wall, **over)
    monkeypatch.setattr(dm, "passing", lambda key: (Drive(12.0, 4.0, 10.0),))
    monkeypatch.setattr(court_mouth, "needs", lambda s, gap_ft: needs)
    monkeypatch.setattr(side_drive, "_aisle_reads", lambda s: (5.0, 18.0))
    clear = court_mouth.KeptOff(streets=(), lines=(), yard_ft=0.0)
    monkeypatch.setattr(side_drive, "Site", lambda s: SimpleNamespace(
        mouth=needs, width=12.0, kept_off=clear, every_line=shapely.LineString([(0, -50), (0, 150)])))
    monkeypatch.setattr(side_drive, "side_fed", lambda s: False)
    return SimpleNamespace(
        fit=SimpleNamespace(beside=True), design=SimpleNamespace(stairs=StairRoom(by_wall=by_wall)))


def _drawn(drive=OUTSIDE):
    return {"fits": True, "building": RING, "court": COURT, **({} if drive is None else {side_drive.KEY: drive})}


# --- the ground no car uses --------------------------------------------------


def test_the_car_never_turns_on_the_corner_past_the_row() -> None:
    """What the turning ledger drove on: the aisle, run on past the row, and
    the stalls. The corner past the row beside the stalls is neither."""
    shape = Shape(4, 9.0, 18.0, 20.0, 0.0, 0.0)
    for stall in range(4):
        ground = shape.court(DEAD).ground(stall)
        x0, y0, _, y1 = ground.bounds
        past = ground.intersection(shapely.box(x0, y0, x0 + 14.0, y1))
        # The aisle's 20 ft, and not the stalls' 18 beside them.
        assert x0 == -(36.0 + 14.0) and past.area == pytest.approx(14.0 * 20.0)


def test_the_cars_use_the_aisle_and_the_row_and_leave_the_corner(monkeypatch) -> None:
    got = shapely.Polygon(side_drive.used_court(_plan(monkeypatch), _drawn()))
    assert got.symmetric_difference(shapely.union_all([shapely.box(10, 48, 60, 68), shapely.box(10, 25, 46, 48)])).area < 0.1
    # Fed at its other end, the row and its corner change ends.
    other = [[70.0 - x, y] for x, y in OUTSIDE]
    got = shapely.Polygon(side_drive.used_court(_plan(monkeypatch), _drawn(other)))
    assert got.symmetric_difference(shapely.union_all([shapely.box(10, 48, 60, 68), shapely.box(24, 25, 60, 48)])).area < 0.1
    # None drawn: away from the street, and never GREEN (below).
    assert side_drive.used_court(_plan(monkeypatch), _drawn(None)) is not None


def test_a_court_not_asked_for_so_is_all_its_cars(monkeypatch) -> None:
    assert side_drive.used_court(_plan(monkeypatch, by_wall=False), _drawn()) is None
    # A longer row than the drawing holds, or a drive into the court's side.
    assert side_drive.used_court(_plan(monkeypatch, pitch_ft=12.0), _drawn()) is None
    side = [[30.0, 68.0], [30.0, 90.0], [42.0, 90.0], [42.0, 68.0]]
    assert side_drive.used_court(_plan(monkeypatch), _drawn(side)) is None


def test_steps_in_that_corner_have_room_and_on_the_row_do_not(monkeypatch) -> None:
    fr = frame([*RING, RING[0]], ((0.0, -50.0, 0.0, 150.0),))
    s = foundation_settings.load()

    def hits(court, *x_ft):
        doors = [_door(face, x, 4) for x in x_ft for face in ("front", "back")]
        room = fc.stair_room_of(fr, SimpleNamespace(doors=doors), s, lot=shapely.box(-50, -50, 150, 150), court=court,
                                lane=None, standoff_ft=5.0, beside=True)
        return [h["hits"] for h in room["hits"]]

    used = side_drive.used_court(_plan(monkeypatch), _drawn())
    past, on_row = (45.0, 20.0)
    assert hits(COURT, past) == [fc.COURT] and hits(used, past) == []
    assert hits(COURT, on_row) == [fc.COURT] == hits(used, on_row)


# --- the drive serves the arrangement the steps are read on -------------------


def test_the_drive_is_asked_of_the_stalls_against_the_building_alone(monkeypatch) -> None:
    """1N1W01AC  -03700: its steps passed on the corner beside the stalls, its
    drawn drive ran into an aisle against the building."""
    either = _plan(monkeypatch, by_wall=False)
    assert side_drive.mouth_open(either, _drawn(OUTSIDE)) and side_drive.mouth_open(either, _drawn(INSIDE))
    wall = _plan(monkeypatch)
    assert side_drive.mouth_open(wall, _drawn(OUTSIDE))
    assert not side_drive.mouth_open(wall, _drawn(INSIDE))
    assert not side_drive.mouth_open(wall, _drawn(None))
    # A drive as wide as the aisle serves any place along it, but not only that one.
    assert _needs(False).openings(50.0, 43.0, 20.0) is None and _needs(True).openings(50.0, 43.0, 20.0) == ()
    assert [r.past for r in _needs(True).rows(50.0, 43.0)] == [False]
    assert _needs(False).runs_on(80.0, 43.0) and not _needs(True).runs_on(80.0, 43.0)


def test_only_a_court_with_ground_past_its_row_is_offered(monkeypatch) -> None:
    monkeypatch.setattr(paper, "fixes", lambda shape: (WIDER, DEAD))
    monkeypatch.setattr(dm, "passing", lambda key: ())
    design = pod4()
    assert [c.fix for c in paper.side_courts(design, rules())] == [WIDER, DEAD]
    assert [c.fix for c in paper.side_courts(design.reserving(StairRoom(by_wall=True)), rules())] == [DEAD]


# --- the last thing tried before RED ------------------------------------------

ON_COURT = [{"door": "back door 4", "risers": 4, "run_ft": 6.25, "hits": fc.COURT, "by_ft": 1.25}]
NEED = {"court_ft": 0.0, "flank_ft": 1.25, "lot_ft": 0.0}


def _screened(monkeypatch, green, clears, *, offered=(DEAD,), first=ON_COURT, opens=True):  # noqa: F811
    """:func:`flats.ingest.quadfit.foundation_checked` of a plan with its court
    beside it: steps land as ``first`` says until ``clears(room)``."""
    seen = []

    def left(design):
        room = design.stairs or StairRoom()
        return tuple(f for f in offered if tuple(f) not in room.fixes_tried and (f.dead_end_ft or not room.by_wall))

    def plain(lot, designs, **kw):
        from flats.ingest import passing_plan

        if passing_plan._PASS.get() is None:
            seen.append(designs[0].stairs)
        fixes = left(designs[0])
        fit = dataclasses.replace(green.fit, beside=bool(fixes), column=False, court_fix=fixes[0] if fixes else None)
        return [dataclasses.replace(green, design=designs[0], fit=fit)]

    def cap(s, **kw):
        ok = s.design.stairs is not None and clears(s.design.stairs, s.fit)
        return dataclasses.replace(
            s, foundation={"state": "fits", "stair_room": {"hits": [] if ok else first, "need": NEED}})

    monkeypatch.setattr(q, "_screen_lot_plain", plain)
    monkeypatch.setattr(fc, "checked", cap)
    monkeypatch.setattr(q.step_projections, "rows_for", lambda *a, **k: ())
    monkeypatch.setattr(q, "side_courts", lambda design, *a, **k: tuple(SimpleNamespace(fix=f) for f in left(design)))
    monkeypatch.setattr(side_drive, "used_court", lambda s, *a: [[0, 0], [1, 0], [1, 1]] if s.design.stairs else None)
    monkeypatch.setattr(q, "_mouth_open", lambda s, lot: opens)
    s = dataclasses.replace(green, fit=dataclasses.replace(green.fit, beside=True, column=False, court_fix=offered[0]))
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    (out,) = q.foundation_checked(s.lot, [s.design], [s], **kw)
    return out, seen


def _wall(room, fit):
    return room.by_wall


def test_steps_with_room_only_beside_the_stalls_are_green_on_a_drive_that_serves_them(green, monkeypatch) -> None:  # noqa: F811
    """Six Portland lots of release 38's trial, RED on a corner no car uses."""
    out, seen = _screened(monkeypatch, green, _wall)
    assert out.signed.colour is flag_plan.Colour.green
    assert out.design.stairs.by_wall and out.drawing[q.COURT_USED]
    # Asked last, once the plan as it always stood was RED.
    assert [r.by_wall for r in seen] == [*([False] * (len(seen) - 1)), True]


def test_and_yellow_on_one_that_was_not_found_to(green, monkeypatch) -> None:  # noqa: F811
    out, _ = _screened(monkeypatch, green, _wall, opens=False)
    (out,) = q.spared([out])
    assert out.signed.colour is flag_plan.Colour.yellow and out.design.stairs.by_wall
    assert q.COURT_MOUTH in {f.code for f in out.signed.flags}


def test_a_lot_not_red_on_its_court_is_asked_nothing_more(green, monkeypatch) -> None:  # noqa: F811
    _, seen = _screened(monkeypatch, green, lambda room, fit: True)
    assert seen and not any(r.by_wall for r in seen)
    line = [{**ON_COURT[0], "hits": fc.LOT_LINE}]
    out, seen = _screened(monkeypatch, green, _wall, first=line)
    assert out.signed.colour is flag_plan.Colour.red and not any(r.by_wall for r in seen)
    out, seen = _screened(monkeypatch, green, _wall, offered=(WIDER,))
    assert out.signed.colour is flag_plan.Colour.red and not any(r.by_wall for r in seen)


def test_the_steps_drawn_from_another_end_than_they_were_read_for_hold_the_plan(green, monkeypatch) -> None:  # noqa: F811
    s = dataclasses.replace(
        green, design=green.design.reserving(StairRoom(by_wall=True)), fit=dataclasses.replace(green.fit, beside=True))
    monkeypatch.setattr(q, "_mouth_open", lambda s, lot: True)
    rings = iter([[[0, 0]], [[1, 1]]])
    monkeypatch.setattr(side_drive, "used_court", lambda *a: next(rings))
    assert q._wall_court_shown(s, s).signed.triage is Triage.yellow
    plain = dataclasses.replace(s, design=green.design)
    assert q._wall_court_shown(plain, plain) is plain


def test_the_arrangement_is_kept_wherever_the_plan_is_stood_again(green) -> None:  # noqa: F811
    from flats.ingest import known_plan

    s = dataclasses.replace(
        green, design=green.design.reserving(StairRoom(by_wall=True)),
        foundation={"state": "fits", "stair_room": {"hits": ON_COURT, "need": NEED}})
    s = dataclasses.replace(s, screening=dataclasses.replace(s.screening, fit_slack_ft=9.0))
    assert fc.next_room(s).by_wall and fc.near_room(s).by_wall
    kept = known_plan._room_of({"stair_room": {"kept": StairRoom(by_wall=True).model_dump()}})
    assert kept["by_wall"] is True


# --- every other car park beside the building ---------------------------------

STALLS = Fix(stall_ft=0.5, dead_end_ft=10.0)


def test_the_next_car_park_is_tried_at_the_first_spot_the_building_fits(green, monkeypatch) -> None:  # noqa: F811
    """1S3E01DC  -00800: the aisle 2 ft wider was taken, and its steps had no
    room; the stalls half a foot wider clear them where the building first
    stands, and were only tried with 3 ft kept for the other spot's steps."""
    def clears(room, fit):
        return fit.court_fix == STALLS and not room.flank_ft and not room.by_wall

    out, _ = _screened(monkeypatch, green, clears, offered=(WIDER, STALLS))
    assert out.signed.colour is flag_plan.Colour.green
    assert out.fit.court_fix == STALLS and out.design.stairs.fixes_tried == (tuple(WIDER),)
    assert out.foundation["stair_room"]["fixes_tried"] == [list(WIDER)]


def _capped_loop(monkeypatch, green, low, *, offered=(WIDER, STALLS), before=lambda s: s):  # noqa: F811
    """A lot whose doors stand over the cap but on a court in ``low``."""
    def cap(s, **kw):
        s = dataclasses.replace(s, foundation={"state": "fits", "stair_room": {"hits": [], "need": NEED}})
        if s.fit.court_fix in low:
            return s
        bind = flag_plan.Bind(fc.CHECK, 52.0, 48.0, 4.0)
        over = dataclasses.replace(s.signed, triage=Triage.red, binds=(bind,))
        return dataclasses.replace(s, signed=over, screening=over)

    _screened(monkeypatch, before(green), lambda room, fit: True, offered=offered)  # its fakes, then this cap
    monkeypatch.setattr(fc, "checked", cap)
    s = dataclasses.replace(
        before(green), fit=dataclasses.replace(green.fit, beside=True, column=False, court_fix=offered[0]))
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    (got,) = q.foundation_checked(s.lot, [s.design], [s], **kw)
    return got


def test_doors_over_the_cap_ask_for_the_next_car_park_too(green, monkeypatch) -> None:  # noqa: F811
    """1N3E36BD  -03200: RED on its steps' height beside the first car park."""
    got = _capped_loop(monkeypatch, green, {STALLS})
    assert got.signed.colour is flag_plan.Colour.green and got.fit.court_fix == STALLS
    got = _capped_loop(monkeypatch, green, set())
    assert got.signed.colour is flag_plan.Colour.red and got.spare is None


def test_a_plan_held_before_its_steps_is_held_on_the_next_car_park_for_the_same(green, monkeypatch) -> None:  # noqa: F811
    from flats.tests.test_stair_room import _yellow

    got = _capped_loop(monkeypatch, green, {STALLS}, before=_yellow)
    (got,) = q.spared([got])
    assert got.signed.colour is flag_plan.Colour.yellow and got.fit.court_fix == STALLS


def test_a_past_plans_spot_is_asked_of_every_car_park(green, monkeypatch) -> None:  # noqa: F811
    """1S3E01DC  -00700: asked for where the last release drew it, the first car
    park slid it off that spot and its steps had no room."""
    ring = ((0.0, 0.0), (80.0, 0.0), (80.0, 25.0), (0.0, 25.0), (0.0, 0.0))
    seen: list[StairRoom] = []

    def clears(room, fit):
        seen.append(room)
        return fit.court_fix == STALLS

    for loose in (True, False):
        spot = StairRoom(court_ft=5.0, passes=fc.STAIR_PASSES, spot=ring, spot_any_angle=loose)
        held = dataclasses.replace(green, design=green.design.reserving(spot))
        seen.clear()
        out, _ = _screened(monkeypatch, held, clears, offered=(WIDER, STALLS))
        assert (out.signed.colour is flag_plan.Colour.green) is loose
        assert not loose or (seen[-1].spot == ring and seen[-1].court_ft == 5.0 and seen[-1].fixes_tried == (tuple(WIDER),))
