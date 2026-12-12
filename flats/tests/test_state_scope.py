"""Where the state's middle-housing reliefs reach (lane state-gaps, 2026-12-08).

Two boundaries, both in the rule's own words, kept by the resolver:

* Large Cities only. OAR 660-046-0220(2)(b) opens "If a Large City applies
  density maximums"; a middle housing land division is one "allowed under ORS
  197A.420 (2) or (3)" (92.031(1)), and (3) asks a Medium City for a duplex
  alone. Canby, Sandy and Estacada are not Large Cities, nor are Johnson City,
  Rivergrove and Maywood Park (1,000 people or fewer inside Metro).
* Zoned for residential use. OAR 660-046-0010(2) lets a city off the division
  for land "not zoned for residential use" and for residential zones that
  allow no detached house, so a zone marked ``residential_use: false`` keeps
  its own numbers.
"""

from __future__ import annotations

import pytest

from flats.rules.loader import _parse_residential_use, load_rules
from flats.rules.resolver import RuleSet

STATE_RELIEFS = (
    "land_division_parent_standards",
    "max_density_du_per_acre",
    "parking_min_per_unit",
    "driveway_units_per_approach",
)
DENSITY = "max_density_du_per_acre"
SPLIT = "land_division_parent_standards"


@pytest.fixture(scope="module")
def layers():
    return load_rules()


@pytest.fixture(scope="module")
def rules(layers) -> RuleSet:
    return RuleSet(layers)


def _state(layers):
    return next(layer for layer in layers.values() if layer.kind == "state")


@pytest.mark.parametrize("name", STATE_RELIEFS)
def test_every_state_relief_is_scoped_to_large_cities_and_residential_zones(layers, name) -> None:
    value = _state(layers).defaults[name]
    assert value.large_city_only and value.residential_use_only


@pytest.mark.parametrize(
    "layer", ["or/clackamas/johnson-city", "or/clackamas/rivergrove", "or/multnomah/maywood-park"]
)
def test_the_three_small_metro_cities_are_not_large_cities(layers, layer) -> None:
    assert layers[layer].large_city is False


@pytest.mark.parametrize("layer", ["or/clackamas/canby", "or/clackamas/sandy", "or/clackamas/estacada"])
def test_no_state_parent_lot_reading_outside_a_large_city(layers, rules, layer) -> None:
    assert layers[layer].large_city is False
    for zone in layers[layer].zones:
        for conditions in ((), ("unit_lots",)):
            got = rules.resolve(layer, zone, conditions=conditions)
            assert got.values.get(SPLIT) is None, (layer, zone, conditions)


def test_canby_keeps_its_13_an_acre_on_the_one_lot_plan(rules) -> None:
    """Steph's 2026-12-07 townhouse ruling rests on Canby's text, not the state."""
    got = rules.resolve("or/clackamas/canby", "R-1.5", conditions=("judgement_review",))
    assert DENSITY not in got.exempted
    assert got.values[DENSITY].value == 13
    assert got.values[DENSITY].layer == "or/clackamas/canby"


@pytest.mark.parametrize(("zone", "ceiling"), [("R-2", 14), ("R-3", 20)])
def test_sandy_keeps_its_ceilings(rules, zone, ceiling) -> None:
    got = rules.resolve("or/clackamas/sandy", zone)
    assert DENSITY not in got.exempted and got.values[DENSITY].value == ceiling


def test_a_large_city_residential_zone_still_gets_the_relief(rules) -> None:
    got = rules.resolve("or/clackamas/gladstone", "R7.2")
    assert DENSITY in got.exempted and got.values[SPLIT].value is True


@pytest.mark.parametrize(
    ("layer", "zone", "ceiling"),
    [
        ("or/multnomah/portland", "CR", 17.424),
        ("or/multnomah/gresham", "CMU", 24),
        ("or/washington/tigard", "MU-CBD", 50),
        ("or/washington/hillsboro", "MR-2", 21.25),  # (b): no new detached house
        ("or/clackamas/oregon-city", "R-2", 21.8),  # (b)
    ],
)
def test_a_zone_outside_the_division_keeps_its_own_density(layers, rules, layer, zone, ceiling) -> None:
    assert layers[layer].zones[zone].residential_use is False
    got = rules.resolve(layer, zone)
    assert DENSITY not in got.exempted and got.values[DENSITY].value == ceiling
    assert got.values.get(SPLIT) is None


def test_oregon_city_commercial_keeps_two_units_per_approach(rules) -> None:
    got = rules.resolve("or/clackamas/oregon-city", "MUC-1")
    assert got.values["driveway_units_per_approach"].value == 2


def test_the_zone_flag_is_true_false_or_absent() -> None:
    problems: list[str] = []
    assert _parse_residential_use(None, "z", problems) is None
    assert _parse_residential_use(False, "z", problems) is False
    assert not problems
    assert _parse_residential_use("no", "z", problems) is None
    assert problems
