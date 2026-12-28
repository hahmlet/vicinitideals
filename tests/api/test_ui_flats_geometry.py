"""Golden geometry outputs for FLATS lot-page drawings."""

from __future__ import annotations

import json

import pytest

from app.api.routers import ui_flats as ui

pytestmark = pytest.mark.unit


def _cases() -> dict[str, tuple[str, dict[str, object]]]:
    def case(
        shape: dict[str, object],
        envelope: list[list[float]],
        building: list[list[float]],
        lane: list[list[float]],
        court: list[list[float]],
        room: list[list[float]],
        *,
        fits: bool,
        tight: bool,
    ) -> tuple[str, dict[str, object]]:
        return (
            json.dumps(shape),
            {
                "envelope": [envelope],
                "building": building,
                "lane": lane,
                "court": court,
                "room": room,
                "fits": fits,
                "tight": tight,
            },
        )

    return {
        "polygon": case(
            {"type": "Polygon", "coordinates": [[[0, 0], [120, 0], [120, 80], [0, 80], [0, 0]]]},
            [[10, 10], [110, 10], [110, 70], [10, 70], [10, 10]],
            [[20, 20], [90, 20], [90, 60], [20, 60], [20, 20]],
            [[0, 30], [20, 30], [20, 40], [0, 40], [0, 30]],
            [[90, 20], [120, 20], [120, 60], [90, 60], [90, 20]],
            [[20, 60], [90, 60], [90, 70], [20, 70], [20, 60]],
            fits=True,
            tight=False,
        ),
        "multipolygon": case(
            {
                "type": "MultiPolygon",
                "coordinates": [
                    [[[0, 0], [50, 0], [50, 40], [0, 40], [0, 0]]],
                    [[[70, 10], [120, 10], [120, 50], [70, 50], [70, 10]]],
                ],
            },
            [[5, 5], [48, 5], [48, 35], [5, 35], [5, 5]],
            [[10, 10], [35, 10], [35, 30], [10, 30], [10, 10]],
            [[0, 12], [10, 12], [10, 18], [0, 18], [0, 12]],
            [[35, 10], [55, 10], [55, 30], [35, 30], [35, 10]],
            [[10, 30], [35, 30], [35, 35], [10, 35], [10, 30]],
            fits=False,
            tight=True,
        ),
        "hole": case(
            {
                "type": "Polygon",
                "coordinates": [
                    [[0, 0], [140, 0], [140, 100], [0, 100], [0, 0]],
                    [[40, 30], [100, 30], [100, 70], [40, 70], [40, 30]],
                ],
            },
            [[8, 8], [132, 8], [132, 92], [8, 92], [8, 8]],
            [[15, 15], [60, 15], [60, 55], [15, 55], [15, 15]],
            [[0, 15], [15, 15], [15, 25], [0, 25], [0, 15]],
            [[60, 15], [95, 15], [95, 55], [60, 55], [60, 15]],
            [[15, 55], [60, 55], [60, 75], [15, 75], [15, 55]],
            fits=True,
            tight=True,
        ),
        "tiny": case(
            {
                "type": "Polygon",
                "coordinates": [
                    [[1000.0, 1000.0], [1000.7, 1000.0], [1000.7, 1000.5], [1000.0, 1000.5], [1000.0, 1000.0]]
                ],
            },
            [[1000.05, 1000.05], [1000.65, 1000.05], [1000.65, 1000.45], [1000.05, 1000.45], [1000.05, 1000.05]],
            [[1000.1, 1000.1], [1000.55, 1000.1], [1000.55, 1000.4], [1000.1, 1000.4], [1000.1, 1000.1]],
            [[1000.0, 1000.2], [1000.1, 1000.2], [1000.1, 1000.3], [1000.0, 1000.3], [1000.0, 1000.2]],
            [[1000.55, 1000.1], [1000.7, 1000.1], [1000.7, 1000.4], [1000.55, 1000.4], [1000.55, 1000.1]],
            [[1000.1, 1000.4], [1000.55, 1000.4], [1000.55, 1000.45], [1000.1, 1000.45], [1000.1, 1000.4]],
            fits=False,
            tight=False,
        ),
        "huge": case(
            {"type": "Polygon", "coordinates": [[[0, 0], [50000, 0], [50000, 35000], [0, 35000], [0, 0]]]},
            [[2000, 2000], [48000, 2000], [48000, 33000], [2000, 33000], [2000, 2000]],
            [[5000, 4000], [30000, 4000], [30000, 20000], [5000, 20000], [5000, 4000]],
            [[0, 6000], [5000, 6000], [5000, 9000], [0, 9000], [0, 6000]],
            [[30000, 4000], [45000, 4000], [45000, 20000], [30000, 20000], [30000, 4000]],
            [[5000, 20000], [30000, 20000], [30000, 26000], [5000, 26000], [5000, 20000]],
            fits=True,
            tight=False,
        ),
    }


_EXPECTED = {
    "hole": {
        "outline": {
            "feet_across": 140,
            "feet_deep": 100,
            "height": 190,
            "paths": [
                "8.0,182.3 252.0,182.3 252.0,8.0 8.0,8.0 8.0,182.3",
                "77.7,130.0 182.3,130.0 182.3,60.3 77.7,60.3 77.7,130.0",
            ],
            "width": 260,
        },
        "plan": {
            "building": ["34.1,156.1 112.6,156.1 112.6,86.4 34.1,86.4 34.1,156.1"],
            "court": ["112.6,156.1 173.6,156.1 173.6,86.4 112.6,86.4 112.6,156.1"],
            "envelope": ["21.9,168.3 238.1,168.3 238.1,21.9 21.9,21.9 21.9,168.3"],
            "fits": True,
            "height": 190,
            "lane": ["8.0,156.1 34.1,156.1 34.1,138.7 8.0,138.7 8.0,156.1"],
            "lot": [
                "8.0,182.3 252.0,182.3 252.0,8.0 8.0,8.0 8.0,182.3",
                "77.7,130.0 182.3,130.0 182.3,60.3 77.7,60.3 77.7,130.0",
            ],
            "room": ["34.1,86.4 112.6,86.4 112.6,51.6 34.1,51.6 34.1,86.4"],
            "tight": True,
            "width": 260,
        },
    },
    "huge": {
        "outline": {
            "feet_across": 50000,
            "feet_deep": 35000,
            "height": 187,
            "paths": ["8.0,178.8 252.0,178.8 252.0,8.0 8.0,8.0 8.0,178.8"],
            "width": 260,
        },
        "plan": {
            "building": ["32.4,159.3 154.4,159.3 154.4,81.2 32.4,81.2 32.4,159.3"],
            "court": ["154.4,159.3 227.6,159.3 227.6,81.2 154.4,81.2 154.4,159.3"],
            "envelope": ["17.8,169.0 242.2,169.0 242.2,17.8 17.8,17.8 17.8,169.0"],
            "fits": True,
            "height": 187,
            "lane": ["8.0,149.5 32.4,149.5 32.4,134.9 8.0,134.9 8.0,149.5"],
            "lot": ["8.0,178.8 252.0,178.8 252.0,8.0 8.0,8.0 8.0,178.8"],
            "room": ["32.4,81.2 154.4,81.2 154.4,51.9 32.4,51.9 32.4,81.2"],
            "tight": False,
            "width": 260,
        },
    },
    "multipolygon": {
        "outline": {
            "feet_across": 120,
            "feet_deep": 50,
            "height": 118,
            "paths": [
                "8.0,109.7 109.7,109.7 109.7,28.3 8.0,28.3 8.0,109.7",
                "150.3,89.3 252.0,89.3 252.0,8.0 150.3,8.0 150.3,89.3",
            ],
            "width": 260,
        },
        "plan": {
            "building": ["28.3,89.3 79.2,89.3 79.2,48.7 28.3,48.7 28.3,89.3"],
            "court": ["79.2,89.3 119.8,89.3 119.8,48.7 79.2,48.7 79.2,89.3"],
            "envelope": ["18.2,99.5 105.6,99.5 105.6,38.5 18.2,38.5 18.2,99.5"],
            "fits": False,
            "height": 118,
            "lane": ["8.0,85.3 28.3,85.3 28.3,73.1 8.0,73.1 8.0,85.3"],
            "lot": [
                "8.0,109.7 109.7,109.7 109.7,28.3 8.0,28.3 8.0,109.7",
                "150.3,89.3 252.0,89.3 252.0,8.0 150.3,8.0 150.3,89.3",
            ],
            "room": ["28.3,48.7 79.2,48.7 79.2,38.5 28.3,38.5 28.3,48.7"],
            "tight": True,
            "width": 260,
        },
    },
    "polygon": {
        "outline": {
            "feet_across": 120,
            "feet_deep": 80,
            "height": 179,
            "paths": ["8.0,170.7 252.0,170.7 252.0,8.0 8.0,8.0 8.0,170.7"],
            "width": 260,
        },
        "plan": {
            "building": ["48.7,130.0 191.0,130.0 191.0,48.7 48.7,48.7 48.7,130.0"],
            "court": ["191.0,130.0 252.0,130.0 252.0,48.7 191.0,48.7 191.0,130.0"],
            "envelope": ["28.3,150.3 231.7,150.3 231.7,28.3 28.3,28.3 28.3,150.3"],
            "fits": True,
            "height": 179,
            "lane": ["8.0,109.7 48.7,109.7 48.7,89.3 8.0,89.3 8.0,109.7"],
            "lot": ["8.0,170.7 252.0,170.7 252.0,8.0 8.0,8.0 8.0,170.7"],
            "room": ["48.7,48.7 191.0,48.7 191.0,28.3 48.7,28.3 48.7,48.7"],
            "tight": False,
            "width": 260,
        },
    },
    "tiny": {
        "outline": {
            "feet_across": 1,
            "feet_deep": 0,
            "height": 190,
            "paths": ["8.0,182.3 252.0,182.3 252.0,8.0 8.0,8.0 8.0,182.3"],
            "width": 260,
        },
        "plan": {
            "building": ["42.9,147.4 199.7,147.4 199.7,42.9 42.9,42.9 42.9,147.4"],
            "court": ["199.7,147.4 252.0,147.4 252.0,42.9 199.7,42.9 199.7,147.4"],
            "envelope": ["25.4,164.9 234.6,164.9 234.6,25.4 25.4,25.4 25.4,164.9"],
            "fits": False,
            "height": 190,
            "lane": ["8.0,112.6 42.9,112.6 42.9,77.7 8.0,77.7 8.0,112.6"],
            "lot": ["8.0,182.3 252.0,182.3 252.0,8.0 8.0,8.0 8.0,182.3"],
            "room": ["42.9,42.9 199.7,42.9 199.7,25.4 42.9,25.4 42.9,42.9"],
            "tight": False,
            "width": 260,
        },
    },
}


def _canon(value: dict[str, object]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def test_the_plan_draws_a_proven_side_street_drive_only_where_there_is_one() -> None:
    geojson, drawing = _cases()["polygon"]
    assert "drive" not in ui._plan(geojson, drawing)
    ring = [[90, 30], [120, 30], [120, 42], [90, 42], [90, 30]]
    plan = ui._plan(geojson, {**drawing, "lane": None, "drive": ring})
    assert plan["lane"] == [] and len(plan["drive"]) == 1
    assert len(plan["drive"][0].split()) == 5


def test_a_court_with_its_stalls_against_the_building_draws_what_its_cars_use():
    """FOLLOWUPS 585: the corner the back steps stand on is not drawn paved."""
    geojson = json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 100], [0, 100], [0, 0]]]})
    court = [[10, 30], [60, 30], [60, 73], [10, 73]]
    used = [[10, 30], [46, 30], [46, 53], [60, 53], [60, 73], [10, 73]]
    drawing = {"fits": True, "building": [[10, 5], [90, 5], [90, 30], [10, 30]], "court": court}
    whole, clear = ui._plan(geojson, drawing), ui._plan(geojson, {**drawing, "court_used": used})
    assert len(whole["court"][0].split()) == 4 and "by_wall" not in whole
    assert len(clear["court"][0].split()) == 6 and clear["by_wall"] is True


def test_outline_and_plan_geometry_golden_outputs_are_stable() -> None:
    for name, (geojson, drawing) in _cases().items():
        outline = ui._outline(geojson)
        plan = ui._plan(geojson, drawing)
        assert outline == _EXPECTED[name]["outline"]
        assert plan == _EXPECTED[name]["plan"]
        assert _canon(outline) == _canon(_EXPECTED[name]["outline"])
        assert _canon(plan) == _canon(_EXPECTED[name]["plan"])
