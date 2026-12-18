"""Lakes off the cities' maps, and streams too small to protect (lakes-drainage,
2026-12-07).

A. Natural lakes. Gladstone, Happy Valley, Milwaukie, Troutdale and Wood
Village name natural lakes a primary protected water feature and make their
text, not their map, the boundary; Fairview protects Fairview Lake by name;
Clean Water Services makes any natural lake, pond or in-stream impoundment a
Sensitive Area. None of them held a lake layer, so a lot beside a lake the maps
leave out passed with nothing said. NHD HR's waterbodies are laid at each
code's widest stated reach, a closer look only.

B. Drainage. Milwaukie and Troutdale protect an intermittent stream only
downstream of the point where 50 acres drain to it, and neither presumes a
stream perennial. The federal stream lines NHD calls intermittent or
ephemeral whose NHDPlus HR drainage area is under 50 acres are left out there.
Gladstone, Happy Valley, West Linn, Wood Village and CWS keep every line, each
for a stated reason.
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
T3_BOX = (-122.685, 45.335, -122.365, 45.565)
# West edge -123.077 -> -123.160 and forest_grove added on 2026-12-12 (rel19 pack):
# forest-grove-encode (2026-12-09) put Forest Grove under the CWS lake layer.
CWS_LAKE_BOX = (-123.160, 45.327, -122.717, 45.584)
#: Tualatin's lots on the 2026-12-05 three-county copy (JURIS_CITY).
TUALATIN_LOTS = (-122.8159, 45.3325, -122.723, 45.403)
CWS = ["hillsboro", "beaverton", "tigard", "sherwood", "king_city", "durham", "cornelius",
       "forest_grove", "washington_unincorporated", "tualatin"]
FIFTY_ACRES_SQKM = 0.2023

GL = "or/clackamas/gladstone/17.27.wq.txt"
HV = "or/clackamas/happy-valley/16.34.natural-resources.txt"
MILD = "or/clackamas/milwaukie/19/19.201.txt"
MIL = "or/clackamas/milwaukie/19.400.overlays.txt"
WL = "or/clackamas/west-linn"
TRD = "or/multnomah/troutdale/1/1.040.txt"
WV = "or/multnomah/wood-village"
FV = "or/multnomah/fairview/19.106.txt"
CH1 = "or/cws.dc-standards.ch1.txt"
CH3 = "or/cws.dc-standards.ch3.txt"
ZDO = "or/clackamas/_unincorporated/zdo.709.txt"


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


def _s0(key: str) -> dict:
    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        import s0_acquire
    finally:
        sys.path.pop(0)
    return s0_acquire.PHASE2_LAYERS[key]


# ---------------------------------------------------------------- A. lakes


@pytest.mark.parametrize(("ref", "said"), [
    (f"{GL}#L79", "natural lakes"),
    (f"{HV}#L87", "wetlands, natural lakes, and springs"),
    (f"{HV}#L430", "Wetlands, lakes (natural), and springs."),
    (f"{MILD}#L532", "Natural lakes."),
    (f"{TRD}#L260", "Natural lakes."),
    (f"{WV}/430.130.txt#L74", "natural lakes and springs"),
    (f"{FV}#L1048", "A protected riparian buffer of 50 feet from the top of Fairview Lake's bank"),
    (f"{CH1}#L674", "Natural lakes, ponds, and in- stream impoundments."),
    (f"{CH1}#L682-L683", "An off-stream recreational lake, wastewater treatment lagoon, fire pond or reservoir"),
    (f"{CH3}#L250-L251", "Natural lakes, ponds, and in-stream"),
])
def test_each_code_protects_its_lakes(ref, said) -> None:
    assert said in _quote(ref)


def test_west_linn_protects_no_lake() -> None:
    # Its water resource is a stream or wetland on the WRA map: no lake key.
    assert "Any stream or wetland identified on the West Linn WRA map" in _quote(
        f"{WL}/02.definitions.txt#L1067")


@pytest.mark.parametrize(("key", "reach", "places"), [
    ("title3_offmap_nhd_lake", 200, ["gladstone", "happy_valley", "milwaukie", "troutdale"]),
    ("wood_village_wqr_nhd_lake", 200 + 100, ["wood_village"]),
    ("fairview_lake_nhd", 50, ["fairview"]),
    ("cws_offmap_nhd_lake", 200, CWS),
])
def test_each_lake_flag_holds_the_codes_widest_reach(specs, key, reach, places) -> None:
    spec = specs[key]
    assert spec["action"] == "flag" and spec["buffer_ft"] == reach
    assert spec["jurisdictions"] == places and set(spec["coverage"]) == set(places)
    assert f"{key}_core" not in specs  # never carved
    assert spec["confidence"] == "verified"
    assert "west_linn" not in spec["jurisdictions"]


def test_fairview_reads_only_fairview_lake(specs) -> None:
    spec = specs["fairview_lake_nhd"]
    assert spec["source"] == "title3_offmap_nhd_lake"
    assert spec["keep_where"] == {"GNIS_NAME": ["Fairview Lake"]}
    assert specs["wood_village_wqr_nhd_lake"]["source"] == "title3_offmap_nhd_lake"


@pytest.mark.parametrize(("key", "where", "box"), [
    ("overlay_title3_offmap_nhd_lake", "FTYPE = 390", T3_BOX),
    ("overlay_cws_offmap_nhd_lake", "FTYPE IN (390, 436)", CWS_LAKE_BOX),
])
def test_each_lake_layer_is_nhd_waterbodies_and_s0_agrees(key, where, box) -> None:
    ds = load_pipeline().datasets[key]
    assert ds.url.endswith("/nhd/MapServer/12") and ds.where == where
    assert tuple(ds.bbox_4326) == box
    held = _s0(key)
    assert tuple(held["bbox"]) == box and held["where"] == where and held["url"] == ds.url


def test_the_cws_lake_box_holds_tualatin() -> None:
    x0, y0, x1, y1 = CWS_LAKE_BOX
    assert x0 <= TUALATIN_LOTS[0] and y0 <= TUALATIN_LOTS[1]
    assert x1 >= TUALATIN_LOTS[2] and y1 >= TUALATIN_LOTS[3]
    assert "or/clackamas/tualatin" in load_pipeline().datasets["overlay_cws_offmap_nhd_lake"].serves


# ------------------------------------------------------------- B. drainage


@pytest.mark.parametrize(("ref", "said"), [
    (f"{MILD}#L535", "intermittent streams and seeps downstream of the point at which 50 acres are drained"),
    (f"{MILD}#L530", "Streams carrying year-round flow."),
    (f"{MIL}#L2160", "Secondary protected water features include intermittent streams draining 50 to 100 acres"),
    (f"{TRD}#L262-L263", "Includes intermittent streams and seeps downstream of the point at which fifty (50) acres are drained"),
    (f"{TRD}#L257", "Streams carrying year-round flow."),
])
def test_milwaukie_and_troutdale_protect_no_intermittent_stream_under_50_acres(ref, said) -> None:
    assert said in _quote(ref)


@pytest.mark.parametrize(("ref", "said"), [
    # Gladstone and the county protect every intermittent stream.
    (f"{GL}#L79", "Secondary protected water features include all intermittent streams draining 100 acres or less"),
    (f"{ZDO}#L23", "Intermittent streams draining 100 acres or less are secondary protected water resources"),
    # Happy Valley: 25 ft under 50 acres, the zone within 200 ft, perennial until proven.
    (f"{HV}#L423", "Less than 50 acres"),
    (f"{HV}#L438", "Streams are considered perennial until proven intermittent"),
    # West Linn protects ephemeral streams.
    (f"{WL}/32.water-resource-areas.txt#L370", "Ephemeral Stream"),
    # CWS: every stream is a Sensitive Area, perennial unless shown otherwise.
    (f"{CH1}#L672-L673", "Rivers, streams, and springs, whether flow is perennial or intermittent"),
    (f"{CH1}#L561", "considered perennial unless determined to be intermittent"),
    # Wood Village's table sends the reader to definitions not held.
    (f"{WV}/430.130.txt#L67", "Protected Water Feature Type (see definitions)"),
])
def test_the_places_that_keep_every_line_say_why(ref, said) -> None:
    assert said in _quote(ref)


def test_only_milwaukie_and_troutdale_drop_small_streams(specs) -> None:
    drained = specs["title3_offmap_nhd_drained"]
    assert drained["source"] == "title3_offmap_nhd" and drained["buffer_ft"] == 200
    assert drained["jurisdictions"] == ["milwaukie", "troutdale"]
    assert drained["drop_matching"] == {"layer": "title3_offmap_nhd_small",
                                        "field": "permanent_identifier"}
    assert drained["confidence"] == "verified"
    assert specs["title3_offmap_nhd"]["jurisdictions"] == ["gladstone", "happy_valley", "west_linn"]
    # Every other stream fallback reads every line.
    for key, spec in specs.items():
        if key != "title3_offmap_nhd_drained":
            assert "drop_matching" not in spec, key
    assert specs["wood_village_wqr_nhd"]["source"] == "title3_offmap_nhd"


def test_the_small_layer_names_only_small_intermittent_or_ephemeral_streams() -> None:
    ds = load_pipeline().datasets["overlay_title3_offmap_nhd_small"]
    assert ds.url.endswith("/NHDPlus_HR/MapServer/3")
    assert ds.where == "ftype = 460 AND fcode IN (46003, 46007) AND totdasqkm < 0.2023"
    assert "permanent_identifier" in ds.fields and tuple(ds.bbox_4326) == T3_BOX
    # 50 acres in square kilometres, rounded down: never names a 50-acre line.
    assert FIFTY_ACRES_SQKM <= 50 * 0.0040468564224 < FIFTY_ACRES_SQKM + 0.0001
    held = _s0("overlay_title3_offmap_nhd_small")
    assert held["where"] == ds.where and tuple(held["bbox"]) == T3_BOX
    # The lines it drops from carry the identifier to match on.
    nhd = load_pipeline().datasets["overlay_title3_offmap_nhd"]
    assert "permanent_identifier" in nhd.fields
    assert "permanent_identifier" in _s0("overlay_title3_offmap_nhd")["fields"]


# ------------------------------------------------------------------ screen


@pytest.mark.parametrize(("key", "place"), [
    ("title3_offmap_nhd_lake", "milwaukie"),
    ("wood_village_wqr_nhd_lake", "wood_village"),
    ("fairview_lake_nhd", "fairview"),
    ("cws_offmap_nhd_lake", "tigard"),
    ("title3_offmap_nhd_drained", "troutdale"),
])
def test_a_lot_near_one_is_a_closer_look_never_red(key, place) -> None:
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    inside = lot_from_row(row(jurisdiction=place, **{area.column: True})).facts
    assert key in inside.resource_permits
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons
    outside = lot_from_row(row(jurisdiction=place, **{area.column: False})).facts
    assert key not in outside.resource_permits
