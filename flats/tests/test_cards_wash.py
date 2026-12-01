"""cards-wash (FOLLOWUPS 240 follow-on, 2026-11-30): standards found on the
older unread lines of the Washington County reading cards, held as printed.

- Beaverton Downtown (RC-BC, RC-OT, RC-MU, RC-DT): Table 70.20.05.7.A S5.c
  keeps surface parking 5 ft off every property line and S9 a 10 ft
  landscape-only buffer beside residentially zoned property; Table
  70.20.10.4.A S5.b/S6 glaze every residential facade, so each wall must
  stand where windows are allowed.
- King City Kingston Terrace: 16.114.120 H.3's 5 ft walkway.
- Washington County TO townhouse path: 431-6.1 B(2), parking 5 ft from the
  building's primary facades; North Bethany R-9 NB and R-24 NB: 407-1.3,
  25 percent of the buildable land landscaped.
"""

from __future__ import annotations

import pytest

from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

RC = ("RC-BC", "RC-OT", "RC-MU", "RC-DT")
KT = ("KTTC", "KTBB", "KTC", "KTRC")
TO = ("TO:R24-40", "TO:R40-80", "TO:BUS")


@pytest.fixture(scope="module")
def corpus():
    return load_rules()


def _value(corpus, layer: str, zone: str, field: str):
    got = corpus[layer].zones[zone].values.get(field)
    assert got is not None, f"{layer} {zone} holds no {field}"
    return got


@pytest.mark.parametrize("zone", RC)
def test_beaverton_downtown_parking_strip_and_residential_buffer(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/beaverton", zone, "parking_lot_line_buffer_ft")
    assert got.value == 5
    assert "70.20.05.txt#" in got.prov.quote
    assert [(v.when, v.value) for v in got.variants] == [(("abuts_residential_zone",), 10)]


@pytest.mark.parametrize("zone", RC)
def test_beaverton_downtown_glazes_every_residential_facade(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/beaverton", zone, "facade_glass_other_pct")
    assert got.value == 25
    assert "70.20.10.txt#" in got.prov.quote


@pytest.mark.parametrize("zone", KT)
def test_kingston_terrace_walkway_beside_the_drive(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/king-city", zone, "driveway_walkway_ft")
    assert got.value == 5
    assert "16.114.120.txt#L318" in got.prov.quote


@pytest.mark.parametrize("zone", TO)
def test_washington_county_to_parking_off_the_facade(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/_unincorporated", zone, "parking_building_buffer_ft")
    assert got.value == 5


@pytest.mark.parametrize("zone", ("R-9 NB", "R-24 NB"))
def test_north_bethany_attached_units_landscape_share(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/_unincorporated", zone, "min_landscaped_pct")
    assert got.value == 25
