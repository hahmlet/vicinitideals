"""The urban service district boundary for Multnomah County's LR5, LR7 and MR4
(FOLLOWUPS 257).

OAR 660-046-0020(8) counts unincorporated land inside a metropolitan service
district as part of a Large City only "within an urban service district
boundary"; there OAR 660-046-0220(2)(a)(B)(i) caps a quadplex's minimum lot
at 7,000 sq ft. Steph 2026-12-11: find the map first. The map is Gresham's
Urban Services Boundary (Comprehensive Plan Vol. 2, Appendix B, Map AB-1, rev.
04/2025), traced 2026-12-13 to the INSIDE edge of its red line, plus the two
MR4 tax lots Table 1 lists as added in 1983.

THE RELIEF ENDED WITH THE 2026 TEXT (state-cutover-r27). From 2027-01-01 the
7,000 tier is gone and county land counts only as "urban unincorporated lands"
(ORS 197A.015(12)), which this line does not answer: no standard reads it.

What is guarded: inside or outside, the county's per-unit figure stands; the
tracing carries its drawn
provenance; the Table 1 lots are inside; Interlachen, which the map draws east
of the line, is outside.
"""

from __future__ import annotations

import json

import pytest
import shapely
from shapely.geometry import Point, box

from flats.encode.load import load_trusted
from flats.geom.drawn import load_area, observed_drawn
from flats.ingest.quadfit import observed_facts
from flats.rules import loader
from flats.rules.conditions import CONDITIONS, DRAWN_CONDITIONS
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.provenance.store import ProvenanceStore
from flats.tests.test_quadfit_bridge import row

pytestmark = pytest.mark.unit

MULTCO = "or/multnomah/_unincorporated"
FACT = "inside_urban_service_district"
TRACING = "or/multnomah/gresham/urban-services-boundary.geojson"

#: A point inside one run-144 lot each (EPSG:2913).
LOTS = {
    "1N2E36AA  -90000": ((7690515.3, 686716.6), True),  # MR4, Table 1 (condominium, 162nd)
    "1N2E36AD  -01800": ((7690129.7, 684698.8), True),  # MR4, Table 1 (2.29 acres, 162nd)
    "1N3E20DA  -00600": ((7700999.2, 693817.3), False),  # LR7, Interlachen, nearest the line
    "1N3E21CA  -04200": ((7703703.8, 693207.2), False),  # LR7, 21116 NE Interlachen Ln
    "1N3E21DB  -01300": ((7705288.6, 693948.5), False),  # LR7, Interlachen east end
}


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


def test_the_fact_is_a_registered_drawn_site_fact() -> None:
    assert FACT in DRAWN_CONDITIONS
    fact = CONDITIONS[FACT]
    assert fact.kind == "site_fact" and fact.assume is None


def test_the_county_declares_the_area_for_its_three_zones() -> None:
    area = load_rules()[MULTCO].drawn_areas["urban_service_district"]
    assert (area.condition, area.file) == (FACT, TRACING)
    assert area.zones == ("LR5", "LR7", "MR4")
    assert area.quote == "or/multnomah/gresham/cp.vol2.appendices-a-i.txt#L50-L55,L60-L68"


@pytest.mark.parametrize(
    ("zone", "county"), [("LR5", 18000), ("LR7", 20000), ("MR4", 16000)]
)
def test_the_county_figure_stands_inside_and_outside(zone: str, county: int) -> None:
    rules = RuleSet(load_rules())
    for facts in ((FACT,), ()):
        assert rules.resolve(MULTCO, zone, facts).values["min_lot_sqft"].value == county
    assert not load_rules()[MULTCO].zones[zone].values["min_lot_sqft"].variants


def test_the_2027_text_no_longer_says_what_the_relief_rested_on() -> None:
    siting = " ".join(ProvenanceStore().text_path("or/660/660-046-0220.txt").read_text(encoding="utf-8").split())
    words = " ".join(ProvenanceStore().text_path("or/660/660-046-0020.txt").read_text(encoding="utf-8").split())
    assert "may be no greater than 7,000 square feet" not in siting
    assert "urban service district boundary" not in words
    assert _text("or/660/660-046-0020.txt#L76").startswith("Urban unincorporated lands as defined in")


@pytest.mark.parametrize("tlid", sorted(LOTS))
def test_the_tracing_answers_the_run_144_lots(tlid: str) -> None:
    (x, y), want = LOTS[tlid]
    assert observed_drawn(Point(x, y).buffer(5), load_area(TRACING)) is want


def test_the_tracing_carries_its_drawn_provenance() -> None:
    data = json.loads((loader.AREAS_ROOT / TRACING).read_text(encoding="utf-8"))
    src = data["source"]
    assert src["drawn"] is True and src["traced_by"] and src["traced_on"] == "2026-12-13"
    assert src["file"] == "or/multnomah/gresham/urban-services-boundary-ab-1.map-only.pdf"
    assert (loader.AREAS_ROOT / src["file"]).is_file()
    assert src["counts"]["inside"] == 2 and src["counts"]["outside"] == 161


def test_table_1_prints_the_two_mr4_lots_as_added_to_the_boundary() -> None:
    doc = "or/multnomah/gresham/cp.vol2.appendices-a-i.txt"
    assert "Year Added to" in _text(f"{doc}#L61")
    for line, lot in ((67, "1N2E36AA 90000"), (68, "1N2E36AD 1800")):
        got = _text(f"{doc}#L{line}")
        assert got.startswith(lot) and "1983" in got


def _multco(zone: str, lot) -> dict:
    return observed_facts(
        row(jurisdiction="multnomah_unincorporated", zone=zone, lot_wkb=shapely.to_wkb(lot)), layers_cache()
    )


_LAYERS: list = []


def layers_cache():
    if not _LAYERS:
        _LAYERS.append(load_trusted(strict=False).rules.layers)
    return _LAYERS[0]


def test_the_bridge_answers_inside_for_a_table_1_lot_and_outside_in_interlachen() -> None:
    (x, y), _ = LOTS["1N2E36AD  -01800"]
    assert _multco("MR4", Point(x, y).buffer(20))[FACT] is True
    (x, y), _ = LOTS["1N3E21CA  -04200"]
    assert _multco("LR7", Point(x, y).buffer(20))[FACT] is False


def test_a_lot_the_inside_edge_cuts_is_unanswered() -> None:
    area = load_area(TRACING)
    ring = max(area.geoms, key=lambda g: g.area).exterior
    edge = ring.interpolate(ring.length / 3)
    assert FACT not in _multco("LR7", edge.buffer(30))


def test_another_zone_is_not_asked() -> None:
    (x, y), _ = LOTS["1N2E36AD  -01800"]
    assert FACT not in _multco("LR10", Point(x, y).buffer(20))


def test_portland_is_outside() -> None:
    assert _multco("LR7", box(7_680_000, 685_000, 7_680_100, 685_100))[FACT] is False
