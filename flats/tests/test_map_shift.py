"""A shifted county map is a note where the houses agree, and a hold where not (FOLLOWUPS 632),
and a new GREEN in a shifted block waits for a person (FOLLOWUPS 662)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import map_shift, reader_holds
from flats.ingest.lot_map import HOLD_COLUMNS

pytestmark = pytest.mark.unit


def test_the_note_is_added_and_nothing_else_moves() -> None:
    row = {**dict.fromkeys(HOLD_COLUMNS, ""), "flags": "[]", "design": "pod80x25@3", "triage": "green"}
    frame = pd.DataFrame([{**row, "TLID": t, "colour": c} for t, c in (("A  ", "green"), ("B", "red"), ("C", "green"))])
    got, lots = map_shift.run(frame, {"A": "The county's map of this block looks shifted", "B": "x"})
    assert lots == ["A"] and [len(json.loads(f)) for f in got["flags"]] == [1, 0, 0]
    assert json.loads(got["flags"][0])[0]["code"] == map_shift.FLAG
    pd.testing.assert_frame_equal(got.drop(columns="flags"), frame.drop(columns="flags"))


def test_every_lot_of_the_file_is_held_or_noted_and_none_is_both() -> None:
    with map_shift.CONFIG.open(encoding="utf-8", newline="") as src:
        lots = {r["tlid"].rstrip() for r in csv.DictReader(line for line in src if not line.startswith("#"))}
    noted, held = set(map_shift.load()), {t for t, w in reader_holds.load().items() if "FOLLOWUPS 632" in w}
    assert noted and not noted & held and lots == noted | (lots & held)


def test_a_group_that_is_lifted_becomes_the_note(tmp_path: Path) -> None:
    rows, holds = tmp_path / "map_shift.csv", tmp_path / "reader_holds.yaml"
    rows.write_text("tlid,group,feet,why,read\nA,agree,9,w,d\nB,not_clear,,w,d\n", encoding="utf-8")
    said = "lists:\n  map_shift.csv:\n    groups:\n      agree: {hold: false}\n      not_clear: {hold: %s}\n"
    holds.write_text(said % "true", encoding="utf-8")
    assert list(map_shift.load(rows, holds)) == ["A"]
    holds.write_text(said % "false", encoding="utf-8")
    got = map_shift.load(rows, holds)
    assert "shifted by about 9 feet" in got["A"] and "looks shifted, so" in got["B"]
    assert "the house next door" not in got["A"]


def _frame(**colours: str) -> pd.DataFrame:
    row = {**dict.fromkeys(HOLD_COLUMNS, ""), "flags": "[]", "design": "pod80x25@3", "triage": "green"}
    return pd.DataFrame([{**row, "TLID": f"1N1E07{t[:2]}  -{t[2:]}", "colour": c} for t, c in colours.items()])


def _row(tlid: str, status: str) -> map_shift.Block:
    return map_shift.Block(tlid, 16, 9.0, -12.0, 1.0, 56, 0, 0.0, status, "2026-12-31")


def test_a_green_in_a_shifted_block_is_held_until_somebody_has_looked() -> None:
    frame = _frame(AA00100="green", AA00200="green", AA00300="green", AA00400="green", AA00500="green", AA00600="yellow", BB00100="green", CC00100="green")
    blocks = [
        _row("1N1E07AA  -00100", map_shift.LOOK), _row("1N1E07AA  -00200", map_shift.CLEAR), _row("1N1E07AA  -00300", map_shift.OUTLINES),
        _row("1N1E07AA  -00400", map_shift.READ), _row("1N1E07BB  -00200", map_shift.OUTLINES), _row("1N1E07CC  -00200", map_shift.READ),
    ]
    got, lots = map_shift.hold_unread(frame, blocks, {"1N1E07AA  -00400"})
    # Not read; new in the area and never measured; and new where another lot of the area was read as shifted.
    assert lots == ["1N1E07AA  -00100", "1N1E07AA  -00500", "1N1E07CC  -00100"]
    by = got.set_index("TLID")
    assert {t for t, c in by["colour"].items() if c == "yellow"} == {*lots, "1N1E07AA  -00600"}
    said = {t: json.loads(by.loc[t, "flags"]) for t in by.index}
    assert [f["code"] for f in said[lots[0]]] == [map_shift.UNREAD_FLAG] and "by about 15 feet" in said[lots[0]][0]["source"]
    assert "nobody has measured" in said[lots[1]][0]["source"] and not said["1N1E07BB  -00100"] and not said["1N1E07AA  -00600"]


def test_a_row_nobody_can_read_stops_the_assign(tmp_path: Path) -> None:
    path, head = tmp_path / "map_shift_blocks.csv", ",".join(map_shift.FIELDS) + "\n"
    path.write_text(head + "A,16,9,0,1,56,0,,looked,d,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="looked"):
        map_shift.load_blocks(path)
    path.write_text(head + "A,16,9,0,1,56,0,,read,d,\nA ,16,9,0,1,56,0,,read,d,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="twice"):
        map_shift.load_blocks(path)


@pytest.mark.parametrize(("tlid", "area"), [("1N1E07AA  -00800", "1N1E07AA"), ("1S2E14BA  -04401", "1S2E14BA"), ("22E19DD07400", "22E19DD"), ("1N127BD00500A1", "1N127BD")])
def test_the_map_area_of_a_lot(tlid: str, area: str) -> None:
    assert map_shift.area(tlid) == area


def test_every_verdict_has_its_evidence_and_every_reading_its_verdict() -> None:
    """A lot marked ``read`` with no row in map_shift.csv would be GREEN with neither note nor hold."""
    blocks = {b.tlid: b for b in map_shift.load_blocks()}
    read = {r["tlid"].rstrip() for r in map_shift._rows(map_shift.CONFIG)}
    assert {t for t, b in blocks.items() if b.status == map_shift.READ} == read


#: Read by hand on photos: 8992 N Fortune, 9315 N Geneva and 7238 N Leonard stay held; 9330 N Gilbert is the one
#: let off, then two each of the note and of the fences that follow the county's line.
HELD = ("1N1E07AC  -03500", "1N1E07AA  -00800", "1N1E07BB  -11900", "1N1E08DB  -10900", "1N1E08CD  -10100")
NOTED = {"1N1E07AB  -11900": 15, "1N1E07AA  -12300": 10, "1N1E07AB  -08500": 14, "1N1E09BD  -16000": 5}
NO_SHIFT = ("1N2E34AD  -03500", "1N1E17BB  -10000")


def test_the_lots_read_by_hand() -> None:
    notes, held, blocks = map_shift.load(), reader_holds.load(), {b.tlid: b for b in map_shift.load_blocks()}
    for t in HELD:
        assert t in held and "FOLLOWUPS 632" in held[t] and t not in notes
    for t, feet in NOTED.items():
        assert f"by about {feet} feet" in notes[t] and "FOLLOWUPS 632" not in held.get(t, "")
    for t in NO_SHIFT:
        assert blocks[t].status == map_shift.OUTLINES and t not in notes
    # The two measures agree: the houses put Gilbert's line, and Fortune's, 13 to 17 ft off.
    assert 13 <= blocks["1N1E07AB  -11900"].feet <= 17 and 13 <= blocks["1N1E07AC  -03500"].feet <= 18
