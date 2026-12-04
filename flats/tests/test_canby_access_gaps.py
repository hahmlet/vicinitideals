"""Canby's two access rules the old-card lane left open (clack-gaps-1204,
2026-12-04).

* CMC 16.10.070(B)(4): "Vehicular access for residential uses shall be brought
  to within fifty (50) feet of the ground floor entrances"
  (or/clackamas/canby/cmc.16.10.070.txt#L120). Measured on the drawn plan:
  every point of the building's door faces within 50 ft of the drawn lane or
  court; short of it, or nothing drawn, YELLOW (VEHICLE_FAR_FROM_DOORS).
* CMC 16.10.070(B)(9)(g): "Public Alley 50' (1)(3)" from an intersection
  (#L255, #L273). No map holds where an alley meets a street: a lot that abuts
  an alley is held YELLOW (CLOSER_LOOK_ALLEY_DRIVEWAY).

Neither is ever RED.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("shapely")

from flats.ingest.quadfit import doors_far_from_vehicle  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import (  # noqa: E402
    CLOSER_LOOK_ALLEY_DRIVEWAY,
    VEHICLE_FAR_FROM_DOORS,
)
from flats.tests.test_quadfit_bridge import corpus  # noqa: E402,F401  (fixture)
from flats.tests.test_round2_rulings import DESIGN, facts, rules, run  # noqa: E402

pytestmark = pytest.mark.unit

CANBY = "or/clackamas/canby"


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


@pytest.mark.parametrize("zone", ["R-1", "R-1.5", "R-2"])
def test_canby_holds_both_rules_as_printed(corpus, zone) -> None:  # noqa: F811
    plain = corpus.resolve(CANBY, zone)
    assert plain.get("vehicle_access_to_entrance_max_ft") == 50
    assert plain.get("alley_driveway_intersection_min_ft") is None
    assert corpus.resolve(CANBY, zone, ("unit_lots",)).get("vehicle_access_to_entrance_max_ft") == 50
    on_alley = corpus.resolve(CANBY, zone, ("abuts_alley",))
    assert on_alley.get("alley_driveway_intersection_min_ft") == 50
    assert "abuts_alley" in plain.gate_levers


# --- the doors, measured on the drawing ------------------------------------


def _ring(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def _plan(drawing, reach=50):
    return SimpleNamespace(
        rules=rules(vehicle_access_to_entrance_max_ft=reach), drawing=drawing, design=DESIGN
    )


W = float(DESIGN.footprint.width_ft)
D = float(DESIGN.footprint.depth_ft)


def test_a_court_behind_the_whole_building_is_near_every_door() -> None:
    # Building at the street end, lane down its west side, court the width
    # of the building right behind it.
    drawing = {
        "fits": True,
        "building": _ring(12, 20, 12 + W, 20 + D),
        "lane": _ring(0, 0, 12, 20 + D + 30),
        "court": _ring(0, 20 + D, 12 + W, 20 + D + 30),
    }
    assert not doors_far_from_vehicle(_plan(drawing))


def test_a_court_at_one_end_leaves_the_far_doors_out_of_reach() -> None:
    # Court only behind the lane: the far end of the front wall is about
    # sqrt(D^2 + W^2) away.
    drawing = {
        "fits": True,
        "building": _ring(12, 20, 12 + W, 20 + D),
        "lane": _ring(0, 0, 12, 20 + D + 30),
        "court": _ring(0, 20 + D, 12, 20 + D + 30),
    }
    assert (D**2 + W**2) ** 0.5 > 50
    assert doors_far_from_vehicle(_plan(drawing))
    # A code that asks less is not held.
    assert not doors_far_from_vehicle(_plan(drawing, reach=200))


def test_nothing_drawn_is_held_and_no_rule_is_not() -> None:
    assert doors_far_from_vehicle(_plan(None))
    assert doors_far_from_vehicle(_plan({"fits": False}))
    assert doors_far_from_vehicle(_plan({"fits": True, "building": _ring(0, 0, W, D)}))
    free = SimpleNamespace(rules=rules(), drawing=None, design=DESIGN)
    assert not doors_far_from_vehicle(free)


# --- the screen --------------------------------------------------------------


def test_doors_out_of_reach_hold_the_lot_yellow_never_red() -> None:
    plain = run(facts(), rules(vehicle_access_to_entrance_max_ft=50))
    assert plain.colour is Colour.green
    got = run(facts(doors_far_from_vehicle=True), rules(vehicle_access_to_entrance_max_ft=50))
    assert got.colour is Colour.yellow
    assert VEHICLE_FAR_FROM_DOORS in got.reasons
    assert "ACCESS-VEHICLE-TO-DOORS" in codes(got)


def test_an_alley_lot_is_held_yellow_and_a_lot_on_none_is_untouched() -> None:
    got = run(facts(), rules(alley_driveway_intersection_min_ft=50))
    assert got.colour is Colour.yellow
    assert CLOSER_LOOK_ALLEY_DRIVEWAY in got.reasons
    assert "ALLEY-DRIVEWAY-INTERSECTION" in codes(got)
    plain = run(facts(), rules())
    assert plain.colour is Colour.green and "ALLEY-DRIVEWAY-INTERSECTION" not in codes(plain)
