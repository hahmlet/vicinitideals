"""Forest Grove, encoded 2026-12-09 (forest-grove-encode; HUMAN_TODO 28).

Built from parkingreform.org's copy of the Development Code (the American
Legal text through Ord. 2024-07) with Ord. 2025-02; the city's own code site
refuses automated readers (Steph 2026-12-09). Table 3-2 permits quadplexes in
every residential zone and Table 3-8 in CC; NC, the Town Center Core, the
institutional and industrial zones refuse. What is guarded: the gate per zone,
the rows as printed, the 17.8.425 buffers read off the neighbour's zone, the
historic districts, the street widths off the traced TSP map (lane
forest-grove-streets), and the map's R-10 read as R-7.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.geom.dedication import widths_unread
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

FG = "or/washington/forest-grove"
T35 = "or/washington/forest-grove/17.3/17.3.130.txt"
BUFFER = "or/washington/forest-grove/17.8/17.8.425.txt"
DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs" / FG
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
    assert "NMU" not in city.zones
    assert city.zone_rulings["NMU"].outcome == "unencodable"


def test_the_maps_r10_is_r7_since_ord_2022_01(city) -> None:
    """Ord. 2022-01 Exhibit A: "Property previously zoned R-10 is subject to
    the R-7 standards" (lane forest-grove-streets)."""
    ruling = city.zone_rulings["R-10"]
    assert "R-10" not in city.zones and ruling.outcome == "alias" and ruling.of == "R-7"
    text = (DOCS / "ord.2022-01.txt").read_text(encoding="utf-8").splitlines()
    assert text[890].strip() == "Property previously zoned R-10 is subject to the R-7 standards."
    assert "ord.2022-01.txt#L891" in ruling.note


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


def test_tct_opens_only_the_townhouse_form(city) -> None:
    """Table 3-10 permits Single Units, Attached in TCT (17.3.420 L37), each
    on its own lot (17.12.210 L181, L187): four unit lots open, one lot holds
    no row, and a historic district still closes it (lane fg-tct)."""
    allowed = city.zones["TCT"].values["quadplex_allowed"]
    assert allowed.under(()).value is False
    townhouse = allowed.under(("unit_lots",))
    assert townhouse.value is True and not townhouse.ambiguous
    assert townhouse.prov.quote == f"{FG}/17.3/17.3.420.txt#L27,L30,L37,L100"
    historic = allowed.under(("unit_lots", "forest_grove_historic_district"))
    assert historic.value is False and not historic.ambiguous
    assert historic.prov.quote.startswith(f"{FG}/17.5/17.5.220.txt")
    assert "TCT" in city.drawn_areas["historic_districts"].zones


def test_tct_holds_table_3_11_as_printed(city) -> None:
    tct = city.zones["TCT"].values
    table = f"{FG}/17.3/17.3.430.txt"
    for field, want in [("min_far", 0.5), ("max_far", 4), ("min_building_height_ft", 16),
                        ("max_height_stories", 4), ("max_density_du_per_acre", 40),
                        ("setback_front_max_ft", 15), ("min_landscaped_pct", 5),
                        ("setback_street_side_ft", 0)]:
        got = tct[field].under(())
        assert got.value == want and got.prov.quote.startswith(table), field
    # The density floor binds only on half an acre and up (footnote [7]).
    floor = tct["min_density_du_per_acre"]
    assert floor.under((), {"lot_sqft": 21_779}).exempt
    assert floor.under((), {"lot_sqft": 21_780}).value == 16.22
    assert tct["min_density_conditions_use"].under(()).value is True
    assert tct["parking_min_per_unit"].under(()).value == 0
    assert tct["parking_front_prohibited"].under(()).value is True
    assert tct["building_frontage_min_pct"].under(()).value == 75
    # Held, not taken from the table's 0: the land division's front utility
    # easement. The interior buffers are the review's to add (footnote [4],
    # "may ... as a guideline"): the printed 0, named in the review's flag
    # (COORDINATOR CALL 2026-12-13-forest-grove-tct-buffer-by-review).
    assert tct["setback_front_ft"].under(()).value == 10
    for field in ("setback_side_ft", "setback_rear_ft", "parking_lot_line_buffer_ft"):
        for active in ((), ("abuts_industrial_zone",)):
            got = tct[field].under(active)
            assert got.value == 0 and got.prov.quote.startswith(table), (field, active)
    assert "buffers" in tct["review_discretion"].under(()).prov.cite
    assert tct["min_frontage_ft"].under(()).value == 15
    assert tct["review_discretion"].under(()).value == "conditions"


def test_the_neighbour_lists_sort_every_zone_the_matrix_names(city) -> None:
    com = city.neighbours["abuts_commercial_zone"]
    ind = city.neighbours["abuts_industrial_zone"]
    assert set(com.true_for) == {"NC", "CC", "INST"}
    assert set(ind.true_for) == {"LI", "GI"}
    # The matrix names neither: a line against one stays unread.
    for code in ("NMU", "BIP"):
        assert code not in com.true_for + com.false_for
        assert code not in ind.true_for + ind.false_for


def test_street_widths_unread_off_a_quiet_street_stay_held() -> None:
    key, words = widths_unread(FG)
    assert key == "street_row_forest_grove" and "Transportation System Plan" in words


def test_the_traced_tsp_map_keeps_only_unread_lines() -> None:
    """Figure 8-1 traced (lane forest-grove-streets): every kept line is
    unread (its class ranks nothing), and the source says how it was drawn."""
    import json

    from flats.geom.street_class import CLASS_MAPS
    from flats.rules.loader import AREAS_ROOT

    spec = CLASS_MAPS["street_row_forest_grove"]
    doc = json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))
    src = doc["source"]
    assert src["drawn"] is True and src["traced_by"] and src["how"]
    assert doc["crs"]["properties"]["name"].endswith("2913")
    classes = {f["properties"]["tsp_class"] for f in doc["features"]}
    assert classes and not classes & set(spec.rank)
    # The plan's arterials and collectors are kept (so held), by name.
    names = {f["properties"]["STREETNAME"] for f in doc["features"]}
    assert {"PACIFIC", "19TH", "B", "E", "MAPLE", "OAK", "THATCHER", "DAVID HILL"} <= names
    local = (DOCS / "tsp.2014.local-default.txt").read_text(encoding="utf-8")
    assert "Any street" in local and "is considered a local street" in local


def test_a_local_curb_cut_keeps_twenty_feet_from_the_corner() -> None:
    from flats.geom.driveway_spacing import load_rules as spacing

    entry = spacing()[FG]
    # Ranked for the spacing alone since fg-holds-2 (flats/tests/test_fg_holds_2.py).
    assert entry.map == "street_class_forest_grove"
    rule, collector = entry.intersections
    assert rule.figure_ft == 20 and rule.on == frozenset({"local"}) and rule.basis == "right_of_way_line"
    # C.3's, for a collector lot among houses (FOLLOWUPS 513, test_house_drives_513.py).
    assert collector.figure_ft == 50 and collector.on == frozenset({"collector"})
    assert collector.basis == "right_of_way_line"
