"""The list of GREENs a reader looks at for wires (FOLLOWUPS 637)."""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import shapely
from shapely.geometry import LineString, box

from flats.geom import wire_readings
from flats.ingest import reader_holds

pytestmark = pytest.mark.unit

_spec = importlib.util.spec_from_file_location("flats_wire_look", Path(__file__).resolve().parents[2] / "scripts" / "flats_wire_look.py")
wl = importlib.util.module_from_spec(_spec)
sys.modules["flats_wire_look"] = wl
_spec.loader.exec_module(wl)


def _wires(main=(), poles=(), high=(), lights=()) -> dict:
    def lines(all_):
        return {"features": [{"g": {"paths": [list(map(list, x))]}, "a": {}} for x in all_]}

    at = [{"g": {"x": x, "y": y}, "a": {"SUBTYPECD": kind}} for kind, pts in ((1, poles), (3, lights)) for x, y in pts]
    none = {"features": []}
    return {"pge_pole": {"features": at}, "pge_tr": none, "pge_pri": lines(main), "pge_ohtr": lines(high), "pac_pole": none, "pac_tr": none, "pac_dist": none}


HOME = box(0, 0, 80, 25)


def _hits(**said) -> list[str]:
    return wl.look(_wires(**said), {"A": HOME})["A"]["hits"]


def test_a_line_drawn_too_near_or_only_on_its_poles_is_read() -> None:
    assert _hits(main=[[(-100, 34), (200, 34)]]) == ["main"]
    assert _hits(main=[[(-100, 45), (200, 45)]]) == []
    # 9919 SE Grant: drawn about 20 ft off poles that stand unevenly beside it.
    assert _hits(main=[[(-100, 48), (200, 48)]], poles=[(-60, 29), (150, 40)]) == ["main"]


def test_a_pole_with_no_wire_mapped_is_read_and_a_street_light_is_not() -> None:
    assert _hits(poles=[(40, 34)]) == ["pole"] and _hits(poles=[(40, 36)]) == []
    assert _hits(lights=[(40, 34)]) == []


def test_a_line_that_stops_short_and_a_high_line_far_off_are_read() -> None:
    assert _hits(main=[[(-300, 30), (-40, 30)]]) == ["end"]
    assert _hits(high=[[(-100, 56), (200, 56)]]) == ["high"] and _hits(high=[[(-100, 58), (200, 58)]]) == []


def test_a_back_yard_line_is_read_however_far_the_map_is_off() -> None:
    """13817 SE Salmon: drawn 33 ft off, the pole on the lot line 8 to 10."""
    edges = {"A": [[-5, 30, 85, 30, "R"], [-5, -40, 85, -40, "F"]]}
    street = [LineString([(-500, -70), (500, -70)])]
    wires = _wires(main=[[(-100, 58), (200, 58)]])
    assert wl.back_yard(wires, {"A": HOME}, edges, street) == {"A": 33.0}
    # A street's own line behind the lot is read from the curb, not here; nor is a building far from the lot line.
    assert wl.back_yard(wires, {"A": HOME}, edges, [LineString([(-500, 80), (500, 80)])]) == {}
    assert wl.back_yard(wires, {"A": HOME}, {"A": [[-5, 40, 85, 40, "R"]]}, street) == {}


def _row_of_yards(line, *, lots=3, deep=6):
    """Lots side by side, 100 ft each, the street south, one line of wires behind: each building, and the edges."""
    homes, edges = {}, {}
    for i, t in enumerate("ABCDEFGH"[:lots]):
        x = 100 * i
        homes[t] = box(x + 10, 0, x + 90, 25)
        edges[t] = [[x, -40, x + 100, -40, "F"], [x + 100, -40, x + 100, 25 + deep, "S"], [x + 100, 25 + deep, x, 25 + deep, "R"], [x, 25 + deep, x, -40, "S"]]
    return _wires(main=line), homes, edges


def test_wires_that_follow_the_lot_line_are_taken_to_stand_on_it() -> None:
    """16235 SE Brooklyn: drawn 33 ft off the building, really 6 to 7."""
    wires, homes, edges = _row_of_yards([[(-50, 58), (400, 58)]])
    assert wl.on_lot_line(wires, homes, edges, {}) == ({"A": 6.0, "B": 6.0, "C": 6.0}, {})
    # 9.5 ft off the lot line, or a line that crosses it, or the street's own: no.
    for line, deep in (([(-50, 58), (400, 58)], 9.5), ([(50, 20), (50, 300)], 6), ([(-50, -20), (400, -20)], 6)):
        wires, homes, edges = _row_of_yards([line], deep=deep, lots=1)
        assert wl.on_lot_line(wires, homes, edges, {}) == ({}, {})


def test_one_lot_held_holds_the_rest_of_its_line() -> None:
    joined = [[(-50, 58), (150, 58)], [(150, 59), (400, 60)]]
    wires, homes, edges = _row_of_yards(joined, deep=9.8)
    assert wl.on_lot_line(wires, homes, edges, {"A": homes["A"]}) == ({}, {"A": 9.8, "B": 9.8, "C": 9.8})
    # A building far from its lot line was not held for these wires; a line that turns or stops is another.
    assert wl.on_lot_line(wires, homes, edges, {"A": box(10, -30, 90, -5)})[1] == {}
    for other in ([(150, 58), (150, 300)], [(215, 58), (400, 58)]):
        wires, homes, edges = _row_of_yards([[(-50, 58), (95, 58)], other], deep=9.8)
        assert set(wl.on_lot_line(wires, homes, edges, {"A": homes["A"]})[1]) == {"A"}


def test_a_pole_in_the_parking_ground_says_how_deep() -> None:
    assert wl.in_court(_wires(poles=[(10, 40), (14, 50)]), {"A": box(0, 30, 50, 90), "B": box(200, 0, 210, 10)}) == {"A": 14.0}
    assert wl._court({"court": [[[0, 0], [10, 0], [10, 10], [0, 10]]]}).area == wl._court({"court": [[0, 0], [10, 0], [10, 10], [0, 10]]}).area == 100
    assert wl._court({}).is_empty


def _folder(at: Path, lots: dict[str, shapely.Polygon]) -> Path:
    pa, pq = pytest.importorskip("pyarrow"), pytest.importorskip("pyarrow.parquet")
    at.mkdir()
    plan = {t: json.dumps({"building": list(map(list, b.exterior.coords)), "court": list(map(list, shapely.affinity.translate(b, 0, -60).exterior.coords))}) for t, b in lots.items()}
    pq.write_table(pa.table({"TLID": list(lots), "colour": ["green"] * len(lots), "jurisdiction": ["portland"] * len(lots), "zone": ["R5"] * len(lots), "drawing": list(plan.values())}), at / "lots.parquet")
    return at


def test_only_new_lots_nobody_read_are_held(tmp_path: Path) -> None:
    """Live ones are read, not held; a reader's row counts when it speaks of wires and the building has not moved."""
    pa, pq = pytest.importorskip("pyarrow"), pytest.importorskip("pyarrow.parquet")
    spots = {t: box(x, 0, x + 80, 25) for t, x in (("LIVE", 0), ("NEW", 1000), ("READ", 2000), ("SILENT", 3000), ("MOVED", 4000), ("HELD", 5000), ("FAR", 6000))}
    now = _folder(tmp_path / "now", spots)
    live = _folder(tmp_path / "live", {"LIVE": spots["LIVE"], "MOVED": shapely.affinity.translate(spots["MOVED"], 5, 0)})
    wires, lots, streets = tmp_path / "w.json", tmp_path / "s4.parquet", tmp_path / "s1.parquet"
    wires.write_text(json.dumps(_wires(main=[[(-100, 30), (5500, 30)]])), encoding="utf-8")
    pq.write_table(pa.table({"TLID": ["NEW"], "edges_json": [json.dumps([[1000, 30, 1080, 30, "R"]])]}), lots)
    pq.write_table(pa.table({"wkb": [shapely.to_wkb(LineString([(0, -900), (9000, -900)]))], "alley": [False]}), streets)
    (tmp_path / "rows.csv").write_text("tlid,reason\nREAD,Main wire 12 ft from the building.\nSILENT,Plan fits.\n", encoding="utf-8")
    (tmp_path / "wire_holds.csv").write_text("tlid,group,why,read\nHELD,seen,Wires,2026-12-31\n", encoding="utf-8")
    read, hold = tmp_path / "read.csv", tmp_path / "wire_unread.csv"
    assert wl.main(["rows", "--assign", str(now), "--out", str(read), str(tmp_path / "rows.csv")]) == 0
    assert wl.main(["look", str(wires), "--assign", str(now), "--live", str(live), "--lots", str(lots), "--streets", str(streets),
                    "--read", str(read), "--out", str(tmp_path / "look.csv"), "--hold", str(hold)]) == 0
    rows = {r["tlid"]: r for r in csv.DictReader(hold.open(encoding="utf-8"))}
    assert set(rows) == {"NEW", "SILENT", "MOVED"} and {r["group"] for r in rows.values()} == {"unread"}
    seen = {r["tlid"]: r for r in csv.DictReader((tmp_path / "look.csv").open(encoding="utf-8"))}
    assert seen["READ"]["read"] == "yes" and seen["LIVE"]["live"] == "yes" and not seen["LIVE"]["read"] and "FAR" not in seen
    assert seen["NEW"]["hits"] == "main+lot_line+back"


def test_a_live_lot_is_held_where_its_line_was_found_wrong(tmp_path: Path) -> None:
    pa, pq = pytest.importorskip("pyarrow"), pytest.importorskip("pyarrow.parquet")
    wires, homes, edges = _row_of_yards([[(-50, 50), (400, 50)]], deep=9.8)
    now = _folder(tmp_path / "now", homes)
    files = {k: tmp_path / k for k in ("w.json", "s4.parquet", "s1.parquet", "read.csv", "wire_unread.csv", "look.csv")}
    files["w.json"].write_text(json.dumps(wires), encoding="utf-8")
    pq.write_table(pa.table({"TLID": list(edges), "edges_json": [json.dumps(e) for e in edges.values()]}), files["s4.parquet"])
    pq.write_table(pa.table({"wkb": [shapely.to_wkb(LineString([(0, -900), (9000, -900)]))], "alley": [False]}), files["s1.parquet"])
    at = homes["C"].centroid
    files["read.csv"].write_text(f"tlid,x,y\nC,{at.x},{at.y}\n", encoding="utf-8")
    for group, held in (("seen", ["B"]), ("pole_in_cars", [])):
        (tmp_path / "wire_holds.csv").write_text(f"tlid,group,why,read\nA,{group},Wires,2026-12-31\n", encoding="utf-8")
        assert wl.main(["look", str(files["w.json"]), "--assign", str(now), "--live", str(now), "--lots", str(files["s4.parquet"]), "--streets",
                        str(files["s1.parquet"]), "--read", str(files["read.csv"]), "--out", str(files["look.csv"]), "--hold", str(files["wire_unread.csv"])]) == 0
        rows = list(csv.DictReader(files["wire_unread.csv"].open(encoding="utf-8")))
        assert [r["tlid"] for r in rows] == held and all("same line" in r["why"] for r in rows)


def test_a_look_for_the_pole_in_the_parking_ground_is_its_own(tmp_path: Path) -> None:
    assert "court" in wl.HOLDS_LIVE  # 13 of the first 22 read had a real or hidden pole there (2026-12-31)
    path = tmp_path / "r.csv"
    path.write_text("tlid,x,y,kind\nA,1,2,court\nB,3,4,\n", encoding="utf-8")
    assert wl.read_lots([path]) == {"B": [(3.0, 4.0)]} and wl.read_lots([path], "court") == {"A": [(1.0, 2.0)]}


def test_the_lots_not_read_are_held_and_a_read_one_is_not_among_them() -> None:
    def tlids(name: str) -> set[str]:
        with reader_holds.CONFIG.with_name(name).open(encoding="utf-8", newline="") as src:
            return {r["tlid"].rstrip() for r in csv.DictReader(x for x in src if not x.startswith("#"))}

    unread = tlids("wire_unread.csv")
    assert unread <= set(reader_holds.load())
    assert not unread & (tlids("wire_holds.csv") | set(wire_readings.load()))
