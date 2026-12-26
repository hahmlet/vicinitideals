"""Doors within the angle the code prints, and drives square to the street
where the code prints it (FOLLOWUPS 504, 505)."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from shapely import affinity  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from flats.fit import drive_square, end_bend  # noqa: E402
from flats.geom.edges import EdgeClass, LotEdges  # noqa: E402
from flats.ingest import court_spot, drive_angles, drive_bends, quadfit  # noqa: E402
from flats.score.screen import CLOSER_LOOK_DRIVE_ANGLE, Triage  # noqa: E402
from flats.tests.test_drive_spot import _plan  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

STREET = (-50.0, 0.0, 250.0, 0.0)
LAND = shapely.box(-50, 0, 250, 190)
BUILDING = shapely.box(20, 60, 100, 85)
LANE = shapely.box(100, 60, 112, 85)
COURT = shapely.box(20, 85, 112, 138)


def _stood(deg: float):
    """The pod turned ``deg`` about its drive, its parking and its drive run on."""
    b, lane, court = (affinity.rotate(x, deg, origin=(106, 30)) for x in (BUILDING, LANE, COURT))
    run = affinity.rotate(shapely.box(100, -60, 112, 60.5), deg, origin=(106, 30)).intersection(LAND)
    return b, lane.union(court), run


# --- the measure -------------------------------------------------------------


@pytest.mark.parametrize("deg", [0.0, 4.0, 15.0, 40.0])
def test_the_slant_is_the_turn_of_the_building(deg) -> None:
    b, parked, run = _stood(deg)
    assert drive_square.off_square_deg(run, parked, b, [STREET]) == pytest.approx(deg, abs=0.01)


def test_a_mouth_over_a_street_that_bends_is_read_across_it() -> None:
    b, parked, run = _stood(0.0)
    bent = [(-50.0, 0.0, 106.0, 0.0), (106.0, 0.0, 250.0, 15.0)]
    at = drive_square.mouth(run, bent)
    assert 2.0 < at.street_deg < 4.0 and at.length_ft == pytest.approx(13.0, abs=0.1)  # half a foot past each edge
    # Another street's line beside the mouth is not this one's.
    assert drive_square.mouth(run, [STREET, (112.0, 0.0, 112.0, -80.0)]).street_deg == pytest.approx(0.0)


def test_a_drive_that_meets_no_street_has_no_angle() -> None:
    b, parked, run = _stood(0.0)
    assert drive_square.off_square_deg(run, parked, b, [(-50.0, 190.0, 250.0, 190.0)]) is None


@pytest.mark.parametrize("deg", [8.0, 25.0, 40.0])
def test_the_drive_drawn_square_leaves_the_street_square_and_reaches_the_parking(deg) -> None:
    b, parked, run = _stood(deg)
    ways = list(drive_square.squared(run, parked, b, LAND, [STREET], 12.0))
    assert ways
    for way in ways:
        assert way.is_valid and LAND.buffer(0.01).covers(way) and way.intersection(b).area < 2.0
        assert way.intersection(parked).area > 0.0
        # Straight up from the line, its whole width, for the first 3 ft.
        foot = way.intersection(shapely.box(-50, 0, 250, drive_square.SQUARE_FT - 0.1))
        x0, _, x1, _ = foot.bounds
        assert x1 - x0 == pytest.approx(12.0, abs=0.1)


def test_no_square_drive_where_there_is_no_room_to_turn() -> None:
    # The parking stands two feet off the line.
    near = [affinity.translate(x, 0, -58) for x in (BUILDING, LANE.union(COURT))]
    run = shapely.box(100, 0, 112, 2.3)
    assert list(drive_square.squared(run, near[1], near[0], LAND, [(-50.0, 0.0, 250.0, 60.0)], 12.0)) == []


def test_a_drive_a_rounding_off_its_lane_is_still_measured_and_one_further_off_is_not_read() -> None:
    # 1S1E28CA  -02800: the lane run on starts 0.31 ft off the drawn lane.
    b, parked, run = _stood(11.0)
    deg = math.radians(11.0)
    for off, reads in ((0.32, True), (5.0, False)):
        away = run.difference(parked.buffer(off, join_style="mitre"))
        got = drive_square.off_square_deg(away, parked, b, [STREET])
        assert (got is not None) == reads and (not reads or got == pytest.approx(math.degrees(deg), abs=0.3))


@pytest.mark.parametrize("cut", [1.0, 1.6, 4.0])
def test_a_drive_a_side_lot_line_would_narrow_is_not_drawn(cut) -> None:
    b, parked, run = _stood(25.0)
    x0, _, x1, _ = next(drive_square.squared(run, parked, b, LAND, [STREET], 12.0)).intersection(
        shapely.box(-50, 0, 250, 3)
    ).bounds
    for cut_lot in (shapely.box(x0 + cut, 0, 400, 400), shapely.box(-400, 0, x1 - cut, 400)):
        for way in drive_square.squared(run, parked, b, LAND.intersection(cut_lot), [STREET], 12.0):
            across = way.intersection(shapely.LineString(((-400, 1), (400, 1))))
            assert across.length == pytest.approx(12.0, abs=0.21)


def _end_court(deg: float, wide: float = 20.0, back: float = 60.0):
    """A court with its end ``back`` feet off the street, turned ``deg``, the
    building beside it and a drive ``wide`` across out of its end."""
    shapes = (shapely.box(63, back, 88, back + 80), shapely.box(0, back, 63, back + 90), shapely.box(30 - wide / 2, -90, 30 + wide / 2, back))
    b, court, run = (affinity.rotate(x, deg, origin=(30, 0)) for x in shapes)
    return b, court, run.intersection(LAND)


@pytest.mark.parametrize("deg", [12.0, 25.0])
def test_a_drive_into_a_courts_end_keeps_its_straight_and_a_car_takes_the_turn(deg) -> None:
    b, court, run = _end_court(deg)
    ways = list(drive_square.squared(run, court, b, LAND, [STREET], 20.0, 20.0))
    assert ways
    straight = run.intersection(court.buffer(20.0, join_style="mitre"))
    assert all(straight.difference(w.buffer(0.1)).area < 0.5 for w in ways)
    assert any(end_bend.in_two_legs(w, court, b, [STREET]) for w in ways)


def test_a_car_does_not_take_a_tight_turn_into_a_courts_end() -> None:
    b, court, run = _end_court(50.0, wide=9.0)
    ways = list(drive_square.squared(run, court, b, LAND, [STREET], 9.0, 20.0))
    assert ways and not end_bend.in_two_legs(ways[0], court, b, [STREET])
    # A drive that turns inside the ledger's own straight is not the ledger's.
    b, court, run = _end_court(25.0)
    early = next(drive_square.squared(run, court, b, LAND, [STREET], 20.0))
    assert not end_bend.in_two_legs(early, court, b, [STREET])


def _row_court(deg: float, turned_over: bool):
    """Two 9 x 18 stalls and a 28 ft aisle with 30 ft past the row, its end 14
    ft off the street, a 20 ft drive mid-aisle; the stalls away from the
    building, or against it."""
    aisle = (0.0, 28.0) if not turned_over else (18.0, 46.0)
    mid = sum(aisle) / 2
    shapes = (shapely.box(-25, 14, 0, 94), shapely.box(0, 14, 46, 62), shapely.box(mid - 10, -60, mid + 10, 14))
    b, court, run = (affinity.rotate(x, deg, origin=(mid, 0)) for x in shapes)
    row = end_bend.Row(*aisle, not turned_over, 0.0, 9.0, 2, 9.0, 18.0)
    return b, court, run.intersection(LAND), row


@pytest.mark.parametrize("turned_over", [False, True])
def test_a_short_drive_is_driven_the_whole_way_to_every_stall(turned_over) -> None:
    b, court, run, row = _row_court(8.0, turned_over)
    way = next(iter(drive_square.squared(run, court, b, LAND, [STREET], 20.0)))
    assert not end_bend.in_two_legs(way, court, b, [STREET])
    assert end_bend.every_stall(way, court, b, [STREET], (row,))


def test_a_court_whose_aisle_no_car_turns_in_is_refused(monkeypatch) -> None:
    b, court, run, row = _row_court(8.0, False)
    way = next(iter(drive_square.squared(run, court, b, LAND, [STREET], 20.0)))
    narrow = dataclasses.replace(row, hi=8.0)
    assert not end_bend.every_stall(way, court, b, [STREET], (narrow,))
    assert not end_bend.every_stall(way, court, b, [STREET], ())


# --- the places --------------------------------------------------------------


def test_each_place_cites_the_words_it_prints() -> None:
    from flats.config import __path__ as config

    docs = Path(list(config)[0]).parent / "provenance" / "docs"
    assert set(drive_angles.places()) == {
        "or/multnomah/portland", "or/multnomah/_unincorporated", "or/clackamas/_unincorporated",
    }
    for within, source in drive_angles.places().values():
        assert within == 5.0
        for one in source.split(", "):
            path, line = one.split("#L")
            said = (docs / path).read_text(encoding="utf-8").splitlines()[int(line.split("-L")[-1]) - 1].lower()
            assert "perpendicular" in said or "angle" in said


# --- on the screen -----------------------------------------------------------


@pytest.fixture()
def green(corpus, policies):  # noqa: F811
    """``_plan``: a lot 100 x 150, its front along the south, the building
    across it with a 12 ft lane at x = 10 and the court behind."""
    s = _plan(corpus, policies, lane_x=10, at=())
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, layer_id="or/multnomah/portland"), screened_on=None)


def _skewed(s, rise: float):
    """``s`` with its south line rising ``rise`` feet across the lot."""
    edges = LotEdges(**{
        **{f.name: getattr(s.lot.edges, f.name) for f in dataclasses.fields(s.lot.edges)},
        "edges": tuple(
            dataclasses.replace(e, y1=-rise * e.x1 / 100, y2=-rise * e.x2 / 100) if e.cls is EdgeClass.front else e
            for e in s.lot.edges.edges
        ),
    })
    ground = Polygon([(0, 0), (100, -rise), (100, 150), (0, 150)])
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, edges=edges, lot_geom=ground))


def test_a_square_drive_is_left_alone(green) -> None:
    assert drive_angles.slant_deg(green, green.lot) is None
    assert drive_angles.checked(green, green.lot) is green
    assert drive_angles.drawn_square(green, green.lot, lambda at: True) is green


def test_a_slanted_drive_is_held_only_where_the_angle_is_printed(green) -> None:
    s = _skewed(green, 20.0)
    assert drive_angles.slant_deg(s, s.lot) == pytest.approx(11.3, abs=0.2)
    got = drive_angles.checked(s, s.lot)
    assert got.signed.triage is Triage.yellow and CLOSER_LOOK_DRIVE_ANGLE in got.signed.reasons
    assert [f.code for f in got.signed.flags].count(drive_angles.FLAG) == 1
    elsewhere = dataclasses.replace(s, lot=dataclasses.replace(s.lot, layer_id="or/washington/beaverton"))
    assert drive_angles.checked(elsewhere, elsewhere.lot) is elsewhere
    # Within the 5 degrees, square.
    near = _skewed(green, 8.0)
    assert drive_angles.checked(near, near.lot) is near


def test_a_drive_whose_angle_cannot_be_read_is_held(green, monkeypatch) -> None:
    monkeypatch.setattr(drive_square, "off_square_deg", lambda *a: None)
    got = drive_angles.checked(green, green.lot)
    assert got.signed.triage is Triage.yellow and CLOSER_LOOK_DRIVE_ANGLE in got.signed.reasons
    assert "cannot be read" in next(f.source for f in got.signed.flags if f.code == drive_angles.FLAG)
    assert drive_angles.drawn_square(green, green.lot, lambda at: True) is green


def test_a_slanted_drive_is_drawn_square_first(green, monkeypatch) -> None:
    s = _skewed(green, 20.0)
    monkeypatch.setattr(drive_bends, "_car_fits", lambda *a: True)
    got = drive_angles.drawn_square(s, s.lot, lambda at: True)
    route = got.drawing[quadfit.STRIP_ROUTE_KEY]
    assert route[drive_angles.SQUARE] and {k: v for k, v in got.drawing.items() if k in s.drawing} == s.drawing
    assert drive_angles.slant_deg(got, got.lot) is None
    assert drive_bends.bend(got) is not None and drive_angles.checked(got, got.lot) is got
    # No way passes, or no car takes the turn: the plan as it came, and the hold.
    assert drive_angles.drawn_square(s, s.lot, lambda at: False) is s
    monkeypatch.setattr(drive_bends, "_car_fits", lambda *a: False)
    assert drive_angles.drawn_square(s, s.lot, lambda at: True) is s


def test_another_spot_is_taken_only_with_a_straight_square_drive(green, monkeypatch) -> None:
    s = _skewed(green, 20.0)
    monkeypatch.setattr(drive_angles.drive_elsewhere, "worth_trying", lambda *a: True)
    monkeypatch.setattr(drive_angles.drive_elsewhere, "passes", lambda *a: True)
    assert drive_angles._may(s, s.lot, None) and not drive_angles._may(green, green.lot, None)
    assert drive_angles._passes(green, s, green.lot, None) and not drive_angles._passes(s, s, s.lot, None)
    asks = drive_angles.needs_square(lambda s, lot: False)
    assert asks(s, s.lot) and not asks(green, green.lot)


def _mirrored(s):
    """``s`` with its plan turned over left to right on the lot."""
    over = {k: [[100.0 - x, y] for x, y in s.drawing[k]] for k in ("building", "lane", "court") if s.drawing.get(k)}
    return dataclasses.replace(s, drawing={**s.drawing, **over})


def test_a_spot_whose_drive_can_be_drawn_square_is_looked_for_after(green, monkeypatch) -> None:
    """Follow-up 526, 1N2E35AB  -02600: side lines 19 degrees off square to the
    street and the lane along the one the square drive would cross. The plan
    turned over drives out over its own front yard, and was never tried."""
    monkeypatch.setattr(drive_angles.drive_elsewhere, "worth_trying", lambda *a: True)
    monkeypatch.setattr(drive_angles.drive_elsewhere, "passes", lambda *a: True)
    monkeypatch.setattr(quadfit, "_drive_ground_kept", lambda *a: True)
    monkeypatch.setattr(drive_bends, "_car_fits", lambda *a: True)
    over = _skewed(green, -20.0)
    s = _mirrored(over)  # its lane against the side the square drive would cross
    straight = drive_angles.needs_square(lambda s, lot: False)
    asks = drive_angles.needs_turn(lambda s, lot: drive_bends.bend(s) is not None)
    assert drive_angles.drawn_square(s, s.lot, lambda at: True) is s
    assert straight(s, s.lot) and straight(over, s.lot)
    assert asks(s, s.lot) and not asks(over, s.lot)
    # As the screen finishes it: drawn square, which only the later search takes.
    done = drive_angles.drawn_square(over, s.lot, lambda at: True)
    assert done is not over and not asks(done, s.lot)
    assert drive_angles._turned(done, s, s.lot, None) and not drive_angles._passes(done, s, s.lot, None)
    assert not drive_angles._turned(over, s, s.lot, None)
    # Asked of an answer still held, and of no other.
    assert drive_angles._may_turn(s, s.lot, None)
    assert not drive_angles._may_turn(done, s.lot, None) and not drive_angles._may_turn(green, green.lot, None)
    # A turn no car takes, or ground the zone keeps the drive off, is no way in.
    monkeypatch.setattr(drive_bends, "_car_fits", lambda *a: False)
    assert asks(over, s.lot) and asks(done, s.lot)
    assert drive_angles._may_turn(done, s.lot, None) and not drive_angles._turned(done, s, s.lot, None)
    monkeypatch.setattr(drive_bends, "_car_fits", lambda *a: True)
    monkeypatch.setattr(quadfit, "_drive_ground_kept", lambda *a: False)
    assert asks(over, s.lot)


def _no_lane(s):
    """``s`` with no lane, its court in front of the building, 10 ft off the line."""
    ring = [list(c) for c in shapely.box(10, 10, 90, 55).exterior.coords]
    away = [list(c) for c in shapely.box(10, 60, 90, 100).exterior.coords]
    return dataclasses.replace(s, drawing={"fits": True, "building": away, "court": ring})


def test_a_court_with_no_drive_drawn_is_shown_one(green) -> None:
    s = _no_lane(green)
    assert drive_angles.runs(s, s.lot)
    got = drive_angles.shown(s, s.lot, lambda at: True)
    route = got.drawing[quadfit.STRIP_ROUTE_KEY]
    assert route[quadfit.OFF_COURT] and Polygon(route["drive"]).bounds[1] <= 0.5
    assert quadfit.shown_drawing(got.drawing)["drive"] == route["drive"]
    assert drive_bends.bend(got) is None and drive_angles.checked(got, got.lot) is got
    assert drive_angles.shown(s, s.lot, lambda at: False) is s
    assert drive_angles.shown(green, green.lot, lambda at: True) is green  # its lane shows the way


def test_a_drive_is_shown_only_where_a_car_uses_every_stall_from_it(green, monkeypatch) -> None:
    # 1S2E18CB  -13100: the squarest place shown was one the court cannot be used from.
    s = drive_angles.shown(_no_lane(green), green.lot, lambda at: True)
    monkeypatch.setattr(quadfit, "_drive_ground_kept", lambda *a: True)
    monkeypatch.setattr(quadfit, "stream_checked", lambda s, lot: s)
    for opens in (True, False):
        monkeypatch.setattr(quadfit, "_mouth_open", lambda *a, opens=opens: opens)
        assert quadfit._drive_shown_kept(s, s.lot, lambda s: s, lambda s, lot: False) is opens


def test_a_court_without_a_lane_is_asked_of_the_car_at_its_end(green, monkeypatch) -> None:
    asked = []
    monkeypatch.setattr(end_bend, "fits", lambda *a: asked.append(a) or True)
    s = _no_lane(_skewed(green, 20.0))
    s = dataclasses.replace(s, drawing={**s.drawing, "court": [list(c) for c in shapely.box(10, 25, 90, 55).exterior.coords]})
    got = drive_angles.drawn_square(s, s.lot, lambda at: True)
    assert asked and got.drawing[quadfit.STRIP_ROUTE_KEY][drive_angles.SQUARE]
    assert drive_angles.checked(got, got.lot) is got
    assert drive_bends.checked(got, got.lot).signed.triage is Triage.green


def _by_an_alley(court, lane=None, alley=(0.0, 0.0, 0.0, 73.0), street=False):
    """1N1E15BC  -05600: a 36 by 30 ft court standing on the alley at the lot's
    end, and the strip of it run on beside the alley to the next lot's line."""
    line = SimpleNamespace(x1=alley[0], y1=alley[1], x2=alley[2], y2=alley[3], alley=not street)
    s = SimpleNamespace(street_edges=None, drawing={"court": [list(c) for c in court.exterior.coords], "lane": lane})
    run = shapely.box(court.bounds[0], court.bounds[3], court.bounds[0] + 11.7, 73.0)
    return drive_angles._backs_into_alley(s, SimpleNamespace(edges=SimpleNamespace(edges=[line])), ((run, 89.8),))


def test_parking_along_an_alley_has_no_drive_to_ask_about() -> None:
    on = shapely.box(-0.4, 7.5, 29.6, 43.5)
    assert _by_an_alley(on) and _by_an_alley(affinity.rotate(on, 0.5))
    # A street is no alley, a lane beside the building leads somewhere else,
    # and a court off the line or slanted to it has a way in to measure.
    assert not _by_an_alley(on, street=True)
    assert not _by_an_alley(on, lane=[[29.6, 7.5], [110, 7.5], [110, 19], [29.6, 19]])
    assert not _by_an_alley(affinity.translate(on, 1.5, 0))
    assert not _by_an_alley(affinity.translate(affinity.rotate(on, 10), 2.0, 0))


def test_the_words_are_held() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert {CLOSER_LOOK_DRIVE_ANGLE, drive_angles.FLAG} <= court_spot.SPOT_READ
    assert "square" in _REASON_WORDS[CLOSER_LOOK_DRIVE_ANGLE]


# --- the doors ---------------------------------------------------------------


@pytest.mark.parametrize(("deg", "faces"), [(44.9, True), (45.0, True), (45.5, False), (46.7, False)])
def test_doors_past_the_printed_angle_face_no_street(deg, faces) -> None:
    ring = [
        (round(x, 1), round(y, 1))
        for x, y in affinity.rotate(shapely.box(0, 20, 80, 57), deg, origin=(40, 38)).exterior.coords
    ]
    lines = ((-300.0, 0.0, 400.0, 0.0),)
    assert quadfit._doors_face_a_street(ring, 80.0, lines, 45.0, (), 200.0) is faces


def test_only_doors_with_no_printed_angle_keep_the_two_degrees() -> None:
    assert quadfit._door_turn(45.0) == pytest.approx(45.15)
    assert quadfit._door_turn(0.0) == 2.0
