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


# --- the rent roll and the statement disagree (Steph 12-23, Ford Street) -----

def _ford():
    """Ford Street, McMinnville (memo round 3): the rent roll comes to $531,900
    a year; the statement prints $574,020 gross rent less a $34,059 loss to lease."""
    fields = [_f("gross_rent", "$574,020"), _f("loss_to_lease", "-$34,059"),
              _f("vacancy_loss", "-5.00%"), _f("effective_gross_income", "$552,535"),
              _f("operating_expenses", "$180,450"), _f("noi", "$372,085"), _f("unit_count", "33")]
    lines = [OmLine(kind="unit", parts=["1 bd + 1 ba", "18", "650", "$1,310"]),
             OmLine(kind="unit", parts=["2 bd + 1 ba", "15", "800", "$1,383"]),
             _income("Parking", "$9,179"), _income("RUBS", "$26,428"), _income("Other Income", "$5,668")]
    return fields, lines


def test_ford_street_keeps_the_rent_roll_and_adds_the_difference_as_other_income():
    from app.services.om_rent import GAP_ABOVE, RENT_GAP, other_income_total, rent_gap

    fields, lines = _ford()
    checks = om_checks.run_checks(fields, lines)
    by = {c.key: c for c in checks}
    # The statement's own sums tie once its loss to lease comes off the rent.
    assert by["egi"].outcome == "ties" and "less loss to lease $34,059" in by["egi"].detail
    assert by["noi"].outcome == "ties"
    assert by["rent_roll"].outcome == "off"  # before the line is made

    assert settle_rents(fields, lines) == []
    line, said = rent_gap(fields, lines)
    v = line.values()
    assert (v["label"], v["amount"], v["type"], v["made"]) == (GAP_ABOVE, 8061.0, "other", RENT_GAP)
    assert "the statement's rent is $539,961 a year ($574,020 less $34,059 loss to lease)" in v["basis"]
    assert "the rent roll's $531,900" in v["basis"]
    # The units keep the rent roll's rents.
    assert [u.values()["rent"] for u in lines if u.kind == "unit"] == [1310.0, 1383.0]
    # The deal's rent adds up to the statement's: 531,900 + 8,061 = 539,961.
    assert 531900 + v["amount"] == 574020 - 34059

    om_checks.note_rent_gap(checks, said)
    assert by["rent_roll"].outcome == "ties"
    assert "adds the $8,061 difference as the other-income line" in by["rent_roll"].detail
    # Steph 12-26: it is rent, so the deal's vacancy comes off it.
    assert "the deal's vacancy comes off it" in by["rent_roll"].detail
    # Made, not printed: never counted as the statement's other income.
    assert other_income_total(fields, [*lines, line]) == other_income_total(fields, lines) == 41275


def test_a_rent_roll_above_the_statement_makes_a_negative_line():
    from app.services.om_rent import GAP_BELOW, rent_gap

    units = [_unit("2/1", 10, "$1,500")]  # $180,000 a year
    line, said = rent_gap([_f("gross_rent", "$170,000")], units)
    v = line.values()
    assert (v["label"], v["amount"]) == (GAP_BELOW, -10000.0)
    assert "a negative amount" in said
    assert units[0].values()["rent"] == 1500.0


def test_a_rent_roll_within_the_checks_tolerance_makes_no_line():
    from app.services.om_rent import rent_gap

    units = [_unit("2/1", 10, "$1,500")]  # $180,000; 0.5% of $180,500 is $902.50
    fields = [_f("gross_rent", "$180,500")]
    assert {c.key: c for c in om_checks.run_checks(fields, units)}["rent_roll"].outcome == "ties"
    assert rent_gap(fields, units) == (None, "")
    # Loss to lease taken off counts: the rent roll matches the net rent.
    fields = [_f("gross_rent", "$190,000"), _f("loss_to_lease", "$10,000")]
    rr = {c.key: c for c in om_checks.run_checks(fields, units)}["rent_roll"]
    assert rr.outcome == "ties" and "less loss to lease $10,000 is $180,000" in rr.detail
    assert rent_gap(fields, units) == (None, "")


def test_rents_printed_as_ranges_keep_their_own_rule_and_make_no_line():
    from app.services.om_rent import rent_gap

    units, fields = _drake(), [_f("gross_rent", "$216,000"), _f("unit_count", "12")]
    settle_rents(fields, units)
    assert rent_gap(fields, units) == (None, "")
    # Ranges that cannot be fitted keep the middle of the range, and no line.
    units = [OmLine(kind="unit", parts=["Studio", "3", "400", "$995 - $1,195", ""])]
    fields = [_f("gross_rent", "$90,000")]
    settle_rents(fields, units)
    assert units[0].values()["rent"] == 1095.0
    assert rent_gap(fields, units) == (None, "")


def test_a_rubs_rent_roll_scaled_to_the_rent_still_gets_its_loss_to_lease_line():
    """Rule 1 lowers the units to the statement's gross rent; the loss to lease
    it takes off is then the line, negative."""
    from app.services.om_rent import GAP_BELOW, rent_gap

    fields, lines, units = _willamette()
    assert rent_gap(fields, lines) == (None, "")  # before settle_rents the vacant unit has no rent
    settle_rents(fields, lines)
    # The vacant unit the statement left out keeps its market rent (rule 2):
    # without a loss to lease, the rest adds up and no line is made.
    assert units[2].values()["rent"] == 1499.0
    assert rent_gap(fields, lines) == (None, "")

    fields, lines, units = _willamette()
    fields = [*fields, _f("loss_to_lease", "$12,000")]
    settle_rents(fields, lines)
    line, _said = rent_gap(fields, lines)
    assert line.values()["label"] == GAP_BELOW
    assert abs(line.values()["amount"] + 12000) < 1
    assert units[2].values()["rent"] == 1499.0


def test_a_unit_with_no_rent_to_keep_makes_no_line():
    from app.services.om_rent import rent_gap

    units = [_unit("2/1", 10, "$1,500"), OmLine(kind="unit", parts=["2/1", "1", "900", "", ""])]
    assert rent_gap([_f("gross_rent", "$100,000")], units) == (None, "")


def test_the_rent_difference_line_is_known_by_its_mark_or_its_label():
    """Steph 12-26 "Yes, take vacancy off it": the build gives this line the
    rent's vacancy, so it must know the line apart from other income."""
    from app.services.om_rent import GAP_ABOVE, GAP_BELOW, RENT_GAP, is_rent_gap

    assert is_rent_gap(RENT_GAP, "Anything") and is_rent_gap("", GAP_ABOVE) and is_rent_gap(label=GAP_BELOW)
    assert not is_rent_gap("", "Parking") and not is_rent_gap(None, None)
