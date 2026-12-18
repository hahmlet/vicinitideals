"""The deal's rent per unit (FOLLOWUPS 268, Steph 12-14, Willamette Pointe).

- a rent roll whose rents carry RUBS and other income is scaled to the
  statement's rent; RUBS stays its own line
- a unit with no current rent gets the statement's remainder, else its market
  rent, else its type's average
- the checks judge the printed rent roll: one that carries RUBS ties to rent
  plus other income, and units with no rent still count
"""

from __future__ import annotations

from decimal import Decimal

from app.services import om_checks
from app.services.om_reader import OmField, OmLine
from app.services.om_rent import settle_rents


def _f(key, printed):
    return OmField(key=key, printed=printed)


def _unit(name, count, rent, market=""):
    return OmLine(kind="unit", parts=[name, str(count), "931", rent, market])


def _drake():
    """The Drake (12-16): rents printed as ranges, with a monthly total a line."""
    return [OmLine(kind="unit", parts=p.split(" ; ")) for p in (
        "Studio ; 3 ; 400 ; $995 - $1,195 ; $1,195 ; $3,285",
        "1/1 ; 4 ; 762 ; $1,350 - $1,595 ; $1,595 ; $5,940",
        "2/1 ; 3 ; 975 ; $1,495 - $1,795 ; $1,795 ; $4,985",
        "3/1 ; 2 ; 1,225 ; $1,895 - $1,895 ; $1,895 ; $3,790")]


def test_a_rent_range_takes_the_average_its_monthly_total_gives():
    units, fields = _drake(), [_f("gross_rent", "$216,000"), _f("unit_count", "12")]
    check = {c.key: c for c in om_checks.run_checks(fields, units)}["rent_roll"]
    assert check.outcome == "ties"
    notes = settle_rents(fields, units)
    rents = [u.values()["rent"] for u in units]
    assert rents == [1095.0, 1485.0, 1661.67, 1895.0]
    assert abs(sum(r * u.values()["count"] for r, u in zip(rents, units)) * 12 - 216000) < 1
    assert "printed $995 to $1,195: its line's monthly total" in units[0].values()["basis"]
    assert "basis" not in units[3].values()  # no range there
    assert any("rough split of the statement's rent" in n for n in notes)


def test_ranges_without_totals_are_fitted_to_the_statements_rent():
    """Steph 12-16: the statement is the truth; the unit types add up to it."""
    def units():
        return [OmLine(kind="unit", parts=["Studio", "3", "400", "$995 - $1,195", "", total])
                for total in ("", "$39,420")] + [  # none printed; a year's total, not a month's
            OmLine(kind="unit", parts=["2/1", "2", "900", "$1,600", ""])]

    lines, fields = units(), [_f("gross_rent", "$120,000")]
    assert {c.key: c for c in om_checks.run_checks(fields, lines)}["rent_roll"].outcome == "ties"
    settle_rents(fields, lines)
    got = [u.values() for u in lines]
    assert abs(sum(v["rent"] * v["count"] for v in got) * 12 - 120000) < 1
    assert got[0]["rent"] == got[1]["rent"] > 1095  # both studios scaled up alike
    assert got[2]["rent"] == 1600.0  # a plain rent is left as printed
    assert "add up to the statement's rent" in got[0]["basis"]

    lines = units()  # no statement rent: the middle of the range
    settle_rents([], lines)
    assert lines[0].values()["rent"] == 1095.0
    assert "the middle of the range" in lines[0].values()["basis"]


def _income(label, amount):
    return OmLine(kind="income", parts=[label, amount])


def _willamette(blank_market="$1,499"):
    # 23 rent-paying units adding to $39,954.26 a month (rents incl. RUBS),
    # and 1590B with no current rent.
    units = [_unit("2/1.5", 22, "$1,737.00"), _unit("2/1.5", 1, "$1,740.26"),
             _unit("2/1.5", 1, "", blank_market)]
    fields = [_f("gross_rent", "$443,508"), _f("other_income", "$2,160"), _f("unit_count", "24")]
    lines = [*units, _income("RUBS", "$33,780"), _income("Other Income", "$2,160")]
    return fields, lines, units


def test_a_rent_roll_carrying_rubs_is_scaled_to_the_statements_rent():
    fields, lines, units = _willamette()
    notes = settle_rents(fields, lines)
    listed = units[:2]
    year = sum(Decimal(str(u.values()["rent"])) * u.values()["count"] for u in listed) * 12
    assert abs(year - Decimal("443508")) < 5
    assert listed[0].values()["printed_rent"] == 1737.0
    assert "share of RUBS and other income" in listed[0].values()["basis"]
    assert any("include RUBS and other income" in n for n in notes)


def test_a_blank_unit_gets_its_market_rent_when_the_statement_leaves_nothing():
    fields, lines, units = _willamette()
    notes = settle_rents(fields, lines)
    blank = units[2].values()
    assert blank["rent"] == 1499.0
    assert blank["basis"] == "no current rent on the rent roll: its market rent"
    assert units[2].prefill  # counted: Steph reads it as leased
    assert any("1 unit with no current rent on the rent roll (2/1.5)" in n
               and "leaves nothing for them" in n for n in notes)


def test_a_blank_unit_gets_the_remainder_when_the_statement_counts_it():
    units = [_unit("1BR", 9, "$1,000"), _unit("1BR", 1, "")]
    fields = [_f("gross_rent", "$121,200")]  # 10,100 a month
    settle_rents(fields, units)
    assert units[1].values()["rent"] == 1100.0  # 10,100 - 9,000 a month
    assert "statement's rent less the listed units" in units[1].values()["basis"]


def test_a_unit_printed_at_zero_is_a_unit_with_no_current_rent():
    """Fran-Mar: a vacant unit and the manager's print $0 (Steph 12-16)."""
    units = [_unit("2BR / 1BA", 20, "$1,506"), _unit("2BR / 1BA", 1, "$0", "$1,550"),
             _unit("2BR / 1BA", 1, "$0.00", "$1,515")]
    fields = [_f("gross_rent", "$361,440"), _f("unit_count", "22")]
    checks = {c.key: c for c in om_checks.run_checks(fields, units)}
    assert checks["units"].outcome == checks["rent_roll"].outcome == "ties"
    notes = settle_rents(fields, units)
    assert [u.values()["rent"] for u in units] == [1506.0, 1550.0, 1515.0]
    assert all(u.prefill for u in units)
    assert any("no current rent on the rent roll" in n and "$1,550" in n for n in notes)
    assert units[1].amount_printed == "$0"  # still what the page must show


def test_a_unit_printed_at_zero_shares_the_statements_remainder():
    units = [_unit("1BR", 8, "$1,000"), _unit("1BR", 1, "$0", "$1,550"), _unit("1BR", 1, "")]
    settle_rents([_f("gross_rent", "$120,000")], units)
    assert units[1].values()["rent"] == units[2].values()["rent"] == 1000.0


def test_an_unbelievable_remainder_falls_back():
    units = [_unit("1BR", 9, "$1,000"), _unit("1BR", 1, "", "$1,050")]
    notes = settle_rents([_f("gross_rent", "$129,600")], units)  # leaves 1,800: too much
    assert units[1].values()["rent"] == 1050.0
    assert any("not believable" in n for n in notes)


def test_several_blank_units_share_the_remainder_evenly():
    units = [_unit("1BR", 8, "$1,000"), _unit("1BR", 1, ""), _unit("1BR", 1, "")]
    settle_rents([_f("gross_rent", "$120,000")], units)  # 10,000 a month
    assert units[1].values()["rent"] == units[2].values()["rent"] == 1000.0
    assert "shared evenly" in units[1].values()["basis"]


def test_no_statement_and_no_market_rent_means_its_types_average():
    units = [_unit("1BR", 2, "$1,000"), _unit("2BR", 1, "$2,000"), _unit("2BR", 1, "")]
    settle_rents([], units)
    assert units[2].values()["rent"] == 2000.0
    assert units[2].values()["basis"] == "no current rent on the rent roll: the average of its unit type"


def test_a_rent_roll_that_matches_gross_rent_is_left_alone():
    units = [_unit("1BR", 10, "$1,000")]
    assert settle_rents([_f("gross_rent", "$120,000"), _f("other_income", "$5,000")], units) == []
    assert "basis" not in units[0].values() and units[0].values()["rent"] == 1000.0


def test_checks_see_the_printed_rent_roll_and_count_the_blank_unit():
    fields, lines, _units = _willamette()
    checks = {c.key: c for c in om_checks.run_checks(fields, lines)}
    assert checks["units"].outcome == "ties"  # 24, the blank unit counted
    rr = checks["rent_roll"]
    assert rr.outcome == "ties"
    assert "include RUBS and other income" in rr.detail
    assert "with no current rent left out" in rr.detail


def test_income_lines_are_read_with_a_type():
    assert _income("RUBS", "$33,780").values() == {"label": "RUBS", "amount": 33780.0, "type": "other"}
    assert _income("Covered Parking", "$1,200").values()["type"] == "parking"
    assert _income("Laundry Income", "$900").values()["type"] == "laundry"


def _expense(label, amount, category):
    return OmLine(kind="expense", parts=[label, amount, category])


def test_the_deal_takes_the_assessors_tax_and_asks_only_past_five_percent():
    from app.services.om_rent import settle_taxes

    tax = _expense("Tax", "$204,124", "Real Estate Taxes")
    notes = settle_taxes([_f("assessor_tax", "$200,095.45")], [tax, _expense("Ins", "$9,000", "Insurance")])
    assert tax.values()["amount"] == 200095.45 and tax.values()["printed_amount"] == 204124.0
    assert "assessor" in tax.values()["basis"]
    assert notes == []  # 2% apart: no question

    far = _expense("Tax", "$150,000", "Real Estate Taxes")
    notes = settle_taxes([_f("assessor_tax", "$200,000")], [far])
    assert far.values()["amount"] == 200000.0
    assert len(notes) == 1 and "25% apart" in notes[0]


def test_the_expense_check_still_adds_the_printed_tax():
    from app.services.om_rent import settle_taxes

    lines = [_expense("Tax", "$204,124", "Real Estate Taxes"), _expense("Ins", "$9,000", "Insurance")]
    fields = [_f("assessor_tax", "$200,095"), _f("operating_expenses", "$213,124")]
    settle_taxes(fields, lines)
    exp = {c.key: c for c in om_checks.run_checks(fields, lines)}["expenses"]
    assert exp.outcome == "ties"


def test_vacant_units_filled_from_gross_rent_tie():
    units = [_unit("1BR", 9, "$1,000"), _unit("1BR", 1, "")]
    fields = [_f("gross_rent", "$121,200")]
    rr = {c.key: c for c in om_checks.run_checks(fields, units)}["rent_roll"]
    assert rr.outcome == "ties" and "leaves $1,100 a month" in rr.detail


def test_many_vacant_units_make_one_note():
    units = [_unit("Studio", 8, "$1,000"), _unit("Studio", 1, ""), _unit("2BR", 1, ""), _unit("2BR", 1, "")]
    notes = settle_rents([_f("gross_rent", "$128,400")], units)  # 10,700 a month: 900 each
    assert len(notes) == 1
    assert notes[0].startswith("3 units with no current rent on the rent roll (2 × 2BR, Studio)")
