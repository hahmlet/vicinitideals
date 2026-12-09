"""Forest Grove, encoded 2026-12-09 (forest-grove-encode; HUMAN_TODO 28).

Built from parkingreform.org's copy of the Development Code (the American
Legal text through Ord. 2024-07) with Ord. 2025-02; the city's own code site
refuses automated readers (Steph 2026-12-09). Table 3-2 permits quadplexes in
every residential zone and Table 3-8 in CC; NC, the Town Center Core, the
institutional and industrial zones refuse. What is guarded: the gate per zone,
the rows as printed, the 17.8.425 buffers read off the neighbour's zone, the
historic districts, and the street-width hold (the TSP is not held).
"""

from __future__ import annotations

import pytest

from flats.geom.dedication import widths_unread
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

FG = "or/washington/forest-grove"
T35 = "or/washington/forest-grove/17.3/17.3.130.txt"
BUFFER = "or/washington/forest-grove/17.8/17.8.425.txt"
RESIDENTIAL = ("SR", "R-7", "R-5", "RM")


@pytest.fixture(scope="module")
def city():
    return load_rules()[FG]


@pytest.mark.parametrize(
    ("zone", "allowed"),
    [("SR", True), ("R-7", True), ("R-5", True), ("RM", True), ("RH", True), ("CC", True),
     ("NC", False), ("TCC", False), ("TCT", False), ("INST", False), ("LI", False), ("GI", False), ("BIP", False)],
)
def test_each_zone_opens_or_refuses_as_the_use_tables_say(city, zone, allowed) -> None:
    got = city.zones[zone].values["quadplex_allowed"].under(())
    assert not got.ambiguous and bool(got.value) is allowed, zone
    assert got.prov.quote.startswith(f"{FG}/17.3/"), zone


@pytest.mark.parametrize("zone", ["SR", "R-7", "R-5", "RM", "RH", "CC"])
def test_a_historic_district_closes_every_admitting_zone(city, zone) -> None:
    got = city.zones[zone].values["quadplex_allowed"].under(("forest_grove_historic_district",))
    assert got.value is False and got.prov.quote.startswith(f"{FG}/17.5/17.5.220.txt")


def test_the_map_codes_with_no_standards_are_held_not_guessed(city) -> None:
    for code in ("NMU", "R-10"):
        assert code not in city.zones
        assert city.zone_rulings[code].outcome == "unencodable", code


@pytest.mark.parametrize(
    ("zone", "field", "want"),
    [
        ("R-7", "min_lot_sqft", 7000), ("R-7", "min_lot_width_ft", 50), ("R-7", "min_lot_depth_ft", 75),
        ("R-5", "min_lot_sqft", 7000), ("R-5", "min_lot_width_ft", 34), ("R-5", "min_lot_depth_ft", 60),
        ("RM", "min_lot_depth_ft", 70), ("RH", "max_height_ft", 45), ("R-7", "max_height_ft", 35),
        ("R-7", "setback_front_ft", 12), ("R-7", "setback_rear_ft", 10),
    ],
)
def test_the_residential_rows_hold_as_printed(city, zone, field, want) -> None:
    got = city.zones[zone].values[field].under(())
    assert not got.ambiguous and got.value == want, (zone, field)
    assert got.prov.quote.startswith(T35), (zone, field)


@pytest.mark.parametrize("zone", RESIDENTIAL)
def test_the_side_yard_is_the_buffer_the_neighbour_zone_asks(city, zone) -> None:
    """Table 8-2 and 8-3, capped by OAR 660-046-0220(2)(c) at what a detached
    house owes: 6 ft held (beside five or more units), 10 beside a commercial
    or institutional zone, 25 beside an industrial one."""
    side = city.zones[zone].values["setback_side_ft"]
    assert side.under(()).value == 6
    assert side.under(("abuts_commercial_zone",)).value == 10
    assert side.under(("abuts_industrial_zone",)).value == 25
    both = side.under(("abuts_commercial_zone", "abuts_industrial_zone"))
    assert both.value == 25 and not both.ambiguous
    assert side.under(()).prov.quote.startswith(BUFFER)
    assert city.zones[zone].values["setback_rear_ft"].under(("abuts_industrial_zone",)).value == 25


def test_cc_holds_its_density_band_and_its_buffer(city) -> None:
    cc = city.zones["CC"].values
    assert cc["min_density_du_per_acre"].under(()).value == 16.22
    assert cc["max_density_du_per_acre"].under(()).value == 30
    assert cc["setback_front_max_ft"].under(()).value == 30
    assert cc["setback_side_ft"].under(()).value == 10
    assert cc["setback_side_ft"].under(("abuts_industrial_zone",)).value == 25
    assert cc["parking_lot_line_buffer_binds"].under(()).value is True


def test_the_neighbour_lists_sort_every_zone_the_matrix_names(city) -> None:
    com = city.neighbours["abuts_commercial_zone"]
    ind = city.neighbours["abuts_industrial_zone"]
    assert set(com.true_for) == {"NC", "CC", "INST"}
    assert set(ind.true_for) == {"LI", "GI"}
    # The matrix names neither: a line against one stays unread.
    for code in ("NMU", "BIP"):
        assert code not in com.true_for + com.false_for
        assert code not in ind.true_for + ind.false_for


def test_street_widths_are_held_unread_until_the_tsp_is() -> None:
    key, words = widths_unread(FG)
    assert key == "street_row_forest_grove" and "Transportation System Plan" in words
