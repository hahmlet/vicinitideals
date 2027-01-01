"""Overhead main power lines the building keeps out from under (FOLLOWUPS 637,
flats.geom.pole_lines, flats.geom.wire_readings, flats.ingest.clear_of_utility).

Until 2026-12-30 only transmission lines were loaded, so a GREEN's building
could stand under a neighbourhood's own main line: readers found 42 that did,
one by one, from photos.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
import shapely
from shapely.geometry import LineString, Point

from flats.geom import dedication
from flats.geom import utility_ground as ug
from flats.geom import utility_maps as um
from flats.geom import wire_readings
from flats.geom.pole_lines import lot_lines_beside, pole_to_pole, straight_runs
from flats.ingest import clear_of_utility as cu
from flats.ingest.quadfit import lot_from_row, shown_drawing
from flats.score.flags import Colour, registry
from flats.score.screen import Triage
from flats.tests.test_dedication import X0, Y0
from flats.tests.test_dedication import row as county_row
from flats.tests.test_utility_ground import D, PLAN, W, _on, _part, _screen, corpus, lot, plain  # noqa: F401

LINE = "a PGE main power line"


def _wire(geom, off=9.5, read_at=None, clear=11.5) -> ug.Part:
    return ug.Part("wire", LINE, off, None, geom, "", read_at, clear)


# --- drawn from pole to pole -------------------------------------------------


def test_a_line_drawn_beside_its_poles_is_laid_on_them() -> None:
    drawn = LineString([(0, 5), (300, 5)])
    (a, b) = pole_to_pole([drawn], [Point(0, 0), Point(150, 0), Point(300, 0), Point(150, 40)], 15.0)
    assert [list(x.coords) for x in (a, b)] == [[(0, 0), (150, 0)], [(150, 0), (300, 0)]]


def test_a_line_with_no_pole_stays_as_drawn_and_keeps_its_bend() -> None:
    drawn = LineString([(0, 0), (100, 0), (100, 100)])
    (got,) = pole_to_pole([drawn], [], 15.0)
    assert got.equals(drawn)
    # One pole at the start: the rest, bend and all, is the drawing.
    (got,) = pole_to_pole([drawn], [Point(0, 6)], 15.0)
    assert list(got.coords) == [(0, 6), (100, 0), (100, 100)]


def test_two_poles_at_one_place_are_one_and_a_span_is_drawn_once() -> None:
    drawn = LineString([(0, 0), (200, 0)])
    poles = [Point(0, 0), Point(100, 1), Point(106, 9), Point(200, 0)]
    got = pole_to_pole([drawn, LineString([(200, 0), (0, 0)])], poles, 15.0)
    assert sorted(len(g.coords) for g in got) == [2, 2]
    assert all((106, 9) not in g.coords for g in got)


def _sides(x0, y0, x1, y1, kinds="FSRS"):
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [[*a, *b, k] for a, b, k in zip(ring, [*ring[1:], ring[0]], kinds)]


def test_a_back_yard_line_is_taken_to_stand_on_the_lot_line_it_follows() -> None:
    lot = _sides(0, 0, 60, 100)
    (got,) = lot_lines_beside(lot, [LineString([(-200, 130), (200, 134)])])  # drawn 32 ft behind
    assert {c[1] for c in got.coords} == {100}
    for line in (
        [(-200, 140), (200, 140)],  # too far to be its own
        [(30, 90), (30, 300)],  # across it
        [(-200, -20), (200, -20)], [(-200, 15), (200, 15)],  # the street's own, outside and inside the lot
        [(55, 110), (400, 110)],  # past its corner
    ):
        assert lot_lines_beside(lot, [LineString(line)]) == []


def test_lines_that_meet_and_go_one_way_are_one_run() -> None:
    a, b, turn, away = ([(0, 0), (100, 0)], [(101, 1), (200, 5)], [(200, 5), (200, 90)], [(300, 5), (400, 5)])
    runs = straight_runs([LineString(x) for x in (a, b, turn, away)])
    assert runs[0] == runs[1] and len(set(runs)) == 3 and straight_runs([]) == []


# --- the maps ----------------------------------------------------------------


def _layers(**more) -> tuple[um.Layer, ...]:
    return um.parse({"layers": {"wires": {
        "kind": "wire", "what": LINE, "off_ft": 9.5, "basis": "b", "poles": ["poles"], "snap_ft": 15,
        "exclude": {"Line_Type": ["UG"]}, **more,
    }}}, {})


@pytest.fixture
def snap(tmp_path: Path, monkeypatch) -> Path:
    def write(key, feats):
        (tmp_path / f"{key}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": shapely.geometry.mapping(g), "properties": p} for g, p in feats
        ]}), encoding="utf-8")

    write("wires", [(LineString([(0, 12), (300, 12)]), {"Line_Type": "OH"}),
                    (LineString([(0, 500), (300, 500)]), {"Line_Type": "UG"})])
    write("poles", [(Point(0, 0), {}), (Point(300, 0), {})])
    write("high", [(LineString([(0, 900), (300, 900)]), {})])
    return tmp_path


def _reading(snap: Path, monkeypatch, layers, *box, tlid="T", edges=None) -> ug.Reading | None:
    monkeypatch.setattr(ug, "load_layers", lambda: layers)
    row = {"TLID": tlid, "lot_wkb": shapely.to_wkb(shapely.box(*box)), **({} if edges is None else {"edges_json": json.dumps(edges)})}
    ug.with_utility([row], snap)
    return ug.reading_of(row)


def test_the_building_keeps_off_the_poles_line_and_the_drawing(snap: Path, monkeypatch) -> None:
    """10600 SE Pardee St: laid on the poles beside it the line was 9.6 ft away,
    as the utility drew it 6.4, and the wires about 7."""
    got = _reading(snap, monkeypatch, _layers(), 0, -100, 300, -4)
    assert got is not None and [p.kind for p in got.parts] == ["wire"]
    # South of it the poles are the nearer, north of it the drawing (12 ft up).
    assert got.stands_on({"building": shapely.geometry.mapping(shapely.box(0, -30, 80, -5))["coordinates"][0]})
    assert not got.stands_on({"building": shapely.geometry.mapping(shapely.box(0, -35, 80, -10))["coordinates"][0]})
    north = _reading(snap, monkeypatch, _layers(), 0, 14, 300, 100)
    assert north.stands_on({"building": shapely.geometry.mapping(shapely.box(0, 20, 80, 45))["coordinates"][0]})
    assert not north.stands_on({"building": shapely.geometry.mapping(shapely.box(0, 22, 80, 47))["coordinates"][0]})
    # The one underground is no wire.
    assert _reading(snap, monkeypatch, _layers(), 0, 450, 300, 550) is None


def test_a_line_whose_place_is_not_settled_stands_in_both(snap: Path, monkeypatch) -> None:
    plan = {"building": shapely.geometry.mapping(shapely.box(312, -40, 337, 40))["coordinates"][0]}
    one = _reading(snap, monkeypatch, _layers(), 305, -50, 400, 50)
    both = _reading(snap, monkeypatch, _layers(or_moved_ft=[3.5, 0.0]), 305, -50, 400, 50)
    assert not one.stands_on(plan) and both.stands_on(plan)


def test_a_line_behind_the_lot_stands_on_its_lot_line_too(snap: Path, monkeypatch) -> None:
    """16235 SE Brooklyn St: drawn 33 ft off the building, really 6 to 7."""
    box = (0, 40, 300, 140)  # its near side 28 ft from the nearest drawn wire
    plan = {"building": shapely.geometry.mapping(shapely.box(0, 47, 80, 72))["coordinates"][0]}
    layers = _layers(clear_ft=11.5, lot_line_ft=35)
    got = _reading(snap, monkeypatch, layers, *box, edges=_sides(*box, "RSFS"))
    assert got is not None and len(got.parts) == 1 and got.parts[0].kind == "wire" and got.parts[0].clear_ft == 11.5
    ((_, words),) = got.stands_on(plan)
    assert words == f"{LINE}, taken to stand on the lot line it follows, is 7.0 ft from the drawn building, which keeps 9.5 ft off it"
    # Parking may stand there, a building 9.5 ft off is left alone, and a reader's finding beats it.
    assert not got.stands_on({"building": shapely.geometry.mapping(shapely.box(0, 50, 80, 75))["coordinates"][0], "court": plan["building"]})
    monkeypatch.setattr(wire_readings, "load", lambda: {"T": (40.0, 59.5)})
    assert not _reading(snap, monkeypatch, layers, *box, edges=_sides(*box, "RSFS")).stands_on(plan)
    # The street's own line, a lot with no edges read, and a layer that does not ask.
    assert _reading(snap, monkeypatch, layers, *box, edges=_sides(*box, "FSRS")) is None
    assert _reading(snap, monkeypatch, layers, *box) is None
    assert _reading(snap, monkeypatch, _layers(clear_ft=11.5), *box, edges=_sides(*box, "RSFS")) is None


def test_another_datasets_lines_are_read_with_it(snap: Path, monkeypatch) -> None:
    assert _reading(snap, monkeypatch, _layers(), 0, 890, 300, 990) is None
    assert _reading(snap, monkeypatch, _layers(also=["high"]), 0, 890, 300, 990) is not None


def test_a_snapshot_without_the_poles_is_refused(snap: Path) -> None:
    layers = _layers(also=["high"])
    assert um.missing(snap, layers) == ()
    (snap / "poles.geojson").unlink()
    assert um.missing(snap, layers) == ("poles",)
    assert um.missing(None, layers) == ("wires", "high", "poles")


def test_a_wire_layer_and_only_one_names_its_poles() -> None:
    with pytest.raises(ValueError, match="names its poles"):
        um.parse({"layers": {"x": {"kind": "wire", "what": "w", "off_ft": 9.5, "basis": "b"}}}, {})
    with pytest.raises(ValueError, match="lot_line_ft"):
        um.parse({"layers": {"x": {"kind": "power", "what": "w", "off_ft": 9.5, "basis": "b", "lot_line_ft": 35}}}, {})
    with pytest.raises(ValueError, match="names its poles"):
        um.parse({"layers": {"x": {"kind": "power", "what": "w", "off_ft": 9.5, "basis": "b", "poles": ["p"], "snap_ft": 9}}}, {})


def test_both_utilities_lines_are_read_and_say_where_they_lie() -> None:
    from flats.ingest.sources import load_pipeline

    wires = {x.key: x for x in ug.load_layers() if x.kind == um.WIRE}
    assert set(wires) == {"util_wires_pge", "util_wires_pacificorp"}
    held = load_pipeline().datasets
    for layer in wires.values():
        assert (layer.off_ft, layer.clear_ft, layer.lot_line_ft) == (9.5, 11.5, 35.0) and set(layer.datasets) <= set(held)
    assert wires["util_wires_pacificorp"].or_moved_ft == (3.5, 0.0)
    assert held["util_wires_pacificorp"].shift_ft == held["util_poles_pacificorp"].shift_ft == (0.0, -2.1)


# --- a plan against it -------------------------------------------------------


def test_the_building_keeps_off_and_the_paving_may_be_under_it() -> None:
    def across(y):
        return LineString([(-50, y), (150, y)])

    assert _on(_wire(across(34))) != [] and _on(_wire(across(35))) == []
    assert _on(_wire(across(10))) == [f"{LINE} is on or over the drawn building"]
    # No wall is kept off it: that is for ground a wall may not stand on.
    assert ug.Reading((_wire(across(35)),)).no_wall == ()


def test_a_readers_finding_beats_the_map_only_where_he_looked() -> None:
    over = LineString([(-50, 10), (150, 10)])
    middle = shapely.Polygon(PLAN["building"]).centroid
    assert _on(_wire(over, read_at=(middle.x + 0.5, middle.y))) == []
    assert _on(_wire(over, read_at=(middle.x + 5.0, middle.y))) != []


def test_the_finding_reaches_the_lots_row(snap: Path, monkeypatch) -> None:
    monkeypatch.setattr(wire_readings, "load", lambda: {"1S2E02DC  -00100": (40.0, -17.5)})
    building = {"building": shapely.geometry.mapping(shapely.box(0, -30, 80, -5))["coordinates"][0]}
    for tlid, clear in (("1S2E02DC  -00100", True), ("1S2E02DC  -00200", False)):
        got = _reading(snap, monkeypatch, _layers(), 0, -100, 300, -4, tlid=tlid)
        assert (not got.stands_on(building)) is clear


def test_the_findings_say_who_and_what_and_a_doubled_lot_is_refused(tmp_path: Path) -> None:
    held = wire_readings.load()
    assert len(held) == 109 and "1S2E02DC  -00100" in held
    head = "tlid,address,x,y,found,by,read\n"
    row = "A1,1 Elm,1,2,No wire,a reader,2026-12-30\n"
    for text in (head + row + row, head + row.replace("a reader", "")):
        path = tmp_path / "r.csv"
        path.write_text(text, encoding="utf-8")
        wire_readings.load.cache_clear()
        with pytest.raises(ValueError, match="stands twice, or lacks"):
            wire_readings.load(path)
    wire_readings.load.cache_clear()


def test_a_finding_on_the_live_building_says_nothing_of_a_plan_that_has_moved() -> None:
    """9211 SE Holgate Blvd: read where the building stands on the site, not where the last scan drew it."""
    x, y = wire_readings.load()["1S2E09DC  -04900"]
    part = _wire(LineString([(x - 60, y), (x + 60, y)]), read_at=(x, y))
    at = shapely.box(x - 40, y - 12.5, x + 40, y + 12.5)
    assert part.read_clear(at) and not part.read_clear(shapely.affinity.translate(at, ug.SAME_SPOT_FT + 1, 0))


def test_no_reading_and_no_hold_name_the_same_lot() -> None:
    import csv

    path = wire_readings.CONFIG.with_name("wire_holds.csv")
    with path.open(encoding="utf-8", newline="") as src:
        held = {r["tlid"].rstrip() for r in csv.DictReader(x for x in src if not x.startswith("#"))}
    # 6901 NE Prescott was in both: the later look could not settle it, so its finding is taken out.
    assert "1N2E20BD  -05900" in held and not held & set(wire_readings.load())


def test_a_building_that_has_to_move_goes_farther_than_one_left_alone(snap: Path, monkeypatch) -> None:
    line = LineString([(-50, 35), (150, 35)])  # 10 ft off the building
    assert _on(_wire(line)) == []
    assert ug.Reading((_wire(line),)).building_off.intersects(shapely.Polygon(PLAN["building"]))
    # The row carries it, for a lot the 9.5 ft alone does not reach.
    got = _reading(snap, monkeypatch, _layers(clear_ft=11.5), 0, -100, 300, -10.5)
    assert got is not None and got.parts[0].clear_ft == 11.5
    assert _reading(snap, monkeypatch, _layers(), 0, -100, 300, -10.5) is None


# --- the whole screen --------------------------------------------------------


@pytest.fixture(scope="module")
def across(corpus):  # noqa: F811
    """105 by 110 ft, its spacing read: the building lies along the street
    with the drive beside it, on whichever flank."""
    w, d = 105.0, 110.0
    lines = [(X0, Y0, X0 + w, Y0), (X0 + w, Y0, X0 + w, Y0 + d), (X0 + w, Y0 + d, X0, Y0 + d), (X0, Y0 + d, X0, Y0)]
    road = [*dedication.key(*lines[0]), 45.0, True, None, {"street_class_washington": "arterial"}]
    return dataclasses.replace(lot_from_row({
        **county_row(45.0, "arterial", True),
        "zone": "R-6", "area_sqft": w * d, "frontage_ft": w, "lot_width_ft": w, "lot_depth_ft": d,
        "edges_json": json.dumps([[*xy, cls] for xy, cls in zip(lines, "FSRS")]), "road_widths_json": json.dumps([road]),
        "street_kind_json": json.dumps(["street", None, None, None]),
        "ovl_fema_sfha": False, "ovl_fema_floodway": False, "sewer_main_dist_ft": 12.0, "in_sewer_district": None,
        "wkb": shapely.to_wkb(shapely.box(X0 + 5, Y0 + 10, X0 + w - 5, Y0 + d - 5)),
        "lot_wkb": shapely.to_wkb(shapely.box(X0, Y0, X0 + w, Y0 + d)),
    }, corpus.layers), driveway_spacing_at=((((X0, Y0, X0 + w, Y0),), "clear", (), None),))


def test_the_plan_is_turned_round_where_its_drives_side_is_the_only_clear_one(corpus, across, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(cu, "WAYS", ())  # the last way alone
    s, body = _screen(corpus, across)
    side = body.bounds[0] - 4  # 4 ft off the end away from the drive
    assert shapely.Polygon(s.drawing["lane"]).bounds[0] >= body.bounds[2] - 0.1
    wire = LineString([(side, Y0 - 50), (side, Y0 + 160)])
    got, moved = _screen(corpus, across, _wire(wire))
    assert wire.distance(moved) >= 11.4 and got.signed.colour is s.signed.colour
    assert got.signed.reasons == s.signed.reasons
    # The drive now stands on the other flank, under the line, which it may.
    assert shapely.Polygon(got.drawing["lane"]).bounds[2] <= moved.bounds[0] + 0.1
    assert got.lot.drive_try is None
    # A pipe is not asked that way.
    kept, same = _screen(corpus, across, _part(wire))
    assert same.equals(body) and cu.PIPE_REASON in kept.signed.reasons


def _beside(corpus, tmp_path, *parts):  # noqa: F811
    """Portland R5, 80 by 99 ft: it fits only end-on with the parking beside
    the building, open straight on the street, which the code lets into one
    side yard. 2811 SE 120th Ave and 5233 SE Harney Dr are of this shape."""
    from flats.tests import test_end_door as ends

    s = ends._screen(corpus, tmp_path, 80.0, 99.0, utility=ug.Reading(parts) if parts else None)
    body, court = (shapely.Polygon(shown_drawing(s.drawing)[k]) for k in ("building", "court"))
    return s, body, court


def test_parking_open_on_the_street_is_turned_round_too(corpus, tmp_path) -> None:  # noqa: F811
    from flats.foundation import doors
    from flats.ingest import end_door
    from flats.tests.test_fire import X0 as WEST
    from flats.tests.test_fire import Y0 as SOUTH

    s, body, court = _beside(corpus, tmp_path / "a")
    assert s.fit.beside and not s.drawing.get("lane") and court.bounds[2] <= body.bounds[0] + 0.1
    side = body.bounds[2] + 4  # over the neighbour's line, away from the parking
    wire = LineString([(side, SOUTH - 60), (side, SOUTH + 200)])
    got, moved, paved = _beside(corpus, tmp_path / "b", _wire(wire))
    assert wire.distance(moved) >= 11.4 and paved.bounds[0] >= moved.bounds[2] - 0.1
    assert got.signed.colour is s.signed.colour and got.signed.reasons == s.signed.reasons
    assert {f.code for f in got.signed.flags} == {f.code for f in s.signed.flags}
    # The whole plan as it was: its size, its side yard, its parking on the lot
    # and as near the street, and the building's own way round.
    assert (paved.area, moved.area) == (pytest.approx(court.area, rel=0.01), pytest.approx(body.area, rel=0.01))
    assert moved.bounds[0] >= WEST + 5 - 0.1 and paved.bounds[2] <= WEST + 80 + 0.1
    assert abs(paved.bounds[1] - court.bounds[1]) <= 1.0
    assert got.drawing[end_door.KEY]["looks"] == [0.0, -1.0] and got.drawing[end_door.KEY]["others_look"] == [1.0, 0.0]
    # Its steps are measured where the doors now are, over the parking.
    assert got.foundation["door_face_rule"] == doors.STREET_END and got.lot.drive_try is None
    # With a line where it would stand too there is no such plan, and a pipe is not asked.
    near = LineString([(WEST + 20, SOUTH - 60), (WEST + 20, SOUTH + 200)])
    for parts, reason in (((_wire(wire), _wire(near)), cu.WIRE_REASON), ((_part(wire.buffer(6)),), cu.PIPE_REASON)):
        kept, same, _ = _beside(corpus, tmp_path / reason / str(len(parts)), *parts)
        assert same.equals(body) and reason in kept.signed.reasons


def test_the_building_slides_back_from_a_line_along_the_street(corpus, across) -> None:  # noqa: F811
    s, body = _screen(corpus, across)
    street = body.bounds[1] - 8
    wire = LineString([(X0 - 200, street), (X0 + 300, street)])
    got, moved = _screen(corpus, across, _wire(wire))
    assert wire.distance(moved) >= 11.4 and got.signed.colour is s.signed.colour
    assert got.signed.reasons == s.signed.reasons


def test_with_no_clear_spot_it_is_yellow_and_never_red(corpus, lot, plain) -> None:  # noqa: F811
    s, body = plain
    got, same = _screen(corpus, lot, _wire(shapely.box(X0 - 9, Y0 - 9, X0 + W, Y0 + D), 0.0, clear=0.0))
    assert same.equals(body)
    for x in (got.screening, got.signed):
        assert x.colour is Colour.yellow and x.triage is not Triage.green
        assert cu.WIRE_REASON in x.reasons
        (flag,) = [f for f in x.flags if f.code == cu.WIRE_FLAG]
        assert cu.WIRE_RULING in flag.source
    assert registry()[cu.WIRE_FLAG].severity >= 4
