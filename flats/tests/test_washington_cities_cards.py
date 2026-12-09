"""Washington cities open cards (coverage wave 2, lane L4, 2026-12-09).

- **Cornelius CMU** had no dimensional standard encoded. 18.60.050 prints
  them all: no minimum lot, front 0 to 10 ft, side 0 (10 ft street-side
  maximum), rear 0, 40 ft and three storeys, a 16 ft floor. 18.60.060 (A)'s
  zero maximum front setback is held as a frontage band of 0 on every street.
- **Beaverton**: 60.05.15.2.A puts a 12 inch parapet on every roof under
  4:12 in the zones 60.05 reaches a quadplex in. Held as YELLOW with
  ROOF-CORNICE (coordinator call 2026-12-09-beaverton-parapet-yellow).
  Downtown is exempt from 60.05 (70.05.15.7) and RMA/RMB/RMC/CM-RM reach a
  plex through 60.05.60, not 60.05.15.
- **Tigard TMU**: 18.660.090 widens the Triangle's local and neighbourhood
  routes to 76 ft and 72nd Avenue to 104 ft (Figure 18.660.10).
"""

from __future__ import annotations

import pytest

from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

CORNELIUS = "or/washington/cornelius"
BEAVERTON = "or/washington/beaverton"
TIGARD = "or/washington/tigard"

PARAPET_ZONES = [
    "MR", "CM-MR", "CM-HDR", "CM-CS", "NS", "CS", "CC", "GC",
    "RC-E", "TC-MU", "TC-HDR", "SC-MU", "SC-HDR", "SC-S",
]


@pytest.fixture(scope="module")
def rules() -> RuleSet:
    return RuleSet(load_rules())


def test_cornelius_cmu_holds_the_printed_dimensions(rules) -> None:
    got = rules.resolve(CORNELIUS, "CMU")
    assert got.get("min_lot_sqft") is None  # exempt: no minimum lot
    assert got.get("setback_front_ft") == 0
    assert got.get("setback_front_max_ft") == 10
    assert got.get("setback_side_ft") == 0
    assert got.get("setback_street_side_max_ft") == 10
    assert got.get("setback_rear_ft") == 0
    assert got.get("max_height_ft") == 40
    assert got.get("max_height_stories") == 3
    assert got.get("min_building_height_ft") == 16
    # 18.60.060 (A): the building sits at the line along the frontage.
    assert got.get("building_frontage_band_ft") == 0
    assert got.get("building_frontage_min_pct") == 100


def test_cornelius_cmu_card_is_marked_encoded() -> None:
    import yaml

    from flats.rules.loader import CONFIG_ROOT

    doc = yaml.safe_load(
        (CONFIG_ROOT / CORNELIUS).with_suffix(".yaml").read_text(encoding="utf-8")
    )
    card = doc["readings"]["18.60.050.txt#18.60.050"]
    assert card["outcome"] == "applies"
    assert "ENCODED 2026-12-09" in card["note"]


@pytest.mark.parametrize("zone", PARAPET_ZONES)
def test_beaverton_parapet_zones_hold_twelve_inches(rules, zone) -> None:
    assert rules.resolve(BEAVERTON, zone).get("flat_roof_cornice_min_in") == 12


@pytest.mark.parametrize("zone", ["RMA", "RMB", "RMC", "CM-RM", "RC-DT", "RC-OT", "RC-MU", "RC-BC"])
def test_beaverton_zones_60_05_15_does_not_reach_carry_none(rules, zone) -> None:
    assert rules.resolve(BEAVERTON, zone).get("flat_roof_cornice_min_in") is None


def test_tigard_triangle_streets_are_wider(rules) -> None:
    got = rules.resolve(TIGARD, "TMU")
    assert got.get("row_to_centerline_stated_as_width") is True
    assert got.get("row_to_centerline_local_ft") == 76
    assert got.get("row_to_centerline_neighborhood_route_ft") == 76
    assert got.get("row_to_centerline_named_ft") == [["72nd Avenue", 104]]
    # Collector and arterial keep the citywide widths (wider than the Triangle's).
    assert got.get("row_to_centerline_collector_ft") == 96
