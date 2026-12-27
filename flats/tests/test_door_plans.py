"""A building held on its townhouses' doors is stood where they face a street
(:mod:`flats.ingest.door_plans`)."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely

from flats.ingest import door_plans, held_plan, quadfit
from flats.score import flags as flag_plan
from flats.score.screen import Triage
from flats.tests.test_known_plan import green  # noqa: F401
from flats.tests.test_townhouse_lots import _only_townhouses

FLAG = quadfit.HOME_DOOR_FLAG
#: The street in front of the first of the four homes only, as drawn.
STREET = (-50.0, 0.0, 35.0, 0.0)


class _Asked:
    """A design, and the places it was asked for."""

    key = "pod"

    def reserving(self, room):
        return SimpleNamespace(stairs=room)


def _held(yards=(-50.0, 90.0, 150.0, 160.0)):
    s = _only_townhouses([STREET])
    made = dataclasses.make_dataclass("Placed", [*vars(s), "envelope", "foundation"], frozen=True)
    placed = made(**vars(s), envelope=SimpleNamespace(geom=shapely.box(*yards)), foundation=None)
    held = quadfit.home_doors_checked(placed)
    assert held.signed.colour is flag_plan.Colour.yellow
    return placed, held


def _near(placed, asked):
    """How far each way of the spot it was asked for with."""
    return (shapely.Polygon(asked.stairs.spot).length - shapely.Polygon(placed.drawing["building"]).length) / 8


def _there(placed, asked):
    """The plan the screen finds where it was asked for, its late check on."""
    near = _near(placed, asked)
    ring = [list(p) for p in shapely.Polygon(asked.stairs.spot).buffer(-near, join_style="mitre").exterior.coords]
    return quadfit.home_doors_checked(dataclasses.replace(placed, drawing={**placed.drawing, "building": ring}))


def _tried(held, screen):
    return door_plans.tried(held, _Asked(), FLAG, [STREET], quadfit.townhouse_doors, quadfit.TOWNHOUSE_HOMES, screen)


def test_the_building_is_stood_where_every_door_faces_the_street() -> None:
    placed, held = _held()
    out = _tried(held, lambda asked: _there(placed, asked))
    assert flag_plan.shown_green(out) and quadfit.townhouse_doors(out) == 4
    note = out.foundation[door_plans.KEY]
    assert note["tried"] == 1 and note["moved_ft"] > 0


def test_a_place_that_fails_any_other_rule_is_passed_over() -> None:
    """GREEN is the whole screen's word on that plan, not the doors' alone."""
    placed, held = _held()
    held = dataclasses.replace(held, forms=None)
    seen = []

    def screen(asked, passes=3):
        seen.append(shapely.Polygon(asked.stairs.spot).centroid)
        got = _there(placed, asked)
        if len(seen) == passes:
            return got
        # GREEN on the plain view alone is not the map's GREEN.
        short = dataclasses.replace(got.signed, triage=Triage.yellow)
        return dataclasses.replace(got, signed=short)

    out = _tried(held, screen)
    # Two looks at each spot: on it, then loosely about it.
    assert flag_plan.shown_green(out) and out.foundation[door_plans.KEY]["tried"] == 2
    assert seen[0].distance(seen[1]) < 1e-6 and seen[0].distance(seen[2]) > door_plans.APART_FT

    seen.clear()
    out = _tried(held, lambda asked: screen(asked, passes=0))
    assert 2 < len(seen) <= door_plans.TRIES * len(door_plans.NEAR_FT)
    assert out.signed is held.signed and out.drawing is held.drawing


def test_the_spot_itself_is_tried_before_the_ground_about_it() -> None:
    """Asked for loosely, the screen can put the building back where its doors
    failed (22E28CA00702: GREEN on the spot, YELLOW within 2 ft of it)."""
    placed, held = _held()
    nears = []

    def screen(asked):
        nears.append(round(_near(placed, asked), 3))
        return _there(placed, asked) if nears[-1] == 0.0 else held

    out = _tried(held, screen)
    assert nears == [0.0] and flag_plan.shown_green(out)

    nears.clear()
    out = _tried(held, lambda asked: held if _near(placed, asked) < 1e-6 else _there(placed, asked))
    assert flag_plan.shown_green(out)


def test_a_building_held_only_as_drawn_is_tried_where_the_doors_do_not_face() -> None:
    """The doors bind the townhouses: a lot may work as one apartment building
    a few feet over (1N119DB03600). Asked only where that building misses
    nothing as drawn, and never before the spots the doors face."""
    placed, held = _held(yards=(-1.0, 95.0, 140.0, 130.0))  # no room west, where the street is
    apartment = {"colour": "yellow", "binds": []}
    for forms, looks in (({"apartment": {**apartment, "binds": ["fit_ft"]}}, 0), ({"apartment": apartment}, 2)):
        asked = []

        def screen(design, asked=asked):
            asked.append(design)
            got = _there(placed, design)
            return dataclasses.replace(got, signed=placed.signed) if len(asked) == 2 else got

        out = _tried(dataclasses.replace(held, forms=forms), screen)
        assert len(asked) == looks and (held_plan.rank(out) == held_plan.GREEN) is bool(looks)


def test_yards_with_no_such_place_cost_no_screen() -> None:
    _, held = _held(yards=(-1.0, 95.0, 82.0, 130.0))
    held = dataclasses.replace(held, forms=None)
    out = _tried(held, lambda asked: pytest.fail("nowhere to look"))
    assert out.signed is held.signed and out.foundation[door_plans.KEY] == {"tried": 0}


def test_a_lot_the_doors_do_not_hold_is_not_asked() -> None:
    placed, _ = _held()
    assert _tried(placed, lambda asked: pytest.fail("asked")) is placed


def test_the_building_is_turned_square_and_along_each_long_street() -> None:
    ring = [(0, 0), (80, 0), (80, 25), (0, 25), (0, 0)]
    turns = door_plans._turns(ring, [(0, 0, 100, 0), (0, 0, 60, 60), (100, 100, 40, 40), (0, 0, 5, 9)])
    assert turns == pytest.approx([0.0, 90.0, 45.0])


def test_the_batch_screens_the_other_places(green, monkeypatch) -> None:  # noqa: F811
    """The row is the plan found there, the late checks run on it too."""
    held = dataclasses.replace(green, signed=_yellow(green.signed), screening=_yellow(green.screening))
    asked = []

    def screen_lot(lot, designs, **kw):
        asked.append(designs[0].stairs)
        return [green if designs[0].stairs is not None else held]

    monkeypatch.setattr(quadfit, "screen_lot", screen_lot)
    monkeypatch.setattr(quadfit, "lot_from_row", lambda *a: green.lot)
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, terrain: lot)
    monkeypatch.setattr(quadfit, "townhouse_doors", lambda s: 4)
    monkeypatch.setattr(quadfit, "_WORKER", {
        "rules": type("R", (), {"layers": {}})(), "corridors": {}, "designs": [green.design],
        "policy": None, "relief": None, "step_deg": 1.0})
    monkeypatch.setattr(door_plans, "spots", lambda *a: [(4.0, 90.0, shapely.Polygon(green.drawing["building"]))])
    row = quadfit._work_chunk([{}])[0]
    assert row["colour"] == "green" and json.loads(row["foundation_cap"])[door_plans.KEY] == {"tried": 1, "moved_ft": 4.0, "turned_deg": 90.0}
    assert asked[0] is None and asked[-1].spot_any_angle


def _yellow(view):
    flag = flag_plan.Flag(FLAG, flag_plan.LOT, quadfit.HOME_DOOR_REASON, source="one door")
    return dataclasses.replace(view, triage=Triage.yellow, flags=(*view.flags, flag), reasons=(*view.reasons, quadfit.HOME_DOOR_REASON))


@pytest.mark.parametrize("held", [False, True])
def test_a_lot_with_no_measured_line_is_screened_and_never_green(green, monkeypatch, held) -> None:  # noqa: F811
    """Release 35's first scan stopped on 12E31AB18300, 1S3E11BD  -02400 and
    31E32DD02000: no lot line, so no street for the doors."""
    s = dataclasses.replace(green, lot=dataclasses.replace(green.lot, edges=None))
    if held:  # on its doors already: there is no street to turn the building to
        s = dataclasses.replace(s, signed=_yellow(s.signed), screening=_yellow(s.screening))
    monkeypatch.setattr(quadfit, "screen_lot", lambda lot, designs, **kw: [s])
    monkeypatch.setattr(quadfit, "lot_from_row", lambda *a: s.lot)
    monkeypatch.setattr(quadfit, "with_steep", lambda lot, terrain: lot)
    monkeypatch.setattr(quadfit, "_WORKER", {
        "rules": type("R", (), {"layers": {}})(), "corridors": {}, "designs": [s.design],
        "policy": None, "relief": None, "step_deg": 1.0})
    row = quadfit._work_chunk([{}])[0]
    said = [f for f in json.loads(row["flags"]) if f["code"] == quadfit.NO_LINES_FLAG]
    assert row["colour"] == "yellow"
    assert [f["source"] for f in said] == ([] if held else [quadfit.NO_LINES_SOURCE])
    assert held or "FACT_UNOBSERVED" in row["if_signed_reasons"]
