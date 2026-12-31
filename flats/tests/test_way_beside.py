"""A neighbour's way the plan stays clear of is a note; a plan on it is held (FOLLOWUPS 642)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from flats.geom import others_way
from flats.ingest import reader_holds, way_beside

pytestmark = pytest.mark.unit

WAY = way_beside.Way("A", ((0.0, 0.0), (80.0, 0.0)), 6.5, "back", "reach their garages")


def _ring(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def _frame(court: list | None, colour: str = "green") -> pd.DataFrame:
    drawing = {"building": _ring(10, 60, 35, 120)} | ({"court": court} if court else {})
    return pd.DataFrame([{
        "TLID": "A", "design": "d", "colour": colour, "triage": colour, "if_signed": colour, "if_signed_reasons": "",
        "reasons": "RULE_UNVERIFIED", "flags": "[]", "drawing": json.dumps(drawing),
    }])


def test_a_plan_clear_of_the_way_keeps_its_colour_and_says_so() -> None:
    got, held, noted = way_beside.run(_frame(_ring(10, 7, 50, 50)), [WAY])
    assert (held, noted) == ([], ["A"]) and got.at[0, "colour"] == "green" and got.at[0, "reasons"] == "RULE_UNVERIFIED"
    (flag,) = json.loads(got.at[0, "flags"])
    assert flag["code"] == others_way.TAKEN
    assert "about 6.5 feet along the back of this lot to reach their garages. Our plan stays clear" in got.at[0, "flags"]


@pytest.mark.parametrize("court", [_ring(10, 6, 50, 50), None], ids=["on the way", "not drawn"])
def test_a_plan_on_the_way_is_held(court: list | None) -> None:
    got, held, noted = way_beside.run(_frame(court), [WAY])
    assert (held, noted) == (["A"], []) and got.at[0, "colour"] == "yellow" and others_way.REASON in got.at[0, "reasons"]


def test_a_lot_held_for_something_else_says_so_too() -> None:
    got, held, noted = way_beside.run(_frame(_ring(10, 7, 50, 50), "yellow"), [WAY])
    assert (held, noted) == ([], ["A"]) and got.at[0, "colour"] == "yellow" and others_way.TAKEN in got.at[0, "flags"]


def test_a_red_lot_is_left_alone() -> None:
    got, held, noted = way_beside.run(_frame(None, "red"), [WAY])
    assert (held, noted) == ([], []) and got.at[0, "colour"] == "red" and got.at[0, "flags"] == "[]"


def test_no_lot_of_the_file_is_also_held_for_the_way(tmp_path: Path) -> None:
    ways = way_beside.load()
    held = reader_holds.load()
    # One may be held for something else, as three are for their wires (637).
    assert ways and not [w.tlid for w in ways if "FOLLOWUPS 642" in held.get(w.tlid, "")]
    bad = tmp_path / "ways.csv"
    bad.write_text("tlid,x1,y1,x2,y2,depth_ft,side,use,seen\nA,0,0,0,0,5,back,park,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="names no line"):
        way_beside.load(bad)
