"""Portland's unmapped watercourses (PCC 24.50.050.I) and its Greenway overlay
letters (PCC 33.440), reread-gaps 2026-12-08.

reread-detached left two Portland gaps open. A watercourse no flood study
maps, draining about an acre, is a flood hazard area with a floodway at
least 15 ft wide, set case by case; nothing held a line for one, so a lot
beside an unmapped stream screened flood-free. And the Greenway overlay's
letters (n, r, g, i, q) put new development under a greenway review no
layer read; no lot not already RED carries one today, so the hold is laid
before one does. Both are closer looks (YELLOW) off quadfit flags.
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
from flats.rules.resource_overlays import BY_KEY, permits_on, red_on
from flats.score.screen import CLOSER_LOOK_RESOURCE, Triage
from flats.tests.test_quadfit_bridge import row
from flats.tests.test_screen import LOT, run

ROOT = Path(__file__).resolve().parents[2]
OVERLAYS = ROOT / "Lot Analysis" / "quadfit" / "config" / "overlays.yaml"
RULINGS = ROOT / "flats" / "config" / "rulings.yaml"
PDX = "or/multnomah/portland"
CALL = "2026-12-08-pdx-unmapped-watercourse-50ft"


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def _s0(key: str) -> dict:
    sys.path.insert(0, str(ROOT / "Lot Analysis" / "quadfit"))
    try:
        import s0_acquire
    finally:
        sys.path.pop(0)
    return s0_acquire.PHASE2_LAYERS[key]


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


@pytest.mark.parametrize(("ref", "said"), [
    (f"{PDX}/24.50/24.50.050.txt#L48", "Unidentified Watercourse Flood Zones"),
    (f"{PDX}/24.50/24.50.050.txt#L49", "generally draining one acre or more"),
    (f"{PDX}/24.50/24.50.050.txt#L51", "The width of the floodway may not be less than 15 feet"),
    (f"{PDX}/24.50/24.50.030.txt#L127-L128", "Watercourses may be either natural or artificial"),
    (f"{PDX}/24.50/24.50.060.txt#L5", "In all flood hazard areas defined in Section 24.50.050"),
    (f"{PDX}/24.50/24.50.060.txt#L60", "Encroachments into the floodway"),
    (f"{PDX}/33.440.txt#L82-L87", "designated on the Official Zoning Maps with River Natural, River Recreational, River"),
    (f"{PDX}/33.440.txt#L358-L359", "A. New development;"),
    (f"{PDX}/33.440.txt#L544-L545", "The Willamette Greenway design guidelines must be met for all"),
])
def test_the_code_says_it(ref, said) -> None:
    assert said in _quote(ref)


def test_the_watercourse_flag_holds_50_ft_of_the_federal_line_in_portland(specs) -> None:
    spec = specs["pdx_watercourse_nhd"]
    assert "source" not in spec  # its own layer, overlay_pdx_watercourse_nhd
    assert spec["action"] == "flag" and spec["buffer_ft"] == 50
    assert spec["jurisdictions"] == ["portland"] and set(spec["coverage"]) == {"portland"}
    assert "pdx_watercourse_nhd_core" not in specs  # never carved
    assert "24.50/24.50.050.txt#L48-L55" in spec["citation"]
    called = {r["id"]: r for r in yaml.safe_load(RULINGS.read_text(encoding="utf-8")) if isinstance(r, dict)}
    assert "COORDINATOR CALL" in called[CALL]["ruling"]


def test_the_watercourse_layer_takes_ditches_and_leaves_pipes() -> None:
    held = load_pipeline().datasets["overlay_pdx_watercourse_nhd"]
    assert held.where == "ftype IN (460, 558, 334, 336)"
    assert list(held.serves) == [PDX]
    s0 = _s0("overlay_pdx_watercourse_nhd")
    assert s0["where"] == held.where and s0["gtype"] == "polyline"
    assert tuple(s0["bbox"]) == tuple(held.bbox_4326)


def test_the_greenway_layer_matches_whole_letters_only() -> None:
    held = load_pipeline().datasets["overlay_pdx_greenway"]
    assert held.url.endswith("/Public/Zoning/MapServer/0")
    assert _s0("overlay_pdx_greenway")["where"] == held.where
    # g and r are matched as whole tokens, so 33.475's g* and r* stay out.
    for token in ("'g,%'", "'%,g'", "'%,g,%'", "'r,%'", "'%,r'", "'%,r,%'", "('g', 'r')"):
        assert token in held.where
    assert "'%g%'" not in held.where and "'%r%'" not in held.where
    for letter in "nqi":
        assert f"'%{letter}%'" in held.where


def test_the_greenway_is_a_flag_on_portland_only(specs) -> None:
    spec = specs["pdx_greenway"]
    assert spec["action"] == "flag" and spec["jurisdictions"] == ["portland"]
    assert "33.440.txt#L82-L87,L358-L359,L544-L545" in spec["citation"]


@pytest.mark.parametrize("key", ["pdx_watercourse_nhd", "pdx_greenway"])
def test_a_lot_touching_either_is_a_closer_look(key) -> None:
    assert BY_KEY[key].red_ruling == ""
    assert f"ovl_{key}" in S5O_COLUMNS
    got = row(jurisdiction="portland", **{f"ovl_{key}": True})
    assert permits_on(got) == (key,) and red_on(got) == ()
    assert key in lot_from_row(got).facts.resource_permits
    screened = run(lot=replace(LOT, resource_permits=(key,)))
    assert screened.triage is Triage.yellow
    assert CLOSER_LOOK_RESOURCE in screened.reasons


# --- 33.475 River General and River Recreational (g*, r*), cards-live-clack 2026-12-10
RIVER = "pdx_river_gr"


@pytest.mark.parametrize(("ref", "said"), [
    (f"{PDX}/33.475/33.475.210.txt#L10", "50 feet landward of the top of bank"),
    (f"{PDX}/33.475/33.475.210.txt#L31", "must be river-dependent or river-related"),
    (f"{PDX}/33.475/33.475.200.txt#L5", "limited to recreational uses that are river-dependent"),
    (f"{PDX}/33.475/33.475.030.txt#L14-L15", "apply to all sites in the River General and River"),
])
def test_the_river_code_says_it(ref, said) -> None:
    assert said in _quote(ref)


def test_the_river_layer_takes_the_starred_letters_only() -> None:
    held = load_pipeline().datasets["overlay_pdx_river_gr"]
    assert held.url.endswith("/Public/Zoning/MapServer/0")
    assert held.where == "OVRLY LIKE '%g*%' OR OVRLY LIKE '%r*%'"
    assert _s0("overlay_pdx_river_gr")["where"] == held.where


def test_the_river_overlay_is_a_flag_on_portland_only(specs) -> None:
    spec = specs[RIVER]
    assert spec["action"] == "flag" and spec["jurisdictions"] == ["portland"]
    assert "33.475.210.txt#L9-L10" in spec["citation"]


def test_a_lot_touching_g_or_r_star_is_a_closer_look() -> None:
    assert BY_KEY[RIVER].red_ruling == ""
    assert f"ovl_{RIVER}" in S5O_COLUMNS
    got = row(jurisdiction="portland", **{f"ovl_{RIVER}": True})
    assert permits_on(got) == (RIVER,) and red_on(got) == ()
    assert RIVER in lot_from_row(got).facts.resource_permits
