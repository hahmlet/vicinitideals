"""A GREEN whose plan needs ground the county does not record is held; a stale
county figure alone holds nothing (FOLLOWUPS 542)."""

from __future__ import annotations

import csv
import dataclasses
import json
from pathlib import Path

import pandas as pd
import pytest
from shapely.geometry import Polygon, box

from flats.ingest import recorded_area as ra
from flats.ingest.lot_map import HOLD_COLUMNS
from flats.provenance.store import ProvenanceStore

LOT = "1N1E01AA  -00100"


def _ring(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def _row(lot: Polygon, building: list, court: list, **more: object) -> dict:
    """A GREEN row: 5 ft setbacks, a 12 ft drive in over the south line."""
    x0, y0, x1, y1 = lot.bounds
    drawing = {
        "building": building, "court": court, "drive": _ring(60, 0, 72, 30),
        "envelope": [_ring(x0 + 5, y0 + 5, x1 - 5, y1 - 5)],
    }
    return {
        **dict.fromkeys(HOLD_COLUMNS, ""), "TLID": LOT, "colour": "green", "triage": "green", "if_signed": "green",
        "flags": "[]", "drawing": json.dumps(drawing), "margins": "{}", "lot_sqft": lot.area,
        "lot_width_ft": x1 - x0, "lot_depth_ft": y1 - y0, **more,
    }


def _held(row: dict, lot: Polygon, recorded: float, reading: ra.Reading | None = None) -> dict[str, str]:
    readings = {LOT: reading} if reading else {}
    return ra.plan(pd.DataFrame([row]), {LOT: recorded}, readings, lambda ts: {LOT: lot})


# 1N2E19CB  -12300: 75 by 140 ft by its deed, drawn 100 wide, the building against the west line.
WIDE = box(0, 0, 100, 140)
AT_WEST = _row(WIDE, _ring(5, 40, 30, 120), _ring(35, 40, 75, 120))
WEST = ra.Reading("map_error", "the deed says 75 ft", (("W", 25.0),))


def test_a_plan_on_ground_the_deed_does_not_give_is_held() -> None:
    held = _held(AT_WEST, WIDE, 10500, WEST)
    assert "25 ft sooner on its west side, the building" in held[LOT] and "the deed says 75 ft" in held[LOT]
    frame, lots = ra.held(pd.DataFrame([AT_WEST]), held)
    assert lots == [LOT] and frame.at[0, "colour"] == "yellow" and frame.at[0, "reasons"] == ra.UNPROVEN_GROUND
    assert json.loads(frame.at[0, "flags"])[0]["code"] == ra.FLAG


def test_the_same_plan_clear_of_the_doubt_stays_green() -> None:
    clear = _row(WIDE, _ring(35, 40, 60, 120), _ring(60, 40, 90, 120))
    assert _held(clear, WIDE, 10500, WEST) == {}


def test_a_sound_outline_beats_an_old_county_figure() -> None:
    assert _held(AT_WEST, WIDE, 5250, ra.Reading("record_short", "printed 100 by 140 ft")) == {}


def test_parking_that_lies_on_the_lost_ground_is_held() -> None:
    # 1N1E13CB  -03800: the parking stood on the line, so no room was asked of it and the lot passed.
    row = _row(WIDE, _ring(60, 40, 85, 120), _ring(0, 40, 40, 120))
    assert "the parking" in _held(row, WIDE, 12000, ra.Reading("not_settled", "x", (("W", 10.0),)))[LOT]


def test_the_drive_may_cross_the_road_side_and_may_not_lie_along_it() -> None:
    south = ra.Reading("not_settled", "x", (("S", 20.0),))
    row = _row(WIDE, _ring(5, 60, 30, 130), _ring(35, 60, 75, 130))
    assert _held(row, WIDE, 12000, south) == {}
    along = json.loads(row["drawing"]) | {"drive": _ring(5, 0, 90, 12)}
    assert "the drive" in _held({**row, "drawing": json.dumps(along)}, WIDE, 12000, south)[LOT]


def test_an_unread_lot_is_held_only_where_no_room_is_left() -> None:
    assert "nobody has read" in _held(AT_WEST, WIDE, 9000)[LOT]
    # The same plan on a lot with ground to spare on every side.
    roomy = box(0, 0, 200, 250)
    assert _held(_row(roomy, _ring(5, 40, 30, 120), _ring(35, 40, 75, 120)), roomy, 44000) == {}


@pytest.mark.parametrize(
    ("margins", "standard"),
    [
        ({"min_lot_area_sqft": [50000, 46000, 4000]}, "min lot area"),
        ({"coverage_pct": [39, 40, 1]}, "coverage"),
        ({"landscaped_pct": [22, 20, 2]}, "landscaped"),
        ({"min_lot_width_ft": [200, 190, 10]}, "min lot width"),
        ({"min_lot_area_sqft": [50000, 40000, 10000], "coverage_pct": [20, 40, 20]}, None),
    ],
)
def test_the_lot_s_own_sizes_are_asked_of_the_recorded_area(margins: dict, standard: str | None) -> None:
    roomy = box(0, 0, 200, 250)
    row = _row(roomy, _ring(5, 40, 30, 120), _ring(35, 40, 75, 120), margins=json.dumps(margins))
    held = _held(row, roomy, 44000)
    assert (standard in held[LOT]) if standard else held == {}


def test_only_greens_drawn_over_their_record_are_asked() -> None:
    def never(_tlids: list[str]) -> dict:
        raise AssertionError("no outline was needed")

    frame = pd.DataFrame([AT_WEST, {**AT_WEST, "colour": "yellow"}])
    assert ra.plan(frame.iloc[[1]], {LOT: 9000}, {}, never) == {}
    assert ra.plan(frame, {}, {LOT: WEST}, never) == {}  # no recorded area
    assert ra.plan(frame, {LOT: 13000}, {LOT: WEST}, never) == {}  # under the line: redrawn since it was read


def _printed(row: dict, lot: Polygon, area: float, reading: ra.Reading | None = None, recorded: dict | None = None) -> dict:
    readings = {LOT: reading} if reading else {}
    return ra.plan(pd.DataFrame([row]), recorded or {}, readings, lambda ts: {LOT: lot}, {LOT: area})


def test_a_lot_with_no_record_is_asked_of_the_sides_its_tax_map_prints() -> None:
    """22E18DC02200 and seven more, all under the tenth a recorded area is given:
    a printed side is not rounded, so a few feet are asked about."""
    east = ra.Reading("not_settled", "printed 94 ft wide", (("E", 6.0), ("W", 6.0)))
    held = _printed(AT_WEST, WIDE, 94 * 140, east)[LOT]
    assert "the sides printed on the county tax map make 13,160" in held and "records" not in held
    assert "6 ft sooner on its west side, the building" in held
    # Nobody named a side: building and parking may move, and there is room for them.
    assert _printed(AT_WEST, WIDE, 94 * 140) == {}
    # Within what the drawing itself is kept to, and no area printed at all.
    assert _printed(AT_WEST, WIDE, 99.6 * 140, east) == {}
    assert _printed(AT_WEST, WIDE, 94 * 140, east, {LOT: 13900.0}) == {}  # a county record is asked first


def test_a_side_printed_short_is_taken_off_either_end_and_the_plan_may_move() -> None:
    """FOLLOWUPS 623: 1N1E09BC  -11600 is printed 67.5 ft wide and drawn 69.7. The plan
    may shift for the end lost, and is held only where it fits at neither."""
    short = lambda ft: ra.Reading("not_settled", "printed short", (("E", ft), ("W", ft)), may_move=True)  # noqa: E731
    # 20 ft of the 90 between the setbacks are open: as drawn it stands on the west one.
    assert _printed(AT_WEST, WIDE, 94 * 140, short(6.0)) == {}
    held = _printed(AT_WEST, WIDE, 78 * 140, short(22.0))[LOT]
    assert "22 ft sooner on its east side, the building and parking may not fit" in held and "printed short" in held
    # Nothing printed on the side in doubt: the words name the record.
    bare = ra.Reading("no_print", "no width printed", (("E", 22.0),), may_move=True)
    held = _printed(AT_WEST, WIDE, 78 * 140, bare)[LOT]
    assert "the county records 10,920" in held and "printed on the county tax map" not in held


def test_a_lot_with_no_plan_or_no_outline_to_lay_is_held() -> None:
    assert "not drawn" in _held({**AT_WEST, "drawing": "{}"}, WIDE, 9000)[LOT]
    assert LOT in ra.plan(pd.DataFrame([AT_WEST]), {LOT: 9000}, {}, lambda ts: {})


@pytest.mark.parametrize(
    "said",
    ["{cause: rounded}", "{saw: x}", "{cause: guess, saw: x}", "{cause: map_error, saw: x}",
     "{cause: no_print, saw: x}", "{cause: rounded, saw: x, may_move: true}",
     "{cause: map_error, saw: x, lost: {N: 3}, may_move: maybe}", "{cause: rounded, saw: x, lost: {UP: 3}}", "{cause: rounded, saw: x, lost: {N: 0}}"],
)
def test_a_reading_that_says_nothing_is_refused(tmp_path: Path, said: str) -> None:
    path = tmp_path / "recorded_area.yaml"
    path.write_text(f'lots:\n  "{LOT}": {said}\n', encoding="utf-8")
    with pytest.raises(ValueError, match=LOT):
        ra.load(path)


def test_the_committed_lists_agree() -> None:
    readings, recorded, printed = ra.load(), ra.records(), ra.printed_areas()
    assert not set(readings) - set(recorded) - set(printed), "a lot was read that is not drawn over its record"
    assert not set(recorded) & set(printed), "the county records this lot: it is asked of its record"
    # The two lots FOLLOWUPS 540 held by name are the check's too.
    for tlid in ("1N2E19CB  -12300", "1N2E27AC  -03800"):
        assert readings[tlid].lost
    # Read off the tax map with a side in doubt: the printed area must be low enough for it to be asked.
    with ra.PRINTED.open(encoding="utf-8", newline="") as f:
        rows = {r["tlid"]: r for r in csv.DictReader(f)}
    doubted = set(readings) & set(printed)
    assert len(doubted) == 167 and all(readings[t].lost for t in doubted)
    # FOLLOWUPS 623: the plan may move only where the loss is a measured few feet off a known line.
    assert {t for t, r in readings.items() if r.may_move} <= doubted
    assert sum(readings[t].may_move for t in doubted) == 155
    for t in doubted:
        assert (rows[t]["how"] == "county record") == (readings[t].cause == "no_print")
    assert all(int(rows[t]["drawn_sqft"]) > ra.PRINTED_OVER * int(rows[t]["printed_sqft"]) for t in doubted)
    assert {r["how"] for r in rows.values()} == {"every side", "every side but one", "the side in doubt", "by eye", "county record"}


def test_parking_on_an_alley_moves_by_itself_and_keeps_its_distance() -> None:
    """11E26AB02400: the parking stands on the alley line at one end of a deep lot and the
    building at the other; together neither can move, each by itself can (647)."""

    def row(lot: Polygon, building: list, court: list, **drawing: object) -> dict:
        got = _row(lot, building, court)
        return {**got, "drawing": json.dumps({**json.loads(got["drawing"]), "drive": None, **drawing})}

    lot = box(0, 0, 60, 160)
    building, court = _ring(12, 5, 37, 85), _ring(12, 137, 48, 160)
    assert "may not fit" in _held(row(lot, building, court), lot, 8700)[LOT]
    assert _held(row(lot, building, court, row_at_alley_ft=30.0), lot, 8700) == {}
    lane = {"row_at_alley_ft": 30.0, "lane": _ring(40, 0, 52, 137)}
    assert "may not fit" in _held(row(lot, building, court, **lane), lot, 8700)[LOT]
    # 15 ft must stay between them.
    assert "may not fit" in _held(row(lot, building, _ring(12, 104, 48, 160), row_at_alley_ft=30.0), lot, 8700)[LOT]


def test_parking_stands_on_the_line_only_where_the_code_was_read_to_let_it() -> None:
    lot = box(0, 0, 100, 76)
    row = _row(lot, _ring(10, 5, 90, 30), _ring(10, 30, 38, 71))
    short = ra.Reading("not_settled", "printed 75", (("N", 1.4), ("S", 1.4)), may_move=True)
    assert "may not fit" in _held(row, lot, 6500, short)[LOT]
    said = ra.load()["1N1E24BA  -12800"].parking_at_line
    text = ProvenanceStore().quote(said)
    assert "first 10 feet from a front lot line" in text and "side lot line" not in text
    assert _held(row, lot, 6500, dataclasses.replace(short, parking_at_line=said)) == {}


def test_parking_on_an_alley_keeps_its_distance_from_the_two_lines_it_moves_between() -> None:
    """1N2E35BD  -00900: the parking stands on the alley line, and that said nothing of the
    side lines: it was let slide to the neighbour's (623)."""
    lot, building = box(0, 0, 60, 140), _ring(12, 60, 42, 130)
    short = ra.Reading("not_settled", "56 ft or 60", (("E", 4.0),), may_move=True)
    for court, fits in ((_ring(5, 0, 55, 20), False), (_ring(9, 0, 55, 20), True), (_ring(0, 0, 55, 20), False)):
        got = _held(_row(lot, building, court), lot, 7600, short)
        assert (got == {}) is fits, court
