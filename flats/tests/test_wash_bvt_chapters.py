"""FOLLOWUPS 222: the Washington County and Beaverton resource chapters, held and read.

Washington County CDC 379, 380, 410, 421 and 422 and Beaverton BDC 60.10,
60.37 and 60.67, with EDM Standard Drawing 211, were stored 2026-11-28 and
read end to end. Almost all of it reaches the pod through a layer the screen
already flags or carves, or through a map nobody publishes; the layer files
say which. What is pinned here is what a later edit could quietly undo:

- **Drawing 211's 12 ft approach minimum** is Beaverton's, cited to the
  drawing's own figure, and every Beaverton zone resolves it.
- **The stored chapters still say what the notes rest on**: the pod is not a
  listed use in a county flood area or in Riparian Wildlife Habitat; the
  transit overlay is for retail, office and institutional buildings; District
  B's standards are conditions the Review Authority "may" impose; the Resource
  Overlay exempts work more than 25 ft away; Chapter 50 names no wetland
  procedure, so 60.67's reference ends there.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.tests.test_frontage_caps import quoted

BEAVERTON = "or/washington/beaverton"
DOCS = Path(__file__).resolve().parents[1] / "provenance" / "docs" / "or" / "washington"


def lines(path: str, first: int, last: int) -> str:
    text = (DOCS / path).read_text(encoding="utf-8").splitlines()
    return " ".join(text[first - 1 : last])


@pytest.fixture(scope="module")
def beaverton_rules():
    rules = load_rules()
    return rules, RuleSet(rules)


def test_beaverton_approach_minimum_is_drawing_211s_12_feet(beaverton_rules) -> None:
    rules, ruleset = beaverton_rules
    held = rules[BEAVERTON].defaults["driveway_approach_min_width_ft"]
    assert held.value == 12
    assert "Standard Drawing 211" in held.prov.cite
    assert held.prov.quote == "or/washington/beaverton/edm.sd.211.residential-driveway.txt#L60"
    assert "30' MAX / 12' MIN" in quoted(held.prov.quote)
    for zone in ("RMA", "RMB", "RMC", "CM-RM"):
        got = ruleset.resolve(BEAVERTON, zone).values
        assert got["driveway_approach_min_width_ft"].value == 12, zone
        # The drawing's minimum sits under every maximum the zone holds.
        if "driveway_approach_max_width_ft" in got:
            assert got["driveway_approach_max_width_ft"].value >= 12, zone


def test_drawing_211_is_the_residential_sheet() -> None:
    sheet = lines("beaverton/edm.sd.211.residential-driveway.txt", 1, 88)
    assert "STANDARD RESIDENTIAL" in sheet
    assert sheet.rstrip().endswith("DRIVEWAY 211")


def test_washington_flood_area_lists_no_quadplex() -> None:
    doc = "_unincorporated/cdc.421.floodplain-drainage-hazard.txt"
    assert "Flood area. A floodplain or drainage hazard area." in lines(doc, 93, 93)
    type_ii = lines(doc, 318, 412)
    assert "One detached dwelling" in type_ii
    assert "One Middle Housing Duplex" in type_ii
    assert "Quadplex" not in type_ii and "Townhouse" not in type_ii
    assert "on file at the offices" in lines(doc, 36, 46)


def test_washington_riparian_habitat_admits_a_duplex_and_not_the_pod() -> None:
    doc = "_unincorporated/cdc.422.significant-natural-resources.txt"
    listed = lines(doc, 384, 409)
    assert "No new or expanded alteration" in listed
    assert "Detached dwelling or middle housing duplex on a legal lot" in listed
    assert "outer boundary of the CWS Vegetated Corridor shall" in lines(doc, 309, 317)
    assert "A 20-foot setback from the identified significant features" in lines(doc, 1011, 1017)


def test_washington_transit_overlay_and_quarry_district_b() -> None:
    assert "all retail" in lines("_unincorporated/cdc.380.convenient-access-transit.txt", 26, 27)
    district_b = lines("_unincorporated/cdc.379.mineral-aggregate-overlay.txt", 367, 392)
    assert "may be imposed by the Review Authority" in district_b
    assert "waiver of remonstrance" in district_b


def test_washington_landslide_study_area_asks_a_report_not_a_ban() -> None:
    doc = lines("_unincorporated/cdc.410.grading-drainage.txt", 308, 362)
    assert "Landslide Study Area Maps" in doc
    assert "within 250 feet of a lot or parcel" in doc
    assert "prohibit" not in doc.lower()


def test_beaverton_resource_overlay_exempts_work_25_feet_away() -> None:
    doc = "beaverton/bdc.60.37.resource-overlay.txt"
    assert "Cooper Mountain Community Plan area" in lines(doc, 30, 31)
    assert "more than 25 feet from the" in lines(doc, 260, 261)
    middle = lines(doc, 390, 407)
    assert "6,000 square feet of contiguous land outside" in middle
    assert "No more than 4,000 square feet" in middle


def test_beaverton_floodway_fringe_is_a_conditional_use() -> None:
    fringe = lines("beaverton/bdc.60.10.floodplain.txt", 114, 121)
    assert "allowed only as Conditional Uses" in fringe


def test_beaverton_60_67_sends_the_site_to_chapter_50() -> None:
    doc = lines("beaverton/bdc.60.67.significant-natural-resources.txt", 5, 23)
    assert doc.count("CHAPTER 50") == 2
    assert "Division of State Lands" in doc
