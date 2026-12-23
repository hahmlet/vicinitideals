"""One lot's searches, each handed back only for exactly what it was built on
(FOLLOWUPS 289, 2026-12-21)."""

from __future__ import annotations

import dataclasses
import math

import pytest
import shapely

from flats.fit import searches
from flats.fit.searches import Searches
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.geom.envelope import Setbacks, buildable
from flats.ingest.quadfit import QuadfitLot
from flats.score.screen import LotFacts

pytestmark = pytest.mark.unit


def test_a_search_is_shared_only_for_the_same_ground_and_angles():
    held = Searches()
    env, ground, angles = shapely.box(0, 0, 60, 60), shapely.box(0, 0, 60, 80), (0.0, 10.0)
    first = held.fitter(env, angles, ground)
    assert held.fitter(shapely.box(0, 0, 60, 60), list(angles), shapely.box(0, 0, 60, 80)) is first
    hair = shapely.box(0, 0, 60, math.nextafter(60, 61))
    for other in (
        held.fitter(hair, angles, ground),
        held.fitter(env, (0.0,), ground),
        held.fitter(env, angles, None),
        held.fitter(env, angles, hair),
        Searches().fitter(env, angles, ground),
    ):
        assert other is not first
    assert held.fitter(None, angles, None).empty


def test_the_searches_kept_are_bounded(monkeypatch):
    held = Searches()
    a, b = shapely.box(0, 0, 60, 60), shapely.box(0, 0, 70, 60)
    first = held.fitter(a, (0.0,), None)
    monkeypatch.setattr(searches, "KEPT_BYTES", 1)
    second = held.fitter(b, (0.0,), None)
    assert held.fitter(b, (0.0,), None) is second
    assert held.fitter(a, (0.0,), None) is not first


def test_every_reading_of_a_lot_carries_its_searches_and_no_other_lot_does():
    def lot() -> QuadfitLot:
        return QuadfitLot(
            tlid="test",
            jurisdiction="sandy",
            zone="R-1",
            layer_id="or/clackamas/sandy",
            facts=LotFacts(lot_sqft=20_000),
            observed={},
            front_bearings=(0,),
            envelope=None,
        )

    one, other = lot(), lot()
    assert dataclasses.replace(one, zone="R-2").searches is one.searches
    assert other.searches is not one.searches
    assert one == other


def _edges(front: float = 60.0) -> LotEdges:
    sides = (
        ((0.0, 0.0, front, 0.0), EdgeClass.front),
        ((front, 0.0, front, 100.0), EdgeClass.side),
        ((front, 100.0, 0.0, 100.0), EdgeClass.rear),
        ((0.0, 100.0, 0.0, 0.0), EdgeClass.side),
    )
    return LotEdges(
        tier=Tier.clean,
        edges=tuple(Edge(*at, math.dist(at[:2], at[2:]), 0.0, cls) for at, cls in sides),
        front_bearings=(0.0,),
        frontage_ft=front,
        convexity=1.0,
    )


def test_a_cut_ground_is_shared_only_for_exactly_the_same_cut(monkeypatch):
    """Every input the cut reads is in the key: change one by a hair and the
    ground is cut again, and what comes back is what the cut itself says."""
    cuts = []
    monkeypatch.setattr(searches, "buildable", lambda *a, **k: cuts.append(1) or buildable(*a, **k))
    held, lot = Searches(), shapely.box(0, 0, 60, 100)
    asked = {
        "lot": (lot, _edges(), Setbacks(10, 5, 15), {}),
        "a hair wider": (shapely.box(0, 0, math.nextafter(60, 61), 100), _edges(), Setbacks(10, 5, 15), {}),
        "edges": (lot, _edges(59.0), Setbacks(10, 5, 15), {}),
        "setbacks": (lot, _edges(), Setbacks(10, math.nextafter(5, 6), 15), {}),
        "part": (lot, _edges(), Setbacks(10, 5, 15), {"min_part_sqft": 0.0}),
        "less": (lot, _edges(), Setbacks(10, 5, 15), {"less": shapely.box(0, 40, 60, 42)}),
    }
    for _again in range(2):
        for name, (at, edges, setbacks, more) in asked.items():
            got = held.ground(at, edges, setbacks, **more)
            assert shapely.to_wkb(got) == shapely.to_wkb(buildable(at, edges, setbacks, **more)), name
    assert len(cuts) == len(asked)
    Searches().ground(lot, _edges(), Setbacks(10, 5, 15))
    assert len(cuts) == len(asked) + 1


def test_the_cut_grounds_kept_are_bounded(monkeypatch):
    monkeypatch.setattr(searches, "KEPT_GROUNDS", 2)
    held, lot = Searches(), shapely.box(0, 0, 60, 100)
    for side in range(6):
        held.ground(lot, _edges(), Setbacks(10, side, 15))
    assert len(held._grounds) == 2
