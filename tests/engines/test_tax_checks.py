"""Warnings for the tax rules on tax-exempt 501(c)(3) housing bonds
(app/engines/tax_checks.py, FOLLOWUPS 285 slice 10). Flags only."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.engines.tax_checks import PropertyFacts, TaxFacts, read_tax_facts, run_tax_checks

D = Decimal
pytestmark = pytest.mark.unit


def _run(**kw) -> dict:
    base = dict(facts=TaxFacts(), tax_exempt_proceeds=D("10000000"), issuance_costs=D("150000"),
                other_money=D("0"), properties=[])
    return run_tax_checks(**{**base, **kw})


def _check(result: dict, key: str) -> dict:
    return next(c for c in result["checks"] if c["key"] == key)


def test_no_tax_exempt_bonds_no_result() -> None:
    assert _run(tax_exempt_proceeds=D("0")) is None


def test_the_typed_facts_are_read_and_default_to_nothing() -> None:
    assert read_tax_facts(None).as_dict() == {}
    assert read_tax_facts({"tax_checks": {"private_use_amount": -5, "set_aside": "half"}}).as_dict() == {}
    facts = read_tax_facts({"tax_checks": {"private_use_amount": "250000", "set_aside": "40_60"}})
    assert facts.as_dict() == {"private_use_amount": 250000.0, "set_aside": "40_60"}


def test_costs_of_issuance_over_two_percent_need_other_money() -> None:
    """$450,000 of financing costs on $10M of tax-exempt bonds is 4.5%: the
    bonds may pay $200,000 and the other $250,000 needs other money."""
    within = _check(_run(), "issuance_costs")
    assert within["ok"] is True and within["pct"] == 1.5 and within["over"] == "0"

    short = _check(_run(issuance_costs=D("450000"), other_money=D("100000")), "issuance_costs")
    assert short["ok"] is False and short["pct"] == 4.5 and short["max_pct"] == 2.0
    assert short["allowed"] == "200000" and short["over"] == "250000"
    assert "only $100,000" in short["note"]

    covered = _check(_run(issuance_costs=D("450000"), other_money=D("300000")), "issuance_costs")
    assert covered["ok"] is True and covered["over"] == "250000" and "$300,000" in covered["note"]


def test_private_use_counts_with_costs_of_issuance_against_five_percent() -> None:
    r = _run(facts=TaxFacts(private_use_amount=D("400000")), issuance_costs=D("200000"), other_money=D("50000"))
    good = _check(r, "good_use")
    assert good["amount"] == "600000" and good["pct"] == 6.0 and good["over"] == "100000"
    assert good["ok"] is False and r["warnings"] == 1 and r["passes"] is False
    # With no private use, costs of issuance alone are well inside 5%.
    assert _check(_run(), "good_use")["ok"] is True


def test_each_property_against_the_residential_rental_rule() -> None:
    props = [
        PropertyFacts(name="New", new_construction=True, acquisition=D("900000")),
        PropertyFacts(name="Rebuilt", acquisition=D("1000000"), construction=D("3125000")),
        PropertyFacts(name="At sixty", acquisition=D("5000000"), units=50, restricted_units=20,
                      restricted_ami_pct=D("60")),
        PropertyFacts(name="At fifty", acquisition=D("5000000"), units=50, restricted_units=10,
                      restricted_ami_pct=D("50")),
        PropertyFacts(name="Too few", acquisition=D("5000000"), units=50, restricted_units=15,
                      restricted_ami_pct=D("60")),
        PropertyFacts(name="Market", acquisition=D("5000000"), construction=D("200000"), units=50),
    ]
    r = _run(properties=props)
    by = {p["property"]: p for p in r["properties"]}
    assert by["New"]["basis"] == "first_use" and by["Rebuilt"]["basis"] == "substantial_rehabilitation"
    assert by["At sixty"]["basis"] == "set_aside_40_60" and by["At fifty"]["basis"] == "set_aside_20_50"
    assert by["Too few"]["ok"] is False and "15 of 50 at 60%" in by["Too few"]["note"]
    assert by["Market"]["ok"] is False and "shows none" in by["Market"]["note"]
    rental = _check(r, "residential_rental")
    # In plain words, with what would clear it (FOLLOWUPS 322, S7: "Not shown for: Too few, Market.").
    assert rental["ok"] is False and rental["note"].startswith("Not met for Too few, Market: ")
    assert "substantially rehabilitated" in rental["note"] and "Homes set aside" in rental["note"]

    # A set-aside stated on the loan clears the properties the app cannot see into.
    stated = _run(properties=props, facts=TaxFacts(set_aside="20_50"))
    assert _check(stated, "residential_rental")["ok"] is True
    assert {p["property"]: p["basis"] for p in stated["properties"]}["Market"] == "typed_20_50"


def test_a_set_aside_resting_on_rent_cuts_the_cash_flow_does_not_make_says_so() -> None:
    """FOLLOWUPS 322 (P1, Churchill Village in Eugene): 126 of 127 homes
    counted as set aside, 109 of them only after rent cuts the cash flow
    never makes (the exemption plan is off). The check still passes (a soft
    flag, no verdict changes) and its notes say so plainly."""
    cut = PropertyFacts(name="Churchill", acquisition=D("24500000"), units=127, restricted_units=126,
                        restricted_ami_pct=D("60"), uncut_units=109)
    r = _run(properties=[cut])
    prop = r["properties"][0]
    assert prop["ok"] is True and prop["basis"] == "set_aside_40_60" and prop["rents_not_cut"] == 109
    assert "109 of them count only once their rents are cut" in prop["note"]
    assert "keeps their current rents" in prop["note"]
    rental = _check(r, "residential_rental")
    assert rental["ok"] is True and "rent cuts the cash flow does not make" in rental["note"]
    assert r["warnings"] == 0
    # Enough homes already under the limits on their own: no caveat.
    enough = PropertyFacts(name="Fine", acquisition=D("5000000"), units=50, restricted_units=30,
                           restricted_ami_pct=D("60"), uncut_units=5)
    fine = _run(properties=[enough])["properties"][0]
    assert "rents_not_cut" not in fine and fine["note"].startswith("30 of 50 homes are restricted")
    # Outside every known program the failing note says why no home counts.
    out = _run(properties=[PropertyFacts(name="Driftwood", acquisition=D("4850000"), units=33,
                                         outside_program="Milwaukie")])["properties"][0]
    assert out["ok"] is False and "no tax exemption program is known in Milwaukie" in out["note"]


def test_bond_money_held_should_not_earn_more_than_the_bonds_yield() -> None:
    assert not [c for c in _run()["checks"] if c["key"] == "earnings"]   # nothing earns: no check
    rates = [("the operating reserve of Tower", D("5.0")), ("Construction fund", D("3.0"))]
    over = _check(_run(earning_rates=rates, bond_yield_pct=D("4.4")), "earnings")
    assert over["ok"] is False and "the operating reserve of Tower" in over["note"]
    assert "Construction fund" not in over["note"]
    assert _check(_run(earning_rates=rates, bond_yield_pct=D("5.25")), "earnings")["ok"] is True
    unknown = _run(earning_rates=rates)
    assert _check(unknown, "earnings")["ok"] is None and unknown["warnings"] == 0
