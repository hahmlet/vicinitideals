"""Which street lines and directions a front door may face (FOLLOWUPS 64
round 5, batch A).

Where the code makes the doors face a street
(:func:`flats.score.paper.door_limit`) the fit stands the door face within
the code's angle of a street direction the lot abuts
(:func:`flats.ingest.quadfit.door_bearings`), and the drawing is read for a
wall held toward a street line (:func:`flats.ingest.quadfit._door_lines`).

* fg5 #35, 1S201DD04000 (Washington County R-9): a 2 ft jog where the
  frontage steps was its own street direction, 39 degrees off the street,
  and a door 82 degrees off the street passed facing it. A street direction
  needs :data:`~flats.ingest.quadfit.DOOR_LINE_MIN_FT` of street line.
* 1S123AB00100: a frontage bowed into short pieces keeps every direction it
  bends through; only a lone short piece is dropped (coordinator 2026-11-28).
* fg5 #22, 1S212AB00801 (Washington County R-5): the north line is an 8 ft
  street stub, a 98 ft side line and 107 ft that only a private drive on a
  zero-value tract makes a street. The doors faced the north line. A door
  may face a drive only where the code counts it, and Washington County's
  does not for this (coordinator 2026-11-28). Where no public street serves
  the lot, though, the drive is its street for the doors (Steph 2026-11-28).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from flats.ingest.quadfit import (
    CURVE_TURN_MAX_DEG,
    DOOR_LINE_MIN_FT,
    _curved,
    _direction_ft,
    CURVE_PIECE_MAX_FT,
    _bent_runs,
    _door_lines,
    _door_runs,
    _door_streets,
    _doors_face_a_street,
    _run_faced,
    _run_points,
    door_bearings,
    drawn_door_turned,
    lot_edges,
    street_directions,
)
from flats.rules.loader import _parse_private_drives
from flats.rules.model import PrivateDriveRuling

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
WASHCO = ROOT / "flats/config/jurisdictions/or/washington/_unincorporated.yaml"
WASHCO_LAYER = "or/washington/_unincorporated"

#: s4's rows for the three lots (data/quadfit_ow/s4_lots.parquet, run 134).
JOG = {
    "TLID": "1S201DD04000",
    "jurisdiction": "washington_unincorporated",
    "edges_json": json.dumps([
        [7594890.97, 679297.07, 7594888.74, 679230.8, "R"],
        [7594888.74, 679230.8, 7594589.11, 679248.5, "S"],
        [7594589.11, 679248.5, 7594587.8, 679250.2, "F"],
        [7594587.8, 679250.2, 7594589.51, 679314.28, "F"],
        [7594589.51, 679314.28, 7594890.97, 679297.07, "S"],
    ]),
    "front_bearings_json": "[88.47, 127.6]",
    "street_kind_json": json.dumps([None, None, "street", "street", None]),
}
BOWED = {
    "TLID": "1S123AB00100",
    "jurisdiction": "washington_unincorporated",
    "edges_json": json.dumps([
        [7619697.81, 668058.99, 7619922.95, 668052.69, "S"],
        [7619922.95, 668052.69, 7619919.93, 667966.8, "R"],
        [7619919.93, 667966.8, 7619702.35, 667949.07, "S"],
        [7619702.35, 667949.07, 7619696.11, 667986.9, "F"],
        [7619696.11, 667986.9, 7619706.66, 668000.77, "F"],
        [7619706.66, 668000.77, 7619709.41, 668015.08, "F"],
        [7619709.41, 668015.08, 7619706.08, 668029.26, "F"],
        [7619706.08, 668029.26, 7619697.27, 668040.87, "F"],
        [7619697.27, 668040.87, 7619697.81, 668058.99, "F"],
    ]),
    "front_bearings_json": "[94.23, 52.72]",
    "street_kind_json": json.dumps([None, None, None] + ["street"] * 6),
}
TRACT = {
    "TLID": "1S212AB00801",
    "jurisdiction": "washington_unincorporated",
    "edges_json": json.dumps([
        [7593250.2, 678754.49, 7593258.19, 678754.05, "F"],
        [7593258.19, 678754.05, 7593356.04, 678748.61, "S"],
        [7593356.04, 678748.61, 7593462.89, 678742.68, "F"],
        [7593462.89, 678742.68, 7593459.88, 678652.69, "R"],
        [7593459.88, 678652.69, 7593246.95, 678664.66, "R"],
        [7593246.95, 678664.66, 7593250.2, 678754.49, "F"],
    ]),
    "front_bearings_json": "[176.82, 87.93]",
    "street_kind_json": json.dumps(["street", None, "drive", None, None, "street"]),
}


def _ruling(street: bool, doors: bool | None = None) -> PrivateDriveRuling:
    return PrivateDriveRuling(street=street, doors=doors, quote="x#L1", says="x", note="x")


def _layers(ruling: PrivateDriveRuling | None) -> dict[str, Any]:
    return {WASHCO_LAYER: SimpleNamespace(private_drives=ruling, neighbours={})}


def _lot(row: dict[str, Any], layers: dict[str, Any] | None = None) -> SimpleNamespace:
    edges = lot_edges(row, None, (), layers)
    assert edges is not None
    return SimpleNamespace(edges=edges, front_bearings=edges.front_bearings)


def _near(got: tuple[float, ...], want: float) -> bool:
    return any(abs(b - want) < 0.5 for b in got)


# --- a street direction needs street line behind it -----------------------------


def test_a_two_foot_jog_is_no_street_direction() -> None:
    lot = _lot(JOG, _layers(None))
    assert lot.front_bearings == (88.47, 127.6)
    assert street_directions(lot) == (88.47,)
    got = door_bearings(lot)
    assert _near(got, 88.47) and not _near(got, 127.6)
    # The jog's 2 ft line is no line a wall is credited against, as drawn.
    assert len(_door_lines(lot)) == 1


def test_a_bowed_frontage_keeps_every_direction_it_bends_through() -> None:
    lot = _lot(BOWED, _layers(None))
    # Five touching pieces of 14.6-18.1 ft, no joint turning more than 39
    # degrees: one curved frontage 79 ft long (coordinator 2026-11-28, fg5 Q2).
    assert CURVE_TURN_MAX_DEG == 45.0
    assert len(_curved(_door_streets(lot.edges))) == 5
    # 94 degrees: pieces of 38, 18, 15 and 15 ft within 20 degrees of it.
    # 52.7 degrees: one 17 ft piece, but a piece of the curve.
    assert street_directions(lot) == (94.23, 52.72)
    # As drawn, the 38 ft line is a door line on its own; the five pieces,
    # spreading 75 degrees, are one bent frontage, faced only by a wall it
    # lies in front of (FOLLOWUPS 261 (b), coordinator call 2026-12-12).
    lines = _door_lines(lot)
    got = sorted(round(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5) for x1, y1, x2, y2 in lines)
    assert got == [38]
    runs = _door_runs(lot)
    assert len(runs) == 1 and len(runs[0]) == 6


def test_a_lone_jog_is_no_curve() -> None:
    # The 2 ft jog touches only the 64 ft line: no run of short pieces.
    lot = _lot(JOG, _layers(None))
    assert _curved(_door_streets(lot.edges)) == frozenset()


def test_short_pieces_too_short_together_are_no_curve() -> None:
    # Two touching stubs, 10 and 8.9 ft (18.9 ft in all), are no curved frontage.
    row = {
        "TLID": "T",
        "jurisdiction": "washington_unincorporated",
        "edges_json": json.dumps([
            [0.0, 0.0, 100.0, 0.0, "R"],
            [100.0, 0.0, 100.0, 100.0, "S"],
            [100.0, 100.0, 16.0, 100.0, "F"],
            [16.0, 100.0, 8.0, 106.0, "F"],
            [8.0, 106.0, 0.0, 110.0, "F"],
            [0.0, 110.0, 0.0, 0.0, "S"],
        ]),
        "front_bearings_json": "[90.0]",
        "street_kind_json": json.dumps([None, None, "street", "street", "street", None]),
    }
    lot = _lot(row, _layers(None))
    lines = _door_streets(lot.edges)
    assert sorted(round(e.length_ft, 1) for e in lines if e.length_ft < 20) == [8.9, 10.0]
    assert _curved(lines) == frozenset()
    assert len(_door_lines(lot)) == 1


def test_a_corner_is_no_curve() -> None:
    # Two touching 15 ft pieces 90 degrees apart turn a corner, not a bend.
    row = {
        "TLID": "T",
        "jurisdiction": "washington_unincorporated",
        "edges_json": json.dumps([
            [0.0, 0.0, 15.0, 0.0, "F"],
            [15.0, 0.0, 15.0, 15.0, "F"],
            [15.0, 15.0, 0.0, 0.0, "S"],
        ]),
        "front_bearings_json": "[90.0, 0.0]",
        "street_kind_json": json.dumps(["street", "street", None]),
    }
    lot = _lot(row, _layers(None))
    assert _curved(_door_streets(lot.edges)) == frozenset()


def test_door_line_minimum_is_twenty_feet() -> None:
    assert DOOR_LINE_MIN_FT == 20.0


def test_a_lot_with_no_traced_edges_keeps_its_front_bearings() -> None:
    lot = SimpleNamespace(edges=None, front_bearings=(10.0, 80.0))
    assert street_directions(lot) == (10.0, 80.0)
    assert door_bearings(lot) == (10.0, 80.0)
    assert _door_lines(lot) == ()


# --- a door faces a private drive only where the code counts it ------------------


def test_a_tract_drive_is_no_door_street_in_washington_county() -> None:
    lot = _lot(TRACT, _layers(_ruling(True, doors=False)))
    drive = lot.edges.edges[2]
    assert drive.length_ft > 100 and not drive.door_street
    assert drive.public_road is False
    # North (176.8 degrees): 8 ft of street stub, the drive no door street:
    # no direction. West (87.9 degrees): 90 ft of public street.
    assert street_directions(lot) == (87.93,)
    got = door_bearings(lot)
    assert _near(got, 87.93) and not _near(got, 176.82)
    assert len(_door_lines(lot)) == 1


def test_a_drive_the_code_counts_is_a_door_street() -> None:
    lot = _lot(TRACT, _layers(_ruling(True)))
    assert lot.edges.edges[2].door_street
    assert _near(door_bearings(lot), 176.82) and _near(door_bearings(lot), 87.93)
    assert len(_door_lines(lot)) == 3


@pytest.mark.parametrize("layers", [None, _layers(None), _layers(_ruling(False))])
def test_a_drive_no_code_counts_is_no_door_street(layers: dict[str, Any] | None) -> None:
    lot = _lot(TRACT, layers)
    assert not lot.edges.edges[2].door_street
    assert not _near(door_bearings(lot), 176.82)


def test_a_drive_on_other_land_beside_a_public_street_is_no_door_street() -> None:
    row = {**TRACT, "street_kind_json": json.dumps(["street", None, "drive_off_lot", None, None, "street"])}
    lot = _lot(row, _layers(_ruling(True)))
    assert not lot.edges.edges[2].door_street


#: The tract lot with no public street: every street line a drive.
DRIVE_ONLY = {**TRACT, "street_kind_json": json.dumps(["drive", None, "drive", None, None, "drive"])}


@pytest.mark.parametrize("layers", [None, _layers(None), _layers(_ruling(False)), _layers(_ruling(True, doors=False))])
def test_where_only_a_drive_serves_the_lot_the_drive_is_its_street_for_doors(
    layers: dict[str, Any] | None,
) -> None:
    # Steph 2026-11-28 (rulings 2026-11-28-private-drive-is-the-street-for-doors):
    # "If the only paved surface approaching the home is a private drive,
    # that is the street", whatever the code says of private drives.
    lot = _lot(DRIVE_ONLY, layers)
    assert all(e.door_street for e in lot.edges.edges if e.cls.value in ("front", "street_side"))
    assert _near(door_bearings(lot), 176.82) and _near(door_bearings(lot), 87.93)


def test_a_public_street_on_the_lot_keeps_the_doors_on_it() -> None:
    # 1S212AB00801: public street on the west and a stub on the north, so the
    # Washington County drive is still no door street (fix 4 stands).
    lot = _lot(TRACT, _layers(_ruling(True, doors=False)))
    assert not lot.edges.edges[2].door_street


def test_a_doubtful_drive_is_the_doors_street_where_no_public_street_serves_the_lot() -> None:
    row = {**TRACT, "street_kind_json": json.dumps(["drive_off_lot", None, "drive_on_lot", None, None, "drive_off_lot"])}
    lot = _lot(row, None)
    assert all(e.door_street for e in lot.edges.edges if e.cls.value in ("front", "street_side"))


def test_a_doubtful_drive_beside_a_public_street_is_no_door_street() -> None:
    row = {**TRACT, "street_kind_json": json.dumps(["street", None, "drive_off_lot", None, None, "street"])}
    lot = _lot(row, None)
    assert not lot.edges.edges[2].door_street


def test_a_frontage_short_all_along_is_still_the_street() -> None:
    # A flag lot's 12 ft pole end is its only street line: no jog off another.
    row = {
        "TLID": "T",
        "jurisdiction": "washington_unincorporated",
        "edges_json": json.dumps([
            [0.0, 0.0, 0.0, 12.0, "F"],
            [0.0, 12.0, 100.0, 12.0, "S"],
            [100.0, 12.0, 100.0, 0.0, "R"],
            [100.0, 0.0, 0.0, 0.0, "S"],
        ]),
        "front_bearings_json": "[90.0]",
        "street_kind_json": json.dumps(["street", None, None, None]),
    }
    lot = _lot(row, _layers(None))
    assert street_directions(lot) == (90.0,)
    assert len(_door_lines(lot)) == 1


def test_the_ruling_is_registered() -> None:
    raw = yaml.safe_load((ROOT / "flats/config/rulings.yaml").read_text(encoding="utf-8"))
    got = [r for r in raw if r.get("id") == "2026-11-28-private-drive-is-the-street-for-doors"]
    assert len(got) == 1 and got[0]["kind"] == "ruling"
    assert "only paved surface approaching the home" in got[0]["ruling"]
    assert "flats/ingest/quadfit.py" in got[0]["encoded_in"]


def test_a_line_with_no_kind_on_record_stays_a_door_street() -> None:
    row = {**TRACT, "street_kind_json": None}
    lot = _lot(row, None)
    assert all(e.door_street for e in lot.edges.edges)


# --- the rulings ----------------------------------------------------------------


def test_washington_countys_ruling_counts_private_streets_but_not_for_doors() -> None:
    raw = yaml.safe_load(WASHCO.read_text(encoding="utf-8"))["private_drives"]
    problems: list[str] = []
    got = _parse_private_drives(raw, where="washington", problems=problems)
    assert not problems
    assert got is not None and got.street and got.doors is False and not got.faces_doors


def test_doors_follow_street_unless_set() -> None:
    assert _ruling(True).faces_doors
    assert not _ruling(False).faces_doors
    assert not _ruling(True, doors=False).faces_doors


def test_doors_true_needs_street_true() -> None:
    problems: list[str] = []
    raw = {"street": False, "doors": True, "quote": "x#L1", "says": "x", "note": "x" * 400}
    assert _parse_private_drives(raw, where="x", problems=problems) is None
    assert problems and "doors" in problems[0]


# --- a bent frontage is faced as one street, by the wall it lies in front of ------
#
# FOLLOWUPS 261 (b), false-GREEN round 6 (run 144): a cul-de-sac bulb or a
# curving street, drawn by s4 as chords of 13 to 28 ft, fans 26 to 48 degrees,
# and every chord was a street direction of its own. With the code's
# 45-degree allowance a building turned 60 to 90 degrees off the bulb passed
# "be at an angle of up to 45 degrees from the street" against one chord past
# its end (WashCo CDC 430-84.3 B(1)(b)(ii), cdc.430-84.middle-housing.txt#L163;
# Beaverton 60.05.60.2.S1.b.2, bdc.60.05.design-review-standards.txt#L2459;
# ZDO 845.02(B)(2)(b), zdo.845.txt#L33). No code defines the street of a
# curve: the street a door faces is the stretch of the bend straight out in
# front of the door wall, at least 20 ft of it, its chord within the angle
# (coordinator call 2026-12-12; Steph may overrule).

#: s4's rows (quadfit_rel18full s4_lots.parquet) and the run-144 drawn
#: buildings, which the screen passed GREEN.
BULB_WASHCO = {
    "TLID": "1N128DC00400",
    "jurisdiction": "washington_unincorporated",
    "edges_json": json.dumps([
        [7609195.11, 689534.48, 7609182.69, 689357.79, "S"],
        [7609182.69, 689357.79, 7608954.51, 689365.06, "R"],
        [7608954.51, 689365.06, 7608958.63, 689535.0, "S"],
        [7608958.63, 689535.0, 7609124.85, 689529.65, "R"],
        [7609124.85, 689529.65, 7609150.89, 689552.27, "S"],
        [7609150.89, 689552.27, 7609168.29, 689539.39, "F"],
        [7609168.29, 689539.39, 7609195.11, 689534.48, "F"],
    ]),
    "front_bearings_json": "[169.63, 143.48]",
    "street_kind_json": json.dumps([None, None, None, None, None, "drive", "drive"]),
}
BULB_WASHCO_DRAWN = [
    [7609164.9, 689520.6], [7609140.3, 689516.7], [7609152.8, 689437.7],
    [7609177.5, 689441.6], [7609164.9, 689520.6],
]
BULB_WASHCO_FACING = [
    [7609111.7, 689524.9], [7609185.9, 689495.1], [7609176.6, 689471.9],
    [7609102.4, 689501.7], [7609111.7, 689524.9],
]
BULB_BEAVERTON = {
    "TLID": "1S128CB02600",
    "jurisdiction": "beaverton",
    "edges_json": json.dumps([
        [7606186.42, 659655.05, 7606106.08, 659650.62, "S"],
        [7606106.08, 659650.62, 7606103.62, 659664.23, "F"],
        [7606103.62, 659664.23, 7606097.9, 659676.82, "F"],
        [7606097.9, 659676.82, 7606082.15, 659693.51, "F"],
        [7606082.15, 659693.51, 7606150.06, 659791.13, "S"],
        [7606150.06, 659791.13, 7606190.03, 659789.52, "S"],
        [7606190.03, 659789.52, 7606186.42, 659655.05, "R"],
    ]),
    "front_bearings_json": "[126.23, 100.24]",
    "street_kind_json": json.dumps([None, "street", "street", "street", None, None, None]),
}
BULB_BEAVERTON_DRAWN = [
    [7606171.1, 659760.5], [7606150.3, 659774.5], [7606105.6, 659708.1],
    [7606126.3, 659694.2], [7606171.1, 659760.5],
]
BULB_BEAVERTON_FACING = [
    [7606152.0, 659658.6], [7606113.0, 659728.4], [7606134.9, 659740.6],
    [7606173.9, 659670.8], [7606152.0, 659658.6],
]
CURVE_CLACKAMAS = {
    "TLID": "22E07AC02700",
    "jurisdiction": "clackamas_unincorporated",
    "edges_json": json.dumps([
        [7660901.1, 643344.88, 7660897.49, 643324.02, "F"],
        [7660897.49, 643324.02, 7660900.86, 643296.05, "F"],
        [7660900.86, 643296.05, 7660909.33, 643276.64, "F"],
        [7660909.33, 643276.64, 7660922.33, 643259.93, "F"],
        [7660922.33, 643259.93, 7660763.74, 643246.06, "S"],
        [7660763.74, 643246.06, 7660705.06, 643304.79, "R"],
        [7660705.06, 643304.79, 7660760.05, 643359.49, "S"],
        [7660760.05, 643359.49, 7660901.1, 643344.88, "S"],
    ]),
    "front_bearings_json": "[89.71, 120.72]",
    "street_kind_json": json.dumps(["street"] * 4 + [None] * 4),
}
CURVE_CLACKAMAS_DRAWN = [
    [7660884.2, 643298.4], [7660805.9, 643315.1], [7660800.7, 643290.6],
    [7660879.0, 643274.0], [7660884.2, 643298.4],
]
CURVE_CLACKAMAS_FACING = [
    [7660862.2, 643343.6], [7660881.6, 643266.0], [7660857.4, 643260.0],
    [7660838.0, 643337.6], [7660862.2, 643343.6],
]
BENT = [
    pytest.param(BULB_WASHCO, BULB_WASHCO_DRAWN, BULB_WASHCO_FACING, 2, id="1N128DC00400"),
    pytest.param(BULB_BEAVERTON, BULB_BEAVERTON_DRAWN, BULB_BEAVERTON_FACING, 3, id="1S128CB02600"),
    pytest.param(CURVE_CLACKAMAS, CURVE_CLACKAMAS_DRAWN, CURVE_CLACKAMAS_FACING, 4, id="22E07AC02700"),
]


def _faces(lot: SimpleNamespace, ring: list[list[float]], limit: float) -> bool:
    return _doors_face_a_street(ring, 80.0, _door_lines(lot), limit, _door_runs(lot))


def _pieces_one_by_one(lot: SimpleNamespace) -> tuple[tuple[float, float, float, float], ...]:
    """The door lines as run 144 read them: every piece of the bend on its own."""
    lines = _door_streets(lot.edges)
    return tuple((e.x1, e.y1, e.x2, e.y2) for e in lines)


@pytest.mark.parametrize(("row", "drawn", "facing", "pieces"), BENT)
def test_a_bent_frontage_is_one_run(row, drawn, facing, pieces) -> None:
    lot = _lot(row, _layers(None))
    runs = _bent_runs(_door_streets(lot.edges))
    assert len(runs) == 1 and len(runs[0]) == pieces
    assert _door_lines(lot) == ()
    assert len(_door_runs(lot)[0]) == pieces + 1
    assert CURVE_PIECE_MAX_FT == 40.0


@pytest.mark.parametrize(("row", "drawn", "facing", "pieces"), BENT)
def test_a_turned_plan_does_not_face_a_bend_on_one_piece(row, drawn, facing, pieces) -> None:
    lot = _lot(row, _layers(None))
    # Run 144 passed it: the door wall within 45 degrees of one piece, in
    # reach. Read piece by piece it is no longer passed either: under 20 ft
    # of them lie straight out in front of the wall (FOLLOWUPS 367).
    assert not _doors_face_a_street(drawn, 80.0, _pieces_one_by_one(lot), 45.0)
    # The stretch of the bend in front of either long wall is a sliver or
    # nothing, or its chord stands more than 45 degrees off: turned.
    assert not _faces(lot, drawn, 45.0)


@pytest.mark.parametrize(("row", "drawn", "facing", "pieces"), BENT)
def test_a_plan_facing_the_bend_faces_the_street(row, drawn, facing, pieces) -> None:
    lot = _lot(row, _layers(None))
    assert _faces(lot, facing, 45.0)


def test_a_bend_off_the_building_end_is_not_in_front_of_the_doors() -> None:
    # 1N128DC00400: the bulb lies past the building's north end; the east
    # door wall looks at the neighbour's side line 11.4 ft away.
    lot = _lot(BULB_WASHCO, _layers(None))
    run = _door_runs(lot)[0]
    east = ((7609177.5, 689441.6), (7609164.9, 689520.6))
    assert not _run_faced(east, (7609159.0, 689479.0), run, 90.0, 1e9)


def test_the_run_is_in_order_along_the_street() -> None:
    lot = _lot(CURVE_CLACKAMAS, _layers(None))
    lines = _door_streets(lot.edges)
    pts = _run_points(lines, _bent_runs(lines)[0])
    assert len(pts) == 5
    assert all(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 > 20.0 for a, b in zip(pts, pts[1:]))


def test_a_straight_frontage_in_two_pieces_is_no_bend() -> None:
    # Two touching 15 ft pieces 10 degrees apart: one street direction, read
    # as before, line by line.
    row = {
        "TLID": "T",
        "jurisdiction": "washington_unincorporated",
        "edges_json": json.dumps([
            [0.0, 0.0, 100.0, 0.0, "R"],
            [100.0, 0.0, 100.0, 100.0, "S"],
            [100.0, 100.0, 85.23, 102.6, "F"],
            [85.23, 102.6, 70.23, 102.6, "F"],
            [70.23, 102.6, 0.0, 102.6, "F"],
            [0.0, 102.6, 0.0, 0.0, "S"],
        ]),
        "front_bearings_json": "[0.0]",
        "street_kind_json": json.dumps([None, None, "street", "street", "street", None]),
    }
    lot = _lot(row, _layers(None))
    assert _bent_runs(_door_streets(lot.edges)) == ()
    assert _door_runs(lot) == ()
    assert len(_door_lines(lot)) == 3


def test_a_rounded_corner_between_two_streets_reads_as_before() -> None:
    # Two straight streets meeting square, the corner rounded in three 10 ft
    # chords turning 30 degrees each: a corner, not a bent frontage. Each
    # street and each chord is read line by line, as before.
    row = {
        "TLID": "T",
        "jurisdiction": "washington_unincorporated",
        "edges_json": json.dumps([
            [0.0, 0.0, 0.0, 100.0, "F"],
            [0.0, 100.0, 2.68, 110.0, "F"],
            [2.68, 110.0, 10.0, 117.32, "F"],
            [10.0, 117.32, 20.0, 120.0, "F"],
            [20.0, 120.0, 120.0, 120.0, "F"],
            [120.0, 120.0, 120.0, 0.0, "S"],
            [120.0, 0.0, 0.0, 0.0, "R"],
        ]),
        "front_bearings_json": "[0.0, 90.0]",
        "street_kind_json": json.dumps(["street"] * 5 + [None, None]),
    }
    lot = _lot(row, _layers(None))
    lines = _door_streets(lot.edges)
    assert _curved(lines)
    assert _bent_runs(lines) == () and _door_runs(lot) == ()
    assert len(_door_lines(lot)) == 5


@pytest.mark.parametrize("row", [JOG, TRACT])
def test_a_straight_frontage_reads_as_before(row) -> None:
    # Lots with no bent frontage: no run, the door lines as run 144 read them.
    lot = _lot(row, _layers(_ruling(True)))
    lines = _door_streets(lot.edges)
    assert _bent_runs(lines) == () and _door_runs(lot) == ()
    before = tuple(
        (e.x1, e.y1, e.x2, e.y2) for e in lines if _direction_ft(e.bearing_deg, lines) >= DOOR_LINE_MIN_FT
    ) or tuple((e.x1, e.y1, e.x2, e.y2) for e in lines)
    assert _door_lines(lot) == before


def test_a_straight_street_guard() -> None:
    # A plain straight street: the facing building faces it, the turned one
    # does not, exactly as before.
    row = {
        "TLID": "T",
        "jurisdiction": "washington_unincorporated",
        "edges_json": json.dumps([
            [0.0, 0.0, 120.0, 0.0, "F"],
            [120.0, 0.0, 120.0, 150.0, "S"],
            [120.0, 150.0, 0.0, 150.0, "R"],
            [0.0, 150.0, 0.0, 0.0, "S"],
        ]),
        "front_bearings_json": "[0.0]",
        "street_kind_json": json.dumps(["street", None, None, None]),
    }
    lot = _lot(row, _layers(None))
    facing = [[20.0, 20.0], [100.0, 20.0], [100.0, 45.0], [20.0, 45.0], [20.0, 20.0]]
    turned = [[40.0, 20.0], [65.0, 20.0], [65.0, 100.0], [40.0, 100.0], [40.0, 20.0]]
    leaning = [[30.0, 30.0], [86.6, 86.6], [68.9, 104.3], [12.3, 47.7], [30.0, 30.0]]
    assert _door_runs(lot) == ()
    assert _faces(lot, facing, 0.0) and _faces(lot, facing, 45.0)
    assert not _faces(lot, turned, 45.0)
    assert _faces(lot, leaning, 45.0) and not _faces(lot, leaning, 0.0)


# --- the drawn-door hold reads the bend the same way ---------------------------


def _screened(row: dict[str, Any], ring: list[list[float]], entrance: str | None, angle: float | None):
    from flats.designs.model import load_catalog

    lot = _lot(row, _layers(None))
    lot = SimpleNamespace(**vars(lot))
    lot.facts = SimpleNamespace(entrance_side_fit=None, end_door=False)
    values: dict[str, Any] = {}
    if entrance is not None:
        values["entrance_faces_street"] = entrance
    if angle is not None:
        values["entrance_angle_max_deg"] = angle
    design = load_catalog().latest("pod80x25")
    return SimpleNamespace(
        design=design, rules=values, lot=lot, front_deg=None,
        drawing={"fits": True, "building": ring},
    )


@pytest.mark.parametrize(("row", "drawn", "facing", "pieces"), BENT)
@pytest.mark.parametrize(("entrance", "angle"), [("required", 45.0), (None, None)])
def test_the_drawn_door_hold_reads_the_bend(row, drawn, facing, pieces, entrance, angle) -> None:
    # Required (the code's 45 degrees) and unsettled (held past 45 degrees)
    # alike: the turned plan is held, the plan facing the bend is not.
    assert drawn_door_turned(_screened(row, drawn, entrance, angle))
    assert not drawn_door_turned(_screened(row, facing, entrance, angle))
