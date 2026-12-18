"""Occupancy and other income worked out from the OM (Steph 12-16, Walnut Apartments)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services import om_checks
from app.services.om_derived import derive
from app.services.om_reader import OmField, OmLine

pytestmark = pytest.mark.unit


def _s(path, value, printed=None, page=10, boxes=None):
    return SimpleNamespace(field_path=path, suggested_value=value, printed_value=printed or value,
                           source_state="boxed", source_task_id="t", source_page=page,
                           source_quote="", source_boxes=boxes or [{"x0": 0.1}])


def _walnut():
    income = [{"label": "2025 Utility Fee Income", "amount": 29663.0, "type": "other"},
              {"label": "2025 Actual Fee Income", "amount": 3177.0, "type": "other"}]
    return [_s("gross_rent", "372540", "$372,540"), _s("vacancy_loss", "18627", "-$18,627"),
            _s("effective_gross_income", "386753", "$386,753"),
            *[_s(f"om_income_{i}", json.dumps(v)) for i, v in enumerate(income, 1)]]


def test_walnut_gets_its_other_income_and_occupancy():
    got = {d["field_path"]: d for d in derive(_walnut())}
    assert got["other_income"]["suggested_value"] == "32840"
    assert got["other_income"]["printed_value"] == "= $29,663 + $3,177"
    assert len(got["other_income"]["source_boxes"]) == 2  # both lines boxed on page 10
    assert got["occupancy"]["suggested_value"] == "95"
    assert "5% vacancy ($18,627 of $372,540 rent)" in got["occupancy"]["printed_value"]


def test_only_blank_fields_are_filled():
    rows = [*_walnut(), _s("other_income", "17477", "$17,477"), _s("occupancy", "100", "100%")]
    assert derive(rows) == []
    pct = [_s("vacancy_loss", "5", "5.0%"), _s("occupancy", None)]
    assert derive(pct)[0]["suggested_value"] == "95"
    assert derive([_s("vacancy_loss", "18627", "-$18,627")]) == []  # no rent to divide by


def test_rent_and_other_income_less_vacancy_ties_to_egi():
    fields = [OmField(key=k, printed=p) for k, p in (
        ("gross_rent", "$372,540"), ("vacancy_loss", "-$18,627"), ("effective_gross_income", "$386,753"),
        ("operating_expenses", "$173,098"), ("noi", "$213,655"))]
    lines = [OmLine(kind="income", parts=["Utility", "$29,663"]), OmLine(kind="income", parts=["Fees", "$3,177"])]
    egi = {c.key: c for c in om_checks.run_checks(fields, lines)}["egi"]
    assert egi.outcome == "ties" and "plus other income $32,840 less vacancy $18,627" in egi.detail
    short = {c.key: c for c in om_checks.run_checks(fields, lines[:1])}["egi"]
    assert short.outcome == "off" and "($3,177 apart)" in short.detail


def test_vacancy_taken_on_rent_and_other_income_is_found():
    """The Drake: 5% of $236,309 (rent $216,000 plus other income), not of rent alone."""
    rows = [_s("gross_rent", "216000"), _s("vacancy_loss", "11815", "($11,815)"),
            _s("om_income_1", json.dumps({"label": "Utility", "amount": 12554.0, "type": "other"})),
            _s("om_income_2", json.dumps({"label": "Misc.", "amount": 7755.0, "type": "other"}))]
    occ = {d["field_path"]: d for d in derive(rows)}["occupancy"]
    assert occ["suggested_value"] == "95"
    assert "of $236,309 rent and other income" in occ["printed_value"]

