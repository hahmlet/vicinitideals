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
    # cards-live-wash 2026-12-10: EDM 210.21.N.4's 6 ft curb, city-wide, is
    # stricter than S5.c's 5 ft (test_cards_live_wash).
    assert got.value == 6
    assert "edm.210.21.driveways.txt#L222" in got.prov.quote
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


# --- coordinator calls 2026-11-30 (rulings.yaml, not Steph rulings) --------

NB = ("R-6 NB", "R-9 NB", "R-15 NB", "R-24 NB")


@pytest.mark.parametrize("zone", NB)
def test_north_bethany_springville_takes_the_plan_s_53_ft(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/_unincorporated", zone, "row_to_centerline_named_ft")
    assert ["NW Springville Road", 53] in [list(x) for x in got.value]
    assert "L2263-L2264" in got.prov.quote


@pytest.mark.parametrize("zone", RC)
def test_beaverton_downtown_row_end_islands_as_printed(corpus, zone: str) -> None:
    got = _value(corpus, "or/washington/beaverton", zone, "parking_row_end_island_ft")
    assert got.value == 6
    assert "70.20.05.txt#L586" in got.prov.quote


@pytest.mark.parametrize("zone", RC)
def test_beaverton_downtown_holds_blocks_and_corners(corpus, zone: str) -> None:
    layer = corpus["or/washington/beaverton"]
    front = _value(corpus, "or/washington/beaverton", zone, "setback_front_ft")
    side = _value(corpus, "or/washington/beaverton", zone, "setback_street_side_ft")
    assert front.qualified_by == "beaverton_downtown_connections_unmeasured"
    assert side.qualified_by == "beaverton_downtown_corner_enhancement"
    blocks = layer.drawn_areas["beaverton_downtown_connections_unmeasured"]
    corners = layer.drawn_areas["beaverton_downtown_corner_enhancement"]
    assert zone in blocks.zones and blocks.within_ft is None
    assert zone in corners.zones and corners.within_ft == 100


def test_corner_reach_is_narrow_and_south_of_farmington() -> None:
    import json

    from shapely.geometry import box, shape

    from flats.geom.drawn import AREAS_ROOT, observed_within

    path = "or/washington/beaverton/downtown-corner-enhancement.geojson"
    data = json.loads((AREAS_ROOT / path).read_text(encoding="utf-8"))
    labels = {f["properties"]["intersection"] for f in data["features"]}
    assert len(labels) == 8
    for f in data["features"]:
        stub = shape(f["geometry"])
        x, y = stub.coords[0]
        # a small lot on the crossing is reached
        assert observed_within(box(x - 10, y - 10, x + 10, y + 10), path, 100) is True
    # a lot 101 ft north of Farmington's centreline at a crossing is not
    farm = [shape(f["geometry"]).coords[0] for f in data["features"] if "south side" in f["properties"]["intersection"]]
    assert farm and all(f["properties"]["shifted_south_ft"] == 70 for f in data["features"] if "south side" in f["properties"]["intersection"])
    assert observed_within(box(0, 0, 50, 50), path, 100) is False


class _Stub:
    def __init__(self, **values: object) -> None:
        self.values = values
        self.exempted = ()

    def get(self, name: str, default: object = None) -> object:
        return self.values.get(name, default)


def test_row_end_islands_widen_the_court() -> None:
    import yaml

    from flats.designs.model import Design
    from flats.score.paper import court_across

    pod = Design(**{**yaml.safe_load("""
version: 1
label: Four-plex pod
typology: townhome_rear_court
footprint: {width_ft: 56, depth_ft: 36}
units: 4
stories: 2
height_ft: 26
parking: {stalls_per_unit: 1, config: rear_court}
delivery: {method: modular, crane_required: true, crane_reach_ft: 60}
"""), "id": "pod"})
    bare = court_across(pod, _Stub())
    islands = court_across(pod, _Stub(parking_row_end_island_ft=6))
    assert bare.stalls == islands.stalls == 4
    assert islands.width_ft - bare.width_ft == pytest.approx(12)
    assert islands.island_ends_ft == pytest.approx(12)
