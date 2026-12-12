"""Clackamas ZDO 1005.02(D)(5)(e): a walkway bordering parking spaces is at
least 7 ft wide (reread-gaps, 2026-12-08).

The card on 1005.02 dismissed the walkway standards as dimensioning "a path
rather than a lot". But the walk from the entrances to the parking runs in
the standoff between the wall and the stall heads, so it decides how deep the
court band is: 7 ft as printed, not the design's 5 ft. Table 1001-1 applies
Section 1005 everywhere but R-5 to R-30 and the VR districts.
"""

from __future__ import annotations

import pytest

from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet

CLACK = "or/clackamas/_unincorporated"
DOCS = "or/clackamas/_unincorporated"
TAKES_1005 = ("PMD", "MR1", "MR2", "VA", "HDR", "SHD", "RCHDR", "SCMU", "RTL", "CC", "C3", "OC", "RCC", "RCO")
NOT_1005 = ("R5", "R7", "R8.5", "R10", "R15", "R20", "R30", "VR45", "VR57")


@pytest.fixture(scope="module")
def layers():
    return load_rules()


@pytest.fixture(scope="module")
def rules(layers):
    return RuleSet(layers)


def _quote(ref: str) -> str:
    return " ".join(ProvenanceStore().quote(ref).split())


@pytest.mark.parametrize(("ref", "said"), [
    (f"{DOCS}/1005/1005.02.txt#L11", "A continuous, interconnected on-site walkway system"),
    (f"{DOCS}/1005/1005.02.txt#L19", "Walkways shall connect each building to outdoor activity areas including parking lots"),
    (f"{DOCS}/1005/1005.02.txt#L36", "Walkways bordering parking spaces shall be at least seven feet wide"),
    (f"{DOCS}/zdo.1001.txt#L109", "Middle housing in all other zoning districts"),
    (f"{DOCS}/zdo.1001.txt#L99", "Middle housing in the R-5, R-7, R-8.5, R-10, R-15, R-20, R-30, VR-4/5, and VR-5/7 Districts"),
])
def test_the_code_says_it(ref, said) -> None:
    assert said in _quote(ref)


@pytest.mark.parametrize("zone", TAKES_1005)
def test_the_walk_beside_the_stalls_is_held_at_seven_feet(rules, layers, zone) -> None:
    assert rules.resolve(CLACK, zone).get("quadplex_allowed") is True
    assert rules.resolve(CLACK, zone).get("parking_building_buffer_ft") == 7
    held = layers[CLACK].zones[zone].values["parking_building_buffer_ft"]
    assert held.prov.quote == f"{DOCS}/1005/1005.02.txt#L11,L19,L36"


@pytest.mark.parametrize("zone", NOT_1005)
def test_the_r_and_vr_districts_do_not_take_section_1005(rules, zone) -> None:
    assert rules.resolve(CLACK, zone).get("parking_building_buffer_ft") is None


def test_every_zone_that_opens_the_fourplex_is_answered(rules, layers) -> None:
    open_ = {z for z in layers[CLACK].zones if rules.resolve(CLACK, z).get("quadplex_allowed") is True}
    assert open_ == set(TAKES_1005) | set(NOT_1005)
