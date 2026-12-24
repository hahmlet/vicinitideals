"""The same answers, worked out once or more cheaply (FOLLOWUPS 394)."""

from __future__ import annotations

import dataclasses
import math
import random
from types import SimpleNamespace

import pytest
from shapely import affinity
from shapely.geometry import Point, Polygon, box

from flats.fit import draw, front_drive
from flats.fit.searches import Itself, Searches
from flats.ingest import place_read


def _box(rng: random.Random, wide: float, deep: float) -> Polygon:
    at = affinity.rotate(box(0, 0, wide, deep), rng.choice((0.0, 90.0, rng.uniform(-180, 180))), origin=(0, 0))
    at = affinity.translate(at, 7_600_000 + rng.uniform(-120, 120), 680_000 + rng.uniform(-120, 120))
    return Polygon([(round(x, 1), round(y, 1)) for x, y in at.exterior.coords])


def test_the_extent_in_a_turned_frame_is_the_turned_shapes_own_to_the_bit() -> None:
    rng = random.Random(394)
    for _ in range(500):
        shape, by = _box(rng, 80.3, 40.0), _box(rng, 60, 60)
        ang = rng.choice((0.0, 90.0, -90.0, 180.0, rng.uniform(-360, 360)))
        want = affinity.rotate(shape, -ang, origin=by.centroid).bounds
        assert front_drive._bounds(shape, ang, by.centroid) == want
    assert front_drive._bounds(None, 10.0, Point(0, 0)) is None


@pytest.mark.parametrize("building_line", (False, True))
def test_a_line_passed_over_on_its_extents_is_one_the_full_reading_passes_over(building_line, monkeypatch) -> None:
    rng = random.Random(395)
    asked = []
    for _ in range(1500):
        building, court = _box(rng, 80.3, 40.0), _box(rng, rng.uniform(20, 80), rng.uniform(18, 60))
        x, y, way = 7_600_000 + rng.uniform(-150, 150), 680_000 + rng.uniform(-150, 150), rng.uniform(0, 7)
        long = rng.uniform(5, 300)
        asked.append((building, court, ((x, y, x + long * math.cos(way), y + long * math.sin(way)),)))
    got = [draw.court_between(b, c, lines, building_line=building_line) for b, c, lines in asked]
    sure = [
        draw._surely_behind(b, c, ln[:2], math.dist(ln[:2], ln[2:]),
                            -math.degrees(math.atan2(ln[3] - ln[1], ln[2] - ln[0])), draw.COURT_BETWEEN_TOL_FT, building_line)
        for b, c, (ln,) in asked
    ]
    monkeypatch.setattr(draw, "_surely_behind", lambda *a: False)
    assert got == [draw.court_between(b, c, lines, building_line=building_line) for b, c, lines in asked]
    assert any(got) and sum(sure) > 300


def test_equal_things_share_one_word_and_others_do_not() -> None:
    held = Searches()
    assert held.one({"a": 1}) == held.one({"a": 1})
    assert held.one({"a": 1}) != held.one({"a": 2})
    assert held.one(None) == held.one(None)
    assert Itself([1]) != Itself([1])


@dataclasses.dataclass(frozen=True)
class _Rules:
    front: float


def _plan(**kw):
    ring = [[0.0, 0.0], [80.3, 0.0], [80.3, 40.0], [0.0, 40.0], [0.0, 0.0]]
    fit = SimpleNamespace(
        angle_deg=0.0, orientation=None, across_ft=80.0, column=False, beside=False, court_fix=None, court_across_ft=None
    )
    was = dict(
        rules=_Rules(10.0), design="pod", envelope=None, lot="lot", street_edges=None, front_deg=None, facts=object(),
        fit=fit, drawing={"fits": True, "building": ring, "court": ring},
    )
    return SimpleNamespace(**{**was, **kw})


def test_a_place_is_read_once_for_plans_alike_and_again_for_any_that_differ() -> None:
    lot, asked = SimpleNamespace(searches=Searches()), []

    def read(s, *also, drawn=None):
        return place_read.read(s, lot, "it", lambda: asked.append(s) or len(asked), *also, drawn=drawn)

    first = _plan()
    assert read(first) == 1
    # Another foundation's plan: its other measurements are not asked about.
    assert read(_plan(facts=object())) == 1
    moved = {**first.drawing, "building": [[1.0, 0.0], [81.3, 0.0], [81.3, 40.0], [1.0, 40.0], [1.0, 0.0]]}
    differ = [
        _plan(rules=_Rules(12.0)), _plan(design="other"), _plan(envelope="cut"), _plan(front_deg=90.0),
        _plan(street_edges="s"), _plan(lot="other"), _plan(facts=None), _plan(drawing=moved),
        _plan(drawing={**first.drawing, "fits": False}), _plan(drawing={**first.drawing, "drive": moved["building"]}),
        _plan(drawing={**first.drawing, place_read.STRIP_ROUTE_KEY: {"drive": moved["building"]}}),
        _plan(fit=SimpleNamespace(**{**vars(first.fit), "angle_deg": 3.0})),
    ]
    assert [read(s) for s in differ] == list(range(2, 2 + len(differ)))
    assert read(first, "hold on") == 2 + len(differ)
    assert read(first, drawn=moved) == 9  # the place, not the plan that was drawn there
    assert read(first) == 1
