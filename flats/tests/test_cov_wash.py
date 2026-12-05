"""Coverage wave 1, Washington County places (lane cov-wash, 2026-12-05).

Each test pins one rule the completeness checks (FOLLOWUPS 222 / 232) found
unheld and this lane encoded: Beaverton's Cooper Mountain holds (the Nature
Park yard, the Parks Overlay tract, the Neighborhood Route access bar),
Hillsboro's 12.50.210 usable open space, King City's Regulating Plan and its
16.140 flood chapter. Each is held cautiously: unknown or possibly true is
never GREEN; nothing here turns a lot RED but the King City flood carve,
which follows Steph's "Red, like Clackamas" by analogy (coordinator call).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from flats.geom.driveway_spacing import load_rules as load_spacing
from flats.geom.park import observed_parks
from flats.provenance.store import ProvenanceStore
from flats.rules.conditions import CONDITIONS
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.rules.resource_overlays import BY_KEY, CLEARED
from flats.score import flags as flag_plan
from flats.score.flags import fact_code

BVT = "or/washington/beaverton"
HBO = "or/washington/hillsboro"
KC = "or/washington/king-city"
CM = ("CM-RM", "CM-MR", "CM-HDR", "CM-CS")
OVERLAY = "cooper_mountain_parks_overlay"
PLAN = "king_city_regulating_plan_reserved"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_rules()


@pytest.fixture(scope="module")
def rules(corpus) -> RuleSet:
    return RuleSet(corpus)


def _store_text(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


# --- Beaverton: the 25 ft beside Cooper Mountain Nature Park ---------------------


def test_the_cm_yards_wait_on_the_park_fact(corpus, rules) -> None:
    """Table 20.22.15 G.6 prints 25 ft in every CM column, and note 25 limits
    it to lines shared with Cooper Mountain Nature Park. Nothing draws that
    park, so each yard is qualified by `abuts_park` rather than charged."""
    for zone in CM:
        vals = corpus[BVT].zones[zone].values
        for y in ("setback_side_ft", "setback_rear_ft"):
            assert vals[y].qualified_by == "abuts_park", (zone, y)
        res = rules.resolve(BVT, zone)
        assert "abuts_park" in res.unencoded
        # The yard itself is unchanged: the 25 ft is never charged.
        assert res.get("setback_side_ft") in (0, 5)
    # Only the Cooper Mountain zones wait on it.
    assert "abuts_park" not in rules.resolve(BVT, "RMA").unencoded
    text = _store_text(f"{BVT}/20.22/20.22.15.txt#L58-L61,L195")
    assert "Cooper Mountain Nature" in text and "25 25 25 25" in text
    assert "only applies for property lines shared with Cooper Mountain Nature Park" in text


def test_beaverton_reads_any_park_or_natural_area_as_maybe_the_nature_park(corpus) -> None:
    rule = corpus[BVT].parks["abuts_park"]
    assert set(rule.true_for) == {"Park", "Natural Area"}
    assert set(rule.false_for) == {"Home Owners Association", "School Land", "Cemetery", "Golf Course"}
    rules_ = {"abuts_park": rule}
    across = [None, {"k": ["Natural Area"], "none": 0}, {"k": [], "none": 1}]
    assert observed_parks(across, rules_) == {"abuts_park": True}
    clear = [None, {"k": ["Cemetery"], "none": 0}, {"k": [], "none": 1}]
    assert observed_parks(clear, rules_) == {"abuts_park": False}
    # A trail parcel (Other) may be the Nature Park's: unstated, so held.
    trail = [{"k": ["Other"], "none": 0}]
    assert observed_parks(trail, rules_) == {}


# --- Beaverton: the Parks Overlay tract ---------------------------------------------


def test_cm_open_space_waits_on_the_parks_overlay(corpus, rules) -> None:
    assert CONDITIONS[OVERLAY].kind == "site_fact" and CONDITIONS[OVERLAY].assume is None
    assert fact_code(OVERLAY) in flag_plan.registry().types
    for zone in ("CM-MR", "CM-HDR", "CM-CS"):
        assert corpus[BVT].zones[zone].values["open_space_min_pct"].qualified_by == OVERLAY
        res = rules.resolve(BVT, zone)
        assert res.get("open_space_min_pct") == 15
        assert OVERLAY in res.unencoded
    # CM-RM's open space is already held on its own tract fact.
    assert OVERLAY not in rules.resolve(BVT, "CM-RM").unencoded
    text = _store_text(f"{BVT}/20.22/20.22.45.txt#L28,L42")
    assert "first be placed inside the Parks Overlay" in text and "set aside in a tract" in text


# --- Beaverton: Neighborhood Route access in Cooper Mountain -------------------------


def test_cooper_mountain_bars_neighborhood_route_frontage() -> None:
    entry = load_spacing()[BVT]
    assert "neighborhood_route" not in entry.frontage
    for zone in CM:
        got = entry.for_zone(zone)
        assert got.frontage["neighborhood_route"].figure_ft == 350
        assert got.zone_bar is None
    # CM-RM keeps its S12 corner relief as well as the bar.
    assert entry.for_zone("CM-RM").intersections == entry.zone_relief.intersections
    assert "neighborhood_route" not in entry.for_zone("RMA").frontage
    assert entry.for_zone("RMA").intersections == entry.zone_relief.intersections
    assert "neighborhood_route" not in entry.for_zone("NS").frontage
    assert any(q == f"{BVT}/60.55/60.55.35.txt#L38-L39" and f == 350 for q, f, _ in entry.quotes())
    text = _store_text(f"{BVT}/60.55/60.55.35.txt#L34,L38")
    assert "Cooper Mountain Community Plan area" in text and "350 feet or less" in text


# --- Hillsboro: 12.50.210 usable open space -----------------------------------------


MIDDLE = ("R-10", "R-8.5", "R-7", "R-6", "R-4.5", "SCR-LD", "SCR-OTC", "SCR-DNC", "MR-1", "SCR-MD")


@pytest.mark.parametrize(
    ("acres", "owed"), [(0.2, 3), (3.0, 3), (3.05, 5), (15.0, 5), (20.0, 7.5), (60.0, 10)]
)
def test_hillsboro_middle_housing_zones_owe_the_single_detached_share(rules, acres, owed) -> None:
    for zone in MIDDLE:
        res = rules.resolve(HBO, zone, (), {"lot_sqft": acres * 43_560})
        assert res.get("open_space_min_pct") == owed, zone


def test_hillsboro_multi_dwelling_zones_ask_it_of_townhouses_only(rules) -> None:
    for zone in ("MR-2", "MR-3", "SCR-HD", "MU-N"):
        assert rules.resolve(HBO, zone, (), {"lot_sqft": 7_000}).get("open_space_min_pct") is None
        assert rules.resolve(HBO, zone, ("unit_lots",), {"lot_sqft": 7_000}).get("open_space_min_pct") == 5
        assert rules.resolve(HBO, zone, ("unit_lots",), {"lot_sqft": 200_000}).get("open_space_min_pct") == 7.5
    # MU-N keeps its own table's 100 sq ft a unit beside the share.
    assert rules.resolve(HBO, "MU-N", ()).values["open_space_min_sqft"].value is not None
    text = _store_text(f"{HBO}/12.50/12.50.210.txt#L22,L41-L42,L50-L51")
    assert "shall be subject to the usable open space standards that apply to single detached" in text
    assert "otherwise 3%" in text and "otherwise 5%" in text


# --- King City: the Regulating Plan and the flood chapter ----------------------------


def test_kttc_waits_on_the_regulating_plan(corpus, rules) -> None:
    assert CONDITIONS[PLAN].kind == "site_fact" and CONDITIONS[PLAN].assume is None
    assert fact_code(PLAN) in flag_plan.registry().types
    assert corpus[KC].zones["KTTC"].values["quadplex_allowed"].qualified_by == PLAN
    assert PLAN in rules.resolve(KC, "KTTC").unencoded
    text = _store_text(f"{KC}/16.114/16.114.100.txt#L22,L30")
    assert "Municipal Zone" in text and "public parks and open space" in text


def test_king_city_flood_area_is_carved_and_its_drainage_band_flagged() -> None:
    held = yaml.safe_load((ROOT / "Lot Analysis" / "quadfit" / "config" / "overlays.yaml").read_text(encoding="utf-8"))
    specs = {o["key"]: o for o in held["overlays"]}
    carve, band = specs["king_city_flood_area"], specs["king_city_drainage_hazard"]
    assert carve["action"] == "carve" and carve["source"] == "fema_sfha" and carve["buffer_ft"] == 0
    assert band["action"] == "flag" and band["source"] == "fema_sfha" and band["buffer_ft"] == 250
    assert carve["jurisdictions"] == band["jurisdictions"] == ["king_city"]
    assert "king_city_flood_area" not in BY_KEY and "king_city_flood_area" not in CLEARED
    assert "king_city_drainage_hazard" in BY_KEY
    doc = f"{KC}/kcc.16.140.floodplain-drainage.txt"
    only = _store_text(f"{doc}#L321-L326")
    assert "One detached dwelling" in only and "insufficient area outside of the flood area" in only
    assert "two hundred fifty feet of the map boundary" in _store_text(f"{doc}#L522-L524")
    register = yaml.safe_load((ROOT / "flats" / "config" / "rulings.yaml").read_text(encoding="utf-8"))
    [entry] = [e for e in register if e["id"] == "2026-12-05-king-city-flood-area-red"]
    assert "COORDINATOR CALL" in entry["ruling"]
