"""The codes adopted for 2027 on the west side, read under FOLLOWUPS 612.

Washington County Ord. 919 and 920, Portland Ord. 192241 and 192252 and
Hillsboro Ord. 6524 were read in full and none is stricter for a four-home
row, so no rule changed. What that rests on is pinned here: the texts are
stored, and they say what the reading (``flats/config/dlcd_read.yaml``) says
they do. A re-fetch that changes one of them fails here rather than leaving
the "nothing stricter" standing over words nobody has read.
"""

from __future__ import annotations

import pytest

from flats.provenance.store import ProvenanceStore

pytestmark = pytest.mark.unit

COUNTY_920 = "or/washington/_unincorporated/amended/ord920.txt"
COUNTY_919 = "or/washington/_unincorporated/amended/ord919.txt"
PORTLAND_192241 = "or/multnomah/portland/amended/ord192241.txt"
CENTRAL_CITY = "or/multnomah/portland/amended/ord192252.txt"
HILLSBORO = "or/washington/hillsboro/amended/ord6524.txt"


def _lines(path: str) -> list[str]:
    text = ProvenanceStore().load(path).text
    return [" ".join(line.split()) for line in text.splitlines()]


def _at(path: str, line: int) -> str:
    return _lines(path)[line - 1]


@pytest.mark.parametrize("line", [1424, 1634, 1859, 2069, 2275, 2462])
def test_washington_county_still_takes_four_units_on_a_lot(line):
    assert _at(COUNTY_920, line) == "(3) Quadplex - maximum four units per lot."


def test_washington_county_ordinances_take_effect_thirty_days_after_adoption():
    assert any("effect thirty (30) days after adoption" in line for line in _lines(COUNTY_920))


def test_portlands_constrained_sites_overlay_still_bars_the_fourplex():
    lines = _lines(PORTLAND_192241)
    start = 3162 - 1
    assert lines[start].startswith("33.418.040 Housing Type Limitations")
    listed = " ".join(lines[start : start + 25])
    assert "33.110.265.E which allows triplexes and fourplexes" in listed


def test_central_city_amendments_start_in_march():
    assert _lines(CENTRAL_CITY)[3:7] == [
        "Ordinance # 192252",
        "",
        "Adopted November 12, 2026",
        "Effective March 1, 2027",
    ]


def test_hillsboros_goal_5_change_is_tribal_notice_with_no_new_criteria():
    lines = _lines(HILLSBORO)
    assert lines[408] == "12.70.115 Tribal Notice."
    body = " ".join(lines[408:460])
    assert "Tribal comments do not create new approval criteria" in body


def test_washington_county_919_is_the_rural_resource_ordinance():
    assert "Rural Areas Designated as Significant" in " ".join(" ".join(_lines(COUNTY_919)[:30]).split())
