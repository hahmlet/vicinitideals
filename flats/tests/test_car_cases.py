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


def test_each_kind_of_ground_says_its_own_words() -> None:
    got = {k: car_cases._words(f"{k}seen 2020") for k in car_cases.KINDS}
    assert got == {k: f"{w}: seen 2020" for k, w in car_cases.KINDS.items()}
    assert all("Test the soil" in w and "car work" not in w for w in got.values())


def test_old_car_ground_is_yellow_and_a_machine_yard_only_noted() -> None:
    """Steph 2026-12-31 (FOLLOWUPS 621): old car lots, old tanks and possible car businesses YELLOW, yards GREEN with a note."""
    rules = retail_land.load_rules()
    assert {rules.kinds[k].answer for k in ("old_cars", "car_business", "cars_unclear", "old_fuel")} == {"cleanup"}
    lots = car_cases.load()
    yards = {t for t, saw in lots.items() if saw.startswith(("yard: ", "past yard: "))}
    assert len(yards) == 18 and all("Test the soil" in car_cases._words(lots[t]) for t in yards)
    paint = {t for t, saw in lots.items() if saw.startswith("paint booth: ")}
    assert paint == {"1N1E33BA  -06300", "1N1E27DB  -05100", "1S1E01CC  -05400"}
