"""One lot's searches, each handed back only for exactly what it was built on
(FOLLOWUPS 289, 2026-12-21)."""

from __future__ import annotations

import dataclasses
import math

import pytest
import shapely

from flats.fit import searches
from flats.fit.searches import Searches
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
