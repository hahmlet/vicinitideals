"""Coverage wave 1, the maps cov-wash waited on (lane wash-gaps-2, 2026-12-05).

Beaverton's Cooper Mountain holds now read the city's and Metro's own layers
(the Parks Overlay, the Nature Park, the Resource Overlay), so only the lots
each rule reaches are held; King City's Regulating Plan reserves are traced;
Durham's three unstored chapters are held and ruled out. Each hold is
cautious: inside or near is never GREEN, and only a lot clear of the drawn
reach is released.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from shapely.geometry import box, shape
from shapely.ops import unary_union

from flats.geom.drawn import AREAS_ROOT, observed_within
from flats.provenance.store import ProvenanceStore
from flats.rules.conditions import CONDITIONS, DRAWN_CONDITIONS
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score import flags as flag_plan
from flats.score.flags import fact_code

BVT = "or/washington/beaverton"
DUR = "or/washington/durham"
CM = ("CM-RM", "CM-MR", "CM-HDR", "CM-CS")
PARKS_OVERLAY = "cooper_mountain_parks_overlay"
NATURE_PARK = "abuts_cooper_mountain_nature_park"
RESOURCE = "cooper_mountain_resource_overlay"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def corpus() -> dict:
    return load_rules()


@pytest.fixture(scope="module")
def rules(corpus) -> RuleSet:
    return RuleSet(corpus)


def _store_text(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


def _area(file: str):
    data = json.loads((AREAS_ROOT / file).read_text(encoding="utf-8"))
    return data, unary_union([shape(f["geometry"]) for f in data["features"]])


# --- Beaverton: the three Cooper Mountain layers -------------------------------------


@pytest.mark.parametrize("fact", [PARKS_OVERLAY, NATURE_PARK, RESOURCE])
def test_each_cooper_mountain_fact_is_drawn_and_flagged(fact: str) -> None:
    assert fact in DRAWN_CONDITIONS
    assert CONDITIONS[fact].kind == "site_fact" and CONDITIONS[fact].assume is None
    assert fact_code(fact) in flag_plan.registry().types


def test_the_cooper_mountain_areas_are_the_layers_not_tracings(corpus) -> None:
    areas = {a.condition: a for a in corpus[BVT].drawn_areas.values()}
    expect = {
        PARKS_OVERLAY: ("cooper-mountain-parks-overlay.geojson", ("CM-MR", "CM-HDR", "CM-CS"), 1.0),
        NATURE_PARK: ("cooper-mountain-nature-park.geojson", CM, 1.0),
        RESOURCE: ("cooper-mountain-resource-overlay.geojson", CM, 25.0),
    }
    for fact, (name, zones, ft) in expect.items():
        a = areas[fact]
        assert a.file == f"{BVT}/{name}" and a.zones == zones and a.within_ft == ft
        data, _ = _area(a.file)
        # The city's and Metro's own polygons, not a hand tracing.
        assert data["source"]["drawn"] is False
        assert all(f["properties"]["REACH"] == "area" for f in data["features"])


def test_the_parks_overlay_is_the_citys_31_acres() -> None:
    data, geom = _area(f"{BVT}/cooper-mountain-parks-overlay.geojson")
    assert len(data["features"]) == 9
    assert 31.5 < geom.area / 43560 < 31.8


def test_a_lot_including_the_parks_overlay_is_held_and_one_clear_is_not() -> None:
    file = f"{BVT}/cooper-mountain-parks-overlay.geojson"
    _, geom = _area(file)
    c = geom.representative_point()
    assert observed_within(box(c.x - 5, c.y - 5, c.x + 5, c.y + 5), file, 1) is True
    # A lot that only touches the overlay's edge is held too.
    minx, miny, maxx, maxy = geom.bounds
    far = box(maxx + 2000, maxy + 2000, maxx + 2100, maxy + 2100)
    assert observed_within(far, file, 1) is False


def test_the_nature_park_reach_is_a_shared_line_not_a_street_away() -> None:
    file = f"{BVT}/cooper-mountain-nature-park.geojson"
    data, geom = _area(file)
    assert 230 < geom.area / 43560 < 235
    assert data["features"][0]["properties"]["EDGE_FT"] == 20
    edge = geom.exterior if geom.geom_type == "Polygon" else max(geom.geoms, key=lambda g: g.area).exterior
    p = edge.interpolate(0.37, normalized=True)
    outward = geom.buffer(15).exterior.interpolate(edge.project(p, normalized=True), normalized=True)
    # A lot whose line lies on the park's edge (or 15 ft off it) is held ...
    assert observed_within(box(p.x - 3, p.y - 3, p.x + 3, p.y + 3), file, 1) is True
    assert observed_within(outward.buffer(0.5), file, 1) is True
    # ... one across a street (60 ft out) is released.
    across = geom.buffer(60).exterior.interpolate(edge.project(p, normalized=True), normalized=True)
    assert observed_within(across.buffer(0.5), file, 1) is False


def test_the_resource_overlay_reach_is_25_ft() -> None:
    file = f"{BVT}/cooper-mountain-resource-overlay.geojson"
    _, geom = _area(file)
    assert 570 < geom.area / 43560 < 600
    big = max(geom.geoms, key=lambda g: g.area) if geom.geom_type == "MultiPolygon" else geom
    p = big.exterior.interpolate(0.5, normalized=True)
    near = geom.buffer(20).boundary
    far = geom.buffer(40).boundary
    assert observed_within(near.interpolate(near.project(p)).buffer(0.5), file, 25) is True
    assert observed_within(far.interpolate(far.project(p)).buffer(0.5), file, 25) is False


def test_cm_holds_ride_on_the_drawn_facts(corpus, rules) -> None:
    for zone in CM:
        vals = corpus[BVT].zones[zone].values
        assert vals["setback_side_ft"].qualified_by == NATURE_PARK
        assert vals["setback_rear_ft"].qualified_by == NATURE_PARK
        assert vals["quadplex_allowed"].qualified_by == RESOURCE
        assert RESOURCE in rules.resolve(BVT, zone).unencoded
    for zone in ("CM-MR", "CM-HDR", "CM-CS"):
        assert corpus[BVT].zones[zone].values["open_space_min_pct"].qualified_by == PARKS_OVERLAY
    # The ORCA parks block is gone: a lot beside another park carries no G.6.
    assert corpus[BVT].parks == {}
    text = _store_text(f"{BVT}/bdc.60.37.resource-overlay.txt#L30-L32,L246-L247,L260-L261")
    assert "contain the Resource Overlay" in text
    assert "more than 25 feet from the Resource Overlay" in text
    assert "native plantings" in _store_text(f"{BVT}/60.05/60.05.25.txt#L376")


# --- Durham: chapters 1, 6 and 11 held and ruled out ---------------------------------


@pytest.mark.parametrize(
    "ref, words",
    [
        ("ddc.1.purpose.txt#L20", "No person shall use or develop property or divide land except as allowed by this Code"),
        ("ddc.6.signs.txt#L12", "Signage is not a permitted principal use"),
        ("ddc.11.enforcement.txt#L83", "furnish security"),
        ("7/7.2.txt#L147", "no encroachments, including fill, new construction"),
    ],
)
def test_durham_rule_outs_cite_held_words(ref: str, words: str) -> None:
    assert words in _store_text(f"{DUR}/{ref}")


def test_durham_declares_the_three_chapters() -> None:
    raw = yaml.safe_load((ROOT / "flats/config/jurisdictions/or/washington/durham.yaml").read_text(encoding="utf-8"))
    ids = {d["id"] for d in raw["code"]}
    assert {"ddc.1.purpose", "ddc.6.signs", "ddc.11.enforcement"} <= ids


# --- King City: the Regulating Plan reserves, traced ---------------------------------

KC = "or/washington/king-city"
PLAN = "king_city_regulating_plan_reserved"
KC_FILE = f"{KC}/kingston-terrace-reserved.geojson"


def test_the_kttc_reserves_are_a_traced_drawn_area(corpus) -> None:
    assert PLAN in DRAWN_CONDITIONS
    assert fact_code(PLAN) in flag_plan.registry().types
    (area,) = [a for a in corpus[KC].drawn_areas.values() if a.condition == PLAN]
    assert area.file == KC_FILE and area.zones == ("KTTC",) and area.within_ft == 1.0
    data, geom = _area(KC_FILE)
    # A tracing off the code's figure, so `drawn` is true and the source says how.
    assert data["source"]["drawn"] is True and "16.114-9" in data["source"]["map"]
    kinds = sorted(f["properties"]["kind"] for f in data["features"])
    assert kinds == ["Town Center Municipal Zone"] * 2 + ["Town Center Park Zone"] * 3
    assert all(f["properties"]["REACH"] == "area" for f in data["features"])
    # 10.9 traced acres, grown 150 ft past three registrations: a band, not the plan district.
    assert 60 < geom.area / 43560 < 80


def test_a_kttc_lot_on_a_reserve_is_held_and_one_clear_is_released() -> None:
    data, geom = _area(KC_FILE)
    for f in data["features"]:
        c = shape(f["geometry"]).representative_point()
        assert observed_within(box(c.x - 10, c.y - 10, c.x + 10, c.y + 10), KC_FILE, 1) is True
    minx, miny, maxx, maxy = geom.bounds
    assert observed_within(box(maxx + 300, miny, maxx + 400, miny + 100), KC_FILE, 1) is False


def test_kttc_hold_is_still_a_hold_never_a_refusal(corpus, rules) -> None:
    v = corpus[KC].zones["KTTC"].values["quadplex_allowed"]
    assert v.qualified_by == PLAN and v.value is True
    assert not any(PLAN in (var.when or ()) for var in (v.variants or ()))
    assert PLAN in rules.resolve(KC, "KTTC").unencoded


@pytest.mark.parametrize(
    "ref, words",
    [
        (f"{KC}/kcc.16.212.neighborhood-circulation.txt#L9-L19", "Site plan review"),
        (f"{KC}/16.114/16.114.020.txt#L36", "Site Plan Review 16.152 Exempt"),
        (f"{KC}/16.114/16.114.150.txt#L6", "exempt from development plan review"),
        (f"{KC}/16.114/16.114.080.txt#L18", "within one hundred feet of such a wetland"),
        ("or/washington/hillsboro/12.50/12.50.110.txt#L10", "illustrates methods to measure lot depth"),
        ("or/washington/hillsboro/12.50/12.50.110.txt#L11", "Lots created after September 4, 2014"),
        ("or/clackamas/west-linn/02/02.030.txt#L1476", "as shown on the RLIS topography GIS layer"),
        ("or/clackamas/west-linn/05/05.025.txt#L7", "Type I and II lands"),
    ],
)
def test_rule_outs_cite_held_words(ref: str, words: str) -> None:
    assert words in _store_text(ref)


def test_west_linn_slope_rides_on_the_lidar_measure(corpus) -> None:
    v = corpus["or/clackamas/west-linn"].zones["R-10"].values["max_far"]
    assert v.measured_on == "net_developable_area" and "slope_25" in v.net_area.may_less
