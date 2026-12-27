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

import pytest
import shapely
from shapely.geometry import box

from flats.foundation import doors, measure, model
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import end_door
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
    ("layer", "zone", "corner", "passes"),
    [
        ("or/multnomah/portland", "R5", False, True),
        ("or/multnomah/portland", "R5", True, True),
        ("or/multnomah/portland", "RM1", False, True),
        # The door is measured from the structure's longest street wall there:
        # the 80 ft side, on a corner lot.
        ("or/multnomah/portland", "RM1", True, False),
        ("or/washington/hillsboro", "R-7", False, False),
        ("or/multnomah/gresham", "LDR-5", False, False),
        ("or/clackamas/milwaukie", "DMU", False, False),
    ],
)
def test_where_one_door_is_enough(corpus, layer, zone, corner, passes) -> None:
    got = table.read(corpus.resolve(layer, zone), POD, corner=corner)
    assert got.passes is passes and (got.why is None) is passes


def test_townhouses_never_pass(corpus) -> None:
    got = table.read(corpus.resolve("or/multnomah/portland", "R5"), townhouse(POD))
    assert got == table.Answer(why=table.TOWNHOUSES)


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


def test_home_ones_front_door_is_on_the_end_and_nowhere_else() -> None:
    s = foundation_settings.end_door()
    got = measure.door_points(s)
    plain = measure.door_points(foundation_settings.load())
    assert len(got) == len(plain)
    assert (measure.STREET_END, 0.0, s.width_ft / 2.0) in got
    fronts = [p for p in plain if p[0] == "front"]
    assert [p for p in got if p[0] == "front"] == fronts[1:]
    results = [_door(face, x, 2) for face, x, _ in got]
    names = [model.door_name(d, results) for d in results if d.face != "back"]
    assert names == ["front door 1, on the street end", "front door 2", "front door 3", "front door 4"]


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


def _screen(corpus, tmp_path, wide: float, deep: float, zone: str = "R5"):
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
        lot_from_row(row, corpus.layers), [POD], rules=corpus, policy=slack.load_policy(),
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
    assert _checked(end_on, held, loose)[0] is held
    # Nor a RED: the lot keeps what it had.
    assert _checked(end_on, held, _as(end_on, Colour.red))[0] is held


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
