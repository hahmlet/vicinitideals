"""Washington County's drainage hazard areas (FOLLOWUPS 228, CDC 421).

A flood area is a floodplain or a drainage hazard area (421-2.4), and in
either the pod is no listed use. The floodplain is FEMA's and is carved
(``washington_flood_area``). The drainage hazard area is the 25-year flood
ground off FEMA's map (106-63), mapped only on Army Corps sheets kept at the
county (421-1.2 A), and no digitised copy is published. So a lot within 250 ft
of a mapped stream -- the reach 421-3.1 gives a mapped boundary -- is a closer
look with a note naming the county's determination, on three stream maps;
never carved, never RED on this ground alone.
"""

from __future__ import annotations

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
RULINGS = ROOT / "flats" / "config" / "rulings.yaml"
WASHCO = "washington_unincorporated"
RULING = "2026-11-29-washington-drainage-hazard-yellow-note"
CDC = "or/washington/_unincorporated"
KEYS = ("washington_drainage_hazard", "washington_drainage_hazard_metro", "washington_drainage_hazard_nhd")


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(f"{CDC}/{ref}").split())


def test_the_code_says_what_the_hold_rests_on() -> None:
    """The definition, the flood area, the Army Corps maps kept at the county,
    the 250 ft reach, and the listed uses with no quadplex."""
    assert "outside the mapped base flood area" in _quote("cdc.106.definitions.txt#L414-L416")
    assert "four percent chance annual flood" in _quote("cdc.106.definitions.txt#L414-L416")
    doc = "cdc.421.floodplain-drainage-hazard.txt"
    assert "Flood area. A floodplain or drainage hazard area" in _quote(f"{doc}#L93")
    maps = _quote(f"{doc}#L36-L46")
    assert "Drainage Hazard Areas" in maps and "on file at the offices" in maps
    assert "U.S. Army Corps of Engineers" in maps
    reach = _quote(f"{doc}#L189-L206")
    assert "within 250 feet of the map" in reach and "delineation of the drainage hazard area" in reach
    listed = _quote(f"{doc}#L318-L326") + " " + _quote(f"{doc}#L405-L420")
    assert "One detached dwelling" in listed and "One Middle Housing Duplex" in listed
    assert "quadplex" not in listed.lower() and "townhouse" not in listed.lower()


@pytest.mark.parametrize("key", KEYS)
def test_each_stream_map_is_a_250_ft_flag_in_the_county(specs, key) -> None:
    spec = specs[key]
    assert spec["action"] == "flag" and "source" not in spec  # its own layer
    assert spec["buffer_ft"] == 250 and spec["jurisdictions"] == [WASHCO]
    assert RULING in spec["citation"] and "421-3.1" in spec["citation"]
    assert f"{key}_core" not in specs  # never carved
    # Not "verified": the hold rests on a coordinator call (2026-11-30, rel15-notes).
    # Read against the held text 2026-12-05 (reason_cites.yaml areas).
    assert spec["confidence"] == "verified"


@pytest.mark.parametrize("key", KEYS)
def test_each_stream_map_is_acquired_as_lines(key) -> None:
    ds = load_pipeline().datasets[f"overlay_{key}"]
    assert ds.geometry.value == "polyline"
    assert CDC in ds.serves


def test_the_usgs_map_is_asked_for_the_urban_county_only() -> None:
    ds = load_pipeline().datasets["overlay_washington_drainage_hazard_nhd"]
    assert ds.bbox_4326 == (-123.05, 45.30, -122.70, 45.62)


@pytest.mark.parametrize("key", KEYS)
def test_a_lot_near_a_stream_is_a_closer_look_with_the_county_s_note(key) -> None:
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    assert "Drainage Hazard Area Information Request" in area.words
    assert "25-year flood" in area.words and RULING in area.cite
    inside = lot_from_row(row(jurisdiction=WASHCO, **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons


def test_the_hold_is_registered_for_the_county_only() -> None:
    register = yaml.safe_load(RULINGS.read_text(encoding="utf-8"))
    [entry] = [e for e in register if e["id"] == RULING]
    assert entry["kind"] == "ruling"
    assert entry["scope"] == {"county": "washington", "city": "_unincorporated"}
    # A coordinator call, labelled as one (2026-11-30, rel15-notes): the 250 ft
    # is 421-3.1's figure, holding a lot at it the coordinator's choice.
    assert "coordinator call" in entry["source"] and "not a Steph ruling" in entry["source"]
    assert "Lot Analysis/quadfit/config/overlays.yaml" in entry["encoded_in"]


def test_no_height_above_the_stream_releases_a_lot() -> None:
    """The boundary is a study's answer, not a printed height (FOLLOWUPS 502):
    the most restrictive of the Corps sheets, a published flood elevation or an
    engineer's flow study, so standing high above a stream clears nothing."""
    doc = "cdc.421.floodplain-drainage-hazard.txt"
    sources = _quote(f"{doc}#L36-L55")
    assert "most restrictive flood boundary information shall be utilized" in sources
    assert "hydraulic analysis" in sources and "licensed professional engineer" in sources
    assert "surface elevations for the drainage hazard area" in _quote(f"{doc}#L202-L206")
    assert "feet" not in sources and "feet" not in _quote("cdc.106.definitions.txt#L414-L416")
    register = yaml.safe_load(RULINGS.read_text(encoding="utf-8"))
    [entry] = [e for e in register if e["id"] == "2026-12-24-washington-drainage-hazard-no-height-release"]
    assert entry["scope"] == {"county": "washington", "city": "_unincorporated"}
    assert "coordinator call" in entry["source"]
