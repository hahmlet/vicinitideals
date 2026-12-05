"""The city street-class maps FOLLOWUPS 247(c) gave Canby, Cornelius and
Hillsboro, read by the driveway spacing check in place of the county maps
that stood in for them (rulings.yaml 2026-11-10-cornelius-county-street-map,
2026-11-18-county-street-maps-stand-in-canby / -hillsboro).

* Canby: 2026 TSP Figure 18 (adopted 2026-05-20), a raster traced onto
  Metro's centrelines. It colours only the busier classes; an uncoloured
  street reads local where Metro and OpenStreetMap agree.
* Cornelius: TSP Figure 8-1 as the 2020 amendment prints it, vector lines
  traced onto Metro's centrelines. It draws local streets: one it does not
  draw is unread.
* Hillsboro: 2022 TSP Figure 5-1 as a second-hand ArcGIS layer holds it,
  raised to the county's class where that is busier. It draws local
  streets: one it has no line for is unread.
"""

from __future__ import annotations

import json
from collections import Counter
from functools import cache
from pathlib import Path

import pytest
from shapely.geometry import LineString, shape

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build, load_class_maps
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_driveway_spacing import _midblock, _roads

pytestmark = pytest.mark.unit

CANBY = "or/clackamas/canby"
CORNELIUS = "or/washington/cornelius"
HILLSBORO = "or/washington/hillsboro"
KEYS = {CANBY: "street_class_canby", CORNELIUS: "street_class_cornelius", HILLSBORO: "street_class_hillsboro"}
#: Classes a file may hold that rank nothing (unread).
HELD = {
    CANBY: {"Highway", "Undrawn"},
    CORNELIUS: {"Undrawn", "Private", "Industrial"},
    HILLSBORO: {"Highway", "Unclassified"},
}


@cache
def _traced(layer: str) -> dict:
    spec = ds.spec_of(KEYS[layer])
    assert spec is not None and spec.traced
    return json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def _classes_of(layer: str, name: str) -> Counter:
    return Counter(
        f["properties"]["tsp_class"]
        for f in _traced(layer)["features"]
        if f["properties"].get("STREETNAME") == name
    )


# --- the sources -------------------------------------------------------------


def test_each_map_serves_its_city_and_feeds_only_this_check() -> None:
    from flats.geom.street_class import CLASS_MAPS

    for layer, key in KEYS.items():
        spec = ds.spec_of(key)
        assert spec.serves == (layer,) and spec.access is False
        assert key in ds.SPACING_MAPS and key not in CLASS_MAPS
        assert ds.rules_for(layer).map == key
        assert ds.rules_for(layer).map_ruling is None


def test_every_line_is_a_class_the_spec_ranks_or_holds() -> None:
    for layer, key in KEYS.items():
        spec = ds.spec_of(key)
        src = _traced(layer)
        classes = Counter(f["properties"]["tsp_class"] for f in src["features"])
        assert set(classes) <= {*spec.rank, *HELD[layer]}, layer
        assert not set(spec.rank) & HELD[layer]
        # The source's own counts are the file's.
        assert dict(classes) == src["source"]["counts"], layer
        assert src["crs"]["properties"]["name"].endswith("2913")
        # Every line held by the trace says why.
        for f in src["features"]:
            p = f["properties"]
            if layer != HILLSBORO and p["tsp_class"] in {"Undrawn", "Private", "Industrial"}:
                assert p.get("held"), (layer, p)


def test_canby_names_its_adopted_figure_and_the_catch_all() -> None:
    src = _traced(CANBY)["source"]
    assert src["drawn"] is True
    assert "Figure 18" in src["map"] and src["url"].endswith("final_adopted_tsp_5_20_26.pdf")
    assert "2026-05-20" in src["adopted"]
    text = _text(src["quote"])
    assert "Arterial, Collector, Neighborhood Route, and Local Streets" in text
    assert "All streets not classified as Arterial, Collector, or Neighborhood Routes are classified as Local streets" in text
    assert "Figure 18" in text
    # The trace holds only the lines the figure colours: no Local line.
    assert "Local" not in src["counts"]


def test_cornelius_names_the_2020_figure_not_the_2018_one() -> None:
    src = _traced(CORNELIUS)["source"]
    assert src["drawn"] is True
    assert "Figure 8-1" in src["map"] and "Revised March 15, 2019" in src["map"]
    assert "Ord. 2020-02" in src["map"] and "2020" in src["adopted"]
    assert src["url"].endswith("Appendix-M--Cornelius-Transportation-System-Plan-2020-V1")
    text = _text(src["quote"])
    assert "arterial, collector, and local streets" in text
    assert "Figure 8-1" in text and "Revised March 15, 2019" in text
    assert "Industrial" in text


def test_hillsboro_says_its_host_is_second_hand_and_unchecked() -> None:
    src = _traced(HILLSBORO)["source"]
    assert src["drawn"] is False
    assert "Figure 5-1" in src["map"] and "FeatureServer/22" in src["url"]
    assert "SECOND-HAND" in src["host"] and "Portland State University" in src["host"]
    assert src["checked"].startswith("NOT checked")
    assert "2026-11-18-county-street-maps-stand-in-hillsboro" in src["county"]
    # The class words are the standards' own (Figure 230.6).
    text = _text("or/washington/hillsboro/dcs.230.6.driveways.txt#L43-L52")
    for word in ("Arterial", "Collector", "Neighborhood", "Local Road"):
        assert word in text


# --- named streets carry the figures' classes --------------------------------


def test_canby_streets() -> None:
    assert set(_classes_of(CANBY, "13TH")) == {"Arterial"}
    assert _classes_of(CANBY, "IVY").most_common(1)[0][0] == "Arterial"
    assert _classes_of(CANBY, "TERRITORIAL").most_common(1)[0][0] == "Collector"
    assert set(_classes_of(CANBY, "SEQUOIA")) == {"Collector"}
    # OR 99E (1st Ave's highway run) is the state's: Highway, unread.
    assert _classes_of(CANBY, "1ST").most_common(1)[0][0] == "Highway"
    assert _classes_of(CANBY, "4TH")["Neighborhood Route"] >= 4


def test_cornelius_streets() -> None:
    assert set(_classes_of(CORNELIUS, "BASELINE")) == {"Principal Arterial"}
    assert _classes_of(CORNELIUS, "ADAIR").most_common(1)[0][0] == "Principal Arterial"
    assert _classes_of(CORNELIUS, "10TH").most_common(1)[0][0] == "Arterial"
    assert _classes_of(CORNELIUS, "4TH").most_common(1)[0][0] == "Collector"
    assert _classes_of(CORNELIUS, "DOGWOOD").most_common(1)[0][0] == "Collector"


def test_hillsboro_streets_and_the_busier_of_the_two() -> None:
    for name in ("CORNELL", "TUALATIN VALLEY", "EVERGREEN", "GLENCOE"):
        assert set(_classes_of(HILLSBORO, name)) == {"Arterial"}, name
    assert _classes_of(HILLSBORO, "JACKSON SCHOOL").most_common(1)[0][0] == "Collector"
    spec = ds.spec_of(KEYS[HILLSBORO])

    def rank(cls: str | None) -> int:
        return spec.rank.get(cls or "", -1)

    for f in _traced(HILLSBORO)["features"]:
        p = f["properties"]
        city = max((p.get("Ex_FC"), p.get("Future_FC")), key=rank)
        # Never quieter than the city layer's busier class, nor than the
        # county's where the county's is read.
        assert rank(p["tsp_class"]) >= rank(city), p
        if p.get("held"):
            assert p["tsp_class"] == p["county_class"], p


# --- the screen reads them ---------------------------------------------------


def _map(layer: str, front: LineString, cross: LineString, front_class: str | None, osm: str = "residential"):
    key = KEYS[layer]
    spec = ds.spec_of(key)
    lines = [front, cross] if front_class is not None else [cross]
    names = ["MAIN ST", "OAK ST"] if front_class is not None else ["OAK ST"]
    ranks = [spec.rank.get(front_class), spec.rank["Collector"]] if front_class else [spec.rank["Collector"]]
    return build(
        [layer],
        lines,
        [""] * len(lines),
        names,
        [front, cross],
        ["MAIN ST", "OAK ST"],
        [1500, 1400],
        ranks,
        unlisted=spec.unlisted,
        osm=[front],
        osm_classes=[osm],
        key=key,
        access=False,
    )


def _read(layer: str, front_class: str | None, osm: str = "residential") -> tuple[str, str]:
    front, cross = _roads(400.0)
    edges, bearings = _midblock(400.0)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    reach = ds.industrial_reach(network, [], 60.0)
    rules = ds.rules_for(layer)
    # Canby reads county roads too: here the county's map draws none.
    county = _county(front, cross, "") if layer == CANBY else None
    return ds.read_lot(
        edges, bearings, network, _map(layer, front, cross, front_class, osm), rules, None, reach, None, None, county
    )


def test_a_local_frontage_clears_on_each_map() -> None:
    # 400 ft of local frontage, a collector across: every city's corner
    # figure (Canby 50 ft + return, Cornelius 100 ft, Hillsboro 100 ft from
    # the right-of-way line) leaves room.
    assert _read(CORNELIUS, "Local")[0] == ds.CLEAR
    assert _read(HILLSBORO, "Local")[0] == ds.CLEAR
    assert _read(HILLSBORO, "Neighborhood Route")[0] == ds.CLEAR
    assert _read(CANBY, "Neighborhood Route")[0] == ds.CLEAR


def test_busy_frontages_are_blocked() -> None:
    for layer in KEYS:
        for cls in ("Collector", "Arterial"):
            answer, why = _read(layer, cls)
            assert answer == ds.BLOCKED, (layer, cls, why)


def test_held_classes_are_unread() -> None:
    for layer, held in HELD.items():
        for cls in held:
            answer, why = _read(layer, cls)
            assert answer == ds.UNREAD, (layer, cls, why)


def test_an_undrawn_street_is_unread_where_the_map_draws_locals() -> None:
    # Metro types it local and OpenStreetMap calls it residential, but the
    # figure draws local streets and leaves this one out: unread.
    for layer in (CORNELIUS, HILLSBORO):
        answer, why = _read(layer, None)
        assert answer == ds.UNREAD, (layer, why)
        assert "street class not read" in why


def test_an_uncoloured_canby_street_is_local_only_where_both_agree() -> None:
    assert _read(CANBY, None, "residential")[0] == ds.CLEAR
    answer, why = _read(CANBY, None, "secondary")
    assert answer == ds.UNREAD, why


# --- loading -----------------------------------------------------------------


def test_the_traced_maps_load_from_the_repository_not_the_snapshot(tmp_path: Path) -> None:
    feats = []
    for layer in KEYS:
        feats += [f for f in _traced(layer)["features"] if f["properties"]["tsp_class"] == "Collector"][:3]
    (tmp_path / "rlis_streets.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {**f["properties"], "TYPE": 1500}, "geometry": f["geometry"]}
            for f in feats
        ]}),
        encoding="utf-8",
    )
    maps = ds.load_maps(tmp_path, {layer: ds.rules_for(layer) for layer in KEYS})
    for layer, key in KEYS.items():
        cmap = maps[key]
        assert cmap.covers(layer)
        # A lot line 25 ft off one of its collectors reads Collector.
        g = shape(next(f for f in feats if f in _traced(layer)["features"])["geometry"])
        side = g.parallel_offset(25.0, "left")
        a = side.interpolate(0.3, normalized=True)
        b = side.interpolate(0.6, normalized=True)
        assert ds.line_rank((a.x, a.y, b.x, b.y), cmap) == ds.spec_of(key).rank["Collector"], layer
        # The snapshot never has to hold it.
        assert key not in ds.missing(tmp_path)


def test_load_class_maps_without_the_streets_loads_nothing(tmp_path: Path) -> None:
    specs = {key: ds.spec_of(key) for key in KEYS.values()}
    assert load_class_maps(tmp_path, specs=specs) == ()


# --- county roads inside Canby (coordinator 2026-12-05) ----------------------


def _county(front: LineString, cross: LineString, cls: str | None):
    """Clackamas County's inventory map: ``front`` drawn as ``cls`` (a rank
    of None: drawn, unclassed), or not drawn at all (``cls`` "")."""
    spec = ds.spec_of("street_class_clackamas")
    lines = [front] if cls != "" else []
    ranks = [spec.rank.get(cls or "")] if cls != "" else []
    return build(
        ["or/clackamas/_unincorporated"], lines, [""] * len(lines), ["MAIN ST"] * len(lines),
        [front, cross], ["MAIN ST", "OAK ST"], [1500, 1400], ranks,
        unlisted=0, key="street_class_clackamas", access=False,
    )


def _read_canby(front_class: str, county_class: str | None, county: bool = True) -> tuple[str, str]:
    front, cross = _roads(400.0)
    edges, bearings = _midblock(400.0)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    reach = ds.industrial_reach(network, [], 60.0)
    city = _map(CANBY, front, cross, front_class)
    return ds.read_lot(
        edges, bearings, network, city, ds.rules_for(CANBY), None, reach, None, None,
        _county(front, cross, county_class) if county else None,
    )


def test_canby_reads_county_roads_by_the_county_standards_too() -> None:
    canby = ds.rules_for(CANBY)
    assert canby.county_roads is not None and canby.county_roads.rules_of == "or/clackamas/_unincorporated"
    assert "street_class_clackamas" in ds.wanted_maps()
    text = _text(canby.county_roads.quote)
    assert "under the jurisdiction of Clackamas" in text.replace("u nder", "under")
    assert "New driveways to a right-of-way under County jurisdiction" in _text(canby.county_roads.quote_also)


def test_a_county_collector_the_city_reads_quieter_is_blocked() -> None:
    # Figure 18 draws it a Neighborhood Route (local: 400 ft clears the
    # city's 50 ft), but the county classes its road a Collector: Table
    # 2-1's 150 ft between accesses, which no map holds -- the stricter.
    assert _read_canby("Neighborhood Route", "")[0] == ds.CLEAR
    answer, why = _read_canby("Neighborhood Route", "COLLECTOR")
    assert answer == ds.BLOCKED, why
    assert "county road" in why


def test_a_county_local_road_keeps_the_city_answer() -> None:
    answer, why = _read_canby("Neighborhood Route", "LOCAL")
    assert answer == ds.CLEAR, why
    # The city's busier reading still governs where the county's is quieter.
    assert _read_canby("Collector", "LOCAL")[0] == ds.BLOCKED


def test_a_county_road_unclassed_or_unmapped_is_unread() -> None:
    answer, why = _read_canby("Neighborhood Route", None)
    assert answer == ds.UNREAD and "class not read" in why
    answer, why = _read_canby("Neighborhood Route", "LOCAL", county=False)
    assert answer == ds.UNREAD and "county road map not read" in why
    # A city answer already blocked stays blocked.
    assert _read_canby("Arterial", "LOCAL", county=False)[0] == ds.BLOCKED
