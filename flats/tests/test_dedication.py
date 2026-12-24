"""Road land a lot gives up, or the extra yard it keeps, to reach a distance
from the street's centre line (flats/geom/dedication.py).

Washington County CDC 302-2.14 C(1) and its twins (25 / 30 / 37 / 45 ft by
county class), Sherwood 16.106.030 D (26 / 32 / 32 / 37 / 61 ft by city
class), King City 16.80.060 A (33 / 30 ft on named streets, 25 elsewhere),
Oregon City Table 16.12.016 (half the widest right-of-way of the class, or of
the row the zones on both sides stand in for, FOLLOWUPS 82) and
Milwaukie Table 19.501.2.A (25 / 30 / 40 ft on named streets) and Tigard
18.210.030.A.1 (half the widest right-of-way of Table 18.910.1 by TSP class,
FOLLOWUPS 81). These tests pin
each city's distance, what is assumed when nothing can be read, that the
strip comes off the envelope like a setback, and that every layer one of these
rules reaches is measured. Geometry sits at real Oregon State Plane North
coordinates (feet), where the bridge's lots do.
"""

from __future__ import annotations

import dataclasses
import json
import pathlib

import pytest
import shapely
from shapely.geometry import LineString

from flats.geom import dedication
from flats.geom.corridor import Lines
from flats.geom.edges import EdgeClass
from flats.geom.street_class import CLASS_MAPS, PRIVATE_RANK, ClassMap
from flats.ingest.quadfit import (
    ROAD_ZONE_STANDIN,
    dedicated,
    envelope_for,
    lot_from_row,
    observed_widening,
    road_standin,
    screen_lot,
)
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

pytestmark = pytest.mark.unit

WASHCO = "or/washington/_unincorporated"
SHERWOOD = "or/washington/sherwood"
KING_CITY = "or/washington/king-city"
OREGON_CITY = "or/clackamas/oregon-city"
MILWAUKIE = "or/clackamas/milwaukie"
TIGARD = "or/washington/tigard"
HILLSBORO = "or/washington/hillsboro"
WEST_LINN = "or/clackamas/west-linn"
CLACKAMAS = "or/clackamas/_unincorporated"
GRESHAM = "or/multnomah/gresham"
# A lot in unincorporated Washington County near Bull Mountain.
X0, Y0 = 7_620_000.0, 650_000.0
FRONT = [X0, Y0, X0 + 50, Y0, "F"]
EDGES = [
    FRONT,
    [X0 + 50, Y0, X0 + 50, Y0 + 100, "S"],
    [X0 + 50, Y0 + 100, X0, Y0 + 100, "R"],
    [X0, Y0 + 100, X0, Y0, "S"],
]


@pytest.fixture(scope="module")
def layers():
    return load_rules()


@pytest.fixture(scope="module")
def rules(layers):
    return RuleSet(layers)


def road(half: float | None, public: bool = True, names=None, classes=None) -> list[object]:
    return [*dedication.key(*FRONT[:4]), half, public, names, classes or {}]


def row(half: float | None, washington: str | None, public: bool = True, names=None, classes=None) -> dict[str, object]:
    got = {"street_class_washington": washington} if classes is None else classes
    return {
        "TLID": "2S109AA  -01200",
        "jurisdiction": "washington_unincorporated",
        "zone": "R6",
        "tier": "A",
        "area_sqft": 5000.0,
        "frontage_ft": 50.0,
        "lot_width_ft": 50.0,
        "lot_depth_ft": 100.0,
        "edges_json": json.dumps(EDGES),
        "front_bearings_json": "[0.0]",
        "fronts_cul_de_sac": False,
        "split_zone": False,
        "wkb": shapely.to_wkb(shapely.box(X0 + 5, Y0 + 10, X0 + 45, Y0 + 95)),
        "lot_wkb": shapely.to_wkb(shapely.box(X0, Y0, X0 + 50, Y0 + 100)),
        "road_widths_json": json.dumps([road(half, public, names, got)]),
    }


def quiet_local_roads(edges: list, half_ft: float = 45.0) -> str:
    """``road_widths_json`` for a fixture lot whose every street line ("F")
    is a public street Metro and OpenStreetMap both call local, ``half_ft``
    from its centre line: Gladstone's and Sandy's class read (rank 0 on
    ``street_row_gladstone`` and ``street_row_sandy``, their traced TSP
    figures, FOLLOWUPS 263 D9; lane dedicate-sandy-glad 5f324345e), on a
    street already as wide as any row their TSPs print, so nothing is
    dedicated. For tests not about the dedication."""
    return json.dumps([
        [*dedication.key(*e[:4]), half_ft, True, None, {"street_row_gladstone": 0, "street_row_sandy": 0}]
        for e in edges
        if e[4] == "F"
    ])


class _TableOnly:
    """A zone's resolution with the every-street width hidden: what its
    street-name table reads on its own (Milwaukie 19.501.2.A without the
    19.708 full-width dedication that is deeper than every row of it)."""

    def __init__(self, res) -> None:
        self._res = res

    def get(self, field, *args):
        if field in (
            dedication.EVERY_STREET_WIDTH_FIELD, dedication.EVERY_STREET_BY_CLASS_FIELD,
            dedication.COUNTY_FACILITY_FIELD,
        ):
            return None
        return self._res.get(field, *args)

    def __getattr__(self, name):
        return getattr(self._res, name)


def strip(
    rules, layer: str, zone: str, half: float | None, names=None, classes=None, public: bool = True,
    table_only: bool = False,
) -> float:
    """The strip the lot's front line gives up under ``layer``'s ``zone``
    (on no Milwaukie county road unless ``classes`` reads one)."""
    lot = lot_from_row(row(half, None, public, names, {"street_route_milwaukie_county": "", **(classes or {})}))
    res = rules.resolve(layer, zone)
    out = dedicated(lot.edges, _TableOnly(res) if table_only else res)
    (front,) = [e for e in out.edges if e.cls is EdgeClass.front]
    return front.dedication_ft


def sqft(rules, half: float | None, washington: str | None, public: bool = True) -> float:
    lot = lot_from_row(row(half, washington, public))
    env = envelope_for(lot, rules.resolve(WASHCO, "R-6"))
    assert env.source == "flats"
    return env.sqft


def side_span(rules) -> float:
    lot = lot_from_row(row(25.0, "local"))
    return 50.0 - 2 * envelope_for(lot, rules.resolve(WASHCO, "R-6")).setbacks.side_ft


# --- the arithmetic -------------------------------------------------------


def test_the_depth_is_the_shortfall_and_never_below_zero() -> None:
    assert dedication.depth_ft(25.0, 20.5) == pytest.approx(4.5)
    assert dedication.depth_ft(25.0, 25.0) == 0.0
    assert dedication.depth_ft(25.0, 31.0) == 0.0


def test_an_unmeasured_line_gives_up_the_whole_distance() -> None:
    assert dedication.depth_ft(30.0, None) == 30.0


def test_a_street_name_reads_the_same_in_the_code_and_in_metros_file() -> None:
    assert dedication.street_key("Johnson Creek Boulevard") == dedication.street_key("SE JOHNSON CREEK BLVD")
    assert dedication.street_key("131st Avenue") == dedication.street_key("SW 131ST AVE")
    assert dedication.street_key("Harrison Street (Milwaukie Expressway to 44th Ave.)") == "HARRISON ST"
    assert dedication.street_key("Royalty Parkway") == dedication.street_key("SW ROYALTY PKWY")
    assert dedication.street_key("Pacific Highway") == dedication.street_key("SW PACIFIC HWY")


# --- Washington County (CDC 302-2.14 C(1)) ---------------------------------


@pytest.mark.parametrize(
    ("name", "bucket", "centreline_ft", "due"),
    [
        # 1S201CC12500: Neighborhood Route, centreline 26.4 ft off -> 3.6 ft due.
        ("1S201CC12500", "neighborhood_route", 26.4, 3.6),
        # 1N120AD09600: local streets, 42 ft and 46 ft wide, the centreline midway.
        ("1N120AD09600 front", "local", 21.0, 4.0),
        ("1N120AD09600 side", "local", 23.0, 2.0),
        # The nine sample lots that were right stay right.
        ("lot 5", "neighborhood_route", 24.7, 5.3),
        ("lot 7", "neighborhood_route", 24.0, 6.0),
        ("lot 9", "neighborhood_route", 25.0, 5.0),
        ("lot 11", "neighborhood_route", 26.7, 3.3),
        ("lot 8, a collector already 37.6 ft out", "collector", 37.6, 0.0),
    ],
)
def test_the_washington_county_sample_lots_give_up_what_the_code_asks(rules, name, bucket, centreline_ft, due) -> None:
    got = strip(rules, WASHCO, "R-6", centreline_ft, classes={"street_class_washington": bucket})
    assert got == pytest.approx(due, abs=0.05), name


def test_washington_county_reads_its_four_classes_and_an_unread_one_is_an_arterial(rules) -> None:
    def at(bucket):
        return strip(rules, WASHCO, "R-6", 0.0, classes={"street_class_washington": bucket})

    assert [at(b) for b in ("local", "neighborhood_route", "collector", "arterial")] == [25, 30, 37, 45]
    assert at(None) == 45
    # A line no county map read at all (the map missing from the snapshot).
    assert strip(rules, WASHCO, "R-6", 0.0, classes={}) == 45


def test_every_middle_housing_district_states_the_four_distances(rules) -> None:
    names = [dedication.CLASS_FIELDS[c] for c in ("local", "neighborhood_route", "collector", "arterial")]
    for zone in ("R-5", "R-6", "R-9", "R-15", "R-24", "R-25+", "R-6 NB", "R-9 NB", "R-15 NB", "TO:R9-12", "TO:R12-18", "TO:R18-24"):
        got = rules.resolve(WASHCO, zone)
        assert [got.get(n) for n in names] == [25, 30, 37, 45], zone
        assert got.get(dedication.CLASS_BY_FIELD) == "washington_county", zone


def test_a_narrow_local_road_loses_the_strip(rules) -> None:
    full = sqft(rules, 25.0, "local")
    narrow = sqft(rules, 20.5, "local")
    assert full - narrow == pytest.approx(4.5 * side_span(rules))


def test_a_full_width_road_loses_nothing(rules) -> None:
    assert sqft(rules, 25.0, "local") == pytest.approx(sqft(rules, 40.0, "local"))


def test_an_unmeasured_road_takes_the_worst_case(rules) -> None:
    assert sqft(rules, 25.0, "local") - sqft(rules, None, "local") == pytest.approx(25.0 * side_span(rules))


def test_an_unread_class_takes_the_deepest_distance(rules) -> None:
    assert sqft(rules, 25.0, "local") - sqft(rules, 25.0, None) == pytest.approx(20.0 * side_span(rules))


def test_a_private_road_gives_up_nothing(rules) -> None:
    assert sqft(rules, None, None, public=False) == pytest.approx(sqft(rules, 40.0, "local"))


def test_a_code_without_the_distances_is_untouched(rules) -> None:
    lot = lot_from_row(row(20.0, "local"))
    for layer, zone in (("or/multnomah/portland", "CM2"), ("or/washington/beaverton", "RMA")):
        assert dedicated(lot.edges, rules.resolve(layer, zone)) is lot.edges, layer


# --- Sherwood (16.106.030 D) -----------------------------------------------


def test_sherwood_adds_its_class_distances(rules) -> None:
    def at(bucket, half=20.0):
        return strip(rules, SHERWOOD, "MDRL", half, classes={"street_class_sherwood": bucket})

    assert [at(b) for b in ("local", "neighborhood_route", "collector", "arterial", "principal_arterial")] == [
        6,
        12,
        12,
        17,
        41,
    ]
    assert at("local", 30.0) == 0.0


def test_sherwood_reads_its_own_map_not_the_countys(rules) -> None:
    # The county map calls it a collector; Sherwood's own map is what 16.106 reads.
    got = strip(
        rules,
        SHERWOOD,
        "MDRL",
        20.0,
        classes={"street_class_washington": "collector", "street_class_sherwood": "local"},
    )
    assert got == 6.0


def test_sherwood_unranked_takes_the_99w_distance(rules) -> None:
    assert strip(rules, SHERWOOD, "MDRL", 20.0, classes={"street_class_sherwood": None}) == 41.0
    assert strip(rules, SHERWOOD, "MDRL", None, classes={"street_class_sherwood": "local"}) == 26.0


def test_sherwoods_adopted_figure_ranks_the_dedication() -> None:
    spec = CLASS_MAPS["street_class_sherwood"]
    assert spec.traced == "or/washington/sherwood/street-class.geojson"
    assert spec.access is False
    assert dedication.BUCKETS["street_class_sherwood"] == {
        0: "local",
        1: "neighborhood_route",
        2: "collector",
        3: "arterial",
        4: "principal_arterial",
    }


# --- King City (16.80.060 A) -----------------------------------------------


@pytest.mark.parametrize(
    ("street", "distance"),
    [
        (["BEEF BEND RD"], 33),
        (["131ST AVE"], 33),
        (["FISCHER RD"], 33),
        (["116TH AVE"], 30),
        (["ROYALTY PKWY"], 30),
        # 99W: named, "as determined by ODOT", no figure -- the deepest printed.
        (["PACIFIC HWY"], 33),
        (["MONARCH DR"], 25),
        # A line that may be on either of two streets takes the deeper.
        (["MONARCH DR", "FISCHER RD"], 33),
    ],
)
def test_king_city_reads_its_named_streets(rules, street, distance) -> None:
    assert strip(rules, KING_CITY, "KTTC", 0.0, names=street) == distance


def test_king_city_unread_street_takes_the_deepest(rules) -> None:
    assert strip(rules, KING_CITY, "KTTC", 0.0, names=None) == 33


def test_king_city_county_pockets_read_the_countys_rule(rules, layers) -> None:
    ruling = layers[KING_CITY].zone_rulings["R-9 (WC)"]
    assert ruling.outcome == "pocket" and ruling.of == WASHCO
    county = rules.resolve(WASHCO, ruling.pocket_code("R-9 (WC)") or "R-9")
    assert dedication.rule_of(county).class_by == "washington_county"


# --- Oregon City (16.12.011.B, Table 16.12.016) ----------------------------


def test_oregon_city_takes_half_the_widest_right_of_way(rules) -> None:
    def at(bucket):
        return strip(rules, OREGON_CITY, "R-6", 0.0, classes={"street_class_oregon_city": bucket})

    assert [at(b) for b in ("local", "collector", "minor_arterial", "major_arterial")] == [31, 44, 59, 63]
    # Expressway and Freeway have no row in the table; unranked likewise.
    assert at(None) == 63


def test_oregon_city_holds_the_printed_widths(rules) -> None:
    got = rules.resolve(OREGON_CITY, "R-6")
    assert [got.get(dedication.CLASS_FIELDS[c]) for c in ("local", "collector", "minor_arterial", "major_arterial")] == [
        62,
        88,
        118,
        126,
    ]
    assert got.get(dedication.WIDTH_FIELD) is True


def test_an_oregon_city_street_already_wide_enough_gives_up_nothing(rules) -> None:
    assert strip(rules, OREGON_CITY, "R-6", 31.0, classes={"street_class_oregon_city": "local"}) == 0.0
    assert strip(rules, OREGON_CITY, "R-6", 27.0, classes={"street_class_oregon_city": "local"}) == 4.0


# --- Oregon City: the zone across the street stands in (FOLLOWUPS 82) ------
#
# Table 16.12.016 keys the right-of-way to the class AND to "the comprehensive
# plan designation of the adjacent properties", the wider where the two sides
# differ. Steph 2026-10-14: the measured zone on each side stands in for its
# designation (Table 17.06.030), the lot is flagged OC-ROAD-ZONE-STANDIN at
# severity 2, and the widest row stays wherever the land across is unread or
# its zone maps to no clear designation. 22E32CB08800, an R-6 lot on a local
# street with MUC-1 across, is where these lots sit.
OC_X, OC_Y = 7_663_270.0, 620_550.0


def oc_row(
    across: list[list[str]] | None,
    half: float | None = 25.0,
    bucket: str | None = "local",
    zone: str = "R-6",
    w: float = 100.0,
    d: float = 200.0,
    unresolved: str | None = None,
) -> dict[str, object]:
    """An Oregon City lot ``w`` by ``d``, its street along the south line;
    ``across`` is the rays' ``[jurisdiction, zone]`` pairs for that line."""
    edges = [
        [OC_X, OC_Y, OC_X + w, OC_Y, "F"],
        [OC_X + w, OC_Y, OC_X + w, OC_Y + d, "S"],
        [OC_X + w, OC_Y + d, OC_X, OC_Y + d, "R"],
        [OC_X, OC_Y + d, OC_X, OC_Y, "S"],
    ]
    rays: dict[str, object] | None = None
    if across is not None:
        rays = {"z": across, "split": 0, "none": 0, "near": 0}
        if unresolved:
            rays[unresolved] = 1
    return {
        "TLID": "22E32CB08800",
        "jurisdiction": "oregon_city",
        "zone": zone,
        "tier": "A",
        "area_sqft": w * d,
        "frontage_ft": w,
        "lot_width_ft": w,
        "lot_depth_ft": d,
        "edges_json": json.dumps(edges),
        "front_bearings_json": "[0.0]",
        "fronts_cul_de_sac": False,
        "split_zone": False,
        "ovl_oregon_city_nrod_sqft": 0.0,
        "ovl_fema_sfha": False,
        "ovl_fema_floodway": False,
        # 2026-11-18 (FOLLOWUPS 204): Oregon City's greenway is measured now
        # (OCMC 17.48); a row with no answer is held, so the lot says it is clear.
        "ovl_oregon_city_greenway": False,
        "sewer_main_dist_ft": 12.0,
        "in_sewer_district": None,
        # 2026-11-13 (drive-spacing, FOLLOWUPS 178): this city now holds a
        # driveway-spacing rule; the lot's frontage is read clear, as it would be
        # mid-block on a local street. These tests are not about spacing.
        "driveway_spacing": "clear",
        "wkb": shapely.to_wkb(shapely.box(OC_X + 5, OC_Y + 10, OC_X + w - 5, OC_Y + d - 15)),
        "lot_wkb": shapely.to_wkb(shapely.box(OC_X, OC_Y, OC_X + w, OC_Y + d)),
        "road_widths_json": json.dumps(
            [[*dedication.key(*edges[0][:4]), half, True, ["MAIN ST"], {"street_class_oregon_city": bucket}]]
        ),
        "street_across_json": json.dumps([rays, None, None, None]),
    }


def oc_lot(layers, across, **kw):
    return lot_from_row(oc_row(across, **kw), layers)


def oc_strip(rules, layers, across, zone: str = "R-6", **kw) -> float:
    lot = oc_lot(layers, across, zone=zone, **kw)
    out = dedicated(lot.edges, rules.resolve(OREGON_CITY, lot.zone), lot.zone)
    (front,) = [e for e in out.edges if e.cls is EdgeClass.front]
    return front.dedication_ft


def city(*zones: str) -> list[list[str]]:
    return [["oregon_city", z] for z in zones]


def test_oregon_city_holds_every_row_of_the_table(rules) -> None:
    rule = dedication.rule_of(rules.resolve(OREGON_CITY, "R-6"))
    # Half of each printed width: the table states the whole street section.
    assert {c: dict(r) for c, r in rule.by_designation.items()} == {
        "major_arterial": {"commercial": 58.0, "industrial": 60.0, "residential": 63.0},
        "minor_arterial": {"commercial": 58.0, "industrial": 59.0, "residential": 50.0},
        "collector": {"commercial": 43.0, "industrial": 44.0, "residential": 42.5},
        "local": {"commercial": 31.0, "industrial": 30.0, "residential": 27.0},
    }
    # The class fields keep each class's widest row.
    assert {c: max(r.values()) for c, r in rule.by_designation.items()} == {
        c: rule.classes[c] for c in rule.by_designation
    }


def test_every_oregon_city_zone_in_table_17_06_030_has_one_designation(layers) -> None:
    got = dedication.DESIGNATIONS["oregon_city"]
    assert {z for z, d in got.items() if d == "residential"} == {"R-10", "R-8", "R-6", "R-5", "R-3.5", "R-2"}
    assert {z for z, d in got.items() if d == "industrial"} == {"CI", "GI"}
    assert {z for z, d in got.items() if d == "commercial"} == {
        "C", "MUD", "WFDD", "NC", "HC", "MUC-1", "MUC-2", "MUE",
    }
    # Public/quasi-public OR park (17.39.010), and the street table has no
    # park row: the I zone maps to nothing and keeps the widest.
    assert "I" not in got
    # Every mapped zone is one the city's layer screens.
    assert set(got) <= set(layers[OREGON_CITY].zones)


def test_residential_on_both_sides_takes_the_residential_row(rules, layers) -> None:
    # Local: 54 ft right-of-way, 27 to the centre line; the street is 25 ft
    # to its centre line, so 2 ft comes off, not the widest row's 6.
    assert oc_strip(rules, layers, city("R-8")) == pytest.approx(2.0)
    assert oc_strip(rules, layers, city("R-10", "R-3.5")) == pytest.approx(2.0)
    assert oc_strip(rules, layers, city("R-8"), bucket="collector", half=40.0) == pytest.approx(2.5)
    assert oc_strip(rules, layers, city("R-8"), bucket="minor_arterial", half=40.0) == pytest.approx(10.0)
    # Residential IS the widest major arterial row: nothing changes.
    assert oc_strip(rules, layers, city("R-8"), bucket="major_arterial", half=40.0) == pytest.approx(23.0)


def test_the_wider_side_governs(rules, layers) -> None:
    # MUC-1 across a local street: the commercial row, 62 ft, is the widest.
    assert oc_strip(rules, layers, city("MUC-1")) == pytest.approx(6.0)
    # A collector: commercial 86 beats residential 85, both short of 88.
    assert oc_strip(rules, layers, city("MUC-1"), bucket="collector", half=40.0) == pytest.approx(3.0)
    # The lot's own zone is a side too: a commercial lot facing houses.
    assert oc_strip(rules, layers, city("R-6"), zone="C") == pytest.approx(6.0)
    # One commercial ray among residential ones takes the commercial row.
    assert oc_strip(rules, layers, city("R-6", "MUC-1")) == pytest.approx(6.0)
    # Industrial across a local street: 60 ft.
    assert oc_strip(rules, layers, city("GI")) == pytest.approx(5.0)


@pytest.mark.parametrize(
    ("across", "unresolved", "why"),
    [
        (None, None, "no rays across"),
        ([], None, "the rays found nothing"),
        (city("R-6"), "near", "a ray stopped nearer than a street's width"),
        (city("R-6"), "split", "a ray found a split-zone lot"),
        (city("R-6"), "none", "a ray found no zoning"),
        ([["clackamas_unincorporated", "R-10"]], None, "the land across is the county's"),
        ([["oregon_city", "R-6"], ["clackamas_unincorporated", "R-10"]], None, "part of it is the county's"),
        (city("I"), None, "public/quasi-public or park"),
        (city("R-6", "I"), None, "one of the rays maps to no row"),
        (city("County"), None, "a zone with no plan classification"),
    ],
)
def test_the_widest_row_stays_where_the_land_across_is_not_read(rules, layers, across, unresolved, why) -> None:
    assert oc_strip(rules, layers, across, unresolved=unresolved) == pytest.approx(6.0), why


def test_the_widest_row_stays_where_the_class_or_own_zone_is_not_read(rules, layers) -> None:
    # Unranked: the deepest of the table, whatever the land beside it.
    assert oc_strip(rules, layers, city("R-6"), bucket=None, half=40.0) == pytest.approx(23.0)
    # The lot's own I zone maps to no row.
    assert oc_strip(rules, layers, city("R-6"), zone="I") == pytest.approx(6.0)


def test_without_the_corpus_nothing_is_read_across(rules) -> None:
    lot = lot_from_row(oc_row(city("R-6")))
    assert all(e.across_zones is None for e in lot.edges.edges)
    out = dedicated(lot.edges, rules.resolve(OREGON_CITY, "R-6"), "R-6")
    assert [e.dedication_ft for e in out.edges if e.cls is EdgeClass.front] == [pytest.approx(6.0)]


def test_a_code_without_designation_rows_has_no_stand_in(rules, layers) -> None:
    # Sherwood keys its distances to the class alone.
    lot = oc_lot(layers, city("R-6"))
    assert road_standin(lot.edges, rules.resolve(SHERWOOD, "MDRL"), "R-6") is None


def test_the_stand_in_reports_the_strip_it_saved(rules, layers) -> None:
    got = rules.resolve(OREGON_CITY, "R-6")
    assert road_standin(oc_lot(layers, city("R-8")).edges, got, "R-6") == pytest.approx((2.0, 6.0))
    # Nothing saved: the widest row stood, or the street is already wide.
    assert road_standin(oc_lot(layers, city("MUC-1")).edges, got, "R-6") is None
    assert road_standin(oc_lot(layers, city("R-8"), half=31.0).edges, got, "R-6") is None


@pytest.fixture(scope="module")
def corpus():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules


def oc_screened(corpus, across):
    from flats.designs.model import load_catalog
    from flats.score import relief, slack

    (s,) = screen_lot(
        oc_lot(corpus.layers, across),
        [load_catalog().latest("pod56x36")],
        rules=corpus,
        policy=slack.load_policy(),
        relief=relief.load_policy(),
        step_deg=30.0,
    )
    return s


def test_an_otherwise_green_lot_stays_green_with_the_flag_beside_it(corpus, monkeypatch) -> None:
    """Steph 2026-10-14: the stand-in flag must leave the lot GREEN."""
    from flats.geom import historic_lists
    from flats.score import flags as flag_plan

    # 22E32CB08800 itself is on the state survey (shpo-32032, 409 Roosevelt
    # St, surveyed-eligible), so the real lot is yellow on that alone once
    # the matched listings are held (rel4 move-read finding 1, 2026-11-08).
    # "Otherwise green" is the lot with no listing on it.
    monkeypatch.setattr(historic_lists, "checked", lambda won, tlid: won)

    widest = oc_screened(corpus, None)
    standin = oc_screened(corpus, city("R-8"))
    # The same lot read at the widest row: green, and no stand-in.
    assert widest.signed.colour is flag_plan.Colour.green
    assert ROAD_ZONE_STANDIN not in {f.code for f in widest.signed.flags}
    # Read with the zones standing in: still green, the flag beside it, with
    # the strip taken and the strip the widest row would take.
    assert standin.signed.colour is flag_plan.Colour.green
    (flag,) = [f for f in standin.signed.flags if f.code == ROAD_ZONE_STANDIN]
    assert flag.bounds == pytest.approx((2.0, 6.0))
    assert flag_plan.severity_of(flag) == 2 < flag_plan.colour_rules().yellow_at_severity
    assert standin.screening.triage is widest.screening.triage
    # The envelope it was fitted on got back the 4 ft the stand-in saved.
    assert standin.envelope.sqft > widest.envelope.sqft


# --- Milwaukie (Table 19.501.2.A) -----------------------------------------


@pytest.mark.parametrize(
    ("street", "distance"),
    [
        (["KING RD"], 40),
        (["JOHNSON CREEK BLVD"], 30),
        (["LOGUS RD"], 25),
        # Listed at 40 and at 30 for two stretches: the stretch is not read.
        (["HARRISON ST"], 40),
        (["17TH AVE"], 40),
        # A street the table leaves out takes none.
        (["MCLOUGHLIN BLVD"], 0),
        (["WAVERLY CT"], 0),
    ],
)
def test_milwaukie_reads_its_major_streets(rules, street, distance) -> None:
    assert strip(rules, MILWAUKIE, "R-MD", 0.0, names=street, table_only=True) == distance


# --- Milwaukie (19.708 full-width dedication; FOLLOWUPS 222) ---------------
#
# 19.708.1.D.3 dedicates every street to the Public Works Standards and
# 19.708.2 makes the default the full-width cross-section; PWS 5.0030 prints
# up to 89 ft, and 8 more on a bicycle street (items 2 and 3). A street read on
# no map takes both, 48.5 ft from its centre line, deeper than every
# 19.501.2.A row.


@pytest.mark.parametrize(
    "street", [["KING RD"], ["LOGUS RD"], ["HARRISON ST"], ["MCLOUGHLIN BLVD"], ["WAVERLY CT"], None]
)
def test_milwaukie_every_street_takes_the_full_width_dedication(rules, street) -> None:
    assert rules.resolve(MILWAUKIE, "R-MD").get(dedication.EVERY_STREET_WIDTH_FIELD) == 89
    assert strip(rules, MILWAUKIE, "R-MD", 0.0, names=street) == 48.5
    # The strip is the shortfall against the street's existing half-width.
    assert strip(rules, MILWAUKIE, "R-MD", 30.0, names=street) == pytest.approx(18.5)
    assert strip(rules, MILWAUKIE, "R-MD", 50.0, names=street) == 0.0


def test_the_every_street_floor_holds_under_a_deeper_named_row() -> None:
    rule = dedication.Rule(classes={}, class_by=None, named=(("KING RD", 50.0),), other=None, floor=44.5)
    assert rule.required(["KING RD"], {}) == 50.0
    assert rule.required(["OAK ST"], {}) == 44.5
    assert rule.deepest() == 50.0
    assert dedication.rule_of({dedication.EVERY_STREET_WIDTH_FIELD: 60}).required(["X ST"], {}) == 30.0


def test_milwaukie_unread_street_takes_the_deepest(rules) -> None:
    assert strip(rules, MILWAUKIE, "R-MD", 0.0, names=None) == 48.5
    # Unread on the county-roads map as well: the county's width.
    assert strip(rules, MILWAUKIE, "R-MD", 0.0, names=None, classes={COUNTY: None}) == 61.0
    assert strip(rules, MILWAUKIE, "R-MD", None, names=["KING RD"]) == 48.5
    assert strip(rules, MILWAUKIE, "R-MD", 0.0, names=None, table_only=True) == 40


def test_milwaukie_lists_all_twenty_nine_rows(rules) -> None:
    table = rules.resolve(MILWAUKIE, "R-MD").get(dedication.NAMED_FIELD)
    assert len(table) == 29
    assert sorted({ft for _, ft in table}) == [25, 30, 40]


# --- Milwaukie by class (PWS 5.0030 full-width column, TSP maps) -----------
#
# The full width turns on the street's TSP class: Local and Neighborhood
# 68 ft, Collector 74, Arterial 89; a truck or transit route 89; a street on
# the bicycle map its class row plus 8 (item 3's 6, item 2's 2); a state
# street, a downtown street and an unread one keep 89.

ROW = "street_row_milwaukie"
TRUCK = "street_route_milwaukie_truck"
TRANSIT = "street_route_milwaukie_transit"
BIKE = "street_route_milwaukie_bike"
COUNTY = "street_route_milwaukie_county"
OFF_ROUTES = {TRUCK: "", TRANSIT: "", BIKE: "", COUNTY: ""}


def _mil_rule(rules):
    return dedication.rule_of(rules.resolve(MILWAUKIE, "R-MD"))


@pytest.mark.parametrize(
    ("cls", "half"),
    [("local", 34.0), ("neighborhood_route", 34.0), ("collector", 37.0), ("arterial", 44.5), (None, 44.5)],
)
def test_milwaukie_takes_its_class_row(rules, cls, half) -> None:
    rule = _mil_rule(rules)
    classes = {ROW: cls, **OFF_ROUTES}
    assert rule.floor_for(classes, "R-MD", ("R-MD",)) == half
    # A street 19.501.2.A does not list: the class row alone.
    assert rule.required(["WAVERLY CT"], classes, None, "R-MD", ("R-MD",)) == half
    # A listed street takes the deeper of its row and the class row.
    assert rule.required(["LOGUS RD"], classes, None, "R-MD", ("R-MD",)) == max(half, 25.0)


@pytest.mark.parametrize(
    "routes",
    [
        {TRUCK: "route", TRANSIT: "", BIKE: "", COUNTY: ""},
        {TRUCK: "", TRANSIT: "route", BIKE: "", COUNTY: ""},
        {TRUCK: None, TRANSIT: "", BIKE: "", COUNTY: ""},  # unread on a route map
        {TRANSIT: "", BIKE: "", COUNTY: ""},  # a route map not measured
        {TRUCK: "", TRANSIT: "", BIKE: None, COUNTY: ""},
    ],
)
def test_milwaukie_a_route_or_an_unread_route_keeps_the_widest(rules, routes) -> None:
    assert _mil_rule(rules).floor_for({ROW: "local", **routes}, "R-MD", ("R-MD",)) == 44.5


@pytest.mark.parametrize(
    ("zone", "across"),
    [("DMU", ("R-MD",)), ("OS", ("R-MD",)), ("R-MD", ("DMU",)), ("R-MD", ("R-MD", "OS")), ("R-MD", None), ("R-MD", ())],
)
def test_milwaukie_downtown_and_unread_across_keep_the_widest(rules, zone, across) -> None:
    assert _mil_rule(rules).floor_for({ROW: "local", **OFF_ROUTES}, zone, across) == 44.5


@pytest.mark.parametrize(
    ("cls", "routes", "half"),
    [
        # PWS 5.0030: the class row, plus item 3's 6 ft and item 2's 2, halved.
        ("local", {}, 38.0),
        ("neighborhood_route", {}, 38.0),
        ("collector", {}, 41.0),
        ("arterial", {}, 48.5),
        # A truck or transit route's row, then the same widening.
        ("local", {TRUCK: "route"}, 48.5),
        ("local", {TRANSIT: "route"}, 48.5),
        ("local", {TRUCK: None}, 48.5),
        # No class read: the widest row, widened.
        (None, {}, 48.5),
    ],
)
def test_milwaukie_a_bicycle_street_takes_its_class_row_widened(rules, cls, routes, half) -> None:
    """FOLLOWUPS 381: until 2026-12-23 every one of these was cut to 89 ft."""
    classes = {ROW: cls, **OFF_ROUTES, BIKE: "route", **routes}
    assert _mil_rule(rules).floor_for(classes, "R-MD", ("R-MD",)) == half


def test_milwaukie_the_bicycle_widening_is_the_two_items_printed(rules) -> None:
    path = pathlib.Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "clackamas" / "milwaukie"
    lines = path.joinpath("pws.5-transportation.txt").read_text(encoding="utf-8").splitlines()
    text = " ".join(" ".join(lines[131:141]).split())
    assert "Where travel lanes are next to a curb line, an additional 1 ft of travel lane width" in text
    assert "Where shared lanes or bicycle boulevards are planned, up to an additional 6 ft" in text
    assert "Where a travel lane is located between curbs, an additional 2 ft of travel lane width" in text
    # Each held as printed, added by the dedication.
    held = rules.resolve(MILWAUKIE, "R-MD")
    assert (held.get(dedication.WIDENED_FIELD), held.get(dedication.WIDENED_CURB_FIELD)) == (6, 2)
    assert _mil_rule(rules).widened == 4.0


def test_milwaukie_unread_on_the_bicycle_map_takes_the_deeper(rules) -> None:
    rule = _mil_rule(rules)
    for cls, half in (("local", 44.5), ("collector", 44.5), ("arterial", 48.5), (None, 48.5)):
        assert rule.floor_for({ROW: cls, **OFF_ROUTES, BIKE: None}, "R-MD", ("R-MD",)) == half, cls


def test_milwaukie_downtown_and_county_roads_take_no_bicycle_widening(rules) -> None:
    on = {ROW: "local", **OFF_ROUTES, BIKE: "route"}
    rule = _mil_rule(rules)
    # Downtown's own sections, not 5.0030's (19.708.1.C): 89 stands in.
    assert rule.floor_for(on, "DMU", ("R-MD",)) == 44.5
    assert rule.floor_for(on, "R-MD", ("DMU",)) == 44.5
    # Zones across unread: its own width or downtown's, whichever is wider.
    assert rule.floor_for(on, "R-MD", None) == 44.5
    assert rule.floor_for({**on, ROW: "arterial"}, "R-MD", None) == 48.5
    # A county road is the county's 122.
    assert rule.floor_for({**on, ROW: None, COUNTY: "route"}, "R-MD", ("R-MD",)) == 61.0


def test_a_bicycle_street_with_no_widening_held_keeps_the_widest() -> None:
    rule = dedication.rule_of(
        {
            dedication.EVERY_STREET_WIDTH_FIELD: 89,
            dedication.CLASS_BY_FIELD: "milwaukie",
            dedication.EVERY_STREET_BY_CLASS_FIELD: [["Local", 68]],
        }
    )
    assert rule.floor_for({ROW: "local", **OFF_ROUTES, BIKE: "route"}, "R-MD", ("R-MD",)) == 44.5


def test_milwaukie_every_zone_holds_the_class_rows(rules, layers) -> None:
    for zone in layers[MILWAUKIE].zones:
        rule = dedication.rule_of(rules.resolve(MILWAUKIE, zone))
        assert rule is not None and rule.class_by == "milwaukie", zone
        assert rule.floor == 44.5 and rule.deepest() == 44.5, zone
        assert sorted(rule.floor_rows.values()) == [34.0, 34.0, 37.0, 44.5, 44.5, 44.5], zone
        assert rule.county == 61.0 and rule.county_low is None, zone


# --- Milwaukie county facilities (19.708.1.D.1, FOLLOWUPS 229 leftover) ----


def _mil_line(n: int) -> str:
    path = pathlib.Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "clackamas" / "milwaukie"
    text = path.joinpath("19.700.public-facility-improvements.txt").read_text(encoding="utf-8")
    return " ".join(text.splitlines()[n - 1].split())


def test_milwaukie_holds_the_county_width_it_is_sent_to(rules) -> None:
    """ "County facilities must be designed consistent with County
    standards": the county's widest class row, Figure 5-1b's 122 ft, the
    value the unincorporated layer holds for its minor arterial."""
    assert "County facilities must be designed consistent with County standards." in _mil_line(689)
    res = rules.resolve(MILWAUKIE, "R-MD")
    assert res.get(dedication.COUNTY_FACILITY_FIELD) == 122
    assert rules.resolve(CLACKAMAS, "R10").get("row_to_centerline_minor_arterial_ft") == 122
    assert dedication.COUNTY_FACILITY_MAPS["milwaukie"] == COUNTY
    assert COUNTY in dedication.ROUTE_MAPS and COUNTY in dedication.SOME_POINT_MAPS
    assert dedication.READS[COUNTY] == (MILWAUKIE, CLACKAMAS)
    spec = CLASS_MAPS[COUNTY]
    assert spec.dataset == "street_class_milwaukie" and dict(spec.keep) == {"JURISDIC": frozenset({"COUNTY"})}
    assert spec.every_line == 0 and not spec.access


@pytest.mark.parametrize(
    ("cls", "county", "half"),
    [
        # On a county road: 61 whatever the city map reads (it draws the
        # county's roads only as unread lines).
        (None, "route", 61.0),
        ("local", "route", 61.0),
        # Unread on the county map: the county's width too.
        (None, None, 61.0),
        ("local", None, 61.0),
        # Off it: the city's own row, as before.
        ("local", "", 34.0),
        (None, "", 44.5),
    ],
)
def test_milwaukie_a_county_road_takes_the_county_width(rules, cls, county, half) -> None:
    rule = _mil_rule(rules)
    classes = {ROW: cls, TRUCK: "", TRANSIT: "", BIKE: "", COUNTY: county}
    assert rule.floor_for(classes, "R-MD", ("R-MD",)) == half
    assert rule.required(["WAVERLY CT"], classes, None, "R-MD", ("R-MD",)) == half
    # An unread name takes the deepest the city states, and the county's
    # width only where the county map puts the line on (or cannot read) it.
    assert rule.required(None, classes, None, "R-MD", ("R-MD",)) == max(44.5, half)


def test_milwaukie_a_county_road_narrows_to_the_city_row_inside_narrowed(rules) -> None:
    with dedication.narrowed():
        rule = _mil_rule(rules)
    assert rule.county == 61.0 and rule.county_low == 35.0
    on = {ROW: None, TRUCK: "", TRANSIT: "", BIKE: "", COUNTY: "route"}
    # Figure 5-1b's 70 ft bottom is under the city's own 89: the city's stands.
    assert rule.floor_for(on, "R-MD", ("R-MD",)) == 44.5
    # Unread on the county map: the top.
    assert rule.floor_for({**on, COUNTY: None}, "R-MD", ("R-MD",)) == 61.0


def test_a_width_row_the_city_does_not_label_is_not_read() -> None:
    rule = dedication.rule_of(
        {
            dedication.EVERY_STREET_WIDTH_FIELD: 89,
            dedication.CLASS_BY_FIELD: "milwaukie",
            dedication.EVERY_STREET_BY_CLASS_FIELD: [["Local", 68], ["Alley", 20]],
        }
    )
    assert rule.floor_rows == {(ROW, "local"): 34.0}
    # Without the every-street width the widest row is the fallback.
    bare = dedication.rule_of(
        {dedication.CLASS_BY_FIELD: "milwaukie", dedication.EVERY_STREET_BY_CLASS_FIELD: [["Local", 68]]}
    )
    assert bare.floor_for({ROW: None}, "R-MD", ("R-MD",)) == 34.0
    assert bare.floor_for({ROW: "local", **OFF_ROUTES}, "R-MD", ("R-MD",)) == 34.0


def test_milwaukie_the_strip_follows_the_class_through_the_envelope(rules) -> None:
    lot = lot_from_row(row(25.0, None, names=["WAVERLY CT"], classes={ROW: "local", **OFF_ROUTES}))
    res = rules.resolve(MILWAUKIE, "R-MD")

    def front(across, zone="R-MD"):
        edges = dataclasses.replace(
            lot.edges,
            edges=tuple(
                dataclasses.replace(e, across_zones=across) if e.cls is EdgeClass.front else e
                for e in lot.edges.edges
            ),
        )
        (got,) = [e for e in dedicated(edges, res, zone).edges if e.cls is EdgeClass.front]
        return got.dedication_ft

    assert front(("R-MD",)) == pytest.approx(9.0)  # 34 - 25
    assert front(("DMU",)) == pytest.approx(19.5)  # 44.5 - 25
    assert front(None) == pytest.approx(19.5)
    assert front(("R-MD",), zone="DMU") == pytest.approx(19.5)


# Two parallel streets 400 ft apart at real Milwaukie coordinates; a lot
# line 30 ft off the first.
RX, RY = 7_652_000.0, 655_000.0
FIRST = LineString([(RX - 1000, RY), (RX + 1000, RY)])
SECOND = LineString([(RX - 1000, RY + 400), (RX + 1000, RY + 400)])
LOT_LINE = [RX, RY + 30, RX + 50, RY + 30, "F"]


def _route(lines) -> ClassMap:
    return ClassMap(
        serves=(MILWAUKIE,),
        lines=Lines.build(list(lines), [""] * len(lines)),
        kinds=("",) * len(lines),
        streets=Lines.build([], []),
        types=(),
        ranks=(0,) * len(lines),
        key=TRANSIT,
    )


def test_a_line_is_on_a_route_where_a_route_line_runs_along_its_street() -> None:
    streets = _milwaukie_map([FIRST, SECOND], ["SE FIRST ST", "SE SECOND ST"])
    # Drawn a few feet off Metro's centreline, as the transit map is.
    assert dedication.on_route(LOT_LINE, streets, _route([LineString([(RX - 900, RY + 6), (RX + 900, RY + 6)])]))
    # A route ending part way along the line still reaches it.
    assert dedication.on_route(LOT_LINE, streets, _route([LineString([(RX + 40, RY), (RX + 900, RY)])]))
    # A route on the next street over is not this street's.
    assert dedication.on_route(LOT_LINE, streets, _route([SECOND])) is False
    assert dedication.on_route(LOT_LINE, streets, _route([])) is False
    # A line with no street beside it is unread, never off.
    far = [RX, RY + 250, RX + 50, RY + 250, "F"]
    assert dedication.on_route(far, streets, _route([])) is None


def test_measure_reads_the_milwaukie_class_and_routes(rules) -> None:
    streets = _milwaukie_map([FIRST, SECOND], ["SE FIRST ST", "SE SECOND ST"])
    row_map = ClassMap(**{**streets.__dict__, "ranks": (0, 2), "key": ROW, "access": False})
    transit = _route([FIRST])
    truck = ClassMap(**{**_route([SECOND]).__dict__, "key": TRUCK})
    bike = ClassMap(**{**_route([]).__dict__, "key": BIKE})
    county = ClassMap(**{**_route([]).__dict__, "key": COUNTY})
    (got,) = dedication.measure([LOT_LINE], MILWAUKIE, [streets, row_map, transit, truck, bike, county])
    assert got[7] == {ROW: "local", TRANSIT: "route", TRUCK: "", BIKE: "", COUNTY: ""}
    rule = _mil_rule(rules)
    assert rule.required(got[6], got[7], got[8], "R-MD", ("R-MD",)) == 44.5
    quiet_transit = ClassMap(**{**transit.__dict__, "lines": Lines.build([], [])})
    (quiet,) = dedication.measure([LOT_LINE], MILWAUKIE, [streets, row_map, quiet_transit, truck, bike, county])
    assert quiet[7][TRANSIT] == ""
    assert rule.required(quiet[6], quiet[7], quiet[8], "R-MD", ("R-MD",)) == 34.0
    # The first street a county road (19.708.1.D.1): the county's width.
    on = ClassMap(**{**_route([FIRST]).__dict__, "key": COUNTY})
    (got,) = dedication.measure([LOT_LINE], MILWAUKIE, [streets, row_map, quiet_transit, truck, bike, on])
    assert got[7][COUNTY] == "route"
    assert rule.required(got[6], got[7], got[8], "R-MD", ("R-MD",)) == 61.0
    # The second street a county road, 400 ft off: not this line's.
    off = ClassMap(**{**_route([SECOND]).__dict__, "key": COUNTY})
    (got,) = dedication.measure([LOT_LINE], MILWAUKIE, [streets, row_map, quiet_transit, truck, bike, off])
    assert got[7][COUNTY] == ""


# --- Hillsboro (12.50.130 J.2, Table 12.50.130-1; FOLLOWUPS 205) ----------
#
# "the front setback shall be increased by the distance specified, measured
# from the center of the street right-of-way" on the streets the table
# names. Until this was held, a lot on SE Bentley Street was measured from
# today's lot line and read GREEN with a building in the widening strip.

BENTLEY_ROW = "SE Bentley St (east of SE 32nd Ave)"


@pytest.mark.parametrize(
    ("street", "distance"),
    [
        (["BENTLEY ST"], 30),
        (["CEDAR ST"], 30),
        (["BROGDEN ST"], 30),
        (["MAIN ST"], 35),
        (["28TH AVE"], 37),
        (["CORNELL RD"], 49),
        # Printed at 49 north of the light rail and 37 south of it; the light
        # rail is no street the bridge can find, so the deeper holds throughout.
        (["BROOKWOOD AVE"], 49),
        # Listed at 49 and at 61 for two stretches: the stretch is not read.
        (["10TH AVE"], 61),
        (["40TH AVE"], 27),
        # A street the table leaves out takes none.
        (["SUNRISE LN"], 0),
        (["BROOKWOOD PKWY"], 0),
        # A line that may be on either of two streets takes the deeper.
        (["40TH AVE", "BENTLEY ST"], 30),
    ],
)
def test_hillsboro_reads_its_listed_streets(rules, street, distance) -> None:
    assert strip(rules, HILLSBORO, "R-10", 0.0, names=street) == distance


def test_hillsboro_unread_street_takes_the_deepest(rules) -> None:
    assert strip(rules, HILLSBORO, "R-10", 0.0, names=None) == 61
    assert strip(rules, HILLSBORO, "R-10", None, names=["BENTLEY ST"]) == 30


def test_hillsboro_lists_all_thirty_eight_rows(rules) -> None:
    # 38 printed rows; the Padgett row is held on the three streets it may
    # name (FOLLOWUPS 205 item 5, 2026-11-29), so 40.
    table = rules.resolve(HILLSBORO, "R-10").get(dedication.NAMED_FIELD)
    assert len(table) == 40
    assert sorted({ft for _, ft in table}) == [27, 30, 35, 37, 49, 61]
    # Every row's street reads as a street name: nothing of its stretch is
    # left in the name (a nested bracket would leave some).
    for label, _ in table:
        assert dedication.street_key(label).rsplit(" ", 1)[-1] in {"AVE", "ST", "RD", "DR", "LN", "PL", "CT", "TER"}, label


def test_every_hillsboro_zone_holds_the_widening_table(rules, layers) -> None:
    for zone in layers[HILLSBORO].zones:
        rule = dedication.rule_of(rules.resolve(HILLSBORO, zone))
        assert rule is not None and len(rule.named) == 40, zone


def test_a_bentley_street_lot_is_measured_from_the_future_right_of_way(rules) -> None:
    """The three false greens of FOLLOWUPS 205 (3311, 3327 and 3969 SE Bentley
    St): a 48 ft right-of-way, so the line 30 ft off the centre is 6 ft inside
    the lot, and the front yard starts there."""
    assert strip(rules, HILLSBORO, "R-10", 24.0, names=["BENTLEY ST"]) == 6
    assert strip(rules, HILLSBORO, "R-10", 24.0, names=["SUNRISE LN"]) == 0
    got = rules.resolve(HILLSBORO, "R-10")
    on = envelope_for(lot_from_row(row(24.0, None, names=["BENTLEY ST"], classes={})), got)
    off = envelope_for(lot_from_row(row(24.0, None, names=["SUNRISE LN"], classes={})), got)
    assert on.source == off.source == "flats"
    assert on.sqft < off.sqft
    # A street already 60 ft wide gives up nothing.
    assert strip(rules, HILLSBORO, "R-10", 30.0, names=["BENTLEY ST"]) == 0


def test_bentley_street_west_of_32nd_is_off_the_row(rules) -> None:
    """"SE Bentley St from SE 32nd Ave east to city boundary": a line the
    bridge reads west of 32nd is free of the row; one it reads east of it, or
    cannot read, is held."""
    rule = dedication.rule_of(rules.resolve(HILLSBORO, "R-10"))
    assert dedication.stretch_of(BENTLEY_ROW) == dedication.Stretch("BENTLEY ST", "east", ("32ND AVE",))
    assert rule.required(["BENTLEY ST"], {}, {BENTLEY_ROW: False}) == 0
    assert rule.required(["BENTLEY ST"], {}, {BENTLEY_ROW: True}) == 30
    assert rule.required(["BENTLEY ST"], {}, {BENTLEY_ROW: None}) == 30
    assert rule.required(["BENTLEY ST"], {}, {}) == 30


def test_a_hillsboro_stretch_printed_with_an_offset_holds_the_whole_street(rules) -> None:
    """"SE Elm St from SE 12th Ave west 225 feet" names no second street: the
    row reads as no stretch, and no reading takes a line off it."""
    rule = dedication.rule_of(rules.resolve(HILLSBORO, "R-10"))
    label = "SE Elm St (SE 12th Ave west 225 feet)"
    assert label in rule.labels and dedication.stretch_of(label) is None
    assert rule.required(["ELM ST"], {}, {label: None}) == 27
    assert rule.required(["ELM ST"], {}, {}) == 27
    # 2026-11-28 (rel12, FOLLOWUPS 205 item 5): the row is printed "SE", so a
    # False now comes only from the quadrant reading -- the line is on another
    # quadrant's Elm St (:func:`dedication._direction_reading`), off the row.
    assert dedication.printed_direction(label) == "SE"
    assert rule.required(["ELM ST"], {}, {label: False}) == 0


# --- Tigard (18.210.030.A.1, Table 18.910.1) ------------------------------
#
# Setbacks are measured from "the ultimate right-of-way width as shown in the
# Transportation System Plan"; the TSP sends the widths to Table 18.910.1,
# keyed to its functional class. Each class holds the top of its printed
# range, half of it from the centre line: Local 54 -> 27, Neighborhood Route
# 58 -> 29, Collector 96 -> 48, Arterial 128 -> 64. River Terrace Boulevard
# states its own 110 ft (55); downtown (MU-CBD) local and neighbourhood
# streets hold the widest street character row, 74 ft (37). A street name is
# passed below: Tigard lists one street by name, so an unread name takes the
# deepest distance, as in King City and Milwaukie.


def tigard(rules, bucket, half=20.0, zone="RES-B", names=("MAIN ST",)):
    return strip(
        rules,
        TIGARD,
        zone,
        half,
        names=list(names) if names is not None else None,
        classes={"street_class_tigard": bucket},
    )


def test_tigard_takes_half_the_widest_right_of_way_of_its_class(rules) -> None:
    assert [tigard(rules, b) for b in ("local", "neighborhood_route", "collector", "arterial")] == [7, 9, 28, 44]
    assert tigard(rules, "local", half=27.0) == 0.0
    assert tigard(rules, "local", half=25.5) == pytest.approx(1.5)


def test_tigard_holds_the_printed_widths(rules) -> None:
    got = rules.resolve(TIGARD, "RES-B")
    assert [got.get(dedication.CLASS_FIELDS[c]) for c in ("local", "neighborhood_route", "collector", "arterial")] == [
        54,
        58,
        96,
        128,
    ]
    assert got.get(dedication.WIDTH_FIELD) is True
    assert got.get(dedication.CLASS_BY_FIELD) == "tigard"


def test_tigard_unranked_unread_or_unmeasured_takes_the_arterial_distance(rules) -> None:
    # A Freeway, an "Other" line, a line no TSP line runs on: unranked.
    assert tigard(rules, None) == 44
    # The map missing from the snapshot.
    assert strip(rules, TIGARD, "RES-B", 20.0, names=["MAIN ST"], classes={}) == 44
    # No centre line close enough: the whole deepest distance.
    assert tigard(rules, "local", half=None, names=None) == 64
    # A centre line read but no name: the deepest.
    assert tigard(rules, "local", names=None) == 44


def test_tigard_reads_its_own_map_not_the_countys(rules) -> None:
    got = strip(
        rules,
        TIGARD,
        "RES-B",
        20.0,
        names=["MAIN ST"],
        classes={"street_class_washington": "collector", "street_class_tigard": "local"},
    )
    assert got == 7.0


def test_river_terrace_boulevard_is_half_its_own_110_feet(rules) -> None:
    # Metro's name, read the way the bridge reads it.
    metro = [dedication.street_key("SW RIVER TERRACE BLVD")]
    assert metro == [dedication.street_key("River Terrace Boulevard")]
    for zone in ("RES-B", "RES-C"):
        assert tigard(rules, "collector", zone=zone, names=metro) == 35, zone
        # Its own standard governs whatever class the map reads.
        assert tigard(rules, "arterial", zone=zone, names=metro) == 35, zone


def test_downtown_local_streets_hold_the_widest_street_character_row(rules) -> None:
    assert tigard(rules, "local", zone="MU-CBD") == 17
    assert tigard(rules, "neighborhood_route", zone="MU-CBD") == 17
    # The Collector and Arterial rows are wider already and stand.
    assert tigard(rules, "collector", zone="MU-CBD") == 28
    assert tigard(rules, "arterial", zone="MU-CBD") == 44


def test_tigards_map_is_read_for_the_dedication_only() -> None:
    from flats.geom.street_class import class_rank

    spec = CLASS_MAPS["street_class_tigard"]
    assert spec.access is False
    buckets = dedication.BUCKETS["street_class_tigard"]
    assert buckets == {-1: "local", 0: "local", 1: "neighborhood_route", 2: "collector", 3: "arterial", 4: "arterial"}

    def bucket(value):
        rank = class_rank(value, spec)
        return None if rank is None else buckets.get(rank)

    # The layer's CITY_TSP values, as served 2026-10-15.
    assert [bucket(v) for v in ("LOCAL", "Local", "PRIVATE")] == ["local"] * 3
    assert bucket("NEIGHBORHOOD") == "neighborhood_route"
    assert [bucket(v) for v in ("COLLECTOR", "MAJOR COLLECTOR", "MINOR COLLECTOR")] == ["collector"] * 3
    # Principal Arterial and the Hall Blvd STA stretch take the Arterial row.
    assert [bucket(v) for v in ("ARTERIAL", "STA", "PCPL Arterial")] == ["arterial"] * 3
    # No row: unread, the deepest.
    assert [bucket(v) for v in ("FREEWAY", "Other", "OTHER", None, "")] == [None] * 5


# A Tigard lot on SW 107th Ave near Greenburg Road, where the city's TSP line
# and Metro's centre line were checked to run together.
TX, TY = 7_614_700.0, 648_300.0
T_FRONT = [TX, TY, TX + 50, TY, "F"]
# Metro's centre line of the street the lot fronts, 21 ft out.
T_STREET = LineString([(TX - 500, TY - 21), (TX + 500, TY - 21)])


def _tigard_map(tsps, ranks, names, streets=(T_STREET,), street_names=("SW 107TH AVE",), types=None) -> ClassMap:
    """The city's TSP layer as loaded: its lines named from FULL_NAME
    ("107TH AVE", no direction) and matched to Metro's streets by name."""
    return ClassMap(
        serves=(TIGARD,),
        lines=Lines.build(list(tsps), [dedication.street_key(n) for n in names]),
        kinds=("",) * len(tsps),
        streets=Lines.build(list(streets), list(street_names)),
        types=tuple(types or (1500,) * len(streets)),
        ranks=tuple(ranks),
        key="street_class_tigard",
        by_name=True,
    )


def _tsp(y_off: float, x0: float = -400.0, x1: float = 400.0) -> LineString:
    return LineString([(TX + x0, TY - y_off), (TX + x1, TY - y_off)])


def tigard_rank(city: ClassMap, edge=T_FRONT) -> int | None:
    from flats.geom.street_class import edge_rank

    return edge_rank(edge[:4], city)


def test_tigard_reads_the_class_off_its_own_tsp_line_and_the_width_off_metros() -> None:
    county = _cmap([T_STREET], ["SW 107TH AVE"], (1500,), ranks=(2,))
    city = _tigard_map([_tsp(24)], [1], ["107TH AVE"])
    (got,) = dedication.measure([T_FRONT], TIGARD, [county, city])
    # The half-width is Metro's centre line, not the city's drawing.
    assert got[4] == pytest.approx(21.0) and got[5] is True and got[6] == ["107TH AVE"]
    assert got[7]["street_class_tigard"] == "neighborhood_route"
    # Outside Tigard the city's map is not read.
    (county_only,) = dedication.measure([FRONT], WASHCO, [county, city])
    assert "street_class_tigard" not in county_only[7]


def test_a_tigard_line_far_from_any_tsp_line_is_unread() -> None:
    county = _cmap([T_STREET], ["SW 107TH AVE"], (1500,), ranks=(0,))
    city = _tigard_map([_tsp(300)], [0], ["107TH AVE"])
    (got,) = dedication.measure([T_FRONT], TIGARD, [county, city])
    assert got[4] == pytest.approx(21.0)
    assert got[7]["street_class_tigard"] is None


def test_tigard_full_name_reads_as_metros_street_name() -> None:
    # FULL_NAME carries no direction; Metro's label does.
    assert dedication.street_key("GALLO AVE") == dedication.street_key("SW GALLO AVE") == "GALLO AVE"
    assert dedication.street_key("68TH PKWY") == dedication.street_key("SW 68TH PKWY")
    assert dedication.street_key("Walnut Terrace") == dedication.street_key("SW WALNUT TER")
    assert dedication.street_key(None) == ""


def test_tigard_matches_its_tsp_line_by_name_not_by_whichever_line_is_nearest() -> None:
    # The city drew 107th Ave 39 ft from Metro's line -- past the 30 ft a
    # position match allows -- and a differently named line right on top.
    named = _tigard_map([_tsp(60), _tsp(22)], [1, 3], ["107TH AVE", "WALNUT ST"])
    assert tigard_rank(named) == 1


def test_a_street_the_city_names_differently_reads_by_position() -> None:
    # Metro's "SW JAMES ST" is the city's "JAMES CT", drawn on top of it: no
    # line of Metro's name there, so position decides, as on main.
    james = _tigard_map([_tsp(22)], [0], ["JAMES CT"], street_names=("SW JAMES ST",))
    assert tigard_rank(james) == 0
    # An unnamed city line on top reads the same way.
    assert tigard_rank(_tigard_map([_tsp(22)], [1], [""], street_names=("SW JAMES ST",))) == 1
    # Position stays strict: a differently named line 39 ft off is not it.
    apart = _tigard_map([_tsp(60)], [0], ["JAMES CT"], street_names=("SW JAMES ST",))
    assert tigard_rank(apart) is None
    # An unranked line on top by position: unread.
    assert tigard_rank(_tigard_map([_tsp(22)], [None], ["HAINES ST"], street_names=("SW ATLANTA ST",))) is None


def test_tigard_matches_by_position_only_where_neither_map_names_the_street() -> None:
    near = _tigard_map([_tsp(22)], [0], [""], street_names=("",))
    assert tigard_rank(near) == 0
    # Position alone stays strict: abreast and within 30 ft of Metro's line.
    apart = _tigard_map([_tsp(60)], [0], [""], street_names=("",))
    assert tigard_rank(apart) is None


def test_one_missed_sample_point_does_not_leave_a_tigard_line_unread() -> None:
    # The city's line starts 22 ft along: the first four sample points have
    # no 107th Ave line beside them, the other five do. Until FOLLOWUPS 81
    # every point had to read, and the line took the deepest.
    late = _tigard_map([_tsp(21, x0=22.0)], [0], ["107TH AVE"])
    assert tigard_rank(late) == 0
    # A sample point with no Metro street beside it is passed over too.
    stub = LineString([(TX + 12, TY - 21), (TX + 500, TY - 21)])
    short = _tigard_map([_tsp(21)], [0], ["107TH AVE"], streets=(stub,))
    assert tigard_rank(short) == 0
    # No point with a street beside it at all: unread.
    far = LineString([(TX - 500, TY - 300), (TX + 500, TY - 300)])
    assert tigard_rank(_tigard_map([_tsp(21)], [0], ["107TH AVE"], streets=(far,))) is None


def test_a_tigard_line_no_point_reads_takes_its_streets_line_close_by() -> None:
    # The city drew 107th Ave 16 ft inside Metro's line and stopped it 58 ft
    # before the lot: past 60 ft of every point's foot on Metro's line, but
    # within 60 ft of the lot line's end.
    before = _tigard_map([_tsp(5, x1=-58.0)], [2], ["107TH AVE"])
    assert tigard_rank(before) == 2
    # Another street's line there does not stand in.
    other = _tigard_map([_tsp(5, x1=-58.0)], [2], ["WALNUT ST"])
    assert tigard_rank(other) is None


def test_two_classes_on_one_tigard_line_take_the_wider() -> None:
    # 107th Ave changes from Local to Collector halfway along the lot.
    split = _tigard_map([_tsp(21, x1=25.0), _tsp(21, x0=25.0)], [0, 2], ["107TH AVE", "107TH AVE"])
    assert tigard_rank(split) == 2
    county = _cmap([T_STREET], ["SW 107TH AVE"], (1500,), ranks=(0,))
    (got,) = dedication.measure([T_FRONT], TIGARD, [county, split])
    assert got[7]["street_class_tigard"] == "collector"


def test_an_unranked_tsp_line_on_the_street_leaves_the_tigard_line_unread() -> None:
    # A Freeway or an "Other" line among those read: the deepest distance.
    mixed = _tigard_map([_tsp(21, x1=25.0), _tsp(21, x0=25.0)], [0, None], ["107TH AVE", "107TH AVE"])
    assert tigard_rank(mixed) is None


def test_a_stretch_of_the_street_past_the_lot_is_not_read_for_it() -> None:
    # 107th Ave is Local beside the lot and turns Collector 10 ft past its
    # end (Pine St / 69th Ave at the corner): within 60 ft of the sample
    # points' feet, but beside none of them. The lot takes the Local row.
    corner = _tigard_map([_tsp(21, x1=60.0), _tsp(21, x0=60.0)], [0, 2], ["107TH AVE", "107TH AVE"])
    assert tigard_rank(corner) == 0


def test_an_unranked_stretch_past_the_lot_does_not_leave_it_unread() -> None:
    # An "Other" piece of 70th Ave beginning past the lot's end, 55 ft from
    # the nearest foot: not beside the line, so the Local reading stands.
    end = _tigard_map([_tsp(21, x1=60.0), _tsp(21, x0=60.0)], [0, None], ["107TH AVE", "107TH AVE"])
    assert tigard_rank(end) == 0


def _private_lot(city):
    """A lot line on SW Angus Ct, which Metro types a private road (1700)."""
    county = _cmap([T_STREET], ["SW ANGUS CT"], (1700,), ranks=(0,))
    maps = [county] if city is None else [county, city]
    (got,) = dedication.measure([T_FRONT], TIGARD, maps)
    return got


def _angus(tsps, ranks, names):
    return _tigard_map(tsps, ranks, names, street_names=("SW ANGUS CT",), types=(1700,))


def test_a_tigard_private_street_gives_up_nothing_only_where_both_maps_say_so(rules) -> None:
    # 18.910.020.E: "the term 'streets' shall mean 'public streets'"; a
    # private street's design is the City Engineer's (18.910.030.T.1) and
    # the TSP shows it no ultimate right-of-way. Metro types it private and
    # the city's line along it says PRIVATE: the line is not public.
    got = _private_lot(_angus([_tsp(21)], [PRIVATE_RANK], ["ANGUS CT"]))
    assert got[5] is False
    assert strip(rules, TIGARD, "RES-B", None, names=None, classes={"street_class_tigard": None}, public=False) == 0.0
    # No city line along it at all: the city does not call it public either.
    assert _private_lot(_angus([_tsp(300)], [0], ["ANGUS CT"]))[5] is False
    # A public street meeting the lot line end-on is not along it.
    across = LineString([(TX + 80, TY - 500), (TX + 80, TY + 500)])
    assert _private_lot(_angus([_tsp(21), across], [PRIVATE_RANK, 2], ["ANGUS CT", "HALL BLVD"]))[5] is False


def test_a_private_drive_does_not_take_the_arterial_at_its_mouth() -> None:
    # A mall entrance Metro types private, the city drawing no line for it,
    # meets Hall Blvd 10 ft past the lot line's end: the arterial is within
    # 60 ft of the points but runs across the drive, not beside it.
    mouth = LineString([(TX + 55, TY - 500), (TX + 55, TY + 500)])
    got = _private_lot(_angus([mouth], [3], ["HALL BLVD"]))
    assert got[5] is False and got[7]["street_class_tigard"] is None


def test_a_corner_cut_between_a_private_drive_and_an_arterial_measures_to_the_arterial() -> None:
    # The lot's corner cut-off where a private drive (5 ft out) meets Hall
    # Blvd (23 ft out at the cut's last sample point): beside neither, it may
    # be on both. The city classes Hall Blvd an Arterial, so the arterial's
    # row -- measured to Hall Blvd's line, not to the drive's 5 ft.
    drive = LineString([(TX - 500, TY - 5), (TX + 66, TY - 5)])
    hall = LineString([(TX + 71, TY - 500), (TX + 71, TY + 500)])
    county = _cmap([drive, hall], ["WASHINGTON SQUARE TARGET ENTR", "SW HALL BLVD"], (1700, 1500), ranks=(0, 3))
    city = _tigard_map(
        [hall], [3], ["HALL BLVD"], streets=(drive, hall), street_names=("WASHINGTON SQUARE TARGET ENTR", "SW HALL BLVD"),
        types=(1700, 1500),
    )
    cut = [TX + 30, TY, TX + 50, TY + 20, "F"]
    (got,) = dedication.measure([cut], TIGARD, [county, city])
    assert got[5] is True and got[7]["street_class_tigard"] == "arterial"
    assert got[4] == pytest.approx(23.0)


def test_a_private_drive_the_city_calls_public_measures_to_the_citys_line() -> None:
    # The city's public line runs beside the lot 55 ft out -- a street behind
    # a private frontage drive, not the drive: the half-width is to the
    # city's line, not to the drive's centre line 21 ft out.
    got = _private_lot(_angus([_tsp(55)], [1], ["ROSS ST"]))
    assert got[5] is True and got[4] == pytest.approx(55.0)
    # The city's line drawn on the drive itself (24 ft, 3 ft from Metro's):
    # the same road, so the nearer centre line, Metro's at 21 ft.
    got = _private_lot(_angus([_tsp(24)], [0], ["ANGUS CT"]))
    assert got[5] is True and got[4] == pytest.approx(21.0)


def test_a_street_metro_calls_private_and_tigard_public_takes_the_citys_row() -> None:
    # The city classes the street a Collector: its row, measured to Metro's line.
    got = _private_lot(_angus([_tsp(21)], [2], ["ANGUS CT"]))
    assert got[5] is True and got[4] == pytest.approx(21.0)
    assert got[7]["street_class_tigard"] == "collector"
    # Drawn 40 ft off and unnamed, but running along the line: still the city's.
    got = _private_lot(_angus([_tsp(55)], [1], [""]))
    assert got[5] is True and got[7]["street_class_tigard"] == "neighborhood_route"


def test_a_tigard_private_street_the_maps_disagree_on_otherwise_keeps_the_deepest_row(rules) -> None:
    # An unranked city line along it (a Freeway, an "Other").
    got = _private_lot(_angus([_tsp(21)], [None], ["ANGUS CT"]))
    assert got[5] is True and got[7]["street_class_tigard"] is None
    # The city's map missing from the snapshot: Metro alone is one source.
    got = _private_lot(None)
    assert got[5] is True and "street_class_tigard" not in got[7]
    assert strip(rules, TIGARD, "RES-B", 21.0, names=["ANGUS CT"], classes={}) == 43.0


def test_a_street_tigard_calls_private_and_metro_public_takes_the_local_row(rules) -> None:
    # The two maps disagree: the wider reading, the Local row (54 ft, 27 to
    # the centre line), never nothing.
    county = _cmap([T_STREET], ["SW 107TH AVE"], (1500,), ranks=(0,))
    rank = class_rank_of("PRIVATE")
    assert rank == PRIVATE_RANK
    city = _tigard_map([_tsp(21)], [rank], ["107TH AVE"])
    (got,) = dedication.measure([T_FRONT], TIGARD, [county, city])
    assert got[5] is True and got[7]["street_class_tigard"] == "local"
    assert tigard(rules, "local", half=21.0) == pytest.approx(6.0)


def class_rank_of(value: str) -> int | None:
    from flats.geom.street_class import class_rank

    return class_rank(value, CLASS_MAPS["street_class_tigard"])


# --- the rule ------------------------------------------------------------


def test_the_rule_without_a_named_list_reads_classes() -> None:
    rule = dedication.Rule(classes={"local": 25.0, "arterial": 45.0}, class_by="washington_county", named=(), other=None)
    assert rule.required(None, {"street_class_washington": "local"}) == 25.0
    # A class the zone does not state is unread.
    assert rule.required(None, {"street_class_washington": "collector"}) == 45.0
    # No class_by: no map is read.
    blind = dedication.Rule(classes={"local": 25.0, "arterial": 45.0}, class_by=None, named=(), other=None)
    assert blind.required(None, {"street_class_washington": "local"}) == 45.0


def test_the_rule_with_a_named_list_and_classes_reads_both() -> None:
    rule = dedication.Rule(
        classes={"local": 20.0, "arterial": 40.0}, class_by="washington_county", named=(("KING RD", 50.0),), other=None
    )
    assert rule.required(["KING RD"], {}) == 50.0
    assert rule.required(["ELM ST"], {"street_class_washington": "local"}) == 20.0
    assert rule.deepest() == 50.0


# --- measuring -------------------------------------------------------------


def _cmap(lines, names, types, ranks=None, key="street_class_washington", layer=WASHCO) -> ClassMap:
    return ClassMap(
        serves=(layer,),
        lines=Lines.build(lines, [""] * len(lines)),
        kinds=("",) * len(lines),
        streets=Lines.build(lines, names),
        types=types,
        ranks=ranks or (None,) * len(lines),
        key=key,
    )


def test_the_half_width_is_the_nearest_centreline_distance() -> None:
    street = LineString([(X0 - 500, Y0 - 30), (X0 + 500, Y0 - 30)])
    cmap = _cmap([street], ["SW BULL MOUNTAIN RD"], (1500,))
    width, public, names = dedication.read_line(FRONT[:4], cmap)
    assert public and width == pytest.approx(30.0) and names == ("BULL MOUNTAIN RD",)
    private = ClassMap(**{**cmap.__dict__, "types": (1700,)})
    assert dedication.half_width_ft(FRONT[:4], private) == (None, False)
    far = LineString([(X0 - 500, Y0 - 400), (X0 + 500, Y0 - 400)])
    nothing = ClassMap(**{**cmap.__dict__, "streets": Lines.build([far], [""])})
    assert dedication.read_line(FRONT[:4], nothing) == (None, True, None)


def test_a_stub_no_centreline_runs_beside_reads_the_nearest_one() -> None:
    cross = LineString([(X0 + 20, Y0 - 500), (X0 + 20, Y0 - 5)])
    cmap = _cmap([cross], ["SW 131ST AVE"], (1500,))
    stub = [X0 + 18, Y0, X0 + 22, Y0]
    width, public, names = dedication.read_line(stub, cmap)
    assert public and width is not None and 5.0 <= width <= 20.0
    assert names == ("131ST AVE",)
    private = ClassMap(**{**cmap.__dict__, "types": (1700,)})
    assert dedication.half_width_ft(stub, private) == (None, False)


def test_measure_reads_width_name_and_every_class_map_for_the_layer() -> None:
    street = LineString([(X0 - 500, Y0 - 22), (X0 + 500, Y0 - 22)])
    county = _cmap([street], ["SW EDY RD"], (1400,), ranks=(2,))
    sherwood = _cmap([street], ["SW EDY RD"], (1400,), ranks=(0,), key="street_class_sherwood", layer=SHERWOOD)
    (got,) = dedication.measure([FRONT], SHERWOOD, [county, sherwood])
    assert got[4] == pytest.approx(22.0) and got[5] is True and got[6] == ["EDY RD"]
    assert got[7] == {"street_class_washington": "collector", "street_class_sherwood": "local"}
    # In the county's own layer Sherwood's map is not read.
    (county_only,) = dedication.measure([FRONT], WASHCO, [county, sherwood])
    assert county_only[7] == {"street_class_washington": "collector"}


def _two_maps(tsp, tsp_names, ranks, streets, street_names) -> ClassMap:
    return ClassMap(
        serves=(WASHCO,),
        lines=Lines.build(tsp, tsp_names),
        kinds=("",) * len(tsp),
        streets=Lines.build(streets, street_names),
        types=(1500,) * len(streets),
        ranks=ranks,
        key="street_class_washington",
    )


# The front line reads the local class off a TSP line that stops at the
# corner; the corner cut-off beyond it has no TSP line abreast.
EDY = LineString([(X0 - 500, Y0 - 22), (X0 + 500, Y0 - 22)])
EDY_TSP = LineString([(X0 - 500, Y0 - 22), (X0 + 50, Y0 - 22)])
CUT = [X0 + 50, Y0, X0 + 70, Y0, "F"]


def test_a_corner_piece_takes_the_class_read_for_its_street_on_the_lot() -> None:
    cmap = _two_maps([EDY_TSP], ["SW EDY RD"], (0,), [EDY], ["SW EDY RD"])
    assert dedication.edge_rank(CUT, cmap) is None
    front, cut = dedication.measure([FRONT, CUT], WASHCO, [cmap])
    assert front[6] == cut[6] == ["EDY RD"]
    assert front[7] == cut[7] == {"street_class_washington": "local"}


def test_a_piece_whose_street_is_read_nowhere_else_on_the_lot_stays_unread() -> None:
    cmap = _two_maps([EDY_TSP], ["SW EDY RD"], (0,), [EDY], ["SW EDY RD"])
    (cut,) = dedication.measure([CUT], WASHCO, [cmap])
    assert cut[6] == ["EDY RD"] and cut[7] == {"street_class_washington": None}


_CROSS = LineString([(X0 + 82, Y0 - 500), (X0 + 82, Y0 + 500)])
_CHORD = [X0 + 50, Y0, X0 + 60, Y0 + 10, "F"]
_SIDE = [X0 + 60, Y0 + 10, X0 + 60, Y0 + 100, "F"]


def test_a_piece_on_two_read_streets_takes_the_deeper() -> None:
    # A corner lot: the cut-off between the two street lines runs beside
    # neither street, so it may be on either. Edy Rd reads local on the
    # front, 150th Ave collector on the flank: the piece takes the collector,
    # the deeper of the two (coordinator ruling 2026-10-14).
    cmap = _two_maps(
        [EDY_TSP, _CROSS], ["SW EDY RD", "SW 150TH AVE"], (0, 2), [EDY, _CROSS], ["SW EDY RD", "SW 150TH AVE"]
    )
    front, cut, flank = dedication.measure([FRONT, _CHORD, _SIDE], WASHCO, [cmap])
    assert front[7] == {"street_class_washington": "local"}
    assert flank[7] == {"street_class_washington": "collector"}
    assert cut[6] == ["150TH AVE", "EDY RD"]
    assert cut[7] == {"street_class_washington": "collector"}


def test_a_piece_on_two_streets_one_unread_stays_unread() -> None:
    # The same corner, but the lot has no flank line on 150th Ave, so that
    # street is read on no other line of the lot: the piece may be on an
    # unread street and keeps the worst case.
    cmap = _two_maps(
        [EDY_TSP, _CROSS], ["SW EDY RD", "SW 150TH AVE"], (0, 2), [EDY, _CROSS], ["SW EDY RD", "SW 150TH AVE"]
    )
    front, cut = dedication.measure([FRONT, _CHORD], WASHCO, [cmap])
    assert front[7] == {"street_class_washington": "local"}
    assert cut[6] == ["150TH AVE", "EDY RD"]
    assert cut[7] == {"street_class_washington": None}


def test_a_piece_keeps_a_busier_class_its_own_points_read() -> None:
    # The cut-off's far half is abreast of a collector stretch: the piece is
    # unread (its points disagree), and takes the collector, not the local
    # class its street reads on the front line.
    collector = LineString([(X0 + 60, Y0 - 22), (X0 + 500, Y0 - 22)])
    cmap = _two_maps([EDY_TSP, collector], ["SW EDY RD", "SW EDY RD"], (0, 2), [EDY], ["SW EDY RD"])
    assert dedication.edge_rank(CUT, cmap) is None
    front, cut = dedication.measure([FRONT, CUT], WASHCO, [cmap])
    assert front[7] == {"street_class_washington": "local"}
    assert cut[7] == {"street_class_washington": "collector"}


def test_a_layer_with_no_map_measures_nothing() -> None:
    assert dedication.measure([FRONT], OREGON_CITY, []) == []


# --- reach ---------------------------------------------------------------


def test_every_layer_a_dedication_reaches_is_measured(layers) -> None:
    """A lot gives up a strip only where its line was measured; a layer the
    bridge skips gives every line the whole distance. So every layer whose
    zones state a distance, and every layer whose map carries a pocket of one,
    must be in :data:`dedication.LAYERS`."""

    def states(layer) -> bool:
        return any(f in layer.defaults for f in dedication.FIELDS) or any(
            f in zone.values for zone in layer.zones.values() for f in dedication.FIELDS
        )

    stating = {lid for lid, layer in layers.items() if states(layer)}
    # + unincorporated Multnomah's urban MR-4 and LR zones, 2026-11-29 (FOLLOWUPS 232).
    assert stating == {
        WASHCO, SHERWOOD, KING_CITY, OREGON_CITY, MILWAUKIE, TIGARD, HILLSBORO, WEST_LINN, CLACKAMAS,
        MULTCO, GRESHAM, "or/clackamas/wilsonville",
        # + Gladstone and Sandy, 2026-11-30 (lane dedicate-sandy-glad).
        "or/clackamas/gladstone", "or/clackamas/sandy",
        # + Forest Grove, 2026-12-09 (lane forest-grove-streets).
        "or/washington/forest-grove",
        # + Molalla, 2026-12-17 (lane molalla-streets): TSP Table 14 by class.
        "or/clackamas/molalla",
    }
    reached = set(stating)
    for lid, layer in layers.items():
        for ruling in layer.zone_rulings.values():
            if ruling.outcome == "pocket" and ruling.of in stating:
                reached.add(lid)
    assert {lid for lid in reached if not dedication.applies(lid)} == set()
    assert not dedication.applies("or/multnomah/portland")
    assert not dedication.applies(None)


def test_every_class_by_names_a_map_with_buckets() -> None:
    for by, key in dedication.CLASS_BY_MAP.items():
        assert key in CLASS_MAPS, by
        assert key in dedication.BUCKETS, by
        assert key in dedication.READS, by


# --- Clackamas County, ZDO 1007 (FOLLOWUPS 229) ---------------------------

CLACK_DOCS = pathlib.Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "clackamas" / "_unincorporated"


def _clack_line(doc: str, n: int) -> str:
    return " ".join(CLACK_DOCS.joinpath(f"{doc}.txt").read_text(encoding="utf-8").splitlines()[n - 1].split())


def test_the_clackamas_widths_are_the_stored_ones() -> None:
    """Each width the county layer holds as text is on the stored line it
    cites (the three Figure 5-1 widths are pictures, held ``drawn``)."""
    assert "quadplexes" in _clack_line("zdo.1007", 5) and "Roadway Standards" in _clack_line("zdo.1007", 5)
    assert _clack_line("roadway.225", 49) == (
        "Std R/W = Dedicate half street right-of-way per Section 225.5.a and 225.5.b"
    )
    assert _clack_line("roadway.c110", 39) == "URBAN 54 32 2 16 BOlH SIDES 5 5"
    assert _clack_line("roadway.c110", 46) == "URBAN COMMERCIAL 60 32 2 16 BOlH SIDES 5 7"
    assert _clack_line("roadway.c130", 44).startswith("UBRAN 54 36 2 6 12 0 W ADD' L R/W")
    assert _clack_line("comp.10.sv1", 25) == "61' -63'"
    assert _clack_line("comp.10.crc3", 33).startswith("154 , 158' ROW WITH UTILITY EASEMENTS")
    assert _clack_line("comp.10.crc8", 26) == "96'"
    assert _clack_line("comp.10.crc9", 25) == "74'"
    assert "82 '" in _clack_line("comp.10.crc10", 26)
    assert "Battin Road" in _clack_line("comp.10.crc10", 35)
    # McLoughlin Boulevard: every section of Figures 10-MC-1 and 10-MC-2.
    assert "shall be required during development review" in _clack_line("comp.10.mc-streets", 9)
    for doc, first in (("comp.10.mc1", (48, 99, 149)), ("comp.10.mc2", (25, 37, 54))):
        for n in first:
            assert [_clack_line(doc, n + k) for k in range(3)] in (
                ["36.6 m", "(120')", "RIGHT OF WAY"],
                ["36.6 m UTI LI TY EASEM ENT ( 1 ' )", "(120')", "RI GHT OF WAY"],
                ["36.6 m", "(120')", "RI GHT OF WAY"],
            ), (doc, n)


def test_the_clackamas_rule_holds_half_of_each_printed_width(rules) -> None:
    rule = dedication.rule_of(rules.resolve(CLACKAMAS, "R10"))
    assert rule is not None and rule.class_by == "clackamas_county"
    assert dict(rule.classes) == {"local": 27.0, "collector": 52.5, "minor_arterial": 61.0, "major_arterial": 53.0}
    assert dict(rule.named) == {
        "SUNNYSIDE RD": 79.0, "FULLER RD": 48.0, "CON BATTIN RD": 37.0, "BATTIN RD": 41.0, "MCLOUGHLIN BLVD": 60.0,
    }
    assert rule.unstated == ("132ND AVE",)
    # An unread name and 132nd Avenue take the deepest; an unread class on a
    # street whose name is read, the widest class row.
    assert rule.deepest() == 79.0
    assert rule.required(None, _clack("local")) == 79.0
    assert rule.required(["OAK ST"], _clack(None)) == 61.0


def test_the_clackamas_map_is_the_spacing_map_read_for_the_dedication() -> None:
    from flats.geom import driveway_spacing as ds

    spec = CLASS_MAPS["street_row_clackamas"]
    assert spec.dataset == "street_class_clackamas" and not spec.access
    assert dict(spec.rank) == dict(ds.SPACING_MAPS["street_class_clackamas"].rank)
    # C110 is the Local/Connector sheet.
    assert dedication.BUCKETS["street_row_clackamas"] == {
        0: "local", 1: "local", 2: "collector", 3: "minor_arterial", 4: "major_arterial",
    }
    assert dedication.CLASS_BY_MAP["clackamas_county"] == "street_row_clackamas"
    # + Molalla's county pockets, 2026-12-09 (molalla-encode).
    assert dedication.READS["street_row_clackamas"] == (CLACKAMAS, "or/clackamas/happy-valley", "or/clackamas/molalla")
    # Its streets keep Metro's whole file, so county lots far from Milwaukie
    # (and the Milwaukie R-MD pocket lots) are measured.
    assert dedication.STREETS_FROM[CLACKAMAS] == "street_row_clackamas" and spec.unlisted is not None
    # Happy Valley's retained VR57 lot takes the county's answer (a pocket).
    assert dedication.STREETS_FROM["or/clackamas/happy-valley"] == "street_row_clackamas"


def _clack(cls: str | None) -> dict[str, str | None]:
    return {"street_row_clackamas": cls}


@pytest.mark.parametrize(
    "zone, cls, name, half, due",
    [
        ("R10", "local", "SE OAK ST", 25.0, 2.0),
        ("R10", "local", "SE OAK ST", 27.0, 0.0),
        ("R7", "collector", "SE KING RD", 30.0, 22.5),
        ("R7", "minor_arterial", "SE KING RD", 40.0, 21.0),
        ("R7", "major_arterial", "SE HARMONY RD", 40.0, 13.0),
        # A class the map does not read takes the widest class row (a minor
        # arterial's 122 ft); a street whose name is read is not one of the
        # named ones, whose rows are deeper.
        ("R10", None, "SE OAK ST", 30.0, 31.0),
        # By name: Fuller Road is LOCAL on the county map in stretches.
        ("R10", "local", "SE FULLER RD", 25.0, 23.0),
        ("R10", "major_arterial", "SE SUNNYSIDE RD", 50.0, 29.0),
        ("R10", "collector", "SE 132ND AVE", 30.0, 49.0),
        # McLoughlin Boulevard, a state highway the county map does not
        # draw: Figures 10-MC-1/2's 120 ft, not the deepest 79 a side.
        ("R7", None, "SE MCLOUGHLIN BLVD", 40.0, 20.0),
        ("HDR", None, "SE MCLOUGHLIN BLVD", 60.0, 0.0),
        # Sunnyside Village: every village street to Figure 10-SV-1.
        ("VR57", "local", "SE VILLAGE DR", 25.0, 6.5),
        ("VR45", "local", "SE VILLAGE DR", 25.0, 6.5),
        ("VA", "local", "SE VILLAGE DR", 25.0, 6.5),
        # Commercial districts: C110's URBAN COMMERCIAL row.
        ("RCC", "local", "SE OAK ST", 25.0, 5.0),
        ("C3", "local", "SE OAK ST", 25.0, 5.0),
        # The Fuller Road Station Community: Type "D", 82 ft.
        ("SCMU", "local", "SE OAK ST", 25.0, 16.0),
        # A residential district's collector is not widened by zone.
        ("VR57", "collector", "SE OAK ST", 30.0, 22.5),
    ],
)
def test_a_clackamas_lot_gives_up_its_half_street(rules, zone, cls, name, half, due) -> None:
    assert strip(rules, CLACKAMAS, zone, half, names=[dedication.street_key(name)], classes=_clack(cls)) == (
        pytest.approx(due)
    )


def test_a_clackamas_line_unmeasured_gives_up_the_whole_distance(rules) -> None:
    assert strip(rules, CLACKAMAS, "R10", None, names=["OAK ST"], classes=_clack("local")) == 27.0
    assert dedication.applies(CLACKAMAS)


def test_a_cc_lot_inside_the_fuller_road_station_community_takes_type_d(rules) -> None:
    """ZDO Map 1005-1's Station Area Boundary, traced (``drawn: true``): a CC
    lot inside it builds its local streets to Figure 10-CRC-10's Type "D",
    82 ft; outside, C110's URBAN COMMERCIAL 60 ft."""
    outside = dedication.rule_of(rules.resolve(CLACKAMAS, "CC"))
    inside = dedication.rule_of(rules.resolve(CLACKAMAS, "CC", ("fuller_road_station_community",)))
    assert outside is not None and dict(outside.classes)["local"] == 30.0
    assert inside is not None and dict(inside.classes)["local"] == 41.0
    assert "82 '" in _clack_line("comp.10.crc10", 26)
    area = json.loads(
        (pathlib.Path(__file__).resolve().parents[1] / "config" / "areas" / "or" / "clackamas" / "_unincorporated"
         / "fuller-road-station-community.geojson").read_text(encoding="utf-8")
    )
    assert area["source"]["drawn"] is True
    assert area["crs"]["properties"]["name"].endswith("2913")


def test_132nd_south_of_sunnyside_is_barred_by_its_collector_row() -> None:
    """Comprehensive Plan 10.MM.4.1 bans new residential driveways on 132nd
    Avenue south of Sunnyside Road. The county inventory classes that whole
    stretch COLLECTOR, a class the spacing entry bars, so a lot fronting only
    it is blocked (YELLOW with the access flag)."""
    from flats.geom import driveway_spacing as ds

    assert _clack_line("comp.10.sc-streets", 3).startswith("10.MM.4.1 No new residential driveway accesses")
    assert _clack_line("comp.10.sc-streets", 4) == "Avenue south of Sunnyside Road."
    entry = ds.load_rules()[CLACKAMAS]
    assert entry.classes["COLLECTOR"] == "collector" and "collector" in entry.frontage
    assert ds.chain_answer(400.0, [], "collector", entry) == ds.BLOCKED


# --- the lot area the strip takes (FOLLOWUPS 77) ---------------------------


class _Line:
    def __init__(self, x1, y1, x2, y2, ft):
        self.x1, self.y1, self.x2, self.y2, self.dedication_ft = x1, y1, x2, y2, ft


LOT_BOX = shapely.box(X0, Y0, X0 + 50, Y0 + 100)


def test_the_strip_area_is_the_strip_laid_into_the_lot() -> None:
    assert dedication.strip_sqft([_Line(X0, Y0, X0 + 50, Y0, 4.5)], LOT_BOX) == pytest.approx(225.0)
    assert dedication.strip_sqft([_Line(X0, Y0, X0 + 50, Y0, 0.0)], LOT_BOX) == 0.0
    assert dedication.strip_sqft([], LOT_BOX) == 0.0
    assert dedication.strip_sqft([_Line(X0, Y0, X0 + 50, Y0, 4.5)], None) == 0.0


def test_a_corner_the_two_strips_share_counts_once() -> None:
    lines = [_Line(X0, Y0, X0 + 50, Y0, 5.0), _Line(X0 + 50, Y0, X0 + 50, Y0 + 100, 3.0)]
    assert dedication.strip_sqft(lines, LOT_BOX) == pytest.approx(5 * 50 + 3 * 100 - 5 * 3)


def test_the_bridge_measures_the_strip_the_envelope_takes(rules) -> None:
    from flats.ingest.quadfit import dedicated_sqft

    lot = lot_from_row(row(20.5, "local"))
    assert dedicated_sqft(lot, rules.resolve(WASHCO, "R-6")) == pytest.approx(4.5 * 50)
    assert dedicated_sqft(lot_from_row(row(40.0, "local")), rules.resolve(WASHCO, "R-6")) == 0.0
    # A code with no distance to the centre line takes no strip.
    assert dedicated_sqft(lot, rules.resolve("or/washington/beaverton", "MR")) == 0.0


@pytest.mark.parametrize(
    "zone", ["R-5", "R-6", "R-9", "R-15", "R-24", "R-25+", "TO:R9-12", "TO:R12-18", "TO:R18-24"]
)
def test_washington_county_reads_the_parent_lot_before_the_dedication(rules, zone) -> None:
    assert rules.resolve(WASHCO, zone).get(dedication.LOT_AREA_FIELD) is True


def test_milwaukie_lets_a_dedication_take_a_lot_below_its_minimum(rules) -> None:
    assert rules.resolve(MILWAUKIE, "R-MD").get(dedication.LOT_AREA_FIELD) is True


@pytest.mark.parametrize(
    ("layer", "zone"),
    [
        (OREGON_CITY, "R-10"),
        (SHERWOOD, "MDRL"),
        (TIGARD, "RES-A"),
        (KING_CITY, "R-9"),
        (HILLSBORO, "R-10"),
        (WEST_LINN, "R-10"),
    ],
)
def test_elsewhere_the_strip_comes_off_the_minimum_lot_area(rules, layer, zone) -> None:
    got = rules.resolve(layer, zone)
    assert dedication.rule_of(got) is not None, (layer, zone)
    assert got.get(dedication.LOT_AREA_FIELD) is None, (layer, zone)


# --- a tax lot drawn over the road (FOLLOWUPS 67 (b)) ----------------------
#
# Rural Washington County lots are often drawn to the road's centre line, or
# past it. The strip is the stated distance off the centre line on the lot's
# side, so a centre line on the lot's side of the lot line ADDS its distance:
# read as a negative half-width.


def _over_road(y_off: float) -> ClassMap:
    street = LineString([(X0 - 500, Y0 + y_off), (X0 + 500, Y0 + y_off)])
    return _two_maps([EDY_TSP], ["SW EDY RD"], (0,), [street], ["SW EDY RD"])


def test_a_centre_line_inside_the_lot_reads_negative() -> None:
    (got,) = dedication.measure([FRONT], WASHCO, [_over_road(6.0)], lot=LOT_BOX)
    assert got[4] == pytest.approx(-6.0)
    # Past the street across the lot line it reads as before.
    (out,) = dedication.measure([FRONT], WASHCO, [_over_road(-22.0)], lot=LOT_BOX)
    assert out[4] == pytest.approx(22.0)
    # Without the lot's shape the side is unknown: the unsigned reading.
    (bare,) = dedication.measure([FRONT], WASHCO, [_over_road(6.0)])
    assert bare[4] == pytest.approx(6.0)


def test_the_side_is_read_whichever_way_the_line_runs() -> None:
    backwards = [X0 + 50, Y0, X0, Y0, "F"]
    (got,) = dedication.measure([backwards], WASHCO, [_over_road(6.0)], lot=LOT_BOX)
    assert got[4] == pytest.approx(-6.0)


def test_a_lot_over_the_road_gives_up_the_distance_plus_the_overlap(rules) -> None:
    # A local street, 25 ft to centre line: the centre line 6 ft inside the
    # lot puts the new line 31 ft in from the lot line, not 19.
    local = {"street_class_washington": "local"}
    assert strip(rules, WASHCO, "R-6", -6.0, classes=local) == pytest.approx(31.0)
    assert strip(rules, WASHCO, "R-6", 6.0, classes=local) == pytest.approx(19.0)


def test_the_bridge_reads_the_side_off_the_lot_shape(tmp_path, monkeypatch) -> None:
    from flats.ingest import quadfit

    r = row(None, None)
    monkeypatch.setattr(quadfit, "load_class_maps", lambda sources: [_over_road(6.0)])
    quadfit.with_local_street([r], tmp_path)
    (got,) = json.loads(r["road_widths_json"])
    assert got[4] == pytest.approx(-6.0)


def test_durham_reads_the_curb_return_either_way(monkeypatch) -> None:
    # Durham's curb return reads the half-width as a distance, unsigned: a
    # negative one is the same street, not a missing one.
    from flats.ingest import quadfit

    seen: list[dict[str, float]] = []

    def fake(edges_json, bearings, network, width, half_widths):
        seen.append(dict(half_widths))
        return None

    monkeypatch.setattr(quadfit, "maximum_clearance_ft", fake)
    monkeypatch.setattr(quadfit, "load_street_network", lambda streets: object())
    r = {
        "jurisdiction": "durham",
        "zone": "SDR",
        "edges_json": json.dumps(EDGES),
        "road_widths_json": json.dumps([[*dedication.key(*FRONT[:4]), -6.0, True, ["UPPER BOONES FERRY RD"], {}]]),
    }
    monkeypatch.setattr(quadfit, "_layer_id", lambda row: "or/washington/durham")
    quadfit._durham_apron_clearance_column([r], __import__("pathlib").Path("."))
    assert seen == [{"UPPER BOONES FERRY RD": 6.0}]


# --- a stretch of a named street (FOLLOWUPS 77) -----------------------------
#
# Milwaukie Table 19.501.2.A and King City 16.80.060 A.2 limit some rows to
# one stretch of the street. A row holds unless the line is read OFF it.

MX, MY = 7_652_000.0, 655_000.0


def _milwaukie_map(streets, names) -> ClassMap:
    return ClassMap(
        serves=(MILWAUKIE,),
        lines=Lines.build(list(streets), list(names)),
        kinds=("",) * len(streets),
        streets=Lines.build(list(streets), list(names)),
        types=(1500,) * len(streets),
        ranks=(None,) * len(streets),
        key="street_class_milwaukie",
    )


FIRWOOD = LineString([(MX - 3000, MY), (MX + 3000, MY)])
FIFTY_FIFTH = LineString([(MX, MY - 500), (MX, MY + 500)])
STANLEY = LineString([(MX + 1000, MY - 500), (MX + 1000, MY + 500)])
FIRWOOD_ROW = "Firwood Street (55th Ave. to Stanley Ave.)"


def _on_firwood(x: float, streets=None, names=None) -> bool | None | str:
    cmap = _milwaukie_map(
        streets or [FIRWOOD, FIFTY_FIFTH, STANLEY], names or ["SE FIRWOOD ST", "SE 55TH AVE", "SE STANLEY AVE"]
    )
    edge = [MX + x, MY + 30, MX + x + 50, MY + 30, "F"]
    (got,) = dedication.measure([edge], MILWAUKIE, [cmap], stretches=(FIRWOOD_ROW,))
    assert got[6] == ["FIRWOOD ST"]
    return got[8].get(FIRWOOD_ROW, "absent")


def test_the_printed_stretches_read_as_stretches() -> None:
    stretch = dedication.Stretch
    assert dedication.stretch_of(FIRWOOD_ROW) == stretch("FIRWOOD ST", "between", ("55TH AVE", "STANLEY AVE"))
    assert dedication.stretch_of("River Road (south of Lark St.)") == stretch("RIVER RD", "south", ("LARK ST",))
    assert dedication.stretch_of("131st Avenue (between Beef Bend Road and Fischer Road)") == stretch(
        "131ST AVE", "between", ("BEEF BEND RD", "FISCHER RD")
    )
    harrison = dedication.stretch_of("Harrison Street (Milwaukie Expressway to 44th Ave.)")
    assert harrison is not None and harrison.ends == ("MILWAUKIE EXPY", "44TH AVE")
    assert dedication.stretch_of("King Road") is None


def test_every_bracketed_row_reads_as_a_stretch(rules) -> None:
    from flats.ingest.quadfit import stretch_labels

    got = stretch_labels()
    # 18 of Milwaukie's 29 rows, King City's three "between" rows, and the
    # 33 of Hillsboro's 38 whose bracket reads as "A to B" or "east of A" (an
    # end the bridge cannot find, "city boundary", leaves the row holding).
    # 54 -> 58 on 2026-11-28 (rel12, FOLLOWUPS 205 item 5): Hillsboro's four
    # rows printed with a quadrant but no readable stretch (NW Brogden St, SE
    # Elm St, SE Maple Ct, NE Birchwood Ln) are read for their quadrant.
    # 58 -> 60 on 2026-11-29 (FOLLOWUPS 205 item 5): the Padgett row held on
    # NW 10th Ave (Padgett to Donelson) and NW Donelson St.
    # 60 -> 61 on 2026-11-30 (cards-wash, coordinator call
    # 2026-11-30-north-bethany-springville-53ft): North Bethany's
    # NW Springville Road row, read for its compass word.
    # 61 -> 64 on 2026-12-04 (cedar-mill-roads, coordinator call
    # 2026-12-04-cedar-mill-asc12-98ft): Cedar Mill ASC 12's Murray, Barnes
    # and Cornell 98 ft rows, read through the drawn-area lever.
    # 64 -> 65 on 2026-12-10 (cards-live-wash, coordinator call
    # 2026-12-10-north-bethany-road-a-39ft): North Bethany's NW Shackelford
    # Road row, read for its compass word as Springville's is.
    assert len(got) == 65
    for zone, layer in (("R-MD", MILWAUKIE), ("KTTC", KING_CITY)):
        for label, _ in rules.resolve(layer, zone).get(dedication.NAMED_FIELD):
            if "(" in str(label):
                assert dedication.stretch_of(label) is not None, label
                assert label in got


def test_a_line_on_the_stretch_reads_on_and_one_past_its_end_reads_off() -> None:
    assert _on_firwood(400.0) is True
    assert _on_firwood(2000.0) is False
    assert _on_firwood(-800.0) is False
    # Within 60 ft past the end street: still on.
    assert _on_firwood(1020.0) is True


def test_a_stretch_whose_end_street_is_not_found_is_unread() -> None:
    assert _on_firwood(2000.0, [FIRWOOD, FIFTY_FIFTH], ["SE FIRWOOD ST", "SE 55TH AVE"]) is None


def test_an_end_street_crossing_twice_leaves_the_stretch_unread() -> None:
    twice = LineString([(MX + 2500, MY - 500), (MX + 2500, MY + 500)])
    got = _on_firwood(
        2000.0,
        [FIRWOOD, FIFTY_FIFTH, STANLEY, twice],
        ["SE FIRWOOD ST", "SE 55TH AVE", "SE STANLEY AVE", "SE STANLEY AVE"],
    )
    assert got is None


def test_a_side_stretch_reads_by_the_side_of_its_end_street() -> None:
    river = LineString([(MX, MY - 3000), (MX, MY + 3000)])
    lark = LineString([(MX - 500, MY), (MX + 500, MY)])
    cmap = _milwaukie_map([river, lark], ["SE RIVER RD", "SE LARK ST"])
    label = "River Road (south of Lark St.)"

    def at(y: float) -> bool | None:
        edge = [MX + 30, MY + y, MX + 30, MY + y + 50, "F"]
        (got,) = dedication.measure([edge], MILWAUKIE, [cmap], stretches=(label,))
        return got[8][label]

    assert at(-600.0) is True
    assert at(500.0) is False
    assert at(20.0) is True


def _named_strip(rules, layer, zone, names, on) -> float:
    """The named table's own strip (Milwaukie's 19.708 floor hidden)."""
    r = row(0.0, None, names=names, classes={})
    entry = json.loads(r["road_widths_json"])[0]
    r["road_widths_json"] = json.dumps([[*entry, on]])
    lot = lot_from_row(r)
    res = _TableOnly(rules.resolve(layer, zone))
    (front,) = [e for e in dedicated(lot.edges, res).edges if e.cls is EdgeClass.front]
    return front.dedication_ft


def test_milwaukie_a_line_off_the_stretch_takes_none(rules) -> None:
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["FIRWOOD ST"], {FIRWOOD_ROW: False}) == 0
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["FIRWOOD ST"], {FIRWOOD_ROW: True}) == 25
    # Unread, or not read at all: the row holds.
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["FIRWOOD ST"], {FIRWOOD_ROW: None}) == 25
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["FIRWOOD ST"], {}) == 25


def test_harrison_takes_the_row_whose_stretch_it_is_on(rules) -> None:
    east = "Harrison Street (Milwaukie Expressway to 44th Ave.)"
    west = "Harrison Street (Milwaukie Expressway to McLoughlin Blvd.)"
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["HARRISON ST"], {east: False, west: True}) == 30
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["HARRISON ST"], {east: True, west: False}) == 40
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["HARRISON ST"], {east: False, west: None}) == 30
    assert _named_strip(rules, MILWAUKIE, "R-MD", ["HARRISON ST"], {east: False, west: False}) == 0


def test_king_city_off_the_stretch_takes_all_other_streets(rules) -> None:
    label = "131st Avenue (between Beef Bend Road and Fischer Road)"
    assert _named_strip(rules, KING_CITY, "KTTC", ["131ST AVE"], {label: False}) == 25
    assert _named_strip(rules, KING_CITY, "KTTC", ["131ST AVE"], {label: None}) == 33
    # A line that may be on a second street keeps that one's distance.
    assert _named_strip(rules, KING_CITY, "KTTC", ["131ST AVE", "FISCHER RD"], {label: False}) == 33


def test_a_jog_in_the_lot_line_square_to_the_street_reads_the_street_across_it() -> None:
    """Washington County 1S212AD01301 (R-15): the front line steps 10 ft in,
    square to Johnson St, whose centre line runs a few degrees off the lot
    line. The jog's nearest centreline point stands a hair past its inward
    side, off the lot: the road is not drawn into the lot, and the jog read
    as though it were cut an 80 ft strip round a 10 ft line (FOLLOWUPS 158)."""
    lot = shapely.Polygon(
        [(X0, Y0), (X0 + 100, Y0), (X0 + 100, Y0 + 10), (X0 + 120, Y0 + 10), (X0 + 120, Y0 + 200), (X0, Y0 + 200)]
    )
    johnson = LineString([(X0 - 500, Y0 - 24 + 28.0), (X0 + 500, Y0 - 24 - 28.0)])
    cmap = _cmap([johnson], ["SW JOHNSON ST"], (1450,))
    jog = [X0 + 100, Y0, X0 + 100, Y0 + 10, "F"]
    width, _, _ = dedication.read_line(jog, cmap, lot=lot)
    assert width is not None and width > 0
    # A line the centre runs across inside the lot still reads negative.
    over = LineString([(X0 - 500, Y0 + 6), (X0 + 500, Y0 + 6)])
    (got,) = dedication.measure([FRONT], WASHCO, [_cmap([over], ["SW EDY RD"], (1500,))], lot=LOT_BOX)
    assert got[4] == pytest.approx(-6.0)


def test_measure_names_the_lines_the_jog_reading_read_across_the_street() -> None:
    """rel11 move read G1: a bound can name a lot the jog reading moved only
    where the row says so. ``jogs`` gets the jog's key and nothing else; the
    rows are the same with or without it."""
    lot = shapely.Polygon(
        [(X0, Y0), (X0 + 100, Y0), (X0 + 100, Y0 + 10), (X0 + 120, Y0 + 10), (X0 + 120, Y0 + 200), (X0, Y0 + 200)]
    )
    johnson = LineString([(X0 - 500, Y0 - 24 + 28.0), (X0 + 500, Y0 - 24 - 28.0)])
    maps = [_cmap([johnson], ["SW JOHNSON ST"], (1450,))]
    jog = [X0 + 100, Y0, X0 + 100, Y0 + 10, "F"]
    front = [X0, Y0, X0 + 100, Y0, "F"]
    jogs: list = []
    rows = dedication.measure([front, jog], WASHCO, maps, lot=lot, jogs=jogs)
    assert jogs == [dedication.key(*jog[:4])]
    assert rows == dedication.measure([front, jog], WASHCO, maps, lot=lot)
    # A lot truly drawn over the road reads negative and is no jog.
    over = LineString([(X0 - 500, Y0 + 6), (X0 + 500, Y0 + 6)])
    jogs = []
    dedication.measure([FRONT], WASHCO, [_cmap([over], ["SW EDY RD"], (1500,))], lot=LOT_BOX, jogs=jogs)
    assert jogs == []


# --- a line on a road too wide for the 60 ft reach -------------------------

#: Milwaukie 11E36AD07300 (R-MD), release 10's false RED: 25,346 sq ft, three
#: lines along Highway 224 with its centre line 70-77 ft out, and Sellwood St
#: on the south. Off the LXC 137 stage files (s3 lot, s1 streets), feet,
#: EPSG:2913 less ``HWY_ORIGIN``.
HWY_ORIGIN = (7_656_100.0, 653_500.0)
HWY_LOT_RING = [
    (283.3, 308), (283.6, 393), (283.8, 438.2), (309.3, 437.5), (309.4, 487.2), (309.6, 537.2),
    (309.7, 577.1), (338.7, 532.8), (366.4, 487.6), (392.7, 441.5), (410, 409.1), (426.5, 376.4),
    (442.4, 343.3), (449.1, 329.8), (455.7, 316.2), (462.2, 302.6),
]
HWY_STREETS = [
    ("HWY 224", 1200, [(203.3, 814.1), (259.6, 754.9), (309.6, 695.8), (356.4, 634.2), (400, 570.1),
                       (459, 475.6), (500, 398.4), (555.5, 287.3), (635.6, 109.2)]),
    ("SE WASHINGTON ST", 1500, [(120.8, 755.4), (144.3, 738.2), (166.4, 715.2)]),
    ("SE 35TH AVE", 1500, [(166.4, 715.2), (164.2, 283)]),
    ("SE SELLWOOD ST", 1500, [(164.2, 283), (471.8, 277.7)]),
    ("SE 35TH AVE", 1500, [(164.2, 283), (163.9, 224.6)]),
]
#: The lot's street lines as s4 reads them since the wide-road test.
HWY_LINES = [
    [309.7, 577.1, 366.4, 487.6, "F"],
    [366.4, 487.6, 392.7, 441.5, "F"],
    [392.7, 441.5, 462.2, 302.6, "F"],
    [462.2, 302.6, 283.3, 307.9, "F"],
]


def _at(points):
    return [(x + HWY_ORIGIN[0], y + HWY_ORIGIN[1]) for x, y in points]


def _hwy_map(streets=HWY_STREETS, **over) -> ClassMap:
    lines = [LineString(_at(pts)) for _, _, pts in streets]
    cmap = _cmap(
        lines, [n for n, _, _ in streets], tuple(t for _, t, _ in streets),
        key="street_class_milwaukie", layer=MILWAUKIE,
    )
    return ClassMap(**{**cmap.__dict__, **over})


def _hwy_line(i: int) -> list:
    x1, y1, x2, y2, cls = HWY_LINES[i]
    (a, b), (c, d) = _at([(x1, y1), (x2, y2)])
    return [a, b, c, d, cls]


def test_a_line_on_a_highway_70_ft_wide_is_measured_across_the_right_of_way(rules) -> None:
    """The centre line of Highway 224 is past the 60 ft reach from every
    point of the line, so it was unmeasured and the lot gave up the whole
    40 ft. Measured square across the right-of-way it is 70 ft out, and
    Milwaukie's deepest distance to centre line asks nothing of the lot."""
    lot = shapely.Polygon(_at(HWY_LOT_RING))
    cmap = _hwy_map()
    for i in (0, 1, 2):
        width, public, names = dedication.read_line(_hwy_line(i), cmap, lot=lot)
        assert public and names is None
        assert 69.0 <= width <= 78.0
        assert dedication.depth_ft(strip(rules, MILWAUKIE, "R-MD", 0.0, names=None), width) == 0.0
    # The Sellwood St line is read as it always was, name and all.
    width, public, names = dedication.read_line(_hwy_line(3), cmap, lot=lot)
    assert public and names == ("SELLWOOD ST",) and 20.0 <= width <= 31.0
    got = dedication.measure([_hwy_line(i) for i in range(4)], MILWAUKIE, [cmap], lot=lot)
    assert [m[6] for m in got] == [None, None, None, ["SELLWOOD ST"]]
    assert all(m[4] is not None and m[5] for m in got)


def test_what_the_reading_across_cannot_measure_stays_unmeasured() -> None:
    lot = shapely.Polygon(_at(HWY_LOT_RING))
    cmap = _hwy_map()
    line = _hwy_line(2)
    # Without the lot's shape nothing says which side is off the lot.
    assert dedication.read_line(line, cmap) == (None, True, None)
    # A private drive nearer than the highway: not the street's centre line.
    drive = ("", 1800, [(480, 300), (420, 420), (380, 500)])
    assert dedication.read_line(line, _hwy_map([*HWY_STREETS, drive]), lot=lot)[0] is None
    # A centreline within 50 ft of the midpoint is no wide-road line: the
    # readings that failed on it stay failed (a stub off its far end).
    stub = ("SE STUB ST", 1500, [(440, 380), (470, 395)])
    assert dedication.read_line(line, _hwy_map([*HWY_STREETS, stub]), lot=lot)[0] is None
    # Nothing within 150 ft: unmeasured, the whole distance.
    far = [("HWY 224", 1200, [(x + 120, y + 60) for x, y in HWY_STREETS[0][2]]), *HWY_STREETS[1:]]
    assert dedication.read_line(line, _hwy_map(far), lot=lot) == (None, True, None)
    assert dedication.depth_ft(40.0, None) == 40.0


def test_an_openstreetmap_street_nearer_than_metros_brings_the_reading_in() -> None:
    lot = shapely.Polygon(_at(HWY_LOT_RING))
    frontage_road = LineString(_at([(385, 560), (445, 465), (486, 388), (540, 280)]))
    plain = dedication.read_line(_hwy_line(2), _hwy_map(), lot=lot)[0]
    for fclass, moves in (("residential", True), ("footway", False), ("service", False)):
        cmap = _hwy_map(osm=Lines.build([frontage_road]), osm_classes=(fclass,))
        width = dedication.read_line(_hwy_line(2), cmap, lot=lot)[0]
        assert (width < plain - 5.0) is moves
        assert width <= plain


# --- a row printed with its quadrant (FOLLOWUPS 205 item 5, rel12) ----------
#
# Hillsboro Table 12.50.130-1 names "SE 10th Ave" (49 and 61 ft); NE and NW
# 10th Ave are other streets of the same number, and the table charges them
# nothing. A row printed with a compass word holds only on the street of that
# direction -- where the map holds a street of that name and direction near
# the lot. A print the map holds under no such direction (NW Brogden St: the
# map has NE Brogden only) holds every direction, as before.

HX, HY = 7_568_000.0, 688_000.0
SE_TENTH = LineString([(HX, HY - 4000), (HX, HY - 100)])
NE_TENTH = LineString([(HX, HY + 100), (HX, HY + 4000)])
MAIN = LineString([(HX - 3000, HY), (HX + 3000, HY)])
WALNUT = LineString([(HX - 500, HY - 2000), (HX + 500, HY - 2000)])
OAK = LineString([(HX - 500, HY - 3500), (HX + 500, HY - 3500)])
TENTH_ROWS = ("SE 10th Ave (SE Maple St to SE Walnut St)", "SE 10th Ave (SE Walnut St to SE Oak St)")


def _hillsboro_readings(edge, streets, names, labels=TENTH_ROWS):
    cmap = _cmap(list(streets), list(names), (1500,) * len(streets), layer=HILLSBORO)
    (got,) = dedication.measure([edge], HILLSBORO, [cmap], stretches=labels)
    return got[6], got[8]


def test_printed_direction_reads_the_rows_compass_word() -> None:
    assert dedication.printed_direction("SE 10th Ave (SE Walnut St to SE Oak St)") == "SE"
    assert dedication.printed_direction("NW Brogden St") == "NW"
    assert dedication.printed_direction("E Main St (east of 10th Ave)") == "E"
    assert dedication.printed_direction("Brookwood Ave (NW and SW, LRT alignment south to UGB)") == ""
    assert dedication.printed_direction("Firwood Street (55th Ave. to Stanley Ave.)") == ""


def test_a_ne_tenth_avenue_line_is_off_the_se_tenth_rows(rules) -> None:
    """The six false reds of FOLLOWUPS 205 item 5: NE 10th Ave lots charged
    SE 10th's 61 ft."""
    # NW 10th Ave runs about 7,000 ft west of NE 10th (the Padgett row's
    # NW 10th stretch, held since 2026-11-29): a NE line is off it too.
    nw_tenth = LineString([(HX - 7000, HY + 3000), (HX - 7000, HY + 6000)])
    streets = (SE_TENTH, NE_TENTH, MAIN, WALNUT, OAK, nw_tenth)
    names = ("SE 10TH AVE", "NE 10TH AVE", "E MAIN ST", "SE WALNUT ST", "SE OAK ST", "NW 10TH AVE")
    labels = (*TENTH_ROWS, NW_TENTH_ROW)
    got_names, on = _hillsboro_readings([HX + 30, HY + 1500, HX + 30, HY + 1550, "F"], streets, names, labels=labels)
    assert got_names == ["10TH AVE"]
    assert on == {label: False for label in labels}
    rule = dedication.rule_of(rules.resolve(HILLSBORO, "R-10"))
    assert rule.required(["10TH AVE"], {}, on) == 0
    # The SE 10th line itself keeps its row (its stretch read as before).
    _, on_se = _hillsboro_readings([HX + 30, HY - 3000, HX + 30, HY - 2950, "F"], streets, names, labels=labels)
    assert on_se[TENTH_ROWS[1]] is not False
    assert rule.required(["10TH AVE"], {}, on_se) >= 49


def test_a_line_where_the_quadrants_meet_holds_the_row() -> None:
    streets = (SE_TENTH, NE_TENTH, MAIN)
    names = ("SE 10TH AVE", "NE 10TH AVE", "E MAIN ST")
    _, on = _hillsboro_readings([HX + 30, HY - 60, HX + 30, HY + 60, "F"], streets, names)
    assert all(v is not False for v in on.values())


def test_a_printed_quadrant_the_map_does_not_hold_keeps_the_row(rules) -> None:
    """"NW Brogden St within city": the map holds only NE Brogden St, so the
    print cannot tell the street apart, and the row holds as it did."""
    brogden = LineString([(HX - 3000, HY), (HX + 3000, HY)])
    _, on = _hillsboro_readings(
        [HX, HY + 30, HX + 50, HY + 30, "F"], (brogden,), ("NE BROGDEN ST",), labels=("NW Brogden St",)
    )
    assert on.get("NW Brogden St") is None
    rule = dedication.rule_of(rules.resolve(HILLSBORO, "R-10"))
    assert rule.required(["BROGDEN ST"], {}, on) == 30


def test_a_ne_line_beside_an_unprefixed_street_holds_the_row() -> None:
    plain = LineString([(HX - 50, HY + 100), (HX - 50, HY + 4000)])
    streets = (SE_TENTH, NE_TENTH, plain)
    names = ("SE 10TH AVE", "NE 10TH AVE", "10TH AVE")
    _, on = _hillsboro_readings([HX - 20, HY + 1500, HX - 20, HY + 1550, "F"], streets, names)
    assert all(v is not False for v in on.values())


# --- the Padgett row (FOLLOWUPS 205 item 5, 2026-11-29) ---------------------
#
# "NW Padgett Rd (NW 10th Ave and NW Donelson St) 27" (12.50.130.txt#L161).
# Padgett meets NW 10th Ave and never NW Donelson St, so the bracket is no
# stretch of Padgett; it may name the streets the row also covers. Held on
# all three: NW 10th Ave from Padgett to Donelson, and NW Donelson St.

PADGETT_ROW = "NW Padgett Rd (NW 10th Ave and NW Donelson St)"
NW_TENTH_ROW = "NW 10th Ave (NW Padgett Rd to NW Donelson St)"


def test_the_padgett_row_is_held_on_nw_tenth_and_donelson(rules) -> None:
    rule = dedication.rule_of(rules.resolve(HILLSBORO, "R-10"))
    labels = dict(zip(rule.labels, (ft for _, ft in rule.named), strict=False))
    assert labels[PADGETT_ROW] == labels[NW_TENTH_ROW] == labels["NW Donelson St"] == 27
    assert dedication.stretch_of(NW_TENTH_ROW) == dedication.Stretch("10TH AVE", "between", ("PADGETT RD", "DONELSON ST"))
    assert NW_TENTH_ROW in rule.stretch_labels() and "NW Donelson St" in rule.stretch_labels()
    # Read off its stretch (and off SE 10th's quadrant), a NW 10th line owes nothing.
    off = {label: False for label in rule.stretch_labels() if dedication.street_key(label) == "10TH AVE"}
    assert rule.required(["10TH AVE"], {}, off) == 0
    on = {**off, NW_TENTH_ROW: True}
    assert rule.required(["10TH AVE"], {}, on) == 27
    assert rule.required(["DONELSON ST"], {}, {}) == 27


def test_a_nw_tenth_line_between_padgett_and_donelson_holds_the_row(rules) -> None:
    """879 NW 10th Ave (1N336BA00800): on NW 10th between Padgett and
    Donelson, freed of SE 10th's rows by its quadrant, held by this one."""
    nw_tenth = LineString([(HX, HY - 3000), (HX, HY + 3000)])
    padgett = LineString([(HX - 1500, HY + 1000), (HX, HY + 1000)])
    donelson = LineString([(HX, HY - 1000), (HX + 1500, HY - 1000)])
    se_tenth = LineString([(HX + 7000, HY - 9000), (HX + 7000, HY - 5000)])
    streets = (nw_tenth, padgett, donelson, se_tenth)
    names = ("NW 10TH AVE", "NW PADGETT RD", "NW DONELSON ST", "SE 10TH AVE")
    labels = (*TENTH_ROWS, NW_TENTH_ROW)
    _, on = _hillsboro_readings([HX - 30, HY, HX - 30, HY + 100, "F"], streets, names, labels=labels)
    assert on[NW_TENTH_ROW] is True
    assert all(on[label] is False for label in TENTH_ROWS)
    rule = dedication.rule_of(rules.resolve(HILLSBORO, "R-10"))
    assert rule.required(["10TH AVE"], {}, on) == 27
    # South of Donelson the line is off this row too.
    _, south = _hillsboro_readings([HX - 30, HY - 2500, HX - 30, HY - 2400, "F"], streets, names, labels=labels)
    assert south[NW_TENTH_ROW] is False
# --- West Linn CDC 38.030 C (FOLLOWUPS 222) --------------------------------


@pytest.mark.parametrize("zone", ["R-40", "R-10", "R-4.5", "R-2.1", "NC", "GC", "MU"])
def test_west_linn_keeps_every_building_25_ft_off_the_street_centre_line(rules, zone) -> None:
    """38.030 C: "not less than 25 feet plus the yard required by the zone"
    from the centre line of any abutting street (38.yards.txt#L27): a line
    on a 40 ft street gives up 5 ft, one on a 50 ft street nothing, an
    unmeasured one the whole 25, any class the same, a private road nothing."""
    assert strip(rules, WEST_LINN, zone, 20.0) == 5
    assert strip(rules, WEST_LINN, zone, 25.0) == 0
    assert strip(rules, WEST_LINN, zone, 30.0) == 0
    assert strip(rules, WEST_LINN, zone, None) == 25
    assert strip(rules, WEST_LINN, zone, 10.0, classes={"street_class_west_linn": "arterial"}) == 15
    assert strip(rules, WEST_LINN, zone, 10.0, public=False) == 0


def test_west_linn_strip_narrows_the_envelope(rules) -> None:
    """The strip binds: a lot on a 30 ft right-of-way loses 10 ft of depth
    off its front against the same lot on a 50 ft one."""
    wide = envelope_for(lot_from_row(row(25.0, None)), rules.resolve(WEST_LINN, "R-4.5"))
    narrow = envelope_for(lot_from_row(row(15.0, None)), rules.resolve(WEST_LINN, "R-4.5"))
    assert narrow.sqft < wide.sqft
    assert dedication.applies(WEST_LINN)


# --- unincorporated Multnomah (MCC 39.4910(F), 39.4782(E); FOLLOWUPS 232) ----

MULTCO = "or/multnomah/_unincorporated"
MULTCO_MAP = "street_class_multco"
URBAN = ("MR4", "LR5", "LR7", "LR10")


@pytest.mark.parametrize("zone", URBAN)
def test_multnomah_holds_the_manuals_maximum_widths_in_metres(rules, layers, zone) -> None:
    """DCM Tables 2.2.1, 2.2.2 and 2.2.4 draw each urban class's right-of-way
    in metres; the file keeps the printed maximum and the loader makes the
    feet (1 m = 1 / 0.3048 ft). Read off the page, so each is ``drawn``."""
    printed = {
        "principal_arterial": 35.1,
        "major_arterial": 35.1,
        "minor_arterial": 32.1,
        "major_collector": 29.7,
        "neighborhood_collector": 21.9,
        "local": 20.7,
    }
    got = rules.resolve(MULTCO, zone)
    values = layers[MULTCO].zones[zone].values
    for cls, metres in printed.items():
        name = dedication.CLASS_FIELDS[cls]
        assert values[name].metres == metres, (zone, cls)
        assert got.get(name) == pytest.approx(metres / 0.3048, abs=0.001), (zone, cls)
        assert values[name].prov.drawn and values[name].prov.read_by, (zone, cls)
    assert got.get(dedication.WIDTH_FIELD) is True
    assert got.get(dedication.CLASS_BY_FIELD) == "multnomah_county"


def test_multnomah_takes_half_the_maximum_by_the_county_class(rules) -> None:
    def at(bucket):
        return strip(rules, MULTCO, "LR7", 0.0, classes={MULTCO_MAP: bucket})

    half = {
        "local": 20.7,
        "neighborhood_collector": 21.9,
        "major_collector": 29.7,
        "minor_arterial": 32.1,
        "major_arterial": 35.1,
        "principal_arterial": 35.1,
    }
    for bucket, metres in half.items():
        assert at(bucket) == pytest.approx(metres / 0.3048 / 2, abs=0.001), bucket
    # A road the county map does not class (a city or state road, a rural
    # class) takes the deepest.
    assert at(None) == pytest.approx(35.1 / 0.3048 / 2, abs=0.001)


def test_a_multnomah_road_at_its_width_gives_up_nothing(rules) -> None:
    assert strip(rules, MULTCO, "MR4", 34.0, classes={MULTCO_MAP: "local"}) == 0.0
    assert strip(rules, MULTCO, "MR4", 30.0, classes={MULTCO_MAP: "local"}) == pytest.approx(20.7 / 0.3048 / 2 - 30.0, abs=0.001)


def test_the_county_pockets_and_rural_zones_take_no_widening(rules) -> None:
    lot = lot_from_row(row(20.0, None, classes={MULTCO_MAP: "local"}))
    for zone in ("R5", "R7", "R10", "R20", "EFU", "RR"):
        assert dedicated(lot.edges, rules.resolve(MULTCO, zone)) is lot.edges, zone


def test_the_county_map_ranks_the_urban_classes_and_not_the_rural_ones() -> None:
    from flats.geom.street_class import class_rank

    spec = CLASS_MAPS[MULTCO_MAP]
    assert not spec.access
    buckets = dedication.BUCKETS[MULTCO_MAP]
    assert {c: buckets[class_rank(c, spec)] for c in ("UL", "NC", "MaC", "MiA", "MaA", "PA")} == {
        "UL": "local",
        "NC": "neighborhood_collector",
        "MaC": "major_collector",
        "MiA": "minor_arterial",
        "MaA": "major_arterial",
        "PA": "principal_arterial",
    }
    for rural in ("RA", "RC", "RL", ""):
        assert class_rank(rural, spec) is None, rural
    assert dedication.applies(MULTCO)
    assert dedication.CLASS_BY_MAP["multnomah_county"] == MULTCO_MAP


@pytest.mark.parametrize(
    ("half", "bucket", "layer", "answer"),
    [
        (20.0, "local", MULTCO, {"multco_street_widening_unmeasured": False}),
        (None, "local", MULTCO, {}),
        (20.0, None, MULTCO, {}),
        (None, None, MULTCO, {}),
        (20.0, "local", WASHCO, {}),
    ],
    ids=["measured-and-classed", "no-right-of-way", "no-class", "neither", "other-layer"],
)
def test_the_widening_hold_lifts_only_where_every_street_line_is_read(half, bucket, layer, answer) -> None:
    lot = lot_from_row(row(half, None, classes={MULTCO_MAP: bucket}))
    assert observed_widening(layer, lot.edges) == answer


def test_a_private_road_asks_no_widening_and_a_lot_without_streets_stays_held() -> None:
    lot = lot_from_row(row(None, None, public=False, classes={MULTCO_MAP: None}))
    assert observed_widening(MULTCO, lot.edges) == {}
    assert observed_widening(MULTCO, None) == {}


def test_a_county_lot_carries_the_answer_into_the_screen() -> None:
    read = lot_from_row({**row(20.0, None, classes={MULTCO_MAP: "local"}), "jurisdiction": "multnomah_unincorporated"})
    assert read.observed.get("multco_street_widening_unmeasured") is False
    blind = lot_from_row({**row(None, None, classes={MULTCO_MAP: "local"}), "jurisdiction": "multnomah_unincorporated"})
    assert "multco_street_widening_unmeasured" not in blind.observed


# --- Gresham: GDC A5.401/A5.409 dedicate to the Table A5.501 width by class
# (lane pws-gw, 2026-11-29).

GRESHAM_ROW = "street_row_gresham"


def _gresham_rule(rules, zone: str = "CMU"):
    return dedication.rule_of(rules.resolve(GRESHAM, zone))


@pytest.mark.parametrize(
    ("cls", "half"),
    [
        # The city map says only "Local", so a local line takes the widest local
        # row the table prints (Local Transitional, 64 ft), not the last one read.
        ("local", 32.0),
        ("minor_collector", 30.0),
        ("standard_collector", 30.0),
        ("major_collector", 37.0),
        ("minor_arterial", 37.0),
        ("standard_arterial", 48.0),
        ("major_arterial", 52.0),
        (None, 52.0),
    ],
)
def test_gresham_takes_its_class_row(rules, cls, half) -> None:
    assert _gresham_rule(rules).floor_for({GRESHAM_ROW: cls}, "CMU", ("CMU",)) == half


def test_gresham_a_street_off_every_map_takes_the_widest(rules) -> None:
    assert _gresham_rule(rules).floor_for({}, "CMU", ("CMU",)) == 52.0


def test_gresham_every_zone_holds_the_class_rows(rules, layers) -> None:
    for zone in layers[GRESHAM].zones:
        rule = dedication.rule_of(rules.resolve(GRESHAM, zone))
        assert rule is not None and rule.class_by == "gresham", zone
        assert rule.floor == 52.0 and rule.deepest() == 52.0, zone
        assert sorted(rule.floor_rows.values()) == [30.0, 30.0, 32.0, 37.0, 37.0, 48.0, 52.0], zone


def test_a_class_two_rows_read_into_takes_the_wider() -> None:
    rule = dedication.rule_of(
        {
            dedication.EVERY_STREET_WIDTH_FIELD: 104,
            dedication.CLASS_BY_FIELD: "gresham",
            dedication.EVERY_STREET_BY_CLASS_FIELD: [
                ["Local Transitional", 64], ["Local Commercial", 56], ["Minor Access Street", 32],
            ],
        }
    )
    assert rule.floor_rows == {(GRESHAM_ROW, "local"): 32.0}


def test_gresham_row_map_is_dedication_only() -> None:
    spec = CLASS_MAPS[GRESHAM_ROW]
    assert spec.access is False and spec.unlisted == 0
    assert spec.dataset == "street_class_gresham"


# --- Wilsonville 4.177(.02)C.1 to the TSP Chapter 3 drawn widths, and C.3's
# arterial special setback (lane pws-gw, coordinator 2026-11-29).

WILSONVILLE = "or/clackamas/wilsonville"
WILSONVILLE_ROW = "street_row_wilsonville"


@pytest.mark.parametrize(
    ("cls", "half"),
    [
        # The widest each class's drawings print, halved: Figure 3-6's 107,
        # Stafford Road's 82, Figure 3-8's 93, Frog Pond's 66.
        ("major_arterial", 53.5),
        ("minor_arterial", 41.0),
        ("collector", 46.5),
        ("local", 33.0),
        # A line the city map does not read (no class, or a state, county or
        # private road it is kept from) takes the widest.
        (None, 53.5),
    ],
)
def test_wilsonville_takes_its_class_row(rules, cls, half) -> None:
    rule = dedication.rule_of(rules.resolve(WILSONVILLE, "R"))
    assert rule.class_by == "wilsonville"
    assert rule.floor_for({WILSONVILLE_ROW: cls}) == half
    assert rule.required(None, {WILSONVILLE_ROW: cls}) == half


def test_wilsonville_every_zone_holds_the_rows_and_the_arterial_setback(rules, layers) -> None:
    for zone in layers[WILSONVILLE].zones:
        rule = dedication.rule_of(rules.resolve(WILSONVILLE, zone))
        assert rule is not None and rule.class_by == "wilsonville", zone
        assert rule.deepest() == 53.5, zone
        assert (rule.arterial_centre, rule.arterial_row) == (55.0, 25.0), zone


def test_wilsonville_rows_are_drawn_and_cite_page_and_figure(layers) -> None:
    defaults = layers[WILSONVILLE].defaults
    for field in (dedication.EVERY_STREET_WIDTH_FIELD, dedication.EVERY_STREET_BY_CLASS_FIELD):
        prov = defaults[field].prov
        assert prov.drawn and prov.read_by and prov.read_on, field
        assert "PDF page" in prov.cite and "Figure" in prov.cite, field
        assert "web.archive.org" in prov.url, field


def test_the_arterial_setback_is_the_least_yard_behind_the_new_line() -> None:
    rule = dedication.rule_of(
        {
            dedication.CLASS_BY_FIELD: "wilsonville",
            dedication.EVERY_STREET_BY_CLASS_FIELD: [["Major Arterial", 107], ["Local Street", 66]],
            dedication.ARTERIAL_CENTRE_FIELD: 55,
            dedication.ARTERIAL_ROW_FIELD: 25,
        }
    )
    # 25 ft behind a line 53.5 ft out beats 55 from the centre line.
    assert rule.yard_floor({WILSONVILLE_ROW: "major_arterial"}, 53.5) == 25.0
    # A line only 20 ft out owes 35 to reach 55 from the centre line.
    assert rule.yard_floor({WILSONVILLE_ROW: "minor_arterial"}, 20.0) == 35.0
    # No arterial, no special setback; an unread class takes it.
    assert rule.yard_floor({WILSONVILLE_ROW: "local"}, 33.0) == 0.0
    assert rule.yard_floor({WILSONVILLE_ROW: "collector"}, 33.0) == 0.0
    assert rule.yard_floor({WILSONVILLE_ROW: None}, 53.5) == 25.0
    # A code without it states none.
    bare = dedication.rule_of({dedication.EVERY_STREET_WIDTH_FIELD: 50})
    assert bare.yard_floor({}, 0.0) == 0.0


def test_wilsonville_an_arterial_line_keeps_the_building_25_ft_behind_the_strip(rules) -> None:
    res = rules.resolve(WILSONVILLE, "R")

    def front(cls, half=20.0):
        lot = lot_from_row(row(half, None, classes={WILSONVILLE_ROW: cls}))
        (got,) = [e for e in dedicated(lot.edges, res).edges if e.cls is EdgeClass.front]
        return got

    arterial = front("major_arterial")
    assert arterial.dedication_ft == pytest.approx(33.5)  # 53.5 - 20
    assert arterial.yard_floor_ft == pytest.approx(25.0)
    local = front("local")
    assert local.dedication_ft == pytest.approx(13.0)  # 33 - 20
    assert local.yard_floor_ft == 0.0
    # The envelope takes the larger of the zone's yard and the floor, then the strip.
    lot = lot_from_row(row(20.0, None, classes={WILSONVILLE_ROW: "major_arterial"}))
    setbacks = envelope_for(lot, res).setbacks
    assert setbacks.for_edge(arterial) == pytest.approx(max(setbacks.front_ft, 25.0) + 33.5)
    assert setbacks.for_edge(local) == pytest.approx(setbacks.front_ft + 13.0)


def test_wilsonville_row_map_is_the_citys_own_streets() -> None:
    spec = CLASS_MAPS[WILSONVILLE_ROW]
    assert spec.access is False and spec.dataset == "street_class_wilsonville"
    assert spec.keep == {"Jurisdiction": frozenset({"COW"})}
    assert dedication.applies(WILSONVILLE)


# --- Gladstone GMC 17.50.040 and Sandy SDC 17.84.50 F.7.f, the TSP's width by
# class (lane dedicate-sandy-glad, 2026-11-30), the class read off each TSP's
# traced figure since FOLLOWUPS 263 D9 (2026-12-13).

GLADSTONE = "or/clackamas/gladstone"
SANDY = "or/clackamas/sandy"
GLADSTONE_ROW = "street_row_gladstone"
SANDY_ROW = "street_row_sandy"
_DOCS = pathlib.Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "clackamas"


def _doc_line(path: str, n: int) -> str:
    return " ".join(_DOCS.joinpath(path).read_text(encoding="utf-8").splitlines()[n - 1].split())


def test_the_gladstone_and_sandy_widths_are_the_stored_ones() -> None:
    assert _doc_line("gladstone/tsp.2017.cross-sections.txt", 22) == "Arterial 46-76 feet; 46-88 feet in Commercial Zones"
    assert _doc_line("gladstone/tsp.2017.cross-sections.txt", 23) == "Collector 46-74 feet; 46-90 feet in Commercial Zones"
    assert _doc_line("gladstone/tsp.2017.cross-sections.txt", 24) == "Local 34-64 feet"
    assert "Table 16" in _doc_line("gladstone/17.50.circulation.txt", 219)
    assert "additional right-of-way" in _doc_line("gladstone/17.50.circulation.txt", 263)
    assert "GMC Chapter 17.50" in _doc_line("gladstone/amended/ord1545.txt", 231)
    assert _doc_line("sandy/tsp.2023.cross-sections.txt", 42).startswith("MINOR ARTERIAL – STANDARD 86 ")
    assert _doc_line("sandy/tsp.2023.cross-sections.txt", 44).startswith("COLLECTOR – STANDARD 82 ")
    assert _doc_line("sandy/tsp.2023.cross-sections.txt", 46).startswith("LOCAL 54 ")
    assert "Table 4" in _doc_line("sandy/17.84/17.84.50.txt", 366)
    assert "dedications shall be required" in _doc_line("sandy/17.84/17.84.90.txt", 34)


def _city(cls: str | None) -> dict[str, str | None]:
    return {GLADSTONE_ROW: cls, SANDY_ROW: cls}


@pytest.mark.parametrize(
    "layer, zone, cls, half, due",
    [
        # Gladstone's Local at the bottom of its range, 34 ft (Steph
        # 2026-11-30): a 50 ft street gives up nothing, a 30 ft one 2 ft.
        (GLADSTONE, "R7.2", "local", 25.0, 0.0),
        (GLADSTONE, "R5", "local", 15.0, 2.0),
        (GLADSTONE, "MR", "local", 17.0, 0.0),
        # Any line the screen cannot class takes the widest: 76, or 90 in
        # the Commercial Zones.
        (GLADSTONE, "R7.2", None, 25.0, 13.0),
        (GLADSTONE, "C2", None, 25.0, 20.0),
        (GLADSTONE, "C2", "local", 15.0, 2.0),
        # Now read off Figure 9: a collector at the bottom of its range, 46.
        (GLADSTONE, "R7.2", "collector", 20.0, 3.0),
        # Sandy's LOCAL 54: a 50 ft street gives up 2 ft; unread, 86.
        (SANDY, "R-1", "local", 25.0, 2.0),
        (SANDY, "R-2", "local", 27.0, 0.0),
        (SANDY, "R-3", None, 25.0, 18.0),
        # A Figure 13 collector takes COLLECTOR - STANDARD's 82.
        (SANDY, "R-1", "collector", 38.0, 3.0),
    ],
)
def test_a_gladstone_or_sandy_lot_gives_up_its_strip(rules, layer, zone, cls, half, due) -> None:
    assert dedication.applies(layer)
    assert strip(rules, layer, zone, half, classes=_city(cls)) == pytest.approx(due)


def test_a_gladstone_or_sandy_line_unmeasured_gives_up_the_whole_distance(rules) -> None:
    assert strip(rules, GLADSTONE, "R7.2", None, classes=_city("local")) == 17.0
    assert strip(rules, SANDY, "R-1", None, classes=_city("local")) == 27.0


def test_gladstone_and_sandy_every_zone_reads_the_city_rows(rules, layers) -> None:
    for layer, by, deepest in ((GLADSTONE, "gladstone", 38.0), (SANDY, "sandy", 43.0)):
        for zone in layers[layer].zones:
            rule = dedication.rule_of(rules.resolve(layer, zone))
            assert rule is not None and rule.class_by == by, (layer, zone)
            if layer == GLADSTONE and zone in ("C1", "C2", "C3"):
                assert rule.deepest() == 45.0, zone
            else:
                assert rule.deepest() == deepest, (layer, zone)


def test_the_city_row_maps_are_the_traced_figures() -> None:
    for layer, key, by in ((GLADSTONE, GLADSTONE_ROW, "gladstone"), (SANDY, SANDY_ROW, "sandy")):
        spec = CLASS_MAPS[key]
        assert spec.traced == f"{layer}/street-class.geojson" and not spec.access
        # A street the figure leaves out ranks local only where Metro and
        # OpenStreetMap agree.
        assert spec.unlisted == 0 and spec.unlisted_osm
        assert dedication.READS[key] == (layer,)
        assert dedication.STREETS_FROM[layer] == key == dedication.CLASS_BY_MAP[by]
        held = dedication.widths_unread(layer)
        assert held is not None and held[0] == key
    assert dedication.BUCKETS[GLADSTONE_ROW] == {0: "local", 1: "collector", 2: "arterial"}
    assert dedication.BUCKETS[SANDY_ROW] == {0: "local", 1: "collector", 2: "minor_arterial"}


# --- Molalla MDC Table 17-2.2.040.D, the special setback for planned street
# improvements, measured to TSP Table 14 / PWDS Table 2.1 by the class TSP
# Figure 8 (traced) gives the street (lane molalla-streets, 2026-12-17).

MOLALLA = "or/clackamas/molalla"
MOLALLA_ROW = "street_row_molalla"


def test_the_molalla_widths_are_the_stored_ones() -> None:
    tsp, pwds = "molalla/tsp.2018.txt", "molalla/pwds.2020.2.streets.txt"
    assert _doc_line(tsp, 2711) == "Arterial 60-68 feet"
    assert _doc_line(tsp, 2713) == "Right-of-way Major Collector 60 feet"
    assert _doc_line(tsp, 2714) == "Major Collector (Molalla Forest Road) 60 feet"
    assert _doc_line(tsp, 2715) == "Minor Collector/Neighborhood Route 50 feet"
    assert _doc_line(tsp, 2716) == "Local Street 50 feet"
    assert "newly constructed streets shall" in _doc_line(tsp, 2699)
    assert _doc_line(tsp, 4257).startswith("Neighborhood Route (Street):")
    assert _doc_line(pwds, 40) == "Table 2.1 STREET AND RIGHT-OF-WAY WIDTHS"
    assert _doc_line(pwds, 51) == "Arterial OR 213 and OR 211 68 52"
    assert _doc_line(pwds, 70) == "Local 50 34"
    assert "using Table 2.1" in _doc_line(pwds, 38)
    assert "Special Setback for Planned Street Improvements" in _doc_line("molalla/17-2.2/17-2.2.040.txt", 293)
    assert "Public Works Design Standards and Transportation System Plan" in _doc_line(
        "molalla/17-3.6/17-3.6.020.txt", 344
    )


@pytest.mark.parametrize(
    "zone, cls, half, due",
    [
        # Local Street 50: a 40 ft street gives up 5 ft, a 50 ft one nothing.
        ("R-2", "local", 20.0, 5.0),
        ("R-3", "local", 25.0, 0.0),
        # A Neighborhood Street is the Minor Collector/Neighborhood Route row, 50.
        ("R-2", "minor_collector", 22.0, 3.0),
        # Major Collector 60.
        ("R-2", "major_collector", 25.0, 5.0),
        # A line the screen cannot class (an arterial, Undrawn, Private, or
        # a street the figure leaves out that the two maps do not both call
        # local) takes the widest, 68.
        ("R-2", None, 25.0, 9.0),
        ("R-3", None, 30.0, 4.0),
    ],
)
def test_a_molalla_lot_gives_up_its_strip(rules, zone, cls, half, due) -> None:
    assert dedication.applies(MOLALLA)
    assert strip(rules, MOLALLA, zone, half, classes={MOLALLA_ROW: cls}) == pytest.approx(due)


def test_a_molalla_line_unmeasured_gives_up_the_whole_distance(rules) -> None:
    assert strip(rules, MOLALLA, "R-2", None, classes={MOLALLA_ROW: "local"}) == 25.0
    assert strip(rules, MOLALLA, "R-2", None, classes={MOLALLA_ROW: None}) == 34.0


def test_molalla_every_zone_reads_the_city_rows(rules, layers) -> None:
    for zone in layers[MOLALLA].zones:
        rule = dedication.rule_of(rules.resolve(MOLALLA, zone))
        assert rule is not None and rule.class_by == "molalla", zone
        assert rule.deepest() == 34.0, zone


def test_the_molalla_row_map_is_the_traced_figure_with_the_arterial_unread() -> None:
    spec = CLASS_MAPS[MOLALLA_ROW]
    assert spec.traced == f"{MOLALLA}/street-class.geojson" and not spec.access
    assert spec.unlisted == 0 and spec.unlisted_osm
    # OR 211, OR 213 and Molalla Avenue print by stretch, and the state's
    # roads are its own: an Arterial line is unread.
    assert spec.rank == {"Local": 0, "Neighborhood Street": 1, "Minor Collector": 2, "Major Collector": 3}
    assert dedication.BUCKETS[MOLALLA_ROW] == {
        0: "local", 1: "minor_collector", 2: "minor_collector", 3: "major_collector",
    }
    assert dedication.CLASS_BY_MAP["molalla"] == MOLALLA_ROW
    assert dedication.READS[MOLALLA_ROW] == (MOLALLA,)
    # The half-widths are still the county's road map's (its whole street file).
    assert dedication.STREETS_FROM[MOLALLA] == "street_row_clackamas"
    held = dedication.widths_unread(MOLALLA)
    assert held is not None and held[0] == MOLALLA_ROW
    # No arterial row is read.
    assert all(not label.startswith("arterial") for label in dedication.WIDTH_ROWS["molalla"])


def test_the_county_pockets_in_molalla_keep_the_countys_answer(rules) -> None:
    for zone in ("EFU", "RRFF5"):
        rule = dedication.rule_of(rules.resolve(MOLALLA, zone))
        assert rule is None or rule.class_by != "molalla", zone


def test_gladstone_takes_the_narrowest_width_the_code_permits(rules, layers) -> None:
    """Steph 2026-11-30 (2026-11-30-gladstone-narrowest-width): a read class
    takes the bottom of its Table 16 range; an unread one keeps the widest."""
    import yaml

    from flats.rules.loader import CONFIG_ROOT

    register = yaml.safe_load((CONFIG_ROOT.parent / "rulings.yaml").read_text(encoding="utf-8"))
    (ruling,) = [r for r in register if r.get("id") == "2026-11-30-gladstone-narrowest-width"]
    assert ruling["scope"] == {"county": "clackamas", "city": "gladstone"}
    assert "Steph 2026-11-30" in ruling["source"]
    assert "lesser standards than the maximum" in _doc_line("gladstone/tsp.2017.cross-sections.txt", 11)
    for zone in ("R7.2", "R5", "MR", "C1", "C2", "C3"):
        rule = dedication.rule_of(rules.resolve(GLADSTONE, zone))
        assert rule.floor_for(_city("local")) == 17.0, zone
        assert dict(rule.floor_rows) == {
            (GLADSTONE_ROW, "arterial"): 23.0, (GLADSTONE_ROW, "collector"): 23.0, (GLADSTONE_ROW, "local"): 17.0,
        }, zone
        assert rule.floor_for(_city(None)) == (45.0 if zone.startswith("C") else 38.0), zone


# --- Forest Grove FGDC 17.8.610 A.2 and I, Table 8-7's width by the TSP's
# class, read off quiet streets only (lane forest-grove-streets, 2026-12-09).

FOREST_GROVE = "or/washington/forest-grove"
FG_ROW = "street_row_forest_grove"


def test_the_forest_grove_widths_are_the_stored_ones() -> None:
    def line(n: int) -> str:
        return " ".join(
            _DOCS.parent.joinpath("washington/forest-grove/17.8/17.8.610.txt").read_text(encoding="utf-8")
            .splitlines()[n - 1].split()
        )

    assert line(65).startswith("Principal Arterial 90-96 feet")
    assert line(66).startswith("Arterial 66 feet") and line(67).startswith("Collector 66 feet")
    assert line(68).startswith("Local Industrial 66 feet") and line(69).startswith("Local Street 58 feet")
    assert line(73).startswith("Neighborhood Route 54 feet") and line(74).startswith("Cul-de-sac 58 feet")
    assert "less than standard width" in line(130)
    assert "Transportation System Plan" in line(42)


@pytest.mark.parametrize(
    "zone, cls, half, due",
    [
        # Local Street's widest row, 58 ft: a 50 ft street gives up 4 ft.
        ("R-7", "local", 25.0, 4.0),
        ("R-5", "local", 29.0, 0.0),
        # CC's local street takes the Local Industrial row, 66 ft.
        ("CC", "local", 25.0, 8.0),
        # A line the screen cannot class takes the widest, 96.
        ("R-7", None, 25.0, 23.0),
        ("SR", None, 30.0, 18.0),
    ],
)
def test_a_forest_grove_lot_gives_up_its_strip(rules, zone, cls, half, due) -> None:
    assert dedication.applies(FOREST_GROVE)
    assert strip(rules, FOREST_GROVE, zone, half, classes={FG_ROW: cls}) == pytest.approx(due)


def test_forest_grove_every_admitting_zone_reads_the_city_rows(rules, layers) -> None:
    for zone in ("SR", "R-7", "R-5", "RM", "RH", "CC"):
        rule = dedication.rule_of(rules.resolve(FOREST_GROVE, zone))
        assert rule is not None and rule.class_by == "forest_grove", zone
        assert rule.deepest() == 48.0, zone
        assert rule.floor_for({FG_ROW: "local"}) == (33.0 if zone == "CC" else 29.0), zone
        assert rule.floor_for({FG_ROW: None}) == 48.0, zone


def test_the_forest_grove_map_ranks_only_a_quiet_street() -> None:
    spec = CLASS_MAPS[FG_ROW]
    assert spec.traced == "or/washington/forest-grove/street-class.geojson" and not spec.access
    assert spec.serves == (FOREST_GROVE,)
    # Every line the trace keeps is unread; an undrawn street ranks local
    # only where Metro and OpenStreetMap agree.
    assert dict(spec.rank) == {} and spec.unlisted == 0 and spec.unlisted_osm and not spec.untyped
    assert dedication.BUCKETS[FG_ROW] == {0: "local"}
    assert dedication.READS[FG_ROW] == (FOREST_GROVE,)
    assert dedication.CLASS_BY_MAP["forest_grove"] == FG_ROW
    held = dedication.widths_unread(FOREST_GROVE)
    assert held is not None and held[0] == FG_ROW


def test_estacada_shared_drive_may_be_an_easement(rules) -> None:
    """Steph 2026-11-30 (2026-11-30-estacada-shared-drive-easement): the four
    lots' drive may be an easement across them, so it sets no yard; the code
    lets a private road be made "by deed or easement" and asks no tract. The
    four-lot form keeps its judgement review and states nothing more about
    the drive. (2026-12-09, clackamas-small-cards: the drive's width is EMC
    12.12.025's 24 ft on both forms now, above the private road's 20 ft, so
    the widths no longer differ between them.)"""
    import yaml

    from flats.rules.loader import CONFIG_ROOT

    register = yaml.safe_load((CONFIG_ROOT.parent / "rulings.yaml").read_text(encoding="utf-8"))
    (ruling,) = [r for r in register if r.get("id") == "2026-11-30-estacada-shared-drive-easement"]
    assert ruling["scope"] == {"county": "clackamas", "city": "estacada"}
    assert "deed or easement" in _doc_line("estacada/16.08/16.08.010.txt", 452)
    one = rules.resolve("or/clackamas/estacada", "R-1")
    four = rules.resolve("or/clackamas/estacada", "R-1", ("unit_lots",))
    added = {k for k in four.values if four.get(k) != one.get(k)}
    # 2026-12-11 (rel19 pack): rulings-1211 (2026-12-11-estacada-driveway-12ft-row) set the
    # drive to 12.12's 12 ft row on one lot and kept the private road's 20 ft on the unit
    # lots, so the widths differ between the forms again.
    assert added == {
        "review_discretion", "parking_min_per_unit",
        "driveway_min_width_two_way_ft", "driveway_min_width_one_way_ft",
    }
    assert one.values["driveway_min_width_two_way_ft"].value == 12
    assert four.values["driveway_min_width_two_way_ft"].value == 20
