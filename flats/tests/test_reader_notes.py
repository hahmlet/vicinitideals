"""A reader's note changes no colour, and no noted lot is held for the same item."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import reader_holds, reader_notes
from flats.ingest.lot_map import HOLD_COLUMNS

pytestmark = pytest.mark.unit


def test_the_note_is_added_and_nothing_else_moves() -> None:
    row = {**dict.fromkeys(HOLD_COLUMNS, ""), "flags": "[]", "design": "pod80x25@3", "triage": "green"}
    frame = pd.DataFrame([{**row, "TLID": t, "colour": c} for t, c in (("A  ", "green"), ("B", "red"), ("C", "green"))])
    got, lots = reader_notes.run(frame, {"A": "wires cross the yard", "B": "x"})
    assert lots == ["A"] and [len(json.loads(f)) for f in got["flags"]] == [1, 0, 0]
    (flag,) = json.loads(got["flags"][0])
    assert flag["code"] == reader_notes.FLAG and "wires cross the yard" in flag["source"]
    pd.testing.assert_frame_equal(got.drop(columns="flags"), frame.drop(columns="flags"))


def test_no_noted_lot_is_also_held_for_the_same_item() -> None:
    held = reader_holds.load()
    both = [t for t, w in reader_notes.load().items() if w.rsplit("(", 1)[1].rstrip(")") in held.get(t, "")]
    assert not both


def test_a_row_without_words_or_item_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "reader_notes.csv"
    for bad in ("A,637,,d\n", "A,,x,d\n", "A,637,x,d\nA,637,y,d\n"):
        path.write_text("tlid,item,note,read\n" + bad, encoding="utf-8")
        with pytest.raises(ValueError, match="twice"):
            reader_notes.load(path)
