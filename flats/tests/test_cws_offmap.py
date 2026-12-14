"""Clean Water Services' corridor off every map (cws-buffers, 2026-11-30).

Hillsboro, Beaverton, Tigard, Sherwood, King City, Durham and Cornelius (and
unincorporated Washington County) leave stream and wetland corridors to Clean
Water Services. Its Design and Construction Standards count any wetland,
stream, spring, lake or pond as a Sensitive Area by what it is, ask for a site
assessment whenever one is within 200 ft of the site, and run the corridor to
200 ft beside steep ground (Table 3-1). The screen held only Metro's Title 3
for it, so a lot beside a stream or wetland Metro left out passed GREEN. The
federal stream map and both wetland inventories are held at 200 ft: a closer
look only, never carved, never RED.
"""

from __future__ import annotations

import re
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
STATE = ROOT / "flats" / "config" / "jurisdictions" / "or" / "_state.yaml"
# + forest_grove on 2026-12-09 (forest-grove-encode): the city is a CWS member.
CITIES = [
    "hillsboro", "beaverton", "tigard", "sherwood", "king_city", "durham", "cornelius", "forest_grove",
]
STREAMS = ("cws_offmap_nhd", "cws_offmap_nhd_area")
WETLANDS = ("cws_offmap_nwi", "cws_offmap_lwi")
#: Every lot the pdxflood splice holds in the seven cities and unincorporated
#: Washington County (-123.071..-122.746, 45.342..45.580), padded about 400 m.
#: West edge -123.077 -> -123.160 on 2026-12-09 (forest-grove-encode), so the
#: box covers Forest Grove (pipeline.yaml overlay_cws_offmap_nhd).
BOX = (-123.160, 45.338, -122.740, 45.584)

CH3 = "or/cws.dc-standards.ch3.txt"
CH1 = "or/cws.dc-standards.ch1.txt"


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


@pytest.mark.parametrize(("ref", "said"), [
    # A Sensitive Area is the water itself, no map named.
    (f"{CH1}#L667-L674", "Existing and created wetlands; 2. Rivers, streams, and springs, whether flow is perennial or intermittent"),
    (f"{CH1}#L684", "Drainage Ditches."),
    (f"{CH1}#L306", "The delineated boundary of the wetland"),
    # Found later still counts; 200 ft from the site triggers the assessment.
    (f"{CH3}#L137-L138", "if they are subsequently discovered on, or within 200 feet of, the site"),
    (f"{CH3}#L186-L187", "If Water Quality Sensitive Areas appear on or within 200 feet of a site, a Simplified or Standard Site Assessment is required"),
    # The corridor is Table 3-1's.
    (f"{CH3}#L212-L213", "Vegetated Corridor widths shall be measured from the Edge of Sensitive Area"),
    (f"{CH3}#L218", "Vegetated Corridor widths shall be as defined by Table 3-"),
])
def test_the_text_sets_the_area_not_a_map(ref, said) -> None:
    assert said in _quote(ref)


def test_table_3_1_tops_out_at_200_ft() -> None:
    table = _quote(f"{CH3}#L237-L269")
    assert "TABLE 3-1" in table and "Slope ≥25%" in table
    assert table.count("from 50-200 ft.") == 8 and "from 125-200 ft." in table
    assert "Tualatin River 125 ft." in table
    widths = [int(w) for w in re.findall(r"(\d+)\s*ft", table)]
    assert max(widths) == 200


def test_both_chapters_are_declared_where_they_are_stored() -> None:
    declared = {d["id"]: d for d in yaml.safe_load(STATE.read_text(encoding="utf-8"))["code"]}
    for doc in ("cws.dc-standards.ch3", "cws.dc-standards.ch1"):
        # CWS's own host, R&O 26-25 (re-stored 2026-12-13, FOLLOWUPS 237); it was
        # the Internet Archive's copy of R&O 19-22 while the site sat behind a
        # browser check.
        assert declared[doc]["url"].startswith("https://cleanwaterservices.org/")
        assert "RO-26-25" in declared[doc]["url"]
        assert (ROOT / "flats" / "provenance" / "docs" / "or" / f"{doc}.txt").is_file()


@pytest.mark.parametrize("key", STREAMS + WETLANDS)
def test_each_fallback_is_a_200_ft_flag(specs, key) -> None:
    spec = specs[key]
    assert spec["action"] == "flag" and spec["buffer_ft"] == 200
    places = CITIES + (["washington_unincorporated"] if key in WETLANDS else [])
    assert spec["jurisdictions"] == places and set(spec["coverage"]) == set(places)
    assert f"{key}_core" not in specs  # never carved
    # Read against the held text 2026-12-05 (reason_cites.yaml areas).
    assert spec["confidence"] == "verified"
    assert f"flats/provenance/docs/{CH3}#" in spec["citation"]
    assert f"flats/provenance/docs/{CH1}#L667-L684" in spec["citation"]
    assert "tualatin" not in spec["jurisdictions"]


def test_wetlands_reuse_the_state_inventories(specs) -> None:
    assert specs["cws_offmap_nwi"]["source"] == "dsl_nwi_wetlands"
    assert specs["cws_offmap_lwi"]["source"] == "dsl_lwi_wetlands"


def test_unincorporated_streams_stay_with_the_drainage_hazard_hold(specs) -> None:
    held = specs["washington_drainage_hazard_nhd"]
    assert held["buffer_ft"] >= 200 and "washington_unincorporated" in held["jurisdictions"]
    assert all("washington_unincorporated" not in specs[k]["jurisdictions"] for k in STREAMS)


def test_the_cws_proxy_now_cites_the_stored_text(specs) -> None:
    assert f"flats/provenance/docs/{CH3}#" in specs["washington_cws_corridor"]["citation"]
    assert "Not yet read" not in specs["washington_cws_corridor"]["citation"]


@pytest.mark.parametrize(("key", "layer", "geometry"), [
    ("cws_offmap_nhd", "/nhd/MapServer/6", "polyline"),
    ("cws_offmap_nhd_area", "/nhd/MapServer/9", "polygon"),
])
def test_each_layer_is_the_federal_map_over_the_cws_cities(key, layer, geometry) -> None:
    ds = load_pipeline().datasets[f"overlay_{key}"]
    assert ds.url.endswith(layer) and ds.geometry.value == geometry
    assert ds.bbox_4326 == BOX
    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        import s0_acquire
    finally:
        sys.path.pop(0)
    held = s0_acquire.PHASE2_LAYERS[f"overlay_{key}"]
    assert tuple(held["bbox"]) == BOX and held["where"] == ds.where
    if key == "cws_offmap_nhd":
        assert "336" not in ds.where  # CWS 1.03.68 excludes drainage ditches


@pytest.mark.parametrize("key", STREAMS + WETLANDS)
def test_a_lot_near_an_unmapped_water_feature_is_a_closer_look(key) -> None:
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    inside = lot_from_row(row(jurisdiction="beaverton", **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons
