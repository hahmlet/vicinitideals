"""A GREEN drawn on a tree the city protects by name is found again on every run (FOLLOWUPS 671)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import flats_heritage_trees as trees  # noqa: E402

# A building 80 by 25 ft with its car park behind, the drive running 10 ft south to the lot line at y = 0.
PLAN = {
    "building": [[0, 10], [25, 10], [25, 90], [0, 90], [0, 10]],
    "court": [[25, 10], [75, 10], [75, 90], [25, 90], [25, 10]],
    "drive": [[40, 10], [52, 10], [52, 0], [40, 0], [40, 10]],
    "lane": None,
}


def _tree(x: float, y: float, dia: float | None = 48) -> dict:
    return {"x": x, "y": y, "dia": dia, "name": "oak", "addr": "1 Main St"}


@pytest.mark.parametrize(
    ("x", "y", "how", "part"),
    [
        (12, 50, "trunk", "building"),  # as at 3329 SE Madison
        (-12, 50, "half", "building"),  # 10 ft from the face, under half of 48
        (-32, 50, "zone", "building"),  # 30 ft: past half, and a small share of the zone
        (46, -15, "trunk", "mouth"),  # in the strip by the street, outside the lot: 5330 SE 37th
    ],
)
def test_where_the_tree_meets_the_plan(x: float, y: float, how: str, part: str) -> None:
    got = trees.clash(trees.parts(PLAN), _tree(x, y))
    assert got is not None and (got["how"], got["part"]) == (how, part)


def test_a_tree_past_its_zone_is_clear_and_one_of_unknown_size_is_taken_thick() -> None:
    plan = trees.parts(PLAN)
    assert trees.clash(plan, _tree(-52, 50)) is None
    got = trees.clash(plan, _tree(-52, 50, None))
    assert got is not None and got["zone_ft"] == trees.UNKNOWN_IN


def test_a_quarter_of_the_zone_is_too_much_though_the_trunk_is_past_half() -> None:
    """PCC 11.60.030 C.1.a(3)(a): a plan wrapped round the tree, each part past half way."""
    plan = trees.parts({"building": [[-100, 26], [100, 26], [100, 90], [-100, 90]], "court": [[-100, -90], [100, -90], [100, -26], [-100, -26]]})
    got = trees.clash(plan, _tree(0, 0, 44))
    assert got is not None and got["how"] == "quarter" and got["share"] >= 25


def test_a_lane_beside_the_building_is_carried_on_to_the_street() -> None:
    """3387 SE Tibbetts: the lane stops at the yard line, and the tree stands by its mouth."""
    lane = {"court": [[0, 50], [40, 50], [40, 90], [0, 90]], "lane": [[28, 15], [40, 15], [40, 50], [28, 50]]}
    west, south, east, north = trees.parts(lane)["mouth"].bounds
    assert (west, south, east, north) == (28, 15 - trees.LANE_FT, 40, 15)


def test_the_worst_comes_first_and_a_lot_with_no_drawing_is_passed_over() -> None:
    far = {k: v and [[x + 1000, y] for x, y in v] for k, v in PLAN.items()}
    got = trees.hits([("B", json.dumps(far)), ("A", json.dumps(PLAN)), ("C", "")], [_tree(12, 50), _tree(988, 50)])
    assert [(h["tlid"], h["how"]) for h in got] == [("A", "trunk"), ("B", "half")]


def test_the_lots_read_are_noted_never_held_and_not_asked_about_again() -> None:
    """No tree limit holds a lot anywhere: rulings.yaml 2026-11-01-trees-ignored-entered-per-lot."""
    from flats.ingest import reader_holds, reader_notes

    noted = {t for t, why in reader_notes.load().items() if "FOLLOWUPS 671" in why}
    assert {"1S1E23DB  -17200", "1S1E01AC  -21800", "1N1E16BD  -10100", "1S116DA04500", "1S1E13AD  -12700"} <= noted
    assert len(noted) == 30 and noted <= trees.read_already()
    assert not [t for t, why in reader_holds.load().items() if "FOLLOWUPS 671" in why]
