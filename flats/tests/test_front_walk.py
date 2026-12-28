"""The walk from every front door to the street (Portland 33.130.240 and
33.120.255; :mod:`flats.ingest.front_walk`, FOLLOWUPS 562)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from shapely.geometry import box

from flats.designs.model import Plat
from flats.geom.neighbour import Line
from flats.ingest import front_walk as fw
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_FRONT_WALK, Screening, Triage

pytestmark = pytest.mark.unit

DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs"
CM = fw.Rule("commercial", 3.0, True, 10.0, True, True)
RM = fw.Rule("multi", 3.0, True, 20.0, True, False)
SMALL_RM = dataclasses.replace(RM, joined=False)
STREET = [(0.0, 0.0, 60.0, 0.0)]


class _Rules(dict):
    pass


def _lot(zone="CM2", **more):
    base = {"layer_id": fw.LAYER, "zone": zone, "edges": object(), "lot_geom": box(0, 0, 60, 150), "plan_parking": ""}
    return NS(**{**base, **more})


@pytest.fixture(autouse=True)
def _forms(monkeypatch):
    monkeypatch.setattr("flats.score.paper.townhouse_only", lambda rules: bool(rules.get("rows_only")))


def _rule(lot, rules=None, plat=None):
    return fw.rule_of(lot, _Rules(rules or {}), NS(plat=plat))


# --- which plans owe it -------------------------------------------------------------


def test_the_code_still_says_what_the_module_reads() -> None:
    at = DOCS / "or/multnomah/portland"
    for name, line, words in (
        ("33.130/33.130.240.txt", 28, "must connect all main entrances"),
        ("33.130/33.130.240.txt", 29, "within 10 feet of a public sidewalk"),
        ("33.130/33.130.240.txt", 32, "no more than 4 units may be 3 feet wide"),
        ("33.130/33.130.240.txt", 39, "16 or fewer parking spaces"),
    ):
        assert words in (at / name).read_text(encoding="utf-8").splitlines()[line - 1]
    multi = (at / "33.120/33.120.255.txt").read_text(encoding="utf-8")
    assert "10,000 square feet" in multi and "20 feet" in multi


def test_commercial_zones_ask_it_of_a_fourplex_and_not_of_attached_houses() -> None:
    assert _rule(_lot()) == CM
    assert _rule(_lot(), plat=Plat.unit_lots) is None
    assert _rule(_lot(), {"rows_only": True}) is None


def test_multi_dwelling_zones_join_the_doors_only_on_a_big_site() -> None:
    assert _rule(_lot("RM1")) == SMALL_RM  # 9,000 sq ft
    assert _rule(_lot("RM1", lot_geom=box(0, 0, 100, 150))) == RM


def test_other_zones_and_places_owe_none_but_in_the_two_districts() -> None:
    assert _rule(_lot("R5")) is None
    assert _rule(_lot("CM2", layer_id="or/multnomah/gresham")) is None
    for district in ("EC", "GA"):
        got = _rule(_lot("R5", plan_parking=district))
        assert (got.kind, got.joined, got.off_homes) == ("commercial", True, False)


def test_an_employment_zones_six_feet_never_lies_in_the_drive() -> None:
    got = _rule(_lot("EX"), {"driveway_walkway_ft": 6})
    assert (got.wide_ft, got.in_drive) == (6.0, False)


# --- the walk on a plan ---------------------------------------------------------------


def _step(name, x, y, out, risers=2, run=4.42):
    """A 4 ft unit at the wall point (x, y), out along ``out``."""
    ox, oy = out
    a, b = (x - 2 * abs(oy), y - 2 * abs(ox)), (x + 2 * abs(oy), y + 2 * abs(ox))
    c, d = (b[0] + ox * run, b[1] + oy * run), (a[0] + ox * run, a[1] + oy * run)
    return {"door": name, "risers": risers, "run_ft": run, "ring": [list(p) for p in (a, b, c, d)]}


def _ring(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def _end_on(east_ft, *, risers=2, run=4.42, wide=60.0, lane=None):
    """An 80 by 25 ft row end-on to the street, 10 ft back, its doors on the
    east wall with ``east_ft`` to the lot line."""
    x1 = wide - east_ft
    drawing = {"building": _ring(x1 - 25, 10, x1, 90), "lane": lane, "drive": None, "court": None}
    steps = [_step(f"front door {n}", x1, 20 + 20 * (n - 1), (1, 0), risers, run) for n in (1, 2, 3, 4)]
    return box(0, 0, wide, 150), drawing, steps


def test_a_row_facing_the_street_near_the_sidewalk_needs_nothing_more() -> None:
    lot = box(0, 0, 100, 100)
    drawing = {"building": _ring(10, 9, 90, 34)}
    steps = [_step(f"front door {n}", 20 * n, 9, (0, -1)) for n in (1, 2, 3, 4)]
    got = fw.walk(CM, lot, drawing, steps, [(0.0, 0.0, 100.0, 0.0)])
    assert got == {"ok": True}


def test_steps_and_walk_must_both_fit_the_side_yard() -> None:
    # 4.42 ft of steps and 3 ft of walk.
    assert fw.walk(CM, *_end_on(7.5), STREET) == {"ok": True}
    got = fw.walk(CM, *_end_on(7.0), STREET)
    assert not got["ok"] and "3 ft wide" in got["words"]


def test_a_level_door_needs_only_the_walk() -> None:
    assert fw.walk(CM, *_end_on(3.1, risers=0, run=3.0), STREET)["ok"]
    assert not fw.walk(CM, *_end_on(2.7, risers=0, run=3.0), STREET)["ok"]


def test_one_step_is_left_to_the_side_only_where_the_walk_runs_on_past_it() -> None:
    # A one-step unit 3.5 ft deep in 5 ft: off its sides there is ground, but
    # no way past the next door's unit.
    got = fw.walk(CM, *_end_on(5.0, risers=1, run=3.5), STREET)
    assert not got["ok"] and "joins the front doors" in got["words"]


def test_a_small_multi_dwelling_site_joins_one_door_to_the_street_only() -> None:
    plan = _end_on(5.0, risers=1, run=3.5)
    assert fw.walk(SMALL_RM, *plan, STREET)["ok"]
    assert not fw.walk(RM, *plan, STREET)["ok"]


def test_a_walk_with_room_only_over_the_drive_says_so() -> None:
    plan = _end_on(16.0, lane=_ring(46, 0, 56, 100))
    got = fw.walk(CM, *plan, STREET)
    assert got["ok"] and got["in_drive"] and "front door" in got["words"]
    assert not fw.walk(dataclasses.replace(CM, in_drive=False), *plan, STREET)["ok"]


def test_the_parking_court_is_never_walked_on() -> None:
    lot, drawing, steps = _end_on(16.0)
    drawing["court"] = _ring(46, 0, 60, 100)
    assert not fw.walk(CM, lot, drawing, steps, STREET)["ok"]


def test_the_walk_keeps_five_feet_off_a_home_zones_line() -> None:
    east = [(60.0, 0.0, 60.0, 150.0)]
    assert not fw.walk(CM, *_end_on(8.0), STREET, east)["ok"]
    assert fw.walk(CM, *_end_on(12.5), STREET, east)["ok"]
    assert fw.walk(RM, *_end_on(8.0), STREET, east)["ok"]


def test_the_clear_ground_the_court_opens_with_is_no_stall() -> None:
    lot, drawing, steps = _end_on(20.0, risers=0, run=3.0)
    drawing["court"] = _ring(40, 0, 60, 100)
    assert not fw.walk(CM, lot, drawing, steps, STREET)["ok"]
    assert fw.walk(CM, lot, drawing, steps, STREET, (), 5.0)["ok"]


def test_a_row_on_the_codes_own_ten_foot_line_is_within_ten_feet() -> None:
    # The steps leave 2.9 ft to the street line.
    lot = box(0, 0, 100, 100)
    steps = [_step(f"front door {n}", 20 * n, 10.1, (0, -1), 4, 7.2) for n in (1, 2, 3, 4)]
    street = [(0.0, 0.0, 100.0, 0.0)]
    assert fw.walk(CM, lot, {"building": _ring(10, 10.1, 90, 35)}, steps, street)["ok"]
    back = [_step(f"front door {n}", 20 * n, 10.6, (0, -1), 4, 7.7) for n in (1, 2, 3, 4)]
    assert not fw.walk(CM, lot, {"building": _ring(10, 10.6, 90, 35)}, back, street)["ok"]


def test_a_walk_far_round_is_too_long() -> None:
    # Doors on the back wall of a row that faces the street 30 ft back: the
    # way round the end is far over 20 ft more than the straight line.
    lot = box(0, 0, 100, 150)
    drawing = {"building": _ring(8, 30, 88, 55)}
    steps = [_step(f"front door {n}", 28 + 10 * n, 55, (0, 1)) for n in (1, 2, 3, 4)]
    got = fw.walk(CM, lot, drawing, steps, [(0.0, 0.0, 100.0, 0.0)])
    assert not got["ok"] and "longer than the code allows" in got["words"]


def test_a_corner_wants_a_walk_to_its_other_street_unless_the_wall_is_there() -> None:
    # The east line is a street too, 6 ft from the back of a row whose doors
    # look west; a court shuts off the rest of it.
    lot = box(0, 0, 60, 150)
    streets = [*STREET, (60.0, 0.0, 60.0, 150.0)]

    def plan(x1):
        drawing = {"building": _ring(x1 - 25, 0.5, x1, 80.5), "court": _ring(0, 90, 60, 150)}
        steps = [_step(f"front door {n}", x1 - 25, 20 * n - 10, (-1, 0)) for n in (1, 2, 3, 4)]
        return lot, drawing, steps

    assert fw.walk(CM, *plan(54.0), streets)["ok"]
    shut = plan(48.0)
    shut[1]["building"] = _ring(23, 0.5, 48, 90)
    got = fw.walk(CM, *shut, streets)
    assert not got["ok"] and "other street" in got["words"]


def test_a_start_a_hair_inside_the_drawn_wall_is_on_the_ground_beside_it() -> None:
    # 1N2E36DB 04600: a level door on the built wall, 0.13 ft inside
    # the drawn one.
    lot, drawing, steps = _end_on(16.0, risers=0, run=3.0)
    for u in steps:
        u["ring"] = [[x - 0.13, y] for x, y in u["ring"]]
    assert fw.walk(CM, lot, drawing, steps, STREET)["ok"]
    for u in steps:
        u["ring"] = [[x - 0.4, y] for x, y in u["ring"]]
    assert not fw.walk(CM, lot, drawing, steps, STREET)["ok"]


def test_a_door_on_dug_ground_opens_past_its_steps_up() -> None:
    # 1N2E31DD 06700: a level door, then two steps up, 5 ft out in all.
    def plan(east_ft):
        lot, drawing, steps = _end_on(east_ft, risers=0, run=3.0)
        up = [{**_step(u["door"], lot.bounds[2] - east_ft, 20 + 20 * n, (1, 0), 2, 5.0), "up": True}
              for n, u in enumerate(steps)]
        return lot, drawing, [*steps, *up]

    assert fw.walk(CM, *plan(8.1), STREET)["ok"]
    assert not fw.walk(CM, *plan(7.5), STREET)["ok"]


def test_the_sidewalk_is_measured_from_the_lots_own_edge_where_it_bows_in() -> None:
    # 1S1E21CB 03800: 10.5 ft to the street line as traced, 9.9 to the lot's.
    lot = box(0, 0, 100, 100).difference(box(-1, -1, 101, 0.6))
    steps = [_step(f"front door {n}", 20 * n, 10.5, (0, -1), 4, 7.8) for n in (1, 2, 3, 4)]
    plan = {"building": _ring(10, 10.5, 90, 35)}
    street = [(0.0, 0.0, 100.0, 0.0)]
    assert not fw.walk(CM, box(0, 0, 100, 100), plan, steps, street)["ok"]
    assert fw.walk(CM, lot, plan, steps, street)["ok"]


def test_a_jog_in_a_street_line_is_no_street_of_its_own() -> None:
    # 1S2E09CB 07000: the south street's line steps 2.4 ft near the corner.
    lines = [(158.9, -91.2, -22.2, -86.8), (-22.2, -86.8, -22.2, -84.4), (-22.2, -84.4, -32.5, -84.1),
             (-32.5, -84.1, -30.6, 13.5)]
    assert sorted(map(len, fw.streets_of(lines))) == [1, 3]


def test_no_steps_or_no_plan_is_never_read_as_clear() -> None:
    assert not fw.walk(CM, box(0, 0, 60, 150), {"building": _ring(10, 10, 35, 90)}, [], STREET)["ok"]


def test_a_line_nobody_read_across_is_taken_as_a_home_zones() -> None:
    from flats.geom.edges import Edge, EdgeClass

    def e(cls, x0, y0, x1, y1):
        return Edge(x1=x0, y1=y0, x2=x1, y2=y1, length_ft=1.0, bearing_deg=0.0, cls=cls)

    edges = (e(EdgeClass.front, 0, 0, 60, 0), e(EdgeClass.side, 60, 0, 60, 150),
             e(EdgeClass.rear, 60, 150, 0, 150), e(EdgeClass.side, 0, 150, 0, 0))
    lot = NS(jurisdiction="portland", edges=NS(edges=edges), neighbour_lines=(
        None, Line(zones=(("portland", "CM2"),), unresolved=0), Line(zones=(("portland", "RM1"),), unresolved=0),
        Line(zones=(("portland", "CM2"),), unresolved=1)))
    assert fw.homes_lines(lot) == [(60, 150, 0, 150), (0, 150, 0, 0)]


# --- on a screened lot -----------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Plan:
    lot: object
    drawing: dict
    screening: Screening
    signed: Screening
    foundation: dict
    design: object = dataclasses.field(default_factory=lambda: NS(key="pod"))
    rules: object = dataclasses.field(default_factory=_Rules)
    fit: object = None


def _plan(name):
    ok = Screening(Triage.green, (), ())
    return _Plan(_lot(), {"name": name}, ok, ok, {"state": "fits"})


def _checked(monkeypatch, got, again=lambda lot, design: None, first="bad"):
    monkeypatch.setattr(fw, "read", lambda s, facts, drawing: got.get(drawing["name"]))
    plan = _plan(first)
    (out,) = fw.checked(plan.lot, [plan.design], [plan], again=again, shown=lambda d: d, terrain=object())
    return plan, out


BAD = {"ok": False, "words": "no clear ground 3 ft wide past the steps of front door 2", "cite": fw.CITES["commercial"]}


def test_a_plan_with_room_elsewhere_is_taken_and_searched_for_once(monkeypatch) -> None:
    seen = []

    def again(lot, design):
        seen.append(fw._SEARCH.get())
        return _plan("good")

    _, out = _checked(monkeypatch, {"bad": BAD, "good": {"ok": True, "cite": ""}}, again)
    assert out.drawing["name"] == "good" and out.signed.colour is flag_plan.Colour.green
    assert seen == [True] and fw._SEARCH.get() is False


def test_one_with_no_room_anywhere_is_yellow_and_says_why(monkeypatch) -> None:
    _, out = _checked(monkeypatch, {"bad": BAD}, lambda lot, design: _plan("bad"))
    assert out.signed.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_FRONT_WALK in out.signed.reasons
    (flag,) = [f for f in out.signed.flags if f.code == fw.FLAG]
    assert "front door 2" in flag.source and fw.CITES["commercial"] in flag.source
    assert out.foundation[fw.KEY]["ok"] is False


def _short(court=None, lane=None, beside=False, standoff=5.0, **more):
    """:func:`_end_on` with 7 ft at the doors, as a screened plan."""
    lot, drawing, steps = _end_on(7.0)
    drawing.update(court=court, lane=lane)
    here = _lot("RM1", lot_geom=lot, **more)
    return _Plan(here, drawing, None, None, {"steps": steps, "stair_room": {"standoff_ft": standoff}},
                 design=NS(key="pod", plat=None, stairs=None), fit=NS(beside=beside))


def test_the_walks_width_is_kept_past_the_steps_on_what_they_look_at() -> None:
    plan = _short()
    room = fw.room_for(plan, plan.drawing)
    assert (room.lot_ft, room.court_ft, room.flank_ft) == (7.42, 0.0, 0.0)
    # A court behind keeps the whole of it, one beside only what its own
    # clear strip leaves.
    ring = _ring(53.1, 0, 60, 100)
    plan = _short(court=ring)
    assert fw.room_for(plan, plan.drawing).court_ft == 7.42
    plan = _short(court=ring, beside=True)
    room = fw.room_for(plan, plan.drawing)
    assert (room.court_ft, room.flank_ft) == (0.0, 2.42)
    plan = _short(lane=ring)
    assert fw.room_for(plan, plan.drawing).flank_ft == 7.42


def test_the_room_is_asked_for_where_the_first_search_finds_none(monkeypatch) -> None:
    from flats.designs.model import StairRoom

    asked = []
    design = NS(key="pod", reserving=lambda room: NS(key="pod", stairs=room))
    monkeypatch.setattr(fw, "read", lambda s, facts, drawing: {"bad": BAD, "good": {"ok": True}}[drawing["name"]])
    monkeypatch.setattr(fw, "room_for", lambda s, drawing: StairRoom(lot_ft=7.5))

    def again(lot, one):
        asked.append(getattr(one, "stairs", None))
        return _plan("good" if asked[-1] else "bad")

    plan = dataclasses.replace(_plan("bad"), design=design)
    (out,) = fw.checked(plan.lot, [design], [plan], again=again, shown=lambda d: d, terrain=object())
    assert out.drawing["name"] == "good" and [bool(a) for a in asked] == [False, True]


def test_the_drive_is_a_note_and_moves_no_colour(monkeypatch) -> None:
    got = {"ok": True, "in_drive": True, "words": "no clear walk", "cite": fw.CITES["multi"]}
    _, out = _checked(monkeypatch, {"bad": got})
    assert out.signed.colour is flag_plan.Colour.green and out.signed.reasons == ()
    assert [f.code for f in out.signed.flags] == [fw.NOTE]


def test_a_plan_that_owes_none_is_left_alone(monkeypatch) -> None:
    plan, out = _checked(monkeypatch, {})
    assert out is plan


def test_unmeasured_steps_are_held_only_where_there_is_ground_to_measure_them_on(monkeypatch) -> None:
    # The made-up lots of older tests have no elevation: neither the
    # foundation's check nor this one can say anything of them.
    monkeypatch.setattr(fw, "rule_of", lambda *a: CM)
    plan = dataclasses.replace(_plan("a"), foundation=None)

    def look(terrain):
        (out,) = fw.checked(plan.lot, [plan.design], [plan], again=lambda *a: None, shown=lambda d: d, terrain=terrain)
        return out

    assert look(None) is plan
    out = look(object())
    assert CLOSER_LOOK_FRONT_WALK in out.signed.reasons and "not measured" in str(out.signed.flags)
    assert out.signed.colour.value == "yellow"


# --- outside Portland (FOLLOWUPS 567) -------------------------------------------------

BVT = fw.Rule("beaverton homes", 5.0, False, 0.0, True, False, one=True)
WIL = fw.Rule("wilsonville", 5.0, True, 0.0, False, False, parking=True)


def test_the_other_places_still_say_what_the_module_reads() -> None:
    at = DOCS / "or"
    for name, line, words in (
        ("washington/beaverton/60.55/60.55.25.txt", 45, "Middle Housing"),
        ("washington/beaverton/60.55/60.55.25.txt", 47, "at least one main entrance"),
        ("washington/beaverton/60.55/60.55.25.txt", 49, "minimum of 5 feet wide"),
        ("washington/beaverton/60.55/60.55.25.txt", 50, "including a driveway"),
        ("washington/beaverton/60.55/60.55.25.txt", 60, "building entrances to one another"),
        ("clackamas/wilsonville/4/4.154.txt", 12, "all primary building entrances"),
        ("clackamas/wilsonville/4/4.154.txt", 17, "not less than five feet wide"),
        ("clackamas/_unincorporated/1001/1001.03.txt", 66, "R-5, R-7, R-8.5, R-10, R-15, R-20, R-30, VR-4/5, and VR-5/7"),
        ("clackamas/_unincorporated/1001/1001.03.txt", 76, "all other zoning districts"),
    ):
        assert words in (at / name).read_text(encoding="utf-8").splitlines()[line - 1], (name, line)


@pytest.mark.parametrize("zone, plat, unread", [
    ("RMC", None, False), ("CM-RM", None, False), ("RMA", Plat.unit_lots, False),
    ("MR", None, True), ("MR", Plat.unit_lots, False), ("CS", None, True), ("CS", Plat.unit_lots, True),
])
def test_beaverton_asks_one_way_of_middle_housing_and_more_elsewhere(zone, plat, unread) -> None:
    got = _rule(_lot(zone, layer_id=fw.BEAVERTON), plat=plat)
    assert got.unread is unread and (unread or got == BVT)


def test_clackamas_asks_its_walks_only_outside_the_middle_housing_districts() -> None:
    assert _rule(_lot("R10", layer_id=fw.CLACKAMAS)) is None
    assert _rule(_lot("MR1", layer_id=fw.CLACKAMAS)).unread
    assert _rule(_lot("PDR3", layer_id=fw.WILSONVILLE)) == WIL


def test_one_way_to_the_street_may_be_long_or_the_drive_itself() -> None:
    lot, drawing, steps = _end_on(9.0)
    got = fw.walk(BVT, lot, drawing, steps, STREET)
    assert got == {"ok": False, "words": "no front door has a clear way 5 ft wide from its steps to the street"}
    assert fw.walk(BVT, *_end_on(10.0)[:3], STREET) == {"ok": True}
    lot, drawing, steps = _end_on(16.0, lane=_ring(50, 0, 60, 120))
    assert fw.walk(BVT, lot, drawing, steps, STREET)["ok"]


def test_joined_doors_reach_the_parking_too() -> None:
    lot, drawing, steps = _end_on(12.0)
    # Behind the row, open to the side yard the walk runs down; then not.
    drawing["court"] = _ring(0, 120, 60, 150)
    assert fw.walk(WIL, lot, drawing, steps, STREET) == {"ok": True}
    drawing.update(court=_ring(0, 60, 23, 92), lane=_ring(0, 0, 23, 60))
    lot = box(0, 0, 60, 92)
    assert "to the parking" in fw.walk(WIL, lot, drawing, steps, STREET)["words"]


def test_a_zone_whose_walk_nobody_measures_is_never_green(monkeypatch) -> None:
    plan = _plan("a")
    plan = dataclasses.replace(plan, lot=_lot("CS", layer_id=fw.BEAVERTON), foundation=None)
    monkeypatch.setattr(_Plan, "rules", _Rules(), raising=False)
    seen = []
    (out,) = fw.checked(plan.lot, [plan.design], [plan], again=lambda *a: seen.append(a), shown=lambda d: d, terrain=object())
    assert out.signed.colour is flag_plan.Colour.yellow and not seen
    assert fw.CITES["beaverton"] in str(out.signed.flags)


def test_beavertons_way_over_the_drive_is_no_note(monkeypatch) -> None:
    monkeypatch.setattr(fw, "rule_of", lambda *a: BVT)
    _, out = _checked(monkeypatch, {"bad": {"ok": True, "in_drive": True, "words": "x", "cite": ""}})
    assert out.signed.flags == ()
