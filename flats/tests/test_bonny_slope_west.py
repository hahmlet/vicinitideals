"""Bonny Slope West's public greenways (Cedar Hills - Cedar Mill Community
Plan, design elements 7 and 8), reread-gaps 2026-12-08.

Both owe a public greenway -- a 30 ft right-of-way with a 10 ft paved
surface, every 330 ft of street frontage -- on the properties north of NW
Old Laidlaw Road (7) and on those holding a segment of the community trail
the subarea's Design Elements map draws (8). Nothing measured either, so a
lot there could pass with a 30 ft strip owed across it. Map 15 was traced and
the 48 lots in reach joined the county's plan-rule hold.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import shape

from flats.provenance.store import ProvenanceStore
from flats.rules.loader import CONFIG_ROOT, load_rules

WASH = "or/washington/_unincorporated"
DOC = f"{WASH}/community-plan.cedar-hills-cedar-mill.txt"
HOLD = CONFIG_ROOT.parent / "areas" / WASH / "washington-plan-rule-unmeasured-lots.geojson"


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


@pytest.mark.parametrize(("ref", "said"), [
    (f"{DOC}#L2330-L2345", "Public greenway(s) are required on the properties adjacent to the north side of the NW Old Laidlaw Road ROW"),
    (f"{DOC}#L2330-L2345", "every 330 feet of street frontage"),
    (f"{DOC}#L2330-L2345", "Greenways shall include a minimum 30-foot ROW with a 10-foot paved surface"),
    (f"{DOC}#L2355-L2365", "containing segments of the community trail shown on the Bonny Slope West Subarea Design Elements Map"),
    (f"{DOC}#L2226-L2232", "The Bonny Slope West Subarea is bounded on the north by the UGB"),
])
def test_the_plan_says_it(ref, said) -> None:
    assert said in _quote(ref)


@pytest.fixture(scope="module")
def held() -> list[dict]:
    data = json.loads(HOLD.read_text(encoding="utf-8"))
    return [f for f in data["features"] if "Bonny Slope West" in f["properties"]["why"]]


def test_the_lots_in_reach_are_held_whole_with_their_element(held) -> None:
    assert len(held) == 48
    sevens = [f for f in held if "design element 7" in f["properties"]["why"]]
    eights = [f for f in held if "design element 8" in f["properties"]["why"]]
    assert len(sevens) == 6 and len(eights) == 42
    for f in held:
        p = f["properties"]
        assert p["answer"] == "inside" and p["drawn_share_of_lot"] == 1 and p["zone"] == "R-6"
        assert p["quote"].startswith(f"{DOC}#L23")
        assert shape(f["geometry"]).is_valid


def test_the_hold_reaches_r6() -> None:
    area = load_rules()[WASH].drawn_areas["washington_plan_rule_unmeasured"]
    assert "R-6" in area.zones
    assert "Bonny Slope West design elements 7 and 8" in (area.cite or "") + area.note
