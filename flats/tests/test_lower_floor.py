"""The floor set lower into a slope (FOLLOWUPS 528; Steph 2026-12-24)."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest
import shapely

from flats.fit.searches import Searches
from flats.foundation import cap as caps
from flats.foundation import ground as grounds
from flats.foundation import lot, lowered, measure, model, record, support
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import foundation_cap as fc
from flats.ingest import low_wall, lower_floor
from flats.rules import yard_walls
from flats.score.flags import Bind, Colour
from flats.tests.test_foundation_cap import STREET as SOUTH
from flats.tests.test_foundation_cap import _fresh, _Plane, green  # noqa: F401 -- the fixtures

pytestmark = pytest.mark.unit

S = foundation_settings.load()


def _plane(along: float, across: float):
    return grounds.plane(S, along, across)


# --- the ground, the wall and the cost ---------------------------------------------


def test_steph_s_depths_least_first() -> None:
    assert S.lower_steps_in == (6, 12, 18, 24)


def test_a_cross_slope_worked_by_hand() -> None:
    """4 ft of fall across the 24.74 ft of depth, 24 in lower: the front wall's
    ground stands 24 in over the dug level, and 5 ft farther out 4 x 5 / 24.74 =
    0.81 ft (9.7 in) more. The dig is the wedge from there to where the ground meets
    the dug level, 12.37 ft in: half of 2.81 x 17.37 is 24.4 sq ft, over the 79.73 ft
    of front 72 cu yd, and what the ends add."""
    low = measure.measure_lowered(_plane(0, 4), 24, S).lowered
    assert low.wall_max_in == pytest.approx(33.7, abs=0.2)
    assert 72 < low.dig_yd3 < 82
    assert len(low.doors) == 4 and {d.face for d in low.doors} == {"front"}
    # Six risers up to 38.7 in: a landing of 36 in and five treads of 11.
    assert {(d.risers, d.run_in) for d in low.doors} == {(6, 91.0)}
    # Where the ground is only 21.7 in up they stop within the 5 ft dug.
    assert {(d.risers, d.run_in) for d in measure.measure_lowered(_plane(0, 4), 12, S).lowered.doors} == {(3, 60.0)}


def test_each_inch_lower_takes_an_inch_off_the_downhill_doors() -> None:
    g = _plane(0, 4)
    today = lot.run_lot(g, S)["A dry"].highest_door_in
    for depth in S.lower_steps_in:
        got = lot.assess(measure.measure_lowered(g, depth, S), S, group=support.ORDINARY)
        assert got["A dry"].highest_door_in == pytest.approx(today - depth, abs=0.05)
        assert got.applicable == ("A dry", "A wet")


def test_the_lowered_floor_opens_a_lot_over_the_cap_and_its_cost_follows() -> None:
    g = _plane(0, 4)
    assert lot.run_lot(g, S).cap.state == caps.RED
    m = measure.measure_lowered(g, 24, S)
    got = lot.assess(m, S, group=support.ORDINARY)
    assert got.cap.state == caps.FITS and got.cap.best == "A dry"
    names = {ln.name: ln for ln in got["A dry"].cost.lines}
    assert set(low_wall.ADDED) <= set(names)
    haul = names["digging hauled away, lower floor"]
    assert haul.quantity == pytest.approx(lowered.works(m.lowered, S).haul_yd3) and haul.quantity > m.lowered.dig_yd3 * 1.25
    assert any("24 in lower" in n for n in got.notes)


def test_steps_up_past_six_fail_as_steps_down_do() -> None:
    """8 ft across: at 18 in lower the doors up the slope need seven steps."""
    m = measure.measure_lowered(_plane(0, 8), 18, S)
    r = model.slab(m, S)
    assert r.up_over_cap(S.cap_risers) is not None and r.over_cap


def test_flat_ground_lowered_needs_a_pit_all_round_and_today_s_floor_none() -> None:
    m = lot.run_lot(_plane(0, 0), S).measured
    assert m.lowered is None
    assert not any(ln.name in low_wall.ADDED for ln in lot.run_lot(_plane(0, 0), S)["A dry"].cost.lines)


def test_a_record_keeps_the_lowered_floor_and_an_old_one_reads_as_before() -> None:
    m = measure.measure_lowered(_plane(0, 4), 18, S)
    doc = record.document(m, drawing="x", measured_at="t")
    assert record.measured_of(doc).lowered == m.lowered
    (back,) = record.documents_from_tables(record.table_rows(doc))
    assert record.measured_of(back).lowered == m.lowered
    plain = record.document(measure.measure(_plane(0, 4), S), drawing="x", measured_at="t")
    assert "lowered" not in json.dumps(plain) and record.measured_of(plain).lowered is None


# --- on the drawing ---------------------------------------------------------------

#: An 80 x 25 building, the street 20 ft south of it, uphill to the north.
RING = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
STREET = ((-50.0, -20.0, 150.0, -20.0),)
WIDE = shapely.box(-50, -20, 150, 120)


def _low(*, lot_=WIDE, street=None, other=None, kept=None, place="or/clackamas/milwaukie", rise=4.0, depth=18, **kw):
    g = _plane(0, -rise)  # the back is uphill
    m = measure.measure_lowered(g, depth, S)
    ground = low_wall.WallGround(yard_walls.rule_for(place), street or lot_, other or lot_, kept or lot_, "k")
    wall = tuple(lowered.wall_line(g, m.lowered.level_z, S))
    return low_wall.Low(m.lowered, wall, ground, ring=RING, **kw), model.slab(m, S)


def _room(low, r, *, lot_=WIDE, court=None, standoff=5.0, yards=None):
    return fc.stair_room_of(frame(RING, STREET), r, S, lot=lot_, court=court, lane=None, standoff_ft=standoff,
                            beside=False, yards=yards, low=low)


def _said(room):
    return {(h["door"], h["hits"]) for h in room["hits"]}


def test_a_wall_and_its_steps_with_room_hit_nothing() -> None:
    low, r = _low(depth=24)
    room = _room(low, r)
    assert room["hits"] == [] and "tight" not in room
    got = room[fc.LOWER]
    assert got["wall_ft"] > 80 and len(got["doors_up"]) == 4 and got["unread"] is None
    assert "24 in lower" in got["words"] and "$" in got["words"] and got["cars_behind"] == []


def test_steps_up_longer_than_the_gap_land_on_the_parking() -> None:
    """24 in lower the steps up run 7.6 ft: past the 5 ft left beside parking."""
    court = [[0.0, 25.0], [92.0, 25.0], [92.0, 72.0], [0.0, 72.0], [0.0, 25.0]]
    deep, shallow = _low(depth=24), _low(depth=6)
    room = _room(*deep, court=court)
    assert {k for _, k in _said(room)} == {fc.COURT} and all(h.get("up") for h in room["hits"])
    assert room["hits"][0]["by_ft"] == pytest.approx(91 / 12 - 5, abs=0.3)
    assert room["need"]["court_ft"] == pytest.approx(91 / 12, abs=0.01)
    assert "steps up from the dug ground" in fc._hit_words(room["hits"])
    assert _said(_room(*shallow, court=court)) == set()
    # The cars stand right behind the wall, and the lot says so.
    assert _room(*shallow, court=court)[fc.LOWER]["cars_behind"]


def test_a_wall_dug_past_the_lot_line_is_never_within_a_tolerance() -> None:
    near = shapely.box(-50, -20, 150, 25 + 4.7)
    low, r = _low(lot_=near, depth=6)
    room = _room(low, r, lot_=near)
    wall = [h for h in room["hits"] if h.get("wall")]
    assert wall and wall[0]["hits"] == fc.LOT_LINE and wall[0]["by_ft"] <= 0.4
    assert "tight" not in room and "shared_ft" not in room


def test_a_place_that_lets_no_wall_in_a_yard_keeps_it_out() -> None:
    yard = shapely.box(-50, -20, 150, 27)  # the lot less a rear yard the wall stands in
    for place, hits in (("or/clackamas/canby", {fc.YARD}), ("or/washington/beaverton", set())):
        low, r = _low(place=place, other=yard)
        assert {h["hits"] for h in _room(low, r)["hits"]} == hits, place
    # Land given up to the street, or a planted strip, takes no wall anywhere.
    low, r = _low(kept=yard)
    assert {h["hits"] for h in _room(low, r)["hits"]} == {fc.YARD}


def test_no_wall_stands_in_the_utility_easement_the_screen_assumes(monkeypatch) -> None:
    """The steps keep out of it (step_projections.setbacks_kept) and so does the
    wall: Beaverton lets nothing of the kind into one without an encroachment
    permit (60.50.15.txt#L4). Read 2026-12-25 off four opened lots whose
    wall stood in the 10 ft along the street."""
    from flats.geom.envelope import Setbacks
    from flats.ingest import quadfit as q

    cut = []
    monkeypatch.setattr(q, "_stair_ground", lambda s, here, sb: cut.append(sb) or WIDE)
    monkeypatch.setattr(q, "lot_line_buffer_ft", lambda rules: 0.0)

    def kept(place, easement_ft):
        cut.clear()
        s = SimpleNamespace(rules=SimpleNamespace(jurisdiction=place),
                            envelope=SimpleNamespace(setbacks=Setbacks(front_ft=15.0, side_ft=5.0), geom=WIDE))
        q._wall_ground(s, SimpleNamespace(lot_geom=WIDE, edges=[], facts=SimpleNamespace(easement_street_ft=easement_ft)))
        return cut[-1].front_ft

    assert kept("or/washington/beaverton", 10.0) == 10.0
    assert kept("or/washington/beaverton", None) == 0.0
    assert kept("or/washington/sherwood", None) == 8.0  # its own bar beside the street


def test_a_wall_dug_on_or_across_a_public_pipe_is_said() -> None:
    """The building keeps off it (FOLLOWUPS 514, 533) and the wall 5 ft further
    out is dug as deep: a main in that gap, or under the wall. Wires overhead
    are no bar."""
    from flats.geom.utility_ground import Part, Reading

    def said(kind, at, off, paving=""):
        main = Part(kind, "a public main", off, None, shapely.LineString([(-50, at), (150, at)]), paving)
        low, r = _low()
        low = dataclasses.replace(low, ground=dataclasses.replace(low.ground, pipes=Reading((main,)).no_wall))
        room = _room(low, r)
        assert room["hits"] == []  # never RED for this alone
        return room[fc.LOWER]["pipes"]

    # The wall is dug from the back, at 25 ft, to 30 ft.
    for at, off in ((27.5, 1.0), (31.0, 1.4), (35.0, 7.5)):
        assert said("main", at, off) == ["a public main"], at
    assert said("main", 40.0, 7.5) == []
    assert said("power", 27.5, 10.0, "note") == []
    assert said("power", 27.5, 10.0, "approval") == ["a public main"]


def test_portland_s_street_wall_rule_stops_where_the_site_falls_from_the_street() -> None:
    """33.110.280: 4 ft from the bottom of the footing, so 36 in held; a
    street yard on ground that slopes down from the street is let off."""
    yard = shapely.box(-50, -20, 150, 27)
    for below, hits in ((False, {fc.YARD}), (True, set())):
        low, r = _low(place="or/multnomah/portland", street=yard, rise=6.0, depth=24, below_street=below)
        assert low.low.wall_max_in > 36
        assert {h["hits"] for h in _room(low, r)["hits"] if h.get("wall")} == hits


def test_the_drive_keeps_off_the_wall_as_off_the_steps() -> None:
    asked = []
    low, r = _low()
    fc.stair_room_of(frame(RING, STREET), r, S, lot=WIDE, court=None, lane=None, standoff_ft=5.0, beside=False,
                     drive=lambda shape: asked.append(shape), low=low)
    assert asked[0].bounds[3] >= 30.0  # the 5 ft behind the back wall


def test_a_street_above_the_drain_is_said() -> None:
    low, r = _low()
    high = dataclasses.replace(low, street=((0.0, -20.0, low.low.natural_high_z + 3),), slab_z=low.low.level_z + 8 / 12)
    got = low_wall.facts_of(frame(RING, STREET), high, r, S, paving=())
    assert got["drain"]["uphill"] and got["drain"]["needs_in"] == pytest.approx(12 + 0.02 * 20 * 12, abs=0.1)
    assert "another way out" in got["words"]


# --- the colour ---------------------------------------------------------------------


def _checked(s, depth, place, rise=0.1, pipes=()):
    whole = shapely.box(7649900, 679900, 7650150, 680150)
    ground = low_wall.WallGround(yard_walls.rule_for(place), whole, whole, whole, (place, bool(pipes)), pipes)
    with lowered.to(depth):
        return fc.checked(s, terrain=_Plane(rise), streets=lambda: SOUTH, street_lines=SOUTH, lot_geom=whole,
                          classes=("FIRM", None), tlid="x", wall_ground=ground)


def test_opened_lower_is_green_with_its_note_and_yellow_where_walls_are_unread(green) -> None:  # noqa: F811
    assert _checked(green, 0, "or/clackamas/milwaukie").signed.colour is Colour.red
    out = _checked(green, 24, "or/clackamas/milwaukie")
    assert out.signed.colour is Colour.green and [f.code for f in out.signed.flags] == [fc.LOWER_FLAG]
    assert out.foundation[fc.LOWER]["lower_in"] == 24 and "cu yd" in out.signed.flags[0].source
    out = _checked(green, 24, "or/multnomah/gresham")
    assert out.signed.colour is Colour.yellow and fc.LOWER_UNREAD_REASON in out.signed.reasons
    everywhere = (("a public sewer main", shapely.box(7649900, 679900, 7650150, 680150)),)
    out = _checked(green, 24, "or/clackamas/milwaukie", pipes=everywhere)
    assert out.signed.colour is Colour.yellow and fc.LOWER_PIPE_REASON in out.signed.reasons
    assert "a public sewer main" in out.signed.flags[-1].source


def test_one_depth_never_answers_for_another(green) -> None:  # noqa: F811
    heights = [_checked(green, d, "or/clackamas/milwaukie").foundation["height_in"] for d in (0, 6, 12, 18, 24)]
    assert heights == [pytest.approx(heights[0] - d, abs=0.11) for d in (0, 6, 12, 18, 24)]
    assert fc.LOWER not in _checked(green, 0, "or/clackamas/milwaukie").foundation


# --- which lots are asked -------------------------------------------------------------


def _red(s, check=fc.CHECK):
    from flats.score.screen import Triage

    x = dataclasses.replace(s.signed, triage=Triage.red, binds=(Bind(check, 60.0, 51.5, 8.5),))
    return dataclasses.replace(s, signed=x, screening=x, foundation={"state": caps.RED, "over_by_in": 8.5},
                               drawing={**s.drawing, "fits": True})


def _opened(s, colour):
    from flats.score.screen import Triage

    x = dataclasses.replace(s.signed, triage=Triage(colour))
    if colour == "yellow":
        x = dataclasses.replace(x, reasons=("X",), flags=(fc._flag(fc.NEAR_FLAG, fc.NEAR_REASON, "near"),))
    return dataclasses.replace(s, signed=x, screening=x, foundation={"state": caps.FITS, fc.LOWER: {"lower_in": 0}})


@pytest.fixture()
def asked(monkeypatch):
    """The depths screened, with ground that lets every one be."""
    monkeypatch.setattr(lower_floor.steps_elsewhere, "Ground",
                        lambda terrain, lot, end: SimpleNamespace(holds=lambda way: True))
    return []


def _screen(first, asked, answers):
    def run(lot_, designs):
        depth = lowered.ACTIVE.get()
        if depth:
            asked.append(depth)
        return [first if not depth else answers.get(depth, first)] * len(designs)

    return lower_floor.screened(first.lot, [first.design], run, object())


def test_a_lot_not_red_on_its_steps_alone_is_never_asked(green, asked) -> None:  # noqa: F811
    slope, both = _held(green, "SLOPE-GRADE"), _held(green, fc.NEAR_FLAG, "SLOPE-GRADE")
    for first in (green, slope, both, _held(green, fc.STAIR_MOVED_FLAG), _red(green, "fit_ft")):
        assert _screen(first, asked, {6: _opened(green, "green")}) == [first]
    # Nor where another answer of the lot is not RED.
    red = _red(green)
    got = lower_floor.screened(green.lot, [green.design] * 2, lambda lot_, d: [red, slope], object())
    assert got[0] is red and asked == []


def test_a_plan_passed_over_red_on_its_steps_alone_has_the_floor_asked(green, asked) -> None:  # noqa: F811
    """1N1E09BC  -11600 (parallel stalls, 2.8 in over the six steps): the RED kept
    was the 90-degree court's, 'no room for the cars', so no lower floor was tried."""
    lot_ = dataclasses.replace(green.lot, searches=Searches())
    first = dataclasses.replace(_red(green, "fit_ft"), lot=lot_)
    lot_.searches.work.on_steps["another design"] = {0.0}
    assert _screen(first, asked, {6: _opened(green, "green")}) == [first] and asked == []
    lot_.searches.work.on_steps[green.design.id] = {90.0}
    (out,) = _screen(first, asked, {6: _red(green, "fit_ft"), 12: _opened(green, "green")})
    assert out.signed.colour is Colour.green and asked == [6, 12]
    # A lot that is not RED is left as it is.
    asked.clear()
    slope = dataclasses.replace(_held(green, "SLOPE-GRADE"), lot=lot_)
    assert _screen(slope, asked, {6: _opened(green, "green")}) == [slope] and asked == []


def _held(s, *codes):
    """``s`` YELLOW on ``codes`` alone."""
    from flats.score.screen import Triage

    x = dataclasses.replace(s.signed, triage=Triage.yellow, reasons=("X",), flags=tuple(fc._flag(c, "X", "y") for c in codes))
    return dataclasses.replace(s, signed=x, screening=x, foundation={"state": caps.NEAR, "over_by_in": 1.2},
                               drawing={**s.drawing, "fits": True})


@pytest.mark.parametrize("codes", [(fc.NEAR_FLAG,), (fc.ENTRANCE_HELD_FLAG,), (fc.NEAR_FLAG, fc.STAIR_MOVED_FLAG)])
def test_a_door_an_inch_over_is_lowered_as_one_a_foot_over_is(green, asked, codes) -> None:  # noqa: F811
    """1N1E25CB  -01500 (2751 NE Brazee St): a front door 1.2 in over the six
    steps stayed YELLOW, while a lot 8 in over opened 12 in lower."""
    first = _held(green, *codes)
    assert first.signed.colour is Colour.yellow
    (out,) = _screen(first, asked, {6: _opened(green, "yellow"), 12: _opened(green, "green")})
    assert out.signed.colour is Colour.green and asked == [6, 12]
    assert out.foundation[fc.LOWER]["first_over_in"] == 1.2


def test_a_near_miss_is_kept_as_it_came_where_no_depth_is_green(green, asked) -> None:  # noqa: F811
    first = _held(green, fc.NEAR_FLAG)
    other = _held(green, fc.STAIR_MOVED_FLAG)
    other = dataclasses.replace(other, foundation={**other.foundation, fc.LOWER: {"lower_in": 0}})
    (out,) = _screen(first, asked, {6: other, 12: _red(green), 18: other})
    assert out is first and asked == [6, 12, 18, 24]
    # A place whose wall rule is not read is held at every depth: one is enough.
    unread = dataclasses.replace(other, signed=dataclasses.replace(
        other.signed, flags=(fc._flag(fc.LOWER_UNREAD_FLAG, fc.LOWER_UNREAD_REASON, "unread"),)))
    asked.clear()
    (out,) = _screen(first, asked, {6: unread, 12: unread})
    assert out is first and asked == [6]


def test_a_near_miss_beside_a_green_answer_is_not_asked(green, asked) -> None:  # noqa: F811
    first = _held(green, fc.NEAR_FLAG)
    got = lower_floor.screened(green.lot, [green.design] * 2, lambda lot_, d: [first, green], object())
    assert got == [first, green] and asked == []


def test_the_least_depth_that_is_green_is_kept(green, asked) -> None:  # noqa: F811
    red = _red(green)
    (out,) = _screen(red, asked, {12: _opened(green, "yellow"), 18: _opened(green, "green"), 24: _opened(green, "green")})
    assert out.signed.colour is Colour.green and asked == [6, 12, 18]
    assert out.foundation[fc.LOWER]["tried"] == [6, 12, 18] and out.foundation[fc.LOWER]["first_over_in"] == 8.5


def test_with_no_green_the_least_yellow_and_with_neither_the_red_stands(green, asked) -> None:  # noqa: F811
    red = _red(green)
    (out,) = _screen(red, asked, {12: _opened(green, "yellow"), 24: _opened(green, "yellow")})
    assert out.signed.colour is Colour.yellow and out.foundation[fc.LOWER]["tried"] == [6, 12]
    # One within the six steps before a shallower one still just over them.
    clean = _opened(green, "yellow")
    clean = dataclasses.replace(clean, signed=dataclasses.replace(
        clean.signed, flags=(fc._flag(fc.STAIR_MOVED_FLAG, fc.STAIR_MOVED, "moved"),)))
    (out,) = _screen(red, asked, {6: _opened(green, "yellow"), 12: clean, 18: clean})
    assert out.signed.colour is Colour.yellow and out.foundation[fc.LOWER]["tried"] == [6, 12]
    (out,) = _screen(red, asked, {})
    assert out is red and lowered.ACTIVE.get() == 0


def test_of_the_yellow_depths_one_not_held_for_its_side_door_is_kept(green, asked) -> None:  # noqa: F811
    """1S101DD02200: held for its side door 12 in down, and at 18 and 24 in its
    doors face the street with another hold left. The six steps come first."""
    def at(*codes):
        s = _held(green, *codes)
        return dataclasses.replace(s, foundation={**s.foundation, fc.LOWER: {"lower_in": 0}})

    side, clear, near = at(lower_floor.SIDE_DOOR), at(fc.STAIR_MOVED_FLAG), at(fc.NEAR_FLAG)
    for answers, kept, tried in (
        ({12: side, 18: clear, 24: clear}, clear, [6, 12, 18]),
        ({6: near, 12: side, 18: side}, side, [6, 12]),
        ({6: side, 12: near}, side, [6]),
        ({6: clear, 12: side}, clear, [6]),
    ):
        (out,) = _screen(_red(green), asked, answers)
        assert out.signed is kept.signed and out.foundation[fc.LOWER]["tried"] == tried
    (out,) = _screen(_red(green), asked, {6: side, 24: _opened(green, "green")})
    assert out.signed.colour is Colour.green


def test_townhouses_kept_over_a_building_red_on_its_steps_have_the_floor_asked(green, asked) -> None:  # noqa: F811
    """FOLLOWUPS 369: the YELLOW townhouses were kept over the apartment
    building's RED, so the floor that lot would have been asked never was."""
    lot_ = dataclasses.replace(green.lot, searches=Searches())
    lot_.searches.work.on_steps[green.design.id] = {90.0}

    def first(kept, colour):
        return dataclasses.replace(
            _held(green, "SLOPE-GRADE"), lot=lot_, forms={"kept": kept, "apartment": {"colour": colour}, "townhomes": {"colour": "yellow"}})

    ours, opened = first("townhomes", "red"), {6: _opened(green, "yellow"), 12: _opened(green, "green")}
    (out,) = _screen(ours, asked, opened)
    assert out.signed.colour is Colour.green and asked == [6, 12]
    # For a GREEN alone: with none the townhouses stand as they came.
    (out,) = _screen(ours, asked, {6: _opened(green, "yellow")})
    assert out is ours
    asked.clear()
    for other in (first("apartment", "red"), first("townhomes", "yellow")):
        assert _screen(other, asked, opened) == [other]
    lot_.searches.work.on_steps.clear()  # its building never came down to its steps
    assert _screen(ours, asked, opened) == [ours] and asked == []


def test_ground_too_steep_at_a_depth_is_not_screened_there(green, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(lower_floor.steps_elsewhere, "Ground",
                        lambda terrain, lot, end: SimpleNamespace(holds=lambda way: lowered.ACTIVE.get() >= 18))
    asked: list[float] = []
    (out,) = _screen(_red(green), asked, {})
    assert asked == [18, 24]


def test_each_depth_starts_with_nothing_held_and_is_handed_what_is_read_alike(green, asked) -> None:  # noqa: F811
    """The scan's cost: the ground and the drives are the same at every depth.
    The count that stops a search is every depth's, as if each had worked it all out."""
    red, seen, worked = _red(green), [], []

    def run(lot_, designs):
        held = lot_.searches
        assert held.sought == 0 and not held._answers
        held.kept("place", 1, lambda: worked.append(1), 100)
        seen.append((held.work, held.work.done))
        return [red]

    lower_floor.screened(dataclasses.replace(green.lot, searches=Searches()), [green.design], run, object())
    base, *depths = seen
    assert len(worked) == 1 and [done for _work, done in depths] == [100, 200, 300, 400]
    assert len({id(work) for work, _done in depths}) == 1 and depths[0][0] is not base[0]


def test_the_other_form_is_asked_on_the_floor_the_plan_stands_on(green) -> None:  # noqa: F811
    """A lot opened 12 in lower has its townhouses screened to the end for the
    record (FOLLOWUPS 369) 12 in lower too, with nothing held from today's
    floor; any other lot's as it stood."""
    lot_, seen = dataclasses.replace(green.lot, searches=Searches()), []

    def run(here, designs):
        seen.append((lowered.ACTIVE.get(), here.searches is lot_.searches))
        return [green]

    lower = dataclasses.replace(green, foundation={fc.LOWER: {"lower_in": 12.0}})
    assert lower_floor.stood_as(lower, lot_, [green.design], run) == [green]
    assert lower_floor.stood_as(green, lot_, [green.design], run) == [green]
    assert seen == [(12.0, False), (0.0, True)] and lowered.ACTIVE.get() == 0


def test_the_bare_ground_reads_the_lowered_floor() -> None:
    from flats.fit.slope import FINE
    from flats.ingest.steps_elsewhere import Ground

    class Plane(_Plane):
        def z_reader(self, ring, *, coarse=False):
            z, _, cell = super().z_reader(ring)
            return z, next(iter(FINE)), cell

    ring = [[7650000.0, 680000.0], [7650080.0, 680000.0], [7650080.0, 680025.0], [7650000.0, 680025.0]]
    got = Ground(Plane(0.2), shapely.box(7649950, 679950, 7650150, 680150))
    today = got.worst_in(ring)
    with lowered.to(18):
        assert got.worst_in(ring) == pytest.approx(today - 18, abs=0.01)
    with lowered.to(240):
        assert got.worst_in(ring) == pytest.approx(S.slab_top_in)
