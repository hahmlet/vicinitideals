"""A park's or a school's own road is no lot's assumed way in (FOLLOWUPS 619)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import shapely
from shapely.geometry import LineString, box

from flats.geom.owner_record import Record, load_rules
from flats.ingest import public_road as pr
from flats.ingest.lot_map import HOLD_COLUMNS
from flats.ingest.window_check import AGAIN, LOTS

#: 16134 SE Powell Blvd, the rear lot; the park's entrance road and the land under it.
LOT, PARK = "1S2E12DA  -01300", "1S2E12DA  -01100"
#: A lot 100 ft square: a private road up its east side, a street along its north side.
EAST, NORTH = [100.0, 0.0, 100.0, 100.0, "F"], [0.0, 100.0, 100.0, 100.0, "F"]
SOUTH, WEST = [0.0, 0.0, 100.0, 0.0, "S"], [0.0, 0.0, 0.0, 100.0, "R"]
ROAD = LineString([(120, -300), (120, 400)])
EAST_DRIVE = [[90, 40], [100, 40], [100, 60], [90, 60], [90, 40]]
NORTH_DRIVE = [[40, 90], [60, 90], [60, 100], [40, 100], [40, 90]]


def _on(kind: str | None = "public", *, plot: Any = None, owner: str = PARK) -> pr.Roads:
    plots = [] if kind is None else [(plot or box(102, -300, 140, 400), owner, kind)]
    return pr.roads([(ROAD, "162ND AVE")], plots)


def _row(*lines: tuple[list[Any], str | None]) -> dict[str, Any]:
    rest = [(SOUTH, None), (WEST, None)]
    return {"edges_json": json.dumps([e for e, _k in (*lines, *rest)]),
            "street_kind_json": json.dumps([k for _e, k in (*lines, *rest)])}


ONLY = _row((EAST, "drive"))
BOTH = _row((EAST, "drive"), (NORTH, "street"))


def _drawn(drive: Any = None, **more: Any) -> str:
    return json.dumps({"building": [[0, 0], [80, 0], [80, 25], [0, 25], [0, 0]], "drive": drive, **more})


def _frame(*rows: dict[str, Any]) -> pd.DataFrame:
    base = {**dict.fromkeys(HOLD_COLUMNS, ""), "flags": "[]", "drawing": None}
    return pd.DataFrame([{**base, "TLID": LOT, "colour": "green", "triage": "green", "if_signed": "green", **r} for r in rows])


def test_a_lot_whose_only_road_is_the_parks_is_not_assumed_a_right_to_it() -> None:
    """1S2E12DA  -01300 was GREEN on the gated entrance road into Powell Butte park."""
    said = pr.why(ONLY, LOT, _drawn(EAST_DRIVE), _on())
    assert said and "only street" in said and "162ND AVE" in said and "public body" in said


def test_a_lot_beside_a_schools_drive_that_drives_out_to_its_own_street_passes() -> None:
    """13032 SE Ramona St and 18855 SW Madeline St front their own public street."""
    assert pr.why(BOTH, LOT, _drawn(NORTH_DRIVE), _on("public_school")) is None
    assert pr.why(BOTH, LOT, None, _on("public_school")) is None
    said = pr.why(BOTH, LOT, _drawn(EAST_DRIVE), _on("public_school"))
    assert said and "driveway as drawn" in said and "school district" in said


def test_the_lane_and_the_court_speak_where_no_drive_is_drawn() -> None:
    assert pr.why(BOTH, LOT, _drawn(None, lane=EAST_DRIVE), _on())
    assert pr.why(BOTH, LOT, _drawn(None, lane=NORTH_DRIVE, court=EAST_DRIVE), _on()) is None
    assert pr.why(BOTH, LOT, _drawn(None, court=EAST_DRIVE), _on())


def test_a_lane_drawn_short_of_the_street_is_followed_on_to_it() -> None:
    """13032 SE Ramona St: the lane stops at the front yard, 10 ft off the street, and the
    court is as near the school's drive. Read by touch alone, neither line was met and a lot
    whose lane runs out to the school's drive passed."""
    court = [[50, 50], [90, 50], [90, 80], [50, 80], [50, 50]]
    north = _drawn(None, court=court, lane=[[60, 80], [80, 80], [80, 90], [60, 90], [60, 80]])
    east = _drawn(None, court=[[40, 40], [80, 40], [80, 85], [40, 85], [40, 40]], lane=[[80, 45], [88, 45], [88, 65], [80, 65], [80, 45]])
    assert pr.why(BOTH, LOT, north, _on("public_school")) is None
    assert "driveway as drawn" in (pr.why(BOTH, LOT, east, _on("public_school")) or "")
    # A court alone: the nearer line.
    assert pr.why(BOTH, LOT, _drawn(None, court=[[40, 40], [92, 40], [92, 70], [40, 70], [40, 40]]), _on())


def test_a_road_that_serves_private_lots_keeps_its_assumed_right() -> None:
    """Steph 2026-12-05, "Assume the right exists": the eight GREENs on association roads stay."""
    assert not {"association", "private"} & set(pr.OWNERS)
    assert pr.why(ONLY, LOT, _drawn(EAST_DRIVE), _on(None)) is None


def test_a_public_street_is_never_asked_whoever_holds_the_ground() -> None:
    assert pr.why(_row((EAST, "street")), LOT, _drawn(EAST_DRIVE), _on()) is None


def test_the_nearest_road_is_the_one_asked_and_the_lots_own_ground_is_not() -> None:
    far = [(ROAD, "PARK RD"), (LineString([(108, -300), (108, 400)]), "MAPLE LN")]
    park = [(box(115, -300, 140, 400), PARK, "public")]
    assert pr.why(ONLY, LOT, None, pr.roads(far, park)) is None
    assert pr.why(ONLY, LOT, None, _on(owner=LOT)) is None
    # The road only meets the park's land: five feet of it.
    assert pr.why(ONLY, LOT, None, _on(plot=box(102, 145, 140, 400))) is None


def test_a_red_row_is_left_alone_and_either_reading_of_the_lines_can_hold() -> None:
    frame = _frame({"colour": "green"}, {"TLID": "1S2E12DA  -01400", "colour": "red"}, {"TLID": "1S2E12DA  -01500"})
    table = {LOT: ONLY, "1S2E12DA  -01400": ONLY, "1S2E12DA  -01500": {**_row((NORTH, "street")), AGAIN: ONLY}}
    assert sorted(pr.plan(frame, table, _on())) == [LOT, "1S2E12DA  -01500"]


def _tables(where: Path) -> Path:
    pd.DataFrame([{"TLID": f"{LOT}   ", **ONLY}]).to_parquet(where / LOTS)
    streets = [("162ND", "AVE", 1700, ROAD), ("POWELL", "BLVD", 1200, LineString([(-300, 300), (300, 300)]))]
    pd.DataFrame([{"name": n, "ftype": f, "type": t, "wkb": shapely.to_wkb(g)} for n, f, t, g in streets]).to_parquet(where / pr.STREETS)
    lots = [(LOT, box(0, 0, 100, 100)), (PARK, box(102, -300, 140, 400))]
    pd.DataFrame([{"TLID": t, "SITEADDR": None, "wkb": shapely.to_wkb(g)} for t, g in lots]).to_parquet(where / pr.FABRIC)
    return where


def test_run_reads_the_scans_own_tables_and_holds_the_lot(tmp_path: Path) -> None:
    """End to end, on the committed owner list: the city's parcel is on it."""
    assert load_rules().records[("multnomah", PARK)].kind == "public"
    got, lots, _others, read = pr.run(_frame({"drawing": _drawn(EAST_DRIVE)}), _tables(tmp_path))
    assert read and lots == [LOT] and list(got["colour"]) == ["yellow"] and pr.REASON in got.loc[0, "reasons"]
    [flag] = json.loads(got.loc[0, "flags"])
    assert flag["code"] == pr.FLAG and "public body" in flag["source"] and flag["cite"]
    kept = pr.load(tmp_path, {("multnomah", PARK): Record("association")})
    assert kept is not None and pr.why(ONLY, LOT, None, kept) is None


def test_with_nothing_to_read_every_lot_on_an_assumed_right_is_held(tmp_path: Path) -> None:
    assumed = json.dumps([{"code": pr.ASSUMED_FLAG, "key": "lot"}], separators=(",", ":"))
    frame = _frame({"flags": assumed}, {"TLID": "1S2E12DA  -01400"}, {"TLID": "1S2E12DA  -01500", "colour": "red", "flags": assumed})
    (tmp_path / LOTS).touch()  # the lot lines alone, with no street map or tax lots
    for where in (None, tmp_path):
        got, lots, _others, read = pr.run(frame, where)
        assert not read and lots == [LOT] and list(got["colour"]) == ["yellow", "green", "red"]
