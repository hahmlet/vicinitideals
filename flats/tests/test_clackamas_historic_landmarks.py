"""Clackamas County's Historic Landmarks and Districts (ZDO 707), FOLLOWUPS 222.

707.02 puts Historic Landmarks and Historic Districts on the County zoning map,
and 707.06(C)(4) sends any new structure on a Landmark site or inside a
District to a Type II review on whether its design "is compatible with the
design of the landmark building(s) ... considering scale, style, height, and
architectural detail, materials, and colors" -- one-off judgement in a
historic area, the statute's own exception to ORS 197A.400, so RED
(rulings 2026-10-14-review-tiers, 2026-10-15-clear-objective-green-flag), as
Oregon City's historic overlay is. The screen reads Metro's regional zoning,
which drops the overlay, so the layer holds the County zoning layer's HL and
HD polygons as a drawn area.

What is guarded: the area is declared on exactly the pod districts its
polygons carry; the file is the County layer's HL/HD set and nothing else;
each of those districts refuses the pod inside and allows it outside; a lot
inside a Landmark polygon is inside, one far off is outside, one the outline
cuts through is unanswered; a district the area does not list is not asked.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import shapely

from flats.encode.load import load_trusted
from flats.geom.drawn import load_area
from flats.ingest.quadfit import observed_facts
from flats.rules.conditions import CONDITIONS, DRAWN_CONDITIONS
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.tests.test_quadfit_bridge import row

pytestmark = pytest.mark.unit

COUNTY = "or/clackamas/_unincorporated"
CONDITION = "clackamas_historic_landmark"
FILE = "or/clackamas/_unincorporated/zdo-707-historic-landmarks.geojson"
AREAS_ROOT = Path(__file__).resolve().parents[1] / "config" / "areas"
#: Every district of this layer that permits the pod (Table 315-1, 510-1 and
#: the rest), so the test can say which of them the outlines reach.
POD_DISTRICTS = {
    "R5", "R7", "R8.5", "R10", "R15", "R20", "R30", "VR57", "VR45", "PMD", "MR1", "MR2",
    "VA", "HDR", "SHD", "RCHDR", "SCMU", "RTL", "CC", "C3", "OC", "RCC", "RCO",
}
LISTED = ("R7", "R8.5", "R10", "R30", "MR1", "HDR", "C3")


@pytest.fixture(scope="module")
def corpus():
    return load_rules()


@pytest.fixture(scope="module")
def layers():
    return load_trusted(strict=False).rules.layers


@pytest.fixture(scope="module")
def raw() -> dict:
    return json.loads((AREAS_ROOT / FILE).read_text(encoding="utf-8"))


def test_the_condition_is_a_registered_drawn_condition() -> None:
    assert CONDITION in DRAWN_CONDITIONS
    assert CONDITION in CONDITIONS
    assert CONDITIONS[CONDITION].assume is None


def test_the_county_declares_the_area_on_the_districts_it_reaches(corpus) -> None:
    declared = {a.condition: a for a in corpus[COUNTY].drawn_areas.values()}
    area = declared[CONDITION]
    assert area.file == FILE
    assert area.zones == LISTED
    assert "zdo.707.txt#" in area.quote


def test_the_file_is_the_county_layers_hl_and_hd_set(raw) -> None:
    assert raw["crs"]["properties"]["name"].endswith("EPSG::2913")
    feats = raw["features"]
    assert len(feats) == raw["source"]["count"] == 248
    overlays = {f["properties"]["ZOVER"] for f in feats}
    assert overlays == {"HL", "HL/HD", "LUZ/HL/HD"}
    assert all("HC" not in o for o in overlays)


def test_the_listed_districts_are_every_pod_district_the_outlines_carry(raw) -> None:
    carried = {f["properties"]["ZONE"] for f in raw["features"]}
    assert carried & POD_DISTRICTS == set(LISTED)


@pytest.mark.parametrize("zone", LISTED)
def test_a_landmark_site_refuses_the_pod_and_the_district_does_not(corpus, zone) -> None:
    rs = RuleSet(corpus)
    assert rs.resolve(COUNTY, zone).get("quadplex_allowed") is True
    assert rs.resolve(COUNTY, zone, [CONDITION]).get("quadplex_allowed") is False


def _county(lot, layers, zone: str = "R10") -> dict:
    return observed_facts(
        row(jurisdiction="clackamas_unincorporated", zone=zone, lot_wkb=shapely.to_wkb(lot)),
        layers,
    )


def _an_r10_landmark(raw):
    feat = next(f for f in raw["features"] if f["properties"]["ZONE"] == "R10")
    return shapely.geometry.shape(feat["geometry"])


def test_a_lot_inside_a_landmark_is_inside_and_one_far_off_is_not(layers, raw) -> None:
    site = _an_r10_landmark(raw)
    inside = site.representative_point().buffer(3)
    assert _county(inside, layers)[CONDITION] is True
    minx, miny, _, _ = load_area(FILE).bounds
    far = shapely.box(minx - 3000, miny - 3000, minx - 2900, miny - 2900)
    assert _county(far, layers)[CONDITION] is False


def test_a_lot_the_outline_cuts_through_is_left_unanswered(layers, raw) -> None:
    site = _an_r10_landmark(raw)
    p = site.exterior.coords[0] if site.geom_type == "Polygon" else site.geoms[0].exterior.coords[0]
    # A square centred on a corner of the landmark: some of it in, most of it out.
    half = shapely.box(p[0] - 20, p[1] - 20, p[0] + 20, p[1] + 20)
    assert _county(half, layers).get(CONDITION) is None


def test_a_district_the_area_does_not_list_is_not_asked(layers, raw) -> None:
    inside = _an_r10_landmark(raw).representative_point().buffer(3)
    assert CONDITION not in _county(inside, layers, zone="R5")
