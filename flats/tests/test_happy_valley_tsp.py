"""Happy Valley's March 2023 TSP Figure 8-3, traced, read by the lowest-class
corner rule (FOLLOWUPS 100(b)).

HV LDC 16.44.120.B.4.b.iv: "Lots and parcels with more than one frontage
shall access the street with the lowest street classification in the
Transportation System Plan." The classes are on the TSP's Figure 8-3, a
picture traced onto Metro's centrelines (flats/config/areas/or/clackamas/
happy-valley/street-class.geojson). Until 2026-11-29 no map served Happy
Valley and every corner lot whose parking worked off one street only read
ACCESS-STREET-RANK-UNKNOWN.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from shapely.geometry import shape

from flats.geom.street_class import CLASS_MAPS, STREET_CLASS, load_class_maps, street_ranks
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT

pytestmark = pytest.mark.unit

HAPPY_VALLEY = "or/clackamas/happy-valley"
KEY = "street_class_happy_valley"


def _traced() -> dict:
    spec = CLASS_MAPS[KEY]
    assert spec.traced and spec.serves == (HAPPY_VALLEY,)
    return json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def test_the_tracing_names_its_figure_and_is_drawn() -> None:
    src = _traced()["source"]
    assert src["drawn"] is True
    assert "Figure 8-3" in src["map"] and "TSP-Update-March-2023" in src["url"]
    text = _text(src["quote"])
    # Table 8-2, busiest first, and the figure's legend.
    assert "Major Arterial - 1,000 feet 500 feet Minor Arterial - 600 feet 300 feet" in text
    assert "Collector - 400 feet 200 feet Neighborhood 530 feet - - Local 530 feet - -" in text
    assert "The functional classification of these roadways is shown in Figure 8-3." in text
    assert "Functional Classification 8-3" in text


def test_the_spec_ranks_the_tsps_order() -> None:
    rank = CLASS_MAPS[KEY].rank
    order = ["Local", "Neighborhood", "Collector", "Minor Arterial", "Major Arterial", "Expressway"]
    assert [rank[c] for c in order] == sorted(rank[c] for c in order)
    assert len(set(rank.values())) == len(order)
    # A line the figure does not draw, or a private road, ranks nothing.
    assert "Undrawn" not in rank and "Private" not in rank
    assert CLASS_MAPS[KEY].unlisted is None and CLASS_MAPS[KEY].access


def test_every_line_is_a_class_the_spec_ranks_or_held() -> None:
    feats = _traced()["features"]
    classes = Counter(f["properties"]["tsp_class"] for f in feats)
    assert set(classes) <= {*CLASS_MAPS[KEY].rank, "Undrawn", "Private"}
    assert dict(sorted(classes.items())) == _traced()["source"]["counts"]
    # Every held line says why.
    assert all(
        f["properties"].get("held") for f in feats if f["properties"]["tsp_class"] in ("Undrawn", "Private")
    )
    # A private road is never ranked; Local is only a public local street.
    for f in feats:
        p = f["properties"]
        if p["rlis_type"] in (1600, 1700, 1800, 2000, 8224):
            assert p["tsp_class"] == "Private"
        if p["tsp_class"] == "Local":
            assert p["rlis_type"] in (1500, 1550, 1560)


def _classes_of(name: str, ftype: str) -> Counter:
    return Counter(
        f["properties"]["tsp_class"]
        for f in _traced()["features"]
        if (f["properties"]["STREETNAME"], f["properties"]["FTYPE"]) == (name, ftype)
    )


def test_the_figures_named_streets_carry_its_classes() -> None:
    # Orange on the figure.
    assert set(_classes_of("KING", "RD")) == {"Minor Arterial"}
    # Blue.
    assert set(_classes_of("RIDGECREST", "RD")) == {"Collector"}
    assert set(_classes_of("CLATSOP", "ST")) == {"Collector"}
    # Green: SE Hagen Rd is a Neighborhood street.
    assert _classes_of("HAGEN", "RD").most_common(1)[0][0] == "Neighborhood"
    # Red, where read: never a lower class.
    assert _classes_of("SUNNYSIDE", "RD")["Major Arterial"] >= 30
    assert not {"Local", "Neighborhood", "Collector"} & set(_classes_of("SUNNYSIDE", "RD"))


def _snapshot(tmp_path: Path, names: tuple[tuple[str, str], ...]) -> list[dict]:
    feats = [
        f for f in _traced()["features"] if (f["properties"]["STREETNAME"], f["properties"]["FTYPE"]) in names
    ]
    (tmp_path / "rlis_streets.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {**f["properties"], "TYPE": f["properties"]["rlis_type"]},
             "geometry": f["geometry"]}
            for f in feats
        ]}),
        encoding="utf-8",
    )
    return feats


def _edge_beside(feats: list[dict], name: str, cls: str, off: float = 25.0) -> list[object]:
    g = next(
        shape(f["geometry"])
        for f in feats
        if f["properties"]["STREETNAME"] == name and f["properties"]["tsp_class"] == cls
        and shape(f["geometry"]).length > 200
    )
    side = g.parallel_offset(off, "left")
    a = side.interpolate(0.4, normalized=True)
    b = side.interpolate(0.6, normalized=True)
    return [a.x, a.y, b.x, b.y, STREET_CLASS]


def test_the_traced_map_ranks_a_lot_line_beside_each_class(tmp_path: Path) -> None:
    feats = _snapshot(tmp_path, (("KING", "RD"), ("RIDGECREST", "RD"), ("HAGEN", "RD")))
    maps = load_class_maps(tmp_path, specs={KEY: CLASS_MAPS[KEY]})
    (cmap,) = maps
    assert cmap.covers(HAPPY_VALLEY) and not cmap.covers("or/clackamas/estacada")
    rank = CLASS_MAPS[KEY].rank
    edges = [
        _edge_beside(feats, "KING", "Minor Arterial"),
        _edge_beside(feats, "RIDGECREST", "Collector"),
        _edge_beside(feats, "HAGEN", "Neighborhood"),
    ]
    assert street_ranks(edges, HAPPY_VALLEY, maps) == [
        rank["Minor Arterial"],
        rank["Collector"],
        rank["Neighborhood"],
    ]
    # Another city's lot is not read by Happy Valley's map.
    assert street_ranks(edges, "or/clackamas/estacada", maps) == [None, None, None]


def test_a_street_the_figure_does_not_draw_ranks_nothing(tmp_path: Path) -> None:
    feats = _traced()["features"]
    undrawn = next(
        f for f in feats
        if f["properties"]["tsp_class"] == "Undrawn" and f["properties"]["rlis_type"] == 1500
        and shape(f["geometry"]).length > 200
    )
    name = (undrawn["properties"]["STREETNAME"], undrawn["properties"]["FTYPE"])
    (tmp_path / "rlis_streets.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {**undrawn["properties"], "TYPE": 1500}, "geometry": undrawn["geometry"]}
        ]}),
        encoding="utf-8",
    )
    maps = load_class_maps(tmp_path, specs={KEY: CLASS_MAPS[KEY]})
    g = shape(undrawn["geometry"]).parallel_offset(25.0, "left")
    a, b = g.interpolate(0.4, normalized=True), g.interpolate(0.6, normalized=True)
    assert name and street_ranks([[a.x, a.y, b.x, b.y, STREET_CLASS]], HAPPY_VALLEY, maps) == [None]
