"""The OM's replacement reserve beside the deal's (FOLLOWUPS 290 step 4):
where the OM puts it, whether its NOI is before or after it, and the OM's
NOI counted the deal's way (after the larger of the OM's per-unit reserve
and the organization's standard)."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.replacement_reserve import om_basis

D = Decimal
pytestmark = pytest.mark.unit
# 24 units, income $400,000, expenses $240,000 before any reserve.
BASE = {"income": D("400000"), "units": 24, "standard_per_unit": D("250")}


def test_an_om_with_no_reserve_has_an_noi_before_one() -> None:
    """The usual OM (Steph: "I've yet to see an OM offer a reserve")."""
    b = om_basis(noi=D("160000"), expenses=D("240000"), reserve_in_expenses=None,
                 stated=None, stated_per_unit=None, **BASE)
    assert (b.where, b.noi_after_reserve, b.om_reserve) == ("none", False, None)
    assert (b.deal_per_unit, b.deal_reserve, b.deal_noi) == (D("250"), D("6000"), D("154000"))
    assert b.flag is True                      # $6,000 is more than 2% of $160,000
    assert b.text == (
        "The OM shows no replacement reserve, so its NOI is before one. "
        "The deal sets aside $250 a unit ($6,000 a year): your standard. "
        "Counted the deal's way the NOI is $154,000, $6,000 lower than the OM's $160,000.")


def test_a_reserve_among_the_expenses_is_already_out_of_the_noi() -> None:
    # $9,600 = $400 a unit, larger than the standard: the deal uses it, and the NOI matches.
    b = om_basis(noi=D("150400"), expenses=D("249600"), reserve_in_expenses=D("9600"),
                 stated=D("9600"), stated_per_unit=None, **BASE)
    assert (b.where, b.noi_after_reserve) == ("in_expenses", True)
    assert (b.deal_per_unit, b.deal_reserve, b.deal_noi, b.flag) == (D("400.00"), D("9600.00"), D("150400.00"), False)
    assert "The OM's expenses include a replacement reserve of $9,600 ($400 a unit)" in b.text
    assert "the OM's figure, which is larger than your standard" in b.text
    assert "the NOI is the same, $150,400" in b.text

    # A smaller OM reserve ($100 a unit): the deal keeps its standard, so its NOI is lower.
    small = om_basis(noi=D("157600"), expenses=D("242400"), reserve_in_expenses=D("2400"),
                     stated=None, stated_per_unit=None, **BASE)
    assert (small.deal_per_unit, small.deal_noi) == (D("250"), D("154000"))
    assert small.flag is True and "$3,600 lower than the OM's $157,600" in small.text


def test_a_reserve_stated_apart_is_placed_by_the_arithmetic() -> None:
    # Income - expenses - reserve = NOI: taken below the expenses.
    below = om_basis(noi=D("154000"), expenses=D("240000"), reserve_in_expenses=None,
                     stated=D("6000"), stated_per_unit=None, **BASE)
    assert (below.where, below.noi_after_reserve, below.deal_noi, below.flag) == (
        "below_noi", True, D("154000.00"), False)
    # Income - expenses = NOI: stated, but not taken.
    apart = om_basis(noi=D("160000"), expenses=D("240000"), reserve_in_expenses=None,
                     stated=None, stated_per_unit=D("250"), **BASE)
    assert (apart.where, apart.noi_after_reserve, apart.om_reserve) == ("apart", False, D("6000"))
    assert "but its NOI is before it" in apart.text and apart.deal_noi == D("154000.00")
    # The figures do not tie either way: say so, and do not guess an NOI.
    unsure = om_basis(noi=D("158000"), expenses=D("240000"), reserve_in_expenses=None,
                      stated=D("6000"), stated_per_unit=None, **BASE)
    assert (unsure.noi_after_reserve, unsure.deal_noi, unsure.flag) == (None, None, False)
    assert "do not show whether its NOI is before or after it" in unsure.text


def test_without_a_unit_count_or_an_noi_it_says_what_it_can() -> None:
    b = om_basis(noi=None, income=None, expenses=None, reserve_in_expenses=None, stated=None,
                 stated_per_unit=None, units=0, standard_per_unit=D("250"))
    assert (b.deal_reserve, b.deal_noi, b.flag) == (None, None, False)
    assert b.text == ("The OM shows no replacement reserve, so its NOI is before one. "
                      "The deal sets aside $250 a unit a year; with no unit count the yearly "
                      "figure cannot be worked out.")


@pytest.mark.parametrize(("case", "kw", "want"), [
    # Real bond offering documents from EMMA (12-20), read as an OM would be.
    # Forest View, Gainesville, appraisal (Class A LOM, pdf p.326): reserves
    # $300 a unit inside $1,762,991 of expenses, NOI $4,461,818 after them.
    ("forest view appraisal",
     dict(noi=D("4461818"), income=D("6224809"), expenses=D("1762991"),
          reserve_in_expenses=D("93600"), stated=None, stated_per_unit=None, units=312),
     ("in_expenses", True, D("300.00"), D("4461818.00"))),
    # Forest View, borrower's year-1 pro forma (pdf p.90-92): no reserve at
    # all, NOI $4,507,564 before one; the deal takes the $250 standard.
    ("forest view pro forma",
     dict(noi=D("4507564"), income=D("6081368"), expenses=D("1573804"),
          reserve_in_expenses=None, stated=None, stated_per_unit=None, units=312),
     ("none", False, D("250"), D("4429564"))),
    # Palmera, Columbia SC, year-1 pro forma (LOM pdf p.239): the $72,000
    # Repair and Replacement Fund ($300 a unit) sits below an NOI of
    # $2,839,774 "before replacement reserves".
    ("palmera pro forma",
     dict(noi=D("2839774"), income=D("4052487"), expenses=D("1212713"),
          reserve_in_expenses=None, stated=D("72000"), stated_per_unit=None, units=240),
     ("apart", False, D("300.00"), D("2767774.00"))),
    # Palmera appraisal, as is (LOM pdf p.666): $350 a unit inside
    # $1,395,181 of expenses, NOI $2,589,347 after them.
    ("palmera appraisal",
     dict(noi=D("2589347"), income=D("3984528"), expenses=D("1395181"),
          reserve_in_expenses=D("84000"), stated=None, stated_per_unit=None, units=240),
     ("in_expenses", True, D("350.00"), D("2589347.00"))),
])
def test_real_offering_documents_put_the_noi_on_the_deals_footing(case, kw, want) -> None:
    """Appraisals take the reserve inside the expenses (NOI after it);
    borrowers' pro formas leave it out or below the NOI (NOI before it). The
    deal's NOI is after the larger of the document's reserve and the standard."""
    b = om_basis(standard_per_unit=D("250"), **kw)
    assert (b.where, b.noi_after_reserve, b.deal_per_unit, b.deal_noi) == want, case
