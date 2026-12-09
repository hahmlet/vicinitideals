"""Coverage wave 2, lane L5 (clackamas-small-cards), 2026-12-09.

* Estacada C-1: the 16.28.040 dimensions held as printed (the zone opened
  under ORS 197A.400 on its conditional-use row with no dimension held);
  the zone's neighbours list for the 10 ft residential side and rear;
  no commonwall dwelling in the C-1 lists, so the unit-lot path is refused.
* Estacada EMC 12.12 (fetched 2026-12-09): the 24 ft drive and the 14
  percent grade; the private-road clear-vision triangle at the drive.
* Milwaukie GMU: the 10 ft front maximum on every lot (19.303.4.C.2.b(1)),
  the mapped edge not traced.
* Tualatin RH and RH/HR: Table 58-7's larger lot minimums on blocks the
  map draws, held as unanswerable.
* Clackamas ZDO "10001": a footnote mark, ruled misread.
* Gladstone 17.50.020(6): read; it does not reach the pod (nothing held).
"""

from __future__ import annotations

import pytest

from flats.provenance.store import ProvenanceStore
from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

ESTACADA = "or/clackamas/estacada"
C1 = "or/clackamas/estacada/16.28/16.28.040.txt"


@pytest.fixture(scope="module")
def layers():
    return load_rules(strict=True)


@pytest.fixture(scope="module")
def store() -> ProvenanceStore:
    return ProvenanceStore()


@pytest.fixture(scope="module")
def c1(layers):
    return layers[ESTACADA].zones["C-1"]


@pytest.mark.parametrize(
    ("field", "active", "want", "line"),
    [
        ("max_height_ft", (), 45, "#L29-L30"),
        ("min_landscaped_pct", (), 5, "#L32"),
        ("setback_front_ft", (), 0, "#L13-L17"),
        ("setback_street_side_ft", (), 0, "#L13-L17"),
        ("setback_side_ft", (), 0, "#L13"),
        ("setback_side_ft", ("abuts_residential_zone",), 10, "#L15"),
        ("setback_rear_ft", (), 0, "#L13"),
        ("setback_rear_ft", ("abuts_residential_zone",), 10, "#L17"),
    ],
)
def test_estacada_c1_holds_each_row_as_printed(c1, field, active, want, line) -> None:
    got = c1.values[field].under(active)
    assert not got.ambiguous and got.value == want, (field, active)
    assert got.prov.quote == C1 + line


def test_estacada_c1_unprinted_limits_are_exempt_with_their_lines(c1) -> None:
    for field in ("min_lot_sqft", "min_lot_width_ft", "max_coverage_pct", "max_impervious_pct"):
        got = c1.values[field].under(())
        assert got.exempt, field
        assert got.prov.quote.startswith(C1 + "#L"), field


def test_estacada_c1_fourplex_is_conditional_on_one_lot_only(c1) -> None:
    allowed = c1.values["quadplex_allowed"]
    assert allowed.under(()).value is False
    assert allowed.under(("conditional_use",)).value is True
    assert allowed.under(("conditional_use", "unit_lots")).value is False


def test_estacada_neighbours_list_every_zone_once(layers) -> None:
    rule = layers[ESTACADA].neighbours["abuts_residential_zone"]
    assert {"R-1", "R-2", "R-3", "NCR"} <= set(rule.true_for)
    assert "C-1" in rule.false_for
    assert not set(rule.true_for) & set(rule.false_for)
    assert rule.quote == "or/clackamas/estacada/16.12/16.12.010.txt#L7-L33"


def test_estacada_drive_is_held_to_the_multi_family_row(layers, store) -> None:
    defaults = layers[ESTACADA].defaults
    for field in ("driveway_min_width_two_way_ft", "driveway_min_width_one_way_ft"):
        got = defaults[field].under(())
        assert got.value == 24, field
        assert got.prov.quote == "or/clackamas/estacada/emc.12.12.txt#L25-L31"
    text = store.quote("or/clackamas/estacada/emc.12.12.txt#L25-L31")
    assert "Multi-Family Residential" in text and "24" in text
    grade = defaults["driveway_max_grade_pct"].under(())
    assert grade.value == 14
    assert "fourteen (14) percent" in store.quote(grade.prov.quote)


def test_estacada_private_road_corner_is_drawn_at_the_drive(layers, store) -> None:
    rule = layers[ESTACADA].clear_vision.driveway
    assert rule.status == "read" and rule.kind == "edge"
    assert rule.legs_ft == (15.0,)
    assert "private street and a public right-of-way" in store.quote(rule.quote)
    assert "private road easement" in store.quote("or/clackamas/estacada/16.60/16.60.010.txt#L3")


def test_milwaukie_gmu_front_maximum_is_ten_everywhere(layers, store) -> None:
    got = layers["or/clackamas/milwaukie"].zones["GMU"].values["setback_front_max_ft"].under(())
    assert got.value == 10
    assert got.prov.quote == "or/clackamas/milwaukie/19.303/19.303.4.txt#L120-L125"


@pytest.mark.parametrize(
    ("zone", "lines"),
    [("RH", "#L1-L3,L42,L44"), ("RH/HR", "#L1-L3,L47-L51")],
)
def test_tualatin_table_58_7_blocks_hold_the_lot_minimum(layers, zone, lines) -> None:
    value = layers["or/clackamas/tualatin"].zones[zone].values["min_lot_sqft"]
    assert value.qualified_by == "inside_mapped_use_area"
    assert value.qualified_quote == "or/clackamas/tualatin/58/58.800.txt" + lines


def test_clackamas_10001_is_a_footnote_mark(layers, store) -> None:
    ruling = layers["or/clackamas/_unincorporated"].crossrefs["10001"]
    assert ruling.outcome == "misread"
    assert ruling.closed
    assert "Section 10001" in store.quote("or/clackamas/_unincorporated/1001/1001.03.txt#L16")
    assert "Section 1000 applies" in store.quote("or/clackamas/_unincorporated/1001/1001.03.txt#L3")
