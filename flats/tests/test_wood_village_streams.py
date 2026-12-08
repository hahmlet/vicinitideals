"""Wood Village's stream corridors off the regional map (streams-207,
2026-12-07; FOLLOWUPS 207 item 2).

Every screened place but Wood Village already held a stream or riparian
layer of its own, or the federal stream map (NHD HR) beside it where its code
says its map is not the boundary (offmap-hunt, cws-buffers, clack-709-nhd,
FOLLOWUPS 207's Canby, Sandy and Estacada). Wood Village held only Metro's
Title 3 polygons, standing in for the city's WQ Map, and WVDC 430.140.D(1)
calls that map "a general indicator of the location of vegetated corridors",
the corridor itself fixed in the field by Table 1: up to 200 ft beside steep
ground, with the section's paperwork reaching 100 ft beyond it (430.140.A,
H). So a lot beside a stream the regional map leaves out passed GREEN with
nothing said. The federal stream map is held at 300 ft there, a closer look
only, and the two paperwork flags on the regional map now reach the 100 ft
the code states instead of touch only.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from flats.ingest.quadfit import S5O_COLUMNS, lot_from_row
from flats.ingest.sources import load_pipeline
from flats.provenance.store import ProvenanceStore
from flats.rules.resource_overlays import BY_KEY
from flats.score.screen import CLOSER_LOOK_RESOURCE, Triage
from flats.tests.test_quadfit_bridge import row
from flats.tests.test_screen import LOT, run

ROOT = Path(__file__).resolve().parents[2]
OVERLAYS = ROOT / "Lot Analysis" / "quadfit" / "config" / "overlays.yaml"
WV = "or/multnomah/wood-village"
#: Every Wood Village lot on s1_lots (-122.434..-122.408, 45.524..45.549)
#: falls inside the offmap-hunt box, so the box is unchanged.
WV_LOTS = (-122.434, 45.524, -122.408, 45.549)


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


@pytest.mark.parametrize(("ref", "said"), [
    (f"{WV}/430.140.txt#L68", "The WQ Map is a general indicator of the location of vegetated corridors"),
    (f"{WV}/430.140.txt#L68", "shall be determined in the field"),
    (f"{WV}/430.140.txt#L60", "contain, or are within 100 ft of a WQR and/or HCA"),
    (f"{WV}/430.140.txt#L62", "a Construction Management Plan is required"),
    (f"{WV}/430.140.txt#L82", "as shown on the WQ Map or determined in accordance with Table 1"),
    (f"{WV}/430.140.txt#L84", "enclosed in pipes, culverts or similar structures, are not subject"),
    (f"{WV}/430.130.txt#L69", "200 feet"),
    (f"{WV}/430.130.txt#L74", "all perennial streams and streams draining greater than 100 acres"),
    (f"{WV}/430.170.txt#L62", "New structures, development or landscaping activity"),
    (f"{WV}/430.190.txt#L60", "Prior to issuing any permits in a WQRA a Construction Management Plan"),
    (f"{WV}/430.120.txt#L84", "Adding Title 3 Wetlands"),
])
def test_the_code_makes_the_field_not_the_map_the_corridor(ref, said) -> None:
    assert said in _quote(ref)


def test_the_federal_stream_map_is_a_300_ft_flag_in_wood_village(specs) -> None:
    spec = specs["wood_village_wqr_nhd"]
    assert spec["source"] == "title3_offmap_nhd"
    assert spec["action"] == "flag" and spec["buffer_ft"] == 200 + 100
    assert spec["jurisdictions"] == ["wood_village"]
    assert set(spec["coverage"]) == {"wood_village"}
    assert "wood_village_wqr_nhd_core" not in specs  # never carved
    for doc in ("430.140.txt#L68", "430.130.txt#L64", "430.170.txt#L62"):
        assert f"flats/provenance/docs/{WV}/{doc}" in spec["citation"]
    # Wood Village is not one of the five 200 ft cities nor Fairview's 80 ft.
    assert "wood_village" not in specs["title3_offmap_nhd"]["jurisdictions"]
    assert "wood_village" not in specs["fairview_nrl_nhd"]["jurisdictions"]


@pytest.mark.parametrize(("key", "layer"), [
    ("wood_village_wqr", "metro_title3"),
    ("wood_village_hca", "metro_title13"),
])
def test_the_paperwork_flags_reach_the_stated_100_ft(specs, key, layer) -> None:
    spec = specs[key]
    assert spec["source"] == layer and spec["action"] == "flag"
    assert spec["buffer_ft"] == 100
    assert f"flats/provenance/docs/{WV}/430.140.txt#L60" in spec["citation"]
    # The carve twins (the no-build area itself) stay on the map's edge.
    assert specs[layer]["action"] == "carve" and specs[layer]["buffer_ft"] == 0


def test_the_layer_serves_wood_village_and_skips_piped_reaches() -> None:
    ds = load_pipeline().datasets["overlay_title3_offmap_nhd"]
    assert "or/multnomah/wood-village" in ds.serves
    # StreamRiver, ArtificialPath, Connector only: no Pipeline (428) or
    # Underground Conduit (420), which 430.140.I takes out of the section.
    assert ds.where == "ftype IN (460, 558, 334)"
    x0, y0, x1, y1 = ds.bbox_4326
    assert x0 <= WV_LOTS[0] and y0 <= WV_LOTS[1] and x1 >= WV_LOTS[2] and y1 >= WV_LOTS[3]
    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        import s0_acquire
    finally:
        sys.path.pop(0)
    held = s0_acquire.PHASE2_LAYERS["overlay_title3_offmap_nhd"]
    assert tuple(held["bbox"]) == tuple(ds.bbox_4326) and held["where"] == ds.where


@pytest.mark.parametrize("key", ("wood_village_wqr_nhd", "wood_village_wqr", "wood_village_hca"))
def test_a_wood_village_lot_near_a_stream_is_a_closer_look(key) -> None:
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    inside = lot_from_row(row(jurisdiction="wood_village", **{area.column: True})).facts
    assert key in inside.resource_permits
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons


def test_a_lot_the_flag_does_not_reach_says_nothing() -> None:
    area = BY_KEY["wood_village_wqr_nhd"]
    outside = lot_from_row(row(jurisdiction="wood_village", **{area.column: False})).facts
    assert "wood_village_wqr_nhd" not in outside.resource_permits
