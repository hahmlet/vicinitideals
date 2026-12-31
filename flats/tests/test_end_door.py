"""One front door on the building's street end (FOLLOWUPS 179).

Steph 2026-12-27 (rulings.yaml ``2026-12-27-street-end-front-door``): "Side
door entrance is approved." Covered here: where the place's own text takes one
such door (``flats/config/end_door.yaml``), the building's one handedness, the
door's steps and the wall they stand on, the 3 ft its wall keeps, and the whole
screen of a lot that fits only end-on.
"""

from __future__ import annotations

import dataclasses
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest
import shapely
from shapely.geometry import box

from flats.foundation import doors, measure, model
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import end_door, end_spot
from flats.ingest import foundation_cap as fc
from flats.ingest.quadfit import townhouse
from flats.ingest.wall_openings import gap_ft
from flats.rules import end_door as table
from flats.score import relief, slack
from flats.score.flags import Colour, registry
from flats.score.screen import CLOSER_LOOK_ENTRANCE_SIDE, END_DOOR, END_DOOR_NO_PLAN
from flats.tests.test_door_far import _said
from flats.tests.test_entrance_orientation import POD
from flats.tests.test_fire import X0, Y0, bridge_row

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


# --- the table: whose text one door meets ----------------------------------------


def _flat(text: str) -> str:
    return "".join(text.split())


@pytest.mark.parametrize("place", table.load().places, ids=lambda p: f"{p.layer}:{p.section}")
def test_each_places_words_are_on_the_lines_it_cites(place) -> None:
    assert _flat(place.says) in _flat(_said(place.entrance))


@pytest.mark.parametrize("held", table.load().held, ids=lambda h: h.document)
def test_each_held_texts_words_are_on_the_lines_it_cites(held) -> None:
    assert _flat(held.says) in _flat(_said(held.quote)) and held.quote.startswith(held.document)


def test_every_place_and_every_held_text_answers_some_zone(corpus) -> None:
    """An entry whose document no zone's entrance rule quotes any more would
    go quiet: this says so."""
    places, held = set(), set()
    for layer_id, layer in corpus.layers.items():
        for zone in layer.zones:
            got = corpus.resolve(layer_id, zone)
            if got.get("entrance_faces_street") not in ("required", "required_named", "required_transit"):
                continue
            answer = table.read(got, POD)
            if answer.passes:
                places.add((answer.place.layer, answer.place.section))
            else:
                held.update(h.document for h in table.load().held if f"({h.quote})" in answer.why)
    assert places == {(p.layer, p.section) for p in table.load().places}
    assert held == {h.document for h in table.load().held}


@pytest.mark.parametrize(
    ("layer", "zone", "passes"),
    [
        ("or/multnomah/portland", "R5", True),
        ("or/multnomah/portland", "RM1", True),
        ("or/washington/hillsboro", "R-7", False),
        ("or/multnomah/gresham", "LDR-5", False),
        ("or/clackamas/milwaukie", "DMU", False),
        # Five listed design features on the street end (test_street_features.py).
        ("or/clackamas/oregon-city", "R-6", True),
        ("or/clackamas/oregon-city", "MUC-1", False),
        ("or/clackamas/milwaukie", "R-MD", False),
    ],
)
def test_where_one_door_is_enough(corpus, layer, zone, passes) -> None:
    got = table.read(corpus.resolve(layer, zone), POD)
    assert got.passes is passes and (got.why is None) is passes


def test_townhouses_never_pass(corpus) -> None:
    got = table.read(corpus.resolve("or/multnomah/portland", "R5"), townhouse(POD))
    assert got == table.Answer(why=table.TOWNHOUSES)


def test_the_one_building_is_asked_where_the_answer_shown_is_the_townhouses(corpus) -> None:
    r5 = corpus.resolve("or/multnomah/portland", "R5", ("unit_lots",))
    assert table.read(r5, townhouse(POD), building=True).passes
    held = corpus.resolve("or/washington/hillsboro", "R-7", ("unit_lots",))
    assert not table.read(held, townhouse(POD), building=True).passes


def test_a_place_not_read_never_passes(corpus) -> None:
    rules = dataclasses.replace(corpus.resolve("or/multnomah/portland", "R5"), jurisdiction="or/nowhere/else")
    assert table.read(rules, POD).why == table.load().unread


# --- the building is handed ---------------------------------------------------------


def _ring(turn_deg: float) -> list[list[float]]:
    """The building, 80 by 25 ft, its long side turned from east."""
    a = math.radians(turn_deg)
    pts = [(0.0, 0.0), (80.0, 0.0), (80.0, 25.0), (0.0, 25.0), (0.0, 0.0)]
    return [[x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)] for x, y in pts]


@pytest.mark.parametrize("turn", [0.0, 37.0, 90.0, 180.0, 250.0])
@pytest.mark.parametrize("end", ["near", "far"])
@pytest.mark.parametrize("street", [((-500.0, -90.0, 500.0, -90.0),), ((-90.0, -500.0, -90.0, 500.0),)])
def test_the_other_doors_face_right_as_seen_from_the_street(turn, end, street) -> None:
    a = math.radians(turn)
    way = 1.0 if end == "far" else -1.0
    looks = (way * math.cos(a), way * math.sin(a))
    fr = frame(_ring(turn), street)
    turned, rule = doors.choose(fr, required=False, end=looks)
    fr = fr.turned() if turned else fr
    assert rule == doors.STREET_END
    # Home 1's end, the first from the left along the front, is the street end.
    left = (fr.fl[0] - fr.fr[0], fr.fl[1] - fr.fr[1])
    assert left[0] * looks[0] + left[1] * looks[1] == pytest.approx(80.0, abs=0.5)
    # Someone in the street looks the other way; their right hand is a quarter
    # turn clockwise of that, and it is where the front looks.
    seen = (-looks[0], -looks[1])
    right = (seen[1], -seen[0])
    out = (fr.fl[0] - fr.bl[0], fr.fl[1] - fr.bl[1])
    assert out[0] * right[0] + out[1] * right[1] == pytest.approx(25.0, abs=0.5)


def test_home_ones_one_door_is_on_the_end_near_the_back_corner() -> None:
    """The factory's answers of 2026-12-27: 225.0 in from the front corner of
    the framing, 71.9 in from the back one, and no back door on home 1."""
    s = foundation_settings.end_door()
    got = measure.door_points(s)
    plain = measure.door_points(foundation_settings.load())
    (end,) = [p for p in got if p[0] == measure.STREET_END]
    assert end[1] == 0.0 and end[2] * 12 == pytest.approx(225.0, abs=0.1)
    assert (s.width_ft - end[2]) * 12 == pytest.approx(71.9)
    assert measure.door_at(*end[:2], s) == end[1:]
    for face in ("front", "back"):
        assert [p for p in got if p[0] == face] == [p for p in plain if p[0] == face][1:]
    results = [_door(face, x, 2) for face, x, _ in got]
    assert [model.door_name(d, results) for d in results] == [
        "front door 1, on the street end", "front door 2", "front door 3", "front door 4",
        "back door 2", "back door 3", "back door 4"]


def test_the_doors_place_is_the_design_files() -> None:
    """Moved there, it moves everywhere; and it keeps its distance from the
    back corner, not the front one."""
    s = foundation_settings.end_door()
    moved = s.replace(end_door_from_back_in=60.0)
    assert measure.door_points(moved)[0][2] == pytest.approx(s.width_ft - 5.0)
    assert moved.end_door_edge_ft < s.end_door_edge_ft == pytest.approx(7.62, abs=0.01)


def test_a_record_measured_with_the_end_door_is_read_as_one() -> None:
    """A record without the door never depends on where it is; one with it does."""
    from flats.foundation import record

    plain, end = foundation_settings.load(), foundation_settings.end_door()
    assert measure.geometry_of(plain) == measure.geometry_of(plain.replace(end_door_from_back_in=60.0))
    doc = {"record_version": record.RECORD_VERSION, "lot": {"geometry": json.dumps(dict(measure.geometry_of(end)))}}
    assert record.staleness(doc, plain) is None
    assert record.staleness(doc, plain.replace(end_door_from_back_in=60.0)) == ("end_door_from_back_in",)


def test_the_steps_search_reads_the_ground_at_the_end_door() -> None:
    """The search for a spot whose steps clear asks the same doors, either way round."""
    from flats.ingest.steps_elsewhere import Ground
    from flats.tests.test_steps_elsewhere import FLAT, LOT

    s = foundation_settings.end_door()
    one, other = Ground(FLAT, LOT, end=True)._doors
    assert [tuple(p) for p in one] == [(x, y) for _face, x, y in measure.door_points(s)]
    assert np.allclose(other, np.array([s.length_ft, s.width_ft]) - one)
    assert len(Ground(FLAT, LOT)._doors[0]) == 8


# --- its steps -----------------------------------------------------------------------


def _door(face: str, x_ft: float, units: int) -> model.DoorResult:
    return model.DoorResult(face, x_ft, 30.0, units + 1, 0.0, False, False, 0.0, units=units)


@pytest.mark.parametrize(("ahead_ft", "clear"), [(12.0, True), (2.0, False)])
def test_the_end_doors_steps_run_out_toward_the_street(ahead_ft, clear) -> None:
    """The unit stands off the end wall: on the lot where the front yard has
    room for it, past the lot line where it has not."""
    ring = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
    fr = frame(ring, ((-50.0, -20.0, 150.0, -20.0),))  # fronts south, home 1's end west
    assert fr.fl == pytest.approx((0.0, 0.0))
    room = fc.stair_room_of(
        fr, SimpleNamespace(doors=[_door(measure.STREET_END, 0.0, 2)]), foundation_settings.end_door(),
        lot=box(-ahead_ft, -1.0, 81.0, 26.0), court=None, lane=None, standoff_ft=5.0, beside=False,
    )
    assert bool(room["hits"]) is not clear
    if not clear:
        (hit,) = room["hits"]
        assert hit["hits"] == fc.LOT_LINE and hit["door"] == "front door 1, on the street end"


# --- the wall's 3 ft ------------------------------------------------------------------


def test_the_street_ends_wall_is_measured_to_the_side_line() -> None:
    from flats.geom.edges import Edge, EdgeClass

    ring = [[0.0, 0.0], [80.0, 0.0], [80.0, 25.0], [0.0, 25.0], [0.0, 0.0]]
    side = Edge(-2.0, -50.0, -2.0, 90.0, 140.0, 90.0, EdgeClass.side)
    assert gap_ft(ring, [side], (), 80.0) > 2.0
    assert gap_ft(ring, [side], (), 80.0, (-1.0, 0.0)) == 2.0
    assert gap_ft(ring, [side], (), 80.0, (1.0, 0.0)) > 2.0


# --- the whole screen ------------------------------------------------------------------


def test_the_note_never_moves_the_colour() -> None:
    kind = registry()["END-DOOR"]
    assert kind.severity < 3 and kind.raised_from == (END_DOOR,)


def _screen(corpus, tmp_path, wide: float, deep: float, zone: str = "R5", utility=None):
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.tests.dem import plane, write_dem
    from flats.fit.slope import Terrain

    edges = [
        [X0, Y0, X0 + wide, Y0, "F"],
        [X0 + wide, Y0, X0 + wide, Y0 + deep, "S"],
        [X0 + wide, Y0 + deep, X0, Y0 + deep, "R"],
        [X0, Y0 + deep, X0, Y0, "S"],
    ]
    lot_box = box(X0, Y0, X0 + wide, Y0 + deep)
    row = bridge_row(
        TLID="1S2E20AA  -99179", zone=zone, area_sqft=wide * deep, lot_depth_ft=deep, frontage_ft=wide,
        lot_width_ft=wide, edges_json=json.dumps(edges),
        wkb=shapely.to_wkb(box(X0 + 5, Y0 + 10, X0 + wide - 5, Y0 + deep - 5)), lot_wkb=shapely.to_wkb(lot_box),
    )
    where = write_dem(tmp_path / "dem" / "tile.tif", lot_box.bounds, plane(1.0))
    (s,) = screen_lot(
        dataclasses.replace(lot_from_row(row, corpus.layers), utility=utility), [POD], rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0, terrain=Terrain(where.parent, None),
    )
    return s


@pytest.fixture(scope="module")
def end_on(corpus, tmp_path_factory):
    """Portland R5, 90 by 99 ft: the building fits it only end-on."""
    return _screen(corpus, tmp_path_factory.mktemp("end"), 90.0, 99.0)


def test_a_lot_that_fits_only_end_on_is_screened_with_the_end_door(end_on) -> None:
    codes = {f.code for f in end_on.signed.flags}
    assert "END-DOOR" in codes and "ENTRANCE-SIDE-DOOR" not in codes
    assert CLOSER_LOOK_ENTRANCE_SIDE not in end_on.signed.reasons
    # The street runs along the south line: the end wall looks at it, the
    # other three doors east, to the right as seen from it.
    assert end_on.drawing[end_door.KEY]["looks"] == [0.0, -1.0]
    assert end_on.drawing[end_door.KEY]["others_look"] == [1.0, 0.0]
    (ax, ay), (bx, by) = end_on.drawing[end_door.KEY]["wall"]
    ys = [y for _, y in end_on.drawing["building"]]
    assert ay == by == min(ys) and abs(ax - bx) == pytest.approx(25.0, abs=0.2)
    # Its steps, and the others', were measured at those doors.
    assert end_on.foundation["door_face_rule"] == doors.STREET_END


def test_the_drawing_is_held_where_no_end_faces_the_street(end_on) -> None:
    from flats.ingest.quadfit import drawn_door_turned

    assert drawn_door_turned(end_on) is False
    ring = end_on.drawing["building"]
    cx, cy = sum(x for x, _ in ring[:4]) / 4, sum(y for _, y in ring[:4]) / 4
    side_on = [[cx + (y - cy), cy + (x - cx)] for x, y in ring]
    assert drawn_door_turned(end_on, {**end_on.drawing, "building": side_on}) is True
    # A street seen only over the parking court is no street the end faces.
    low = min(y for _, y in ring)
    court = [[cx - 40, low - 9], [cx + 40, low - 9], [cx + 40, low], [cx - 40, low], [cx - 40, low - 9]]
    assert drawn_door_turned(end_on, {**end_on.drawing, "court": court}) is True


def _on_a_corner(corpus, s, side: str | None, zone: str = "RM1"):
    """``s``, its street end south and its front east, on a corner of ``zone``
    whose other street runs along its ``side`` line."""
    from flats.geom.edges import EdgeClass

    middle = sum(x for x, _ in s.drawing["building"][:4]) / 4
    edges = s.lot.edges

    def kind(e):
        there = abs(e.x1 - e.x2) < 1.0 and (e.x1 < middle) == (side == "west")
        return dataclasses.replace(e, cls=EdgeClass.street_side) if side and there else e

    lot = dataclasses.replace(
        s.lot, facts=dataclasses.replace(s.lot.facts, corner=True),
        edges=dataclasses.replace(edges, edges=tuple(kind(e) for e in edges.edges)))
    return dataclasses.replace(s, lot=lot, rules=corpus.resolve("or/multnomah/portland", zone))


def test_the_end_door_on_a_corner_lot_where_the_longest_wall_counts(corpus, end_on) -> None:
    """Portland's apartment zones: a main entrance within 8 ft of the longest
    street-facing wall, on a corner the 80 ft side."""
    # The back faces the other street: the door is 7.6 ft from it.
    assert end_door.wall_of(_on_a_corner(corpus, end_on, "west"))
    # The front does: homes 2 to 4's doors are on it, and face that street...
    east = _on_a_corner(corpus, end_on, "east")
    assert end_door.wall_of(east)
    # ... but not across their own parking court.
    xs, ys = zip(*end_on.drawing["building"][:4], strict=True)
    x, y0, y1 = max(xs), min(ys), max(ys)
    court = [[x, y0], [x + 9, y0], [x + 9, y1], [x, y1], [x, y0]]
    assert end_door.wall_of(east, {**end_on.drawing, "court": court}) is None
    # A corner whose other street is on neither side is not understood.
    assert end_door.wall_of(_on_a_corner(corpus, end_on, None)) is None
    # Portland's homes measure it from the home's own wall: the end itself.
    assert end_door.wall_of(_on_a_corner(corpus, end_on, None, "R5"))


def test_a_door_moved_too_far_from_the_back_corner_fails_there(corpus, end_on, monkeypatch) -> None:
    middle = foundation_settings.end_door().replace(end_door_from_back_in=148.5)
    monkeypatch.setattr(foundation_settings, "end_door", lambda: middle)
    assert end_door.wall_of(_on_a_corner(corpus, end_on, "west")) is None


def _as(s, colour: Colour, **facts):
    from flats.score.screen import Triage

    read = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    if colour is not Colour.green:
        read = SimpleNamespace(colour=colour, flags=s.signed.flags, binds=(), reasons=())
    lot = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, **facts))
    return dataclasses.replace(s, signed=read, screening=read, lot=lot)


def _checked(s, got, side):
    asked = []
    lot = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, end_door=False, entrance_side_fit=None))

    def again(here, design):
        asked.append(here.facts)
        return side

    return end_door.checked(lot, [s.design], [got], again=again)[0], asked


def test_a_green_is_never_asked_again(end_on) -> None:
    got = _as(end_on, Colour.green, end_door=False)
    out, asked = _checked(end_on, got, _as(end_on, Colour.red))
    assert out is got and not asked


def test_a_held_lot_takes_the_green_drawn_with_its_end_to_the_street(end_on) -> None:
    held = _as(end_on, Colour.yellow, end_door=False)
    out, asked = _checked(end_on, held, _as(end_on, Colour.green))
    assert out.signed.colour is Colour.green and end_door.KEY in out.drawing
    assert asked[0].end_door and asked[0].entrance_side_fit == held.lot.facts.entrance_side_fit
    # Not where its steps were not measured at that door.
    loose = dataclasses.replace(_as(end_on, Colour.green), foundation=None)
    assert _checked(end_on, held, loose)[0].signed is held.signed
    # Nor a RED: the lot keeps what it had.
    assert _checked(end_on, held, _as(end_on, Colour.red))[0].signed is held.signed
    # A YELLOW says what else holds the lot, only where its end faces the street.
    assert _checked(end_on, held, _as(end_on, Colour.yellow))[0] is not held
    away = dataclasses.replace(_as(end_on, Colour.yellow), drawing={**end_on.drawing, "building": _ring(0.0)})
    assert _checked(end_on, held, away)[0].signed is held.signed


def test_a_lot_shown_as_townhouses_is_asked_as_its_one_building(corpus, end_on) -> None:
    """1S2E01CB  -00700: held as townhouses, its one building failing with its
    doors to the side alone, it was never tried with the end door."""
    town = dataclasses.replace(
        _as(end_on, Colour.yellow, end_door=False), design=townhouse(POD),
        rules=corpus.resolve("or/multnomah/portland", "R5", ("unit_lots",)),
    )
    both = {"kept": "townhomes", "townhomes": {"colour": "yellow"}, "apartment": {"colour": "red"}}
    out, asked = _checked(end_on, dataclasses.replace(town, forms=both), _as(end_on, Colour.green))
    assert out.signed.colour is Colour.green and len(asked) == 1
    # Screened as townhouses alone, there is no such building to ask.
    out, asked = _checked(end_on, dataclasses.replace(town, forms=None), _as(end_on, Colour.green))
    assert out.signed.colour is Colour.yellow and not asked


def test_an_end_door_place_is_screened_as_that_building_or_not_taken(end_on) -> None:
    """(598) A spot that meets the window rule only by home 1's end door must be drawn with that door."""
    from flats.score import paper

    green, seen = _as(end_on, Colour.green), []

    def asked(side):
        def again(lot, design):
            seen.append((lot.facts.end_door, paper._DOORS_TO_THE_SIDE.get()))
            return side

        lot = dataclasses.replace(end_on.lot, facts=dataclasses.replace(end_on.lot.facts, end_door=False))
        return end_door.asked(lot, end_on.design, again)

    out = asked(green)
    assert out.signed.colour is Colour.green and end_door.KEY in out.drawing
    # Not where its steps were not measured at that door, nor where that end looks at no street.
    assert asked(dataclasses.replace(green, foundation=None)) is None
    assert asked(dataclasses.replace(green, drawing={**end_on.drawing, "building": _ring(0.0)})) is None
    assert set(seen) == {(True, True)} and not paper._DOORS_TO_THE_SIDE.get()


def test_a_place_whose_text_is_not_met_is_never_asked(corpus, end_on) -> None:
    held = dataclasses.replace(
        _as(end_on, Colour.yellow, end_door=False), rules=corpus.resolve("or/washington/hillsboro", "R-7"))
    out, asked = _checked(end_on, held, _as(end_on, Colour.green))
    assert out is held and not asked


def test_a_held_place_stays_yellow_and_says_why(corpus, end_on) -> None:
    """The screen itself, not the last look alone: an end-on plan where the
    text is not met carries the hold, end door or none."""
    from flats.score.screen import screen

    hillsboro = corpus.resolve("or/washington/hillsboro", "R-7").values["entrance_faces_street"]
    there = dataclasses.replace(end_on.rules, values={**end_on.rules.values, "entrance_faces_street": hillsboro})
    for rules, end, want in ((there, True, "Hillsboro"), (end_on.rules, False, END_DOOR_NO_PLAN)):
        got = screen(rules, dataclasses.replace(end_on.facts, end_door=end), end_on.design, end_on.fit,
                     policy=slack.load_policy(), relief=relief.load_policy(), config=end_on.config)
        (flag,) = [f for f in got.flags if f.code == "ENTRANCE-SIDE-DOOR"]
        assert got.colour is not Colour.green and want in flag.source


# --- why the end door made no GREEN, on the row (FOLLOWUPS 605) -----------------


@pytest.fixture(scope="module")
def bare(end_on):
    """``end_on`` with none of what its own screen wrote of the end door."""
    kept = {k: v for k, v in end_on.foundation.items() if k not in (end_door.TRIED, end_spot.KEY)}
    return dataclasses.replace(end_on, foundation=kept)


def test_the_screen_itself_writes_why(end_on) -> None:
    assert end_on.foundation[end_door.TRIED]["holds"] == ["FACT-CONSTRAINED-SITES-OVERLAY"]


def test_the_row_says_why_the_end_door_was_not_green(bare) -> None:
    held = _as(bare, Colour.yellow, end_door=False)
    # The plan is the lot's answer: what holds it, its one building's binds too.
    out, _ = _checked(bare, held, dataclasses.replace(
        _as(bare, Colour.yellow),
        forms={"apartment": {"colour": "yellow", "binds": [{"check": "yard", "observed": 11.5, "threshold": 12.0}]}},
    ))
    why = out.foundation[end_door.TRIED]
    assert why["fits"] and why["faces"] and why["steps"] and why["colour"] == "yellow" and not why["binds"]
    assert "FACT-CONSTRAINED-SITES-OVERLAY" in why["holds"] and "END-DOOR" not in why["holds"]
    assert why["apartment"]["binds"] == [{"check": "yard", "observed": 11.5, "threshold": 12.0}]
    # The lot keeps its own answer: the record alone is added, and it stores.
    red = dataclasses.replace(_as(bare, Colour.red), drawing={**bare.drawing, "court": [
        [x - 500, y] for x, y in bare.drawing["court"]]})
    for side in (red, None, dataclasses.replace(red, drawing={"fits": False})):
        out, _ = _checked(bare, held, side)
        assert out.signed is held.signed and out.drawing is held.drawing
        assert {k: v for k, v in out.foundation.items() if k != end_door.TRIED} == (held.foundation or {})
        assert out.foundation[end_door.TRIED]["fits"] is (side is red)
        assert json.loads(json.dumps(out.foundation[end_door.TRIED])) == out.foundation[end_door.TRIED]


def test_a_green_with_the_end_door_leaves_no_such_record(bare) -> None:
    out, _ = _checked(bare, _as(bare, Colour.yellow, end_door=False), _as(bare, Colour.green))
    assert end_door.TRIED not in (out.foundation or {})


# --- stood where the outdoor square is left (FOLLOWUPS 605) ---------------------


def _short(s, *checks: str):
    """``s`` YELLOW, its one apartment building missing ``checks``."""
    return dataclasses.replace(_as(s, Colour.yellow), forms={
        "apartment": {"colour": "red", "binds": [{"check": c} for c in checks]},
    })


def test_only_the_outdoor_square_alone_is_looked_past(bare) -> None:
    assert end_spot.held_on(_short(bare, end_spot.SQUARE)) == end_spot.SQUARE
    for other in (_short(bare), _short(bare, end_spot.SQUARE, "setback_rear"), _short(bare, "steps")):
        assert end_spot.held_on(other) is None
    green = dataclasses.replace(_as(bare, Colour.green), forms=_short(bare, end_spot.SQUARE).forms)
    assert end_spot.held_on(green) is None


def test_the_places_looked_at_keep_the_yards_and_the_square(bare) -> None:
    from flats.ingest.quadfit import yard_left

    side = _short(bare, end_spot.SQUARE)
    yards = bare.envelope.geom.buffer(end_spot.TOL_FT + 1e-6)
    got = list(end_spot.spots(side, lambda s: yard_left(s, end_spot.SQUARE)))
    assert got and len(got) <= end_spot.TRIES
    assert [off for *_, off in got] == sorted(off for *_, off in got)
    for i, (dx, dy, _) in enumerate(got):
        there = end_spot.moved(bare.drawing, dx, dy)
        assert yards.covers(shapely.Polygon(there["building"]))
        assert yard_left(dataclasses.replace(bare, drawing=there), end_spot.SQUARE)
        assert all(math.dist((dx, dy), o[:2]) >= end_spot.APART_FT for o in got[:i])
    # Nowhere it is not left, and no other check's measure.
    assert not list(end_spot.spots(side, lambda s: False))
    assert yard_left(bare, "setback_rear") is False


def _stood(s, side, screen):
    held = _as(s, Colour.yellow, end_door=False)
    lot = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, end_door=False, entrance_side_fit=None))
    asked = []

    def again(here, design):
        asked.append(design)
        return side if len(asked) == 1 else screen(len(asked) - 1)

    return end_door.checked(lot, [s.design], [held], again=again, leaves=lambda s, what: True)[0], asked


def test_a_lot_held_on_its_square_alone_is_stood_where_it_is_left(bare) -> None:
    side, green = _short(bare, end_spot.SQUARE), _as(bare, Colour.green)
    out, asked = _stood(bare, side, lambda n: green if n == 2 else side)
    assert out.signed.colour is Colour.green and len(asked) == 3
    assert out.foundation[end_spot.KEY]["tried"] == 2 and out.foundation[end_spot.KEY]["moved_ft"] >= end_spot.APART_FT
    # The building is asked for on that spot, and screened the whole way there.
    first, second = (d.stairs.spot for d in asked[1:])
    assert first is not None and second is not None and first != second
    # A GREEN whose steps were not measured at the end door is not taken, nor
    # any other answer: the lot keeps the one it had, and says where it looked.
    loose = dataclasses.replace(green, foundation=None)
    for no in (loose, None, side, _as(bare, Colour.red)):
        out, asked = _stood(bare, side, lambda n, no=no: no)
        assert out.signed is side.signed and 1 < len(asked) <= 1 + end_spot.TRIES
        assert out.foundation[end_spot.KEY] == {"for": end_spot.SQUARE, "tried": len(asked) - 1}


# --- the one building where the townhouses stand (FOLLOWUPS 663) -----------------


def _held_for_its_doors(s, *codes: str):
    """``s`` shown as townhouses, held by ``codes`` alone, its one building too far for the hose elsewhere."""
    from flats.score.flags import LOT, Flag

    held = _as(s, Colour.yellow)
    signed = SimpleNamespace(**{**vars(held.signed), "flags": tuple(Flag(c, LOT, "") for c in codes)})
    return dataclasses.replace(held, signed=signed, screening=signed, forms={
        "kept": "townhomes", "townhomes": {"colour": "yellow", "binds": []},
        "apartment": {"colour": "red", "binds": [{"check": "fire_access_ft", "observed": 169.1, "threshold": 155.0}]},
    })


def test_a_plan_shown_as_townhouses_is_asked_for_as_one_building_on_its_spot(bare) -> None:
    """10019 SE Pardee St (1S2E16AA  -01600): YELLOW for its townhouses' doors alone."""
    side, green = _held_for_its_doors(bare, end_door.SIDE_DOOR), _as(bare, Colour.green)
    out, asked = _stood(bare, side, lambda n: green)
    assert out.signed.colour is Colour.green and end_door.KEY in out.drawing and len(asked) == 2
    assert out.foundation[end_spot.KEY] == {"for": end_door.ONE_BUILDING, "tried": 1}
    # Asked for as the one building, on the very spot.
    assert asked[1].key == bare.design.key
    assert shapely.Polygon(asked[1].stairs.spot).equals_exact(shapely.Polygon(side.drawing["building"]), 1e-6)
    # Not GREEN there, or its steps not measured at the end door: the lot keeps what holds it.
    for no in (dataclasses.replace(green, foundation=None), None, side, _as(bare, Colour.red)):
        out, asked = _stood(bare, side, lambda n, no=no: no)
        assert out.signed.colour is Colour.yellow and len(asked) == 2


def test_one_building_not_green_on_that_spot_is_screened_by_itself(bare) -> None:
    """1S2E10BD  -01500: no steps' room where its townhouses stand, GREEN about 20 ft over."""
    side = _held_for_its_doors(bare, end_door.SIDE_DOOR)
    held, green = _as(bare, Colour.yellow, end_door=False), dataclasses.replace(_as(bare, Colour.green), forms=None)
    lot = dataclasses.replace(bare.lot, facts=dataclasses.replace(bare.lot.facts, end_door=False, entrance_side_fit=None))

    def ask(there):
        asked = []

        def alone(here, design):
            asked.append((here.facts.end_door, design))
            return there

        out = end_door.checked(lot, [bare.design], [held], again=lambda here, design: side, alone=alone)[0]
        # Anywhere it fits, with the end door on it.
        assert asked == [(True, bare.design)]
        return out

    out = ask(green)
    assert out.signed.colour is Colour.green and end_door.KEY in out.drawing
    assert out.foundation[end_spot.KEY] == {"for": end_door.ONE_BUILDING, "tried": 2}
    assert out.forms["works_as"] == out.forms["kept"] == "apartment"
    assert out.forms["apartment"] == {"colour": "green"} and out.forms["townhomes"] == side.forms["townhomes"]
    for no in (dataclasses.replace(green, foundation=None), None, side, _as(bare, Colour.red)):
        assert ask(no).signed.colour is Colour.yellow


def test_the_whole_screen_asks_the_one_building_without_its_townhouses(corpus, bare, monkeypatch) -> None:
    from flats.ingest import quadfit
    from flats.score import paper

    gave, seen = {}, []
    monkeypatch.setattr(end_door, "checked", lambda lot, designs, got, **ways: gave.update(ways) or got)
    ways = {"rules": corpus, "policy": slack.load_policy(), "relief": relief.load_policy(), "step_deg": 30.0}
    quadfit._screen_lot_at(bare.lot, [POD], **ways)
    monkeypatch.setattr(quadfit, "_screen_lot_at", lambda *a, **k: seen.append(
        (quadfit._BOTH_FORMS.get(), paper._DOORS_TO_THE_SIDE.get())) or [])
    for name in ("again", "alone"):
        gave[name](bare.lot, POD)
    assert seen == [(True, True), (False, True)]
    assert quadfit._BOTH_FORMS.get() and not paper._DOORS_TO_THE_SIDE.get()


def test_a_plan_held_on_more_than_its_doors_is_not_asked_for_as_one_building(bare) -> None:
    door, green = _held_for_its_doors(bare, end_door.SIDE_DOOR), _as(bare, Colour.green)
    away = {**bare.drawing, "building": _ring(0.0)}
    for side in (
        _held_for_its_doors(bare, end_door.SIDE_DOOR, "FACT-CONSTRAINED-SITES-OVERLAY"),
        _held_for_its_doors(bare, "FACT-CONSTRAINED-SITES-OVERLAY"),
        dataclasses.replace(door, forms={**door.forms, "kept": "apartment"}),
        dataclasses.replace(door, forms={**door.forms, "apartment": None}),
        dataclasses.replace(door, drawing=away),
    ):
        out, asked = _stood(bare, side, lambda n: green)
        assert out.signed.colour is Colour.yellow and len(asked) == 1


# --- slid over its court (FOLLOWUPS 617) ------------------------------------------


@pytest.fixture(scope="module")
def narrow(corpus, tmp_path_factory):
    """Portland R5, 60 by 140 ft: the row of stalls fills the width, and the
    plan leaves 11.5 ft beside the building. With it, each plan its screen
    asked for past the first."""
    seen, stood = [], end_spot.stood

    def spied(side, design, *, leaves, screen, takes):
        def one(asked):
            seen.append((asked, screen(asked)))
            return seen[-1][1]

        return stood(side, design, leaves=leaves, screen=one, takes=takes)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(end_spot, "stood", spied)
        return _screen(corpus, tmp_path_factory.mktemp("narrow"), 60.0, 140.0), seen


def test_a_lot_its_court_fills_has_the_square_with_the_building_slid_over_it(narrow) -> None:
    from flats.ingest.quadfit import yard_left

    s, seen = narrow
    # The spots of the whole plan first, then slid.
    strips = [d.yard_strip_ft for d, _ in seen]
    assert strips == [0.0] * (len(strips) - 2) + [8.0, 7.5]
    for asked, got in seen[-2:]:
        assert yard_left(got, end_spot.SQUARE) and not got.forms["apartment"]["binds"]
        assert got.facts.outdoor_square_drawn_ft is None or got.facts.outdoor_square_drawn_ft >= 12.0
        b, lane, court = (shapely.Polygon(got.drawing[k]).bounds for k in ("building", "lane", "court"))
        # 5 ft side yard and the strip, on the side away from the lane.
        lane_west = lane[0] < b[0]
        garden = X0 + 60.0 - b[2] if lane_west else b[0] - X0
        assert 5.0 + asked.yard_strip_ft - 0.1 <= garden and garden >= 12.0
        # The lane still beside the steps' room, on the lot and inside the
        # court's own width; the court behind the building, away from the street.
        assert X0 <= lane[0] and lane[2] <= X0 + 60.0 and lane[2] - lane[0] == pytest.approx(12.0, abs=0.1)
        assert court[0] - 0.1 <= lane[0] and lane[2] <= court[2] + 0.1
        assert b[1] >= Y0 + 10.0 - 0.1 and court[1] == pytest.approx(b[3], abs=0.1)
        assert end_door.looks(got) is not None
    # This lot's flood and slope facts are unread, so no plan of it is GREEN:
    # it keeps the plan it had, and says where it looked.
    assert s.signed.colour is Colour.yellow and s.design.yard_strip_ft == 0.0
    assert s.foundation[end_spot.KEY] == {"for": end_spot.SQUARE, "tried": len(seen)}


def test_a_slid_plan_says_the_strip_it_kept_and_is_asked_for_with_it_again(bare, monkeypatch) -> None:
    from flats.ingest import known_plan

    side, green = _short(bare, end_spot.SQUARE), _as(bare, Colour.green)
    beside, side = side, dataclasses.replace(side, fit=dataclasses.replace(side.fit, beside=False))
    monkeypatch.setattr(end_spot, "spots", lambda side, leaves: iter(()))
    out, asked = _stood(bare, side, lambda n: green)
    # R5's 12 ft and a foot, less the 5 ft yard the square may stand in.
    assert asked[1].stairs.yard_ft == 8.0 and not asked[1].stairs.spot
    assert out.foundation[end_spot.KEY] == {"for": end_spot.SQUARE, "tried": 1, "yard_ft": 8.0}
    assert known_plan._room_of(out.foundation)["yard_ft"] == 8.0
    again = known_plan._asked(bare.design, {"building": out.drawing["building"], "room": known_plan._room_of(out.foundation)}, 0.0)
    assert again.yard_strip_ft == 8.0
    # A court beside the building leaves nothing to slide over.
    assert beside.fit.beside and not list(end_spot.slid(beside, bare.design))


def test_the_square_stands_clear_of_the_doors_steps_along_either_wall() -> None:
    # The square is measured beside the building, and its homes' steps come
    # down there: 12 ft are clear between two doors' steps on both long walls.
    s = foundation_settings.load()
    for doors_x in (s.door_x_front_ft, s.door_x_back_ft):
        x = sorted(doors_x)
        assert max(b - a for a, b in zip(x, x[1:], strict=False)) - fc.UNIT_WIDTH_FT >= 12.0


def test_a_lot_held_on_more_is_not_stood_elsewhere(bare) -> None:
    out, asked = _stood(bare, _short(bare, end_spot.SQUARE, "steps"), lambda n: _as(bare, Colour.green))
    assert len(asked) == 1 and out.signed.colour is not Colour.green


# --- its court further back from a light rail street (FOLLOWUPS 605) ------------


def _banded(s):
    """``s`` held by the light rail street's parking alone, with ground behind."""
    from flats.score import flags

    flag = flags.Flag(end_spot.BAND, flags.LOT, "x", source="its court is 91 ft from the street")
    side = _as(s, Colour.yellow)
    side = dataclasses.replace(side, signed=SimpleNamespace(colour=Colour.yellow, binds=(), flags=(flag,)), forms={})
    deep = shapely.union_all([s.lot.lot_geom, shapely.affinity.translate(s.lot.lot_geom, 0.0, 60.0)]).convex_hull
    behind = dataclasses.replace(s.fit, beside=False)
    x0, _, x1, y1 = shapely.Polygon(s.drawing["building"]).bounds
    court = [list(p) for p in box(x0 - 12.0, y1, x1, y1 + 43.0).exterior.coords]
    side = dataclasses.replace(side, drawing={**s.drawing, "court": court})
    return dataclasses.replace(side, fit=behind, lot=dataclasses.replace(s.lot, lot_geom=deep))


def test_a_court_too_near_the_rail_is_asked_for_further_back(bare) -> None:
    side = _banded(bare)
    assert end_spot.held_on(side) == end_spot.BAND
    base = side.design.parking.building_gap_ft
    back_line = max(y for _, y in side.drawing["building"])
    seen = []

    def leaves(s) -> bool:
        seen.append(max(y for _, y in s.drawing["court"]))
        return s.design.stairs.court_ft >= base + 4

    got = list(end_spot.backed(side, side.design, leaves))
    # The least that clears, and one more: whole feet, the building unmoved.
    assert [d.stairs.court_ft for d, _ in got] == [base + 4, base + 5] and [b for _, b in got] == [4.0, 5.0]
    for asked, _ in got:
        assert shapely.Polygon(asked.stairs.spot).equals(shapely.Polygon(side.drawing["building"]))
        assert asked.parking.building_gap_ft == asked.stairs.court_ft
    assert seen == sorted(seen) and min(seen) > back_line
    # Not where the court would leave the lot, nor past the most it may move.
    assert not list(end_spot.backed(dataclasses.replace(side, lot=bare.lot), side.design, lambda s: True))
    # Nor a court beside the building, which has no ground behind it to deepen.
    assert not list(end_spot.backed(dataclasses.replace(side, fit=bare.fit), side.design, lambda s: True))
    seen.clear()
    assert not list(end_spot.backed(side, side.design, lambda s: bool(seen.append(0))))
    assert len(seen) == end_spot.BACK_FT


def test_the_depths_asked_for_are_ones_a_car_was_driven_at() -> None:
    from flats.score import turns

    for court in ("4|9|18|20|12", "4|8.5|18|20|12"):
        for deep in range(6, 21):
            assert turns.fixes(turns.parse(f"{court}|{deep}"))


def test_the_square_is_measured_where_the_plan_is_asked_to_stand(corpus, tmp_path, monkeypatch) -> None:
    # Held on the square of the plan's first place, an apartment building was
    # never measured where it was stood (1S2E16AA  -16500: 11 ft read, 12 left).
    from flats.ingest import known_plan, quadfit, stair_slide

    ask, seen = quadfit.outdoor_square, []

    def spied(*told):
        seen.append(told)
        return ask(*told)

    monkeypatch.setattr(quadfit, "outdoor_square", spied)
    s = _screen(corpus, tmp_path, 54.0, 142.0)
    here, design, *rest = next(t for t in seen if t[0].facts.end_door and not (t[1].stairs and t[1].stairs.spot))
    first = ask(here, design, *rest)
    over = end_spot.moved(s.drawing, 8.0, 0.0)
    asked = known_plan._asked(design, {"building": over["building"], "room": {}}, 0.0)
    there = ask(here, asked, *rest)
    # The lot is 54 ft across and the plan against its west line: moved east
    # it leaves less, and that is what is read.
    assert first > there
    got, fit, fitter, env = rest
    drawn = quadfit._court_drawn(
        here, asked, got, fit, fitter, env, quadfit._street_lines(here), stair_slide.stand_at(asked.stairs.spot)
    )
    assert shapely.Polygon(over["building"]).buffer(0.5).covers(drawn.building)
    # No other lot is measured so.
    plain = dataclasses.replace(here, facts=dataclasses.replace(here.facts, end_door=False))
    assert ask(plain, asked, *rest) == first
