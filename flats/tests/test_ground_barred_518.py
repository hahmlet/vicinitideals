"""No drawn piece of a GREEN plan stands on ground too steep to build or park
on, or an overlay's (FOLLOWUPS 518).

rel31 held 55 GREEN lots whose drive, lane or parking did: 1S112AC04600's bent
drive crossed 252 sq ft, where a straight one is refused at 2.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import Polygon  # noqa: E402

from flats.ingest import court_spot, drive_angles, drive_elsewhere, ground_barred, quadfit, turned  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_PLAN_ON_STEEP, Triage  # noqa: E402
from flats.tests.test_drive_spot import LOT, _plan  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit

#: ``_plan``: the lane x 10-22, y 20-60; the building beside it to x 90; the court y 65-110.
BENT = Polygon([(10, 20), (22, 20), (40, 8), (40, 0), (28, 0), (28, 4)])
UNDER = {
    "driveway": shapely.box(30, 2, 38, 6),
    "lane": shapely.box(10, 30, 14, 40),
    "parking": shapely.box(40, 100, 50, 108),
    "building": shapely.box(60, 40, 70, 50),
}


@pytest.fixture()
def green(corpus, policies):  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, at=())
    route = {"building": s.drawing["building"], "drive": [list(p) for p in BENT.exterior.coords]}
    return dataclasses.replace(s, drawing={**s.drawing, quadfit.STRIP_ROUTE_KEY: route})


def _level(s, lot):
    return False


def _on(lot, **ground):
    return dataclasses.replace(lot, **ground)


@pytest.mark.parametrize("taker", ["steep", "carve"])
@pytest.mark.parametrize("piece", sorted(UNDER))
def test_every_drawn_piece_is_read_whatever_its_shape(green, piece, taker) -> None:
    lot = _on(green.lot, **{taker: UNDER[piece]})
    s = dataclasses.replace(green, lot=lot, screened_on=lot)
    if (piece, taker) == ("driveway", "steep"):  # its climb judges it (Steph 2026-12-24)
        assert ground_barred.over(s, lot) == () and ground_barred.checked(s, lot) is s
        return
    ((name, why, sqft),) = ground_barred.over(s, lot)
    assert name == piece and sqft == pytest.approx(UNDER[piece].area) and ("15 percent" in why) == (taker == "steep")
    got = ground_barred.checked(s, lot)
    for x in (got.signed, got.screening):
        assert x.triage is Triage.yellow and CLOSER_LOOK_PLAN_ON_STEEP in x.reasons
        assert [f.code for f in x.flags].count(ground_barred.FLAG) == 1
    assert got.signed.colour is flag_plan.Colour.yellow
    assert ground_barred.checked(got, lot) is got


def test_clear_ground_a_graze_and_a_lot_not_green_are_left_alone(green, monkeypatch) -> None:
    def on(steep):
        lot = _on(green.lot, steep=steep)
        return dataclasses.replace(green, lot=lot, screened_on=lot), lot

    for s, lot in (on(None), on(shapely.box(10, 30, 11, 31.9)), on(shapely.box(92, 120, 99, 149))):
        assert ground_barred.checked(s, lot) is s
    s, lot = on(UNDER["lane"])
    assert ground_barred.checked(s, lot) is not s
    monkeypatch.setattr(quadfit, "_shown_green", lambda s: False)
    assert ground_barred.checked(s, lot) is s


def test_a_straight_drive_and_a_turned_plans_keep_their_own_test(green) -> None:
    lot = _on(green.lot, steep=UNDER["driveway"])
    assert ground_barred.crosses(lot, BENT) and not ground_barred.crosses(green.lot, BENT)
    assert turned.crosses_barred(dataclasses.replace(green, lot=lot), BENT)
    assert not ground_barred.crosses_carve(lot, BENT)
    lot = _on(green.lot, carve=UNDER["driveway"])
    assert ground_barred.crosses_carve(lot, BENT) and not quadfit._drive_shown_kept(green, lot, lambda s: s, _level)


def test_a_drive_too_steep_is_not_drawn_where_a_gentler_way_may_be_left(green, monkeypatch) -> None:
    """1S1E11BC  -04800: 3.9 ft of climb by one way in, 4.9 by the squarest."""
    monkeypatch.setattr(quadfit, "_mouth_open", lambda s, lot: True)
    monkeypatch.setattr(quadfit, "_drive_ground_kept", lambda s, lot, drawn: True)
    assert quadfit._drive_shown_kept(green, green.lot, lambda s: s, _level)
    assert not quadfit._drive_shown_kept(green, green.lot, lambda s: s, lambda s, lot: True)


def test_a_routed_drive_goes_round_the_steep_ground_where_it_can(green) -> None:
    """The lane points at a side line's end: the drive is routed to the street."""
    plan = {k: v for k, v in green.drawing.items() if k != quadfit.STRIP_ROUTE_KEY}
    how = {"lines": (), "streets": ((60.0, 0.0, 100.0, 0.0),), "width_ft": 12.0}
    free = ground_barred.routed_clear(plan, _on(green.lot, lot_geom=LOT), **how)
    assert free is not None
    x = shapely.box(30, 14, 50, 20)
    lot = _on(green.lot, lot_geom=LOT, steep=x)
    round_it = ground_barred.routed_clear(plan, lot, **how)
    assert free.intersection(x).area > 2.0 >= round_it.intersection(x).area
    # No way round: the drive found without is given, and held for it.
    wall = _on(green.lot, lot_geom=LOT, steep=shapely.box(40, 0, 60, 20))
    assert ground_barred.crosses(wall, ground_barred.routed_clear(plan, wall, **how))


def test_a_clear_spot_is_looked_for_and_only_a_clear_one_taken(green, monkeypatch) -> None:
    lot = _on(green.lot, steep=UNDER["parking"])
    bad = dataclasses.replace(green, lot=lot, screened_on=lot)
    monkeypatch.setattr(drive_elsewhere, "worth_trying", lambda *a: True)
    monkeypatch.setattr(drive_elsewhere, "passes", lambda *a: True)
    clear = ground_barred.search(lambda s, lot: True, _level)
    assert clear.may(bad, lot, None) and not clear.may(green, green.lot, None)
    assert clear.passes(green, bad, green.lot, None) and not clear.passes(bad, bad, lot, None)
    # One the drive's own checks would then hold is no better.
    assert not ground_barred.search(lambda s, lot: False, _level).passes(green, bad, green.lot, None)
    asks = ground_barred.needs_clear(lambda s, lot: False, _level)
    assert asks(bad, lot) and not asks(green, green.lot)
    # The search for a straight drive takes no spot this one would hold.
    monkeypatch.setattr(drive_angles, "_wrong", lambda s, lot: False)
    assert drive_angles._passes(green, green, green.lot, None) and not drive_angles._passes(bad, green, lot, None)


def test_the_words_are_held() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert {CLOSER_LOOK_PLAN_ON_STEEP, ground_barred.FLAG} <= court_spot.SPOT_READ
    assert "too steep" in _REASON_WORDS[CLOSER_LOOK_PLAN_ON_STEEP]
    assert flag_plan.registry()[ground_barred.FLAG].severity == 4
