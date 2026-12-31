"""A drive drawn onto the private court of the plat next door (FOLLOWUPS 619)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import shapely
from shapely.geometry import LineString, box

from flats.ingest import plat_road as pl
from flats.ingest import public_road as pr
from flats.ingest.window_check import LOTS
from flats.tests.test_public_road import BOTH, EAST, EAST_DRIVE, NORTH_DRIVE, ONLY, ROAD, _drawn, _frame, _row

#: 15015 SW Trenton Ct, Trenton Woods; Cyber Ct is Stathakis Meadows' own.
LOT = "1S105AB01900"
COURT = pr.roads([(ROAD, "CYBER CT")], [])
HOMES = pl.Homes({LOT: "15015 SW TRENTON CT"}, {LOT: "TRENTON WOODS"}, {"TRENTON WOODS": {"15015 SW TRENTON CT", "15035 SW TRENTON CT"}})


def test_a_drive_onto_the_court_of_the_plat_next_door_is_held() -> None:
    said = pl.why(BOTH, LOT, _drawn(EAST_DRIVE), COURT, HOMES)
    assert said and "CYBER CT" in said and "own street" in said
    # Nothing on file ties it to the court: unread, so held.
    assert pl.why(BOTH, LOT, _drawn(EAST_DRIVE), COURT, pl.Homes())
    assert pl.why(BOTH, LOT, _drawn(EAST_DRIVE), pr.roads([(ROAD, "")], []), HOMES)


def test_a_lot_that_drives_out_to_its_own_street_or_has_no_other_passes() -> None:
    """Steph 2026-12-05, "Assume the right exists", stands where the court is the only way in."""
    assert pl.why(BOTH, LOT, _drawn(NORTH_DRIVE), COURT, HOMES) is None
    assert pl.why(ONLY, LOT, _drawn(EAST_DRIVE), COURT, HOMES) is None
    assert pl.why(_row((EAST, "street")), LOT, _drawn(EAST_DRIVE), COURT, HOMES) is None


@pytest.mark.parametrize(
    ("tlid", "road", "homes"),
    [
        ("1S105AB04400", "CYBER CT", pl.Homes({"1S105AB04400": "15020 SW CYBER CT"})),
        # 8345 SW 80th Ave: its plat's other homes are addressed on Hearthside Ct.
        ("1S125BB07000", "HEARTHSIDE CT", pl.Homes(
            {"1S125BB07000": "8345 SW 80TH AVE"}, {"1S125BB07000": "TRI-STAR PARK"}, {"TRI-STAR PARK": {"8020 SW HEARTHSIDE CT"}})),
        # 10734 NE Skidmore St: "D W ESTATES, LOT 1, INC UND INT TRACT A".
        ("1N2E22CA  -10200", "", pl.Homes(shares=frozenset({"1N2E22CA  -10200"}))),
        ("1S121DD24000", "DEER OAK LN", pl.Homes()),
    ],
)
def test_a_lot_of_the_road_keeps_it(tlid: str, road: str, homes: pl.Homes) -> None:
    assert pl.belongs(tlid, road, homes)


def test_the_same_name_on_another_kind_of_street_is_not_the_road() -> None:
    """1223 SE 135th Ave does not stand on 135th Pl."""
    assert not pl.belongs(LOT, "135TH PL", pl.Homes({LOT: "1223 SE 135TH AVE"}))
    assert not pl.belongs(LOT, "", HOMES)


def _tables(where: Path, *neighbours: tuple[str, str]) -> Path:
    pd.DataFrame([{"TLID": LOT, **BOTH}]).to_parquet(where / LOTS)
    streets = [("CYBER", "CT", 1700, ROAD), ("TRENTON", "CT", 1500, LineString([(-300, 120), (300, 120)]))]
    pd.DataFrame([{"name": n, "ftype": f, "type": t, "wkb": shapely.to_wkb(g)} for n, f, t, g in streets]).to_parquet(where / pr.STREETS)
    lots = [(LOT, "15015 SW TRENTON CT", box(0, 0, 100, 100)), *((t, a, box(200, 0, 300, 100)) for t, a in neighbours)]
    pd.DataFrame([{"TLID": t, "SITEADDR": a, "wkb": shapely.to_wkb(g)} for t, a, g in lots]).to_parquet(where / pr.FABRIC)
    return where


def test_run_holds_a_green_on_the_committed_plats_and_leaves_a_yellow(tmp_path: Path) -> None:
    """1S105AB02000 is another lot of Trenton Woods: were it addressed on the court, the plat would be the court's."""
    where = _tables(tmp_path, ("1S105AB02000", "15035 SW TRENTON CT"))
    got, public, others, read = pr.run(_frame({"TLID": LOT, "drawing": _drawn(EAST_DRIVE)}), where)
    assert read and not public and others == [LOT] and list(got["colour"]) == ["yellow"]
    [flag] = json.loads(got.loc[0, "flags"])
    assert flag["code"] == pl.FLAG and "CYBER CT" in flag["source"] and flag["cite"] and pl.REASON in got.loc[0, "reasons"]
    yellow = _frame({"TLID": LOT, "colour": "yellow", "drawing": _drawn(EAST_DRIVE)})
    assert pr.run(yellow, where)[2] == []
    where = _tables(tmp_path, ("1S105AB02000", "15035 SW CYBER CT"))
    assert pr.run(_frame({"TLID": LOT, "drawing": _drawn(EAST_DRIVE)}), where)[2] == []
