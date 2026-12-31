"""Past car work in the city's records is a note and moves no colour (FOLLOWUPS 638)."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from flats.ingest import car_cases, retail_land
from flats.ingest.lot_map import HOLD_COLUMNS

pytestmark = pytest.mark.unit


def test_the_note_is_added_and_nothing_else_moves() -> None:
    row = {**dict.fromkeys(HOLD_COLUMNS, ""), "flags": "[]", "design": "pod80x25@3", "triage": "green"}
    frame = pd.DataFrame([{**row, "TLID": t, "colour": c} for t, c in (("A  ", "green"), ("B", "yellow"), ("C", "red"), ("D", "green"))])
    got, lots = car_cases.run(frame, {"A": "repair 2010", "B": "yard: trucks", "C": "repair"})
    assert lots == ["A", "B"]
    assert [bool(json.loads(f)) for f in got["flags"]] == [True, True, False, False]
    (flag,) = json.loads(got["flags"][0])
    assert flag["code"] == car_cases.FLAG and "Test the soil before buying: repair 2010" in flag["source"]
    assert "yard works here. Test the soil before buying: trucks" in got["flags"][1] and "City or state" not in got["flags"][1]
    pd.testing.assert_frame_equal(got.drop(columns="flags"), frame.drop(columns="flags"))


def test_no_lot_is_both_noted_and_held_as_car_ground() -> None:
    lots = car_cases.load()
    held = {t for (_, t), (kind, _) in retail_land.load_rules().looked.items() if kind in ("old_cars", "cars_unclear", "car_business")}
    assert len(lots) > 100 and not set(lots) & held


def test_a_list_that_says_nothing_is_refused(tmp_path) -> None:
    path = tmp_path / "car_cases.csv"
    path.write_text("county,tlid,saw\nmultnomah,A,x\nmultnomah,A,y\n", encoding="utf-8")
    with pytest.raises(ValueError, match="twice"):
        car_cases.load(path)
