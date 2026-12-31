"""Front doors on a narrow side yard say to build one raised walk, and no colour moves (FOLLOWUPS 630)."""

from __future__ import annotations

import json

import pandas as pd
import pytest
from shapely.geometry import Polygon, box

from flats.ingest import shared_walk, window_check
from flats.ingest.lot_map import HOLD_COLUMNS

pytestmark = pytest.mark.unit


def _door(x: float, run: float = 4.4, risers: int = 2, name: str = "front door", **more: object) -> dict:
    """A 4 ft step unit on the wall y = 10, running down toward y = 0."""
    return {"door": f"{name} {x:g}", "risers": risers, "run_ft": run, **more,
            "ring": [[x - 2, 10.0], [x + 2, 10.0], [x + 2, 10.0 - run], [x - 2, 10.0 - run]]}


THREE = [_door(30), _door(50), _door(70)]


def _run(steps: list[dict] | None, *, lot: Polygon | None = None, streets: str = "W", colour: str = "green",
         rule: str = "street_end", **drawing: object) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    lot = lot or box(0, 4.4, 100, 60)
    c = list(lot.exterior.coords)
    edges = []
    for a, b in zip(c, c[1:], strict=False):
        side = "E" if a[0] == b[0] == 100 else "W" if a[0] == b[0] else "S" if a[1] < 30 else "N"
        edges.append([*a, *b, "F" if side in streets else "S"])
    row = {**dict.fromkeys(HOLD_COLUMNS, ""), "flags": "[]", "design": "pod80x25@3", "triage": colour, "colour": colour, "TLID": "A  ",
           "drawing": json.dumps({"building": [[12, 10], [92, 10], [92, 35], [12, 35]], **drawing}),
           "foundation_cap": json.dumps({"door_face_rule": rule})}
    frame = pd.DataFrame([row])
    got, lots = shared_walk.run(
        frame, {"A": {"edges_json": json.dumps(edges), "street_kind_json": json.dumps([None] * len(edges))}},
        lambda *_: steps, window_check.load_rules())
    return frame, got, lots


def test_three_doors_on_a_5_ft_6_yard_say_to_build_one_walk() -> None:
    frame, got, lots = _run(THREE)
    assert lots == {"lots": ["A"], "unread": [], "narrow": []}
    (flag,) = json.loads(got["flags"][0])
    said = flag["source"]
    assert flag["code"] == shared_walk.FLAG
    assert "Three front doors open onto a side yard about 5.6 feet wide" in said and "about 1.2 feet to walk past" in said
    assert "one raised concrete walk" in said and "no railing, meters or heat pumps" in said and "FOLLOWUPS" not in said
    pd.testing.assert_frame_equal(got.drop(columns="flags"), frame.drop(columns="flags"))


@pytest.mark.parametrize(("why", "kw"), [
    ("room to walk past", {"lot": box(0, 2.6, 100, 60)}),
    ("a level door has no steps", {"steps": [_door(30, risers=0)]}),
    ("the drive lies in front of the doors", {"lane": [[0, 5], [95, 5], [95, 8], [0, 8]]}),
    ("the yard is a street's", {"streets": "WS"}),
    ("the doors face the street", {"rule": "entrance_faces_street"}),
    ("not GREEN", {"colour": "yellow"}),
    ("the door on the street end", {"steps": [_door(30, name="front door on the street end")]}),
])
def test_no_note_where_people_can_walk(why: str, kw: dict) -> None:
    _, got, lots = _run(**{"steps": THREE, **kw})
    assert got["flags"][0] == "[]" and not any(lots.values()), why


def test_steps_nobody_read_are_counted_and_say_nothing() -> None:
    _, got, lots = _run(None)
    assert got["flags"][0] == "[]" and lots["unread"] == ["A"]


def test_a_yard_under_3_ft_is_handed_back_and_not_noted() -> None:
    """The escape windows need a 36 in yard, and no walk makes one."""
    _, got, lots = _run([_door(30, run=2.0)], lot=box(0, 7.2, 100, 60))
    assert got["flags"][0] == "[]" and lots["narrow"] == ["A"]


def test_a_walk_over_30_in_up_asks_for_its_railing() -> None:
    said = shared_walk.words([{"risers": 5, "yard": 8.0, "left": -0.4}], 7.5)
    assert "One front door opens" in said and "needs a railing" in said and "no railing" not in said and "about 0.0 feet" in said
