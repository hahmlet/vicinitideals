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

clack-709-nhd (2026-11-30) added NHD HR lakes (natural lakes are primary
resources, 709.02(3)), widened the federal layers' box from the lots that were
non-red that day to the county's whole part of the UGB, where the WQRAD
reaches, and read Table 709-1's notes 1 and 2, which cap the corridor at 200 ft.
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
KEYS = ("clackamas_wqra_nhd", "clackamas_wqra_nhd_area", "clackamas_wqra_nhd_lake")
#: Each key's buffer: Table 709-1's widest, plus the line's half-channel margin.
REACH = {"clackamas_wqra_nhd": 225, "clackamas_wqra_nhd_area": 200, "clackamas_wqra_nhd_lake": 200,
         "clackamas_wqra_lwi": 200, "clackamas_wqra_nwi": 200}
WETLANDS = {"clackamas_wqra_lwi": "dsl_lwi_wetlands", "clackamas_wqra_nwi": "dsl_nwi_wetlands"}
#: Clackamas County's part of the Metro UGB (-122.76..-122.373, 45.283..45.47,
#: s1_ugb clipped at the Multnomah line, 2026-11-30), padded about 400 m.
BOX = (-122.815, 45.278, -122.368, 45.475)
#: The first box, every non-red unincorporated lot of the pdxflood splice.
FIRST_BOX = (-122.75, 45.325, -122.485, 45.47)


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
    # Read against the held text 2026-12-05 (reason_cites.yaml areas).
    assert spec["confidence"] == "verified"
    # Metro's Title 3 stays the first source, untouched.
    assert specs["clackamas_wqra"]["source"] == "metro_title3"


@pytest.mark.parametrize(("key", "layer", "geometry"), [
    ("clackamas_wqra_nhd", "/nhd/MapServer/6", "polyline"),
    ("clackamas_wqra_nhd_area", "/nhd/MapServer/9", "polygon"),
    ("clackamas_wqra_nhd_lake", "/nhd/MapServer/12", "polygon"),
])
def test_each_layer_is_the_federal_map_over_the_urban_county(key, layer, geometry) -> None:
    ds = load_pipeline().datasets[f"overlay_{key}"]
    assert ds.url.endswith(layer) and ds.geometry.value == geometry
    assert ds.bbox_4326 == BOX
    # 2026-12-08 (lane state-gaps): also read for the state riparian setback
    # in Oregon City, Wilsonville and Tualatin (overlays.yaml state_riparian_clackamas*).
    shared = key in ("clackamas_wqra_nhd", "clackamas_wqra_nhd_area")
    assert list(ds.serves) == ["or/clackamas/_unincorporated"] + (
        ["or/clackamas/oregon-city", "or/clackamas/wilsonville", "or/clackamas/tualatin"]
        if shared else []
    )


def test_the_box_holds_the_county_s_whole_ugb_not_today_s_greens() -> None:
    """The WQRAD reaches every parcel inside the UGB or the Metro boundary
    (709.02(1)). A box cut to the lots that were non-red one day would read a
    lot that later turns non-red outside it as dry, so it holds the county's
    whole part of the UGB, and the first box inside it."""
    assert "inside the Metropolitan Service District Boundary or the Portland Metropolitan Urban Growth Boundary" in _quote("L7")
    west, south, east, north = BOX
    ugb = (-122.76, 45.283, -122.373, 45.47)  # measured, before the pad
    assert west < ugb[0] and south < ugb[1] and east > ugb[2] and north > ugb[3]
    assert west <= FIRST_BOX[0] and south <= FIRST_BOX[1] and east >= FIRST_BOX[2] and north >= FIRST_BOX[3]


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


def test_no_corridor_runs_past_200_ft() -> None:
    """Table 709-1 note 1 stops measuring 150 ft out, and the break-plus-50
    row is for steep ground running less than 150 ft, so 150 + 50 is the most
    that row gives; a ravine whose top lies further out is the 200 ft row.
    Note 2 makes the width horizontal, as a map buffer is."""
    note1 = _quote("L36")
    assert "a point 150 feet from the starting point of measurement is reached, whichever occurs first" in note1
    assert "the top of ravine is the break in the greater-than-25-percent slope" in note1
    assert "≥ 25 percent for less than 150 feet" in _quote("L32") and "plus 50 feet" in _quote("L32")
    assert "shall be measured horizontally" in _quote("L38")
    assert max(REACH.values()) - 25 == 200  # the line's pad is the margin, not the code


def test_natural_lakes_are_primary_and_reservoirs_are_left_out(specs) -> None:
    assert "natural lakes" in _quote("L21")
    assert "streams or other waters of the state" in _quote("L54")
    spec = specs["clackamas_wqra_nhd_lake"]
    assert f"flats/provenance/docs/{ZDO}#L7,L21,L27-L34,L48,L54" in spec["citation"]
    ds = load_pipeline().datasets["overlay_clackamas_wqra_nhd_lake"]
    assert ds.where == "FTYPE = 390"  # LakePond; 436 Reservoir is constructed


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
    # Read against the held text 2026-12-05 (reason_cites.yaml areas).
    assert spec["confidence"] == "verified"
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
    """The county's own map is no boundary, so the habitat map releases
    nothing; only the corridor's own measurement does (test_stream_corridor.py)."""
    held = held_permits_on({"ovl_clackamas_wqra_nhd": True, "ovl_clackamas_wqra_nhd_area": False})
    assert held == ("clackamas_wqra_nhd",)


def test_currin_creek_carries_the_same_half_channel_margin(specs) -> None:
    """Estacada's 70 ft runs from Currin Creek's mean high water line; the
    federal line is the channel's centre. The FOLLOWUPS 236 margin extends by
    analogy (coordinator call 2026-12-05, cov-clack-c): 95 ft, still a flag."""
    spec = specs["estacada_currin_creek"]
    assert spec["buffer_ft"] == 70 + 25
    assert spec["action"] == "flag"
    store = ProvenanceStore()
    for ref in ("or/clackamas/estacada/16.16/16.16.040.txt#L118", "or/clackamas/estacada/16.25/16.25.050.txt#L75"):
        assert "within seventy (70) feet of the mean high water line of Currin Creek" in store.quote(ref)
    assert "95 ft" in BY_KEY["estacada_currin_creek"].words
    register = yaml.safe_load((ROOT / "flats" / "config" / "rulings.yaml").read_text(encoding="utf-8"))
    (entry,) = [r for r in register if r["id"] == "2026-12-05-estacada-currin-creek-half-channel"]
    assert entry["source"].startswith("coordinator call") and "COORDINATOR CALL" in entry["ruling"]
