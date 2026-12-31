"""A GREEN plan its place's window rule would hold is stood where that rule is met
(FOLLOWUPS 598; :mod:`flats.ingest.window_spot`)."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace
from typing import Any

import pytest
import shapely

from flats.ingest import held_plan, quadfit, strip_lines
from flats.ingest import window_check as wc
from flats.ingest import window_spot as ws
from flats.score.flags import Colour
from flats.tests.test_passing_plan import green  # noqa: F401
from flats.tests.test_window_check import CLACK, DESIGNS, EAST, HELD, SOUTH, WIDE, _beside, _flat, _lot, _row, _stands

pytestmark = pytest.mark.unit

#: On the 100 x 120 lot of test_window_check, end on to its south street: no window faces it.
END_ON = [[10, 10], [35, 10], [35, 90], [10, 90], [10, 10]]
YARDS = shapely.box(5, 10, 95, 115)
READ = ws.Reader(HELD, DESIGNS, _flat(), _stands)
LINES = _lot(SOUTH)


@dataclasses.dataclass(frozen=True)
class _Plan:
    """A finished answer, as far as this looks at one."""

    drawing: dict[str, Any]
    signed: Any
    envelope: Any
    foundation: dict[str, Any] | None = None


class _Design:
    def reserving(self, room):
        return SimpleNamespace(stairs=room)


def _plan(ring=END_ON, colour=Colour.green, yards=YARDS):
    return _Plan({"building": ring}, SimpleNamespace(colour=colour), SimpleNamespace(geom=yards))


def _written(s, rule=wc.DOORS_TO_STREET):
    return _row(ring=s.drawing["building"], rule=rule, colour=s.signed.colour.value)


def _there(asked, end=False, colour=Colour.green):
    return _plan([list(p) for p in asked.stairs.spot], colour)


def _checked(s, screen, lines=LINES, read=READ, row=_written, **kw):
    return ws.checked(s, _Design(), lines, read, row, screen, **kw)


def _held(s, lines=LINES):
    return READ.held(_written(s), lines)


def test_a_plan_held_on_its_windows_is_turned_where_they_are_enough() -> None:
    s = _plan()
    assert _held(s) and not _held(_plan(WIDE))
    out = _checked(s, _there)
    assert held_plan.rank(out) == held_plan.GREEN and not _held(out)
    assert out.foundation[ws.KEY] == {"tried": 1, "moved_ft": out.foundation[ws.KEY]["moved_ft"], "turned_deg": 90.0}
    assert YARDS.buffer(0.1).covers(shapely.Polygon(out.drawing["building"]))


def test_only_a_plan_the_whole_screen_calls_green_is_taken() -> None:
    """The spot meets the window rule each time: the steps, court, drive, turning, hose
    and doors are the screen's to say."""
    seen = []

    def screen(asked, end=False, passes=0):
        seen.append(asked)
        return _there(asked, colour=Colour.green if len(seen) == passes else Colour.yellow)

    out = _checked(_plan(), lambda asked, end: screen(asked, passes=4))
    assert held_plan.rank(out) == held_plan.GREEN and len(seen) == 4

    seen.clear()
    s = _plan()
    out = _checked(s, screen)
    assert 0 < len(seen) <= ws.TRIES * 2
    assert out.drawing is s.drawing and out.signed is s.signed and out.foundation[ws.KEY]["tried"] <= ws.TRIES


def test_a_green_the_screen_draws_back_where_its_windows_fail_is_not_taken() -> None:
    """The windows are read of the plan the screen found, not of the spot it was asked for."""
    s = _plan()
    out = _checked(s, lambda *a: _plan())
    assert out.drawing is s.drawing and "moved_ft" not in out.foundation[ws.KEY]


@pytest.mark.parametrize("s", [_plan(WIDE), _plan(colour=Colour.yellow), _plan(colour=Colour.red)])
def test_a_plan_with_window_enough_and_one_not_green_are_left_alone(s) -> None:
    assert _checked(s, lambda *a: pytest.fail("asked")) is s


def test_a_private_lane_beside_the_lot_is_a_street_to_the_spots_too(monkeypatch) -> None:
    """(610) A plan whose end faces such a lane is looked for elsewhere, and no spot the
    lane would hold is taken."""
    def row(s):
        return _row(ring=s.drawing["building"], rule=wc.DOORS_TO_STREET, place=CLACK)

    s = _plan(WIDE)
    assert _checked(s, lambda *a: pytest.fail("asked"), row=row) is s
    monkeypatch.setattr(wc.side_lanes, "load", lambda: {"A  -1": [_beside(lots=5)]})
    assert READ.held(row(s), LINES)
    out = _checked(s, _there, row=row)
    assert out.drawing is s.drawing and out.foundation[ws.KEY]["tried"] == len(ws.spots(row(s), YARDS, LINES, READ))
    assert all(READ.passes(row(_plan([list(p) for p in at.exterior.coords])), LINES) for *_, at, _ in ws.spots(row(s), YARDS, LINES, READ))


def test_a_lot_with_no_terrain_is_left_alone() -> None:
    s = _plan()
    assert ws.reader(None) is None and _checked(s, lambda *a: pytest.fail("asked"), read=None) is s


def test_yards_with_no_room_to_turn_cost_no_screen() -> None:
    s = _plan(yards=shapely.box(5, 10, 40, 115))
    out = _checked(s, lambda *a: pytest.fail("nowhere to look"))
    assert out.drawing is s.drawing and out.foundation[ws.KEY] == {"tried": 0}


def test_ground_that_leaves_too_much_wall_bare_is_no_place_to_look() -> None:
    """Each spot is read on the ground under it, not on the drawn plan's."""
    deep = dataclasses.replace(READ, ground=_flat(40.0))
    out = _checked(_plan(), lambda *a: pytest.fail("no spot passes"), read=deep)
    assert out.foundation[ws.KEY] == {"tried": 0}


def test_home_1_s_end_on_the_street_is_a_place_only_where_the_code_lets_one_door_serve() -> None:
    """No room to turn: end on it stays, and the end-door building's two windows a floor face the street."""
    yards = shapely.box(5, 6, 40, 118)
    row = _written(_plan())
    assert ws.spots(row, yards, LINES, READ) == []
    got = ws.spots(row, yards, LINES, READ, end_door=True)
    assert got and all(end for *_, end in got)
    # It is the building with that door that is screened there, or none is taken.
    told = []
    _checked(_plan(yards=yards), lambda asked, end: told.append(end), end_door=lambda s: True)
    assert told and all(told)


def test_a_spot_whose_drive_takes_the_end_door_s_ground_is_drawn_with_that_door_too() -> None:
    """GREEN there but short still, since the drive lies on the steps of the end door that
    would mend it: the same spot is asked again as the building with that door."""
    told = []

    def screen(asked, end):
        told.append(end)
        return _there(asked) if end else _plan()

    def along(s, ring, end):
        x0, y0, x1, y1 = shapely.Polygon(ring).bounds
        return x1 - x0 > y1 - y0

    out = _checked(_plan(), screen, end_door=lambda s: True, doors=along)
    assert told == [False, False, True] and "moved_ft" in out.foundation[ws.KEY]
    # Never where the code lets no one door serve.
    told.clear()
    assert "moved_ft" not in _checked(_plan(), screen).foundation[ws.KEY] and not any(told)


def test_a_street_behind_is_asked_of_wherever_the_building_stands() -> None:
    """On a lot with streets on two sides the plan has to pass on both of them."""
    both = _lot(SOUTH, EAST)
    for off, turn, there, _ in ws.spots(_written(_plan()), YARDS, both, READ, end_door=True):
        rows = [r for w in (ws.STREET, ws.AWAY, ws.END)
                for r in ws._stood(_written(_plan()), list(there.exterior.coords), w, ws._streets(both, HELD))]
        assert any(READ.passes(r, both) for r in rows), (off, turn)


def test_the_lines_asked_are_both_readings_of_a_doubtful_street() -> None:
    plain, other = _lot(SOUTH), _lot(EAST)
    row = {**plain, strip_lines.OPEN: other}
    assert ws.lines_of(row)[wc.AGAIN]["edges_json"] == other["edges_json"]
    assert wc.AGAIN not in ws.lines_of(plain) and ws.lines_of(plain)["edges_json"] == plain["edges_json"]
    assert wc.read_lines({**plain, strip_lines.OPEN: plain}) is None
    # The worse of the two is the lot's.
    ask = _row(ring=WIDE)
    lines = ws.lines_of(row)
    assert wc.holds(ask, wc.judged(ask, lines, HELD, DESIGNS, _flat(), _stands), HELD)
    assert not wc.holds(ask, wc.judged(ask, plain, HELD, DESIGNS, _flat(), _stands), HELD)


def test_the_batch_asks_each_finished_answer(green, monkeypatch) -> None:  # noqa: F811
    """The row written is the plan found, screened whole for the spot asked."""
    asked = []

    def screen_lot(lot, designs, **kw):
        asked.append(designs[0].stairs)
        return [green]

    monkeypatch.setattr(quadfit, "screen_lot", screen_lot)
    monkeypatch.setattr(quadfit, "lot_from_row", lambda *a: green.lot)
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, terrain: lot)
    monkeypatch.setattr(quadfit, "townhouse_doors", lambda s: 4)
    monkeypatch.setattr(ws, "reader", lambda terrain: SimpleNamespace(
        held=lambda row, lines: True, passes=lambda row, lines: len(asked) > 1))
    monkeypatch.setattr(ws, "spots", lambda *a, **kw: [(4.0, 90.0, shapely.Polygon(green.drawing["building"]), False)])
    monkeypatch.setattr(quadfit, "_WORKER", {
        "rules": type("R", (), {"layers": {}})(), "corridors": {}, "designs": [green.design],
        "policy": None, "relief": None, "step_deg": 1.0})
    (row,) = quadfit._work_chunk([{"TLID": "A  -1", "edges_json": "[]"}])
    assert row["colour"] == "green"
    assert json.loads(row["foundation_cap"])[ws.KEY] == {"tried": 1, "moved_ft": 4.0, "turned_deg": 90.0}
    assert asked[0] is None and asked[-1].spot_any_angle


def test_a_spot_whose_doors_face_where_the_code_does_not_let_them_is_no_place_to_look() -> None:
    """1S3E06CA  -08800: twelve whole screens of spots its windows passed and its doors did not."""
    asked = []

    def doors(s, ring, end):
        asked.append(end)
        return False

    out = _checked(_plan(), lambda *a: pytest.fail("its doors face no street"), doors=doors)
    assert asked and out.foundation[ws.KEY] == {"tried": 0}


def test_the_looking_stops_when_the_lot_has_had_its_share() -> None:
    seen = []

    def screen(asked, end):
        seen.append(asked)
        return _there(asked, colour=Colour.yellow)

    out = _checked(_plan(), screen, spent=lambda: len(seen) >= 2)
    assert len(seen) == 2 and out.foundation[ws.KEY] == {"tried": 1, "spent": True}


def test_the_doors_are_read_on_the_building_where_it_would_stand(green) -> None:  # noqa: F811
    """As :func:`quadfit.drawn_door_turned` reads a drawn plan, whatever street the plan's front was."""
    seen = []

    def turned(s, plan):
        seen.append((s.front_deg, plan["building"][0], plan["court"]))
        return plan["building"][0][0] > 50

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(quadfit, "drawn_door_turned", turned)
        assert quadfit.doors_allowed_at(green, [(10, 0), (20, 0)], False)
        assert not quadfit.doors_allowed_at(green, [(60, 0), (70, 0)], False)
        mp.setattr(quadfit.end_door, "wall_of", lambda s, plan: None)
        assert not quadfit.doors_allowed_at(green, [(10, 0), (20, 0)], True)
    assert seen == [(None, [10.0, 0.0], None), (None, [60.0, 0.0], None)]
