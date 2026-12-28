"""The lane beside a building whose drive runs off the court's own end comes
off the plan, or is counted in the parking's share of a street frontage
(:mod:`flats.ingest.unused_lane`, FOLLOWUPS 562)."""

from __future__ import annotations

import dataclasses

import pytest
from shapely.geometry import box

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit import kept_plan
from flats.ingest import quadfit, unused_lane
from flats.ingest.quadfit import screen_lot
from flats.score import relief, slack
from flats.score.screen import Triage
from flats.tests.test_portland_map_120 import EASTERN, FRONTAGE, _answered, _lot

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def laned():
    corpus = load_trusted(strict=False).rules
    lot = _answered(_lot(corpus, "RM1", 65, 150), **{FRONTAGE: False, EASTERN: True, "corner_lot": False})
    (s,) = screen_lot(
        lot, [load_catalog().latest("pod80x25")], rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=90.0,
    )
    clean = dataclasses.replace(s.signed, triage=Triage.green, flags=(), reasons=())
    assert s.drawing["lane"]
    return dataclasses.replace(s, signed=clean, screening=clean)


def _off_court(s, touching=False):
    """``s`` with its drive run off the end of its court away from the lane."""
    plan = kept_plan.read(s.drawing)
    x0, y0, x1, y1 = plan.court_up.bounds
    lane = plan.lane_up.bounds
    left = lane[2] < (plan.building_up.bounds[0] + plan.building_up.bounds[2]) / 2
    drive = box(x1, y1 - 12, x1 + 12, y1) if left else box(x0 - 12, y1 - 12, x0, y1)
    if touching:
        drive = box(*lane).buffer(0.2)
    ring = [list(p) for p in plan.world(drive).exterior.coords]
    route = {"building": s.drawing["building"], "drive": ring, quadfit.OFF_COURT: True}
    return dataclasses.replace(s, drawing={**s.drawing, quadfit.STRIP_ROUTE_KEY: route})


def test_a_plan_whose_drive_is_its_lane_is_left_alone(laned) -> None:
    assert unused_lane.settled(laned, lambda at: True) is laned


def test_a_lane_the_drive_does_not_use_comes_off(laned) -> None:
    got = unused_lane.settled(_off_court(laned), lambda at: True)
    assert got.drawing["lane"] is None
    assert got.signed.triage is Triage.green


@pytest.mark.parametrize(("touching", "usable"), [(True, True), (False, False)])
def test_one_it_touches_or_a_car_needs_stays(laned, touching, usable) -> None:
    got = unused_lane.settled(_off_court(laned, touching), lambda at: usable)
    assert got.drawing["lane"] == laned.drawing["lane"]
    assert got.signed.triage is Triage.green


def test_a_lane_that_stays_is_counted_in_the_frontage(laned, monkeypatch) -> None:
    s = _off_court(laned)
    lane, drive = unused_lane.other_way(s)
    without, with_it = unused_lane._share(s, None, drive), unused_lane._share(s, lane, drive)
    # The lane is all a street sees beside the building, about 10 ft of 65.
    assert with_it >= without + 10.0
    monkeypatch.setattr(unused_lane, "capped", lambda at: with_it - 1.0)
    held = unused_lane.settled(s, lambda at: False)
    assert held.signed.triage is Triage.yellow
    assert unused_lane.FLAG in [f.code for f in held.signed.flags]
    # Taken off, it is not.
    assert unused_lane.settled(s, lambda at: True).signed.triage is Triage.green


def test_a_share_nobody_can_measure_is_not_green(laned, monkeypatch) -> None:
    monkeypatch.setattr(unused_lane, "capped", lambda at: 50.0)
    monkeypatch.setattr(unused_lane, "_share", lambda *_: None)
    assert unused_lane.settled(_off_court(laned), lambda at: True).signed.triage is Triage.yellow
