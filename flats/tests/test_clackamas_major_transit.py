"""Clackamas ZDO 1005.02(E)(3): the one frontage, by major transit street.

"If a development has frontage on more than one street, Subsection
1005.02(E) must be met on only one frontage, as follows: a. If one of the
streets is a major transit street, the standard shall be met on that street.
b. If neither or both are a major transit street, then the standard shall be
met on the street with the higher functional classification. c. If neither
1005.02(E)(3)(a) or (b) applies, then the standard shall be met on the
longest frontage." (or/clackamas/_unincorporated/1005/1005.02.txt#L56-L62).
A major transit street is one with a Frequent Service Bus Line on
Comprehensive Plan Map 5-8a or High Capacity Transit on Map 5-8c (ZDO 202,
zdo.202.definitions.txt#L331), traced into flats/config/areas
(flats/geom/major_transit.py). Held as ``building_frontage_corner:
major_transit_then_class``.
"""

from __future__ import annotations

import json
import math

import pytest
import shapely
from shapely.geometry import Polygon, box, shape

from flats.geom import major_transit as mt
from flats.geom.edges import bearing_deg
from flats.geom.transit_streets import NO_TRANSIT
from flats.rules.loader import AREAS_ROOT, load_rules
from flats.rules.resolver import RuleSet
from flats.score.screen import BUILDING_SHARE, MAJOR_TRANSIT_THEN_CLASS, _major_transit_primary
from flats.score.slack import Verdict
from flats.tests.test_building_frontage import codes
from flats.tests.test_clackamas_frontage_share import CLACKAMAS, FIFTEEN
from flats.tests.test_frontage_caps import quoted
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

#: A straight stretch of SE McLoughlin Blvd's centreline in Oak Grove, off
#: the traced file (EPSG:2913 ft), and the unit vectors along and east of it.
P0 = (7654295.0, 648689.0)
P1 = (7654376.0, 647773.0)
_L = math.dist(P0, P1)
ALONG = ((P1[0] - P0[0]) / _L, (P1[1] - P0[1]) / _L)
EAST = (-ALONG[1], ALONG[0]) if -ALONG[1] > 0 else (ALONG[1], -ALONG[0])


def _at(s: float, off: float) -> tuple[float, float]:
    """``s`` ft along McLoughlin from P0, ``off`` ft east of its centreline."""
    return (P0[0] + ALONG[0] * s + EAST[0] * off, P0[1] + ALONG[1] * s + EAST[1] * off)


def _street(a, b) -> list:
    return [*a, *b, "F"]


@pytest.fixture(scope="module")
def layer() -> mt.MajorTransit:
    return mt.load()


# --- the traced layers --------------------------------------------------------


def test_both_files_carry_drawn_provenance() -> None:
    for file in (mt.TRACED, mt.UNCLASSIFIED):
        data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
        src = data["source"]
        assert src["drawn"] is True and src["traced_by"] and src["traced_on"]
        assert src["url_5_8a"].startswith("https://dochub.clackamas.us/")
        assert src["url_5_8c"].startswith("https://dochub.clackamas.us/")
        assert len(src["sha256_5_8a"]) == 64 and len(src["sha256_5_8c"]) == 64
        assert "March 1, 2014" in src["adopted"]
        assert src["count"] == len(data["features"])
        assert shape(src["frame"]).area > 0


def test_the_definition_names_the_two_maps() -> None:
    data = json.loads((AREAS_ROOT / mt.TRACED).read_text(encoding="utf-8"))
    text = quoted(data["source"]["quote"])
    assert "MAJOR TRANSIT STREET" in text.upper()
    assert "Frequent Service Bus Line" in text and "5-8a" in text and "5-8c" in text


def test_only_the_two_frequent_streets_are_traced(layer: mt.MajorTransit) -> None:
    # Map 5-8a's Frequent Service line on unincorporated land: McLoughlin
    # (99E) and 82nd Ave. Everything else stays unplaced (MAYBE).
    data = json.loads((AREAS_ROOT / mt.TRACED).read_text(encoding="utf-8"))
    names = {f["properties"]["StreetName"] for f in data["features"]}
    assert names == {"SE McLoughlin Blvd", "McLoughlin Blvd", "SE 82nd Ave"}
    assert {f["properties"]["Transit"] for f in data["features"]} == {"FS"}
    # Traced to the map's edge (82nd Ave runs ~40 ft past the frame at the
    # north edge; a lot there is outside the frame and unread).
    frame = shape(data["source"]["frame"])
    assert all(frame.buffer(100.0).contains(shape(f["geometry"])) for f in data["features"])


def test_the_unplaced_lines_include_every_planned_corridor() -> None:
    data = json.loads((AREAS_ROOT / mt.UNCLASSIFIED).read_text(encoding="utf-8"))
    kinds = {f["properties"]["kind"] for f in data["features"]}
    assert {"c_hct_next_phase", "c_hct_near_term", "c_hct_regional_vision", "a_frequent"} <= kinds


# --- one lot line -------------------------------------------------------------


def test_a_line_fronting_mcloughlin_reads_major(layer: mt.MajorTransit) -> None:
    for off in (45.0, 55.0):
        assert mt.edge_state(_street(_at(400, off), _at(500, off)), layer) == mt.MAJOR


def test_a_line_too_far_to_place_is_unread(layer: mt.MajorTransit) -> None:
    # McLoughlin's lot lines sit 60-70 ft off Metro's centreline: still on it.
    assert mt.edge_state(_street(_at(400, 70), _at(500, 70)), layer) == mt.MAJOR
    # 80 ft off: beyond the reach, within the clear reach.
    assert mt.edge_state(_street(_at(400, 80), _at(500, 80)), layer) is None


def test_a_line_nearer_a_frontage_road_is_unread() -> None:
    # A traced street along y=0 and a frontage road 90 ft north of it: a lot
    # line 65 ft north fronts the road (25 ft off), not the traced street.
    from shapely.geometry import LineString

    from flats.geom.pdx_transit import TransitMap

    tm = TransitMap.build(
        [(LineString([(-1000, 0), (1000, 0)]), "SE Traced St", "FS")],
        [LineString([(-1000, 90), (1000, 90)])],
        mt.CLASS_WORDS,
    )
    layer = mt.MajorTransit(tm, box(-2000, -2000, 2000, 2000))
    assert mt.edge_state([-50, 65, 50, 65, "F"], layer) is None
    assert mt.edge_state([-50, -65, 50, -65, "F"], layer) == mt.MAJOR


def test_a_line_clear_of_every_line_reads_none(layer: mt.MajorTransit) -> None:
    assert mt.edge_state(_street(_at(400, 200), _at(500, 200)), layer) == NO_TRANSIT
    # The cross street at the corner, square to McLoughlin.
    assert mt.edge_state(_street(_at(400, 45), _at(400, 245)), layer) == NO_TRANSIT


def test_a_line_beside_a_planned_corridor_is_unread(layer: mt.MajorTransit) -> None:
    # Map 5-8c's Sunnyside "Regional Vision" HCT corridor: drawn as a
    # corridor, placed on no street, so no street beside it is surely clear.
    assert mt.edge_state([7672331.9, 651480.1, 7672431.9, 651479.0, "F"], layer) is None


def test_a_lot_outside_the_maps_reads_nothing(layer: mt.MajorTransit) -> None:
    x, y = 7600000.0, 630000.0
    lot = box(x, y, x + 100, y + 100)
    got = mt.read([[x, y, x + 100, y, "F"], [x, y, x, y + 100, "F"], [x + 100, y, x + 100, y + 100, "R"]], layer, lot)
    assert [g[4] for g in got] == [None, None]


# --- the order (1005.02(E)(3)) ------------------------------------------------


def _lot(transit, ranks=(), lines=(100.0, 80.0), drawn=(60.0, 30.0), corner=True):
    # The test pod is 56 ft wide: one fills more than half of 100 ft.
    return facts(street_lines_ft=lines, building_frontage_pct=drawn, corner=corner,
                 street_line_transit=transit, street_line_ranks=ranks)


def test_a_one_major_transit_street_is_the_frontage() -> None:
    assert _major_transit_primary(_lot(("M", "N")), (0, 1)) == (0,)
    assert _major_transit_primary(_lot(("N", "M")), (0, 1)) == (1,)
    assert _major_transit_primary(_lot(("N", "M", "N"), lines=(90.0, 60.0, 90.0)), (0, 1, 2)) == (1,)


def test_anything_unread_leaves_the_frontage_unheld() -> None:
    assert _major_transit_primary(_lot((None, "N")), (0, 1)) is None
    assert _major_transit_primary(_lot(("M", None)), (0, 1)) is None
    assert _major_transit_primary(_lot(()), (0, 1)) is None
    # Neither major, no class read: (b) cannot be answered.
    assert _major_transit_primary(_lot(("N", "N")), (0, 1)) is None
    assert _major_transit_primary(_lot(("N", "N"), ranks=(2, None)), (0, 1)) is None
    # Two major streets beside one that is not: which (b) compares is unread.
    assert _major_transit_primary(_lot(("M", "M", "N"), ranks=(2, 1, 0), lines=(90.0, 60.0, 90.0)), (0, 1, 2)) is None


def test_neither_or_both_go_to_the_higher_class() -> None:
    assert _major_transit_primary(_lot(("N", "N"), ranks=(0, 2)), (0, 1)) == (1,)
    assert _major_transit_primary(_lot(("M", "M"), ranks=(4, 2)), (0, 1)) == (0,)


def test_a_class_tie_goes_to_the_longest_frontage() -> None:
    assert _major_transit_primary(_lot(("N", "N"), ranks=(0, 0), lines=(120.0, 80.0)), (0, 1)) == (0,)
    assert _major_transit_primary(_lot(("N", "N"), ranks=(0, 0), lines=(80.0, 120.0)), (0, 1)) == (1,)
    # Too close to call.
    assert _major_transit_primary(_lot(("N", "N"), ranks=(0, 0), lines=(100.0, 99.5)), (0, 1)) is None
    # Three streets, two tied at the top, the longest a lower-classed one:
    # (c) over every street and (c) over the tied ones disagree -- unheld.
    three = _lot(("N", "N", "N"), ranks=(2, 2, 0), lines=(80.0, 70.0, 150.0))
    assert _major_transit_primary(three, (0, 1, 2)) is None


def test_the_major_street_filled_passes_and_the_other_owes_nothing() -> None:
    zone = rules(
        building_frontage_min_pct=50, building_frontage_band_ft=15, building_frontage_corner=MAJOR_TRANSIT_THEN_CLASS
    )
    got = run(_lot(("M", "N")), zone)
    assert check(got, BUILDING_SHARE).verdict is Verdict.passes
    assert "MEASURE-FRONTAGE-STREET" not in codes(got)
    # Without the order every street owed half: held on which street.
    every = run(_lot(("M", "N")), rules(building_frontage_min_pct=50, building_frontage_band_ft=15))
    assert check(every, BUILDING_SHARE) is None
    assert "MEASURE-FRONTAGE-STREET" in codes(every)
    # The major street short of half is not a pass, however full the other.
    short = run(_lot(("M", "N"), drawn=(30.0, 90.0)), zone)
    share = check(short, BUILDING_SHARE)
    assert share is None or share.verdict is not Verdict.passes
    # The other street major instead: the filled one is not the frontage.
    flipped = run(_lot(("N", "M")), zone)
    share = check(flipped, BUILDING_SHARE)
    assert share is None or share.verdict is not Verdict.passes


# --- the corpus and the bridge ------------------------------------------------


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules(strict=True))


@pytest.mark.parametrize("zone", (*FIFTEEN, "VA"))
def test_every_share_zone_holds_the_order(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(CLACKAMAS, zone).values["building_frontage_corner"]
    assert got.value == MAJOR_TRANSIT_THEN_CLASS
    text = quoted(got.prov.quote)
    assert "more than one street" in text and "major transit street" in text
    assert "higher functional classification" in text and "longest frontage" in text


def _corner_row(**over):
    from flats.tests.test_fire import bridge_row
    from flats.tests.test_quadfit_bridge import wide_streets

    a, b, c, d = _at(400, 45), _at(500, 45), _at(500, 245), _at(400, 245)
    edges = [_street(a, b), [*b, *c, "R"], [*c, *d, "S"], _street(d, a)]
    lot = Polygon([a, b, c, d])
    base = dict(
        jurisdiction="clackamas_unincorporated",
        zone="C3",
        TLID="21E00AA99999",
        edges_json=json.dumps(edges),
        road_widths_json=wide_streets(edges),
        frontage_ft=100.0,
        lot_width_ft=100.0,
        lot_depth_ft=200.0,
        area_sqft=lot.area,
        wkb=shapely.to_wkb(lot.buffer(-8)),
        lot_wkb=shapely.to_wkb(lot),
        front_bearings_json=json.dumps([bearing_deg(*a, *b), bearing_deg(*d, *a)]),
    )
    base.update(over)
    return bridge_row(**base)


def test_the_bridge_reads_clackamas_lots_with_two_streets() -> None:
    from flats.ingest.quadfit import with_major_transit

    corner = _corner_row()
    one = _corner_row(TLID="one", edges_json=json.dumps([_street(_at(400, 45), _at(500, 45))]))
    elsewhere = _corner_row(TLID="elsewhere", jurisdiction="milwaukie")
    shapeless = _corner_row(TLID="shapeless", lot_wkb=None)
    rows = [corner, one, elsewhere, shapeless]
    assert with_major_transit(rows) == 1
    assert sorted(g[4] for g in json.loads(corner["street_transit_json"])) == [mt.MAJOR, NO_TRANSIT]
    for row in (one, elsewhere, shapeless):
        assert "street_transit_json" not in row


def test_a_corner_lot_on_mcloughlin_reads_its_streets(corpus: RuleSet) -> None:
    from flats.ingest.quadfit import lot_from_row, with_major_transit

    row = _corner_row()
    with_major_transit([row])
    lot = lot_from_row(row, corpus.layers).facts
    assert sorted(lot.street_line_transit) == [mt.MAJOR, NO_TRANSIT]
    pick = _major_transit_primary(lot, tuple(i for i, x in enumerate(lot.street_lines_ft) if x))
    assert pick is not None
    assert lot.street_line_transit[pick[0]] == mt.MAJOR
