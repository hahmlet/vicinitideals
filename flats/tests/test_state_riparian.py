"""The state's 100 ft riparian setback where no riparian programme is held.

OAR 660-046-0010(3)(a)(A)(iii): "If a Medium or Large City has not adopted
land use regulations pursuant to OAR 660-023-0090 (Riparian Corridors), it must
apply a 100-foot setback to Middle Housing developed along a riparian
corridor." Hillsboro, Tigard and Washington County cite 0090 or its safe
harbour in held text and are left out. The other places, whose stored code
shows no 0090 programme (or reaches riparian ground only through Metro Title 13
or Goal 5 by name) and which carry no stream flag of 100 ft or more, get the
federal stream map at the state's width (lane state-gaps 2026-12-08,
FOLLOWUPS 249 finding 2). A closer look only: never carved, never RED.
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
RULE = "or/660/660-046-0010.txt#L30"
MULT = ["portland", "gresham", "fairview", "wood_village", "multnomah_unincorporated"]
CLACK = ["oregon_city", "wilsonville", "tualatin"]
BOX = (-122.845, 45.42, -122.36, 45.655)
#: Every place the state setback reaches but whose lakes and reservoirs no flag
#: held at 100 ft or more (nhd-streams-207): the eleven stream-row places but
#: Tualatin (cws_offmap_nhd_lake, 200 ft, reservoirs too) and West Linn, plus the
#: Metro places whose own lake flag is LakePond only.
LAKE = [
    "portland", "gresham", "fairview", "wood_village", "troutdale", "multnomah_unincorporated",
    "oregon_city", "wilsonville", "west_linn", "gladstone", "happy_valley", "milwaukie",
    "clackamas_unincorporated", "canby", "sandy", "molalla", "estacada",
]
LAKE_BOX = (-122.845, 45.13, -122.22, 45.655)
WATER_AREA = "or/660/660-023-0090.txt#L29"

#: key -> (source it reads, buffer, places)
ROWS = {
    "state_riparian_nhd": (None, 125, MULT),
    "state_riparian_nhd_area": (None, 100, MULT),
    "state_riparian_clackamas": ("clackamas_wqra_nhd", 125, CLACK),
    "state_riparian_clackamas_area": ("clackamas_wqra_nhd_area", 100, CLACK),
    "state_riparian_canby": ("nhd_flowline_canby", 125, ["canby"]),
    "state_riparian_sandy": ("nhd_flowline_sandy", 125, ["sandy"]),
    "state_riparian_molalla": ("nhd_flowline_molalla", 125, ["molalla"]),
    "state_riparian_estacada": ("nhd_flowline_estacada", 125, ["estacada"]),
    "state_riparian_medium_area": ("nhd_river_area", 100, ["canby", "sandy", "estacada"]),
    "state_riparian_nhd_lake": (None, 100, LAKE),
}

#: Held text that cites 0090 or its safe harbour: these places are not held.
ADOPTED = ["hillsboro", "tigard", "washington_unincorporated"]


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def test_the_rule_says_100_ft_where_no_0090_programme_is_adopted() -> None:
    said = " ".join(ProvenanceStore().quote(RULE).split())
    assert "has not adopted land use regulations pursuant to OAR 660-023-0090" in said
    assert "must apply a 100-foot setback to Middle Housing developed along a riparian corridor" in said


@pytest.mark.parametrize("key", ROWS)
def test_each_row_is_a_flag_at_the_state_width(specs, key) -> None:
    source, buffer_ft, places = ROWS[key]
    spec = specs[key]
    assert spec["action"] == "flag" and spec["buffer_ft"] == buffer_ft
    assert spec.get("source") == source
    assert spec["jurisdictions"] == places and set(spec["coverage"]) == set(places)
    assert f"flats/provenance/docs/{RULE}" in spec["citation"]
    assert f"{key}_core" not in specs  # never carved
    assert not set(places) & set(ADOPTED)


@pytest.mark.parametrize(("key", "layer", "geometry"), [
    ("state_riparian_nhd", "/nhd/MapServer/6", "polyline"),
    ("state_riparian_nhd_area", "/nhd/MapServer/9", "polygon"),
])
def test_the_multnomah_layers_are_the_federal_map_over_the_five_places(key, layer, geometry) -> None:
    ds = load_pipeline().datasets[f"overlay_{key}"]
    assert ds.url.endswith(layer) and ds.geometry.value == geometry
    assert tuple(ds.bbox_4326) == BOX
    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        import s0_acquire
    finally:
        sys.path.pop(0)
    held = s0_acquire.PHASE2_LAYERS[f"overlay_{key}"]
    assert tuple(held["bbox"]) == BOX and held["where"] == ds.where


@pytest.mark.parametrize("key", ROWS)
def test_a_lot_near_a_stream_is_a_closer_look(key) -> None:
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    inside = lot_from_row(row(jurisdiction="portland", **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons


def test_a_lake_or_pond_is_a_riparian_corridors_water_area() -> None:
    said = " ".join(ProvenanceStore().quote(WATER_AREA).split())
    assert "the area between the banks of a lake, pond, river" in said
    assert "excluding man-made farm ponds" in said


def test_the_lake_layer_is_every_lake_pond_and_reservoir_over_every_place() -> None:
    ds = load_pipeline().datasets["overlay_state_riparian_nhd_lake"]
    assert ds.url.endswith("/nhd/MapServer/12") and ds.geometry.value == "polygon"
    assert ds.where == "FTYPE IN (390, 436)"  # only a farm pond is left out; NHD names none
    assert tuple(ds.bbox_4326) == LAKE_BOX
    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        import s0_acquire
    finally:
        sys.path.pop(0)
    held = s0_acquire.PHASE2_LAYERS["overlay_state_riparian_nhd_lake"]
    assert tuple(held["bbox"]) == LAKE_BOX and held["where"] == ds.where


def test_every_place_the_stream_rows_reach_holds_its_lakes_at_100_ft(specs) -> None:
    streams = {j for k, (_, _, places) in ROWS.items() if k != "state_riparian_nhd_lake" for j in places}
    # Tualatin's lakes and reservoirs are cws_offmap_nhd_lake's, at 200 ft.
    cws = specs["cws_offmap_nhd_lake"]
    assert "tualatin" in cws["jurisdictions"] and cws["buffer_ft"] >= 100
    assert streams - {"tualatin"} <= set(specs["state_riparian_nhd_lake"]["jurisdictions"])
