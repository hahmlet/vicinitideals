"""Estacada R-2 dimensional standards (EMC 16.20.040), encoded 2026-12-05.

FOLLOWUPS 240 card 16.20.040: R-2 opened under ORS 197A.400 on 2026-10-15
with no dimension held, so its lots read UNKNOWN. The rows are held now as
printed, the way R-3's 16.24.040 twin is (or/clackamas/estacada/16.20/
16.20.040.txt).
"""

from __future__ import annotations

import pytest

from flats.rules.loader import load_rules

pytestmark = pytest.mark.unit

ESTACADA = "or/clackamas/estacada"
DOC = "or/clackamas/estacada/16.20/16.20.040.txt"


@pytest.fixture(scope="module")
def r2():
    return load_rules()[ESTACADA].zones["R-2"]


@pytest.mark.parametrize(
    ("field", "active", "want", "line"),
    [
        ("max_height_ft", (), 35, "#L72"),
        ("max_coverage_pct", (), 55, "#L78"),
        ("max_coverage_pct", ("unit_lots",), 70, "#L80"),
        ("setback_front_ft", (), 15, "#L26"),
        ("setback_street_side_ft", (), 15, "#L26"),
        ("setback_rear_ft", (), 15, "#L48"),
        ("setback_side_ft", (), 5, "#L36"),
        ("setback_side_ft", ("unit_lots",), 10, "#L34"),
        ("lot_of_record_floor_sqft", (), 5000, "#L9"),
    ],
)
def test_r2_holds_each_row_as_printed(r2, field, active, want, line) -> None:
    got = r2.values[field].under(active)
    assert not got.ambiguous and got.value == want, (field, active)
    assert got.prov.quote == DOC + line


def test_r2_area_per_dwelling_and_unprinted_limits(r2) -> None:
    lot = r2.values["min_lot_sqft"].under(())
    assert lot.prov.quote == DOC + "#L10"
    assert r2.values["min_lot_width_ft"].under(()).exempt
    assert r2.values["max_impervious_pct"].under(()).exempt

