"""A shifted county map is a note where the houses agree, and a hold where not (FOLLOWUPS 632)."""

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
