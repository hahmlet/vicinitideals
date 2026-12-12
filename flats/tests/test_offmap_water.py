"""Water areas five cities' codes say their own maps leave out (offmap-hunt,
2026-11-30).

Gladstone, Happy Valley, Milwaukie, West Linn and Troutdale each make the
TEXT, not the stream and wetland map, the boundary of the water quality area,
and each says the map is only a guide. The screen held only the cities' maps
(or Metro's Title 3 in their place), so a lot beside a stream or wetland the
map leaves out passed GREEN with nothing said. The federal stream map (NHD
HR) and both wetland inventories are laid beside them at the widest corridor
each table gives, 200 ft, because neither the feature's class nor the slope
beside it is measured. Fairview's map is "a general indicator" too, but its
table protects only named creeks and mapped wetlands, widest 80 ft from the
centreline. A closer look only: never carved, never RED.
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
CITIES = ["gladstone", "happy_valley", "milwaukie", "west_linn", "troutdale"]
KEYS = ("title3_offmap_nhd", "title3_offmap_nhd_area", "title3_offmap_nwi", "title3_offmap_lwi")
#: Every lot the pdxflood splice holds in the six cities
#: (-122.677..-122.373, 45.340..45.560), padded about 400 m.
BOX = (-122.685, 45.335, -122.365, 45.565)

GL = "or/clackamas/gladstone/17.27.wq.txt"
HV = "or/clackamas/happy-valley/16.34.natural-resources.txt"
MIL = "or/clackamas/milwaukie/19.400.overlays.txt"
WL = "or/clackamas/west-linn/32.water-resource-areas.txt"
TR = "or/multnomah/troutdale/4.zoning-district-overlays.txt"
FV = "or/multnomah/fairview/19.106.txt"


@pytest.fixture(scope="module")
def specs() -> dict[str, dict]:
    held = yaml.safe_load(OVERLAYS.read_text(encoding="utf-8"))
    return {o["key"]: o for o in held["overlays"]}


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


@pytest.mark.parametrize(("ref", "said"), [
    (f"{GL}#L116", "there may be water features not shown on the map that require protection"),
    (f"{GL}#L602", "A wetland not identified on Map 12"),
    (f"{HV}#L87", "within 200 feet of a Protected Water Feature"),
    (f"{HV}#L135", "The general location of Protected Water Features is indicated"),
    (f"{MIL}#L2142", "the NR Map is a general indicator of protected water features"),
    (f"{WL}#L71", "It also applies to all verified, unmapped WRAs"),
    (f"{WL}#L710", "It is not intended to delineate the exact WRA boundaries"),
    (f"{TR}#L388-L389", "Metro's Title 3 and Title 13 maps are used as reference only. Not all wetlands"),
    (f"{FV}#L1370", "is a general indicator of protected resources"),
])
def test_each_code_says_its_map_is_not_the_boundary(ref, said) -> None:
    assert said in _quote(ref)


@pytest.mark.parametrize(("ref", "widest"), [
    (f"{GL}#L100", "200 feet"),
    (f"{HV}#L139", "200 feet from a Protected Water Feature"),
    (f"{MIL}#L2148", "200′"),
    (f"{WL}#L367", "200 feet"),
    (f"{TR}#L1027", "200 feet"),
    (f"{FV}#L1383", "80 feet in each direction measured from the centerline of creek"),
])
def test_the_widest_corridor_is_the_one_held(ref, widest) -> None:
    assert widest in _quote(ref)


#: Milwaukie and Troutdale read the stream lines less the small intermittent
#: ones (title3_offmap_nhd_drained, lakes-drainage 2026-12-07).
DRAINED = ["milwaukie", "troutdale"]


@pytest.mark.parametrize("key", KEYS)
def test_each_fallback_is_a_200_ft_flag_in_the_five_cities(specs, key) -> None:
    spec = specs[key]
    assert spec["action"] == "flag" and spec["buffer_ft"] == 200
    cities = [c for c in CITIES if c not in DRAINED] if key == "title3_offmap_nhd" else CITIES
    assert spec["jurisdictions"] == cities
    assert set(spec["coverage"]) == set(cities)
    assert f"{key}_core" not in specs  # never carved
    # Read against the held text 2026-12-05 (reason_cites.yaml areas).
    assert spec["confidence"] == "verified"
    for doc in (GL, HV, MIL, WL, TR):
        assert f"flats/provenance/docs/{doc}#" in spec["citation"]
    if key == "title3_offmap_nhd":
        drained = specs["title3_offmap_nhd_drained"]
        assert drained["source"] == key and drained["jurisdictions"] == DRAINED
        assert sorted(cities + DRAINED) == sorted(CITIES)  # every city keeps a stream flag
    assert specs["title3_offmap_nwi"]["source"] == "dsl_nwi_wetlands"
    assert specs["title3_offmap_lwi"]["source"] == "dsl_lwi_wetlands"


def test_fairview_is_streams_only_at_80_ft(specs) -> None:
    spec = specs["fairview_nrl_nhd"]
    assert spec["action"] == "flag" and spec["buffer_ft"] == 80
    assert spec["source"] == "title3_offmap_nhd" and spec["jurisdictions"] == ["fairview"]
    assert f"flats/provenance/docs/{FV}#L1370" in spec["citation"]
    assert all("fairview" not in specs[k]["jurisdictions"] for k in KEYS)


@pytest.mark.parametrize(("key", "layer", "geometry"), [
    ("title3_offmap_nhd", "/nhd/MapServer/6", "polyline"),
    ("title3_offmap_nhd_area", "/nhd/MapServer/9", "polygon"),
])
def test_each_layer_is_the_federal_map_over_the_six_cities(key, layer, geometry) -> None:
    import sys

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


@pytest.mark.parametrize("key", (*KEYS, "fairview_nrl_nhd", "title3_offmap_nhd_drained"))
def test_a_lot_near_an_unmapped_water_feature_is_a_closer_look(key) -> None:
    area = BY_KEY[key]
    assert area.column in S5O_COLUMNS and not area.red_ruling
    inside = lot_from_row(row(jurisdiction="milwaukie", **{area.column: True})).facts
    assert inside.resource_permits == (key,)
    got = run(lot=replace(LOT, resource_permits=(key,)))
    assert got.triage is Triage.yellow and CLOSER_LOOK_RESOURCE in got.reasons
