"""Clackamas ZDO 709 water quality resource areas the county's map leaves out
(FOLLOWUPS 236).

The WQRA flag stood on Metro's Title 3 polygons alone, a stand-in for the
county's WQRA Map. But 709.02 makes the text, not the map, the boundary, and
says "there may be WQRAs not shown on the WQRA Map", so a lot beside a stream
Metro's map leaves out passed GREEN with nothing said. The federal stream map
(NHD HR, as over Canby, Sandy and Estacada) is laid beside it at Table 709-1's
widest corridor, 200 ft, because neither the stream's class nor the slope
beside it is measured; a stream line, the channel's centre, carries a 25 ft
coordinator margin for the half channel to the bankfull edge. 709's wetlands
are held the same way, 200 ft around DSL's local inventory and the NWI. A
closer look only: never carved, never RED.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from flats.ingest.quadfit import S5O_COLUMNS, held_permits_on, lot_from_row
from flats.ingest.sources import load_pipeline
from flats.provenance.store import ProvenanceStore
from flats.rules.resource_overlays import BY_KEY
from flats.score.screen import CLOSER_LOOK_RESOURCE, Triage
from flats.tests.test_quadfit_bridge import row
from flats.tests.test_screen import LOT, run

ROOT = Path(__file__).resolve().parents[2]
OVERLAYS = ROOT / "Lot Analysis" / "quadfit" / "config" / "overlays.yaml"
COUNTY = "clackamas_unincorporated"
ZDO = "or/clackamas/_unincorporated/zdo.709.txt"
KEYS = ("clackamas_wqra_nhd", "clackamas_wqra_nhd_area")
#: Each key's buffer: Table 709-1's widest, plus the line's half-channel margin.
REACH = {"clackamas_wqra_nhd": 225, "clackamas_wqra_nhd_area": 200,
         "clackamas_wqra_lwi": 200, "clackamas_wqra_nwi": 200}
WETLANDS = {"clackamas_wqra_lwi": "dsl_lwi_wetlands", "clackamas_wqra_nwi": "dsl_nwi_wetlands"}
#: Every non-red unincorporated lot of the pdxflood splice (-122.742..-122.493,
#: 45.334..45.464), padded about 400 m.
BOX = (-122.75, 45.325, -122.485, 45.47)


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def _quote(lines: str) -> str:
    return " ".join(ProvenanceStore().quote(f"{ZDO}#{lines}").split())


def test_the_code_says_the_map_is_not_the_boundary() -> None:
    said = _quote("L44-L48")
    assert "The text of Section 709 shall determine the boundaries of a WQRA" in said
    assert "The WQRA Map shall be a reference" in said
    assert "there may be WQRAs not shown on the WQRA Map" in said


def test_the_widest_corridor_is_200_ft_and_turns_on_what_is_not_measured() -> None:
    """Table 709-1: the width turns on the class (drainage area) and the slope
    beside the stream; 200 ft is its largest figure."""
    table = _quote("L27-L34")
    assert "Primary Protected Water Resource ≥ 25 percent for 150 feet or more" in table
    assert "200 feet[3]" in table
    assert "< 25 percent" in table and "50 feet" in table and "15 feet" in table
    assert "Edge of bankfull stage" in table
    assert "intermittent streams draining more than 100 acres" in _quote("L21")
    assert "Intermittent streams draining 100 acres or less are secondary" in _quote("L23")
    # Footnote [4] reduces only "beyond the slope break", on a geotechnical report.
    assert "maximum reduction of 25 feet" in _quote("L42")


def test_nothing_in_709_bars_the_dwelling() -> None:
    """709.05 prohibits two things, neither a house; 709.06 asks for paperwork."""
    banned = _quote("L154-L160")
    assert "invasive non-native or noxious vegetation" in banned
    assert "Uncontained areas of hazardous materials" in banned
    assert "dwelling" not in banned.lower()
    review = _quote("L166-L192")
    assert "Construction Management Plan" in review and "WQRA Boundary Verification" in review
    assert "WQRA Development Permit" in review


@pytest.mark.parametrize("key", KEYS)
def test_each_federal_layer_is_a_flag_at_the_widest_corridor(specs, key) -> None:
    spec = specs[key]
    assert spec["action"] == "flag" and "source" not in spec  # its own layer
    assert spec["buffer_ft"] == REACH[key] and spec["jurisdictions"] == [COUNTY]
    assert "keep_where" not in spec  # every stream: the class is not on the map
    assert f"{key}_core" not in specs  # never carved
    assert "Table 709-1" in spec["citation"] and "not shown on the WQRA Map" in spec["citation"]
    assert f"flats/provenance/docs/{ZDO}#" in spec["citation"]
    assert spec["confidence"] == "needs_verification"
    # Metro's Title 3 stays the first source, untouched.
    assert specs["clackamas_wqra"]["source"] == "metro_title3"


@pytest.mark.parametrize(("key", "layer", "geometry"), [
    ("clackamas_wqra_nhd", "/nhd/MapServer/6", "polyline"),
    ("clackamas_wqra_nhd_area", "/nhd/MapServer/9", "polygon"),
])
def test_each_layer_is_the_federal_map_over_the_urban_county(key, layer, geometry) -> None:
    ds = load_pipeline().datasets[f"overlay_{key}"]
    assert ds.url.endswith(layer) and ds.geometry.value == geometry
    assert ds.bbox_4326 == BOX
    assert list(ds.serves) == ["or/clackamas/_unincorporated"]


def test_the_standalone_acquire_asks_for_the_same_layers() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        import s0_acquire
    finally:
        sys.path.pop(0)
    pipe = load_pipeline().datasets
    for key in KEYS:
        held = s0_acquire.PHASE2_LAYERS[f"overlay_{key}"]
        assert tuple(held["bbox"]) == BOX == pipe[f"overlay_{key}"].bbox_4326
        assert held["where"] == pipe[f"overlay_{key}"].where


def test_the_line_s_pad_is_a_labelled_coordinator_margin(specs) -> None:
    """The flowline is the channel's centre; Table 709-1 measures from the
    bankfull edge. 25 ft is the coordinator's margin, said so, not the code's."""
    spec = specs["clackamas_wqra_nhd"]
    assert spec["buffer_ft"] == 200 + 25
    raw = OVERLAYS.read_text(encoding="utf-8")
    assert "25 ft coordinator margin for the half" in raw
    assert "half-channel margin" in spec["name"]


def test_709_protects_wetlands_from_their_delineated_edge() -> None:
    wet = _quote("L9-L19")
    assert "A wetland shall be a primary protected water resource" in wet
    assert "is not a constructed wetland" in wet and "one-fourth mile" in wet
    assert _quote("L31").count("Delineated edge of protected wetland") == 1
    assert "200 feet" in _quote("L31")


@pytest.mark.parametrize(("key", "source"), sorted(WETLANDS.items()))
def test_each_wetland_map_is_a_200_ft_flag_in_the_county(specs, key, source) -> None:
    spec = specs[key]
    assert spec["action"] == "flag" and spec["source"] == source
    assert spec["buffer_ft"] == 200 and spec["jurisdictions"] == [COUNTY]
    assert f"{key}_core" not in specs  # never carved
    assert "709.02(2)" in spec["citation"] and f"flats/provenance/docs/{ZDO}#L9-L19" in spec["citation"]
    assert spec["confidence"] == "needs_verification"
    # The wetland map itself stays the state's touch flag everywhere.
    assert specs[source]["jurisdictions"] == "all" and specs[source].get("buffer_ft", 0) == 0


@pytest.mark.parametrize("key", [*KEYS, *WETLANDS])
def test_a_lot_near_an_unmapped_resource_is_a_closer_look(key) -> None:
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    assert f"{REACH[key]} ft" in area.words and "boundary verification" in area.words
    assert "Table 709-1" in area.cite and "709.06" in area.cite
    inside = lot_from_row(row(jurisdiction=COUNTY, **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons


def test_the_federal_flag_is_not_released_with_the_hca() -> None:
    """No measurement releases it: the county's own map is no boundary."""
    held = held_permits_on({"ovl_clackamas_wqra_nhd": True, "ovl_clackamas_wqra_nhd_area": False})
    assert held == ("clackamas_wqra_nhd",)
