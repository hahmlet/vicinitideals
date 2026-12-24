"""A lot a reader would not pass is never GREEN, and nothing else changes (FOLLOWUPS 503)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import reader_holds
from flats.ingest.lot_map import HOLD_COLUMNS


def _frame() -> pd.DataFrame:
    rows = [
        {"TLID": "1N1E01AA  -00100", "colour": "green", "triage": "green", "if_signed": "green"},
        {"TLID": "1N1E01AA  -00200", "colour": "red", "triage": "red", "if_signed": "red"},
        {"TLID": "1N1E01AA  -00300", "colour": "green", "triage": "green", "if_signed": "green"},
    ]
    base = dict.fromkeys(HOLD_COLUMNS, "")
    return pd.DataFrame([{**base, "flags": "[]", **r} for r in rows])


def _list(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "reader_holds.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_listed_green_is_held_and_a_red_and_an_unlisted_lot_are_left_alone(tmp_path: Path) -> None:
    said = '{item: 503, why: "the drive misses the parking"}'
    holds = reader_holds.load(_list(tmp_path, f'lots:\n  "1N1E01AA  -00100": {said}\n  "1N1E01AA  -00200": {said}\n'))
    frame, held = reader_holds.held(_frame(), holds)
    assert held == ["1N1E01AA  -00100"]
    assert list(frame["colour"]) == ["yellow", "red", "green"]
    assert "the drive misses the parking" in json.dumps(json.loads(frame.loc[0, "flags"]))
    assert reader_holds.READER_HOLD in frame.loc[0, "reasons"] and frame.loc[1, "reasons"] == ""


@pytest.mark.parametrize("said", ['{why: "x"}', "{item: 503}", '{item: 503, why: ""}'])
def test_a_hold_nobody_can_settle_is_refused(tmp_path: Path, said: str) -> None:
    with pytest.raises(ValueError, match="needs a why and an item"):
        reader_holds.load(_list(tmp_path, f'lots:\n  "1N1E01AA  -00100": {said}\n'))


def test_the_committed_list_loads() -> None:
    assert isinstance(reader_holds.load(), dict)
