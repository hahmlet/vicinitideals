"""One loan over several properties: the by-property results and the
issue's own tables (app/engines/issue_summary.py, FOLLOWUPS 285 area 11)."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.engines import issue_summary
from app.engines.stack_tests import StackTests

pytestmark = pytest.mark.unit


def _property(name: str, amount: str, *, noi: str, value: str, binding: str, payment: str) -> dict:
    return issue_summary.capture({
        "amount": amount, "interest_rate_pct": 6.0, "binding_constraint": binding,
        "sizing_summary": {"gap_fill": "5000000", "dscr": amount, "ltv": None, "binding": binding,
                           "noi": noi, "value": value, "value_basis": "cap_rate", "dscr_min": 1.25},
        "coverage_by_year": [{"year": 1, "noi": noi, "debt_service": payment, "dscr": "1.0", "tested": True},
                             {"year": 2, "noi": noi, "debt_service": payment, "dscr": "1.0", "tested": False}],
        "dscr_binding_year": 1 if binding == "dscr" else 2,
        "stack_test_result": {
            "noi": noi, "value": value, "value_basis": "cap_rate",
            "rows": [{"label": "Senior", "role": "tested", "amount": amount, "annual_payment": payment,
                      "rate_pct": 6.0, "tax_status": "tax_exempt"},
                     {"label": "Junior", "role": "leftover_cash", "amount": "100000", "annual_payment": None,
                      "rate_pct": 8.0, "tax_status": None}],
        },
    }, name)


def test_the_issue_is_the_properties_added_up():
    by_project = {
        "p1": _property("Alder Court", "1000000", noi="100000", value="2000000", binding="dscr", payment="80000"),
        "p2": _property("Birch Place", "3000000", noi="260000", value="5000000", binding="gap_fill", payment="200000"),
    }
    src = issue_summary.pool(
        {"amount": "4000000", "interest_rate_pct": 6.0, "sizing_summary": {"binding": "gap_fill"},
         "dscr_binding_year": 2},
        by_project, stack_tests=StackTests(combined_dscr_min=Decimal("1.2")),
    )
    assert src["interest_rate_pct"] == 6.0 and src["amount"] == "4000000"   # settings untouched
    assert src["results_by_project"] is by_project
    issue = src["issue_summary"]
    assert [(r["name"], r["amount"], r["share_pct"], r["binding"]) for r in issue["properties"]] == [
        ("Alder Court", "1000000", 25.0, "dscr"), ("Birch Place", "3000000", 75.0, "gap_fill")]
    assert (issue["amount"], issue["noi"], issue["value"]) == ("4000000", "360000", "7000000")

    sizing = src["sizing_summary"]
    assert (sizing["gap_fill"], sizing["dscr"], sizing["noi"], sizing["value"]) == (
        "10000000", "4000000", "360000", "7000000")
    assert sizing["ltv"] is None                      # no limit on a property = no limit shown
    assert sizing["binding"] == "by_property"         # the properties' own differ
    assert "dscr_binding_year" not in src
    assert src["coverage_by_year"] == [
        {"year": 1, "noi": "360000", "debt_service": "280000", "dscr": "1.2857", "tested": True},
        {"year": 2, "noi": "360000", "debt_service": "280000", "dscr": "1.2857", "tested": False}]
    stack = src["stack_test_result"]
    assert (stack["noi"], stack["value"], stack["scheduled_amount"], stack["leftover_cash_amount"]) == (
        "360000", "7000000", "4000000", "200000")
    assert stack["combined_dscr"] == "1.2857" and stack["dscr_ok"] is True and stack["passes"] is True
    assert [r["label"] for r in stack["rows"]] == ["Senior", "Junior"]


def test_a_table_one_property_lacks_is_not_shown_for_the_issue():
    full = _property("Alder Court", "1000000", noi="100000", value="2000000", binding="dscr", payment="80000")
    bare = issue_summary.capture({"amount": "500000", "binding_constraint": "gap_fill"}, "Birch Place")
    src = issue_summary.pool({"sizing_summary": {"x": 1}, "coverage_by_year": [1], "stack_test_result": {"y": 2}},
                             {"p1": full, "p2": bare}, stack_tests=StackTests(combined_dscr_min=Decimal("1.2")))
    for key in ("sizing_summary", "coverage_by_year", "stack_test_result", "refi_test_result"):
        assert key not in src, key
    rows = src["issue_summary"]["properties"]
    assert rows[1] == {"project_id": "p2", "name": "Birch Place", "amount": "500000", "share_pct": 33.33,
                       "binding": "gap_fill", "gap_fill": None, "dscr": None, "ltv": None,
                       "noi": None, "value": None, "value_basis": None}
    assert src["issue_summary"]["noi"] is None        # one property's is unknown: no total


def test_clear_drops_only_the_by_property_keys():
    assert issue_summary.clear({"amount": "1"}) is None
    assert issue_summary.clear(None) is None
    assert issue_summary.clear({"amount": "1", "issue_summary": {}, "results_by_project": {}}) == {"amount": "1"}


def test_a_loan_replaced_on_each_property_is_added_up_for_the_issue():
    """FOLLOWUPS 285: each property's share is replaced on its own answer;
    the issue shows their sum, and nothing when one property's is not."""
    def part(balance: str, allowed: str, replaced: dict | None) -> dict:
        out = {"year": 10, "balance": balance, "noi": "100000", "added_tax": "0", "noi_tested": "100000",
               "allowed_dscr": allowed, "allowed_ltv": None, "value": None, "allowed": allowed,
               "binding": "dscr", "covers_up_to_rate_pct": 7.0, "noi_from": "year_after"}
        if replaced is not None:
            out["replaced"] = {"loan_month": 120, "rate_pct": 6.5, "amort_years": 30, **replaced}
        return out

    a = part("1000000", "1200000", {"new_loan": "1000000", "paid_down": "0", "cost": "10000"})
    b = part("3000000", "2500000", {"new_loan": "2500000", "paid_down": "500000", "cost": "25000"})
    pooled = issue_summary._issue_refi([a, b])
    assert pooled["replaced"] == {"loan_month": 120, "rate_pct": 6.5, "amort_years": 30,
                                  "new_loan": "3500000", "paid_down": "500000", "cost": "35000"}
    assert (pooled["balance"], pooled["allowed"], pooled["shortfall"]) == ("4000000", "3700000", "300000")
    assert a["replaced"]["new_loan"] == "1000000"          # the properties' own records are untouched
    assert "replaced" not in issue_summary._issue_refi([a, part("3000000", "2500000", None)])


def test_a_loan_that_converts_on_each_property_is_added_up_for_the_issue():
    """FOLLOWUPS 285 area 10: each property's share is tested (and paid down)
    on its own answer; the issue shows their sum."""
    def part(balance: str, allowed: str, noi: str, payment: str, paid_down: str | None, month: int = 24) -> dict:
        short = max(0, int(balance) - int(allowed))
        out = {"loan_month": month, "balance": balance, "noi": noi, "payment_annual": payment,
               "coverage": 1.0, "dscr_min": 1.25, "allowed_dscr": allowed, "allowed_ltv": None,
               "value": None, "allowed": allowed, "shortfall": str(short), "passes": short == 0,
               "binding": "dscr", "noi_from": "year_after"}
        if paid_down is not None:
            out["paid_down"] = paid_down
        return out

    a = part("1000000", "1200000", "100000", "70000", None)
    b = part("3000000", "2500000", "200000", "210000", "500000")
    pooled = issue_summary._issue_conversion([a, b])
    assert (pooled["balance"], pooled["allowed"], pooled["noi"]) == ("4000000", "3700000", "300000")
    # Each share stands on its own test: the spare room on one does not cover the other.
    assert pooled["shortfall"] == "500000" and pooled["passes"] is False and pooled["paid_down"] == "500000"
    assert pooled["coverage"] == 1.07 and pooled["loan_month"] == 24
    assert "paid_down" not in a                                    # the properties' own records are untouched
    fine = issue_summary._issue_conversion([a, part("3000000", "3100000", "200000", "210000", None)])
    assert fine["passes"] is True and fine["shortfall"] == "0" and "paid_down" not in fine
    # Properties that convert in different months have no one answer; nor does a missing one.
    assert issue_summary._issue_conversion([a, part("3000000", "2500000", "200000", "210000", None, month=30)]) is None
    assert issue_summary._issue_conversion([a, None]) is None
