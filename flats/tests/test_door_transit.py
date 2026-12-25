"""The street the front doors must face on a Portland lot with several
(FOLLOWUPS 386): the public one beside a private drive, and in the
multi-dwelling zones the transit street of the highest class
(PCC 33.110.230.B.3, 33.120.231.B.3; :mod:`flats.ingest.door_transit`).

The outlines are s4's own rows (data/quadfit_rel20full/s4_lots.parquet), lots
the release 29 read found GREEN with their doors on the wrong street.
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace
from typing import Any

import pytest
import shapely
from shapely.geometry import LineString, box

from flats.geom import pdx_transit as pt
from flats.geom.edges import bearing_delta
from flats.ingest import door_transit as dt
from flats.ingest.quadfit import (
    _door_lines,
    _door_streets,
    _doors_face_a_street,
    _front_face_lines,
    _only_drives,
    _street_kinds,
    door_bearings,
    drawn_door_turned,
    lot_edges,
    lot_from_row,
)
from flats.score import relief, slack
from flats.score.paper import door_limit
from flats.score.screen import ENTRANCE_STREET, Triage, screen
from flats.tests.test_entrance_orientation import POD, _fit, codes, facts, rules
from flats.designs.model import Orientation, Plat
from flats.encode.load import load_trusted

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"


def _row(tlid: str, zone: str, tier: str, bearings: str, edges: list[list[Any]], kinds: list[str | None], **kw: Any) -> dict[str, Any]:
    ring = shapely.Polygon([(e[0], e[1]) for e in edges])
    return {
        "TLID": tlid, "jurisdiction": "portland", "zone": zone, "zone_raw": zone, "tier": tier,
        "front_bearings_json": bearings, "edges_json": json.dumps(edges), "street_kind_json": json.dumps(kinds),
        "lot_wkb": shapely.to_wkb(ring), "area_sqft": ring.area, "frontage_ft": 50.0, **kw,
    }


#: R5 on a private drive (south, 180 ft) and a public street (east, 70 ft).
DRIVE_AND_STREET = _row(
    "1S2E09DD  -08500", "R5", "B", "[176.78, 88.07]",
    [[7673650.27, 672342.58, 7673647.92, 672272.94, "F"], [7673647.92, 672272.94, 7673468.2, 672283.06, "F"],
     [7673468.2, 672283.06, 7673334.41, 672290.6, "S"], [7673334.41, 672290.6, 7673336.71, 672360.19, "R"],
     [7673336.71, 672360.19, 7673650.27, 672342.58, "R"]],
    ["street", "drive", None, None, None],
)
#: R10 whose only street is a private drive.
DRIVE_ONLY = _row(
    "1N1E03AD  -07000", "R10", "A", "[55.47]",
    [[7648563.22, 712068.9, 7648882.43, 711876.36, "S"], [7648882.43, 711876.36, 7648841.56, 711816.96, "S"],
     [7648841.56, 711816.96, 7648818.29, 711783.14, "F"], [7648818.29, 711783.14, 7648710.39, 711857.42, "S"],
     [7648710.39, 711857.42, 7648588.79, 711903.85, "S"], [7648588.79, 711903.85, 7648456.63, 711923.73, "S"],
     [7648456.63, 711923.73, 7648496.51, 712085.36, "R"], [7648496.51, 712085.36, 7648563.22, 712068.9, "S"]],
    [None, None, "drive", None, None, None, None, None],
)
#: RM2 on a corner of two public streets, one of them a transit street.
TRANSIT_CORNER = _row(
    "1S2E10AD  -04700", "RM2", "B", "[88.55, 0.97]",
    [[7679350.78, 674048.73, 7679348.12, 673944.4, "R"], [7679348.12, 673944.4, 7679253.1, 673942.79, "F"],
     [7679253.1, 673942.79, 7679255.88, 674052.39, "F"], [7679255.88, 674052.39, 7679350.78, 674048.73, "R"]],
    [None, "street", "street", None],
)


@pytest.fixture(scope="module")
def layers() -> dict[str, Any]:
    return dict(load_trusted(strict=False).rules.layers)


def _faced(lot: Any) -> list[float]:
    return sorted(round(e.bearing_deg, 1) for e in _door_streets(lot.edges))


# --- part 1: a private drive beside a public street -----------------------------


def test_a_public_street_beside_the_drive_takes_the_doors(layers) -> None:
    lot = lot_from_row(DRIVE_AND_STREET, layers)
    assert _faced(lot) == [88.1]
    assert not any(bearing_delta(b, 176.78) < 45 for b in door_bearings(lot))
    # The drive is a street for everything else: the corner and the yards.
    assert lot.facts.corner
    assert len([e for e in lot.edges.edges if e.cls.value == "front"]) == 2


def test_a_plan_on_the_drive_faces_no_street_and_the_turned_one_does(layers) -> None:
    lot = lot_from_row(DRIVE_AND_STREET, layers)
    x, y = 7673560.0, 672310.0
    along = box(x - 40, y - 12.5, x + 40, y + 12.5)  # long side to the drive
    across = box(7673600.0 - 12.5, y - 30, 7673600.0 + 12.5, y + 30)
    ring = lambda g: list(g.exterior.coords)  # noqa: E731
    assert not _doors_face_a_street(ring(along), 80.0, _door_lines(lot), 45.0)
    assert _doors_face_a_street(ring(across), 60.0, _door_lines(lot), 45.0)


def test_a_drive_alone_is_still_the_street(layers) -> None:
    lot = lot_from_row(DRIVE_ONLY, layers)
    assert _faced(lot) == [55.5]


def test_a_flag_lot_is_exempt_and_keeps_the_drive(layers) -> None:
    assert len(_door_streets(lot_edges(DRIVE_AND_STREET, None, (), layers))) == 1
    assert len(_door_streets(lot_edges(DRIVE_AND_STREET, None, (), layers, True))) == 2


def test_the_portland_pockets_take_the_same_sentence(layers) -> None:
    for where in (PORTLAND, "or/multnomah/_unincorporated"):
        got = layers[where].private_drives
        assert got.street and got.doors is False, where


# --- part 2: the transit street -------------------------------------------------


@pytest.mark.parametrize("zone", ["RM1", "RM2", "RM3", "RM4", "RX", "CI1"])
def test_the_multi_dwelling_zones_name_the_transit_street(layers, zone) -> None:
    assert dt.zone_names_it(layers[PORTLAND], zone, {})
    assert not dt.zone_names_it(layers[PORTLAND], "CM2", {})
    assert not dt.zone_names_it(None, "RM1", {})


def test_a_multi_dwelling_corner_faces_its_transit_street(layers) -> None:
    lot = lot_from_row(TRANSIT_CORNER, layers)
    assert lot.facts.entrance_street_read is True
    assert _faced(lot) == [1.0]  # the south line, not the west one
    # The same corner in a single-dwelling zone may face either.
    assert len(_faced(lot_from_row({**TRANSIT_CORNER, "zone": "R5", "zone_raw": "R5"}, layers))) == 2


F, S, R = "F", "S", "R"
LOT = box(0, 0, 80, 120)
CORNER = {
    "TLID": "T", "jurisdiction": "portland", "tier": "B", "front_bearings_json": "[90.0, 0.0]",
    "edges_json": json.dumps([[0, 0, 80, 0, F], [80, 0, 80, 120, F], [80, 120, 0, 120, R], [0, 120, 0, 0, S]]),
    "street_kind_json": json.dumps(["street", "street", None, None]),
}


def _map(*rows, loose=()):
    corners = [(LineString([(-5000, -5000), (-4990, -5000)]), "far", "TA"), (LineString([(5000, 5000), (4990, 5000)]), "far", "TA")]
    return pt.TransitMap.build([*rows, *corners], loose)


def _south(code: str, y: float = -30.0):
    return LineString([(-400, y), (500, y)]), "SE SOUTH ST", code


def _east(code: str, x: float = 110.0):
    return LineString([(x, -400), (x, 500)]), "SE EAST AVE", code


def _held(monkeypatch, tm, row=CORNER, observed=None, geom=LOT):
    monkeypatch.setattr(pt, "front_max_map", lambda j: None if tm is None else (tm, pt.NO_DISTRICTS))
    edges = lot_edges(row)
    got, read = dt.held_to_transit(edges, geom, "portland", observed or {}, only_drives=_only_drives(row))
    # y or x of each door line: the south line lies at y 0, the east at x 80.
    return {("south" if e.y1 == e.y2 == 0 else "east") for e in _door_streets(got)}, read


BOTH = {"south", "east"}


@pytest.mark.parametrize(
    ("rows", "faced", "read"),
    [
        ([], BOTH, True),  # no transit street: the applicant chooses
        ([_south("TA")], {"south"}, True),
        ([_east("MTP")], {"east"}, True),
        ([_south("TA"), _east("MTP")], {"east"}, True),  # the highest class
        ([_south("CT"), _east("TA")], {"east"}, True),
        ([_south("MTP"), _east("MTP")], BOTH, True),  # one class: a choice
        ([_south("MTP"), _east("RTMTP")], {"east"}, True),
        # A Regional Transitway alone may be a Trafficway, no transit street:
        # facing it is right either way beside a street of no class, and
        # unread beside one that has a class.
        ([_south("RT")], {"south"}, True),
        ([_south("RT"), _east("TA")], BOTH, False),
    ],
)
def test_the_highest_class_takes_the_doors(monkeypatch, rows, faced, read) -> None:
    assert _held(monkeypatch, _map(*rows)) == (faced, read)


def test_an_unread_class_is_not_settled(monkeypatch) -> None:
    # An unclassified segment on the east street: it may rank the top.
    loose = [LineString([(110, -400), (110, 500)])]
    assert _held(monkeypatch, _map(_south("MTP"), loose=loose)) == (BOTH, False)
    # Off the map, or no map at all.
    assert _held(monkeypatch, None) == (BOTH, False)
    assert _held(monkeypatch, _map(), geom=box(9000, 9000, 9080, 9120)) == (BOTH, False)


def test_a_line_nothing_calls_a_street_may_be_the_transit_street(monkeypatch) -> None:
    # 30 ft beyond the rear line: with no transit street of its own the lot is unread.
    behind = (LineString([(-400, 150), (500, 150)]), "N REAR ST", "TA")
    assert _held(monkeypatch, _map(behind))[1] is False
    assert _held(monkeypatch, _map(behind, _east("TA"))) == ({"east"}, True)


def test_a_rounded_corners_short_piece_ranks_nothing(monkeypatch) -> None:
    # The east street's last 8 ft bends along the transit street on the south.
    row = {
        **CORNER,
        "edges_json": json.dumps([[0, 0, 72, 0, F], [72, 0, 80, 1, F], [80, 1, 80, 120, F], [80, 120, 0, 120, R], [0, 120, 0, 0, S]]),
        "street_kind_json": json.dumps(["street", "street", "street", None, None]),
    }
    tm = _map(_south("TA"))
    edges = lot_edges(row)
    long_east = [e for e in edges.edges if e.x1 == e.x2 == 80]
    bend = [e for e in edges.edges if e.y1 == 0 and e.y2 == 1]
    assert dt.street_rank(tm, [*bend, *long_east])[0] == 0
    assert _held(monkeypatch, tm, row)[1] is True


def test_the_exempt_and_the_drive_only_lots_keep_their_streets(monkeypatch) -> None:
    tm = _map(_south("TA"))
    assert _held(monkeypatch, tm, observed={"pdx_flag_lot": True}) == (BOTH, True)
    drives = {**CORNER, "street_kind_json": json.dumps(["drive", "drive", None, None])}
    assert _only_drives(drives) and _street_kinds(drives)
    assert _held(monkeypatch, tm, drives) == (BOTH, True)
    # No kinds on record is not a lot on drives alone.
    assert not _only_drives({**CORNER, "street_kind_json": None})
    # A drive beside one public street: the public street's, whatever its class (L11).
    beside = {**CORNER, "street_kind_json": json.dumps(["drive", "street", None, None])}
    assert _held(monkeypatch, tm, beside) == ({"east"}, True)


# --- the screen -----------------------------------------------------------------


def _screen(read: bool | None, *, corner: bool = True, value: str = "required_transit"):
    return screen(
        rules(entrance_faces_street=value),
        facts(lot_sqft=12000, street_bearings=(0.0,), corner=corner, through_lot=False, entrance_street_read=read),
        POD,
        _fit(0.0, Orientation.width_facing),
        policy=slack.SlackPolicy(tolerance={"fit_ft": 0.5}),
        relief=relief.load_policy(),
    )


def test_the_screen_holds_an_unread_street_and_never_fails_it() -> None:
    assert "ENTRANCE-STREET" not in codes(_screen(True))
    for read, corner in ((False, True), (False, False), (None, True)):
        got = _screen(read, corner=corner)
        assert "ENTRANCE-STREET" in codes(got), (read, corner)
        assert not any(c.check == ENTRANCE_STREET for c in got.checks)
    # One street, nothing read: the one street is the one it faces.
    assert "ENTRANCE-STREET" not in codes(_screen(None, corner=False))
    assert "ENTRANCE-STREET" not in codes(_screen(False, value="required"))


# --- the steps are measured at the face the doors stand on ------------------------


def test_the_front_face_is_named_from_the_streets_a_door_may_face(layers) -> None:
    from types import SimpleNamespace

    lot = lot_from_row(DRIVE_AND_STREET, layers)
    s = SimpleNamespace(rules=rules(entrance_faces_street="required"))
    assert len(_front_face_lines(s, lot)) == 1
    free = SimpleNamespace(rules=rules(entrance_faces_street="not_required"))
    assert len(_front_face_lines(free, lot)) == 2
    assert len(_front_face_lines(s, lot_from_row(DRIVE_ONLY, layers))) == 1


# --- a townhouse row keeps to the front, which may be the drive ----------------

#: 1S224CA01500 (Washington County R-9), GREEN in release 29 as townhouses
#: with both long walls along the private drive.
WASH_DRIVE = _row(
    "1S224CA01500", "R-9", "B", "[16.63, 106.63]",
    [
        [7591215.0, 666123.0, 7591086.0, 666084.0, "F"],
        [7591086.0, 666084.0, 7591058.0, 666178.0, "F"],
        [7591058.0, 666178.0, 7591187.0, 666216.0, "R"],
        [7591187.0, 666216.0, 7591215.0, 666123.0, "R"],
    ],
    ["drive", "street", None, None],
    jurisdiction="washington_unincorporated",
)


def _plan(lot: Any, turn: float, plat: Any) -> Any:
    """The pod in the middle of the lot, its long side ``turn`` degrees."""
    from shapely import affinity

    x, y = 7591136.0, 666150.0
    pod = affinity.rotate(box(x - 40, y - 12.5, x + 40, y + 12.5), turn)
    return SimpleNamespace(
        design=POD.model_copy(update={"plat": plat}),
        rules={"entrance_faces_street": "required", "entrance_angle_max_deg": 45, "orientation_constraint": "axis_required"},
        lot=lot, front_deg=None, drawing={"fits": True, "building": [list(c) for c in pod.exterior.coords]},
    )


def test_a_townhouse_row_along_the_drive_is_held(layers) -> None:
    lot = lot_from_row(WASH_DRIVE, layers)
    assert [round(e.length_ft) for e in _door_streets(lot.edges)] == [98]
    assert door_limit(_plan(lot, 16.6, Plat.unit_lots).rules, POD) is None
    assert drawn_door_turned(_plan(lot, 16.6, Plat.unit_lots))
    assert not drawn_door_turned(_plan(lot, 106.6, Plat.unit_lots))


def test_a_lot_with_no_shut_line_is_read_as_before(layers) -> None:
    lot = lot_from_row({**WASH_DRIVE, "street_kind_json": json.dumps(["street", "street", None, None])}, layers)
    assert not drawn_door_turned(_plan(lot, 16.6, Plat.unit_lots))
    alone = lot_from_row({**WASH_DRIVE, "street_kind_json": json.dumps(["drive", "drive", None, None])}, layers)
    assert not drawn_door_turned(_plan(alone, 16.6, Plat.unit_lots))


def test_the_screen_holds_the_townhouse_row_drawn_off_the_street() -> None:
    way = _fit(0.0, Orientation.width_facing)
    pol = {"policy": slack.load_policy(), "relief": relief.load_policy()}
    zone = {"entrance_faces_street": "required", "entrance_angle_max_deg": 45, "orientation_constraint": "axis_required"}
    held = screen(rules(**zone), dataclasses.replace(facts(), entrance_drawn_turned=True), POD, way, **pol)
    free = screen(rules(**zone), facts(), POD, way, **pol)
    assert "ENTRANCE-DRAWN" in codes(held) and "ENTRANCE-DRAWN" not in codes(free)


@pytest.mark.parametrize("short, held", [(0.4, True), (0.6, False)])
def test_doors_drawn_off_the_street_are_held_on_a_tight_fit_too(short, held) -> None:
    """1N2E21AD  -13100 (FOLLOWUPS 530): GREEN end-on to its only street. Its
    plan missed the fit by half a foot, which is drawn and may be GREEN, and
    the doors were asked only of a plan that fits outright. Past the half foot
    it is a miss, RED on its own account, and its doors are not asked."""
    way = _fit(0.0, Orientation.width_facing)
    pol = {"policy": slack.load_policy(), "relief": relief.load_policy()}
    zone = {"entrance_faces_street": "required", "entrance_angle_max_deg": 45}
    out_of_line = dataclasses.replace(facts(), entrance_drawn_turned=True)
    # As much less depth as leaves the building and its court ``short`` of it.
    less = screen(rules(**zone), out_of_line, POD, way, **pol).fit_slack_ft + short
    miss = dataclasses.replace(way, fits=False, slack_ft=way.slack_ft - less, best_depth_ft=way.best_depth_ft - less)
    got = screen(rules(**zone), out_of_line, POD, miss, **pol)
    assert got.fit_slack_ft == pytest.approx(-short) and got.tight_fit is held
    assert ("ENTRANCE-DRAWN" in codes(got)) is held
    if held:
        assert got.triage is not Triage.green
