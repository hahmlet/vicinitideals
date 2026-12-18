"""Two equally specific readings that print the same answer are not a question
(2026-12-05, lane holds-reading, census hold RULE-AMBIGUOUS).

Run 142 held 145 lots yellow on ties whose two readings agreed: Oregon City's
historic overlay and its Willamette Greenway each close the quadplex (R-6,
R-2, MUC-1), Wilsonville RN's corner and its over-10,000 sq ft band each ask a
10 ft side yard, Gresham OFR's unit-lot and corner rows each print 100 ft of
depth. A tie whose readings differ stays ambiguous.
"""

from __future__ import annotations

import datetime as dt

import pytest

from flats.encode.load import load_trusted
from flats.rules.model import Provenance, Value, Variant

pytestmark = pytest.mark.unit

P = Provenance(cite="test cite", url="https://example.org/code", retrieved=dt.date(2026, 12, 5))


def var(when: str, **kw) -> Variant:
    return Variant(when=(when,), prov=P, **kw)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def test_agreeing_tie_is_answered() -> None:
    v = Value(name="setback_side_ft", value=5, prov=P, variants=[var("corner_lot", value=10), var("unit_lots", value=10)])
    eff = v.under({"corner_lot", "unit_lots"})
    assert eff.value == 10
    assert not eff.ambiguous


def test_disagreeing_tie_stays_ambiguous() -> None:
    v = Value(name="setback_side_ft", value=5, prov=P, variants=[var("corner_lot", value=10), var("unit_lots", value=12)])
    eff = v.under({"corner_lot", "unit_lots"})
    assert eff.ambiguous


def test_exempt_against_a_number_stays_ambiguous() -> None:
    v = Value(name="setback_side_ft", value=5, prov=P, variants=[var("corner_lot", exempt=True), var("unit_lots", value=7)])
    assert v.under({"corner_lot", "unit_lots"}).ambiguous


@pytest.mark.parametrize("zone", ["R-6", "R-2", "MUC-1"])
def test_oregon_city_historic_closes_the_quadplex_in_the_greenway(corpus, zone) -> None:
    # The greenway closed it too until Steph 2026-12-12 made it a closer look
    # (rulings.yaml 2026-12-12-greenway-permit-yellow-oregon-city); the
    # historic overlay still does, alone.
    got = corpus.resolve(
        "or/clackamas/oregon-city", zone, conditions=("oregon_city_historic_overlay", "willamette_greenway_zone")
    )
    assert "quadplex_allowed" not in got.ambiguous
    assert got.get("quadplex_allowed") is False


def test_wilsonville_rn_corner_over_ten_thousand(corpus) -> None:
    got = corpus.resolve("or/clackamas/wilsonville", "RN", conditions=("corner_lot",), lot={"lot_sqft": 12_000})
    assert "setback_side_ft" not in got.ambiguous
    assert got.get("setback_side_ft") == 10


def test_gresham_ofr_unit_lot_corner(corpus) -> None:
    got = corpus.resolve("or/multnomah/gresham", "OFR", conditions=("unit_lots", "corner_lot"))
    assert "min_lot_depth_ft" not in got.ambiguous
    assert got.get("min_lot_depth_ft") == 100
