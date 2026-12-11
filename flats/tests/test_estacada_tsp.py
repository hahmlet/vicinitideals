"""Estacada's 2024 TSP Figure 12, traced, read by the driveway spacing check.

EMC 16.116.010(C) spaces a driveway by the street's class (Table 16.116.030);
the classes are on the TSP's Figure 12 (Ord. 2023-007), a picture the layer
traced onto Metro's centrelines (flats/config/areas/or/clackamas/estacada/
street-class.geojson). Until 2026-11-29 no map served Estacada and every lot
read unread on this check.
"""

from __future__ import annotations

import json
from collections import Counter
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

ESTACADA = "or/clackamas/estacada"
KEY = "street_class_estacada"


def _traced() -> dict:
    spec = ds.spec_of(KEY)
    assert spec is not None and spec.traced
    return json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


# --- the source --------------------------------------------------------------


def test_the_tracing_names_its_adopted_figure_and_is_drawn() -> None:
    src = _traced()["source"]
    assert src["drawn"] is True
    assert "Figure 12" in src["map"] and src["url"].endswith("2024-TSP.pdf")
    assert "Ord. 2023-007" in src["adopted"]
    text = _text(src["quote"])
    assert "shows the designated classification for all roadways" in text
    assert "Highway 211 and Highway 224 are the only arterials in the city" in text
    assert "not designated as arterial streets or collector streets are local streets" in text
    assert "Major Collector Minor Collector Local" in text


def test_every_line_is_a_class_the_spec_ranks_or_undrawn() -> None:
    spec = ds.spec_of(KEY)
    feats = _traced()["features"]
    classes = Counter(f["properties"]["tsp_class"] for f in feats)
    assert set(classes) <= {*spec.rank, "Undrawn", "Private"}
    assert classes["Local"] > 300 and classes["Undrawn"] > 0 and classes["Private"] > 0
    # The source's own counts are the file's.
    assert dict(classes) == _traced()["source"]["counts"]


def _classes_of(name: str) -> Counter:
    return Counter(
        f["properties"]["tsp_class"] for f in _traced()["features"] if f["properties"]["STREETNAME"] == name
    )


def test_the_figures_named_streets_carry_its_classes() -> None:
    # Highways 211 and 224, the only arterials (#L45-L46).
    assert set(_classes_of("HWY 224")) == {"Arterial"}
    assert set(_classes_of("HWY 211")) == {"Arterial"}
    # Blue on the figure; Eagle Creek Rd's line sits 25-55 ft off Metro's.
    assert _classes_of("EAGLE CREEK").most_common(1)[0][0] == "Major Collector"
    assert _classes_of("RIVER MILL")["Major Collector"] >= 4
    assert set(_classes_of("DUUS")) >= {"Major Collector"}
    # Table 1 moves NE Hill Way from Local to Minor Collector; the figure draws it so.
    assert _classes_of("HILL")["Minor Collector"] >= 4
    # A grey residential street.
    assert set(_classes_of("GINSENG")) == {"Local"}
    # The grey run of Cemetery Rd between two yellow stretches is taken as the
    # collector (the stricter reading).
    gap = [
        f["properties"] for f in _traced()["features"] if f["properties"]["rlis_localid"] in (333432, 342655)
    ]
    assert {p["tsp_class"] for p in gap} == {"Minor Collector"}


def test_estacada_reads_the_traced_map() -> None:
    est = ds.rules_for(ESTACADA)
    assert est.map == KEY
    assert est.classes == {
        "Local": "local",
        "Minor Collector": "minor_collector",
        "Major Collector": "major_collector",
        "Arterial": "arterial",
    }
    spec = ds.spec_of(KEY)
    assert est.class_of_rank(0, spec) == "local"
    assert est.class_of_rank(1, spec) == "minor_collector"
    assert est.class_of_rank(2, spec) == "major_collector"
    assert est.class_of_rank(3, spec) == "arterial"
    # Undrawn and Private rank nothing: unread.
    assert spec.rank.get("Undrawn") is None and spec.rank.get("Private") is None


# --- the catch-all (#L118-L120) ----------------------------------------------

CATCH_ALL = "or/clackamas/estacada/tsp.functional-class.txt#L118-L120"
NOT_PUBLIC = {1600, 1700, 1800, 2000, 8224}


def _props() -> list[dict]:
    return [f["properties"] for f in _traced()["features"]]


def test_an_undrawn_public_city_street_is_local_by_the_sentence() -> None:
    assert "not designated as arterial streets or collector streets are local streets" in _text(CATCH_ALL)
    read = [p for p in _props() if p.get("quote") == CATCH_ALL]
    assert len(read) > 40
    for p in read:
        assert p["tsp_class"] == "Local" and p["drawn_as"].startswith("Undrawn;")
        assert p["rlis_type"] in (1500, 1550, 1560)
        assert "ESTA" in (p["lcity"], p["rcity"])
    # A subdivision built after the figure's 2022 streets data.
    assert {p["tsp_class"] for p in _props() if p["STREETNAME"] == "SALMONBERRY"} == {"Local"}


def test_a_private_road_drawn_or_not_is_held() -> None:
    private = [p for p in _props() if p["rlis_type"] in NOT_PUBLIC]
    assert private
    for p in private:
        assert p["tsp_class"] != "Local" and p.get("quote") != CATCH_ALL
    held = [p for p in private if p["tsp_class"] == "Private"]
    assert {p["drawn_as"] for p in held} >= {"Local", "Undrawn"}
    assert all(p["held"] for p in held)


def test_an_undrawn_street_the_sentence_does_not_reach_is_held() -> None:
    held = {p["rlis_localid"]: p["held"] for p in _props() if p["tsp_class"] == "Undrawn"}
    # Where a classed street's drawn run stops short of it: maybe its extension.
    assert "classed street's drawn run ends" in held[342929]  # NE Justus Ave
    assert "classed street's drawn run ends" in held[342934]  # NE Currin Creek Dr
    # Metro ranks SE Main St's undrawn stretch above local.
    assert "above local" in held[319815]
    # County roads outside the city on both sides.
    assert "not a City street" in held[319675]


def test_a_lot_on_a_catch_all_local_street_passes_and_a_private_one_is_held() -> None:
    assert _read(400.0, "Local", "Local")[0] == ds.CLEAR
    answer, why = _read(400.0, "Private", "Local")
    assert answer == ds.UNREAD and "street class not read" in why


# --- the screen --------------------------------------------------------------


def _map(front: LineString, cross: LineString, front_class: str, cross_class: str):
    spec = ds.spec_of(KEY)
    return build(
        [ESTACADA],
        [front, cross],
        ["", ""],
        ["MAIN ST", "OAK ST"],
        [front, cross],
        ["MAIN ST", "OAK ST"],
        [1500, 1500],
        [spec.rank.get(front_class), spec.rank.get(cross_class)],
        key=KEY,
        access=False,
    )


def _read(w: float, front_class: str, cross_class: str) -> tuple[str, str]:
    front, cross = _roads(w)
    edges, bearings = _midblock(w)
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    return ds.read_lot(edges, bearings, network, _map(front, cross, front_class, cross_class), ds.rules_for(ESTACADA))


def test_a_lot_on_a_mapped_local_street_passes() -> None:
    # 400 ft of local frontage: 50 ft + the cross street's half right-of-way
    # + the 35 ft return clear of the corner, room to spare.
    answer, why = _read(400.0, "Local", "Local")
    assert answer == ds.CLEAR, why


def test_a_lot_on_a_mapped_collector_is_blocked() -> None:
    # Table 16.116.030 spaces a collector's accesses 100 / 200 ft apart, and
    # no map holds driveways: never shown clear, YELLOW with the flag.
    answer, why = _read(400.0, "Minor Collector", "Local")
    assert answer == ds.BLOCKED, why
    assert "driveways spaced from other driveways" in why


def test_each_collector_row_holds_its_own_figure() -> None:
    # Table 16.116.030: 200 ft private on a major collector, 100 on a minor
    # (cards-live-clack, 2026-12-10; the major was held at 100).
    est = ds.rules_for(ESTACADA)
    assert est.frontage["major_collector"].figure_ft == 200
    assert est.frontage["minor_collector"].figure_ft == 100
    answer, why = _read(400.0, "Major Collector", "Local")
    assert answer == ds.BLOCKED, why


def test_a_local_lot_within_fifty_feet_of_a_collector_corner_is_blocked() -> None:
    # 25 ft of frontage, the collector's centreline 20 ft off its end: no
    # driveway can stand 50 ft from it even centreline to centreline.
    answer, why = _read(25.0, "Local", "Major Collector")
    assert answer == ds.BLOCKED, why


def test_a_lot_on_an_unmapped_street_stays_held() -> None:
    answer, why = _read(400.0, "Undrawn", "Local")
    assert answer == ds.UNREAD, why
    assert "street class not read" in why


def test_an_arterial_frontage_is_unread() -> None:
    # (D)(4): arterial access "shall be minimized" -- nothing measured.
    answer, _ = _read(400.0, "Arterial", "Local")
    assert answer == ds.UNREAD


# --- loading -----------------------------------------------------------------


def test_the_traced_map_loads_from_the_repository_not_the_snapshot(tmp_path: Path) -> None:
    feats = [f for f in _traced()["features"] if f["properties"]["STREETNAME"] in ("GINSENG", "HILL")]
    (tmp_path / "rlis_streets.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {**f["properties"], "TYPE": 1500}, "geometry": f["geometry"]}
            for f in feats
        ]}),
        encoding="utf-8",
    )
    maps = ds.load_maps(tmp_path, {ESTACADA: ds.rules_for(ESTACADA)})
    cmap = maps[KEY]
    assert cmap.covers(ESTACADA)
    # A lot line 25 ft off a Ginseng Dr centreline reads Local (rank 0).
    g = next(shape(f["geometry"]) for f in feats if f["properties"]["STREETNAME"] == "GINSENG")
    side = g.parallel_offset(25.0, "left")
    a = side.interpolate(0.3, normalized=True)
    b = side.interpolate(0.6, normalized=True)
    assert ds.line_rank((a.x, a.y, b.x, b.y), cmap) == 0
    # The snapshot never has to hold it.
    assert KEY not in ds.missing(tmp_path)


def test_load_class_maps_without_the_streets_loads_nothing(tmp_path: Path) -> None:
    assert load_class_maps(tmp_path, specs={KEY: ds.spec_of(KEY)}) == ()
