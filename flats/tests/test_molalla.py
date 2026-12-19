"""Molalla, encoded 2026-12-09 (molalla-encode; FOLLOWUPS 53(b), HUMAN_TODO 29).

The last unscreened Clackamas city. MDC 17-2.2.030 (Table 17-2.2.030) permits
multi-family housing in R-2 and R-3 only; R-1 holds the townhome conditional
path on 25 ft lots, R-5 requires a front porch, and the commercial, industrial
and public zones bar it. What is guarded: the gate per zone, the R-2 and R-3
rows as printed, the street-width hold (the TSP is not held), and the flag-lot
entry.
"""

from __future__ import annotations

import pytest
import yaml

from flats.geom.dedication import widths_unread
from flats.rules.loader import CONFIG_ROOT, load_rules

pytestmark = pytest.mark.unit

MOL = "or/clackamas/molalla"
TABLE = "or/clackamas/molalla/17-2.2/17-2.2.040.txt"


@pytest.fixture(scope="module")
def city():
    return load_rules()[MOL]


@pytest.mark.parametrize(
    ("zone", "allowed"),
    [("R-2", True), ("R-3", True), ("R-1", False), ("R-5", False), ("C-1", False),
     ("C-2", False), ("M-1", False), ("M-2", False), ("PSP", False)],
)
def test_each_zone_opens_or_refuses_as_the_use_table_says(city, zone, allowed) -> None:
    got = city.zones[zone].values["quadplex_allowed"].under(())
    assert not got.ambiguous and bool(got.value) is allowed, zone
    assert got.prov.quote.startswith("or/clackamas/molalla/"), zone


@pytest.mark.parametrize(
    ("zone", "field", "want"),
    [
        ("R-2", "max_height_ft", 40), ("R-3", "max_height_ft", 45),
        ("R-2", "setback_rear_ft", 15), ("R-3", "setback_rear_ft", 15),
        ("R-2", "setback_front_ft", 10), ("R-3", "setback_front_ft", 10),
        ("R-2", "min_lot_width_ft", 80), ("R-3", "min_lot_width_ft", 80),
    ],
)
def test_r2_and_r3_hold_the_rows_as_printed(city, zone, field, want) -> None:
    got = city.zones[zone].values[field].under(())
    assert not got.ambiguous and got.value == want, (zone, field)
    assert got.prov.quote.startswith(TABLE), (zone, field)


def test_street_widths_are_read_by_class_and_an_unread_line_is_held(city) -> None:
    """Lane molalla-streets (2026-12-17): TSP Table 14 / PWDS Table 2.1 by
    class; an arterial or unclassed line takes the widest and is held."""
    key, words = widths_unread(MOL)
    assert key == "street_row_molalla" and "Transportation System Plan" in words
    rows = city.defaults["row_to_centerline_every_street_width_by_class"].under(()).value
    assert [tuple(r) for r in rows] == [
        ("Major Collector", 60), ("Major Collector (Molalla Forest Road)", 60),
        ("Minor Collector/Neighborhood Route", 50), ("Local Street", 50),
    ]
    widest = city.defaults["row_to_centerline_every_street_width_ft"].under(())
    assert widest.value == 68 and widest.prov.quote.startswith("or/clackamas/molalla/tsp.2018.txt#")


def test_the_drive_is_the_multifamily_width(city) -> None:
    for field in ("driveway_min_width_two_way_ft", "driveway_min_width_one_way_ft"):
        got = city.defaults[field].under(())
        assert got.value == 24, field
        assert got.prov.quote == "or/clackamas/molalla/tsp.2018.txt#L2389-L2394", field


def test_the_maximum_density_comes_off_the_road_strip(city) -> None:
    for zone in ("R-2", "R-3"):
        net = city.zones[zone].values["max_density_du_per_acre"].net_area
        assert net is not None and net.less == ("road_strip",), zone
        # The floor stays on the whole lot, the stricter reading.
        assert city.zones[zone].values["min_density_du_per_acre"].net_area.less == (), zone


def test_the_flag_lot_entry_holds_both_widths() -> None:
    held = yaml.safe_load((CONFIG_ROOT.parent / "flag_lot.yaml").read_text(encoding="utf-8"))
    (entry,) = [places[MOL] for places in held.values() if isinstance(places, dict) and MOL in places]
    assert entry["fact"] == "flag_lot_by_code"
    assert entry["min_lot_width_ft"][0]["zones"] == {"R-2": 80, "R-3": 80}


def test_the_county_zones_inside_the_city_are_pockets(city) -> None:
    for zone in ("EFU", "RRFF5"):
        assert zone not in city.zones or not city.zones[zone].values
