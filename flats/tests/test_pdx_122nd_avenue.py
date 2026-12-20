"""Portland East Corridor, 122nd Avenue subdistrict: the 20 ft maximum
street setback on an all-residential site (PCC 33.521.300.C; reread-gaps
2026-12-08, reread-detached item 2).

"When all the floor area on a site is in Residential uses, the maximum
setback from a street lot line is 20 feet" (33.521.txt#L477-L478), for sites
in the subdistrict (#L347-L348). Guarded: the quotes; the area copies the
city's outline and answers CM2, CM3 and RM3, the zones with land inside; and
in each the maximum reaches every street inside the subdistrict, the base
reading outside it.
"""

from __future__ import annotations

import json

import pytest

from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT, load_rules

pytestmark = pytest.mark.unit

PDX = "or/multnomah/portland"
FACT = "pdx_ec_122nd_avenue"
FILE = f"{PDX}/ec-122nd-avenue-subdistrict.geojson"
QUOTE = f"{PDX}/33.521.txt#L347-L348,L477-L478"


@pytest.fixture(scope="module")
def portland():
    return load_rules()[PDX]


def test_the_quote_says_what_the_variant_claims() -> None:
    text = " ".join(ProvenanceStore().quote(QUOTE).split())
    assert "apply to sites in the 122nd Avenue subdistrict" in text
    assert "maximum setback from a street lot line is 20 feet" in text


def test_the_area_copies_the_city_outline_for_the_zones_inside(portland) -> None:
    (area,) = [a for a in portland.drawn_areas.values() if a.condition == FACT]
    assert area.file == FILE
    assert set(area.zones) == {"CM2", "CM3", "RM3"}
    doc = json.loads((AREAS_ROOT / FILE).read_text(encoding="utf-8"))
    src = json.loads((AREAS_ROOT / f"{PDX}/plan-subdistricts.geojson").read_text(encoding="utf-8"))
    (orig,) = [
        f for f in src["features"]
        if f["properties"].get("PLDIST") == "EC" and f["properties"].get("SUBDIST") == "122ND AVENUE"
    ]
    (feature,) = doc["features"]
    assert feature["geometry"] == orig["geometry"]
    assert doc["source"]["quote"] == QUOTE


@pytest.mark.parametrize(
    ("zone", "base", "cap"), [("CM2", "corner_every", 10), ("CM3", "corner_every", 10), ("RM3", "transit_or_district_settled", 20)]
)
def test_the_maximum_reaches_every_street_inside_only(portland, zone, base, cap) -> None:
    values = portland.zones[zone].values
    streets = values["setback_front_max_streets"]
    assert streets.under(()).value == base
    inside = streets.under((FACT,))
    assert not inside.ambiguous
    assert inside.value == "every"
    # The cap held on every street is the zone's own, never above the 20.
    assert values["setback_front_max_ft"].under((FACT,)).value == cap <= 20
