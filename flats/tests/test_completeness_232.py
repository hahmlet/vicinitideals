"""Three standards the 11-29 completeness reports found unencoded (FOLLOWUPS 232).

* Fairview Table 19.30.030.A row 16, "Maximum Impervious Area Coverage":
  65 percent in R-6, R-7.5, R-10 and the Townhouse Overlay, 70 in RM, and in
  VSF through 19.115.020(A)'s borrowing of the R-6 dimensional standards.
* Sherwood 16.94.020 B: a 9 x 20 ft stall, a 24 ft aisle at 90 degrees.
* Estacada 16.116.010 (C): no new access within 50 ft of an intersection,
  street-class spacing beyond it; and 16.08.010's private road, 20 ft at the
  least, for the drive the four townhouse lots share.

Each test pins that the figure is the printed one and that it binds.
"""

from __future__ import annotations

import pytest

from flats.designs.model import load_catalog
from flats.encode.readiness import quotes_the_number
from flats.geom import driveway_spacing as ds
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score.paper import court_depth, drive_width
from flats.score.slack import Verdict
from flats.score.screen import LotFacts, Triage
from flats.tests.test_open_space_leftover import COVERED_SQFT, NO_RELIEF, check, rules, run

pytestmark = pytest.mark.unit

FAIRVIEW = "or/multnomah/fairview"
SHERWOOD = "or/washington/sherwood"
ESTACADA = "or/clackamas/estacada"


@pytest.fixture(scope="module")
def rule_set() -> RuleSet:
    return RuleSet(load_rules())


def _text(quote: str) -> str:
    return " ".join(ProvenanceStore().quote(quote).split())


# --- Fairview: buildings and paving together ---------------------------------


@pytest.mark.parametrize(
    ("zone", "pct"),
    (("R-6", 65), ("R-7.5", 65), ("R-10", 65), ("R/SFLD", 65), ("RM/TOZ", 65), ("VSF", 65), ("RM", 70)),
)
def test_fairview_impervious_cap_is_the_printed_cell(rule_set: RuleSet, zone: str, pct: int) -> None:
    got = rule_set.resolve(FAIRVIEW, zone).values["max_impervious_pct"]
    assert got.value == pct
    text = _text(got.prov.quote)
    assert "Maximum Impervious Area Coverage" in text
    assert f"{pct}%" in text
    assert quotes_the_number(text, pct)


def test_fairview_impervious_cap_binds_where_building_coverage_passes(rule_set: RuleSet) -> None:
    r6 = rule_set.resolve(FAIRVIEW, "R-6").values["max_impervious_pct"].value
    rm = rule_set.resolve(FAIRVIEW, "RM").values["max_impervious_pct"].value
    # 2,016 of building and 2,124 of court and lane on a 6,000 sq ft lot:
    # 69 percent covered, a third of it building -- under R-6's 50 percent
    # building coverage (and the fixture's 60), over its 65 on both.
    assert COVERED_SQFT / 6000 * 100 == pytest.approx(69.0)
    short = run(rules(max_impervious_pct=r6), relief=NO_RELIEF)
    assert check(short, "impervious_pct").verdict is Verdict.fails
    assert check(short, "coverage_pct").verdict is Verdict.passes
    assert short.triage is Triage.red
    ok = run(rules(max_impervious_pct=rm))
    assert check(ok, "impervious_pct").verdict is Verdict.passes


def test_fairview_townhouse_overlay_building_coverage_is_its_own_cell(rule_set: RuleSet) -> None:
    # Row 15 prints 50 in the Townhouse Overlay column and 60 in RM; the
    # zone used to inherit RM's 60 through `like: RM`.
    toz = rule_set.resolve(FAIRVIEW, "RM/TOZ").values["max_coverage_pct"]
    rm = rule_set.resolve(FAIRVIEW, "RM").values["max_coverage_pct"]
    assert (toz.value, rm.value) == (50, 60)
    text = _text(toz.prov.quote)
    assert "Maximum Building Coverage" in text and quotes_the_number(text, 50)
    assert toz.prov.quote.endswith("#L219,L223")


def test_fairview_townhouse_overlay_coverage_binds_between_fifty_and_sixty(rule_set: RuleSet) -> None:
    toz = rule_set.resolve(FAIRVIEW, "RM/TOZ").values["max_coverage_pct"].value
    rm = rule_set.resolve(FAIRVIEW, "RM").values["max_coverage_pct"].value
    # 2,016 sq ft of building on 3,800 sq ft: 53 percent.
    lot = LotFacts(lot_sqft=3800, frontage_ft=60, lot_width_ft=60)
    under_toz = run(rules(max_coverage_pct=toz), lot=lot, relief=NO_RELIEF)
    assert check(under_toz, "coverage_pct").verdict is Verdict.fails
    assert under_toz.triage is Triage.red
    under_rm = run(rules(max_coverage_pct=rm), lot=lot, relief=NO_RELIEF)
    assert check(under_rm, "coverage_pct").verdict is Verdict.passes


@pytest.mark.parametrize("conditions", (frozenset(), frozenset({"unit_lots"})))
def test_fairview_townhouse_overlay_never_certifies_on_rows_no_field_holds(
    rule_set: RuleSet, conditions: frozenset[str]
) -> None:
    # Row 2's 4,500 sq ft ceiling and row 1.d's NA to a quadplex are stricter
    # in the overlay and held by no field; the zone resolving unverified is
    # what keeps either from being certified past.
    toz = rule_set.resolve(FAIRVIEW, "RM/TOZ", conditions=conditions)
    assert not toz.trusted
    assert toz.reason == "RULE_UNVERIFIED"
    row2 = _text("or/multnomah/fairview/19.30/19.30.030.txt#L76,L82-L83")
    assert "Maximum Lot Size" in row2 and "4,500 4,500 for townhomes" in row2


# --- Sherwood: the stall and the aisle -----------------------------------------


def test_sherwood_stall_and_aisle_are_the_printed_ones(rule_set: RuleSet) -> None:
    values = rule_set.resolve(SHERWOOD, "MDRL").values
    assert values["parking_stall_width_ft"].value == 9
    assert values["parking_stall_depth_ft"].value == 20
    assert values["parking_aisle_one_way_ft"].value == 24
    assert values["parking_aisle_two_way_ft"].value == 24
    assert "nine (9) feet in width and twenty (20) feet in length" in _text(values["parking_stall_depth_ft"].prov.quote)
    # Table 3's 90 degree rows: the 8.0 ft stall asks 26, the 9.0 ft one 24.
    two_way = _text(values["parking_aisle_two_way_ft"].prov.quote)
    assert "Two-Way Driving Aisle" in two_way
    assert "90º 8.0 18.0 26.0" in two_way and "9.0 20.0 24.0 9.0 58.0" in two_way
    one_way = _text(values["parking_aisle_one_way_ft"].prov.quote)
    assert "One-Way Driving Aisle" in one_way and "9.0 20.0 24.0 9.0 58.0" in one_way


def test_sherwood_twenty_foot_stall_deepens_the_court(rule_set: RuleSet) -> None:
    design = load_catalog().latest("pod56x36")
    assert design.parking.stall_depth_ft == 18
    stated = rule_set.resolve(SHERWOOD, "MDRL").values["parking_stall_depth_ft"].value
    base, _ = court_depth(design, rules())
    deeper, used = court_depth(design, rules(parking_stall_depth_ft=stated))
    assert "parking_stall_depth_ft" in used
    assert deeper - base == pytest.approx(2.0)


# --- Estacada: the access spacing ----------------------------------------------


def test_estacada_spacing_is_printed_and_an_unread_street_is_held() -> None:
    est = ds.rules_for(ESTACADA)
    assert est is not None
    # Its own TSP's Figure 12, traced (2026-11-29; flats/tests/test_estacada_tsp.py),
    # not a map lent by ruling.
    assert est.map == "street_class_estacada" and est.map_ruling is None
    # Table 16.116.030: 200 ft on a major collector, 100 on a minor (cards-live-clack 2026-12-10).
    assert est.frontage["major_collector"].figure_ft == 200
    assert est.frontage["minor_collector"].figure_ft == 100
    assert "arterial" in est.unread
    (rule,) = est.intersections
    assert (rule.figure_ft, rule.basis, set(rule.on)) == (50, "curb_return", {"local"})
    assert set(rule.cross) == {"local", "minor_collector", "major_collector", "arterial"}
    assert "within fifty (50) feet of an intersection" in _text(rule.quote)
    # A frontage whose class nothing reads is unread: YELLOW, never GREEN.
    from flats.tests.test_driveway_spacing import _midblock

    edges, bearings = _midblock(120.0)
    answer, why = ds.read_lot(edges, bearings, None, None, est)
    assert answer == ds.UNREAD and "street class not read" in why


def test_estacada_fifty_feet_binds_once_a_class_is_read() -> None:
    est = ds.rules_for(ESTACADA)
    at = [(0.0, 30.0, "local")]
    # Pass: 50 + 30 half right-of-way + 35 return, then the apron: 140 ft.
    assert ds.chain_answer(150.0, at, "local", est) == ds.CLEAR
    assert ds.chain_answer(120.0, at, "local", est) == ds.UNREAD
    # Under 50 ft from the cross street's centreline at every placement.
    assert ds.chain_answer(40.0, at, "local", est) == ds.BLOCKED
    # A collector spaces accesses from accesses, and no map holds them.
    assert ds.chain_answer(2000.0, [], "major_collector", est) == ds.BLOCKED
    assert ds.chain_answer(2000.0, [], "minor_collector", est) == ds.BLOCKED
    assert ds.chain_answer(2000.0, [], "arterial", est) == ds.UNREAD


# --- Estacada: the four-lot drive is a private road ------------------------------


def test_estacada_private_road_reaches_the_unit_lot_drive_only(rule_set: RuleSet) -> None:
    # 2026-12-09 (clackamas-small-cards) built 12.12.025's 24 ft row on every path; Steph
    # 2026-12-11 (rulings.yaml 2026-12-11-estacada-driveway-12ft-row) put the pod on the 12 ft
    # Single-Family row. The private road's 20 ft floor (16.08.010) still holds the unit-lot
    # drive, and the planning-commission judgement stays on that path.
    one_lot = rule_set.resolve(ESTACADA, "R-3").values
    unit_lots = rule_set.resolve(ESTACADA, "R-3", conditions=frozenset({"unit_lots"})).values
    assert one_lot.get("review_discretion") is None or one_lot["review_discretion"].value is None
    assert unit_lots["review_discretion"].value == "judgement"
    assert "three to six lots or parcels" in _text(unit_lots["review_discretion"].prov.quote)
    for field in ("driveway_min_width_two_way_ft", "driveway_min_width_one_way_ft"):
        assert one_lot[field].value == 12, field
        assert "Single-Family Residential 12 28" in _text(one_lot[field].prov.quote)
        assert unit_lots[field].value == 20, field
        text = _text(unit_lots[field].prov.quote)
        assert "three to six lots or parcels" in text
        assert "less than twenty (20) feet in width" in text


def test_estacada_private_road_widens_the_drive(rule_set: RuleSet) -> None:
    unit_lots = rule_set.resolve(ESTACADA, "R-3", conditions=frozenset({"unit_lots"}))
    one_lot = rule_set.resolve(ESTACADA, "R-3")
    used: list[str] = []
    assert drive_width(unit_lots, 12.0, used) == 20.0
    assert used == ["driveway_min_width_two_way_ft"]
    assert drive_width(one_lot, 12.0) == 12.0
