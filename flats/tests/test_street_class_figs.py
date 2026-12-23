"""The street functional-class figures FOLLOWUPS 263 D9 traced (lane
street-class-figs, 2026-12-13), read by the driveway spacing check and, in
Gladstone and Sandy, by the right-of-way dedication and Sandy's through lots.

* Molalla: 2018 TSP Figure 8, vector, traced onto Metro's centrelines; read
  against Table 10's spacing (a new entry: MDC 17-3.3.030 E and F).
* Gladstone: 2017 TSP Figure 9, vector, traced; it replaces the county
  inventory that stood in for it.
* Sandy: 2023 TSP Figure 13, as the sandy-transit trace holds its coloured
  lines; it replaces the county inventory, which named no class there.
* Troutdale: the city's street layer, checked against the 2022-amended TSP's
  Figure 4-6 and corrected to it, held in the repository.
"""

from __future__ import annotations

import json
from collections import Counter
from functools import cache

import pytest
from shapely.geometry import LineString

from flats.geom import dedication
from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import CLASS_MAPS, build
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_driveway_spacing import _midblock, _roads

pytestmark = pytest.mark.unit

MOLALLA = "or/clackamas/molalla"
GLADSTONE = "or/clackamas/gladstone"
SANDY = "or/clackamas/sandy"
TROUTDALE = "or/multnomah/troutdale"
KEYS = {
    MOLALLA: "street_class_molalla",
    GLADSTONE: "street_class_gladstone",
    SANDY: "street_class_sandy",
    TROUTDALE: "street_class_troutdale",
}
FIELD = {MOLALLA: "tsp_class", GLADSTONE: "tsp_class", SANDY: "tsp_class", TROUTDALE: "class"}
#: Classes a file may hold that rank nothing (unread).
HELD = {
    MOLALLA: {"Undrawn", "Private"},
    GLADSTONE: {"Undrawn", "Private", "Interstate Hwy", "District Hwy"},
    SANDY: {"Undrawn"},
    TROUTDALE: {"Undrawn"},
}
#: The stored cut of each figure (lane duet-leads-fetch).
FIGURES = {
    MOLALLA: "or/clackamas/molalla/tsp-2018-functional-class.map-only.pdf",
    GLADSTONE: "or/clackamas/gladstone/tsp-2017-functional-class.map-only.pdf",
    TROUTDALE: "or/multnomah/troutdale/tsp-2022-functional-class.map-only.pdf",
}


@cache
def _traced(layer: str) -> dict:
    spec = ds.spec_of(KEYS[layer])
    assert spec is not None and spec.traced
    return json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def _classes_of(layer: str, name: str) -> Counter:
    key = "name" if layer == TROUTDALE else "STREETNAME"
    return Counter(f["properties"][FIELD[layer]] for f in _traced(layer)["features"] if f["properties"].get(key) == name)


# --- the files ---------------------------------------------------------------


def test_each_map_is_traced_serves_its_city_and_feeds_only_the_spacing() -> None:
    for layer, key in KEYS.items():
        spec = ds.SPACING_MAPS[key]
        assert spec.traced == f"{layer}/street-class.geojson", spec.traced
        assert (AREAS_ROOT / spec.traced).is_file()
        assert spec.serves == (layer,) and spec.access is False and key not in CLASS_MAPS
        rules = ds.rules_for(layer)
        assert rules.map == key and rules.map_ruling is None
    # A traced map needs no snapshot: the bound fetches nothing for these.
    assert not set(KEYS.values()) & set(ds.missing(AREAS_ROOT / "no-such-snapshot"))


def test_every_line_is_a_class_the_spec_ranks_or_holds() -> None:
    for layer, key in KEYS.items():
        spec = ds.SPACING_MAPS[key]
        src = _traced(layer)
        classes = Counter(f["properties"][FIELD[layer]] for f in src["features"])
        assert set(classes) <= {*spec.rank, *HELD[layer]}, (layer, set(classes))
        assert not set(spec.rank) & HELD[layer]
        assert dict(classes) == src["source"]["counts"], layer
        assert src["crs"]["properties"]["name"].endswith("2913")
        assert src["source"]["drawn"] is True
        if layer in (MOLALLA, GLADSTONE):
            for f in src["features"]:
                p = f["properties"]
                if p["tsp_class"] in {"Undrawn", "Private"}:
                    assert p.get("held"), (layer, p)


def test_the_figures_are_stored_and_named() -> None:
    for layer, path in FIGURES.items():
        assert (AREAS_ROOT / path).is_file(), path
    assert "Figure 8" in _traced(MOLALLA)["source"]["map"]
    assert "Figure 9" in _traced(GLADSTONE)["source"]["map"]
    assert "Figure 13" in _traced(SANDY)["source"]["map"]
    assert "Figure 4-6" in _traced(TROUTDALE)["source"]["map"]
    assert "MapServer/43" in _traced(TROUTDALE)["source"]["url"]


def test_the_plans_print_the_classes_and_the_catch_all() -> None:
    molalla = _text("or/clackamas/molalla/tsp.2018.txt#L2569-L2580")
    assert "Figure 8 illustrates functional classification plan for all existing streets" in molalla
    assert "All remaining streets" in molalla
    trout = _text("or/multnomah/troutdale/tsp.2014-amended-2022.txt#L4590-L4616")
    for word in ("Major Arterials", "Arterial streets", "Collector streets", "Neighborhood collector", "Local streets"):
        assert word in trout, word


# --- named streets carry the figures' classes --------------------------------


def test_molalla_streets_match_table_13() -> None:
    assert set(_classes_of(MOLALLA, "5TH")) == {"Major Collector"}
    assert set(_classes_of(MOLALLA, "SHIRLEY")) == {"Major Collector"}
    assert set(_classes_of(MOLALLA, "MOLALLA FOREST")) == {"Major Collector"}
    assert set(_classes_of(MOLALLA, "FRANCES")) == {"Minor Collector"}
    assert set(_classes_of(MOLALLA, "RIDINGS")) == {"Minor Collector"}
    assert set(_classes_of(MOLALLA, "CENTER")) == {"Neighborhood Street"}
    assert set(_classes_of(MOLALLA, "HWY 211")) == {"Arterial"}
    assert _classes_of(MOLALLA, "MOLALLA").most_common(1)[0][0] == "Arterial"
    assert _classes_of(MOLALLA, "HEINTZ")["Neighborhood Street"] >= 5


def test_gladstone_streets() -> None:
    for name in ("WEBSTER", "OATFIELD", "JENNINGS"):
        assert set(_classes_of(GLADSTONE, name)) == {"Arterial"}, name
    assert _classes_of(GLADSTONE, "PORTLAND").most_common(1)[0][0] == "Collector"
    assert _classes_of(GLADSTONE, "GLEN ECHO").most_common(1)[0][0] == "Collector"
    assert set(_classes_of(GLADSTONE, "MCLOUGHLIN")) == {"District Hwy"}
    assert set(_classes_of(GLADSTONE, "I205")) == {"Interstate Hwy"}
    # Drawn grey on a street Metro types busier: not read as local.
    assert set(_classes_of(GLADSTONE, "DARTMOUTH")) == {"Undrawn"}


def test_sandy_streets() -> None:
    assert _classes_of(SANDY, "HWY 26").most_common(1)[0][0] == "Principal Arterial"
    assert set(_classes_of(SANDY, "DUBARKO")) == {"Minor Arterial"}
    assert set(_classes_of(SANDY, "BLUFF")) == {"Minor Arterial"}
    assert set(_classes_of(SANDY, "CASCADIA VILLAGE")) == {"Collector"}
    assert set(_classes_of(SANDY, "VISTA LOOP")) == {"Collector"}


def test_troutdale_follows_the_2022_figure_where_the_layer_differs() -> None:
    feats = [f["properties"] for f in _traced(TROUTDALE)["features"]]
    changed = [p for p in feats if p["class"] != p["layer_class"]]
    assert 0 < len(changed) <= 20
    for p in changed:
        # The figure's class, or unread where the figure draws it two ways.
        assert p["class"] in (p["fig_2022"], "Undrawn"), p
    woodard = {p["class"] for p in feats if p["name"] == "SE WOODARD RD"}
    assert woodard == {"Collector"}
    assert set(_classes_of(TROUTDALE, "SW CHERRY PARK RD")) == {"Collector"}
    assert set(_classes_of(TROUTDALE, "SE STARK ST")) == {"Arterial"}
    # Every other line keeps the city's class.
    assert sum(1 for p in feats if p["class"] == p["layer_class"]) == len(feats) - len(changed)


# --- the rules ---------------------------------------------------------------


def test_molalla_reads_table_10() -> None:
    r = ds.rules_for(MOLALLA)
    assert r.classes == {
        "Local": "local",
        "Neighborhood Street": "neighborhood_collector",
        "Minor Collector": "minor_collector",
        "Major Collector": "major_collector",
        "Arterial": "arterial",
    }
    assert r.unlisted == "local"
    assert {c: f.figure_ft for c, f in r.frontage.items()} == {
        "neighborhood_collector": 100,
        "major_collector": 150,
        "arterial": 150,
    }
    assert set(r.unread) == {"minor_collector"}
    figures = {frozenset(i.cross): i.figure_ft for i in r.intersections}
    assert figures == {
        frozenset({"local"}): 50,
        frozenset({"neighborhood_collector"}): 100,
        frozenset({"minor_collector", "major_collector", "arterial"}): 150,
    }
    assert r.county_roads is not None and r.county_roads.rules_of == "or/clackamas/_unincorporated"
    table = _text("or/clackamas/molalla/tsp.2018.txt#L2377-L2387")
    assert "Local Street 150 50" in table and "Neighborhood Collector 300 100" in table
    assert "Major Collector/Arterial1 600 150" in table
    assert "between approaches and street intersections" in _text("or/clackamas/molalla/17-3.3/17-3.3.030.txt#L112")


def test_gladstone_reads_its_own_figure_and_drops_the_stand_in() -> None:
    r = ds.rules_for(GLADSTONE)
    assert r.map == "street_class_gladstone" and r.map_ruling is None
    assert r.classes == {"Local": "local", "Collector": "collector", "Arterial": "arterial"}
    assert r.county_roads is not None


def test_sandy_bars_its_busy_streets_and_holds_highway_26() -> None:
    r = ds.rules_for(SANDY)
    assert r.map == "street_class_sandy" and r.map_ruling is None
    assert {c: f.figure_ft for c, f in r.frontage.items()} == {"collector": 300, "minor_arterial": 400}
    assert set(r.unread) == {"major_arterial"}
    for i in r.intersections:
        assert i.cross == {"local", "collector", "minor_arterial", "major_arterial"}
    assert "300 feet or 150" in _text(r.frontage["collector"].quote)


def test_troutdale_quotes_the_2022_table() -> None:
    r = ds.rules_for(TROUTDALE)
    assert "Collector 530 Feet 150 Feet" in _text(r.frontage["collector"].quote)
    assert "Arterials 1,000 Feet 530 Feet" in _text(r.frontage["arterial"].quote)
    assert r.frontage["collector"].quote.startswith("or/multnomah/troutdale/tsp.2014-amended-2022.txt")


# --- the screen reads them ---------------------------------------------------


def _map(layer: str, front: LineString, cross: LineString, front_class: str | None, cross_class: str, osm: str):
    key = KEYS[layer]
    spec = ds.SPACING_MAPS[key]
    unlisted = spec.unlisted if spec.unlisted is not None else ds.rules_for(layer).quiet_unlisted.rank
    lines = [front, cross] if front_class is not None else [cross]
    names = ["MAIN ST", "OAK ST"] if front_class is not None else ["OAK ST"]
    ranks = [spec.rank.get(front_class), spec.rank[cross_class]] if front_class else [spec.rank[cross_class]]
    return build(
        [layer],
        lines,
        [""] * len(lines),
        names,
        [front, cross],
        ["MAIN ST", "OAK ST"],
        [1500, 1400],
        ranks,
        unlisted=unlisted,
        osm=[front],
        osm_classes=[osm],
        key=key,
        access=False,
    )


def _county(front: LineString, cross: LineString):
    county = ds.rules_for(ds.rules_for(MOLALLA).county_roads.rules_of)
    spec = ds.spec_of(county.map)
    return build(
        ["or/clackamas/_unincorporated"], [cross], [""], ["OAK ST"], [front, cross], ["MAIN ST", "OAK ST"],
        [1500, 1400], [None], unlisted=spec.unlisted, osm=[], osm_classes=[], key=county.map, access=False,
    )


def _read(layer: str, front_class: str | None, cross_class: str = "Collector", osm: str = "residential", length: float = 400.0):
    front, cross = _roads(length)
    edges, bearings = _midblock(length)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    reach = ds.industrial_reach(network, [], 60.0)
    rules = ds.rules_for(layer)
    cmap = ds.map_for(rules, _map(layer, front, cross, front_class, cross_class, osm), None)
    county = None
    if rules.county_roads is not None:
        county = _county(front, cross)
    return ds.read_lot(edges, bearings, network, cmap, rules, None, reach, None, None, county)


BUSY = {
    MOLALLA: ("Neighborhood Street", "Major Collector", "Arterial"),
    GLADSTONE: ("Collector", "Arterial"),
    SANDY: ("Collector", "Minor Arterial"),
    TROUTDALE: ("Collector", "Arterial", "Major Arterial"),
}
CROSS = {MOLALLA: "Major Collector", GLADSTONE: "Collector", SANDY: "Collector", TROUTDALE: "Collector"}


@pytest.mark.parametrize("layer", sorted(KEYS))
def test_busy_frontages_are_blocked(layer) -> None:
    # Under the length that holds a drive wherever the neighbours' drives are
    # (Gladstone's collector, 194 ft; FOLLOWUPS 368, test_own_line_368).
    for cls in BUSY[layer]:
        answer, why = _read(layer, cls, CROSS[layer], length=190.0)
        assert answer == ds.BLOCKED, (layer, cls, why)


@pytest.mark.parametrize("layer", sorted(KEYS))
def test_held_lines_are_unread(layer) -> None:
    held = set(HELD[layer])
    held |= {"Minor Collector"} if layer == MOLALLA else set()
    held |= {"Principal Arterial"} if layer == SANDY else set()
    for cls in held:
        answer, why = _read(layer, cls, CROSS[layer])
        assert answer == ds.UNREAD, (layer, cls, why)


@pytest.mark.parametrize("layer", sorted(KEYS))
def test_a_long_local_frontage_clears(layer) -> None:
    local = "Local" if layer != SANDY else None
    assert _read(layer, local, CROSS[layer], length=600.0)[0] == ds.CLEAR, layer


def test_an_uncoloured_street_is_local_only_where_both_agree() -> None:
    for layer in (MOLALLA, GLADSTONE, SANDY, TROUTDALE):
        assert _read(layer, None, CROSS[layer], "residential", length=600.0)[0] == ds.CLEAR, layer
        assert _read(layer, None, CROSS[layer], "secondary", length=600.0)[0] == ds.UNREAD, layer


# --- the dedication and the through lots -------------------------------------


def test_gladstone_and_sandy_dedications_read_their_figures() -> None:
    for layer, key, buckets in (
        (GLADSTONE, "street_row_gladstone", {0: "local", 1: "collector", 2: "arterial"}),
        (SANDY, "street_row_sandy", {0: "local", 1: "collector", 2: "minor_arterial"}),
    ):
        spec = CLASS_MAPS[key]
        assert spec.traced == ds.SPACING_MAPS[KEYS[layer]].traced and spec.serves == (layer,)
        assert spec.unlisted == 0 and not spec.access
        assert dedication.BUCKETS[key] == buckets
        assert set(spec.rank.values()) <= set(buckets)
        assert dedication.READS[key] == (layer,) and dedication.STREETS_FROM[layer] == key
        assert dedication.widths_unread(layer)[0] == key
    assert CLASS_MAPS["street_row_gladstone"].rank == {"Local": 0, "Collector": 1, "Arterial": 2}
    # US 26 has no Table 4 row: unread.
    assert "Principal Arterial" not in CLASS_MAPS["street_row_sandy"].rank
    assert "street_row_clackamas_city" not in CLASS_MAPS


def test_sandy_through_lots_read_its_figure() -> None:
    spec = CLASS_MAPS["street_through_sandy"]
    assert spec.through_access and not spec.access and spec.unlisted == 0
    assert spec.traced == "or/clackamas/sandy/street-class.geojson" and spec.serves == (SANDY,)
    assert spec.rank == {"Collector": 1, "Minor Arterial": 2, "Principal Arterial": 3}
    assert CLASS_MAPS["street_through_clackamas_cities"].serves == ("or/clackamas/canby",)


def test_molalla_widths_read_once_its_standards_are_held() -> None:
    """MDC 17-3.6.020 and 17-3.3.030 E-F name the Public Works Design
    Standards beside the TSP. Stored since lane molalla-streets (2026-12-17),
    they print no larger figure than the TSP's, so the street lines are read
    by class (street_row_molalla) and only an unread line stays held."""
    from flats.provenance.store import STORE_ROOT as DOCS_ROOT

    stored = DOCS_ROOT / "or/clackamas/molalla/pwds.2020.2.streets.txt"
    assert stored.is_file()
    held = dedication.widths_unread(MOLALLA)
    assert held is not None and held[0] == "street_row_molalla"
    assert "cannot read" in held[1]
    assert "street_row_molalla" in CLASS_MAPS
    # The spacing map and the width map are the same trace.
    assert CLASS_MAPS["street_row_molalla"].traced == ds.SPACING_MAPS[KEYS[MOLALLA]].traced
