"""The second-building pass (FOLLOWUPS 561, piece 2): what the pair must meet
together, and that no colour can come of it."""

from __future__ import annotations

import ast
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import box

from flats.ingest import quadfit
from flats.ingest import second_building as sb
from flats.score import second_building as rules8

FLATS = Path(__file__).resolve().parents[1]
PDX = "or/multnomah/portland"


# --- it holds no colour, and nothing that colours a lot reads it ----------------


def test_the_record_has_no_colour() -> None:
    row = {"TLID": "1N1E01AA  -00100", "jurisdiction": "portland", "zone": "RM1"}
    got = sb.Answer(8, how=sb.SHARED).record(row, 1.0)
    assert got["homes"] == 8
    for name in got:
        assert not any(w in name.lower() for w in ("colour", "color", "triage", "band", "green", "signed"))


def test_only_the_flagged_run_names_it() -> None:
    """Of everything under ``flats/``, only the pass itself and the two functions
    that start it speak of it: no screen, fit or assign can."""
    for path in FLATS.rglob("*.py"):
        if "tests" in path.parts or path.name == "second_building.py":
            continue
        text = path.read_text(encoding="utf-8")
        if "second_building" not in text and "court_turns_eight" not in text:
            continue
        rel = path.relative_to(FLATS).as_posix()
        assert rel in {"ingest/quadfit.py", "ingest/second_buildings.py"}, rel
        if rel == "ingest/quadfit.py":
            lines = text.splitlines()
            for node in ast.parse(text).body:
                body = "\n".join(lines[node.lineno - 1 : node.end_lineno])
                if "second_building" in body:
                    assert getattr(node, "name", None) in {"run", "main"}


def test_only_its_own_worker_answers_it(monkeypatch: pytest.MonkeyPatch) -> None:
    screened = quadfit._work_chunk
    monkeypatch.setattr(quadfit, "_init_worker", lambda *a: None)
    monkeypatch.setattr(quadfit, "_work_chunk", screened)
    sb.start_worker()
    assert quadfit._work_chunk is sb.work_chunk


def test_the_shared_ledgers_are_left_as_they_were(tmp_path: Path) -> None:
    from flats.fit.two_rows import TwoRowCourt
    from flats.score import turns, two_rows

    path = tmp_path / "eight.json"
    held = next(iter(turns._LEDGER))
    path.write_text(json.dumps({
        "turn_ft": turns.TURN_FT,
        "shapes": {"8|9|18|99|20|5": {"aisle_ft": 1.0}, held: {"aisle_ft": 0.0, "mine": True}},
        "two_rows": {"5+3|9|18|99|20|5": {"aisle_ft": 1.0}},
    }), encoding="utf-8")
    before = dict(turns._LEDGER), dict(two_rows._LEDGER)
    with pytest.raises(RuntimeError), sb.car_turns(path):
        assert turns._LEDGER["8|9|18|99|20|5"] == {"aisle_ft": 1.0}
        assert "5+3|9|18|99|20|5" in two_rows._LEDGER
        assert "mine" not in turns._LEDGER[held]
        assert TwoRowCourt.end_fed
        raise RuntimeError
    assert (turns._LEDGER, two_rows._LEDGER) == before
    assert not hasattr(TwoRowCourt, "end_fed")


def test_the_drives_that_meet_an_eight_stall_court_are_read_by_this_pass_alone(tmp_path: Path) -> None:
    from flats.score import drive_mouth, turns

    path, key = tmp_path / "eight.json", (8, 9, 18, 99, 0)
    path.write_text(json.dumps({
        "turn_ft": turns.TURN_FT,
        "mouths": [{"court": list(key), "drives": [[12, 7, 10, True], [12, 3, 0, False]]}],
    }), encoding="utf-8")
    before = dict(drive_mouth._held())
    with sb.car_turns(path):
        # One a car could not use is held, never offered.
        assert drive_mouth.passing(key) == (drive_mouth.Drive(12.0, 7.0, 10.0),)
    assert drive_mouth.passing(key) == ()
    assert drive_mouth._held() == before


def test_a_drive_down_the_middle_of_an_eight_stall_court_needs_no_widening() -> None:
    from flats.score import drive_mouth

    with sb.car_turns():
        plain = [d for d in drive_mouth.passing((8, 9, 18, 26, 0)) if not d.flare_ft]
    assert (20.0, 3.0) in {d[:2] for d in plain}
    assert (20.0, 0.0) not in {d[:2] for d in plain}


@pytest.mark.parametrize(("column", "shape", "asked"), [(False, "8|9|18|22|20|5", True), (True, "8|9|18|22|20|5", False), (False, None, False)])
def test_a_car_park_nobody_drove_a_car_in_proves_nothing(monkeypatch, column, shape, asked) -> None:
    from types import SimpleNamespace as NS

    from flats.score import paper, turns

    monkeypatch.setattr(paper, "court_across", lambda *_, **__: NS(turn_shape=shape and turns.parse(shape)))
    a = NS(fit=NS(beside=False, column=column), lot=NS(facts=NS(alley=None, corner=False)), design=None, rules=None)
    assert sb.turns_asked(a) is asked


@pytest.mark.parametrize(("turns_ok", "asked"), [(True, True), (False, False), (None, False)])
def test_a_court_beside_the_building_counts_where_the_car_was_asked_and_can_turn(monkeypatch, turns_ok, asked) -> None:
    """The trial's 1N1W01BC -06100: eight stalls beside the building off a 22 ft
    aisle read as working, and the same court fed at its end needs 26. It is
    asked since FOLLOWUPS 573."""
    from types import SimpleNamespace as NS

    from flats.score import paper, turns

    took = []
    shape = turns.parse("8|9|18|22|0|0")
    monkeypatch.setattr(paper, "side_court", lambda *_, fix, **__: took.append(fix) or NS(turn_shape=shape, turns=turns_ok))
    facts = NS(alley=None, corner=False, cap_frontage_ft=90.0)
    a = NS(fit=NS(beside=True, column=False, court_fix=(4.0, 0.0, 0.0)), lot=NS(facts=facts), design=None, rules=None)
    assert sb.turns_asked(a) is asked and took == [turns.Fix(4.0, 0.0, 0.0)]
    assert turns.AS_DRAWN not in turns.fixes(shape)


def test_a_ledger_for_another_car_is_not_read(tmp_path: Path) -> None:
    from flats.score import turns

    path = tmp_path / "eight.json"
    path.write_text(json.dumps({"turn_ft": 1.0, "shapes": {"8|9|18|99|20|5": {"aisle_ft": 0.0}}}), encoding="utf-8")
    with sb.car_turns(path):
        assert "8|9|18|99|20|5" not in turns._LEDGER


def test_the_court_with_the_wide_drive_is_one_a_car_can_use() -> None:
    from flats.score import turns

    assert turns.fixes(turns.parse(f"8|9|18|{sb.AISLE_FT:g}|20|5")) == (turns.AS_DRAWN,)


# --- which lots are asked -------------------------------------------------------


def _row(zone: str, lot) -> dict:
    return {"TLID": "x", "zone": zone, "lot_wkb": lot.wkb}


@pytest.mark.parametrize(
    ("letters", "districts", "want"),
    [
        ([(box(-9, -9, 300, 300), ())], [(box(900, 900, 999, 999), "AB")], None),
        ([(box(-9, -9, 300, 300), ("d",))], [(box(900, 900, 999, 999), "AB")], "design_review"),
        # A sliver of the overlay is the maps disagreeing.
        ([(box(-9, -9, 300, 300), ()), (box(0, 0, 1, 100), ("d",))], [(box(900, 900, 999, 999), "AB")], None),
        # The map answers half the lot.
        ([(box(-9, -9, 50, 300), ())], [(box(900, 900, 999, 999), "AB")], "map_unread"),
        ([], [(box(900, 900, 999, 999), "AB")], "map_unread"),
        ([(box(-9, -9, 300, 300), ())], [], "map_unread"),
        # A plan district counts however little of the lot it takes.
        ([(box(-9, -9, 300, 300), ())], [(box(99, 0, 200, 100), "AB")], "plan_district_unread"),
        ([(box(-9, -9, 300, 300), ())], [(box(0, 0, 200, 100), "JC")], None),
    ],
)
def test_the_maps_say_which_lots_are_asked(letters, districts, want) -> None:
    rows = [_row("RM1", box(0, 0, 100, 100))]
    counts = sb.mark_rows(rows, lambda r: PDX, letters, districts)
    assert json.loads(rows[0][sb.MARK])["why"] == want
    assert counts == {want or "tried": 1}


# --- the rules ------------------------------------------------------------------


def test_the_rules_change_only_what_they_name() -> None:
    import dataclasses

    @dataclasses.dataclass(frozen=True)
    class V:
        name: str
        value: object

    @dataclasses.dataclass(frozen=True)
    class Got:
        values: dict
        untrusted: tuple[str, ...] = ("b", "c")

        def get(self, name):
            v = self.values.get(name)
            return None if v is None else v.value

    base = SimpleNamespace(
        layers="kept", resolve=lambda *a: Got({k: V(k, i) for i, k in enumerate("abc")})
    )
    got = sb._Eight(base, {"a": sb._at_least(5.0), "z": 9}, ("b",))
    assert got.layers == "kept"
    read = got.resolve("x")
    assert {k: v.value for k, v in read.values.items()} == {"a": 5.0, "c": 2, "z": 9}
    assert read.untrusted == ("c",)


# --- the pair -------------------------------------------------------------------

LOT = box(0, 0, 160, 220)
STREET = (0.0, 0.0, 160.0, 0.0)
FIRST = box(50, 10, 130, 35)
COURT = box(62, 40, 134, 80)
DRIVE = box(134, 0, 154, 80)
SECOND = box(40, 120, 120, 145)


class Rules(dict):
    def get(self, name, default=None):
        return super().get(name, default)


def _ring(shape) -> list:
    return [list(p) for p in shape.exterior.coords]


def _pair(*, lot=LOT, zone="RM1", first=FIRST, second=SECOND, court=COURT, drive=DRIVE, rules=None, stalls=8,
          front_max=False, districts=(), run_ft=5.33, streets=None):
    n = rules8.numbers(zone, lot.area)
    held = {"max_far": 1.0, "max_coverage_pct": 50, "min_landscaped_pct": 30, "setback_front_max_ft": 20} | (rules or {})
    site = sb.Site(lot, zone, streets or ((STREET, True, 0),), Rules(held), n, tuple(districts))
    plan = {"court": _ring(court), "drive": _ring(drive)}
    return sb.together(site, sb.Building(first, run_ft), sb.Building(second, run_ft), plan,
                       stalls=stalls, asked={"front_max": front_max})


def test_a_pair_that_meets_everything() -> None:
    misses, said = _pair()
    assert misses == []
    assert said["apart_ft"] == 85.0
    assert said["drive_ft"] == pytest.approx(20.0, abs=0.3)
    assert said["shared_outdoor_sqft"] >= 0.1 * LOT.area


@pytest.mark.parametrize(
    ("change", "word"),
    [
        ({"second": box(40, 40, 120, 65)}, "stands on the car park"),
        ({"second": box(40, 82, 120, 107)}, "steps land on the car park"),
        ({"second": box(40, 200, 120, 225)}, "past the lot line"),
        ({"rules": {"max_far": 0.2}}, "floor area"),
        ({"rules": {"max_coverage_pct": 10}}, "building coverage"),
        ({"rules": {"min_landscaped_pct": 75}}, "planted ground"),
        ({"rules": {"max_impervious_pct": 20}}, "hard surface"),
        ({"stalls": 7}, "stalls"),
        ({"stalls": 20}, "stalls"),
        ({"drive": box(134, 1.5, 154, 80)}, "opens on 0 street lines"),
        ({"front_max": True, "rules": {"setback_front_max_ft": 5}}, "near the street"),
        ({"court": box(10, 40, 134, 118)}, "parking and drives"),
        # No side of it is left to its homes: the lot line and the car park.
        ({"second": box(40, 194.5, 120, 219.5), "court": box(40, 40, 134, 192)}, "no outdoor area of its own"),
    ],
)
def test_each_thing_the_pair_can_fail(change, word) -> None:
    misses, _ = _pair(**change)
    assert any(word in m for m in misses), misses


def test_two_buildings_too_close() -> None:
    misses, _ = _pair(second=box(50, 44, 130, 69), court=box(50, 140, 122, 180), drive=box(134, 0, 154, 180))
    assert any("feet between" in m for m in misses)


def test_johnson_creek_limits_hard_surface_over_both() -> None:
    tight = {"lot": box(0, 0, 160, 150), "court": box(10, 40, 134, 80)}
    assert not any("hard surface" in m for m in _pair(**tight)[0])
    assert any("hard surface" in m for m in _pair(**tight, districts=("JC",))[0])


def test_half_the_faces_near_the_street_are_counted_over_both() -> None:
    """Two 80 ft faces, one near the street, is half; a first building end-on is
    a quarter of the length and is not."""
    assert _pair(front_max=True)[0] == []
    end_on = _pair(front_max=True, first=box(90, 10, 115, 90), court=box(10, 40, 85, 80))[0]
    assert any("near the street" in m for m in end_on)


def test_cars_beside_a_building_in_sight_of_the_street() -> None:
    """Table 266-3 on a site of 10,000 sq ft or less: no cars between any building
    and any street; behind the first building they are out of its reach."""
    lot = box(0, 0, 80, 120)
    n = rules8.numbers("RM1", lot.area)
    site = sb.Site(lot, "RM1", (((0.0, 0.0, 80.0, 0.0), True, 0),), Rules(), n)
    assert sb.street_blocks_parking(site)
    paved = box(30, 40, 75, 60)
    assert sb.open_to_street(paved, [box(0, 5, 80, 30)], (0, 0, 80, 0), lot).is_empty
    seen = sb.open_to_street(paved, [box(0, 5, 25, 30)], (0, 0, 80, 0), lot)
    assert seen.area == pytest.approx(paved.area)
    assert not sb.street_blocks_parking(sb.Site(LOT, "RM1", (), Rules(), n))


@pytest.mark.parametrize(("rank", "wide", "short"), [(0, 10.0, False), (0, 9.0, True), (1, 12.0, True), (1, 20.0, False)])
def test_the_drive_is_as_wide_as_its_street_asks(rank, wide, short) -> None:
    site = sb.Site(LOT, "RM1", (), Rules(), rules8.numbers("RM1", LOT.area))
    assert bool(sb._drive_misses(site, {"drive_street_rank": rank, "drive_ft": wide})) is short
    assert sb._drive_misses(site, {})


def test_a_marked_lot_is_not_screened() -> None:
    """A lot the maps rule out costs nothing: it is answered from its mark."""
    row = {"TLID": "x", "zone": "RX", sb.MARK: json.dumps({"why": "design_review", "letters": [], "districts": []})}
    got = sb.answer(row, {})
    assert [(r["homes"], r["why"]) for r in got] == [(4, "design_review")]
    assert rules8.reason_words("design_review")


# --- what is put to the second building, and taken off it ------------------------


def test_the_second_building_is_not_held_for_a_car_park_of_its_own() -> None:
    from flats.ingest import climb

    was = quadfit._undrawn, climb.holds, climb.red, climb.checked
    plan = {"fits": True, "building": _ring(FIRST)}
    lacks = quadfit._undrawn(plan)
    with pytest.raises(RuntimeError), sb.no_court():
        assert quadfit._undrawn(plan) is None
        assert quadfit._undrawn({"fits": True}) == was[0]({"fits": True}) is not None
        assert climb.checked("s", None, object()) == "s"
        assert not climb.holds(object(), None)(None, None) and not climb.red(object(), None)(None, None)
        raise RuntimeError
    assert lacks == "no parking court drawn"
    assert (quadfit._undrawn, climb.holds, climb.red, climb.checked) == was


def _truck(monkeypatch: pytest.MonkeyPatch, plan: dict, *, far: float = 40.0, grade: float | None = 5.0, stands: bool = True, lot=LOT):
    import numpy as np
    import shapely

    from flats.fit import drive_grade, fire

    street = shapely.LineString([(-500, -20), (500, -20)])
    net = SimpleNamespace(tree=shapely.STRtree([street]), geoms=[street], walks=None)
    edges = SimpleNamespace(near=lambda *a: (np.asarray([10.0]),), width_beside=lambda *a: np.asarray([far]))
    monkeypatch.setattr(fire, "point_offset", lambda *a: lambda at: np.asarray([1.0 if stands else np.inf]))
    monkeypatch.setattr(drive_grade, "steepest", lambda *a: grade)
    q8 = SimpleNamespace(worker={
        "roads": SimpleNamespace(at=lambda layer: net, edges=edges),
        "terrain": SimpleNamespace(profile=lambda *a: ()),
    })
    x0, _, x1, _ = lot.bounds
    site = sb.Site(lot, "RM1", (((x0, 0.0, x1, 0.0), True, 0),), None, rules8.numbers("RM1", lot.area))
    return sb._truck_drive(q8, SimpleNamespace(layer_id=PDX), site, plan)


def _drive_plan(wide: float, deep: float) -> dict:
    return {"building": _ring(box(5, 10, 30, 90)), "lane": _ring(box(35, 0, 35 + wide, deep))}


def test_a_fire_truck_stands_on_a_drive_that_is_a_fire_road(monkeypatch: pytest.MonkeyPatch) -> None:
    line, why = _truck(monkeypatch, _drive_plan(20, 90))
    t = rules8.truck_drive()
    assert why == "" and line == pytest.approx((45, 0, 45, 90 - t.stand_back_ft), abs=1.01)


@pytest.mark.parametrize(
    ("plan", "how", "word"),
    [
        (_drive_plan(12, 90), {}, "20 ft wide"),
        (_drive_plan(20, 12), {}, "not straight in"),
        (_drive_plan(20, 90), {"far": 36.0}, "to turn in"),
        (_drive_plan(20, 90), {"far": float("nan")}, "not measured"),
        (_drive_plan(20, 90), {"grade": 15.0}, "too steep"),
        (_drive_plan(20, 90), {"grade": None}, "slope is not measured"),
        (_drive_plan(20, 90), {"stands": False}, "no fire truck"),
    ],
)
def test_what_keeps_a_fire_truck_off_the_drive(monkeypatch: pytest.MonkeyPatch, plan, how, word) -> None:
    line, why = _truck(monkeypatch, plan, **how)
    assert line is None and word in why


def test_a_drive_straight_on_from_its_lane_is_paving_too() -> None:
    street = SimpleNamespace(cls=quadfit.EdgeClass.front, x1=0.0, y1=0.0, x2=200.0, y2=0.0, street_rank=0)
    lot = SimpleNamespace(edges=SimpleNamespace(edges=(street,)))
    a = SimpleNamespace(drawing={"building": _ring(box(5, 5, 85, 30)), "lane": _ring(box(90, 5, 110, 30))},
                        screened_on=None, foundation=None)
    q = SimpleNamespace(shown_drawing=lambda d: d, steps_drive_of=lambda s, at: lambda avoid: (box(90, 0, 110, 5), 20.0))
    assert sb.paving(sb._with_drive(q, a, lot)).area == pytest.approx(600)
    # One that already reaches the street, or that no drive is found for, is as drawn.
    q.steps_drive_of = lambda s, at: None
    assert "drive" not in sb._with_drive(q, a, lot)


def test_its_screen_ends_as_every_lots_does() -> None:
    """The checks a run asks last of a lot's shown plan are asked of both
    buildings: one added there and not here would let a pair through unasked."""
    import inspect
    import textwrap

    def called(source: str) -> set[str]:
        return {
            n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id
            for n in ast.walk(ast.parse(textwrap.dedent(source))) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute | ast.Name)
        }

    chunk = ast.parse(inspect.getsource(quadfit._row_answers)).body[0]
    parts = {n.name: ast.unparse(n) for n in ast.walk(chunk) if isinstance(n, ast.FunctionDef)}
    asked = called(parts["last"]) - {"get"}
    assert asked >= {"_missed_held", "home_doors_checked"}
    full = inspect.getsource(sb._Screener.full)
    assert asked <= called(full)
    for name in ("moved_plan.settled", "far_doors.screened", "strip_lines.screened"):
        assert name in parts["one_reading"] + parts["read_with"] and name in full


def test_the_eight_stall_courts_are_answered_in_the_pass_alone() -> None:
    from flats.score import turns, two_rows

    held = json.loads(sb.LEDGER.read_text(encoding="utf-8"))
    assert held["turn_ft"] == turns.TURN_FT
    assert not set(held["shapes"]) & set(turns._LEDGER) and not set(held["two_rows"]) & set(two_rows._LEDGER)
    narrow = turns.parse("8|9|18|20|12|5")
    assert turns.fixes(narrow) is turns.UNSEARCHED
    with sb.car_turns():
        assert turns.Fix(aisle_ft=3.0) in turns.fixes(narrow)
        assert turns.Fix(aisle_ft=3.0) in turns.fixes(narrow._replace(gap_ft=9.0))
        assert two_rows.fixes(two_rows.parse("5+3|9|18|20|12|5"))
    for key, row in held["shapes"].items():
        source = held["shapes"].get(row.get("from", key))
        assert source is not None
        for fix in row.get("carried", []):
            assert any(fix == list(turns.Fix(**{k: v})) for k, v in source.items() if v)


# --- what a reader found on five of rel39's 179 (2026-12-29) ---------------------


def test_a_car_park_open_along_its_street_is_no_drive() -> None:
    """1S1E01AA -11800: a car park half a foot off the street line and open to it
    48.6 ft wide passed, for only the NARROWEST drive was asked."""
    wide = {"court": box(62, 0.5, 110.6, 80), "drive": box(62, 0, 110.6, 0.5), "second": box(40, 120, 120, 145), "first": box(118, 10, 143, 90)}
    misses, _ = _pair(**wide)
    assert any("0.5 ft from the street line, the least is 5" in m for m in misses), misses
    assert any("48.6 ft wide, a drive is 24 at the most" in m for m in misses), misses


@pytest.mark.parametrize(("drive", "court", "word"), [
    (box(134, 0, 154, 80), COURT, ""),
    (box(130, 0, 154, 80), COURT, ""),
    (box(128, 0, 154, 80), COURT, "26.0 ft wide"),
    # A drive of its own width at the line, and a turning place in the planted strip.
    (box(134, 0, 154, 80).union(box(100, 2, 154, 9)), COURT, "54.0 ft wide"),
])
def test_the_strip_at_the_street_is_broken_by_one_drive_alone(drive, court, word) -> None:
    misses, _ = _pair(drive=drive, court=court, first=box(30, 10, 98, 35))
    assert any("a drive is 24 at the most" in m for m in misses) is bool(word), misses
    assert not word or any(word in m for m in misses)


def _edges(*lines):
    from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg

    import math

    cls = {"F": EdgeClass.front, "S": EdgeClass.side, "R": EdgeClass.rear, "X": EdgeClass.street_side}
    return LotEdges(
        tier=Tier.clean, front_bearings=(0.0,), frontage_ft=80.0, convexity=1.0,
        edges=tuple(Edge(*xy, math.dist(xy[:2], xy[2:]), bearing_deg(*xy), cls[c]) for c, xy in lines),
    )


def _around(shape, letters: str):
    pts = list(shape.exterior.coords)
    return _edges(*((c, (*a, *b)) for c, a, b in zip(letters, pts, pts[1:], strict=False)))


def test_the_line_farthest_from_the_street_stands_for_a_back_line_nobody_marked() -> None:
    """1N2E19AD -01200: no line of the lot is marked its back, so its deep back yard
    was never asked, and the second building stood in it."""
    from shapely.geometry import Polygon

    lot = Polygon([(0, 0), (80, 0), (80, 220), (0, 220)])
    assert sb.back_line(_around(lot, "FSSS"), lot) == (80, 220, 0, 220)
    assert sb.back_line(_around(lot, "FSRS"), lot) is None  # marked
    assert sb.back_line(_around(lot, "FSFS"), lot) is None  # a street at each end
    assert sb.back_line(_around(lot, "FFSS"), lot) is None  # two streets
    three = Polygon([(0, 0), (80, 0), (40, 150)])
    assert sb.back_line(_around(three, "FSS"), three) is None  # the code gives a triangle none


def test_no_building_stands_in_the_deep_back_yard() -> None:
    n = rules8.numbers("RM1", LOT.area)
    plan = {"court": _ring(COURT), "drive": _ring(DRIVE)}

    def misses(back):
        site = sb.Site(LOT, "RM1", ((STREET, True, 0),), Rules(max_far=1.0), n, (), back)
        return sb.together(site, sb.Building(FIRST, 5.3), sb.Building(SECOND, 5.3), plan, stalls=8, asked={})[0]

    assert misses(None) == misses(box(0, 165, 160, 220)) == []
    assert misses(box(0, 140, 160, 220)) == ["a building stands in the deep back yard"]


def test_a_lot_drawn_past_its_record_is_not_tried(monkeypatch: pytest.MonkeyPatch) -> None:
    """1S1E12CA -03700: drawn 38,815 sq ft, recorded 33,940, and the reader could not
    say which. One read as sound is tried, and so is one near its record."""
    from flats.ingest.recorded_area import Reading

    lot = box(0, 0, 100, 388.15)
    doubt = Reading("not_settled", "the deed and the map differ", (("S", 22.0),))
    at = "1S1E12CA  -03700"
    for held, read, printed, tried in (
        ({at: 33940.0}, {at: doubt}, {}, False),
        ({at: 33940.0}, {}, {}, False),
        ({at: 33940.0}, {at: Reading("record_short", "as platted")}, {}, True),
        ({at: 37000.0}, {}, {}, True),
        ({}, {}, {}, True),
        # No record: the sides its tax map prints. A person's doubt counts from a few feet.
        ({}, {at: doubt}, {at: 37900.0}, False),
        ({}, {}, {at: 37900.0}, True),
        ({}, {}, {at: 33940.0}, False),
    ):
        monkeypatch.setattr(sb, "_records", lambda held=held, read=read, printed=printed: (held, read, printed))
        assert (sb.unproven_ground(at, lot) is None) is tried
    assert rules8.reason_words("ground_unproven")


def test_the_named_lot_is_one_whose_ground_is_not_proven() -> None:
    assert sb.unproven_ground("1S1E12CA  -03700", box(0, 0, 100, 388.15))
    assert sb.unproven_ground("1N2E22CC  -05900", box(0, 0, 100, 417.4)) is None  # read as sound


STREET_LINES = [[0, 0, 160, 0, "F"], [160, 0, 160, 220, "S"], [160, 220, 0, 220, "R"], [0, 220, 0, 0, "S"]]


def _glazed(monkeypatch, body, *, zone="RM1", row=None, swap=None, but=()):
    """:func:`sb.windows` of the standard 80 x 25 building standing as ``body``,
    less the approved building options in ``but``."""
    from flats.ingest import window_check as wc

    rules = dataclasses.replace(wc.load_rules(), approved=wc.load_rules().approved - set(but))

    monkeypatch.setattr(quadfit, "row_for", lambda s: {
        "TLID": "x", "layer_id": PDX, "zone": zone, "design": next(iter(wc.load_glass())), "observed": "{}",
        "foundation_cap": json.dumps({"best": "A", "height_in": 8}), "flags": "[]",
    })
    monkeypatch.setattr(sb, "_window_rules", lambda _: (rules, wc.load_glass(), None, swap))
    monkeypatch.setattr(sb, "other_face", lambda s, terrain: None)
    return sb.windows(object(), {"building": _ring(body)}, row or {"edges_json": json.dumps(STREET_LINES)}, None)


def test_each_building_owes_its_street_walls_their_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """1N1E36BD -00500 and 1S1E31BB -15600: the second building's bare end faced the
    street, and the pass has no assign step to ask."""
    along, end_on = box(40, 10, 120, 35), box(40, 10, 65, 90)
    assert _glazed(monkeypatch, along).short is None
    assert "too little window" in _glazed(monkeypatch, end_on).short
    assert _glazed(monkeypatch, end_on, zone="CM1").short is None  # a fourplex owes none there
    assert "not checked" in _glazed(monkeypatch, along, row={"edges_json": None}).short


def test_a_strip_nobody_settled_is_read_both_ways(monkeypatch: pytest.MonkeyPatch) -> None:
    from flats.ingest import missed_streets, strip_lines

    plain = [[*e[:4], "S" if i == 1 else e[4]] for i, e in enumerate(STREET_LINES)]
    opened = [[*e[:4], "F" if i == 1 else e[4]] for i, e in enumerate(STREET_LINES)]
    row = {"edges_json": json.dumps(plain), strip_lines.OPEN: {"edges_json": json.dumps(opened)}}
    along = box(40, 10, 120, 35)
    assert "too little window" in _glazed(monkeypatch, along, row=row, but=("far_end_ab",)).short
    assert _glazed(monkeypatch, along, row=row).short is None  # the last home's five end windows (FOLLOWUPS 629)
    sure = {**row, missed_streets.KIND: missed_streets.STREET}
    assert _glazed(monkeypatch, along, row=sure, but=("far_end_ab",)).short is None


def test_a_door_on_the_end_needs_the_ground_there(monkeypatch: pytest.MonkeyPatch) -> None:
    """The side-door building answers a bare end where its door is shown to stand; the
    other building and the shared cars must leave its steps room too."""
    body = box(40, 10, 65, 90)
    assert _glazed(monkeypatch, body, swap=lambda *_: "no room").short
    glazed = _glazed(monkeypatch, body, swap=lambda *_: "")
    assert glazed.short is None and glazed.end[0].distance(box(40, 0, 65, 10)) == 0 and glazed.end[1] == (0.0, -1.0)
    own, clear = sb.Building(body, 5.3), sb.Building(box(80, 120, 160, 145), 5.3)
    near = sb.Building(box(40, -19, 65, 6), 5.3)
    assert sb._end_door_misses((glazed, own), (sb.Windows(), clear), box(100, 0, 110, 10)) == []
    assert sb._end_door_misses((glazed, own), (sb.Windows(), near), box(100, 0, 110, 10))
    assert sb._end_door_misses((glazed, own), (sb.Windows(), clear), box(45, 0, 55, 8))


def test_a_building_not_designed_yet_saves_no_second_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """FOLLOWUPS 629: streets at both ends need the side door and the five far-end windows."""
    from flats.ingest import window_check as wc

    row = {"edges_json": json.dumps([[*e[:4], "F" if i in (1, 3) else e[4]] for i, e in enumerate(STREET_LINES)])}
    along = box(40, 10, 120, 35)
    waiting = dataclasses.replace(wc.load_rules(), undesigned=(frozenset({"side_door", "far_end_ab"}),))
    monkeypatch.setattr(wc, "load_rules", lambda: waiting)
    got = _glazed(monkeypatch, along, row=row, swap=lambda *_: "")
    assert "that version of the building is not designed yet" in got.short
    designed = dataclasses.replace(waiting, undesigned=())
    monkeypatch.setattr(wc, "load_rules", lambda: designed)
    assert _glazed(monkeypatch, along, row=row, swap=lambda *_: "").short is None


@dataclasses.dataclass(frozen=True)
class _Value:
    value: str


@dataclasses.dataclass(frozen=True)
class _Ruled:
    values: dict

    def get(self, name):
        return self.values[name].value


@dataclasses.dataclass(frozen=True)
class _Drawn:
    drawing: dict
    rules: _Ruled
    foundation: dict | None = None


def _standing(rise: float, monkeypatch: pytest.MonkeyPatch, *, faces: str = "not_required"):
    """One building drawn on flat ground, its foundation read there, and ground that
    rises ``rise`` ft per ft north."""
    from flats.foundation import doors
    from flats.ingest import foundation_cap as fc
    from flats.tests.test_foundation_cap import STREET as LINES, _Plane

    def facts_of(s, *, terrain, streets, **_):
        asked.append(streets()[0])
        return fc.facts_for(s.drawing, terrain=terrain, streets=tuple(streets()), lot=box(7649950, 679950, 7650100, 680150),
                            required=doors.entrance_required(s.rules), classes=("B", None))

    asked: list = []
    monkeypatch.setattr(sb, "ASKED", asked, raising=False)
    fc._CACHE.clear()
    monkeypatch.setattr(fc, "dem_of", lambda terrain: terrain)
    monkeypatch.setattr(fc, "facts_of", facts_of)
    monkeypatch.setattr(quadfit, "cap_inputs", lambda s: {"streets": lambda: LINES})
    s = _Drawn({"building": _ring(box(7650000, 680020, 7650080, 680045))}, _Ruled({"entrance_faces_street": _Value(faces)}))
    return dataclasses.replace(s, foundation=facts_of(s, terrain=_Plane(0.0), streets=lambda: LINES)), _Plane(rise)


def test_doors_no_code_places_may_stand_on_the_other_long_wall(monkeypatch: pytest.MonkeyPatch) -> None:
    s, flat = _standing(0.0, monkeypatch)
    got = sb.other_face(s, flat)
    assert {got["door_face"], s.foundation["door_face"]} == {"street", "away"}
    assert got["door_face_rule"] == s.foundation["door_face_rule"]
    # The street runs south of it: the near long wall is y = 680020, the far one 680045.
    assert {y for y in sb.ASKED[-1][1::2]} == {680045 if s.foundation["door_face"] == "street" else 680020}
    # Read there, never taken as read: too steep, no ground held, or a code that picks the wall.
    assert sb.other_face(*_standing(0.3, monkeypatch)) is None
    assert sb.other_face(s, None) is None
    assert sb.other_face(*_standing(0.0, monkeypatch, faces="required")) is None


def test_the_other_wall_is_asked_only_where_the_first_is_short(monkeypatch: pytest.MonkeyPatch) -> None:
    """1S2E01AA -04200: the back of the second building faced the street, and the plan
    turned end for end has its front there."""
    asked = []

    def face(s, terrain):
        asked.append(s)
        return {"door_face": "street", "door_face_rule": "more_open_lot", "height_in": 40}

    monkeypatch.setattr(sb, "_windows", lambda a, row, terrain: sb.Windows(
        "short" if json.loads(a["foundation_cap"])["door_face"] == "away" else None))
    monkeypatch.setattr(sb, "other_face", face)
    for first, turned in (("street", False), ("away", True)):
        monkeypatch.setattr(quadfit, "row_for", lambda s, first=first: {"foundation_cap": json.dumps({"door_face": first})})
        got = sb.windows(object(), {}, {}, None)
        assert got.short is None and got.turned is turned and (got.run_ft > 0) is turned
    assert len(asked) == 1
    monkeypatch.setattr(sb, "other_face", lambda s, terrain: None)
    assert sb.windows(object(), {}, {}, None).short == "short"
