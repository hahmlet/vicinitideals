"""One loan over several properties: each property's results, and the issue's.

A deal with several properties under one set of loans sizes and tests each
shared loan once per property (``compute_cash_flows`` loops the properties).
Every pass writes the same result keys on the loan, so until Dec 2026 only
the last property's survived. This module keeps each property's results and
builds the view of the whole issue (FOLLOWUPS 285, outline area 11).

Written on a loan attached to two or more computed properties:

    source["results_by_project"] = {project_id: {"name": ..., "amount": ...,
                                    <the engine's result keys for that property>}}
    source["issue_summary"]      = {"properties": [...], "amount", "noi", "value"}

and the loan's own result keys become the issue's: the sizing figures and
the year-by-year coverage are the properties' added up, the whole-stack
checks are run again on the added-up loans, NOI and value, and the
refinance test compares the added-up balance with the added-up new loan.
The lender's-NOI bridge added up sits inside ``issue_summary`` (the loan's
own ``underwriting_noi`` is read by the engine while sizing, so it is left
as the last pass wrote it).
The loan is the sum of what each property's own tests allow, so the issue's
sizing rows show what each test allows across the issue; which test set
each property's share is in the by-property list.

Pure: no database, no engine imports beyond the stack checks. A loan on one
property gets neither key and nothing here runs.
"""
from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation
from typing import Any

from app.engines.stack_tests import StackLoan, StackTests, run_stack_tests

ZERO = Decimal("0")

#: The engine's result keys kept for each property.
RESULT_KEYS: tuple[str, ...] = (
    "binding_constraint", "sizing_summary", "underwriting_noi", "coverage_by_year",
    "dscr_binding_year", "refi_test_result", "stack_test_result", "loan_cost", "fund_cap_excess",
    "conversion_result",
)
BY_PROJECT_KEY = "results_by_project"
SUMMARY_KEY = "issue_summary"
#: A binding label for the issue when the properties' own differ.
BY_PROPERTY = "by_property"


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _whole(value: Decimal) -> str:
    return str(value.quantize(Decimal("1")))


def _added(values: list[Any]) -> str | None:
    """Whole-dollar sum; None when any part is missing (a missing part is
    "no limit" or "not measured", never zero)."""
    parts = [_dec(v) for v in values]
    if not parts or any(p is None for p in parts):
        return None
    return _whole(sum(parts, ZERO))


def _same(values: list[Any], otherwise: Any) -> Any:
    return values[0] if values and all(v == values[0] for v in values) else otherwise


def capture(source: dict | None, name: str) -> dict:
    """One property's results as the engine has just written them on the loan."""
    src = source or {}
    out: dict = {"name": name, "amount": _whole(_dec(src.get("amount")) or ZERO)}
    for key in RESULT_KEYS:
        if src.get(key) is not None:
            out[key] = copy.deepcopy(src[key])
    return out


def _property_row(project_id: str, res: dict, total: Decimal) -> dict:
    sizing = res.get("sizing_summary") if isinstance(res.get("sizing_summary"), dict) else {}
    stack = res.get("stack_test_result") if isinstance(res.get("stack_test_result"), dict) else {}
    amount = _dec(res.get("amount")) or ZERO
    return {
        "project_id": project_id,
        "name": res.get("name") or "Property",
        "amount": _whole(amount),
        "share_pct": float((amount * 100 / total).quantize(Decimal("0.01"))) if total > ZERO else None,
        "binding": sizing.get("binding") or res.get("binding_constraint"),
        "gap_fill": sizing.get("gap_fill"), "dscr": sizing.get("dscr"), "ltv": sizing.get("ltv"),
        "noi": sizing.get("noi") or stack.get("noi"),
        "value": sizing.get("value") or stack.get("value"),
        "value_basis": sizing.get("value_basis") or stack.get("value_basis"),
    }


def _issue_sizing(parts: list[dict | None]) -> dict | None:
    if not parts or any(not isinstance(p, dict) for p in parts):
        return None
    out = dict(parts[0])
    for key in ("gap_fill", "dscr", "ltv", "noi", "value"):
        out[key] = _added([p.get(key) for p in parts])
    out["binding"] = _same([p.get("binding") for p in parts], BY_PROPERTY)
    out["value_basis"] = _same([p.get("value_basis") for p in parts], parts[0].get("value_basis"))
    return out


def _issue_coverage(parts: list[list | None]) -> list[dict] | None:
    if not parts or any(not isinstance(p, list) or not p for p in parts):
        return None
    rows = []
    for year in zip(*parts):
        noi = sum(((_dec(r.get("noi")) or ZERO) for r in year), ZERO)
        ds = sum(((_dec(r.get("debt_service")) or ZERO) for r in year), ZERO)
        rows.append({
            "year": year[0].get("year"), "noi": _whole(noi), "debt_service": _whole(ds),
            "dscr": str((noi / ds).quantize(Decimal("0.0001"))) if ds > ZERO else None,
            "tested": any(r.get("tested") for r in year),
        })
    return rows


def _issue_refi(parts: list[dict | None]) -> dict | None:
    if not parts or any(not isinstance(p, dict) for p in parts):
        return None
    out = dict(parts[0])
    for key in ("balance", "noi", "added_tax", "noi_tested", "allowed_dscr", "allowed_ltv", "value", "allowed"):
        out[key] = _added([p.get(key) for p in parts])
    balance, allowed = _dec(out.get("balance")), _dec(out.get("allowed"))
    if balance is None or allowed is None:
        return None
    short = max(ZERO, balance - allowed)
    out["shortfall"] = _whole(short)
    out["passes"] = short == ZERO
    out["binding"] = _same([p.get("binding") for p in parts], BY_PROPERTY)
    rates = [p.get("covers_up_to_rate_pct") for p in parts]
    out["covers_up_to_rate_pct"] = None if any(r is None for r in rates) else min(rates)
    out["noi_from"] = _same([p.get("noi_from") for p in parts], "last_projected_year")
    # The loan replaced on that date: each property's share is replaced on
    # its own answer, so the issue's record is their sum.
    replaced = [p.get("replaced") for p in parts]
    out.pop("replaced", None)
    if all(isinstance(r, dict) for r in replaced):
        rep = dict(replaced[0])
        for key in ("new_loan", "paid_down", "cost"):
            rep[key] = _added([r.get(key) for r in replaced])
        if None not in (rep["new_loan"], rep["paid_down"], rep["cost"]):
            out["replaced"] = rep
    return out


def _issue_conversion(parts: list[dict | None]) -> dict | None:
    """The conversion test for the issue: each property's share is tested
    (and paid down) on its own answer, so the issue's record is their sum.
    None unless every property converts in the same loan month."""
    if not parts or any(not isinstance(p, dict) for p in parts):
        return None
    if _same([p.get("loan_month") for p in parts], None) is None:
        return None
    out = dict(parts[0])
    for key in ("balance", "noi", "payment_annual", "allowed_dscr", "allowed_ltv", "value", "allowed"):
        out[key] = _added([p.get(key) for p in parts])
    balance, allowed = _dec(out.get("balance")), _dec(out.get("allowed"))
    if balance is None or allowed is None:
        return None
    noi, payment = _dec(out.get("noi")), _dec(out.get("payment_annual"))
    out["coverage"] = (
        float((max(ZERO, noi) / payment).quantize(Decimal("0.01")))
        if noi is not None and payment is not None and payment > ZERO else None
    )
    paid = [_dec(p.get("paid_down")) or ZERO for p in parts]
    short = sum((max(ZERO, (_dec(p.get("shortfall")) or ZERO)) for p in parts), ZERO)
    out["shortfall"] = _whole(short)
    out["passes"] = short == ZERO
    out["binding"] = _same([p.get("binding") for p in parts], BY_PROPERTY)
    out["noi_from"] = _same([p.get("noi_from") for p in parts], "last_projected_year")
    out.pop("paid_down", None)
    if sum(paid, ZERO) > ZERO:
        out["paid_down"] = _whole(sum(paid, ZERO))
    return out


def _issue_underwriting(parts: list[dict | None]) -> dict | None:
    """The lender's-NOI bridge added up, for showing only. The loan's own
    ``underwriting_noi`` is left alone: the engine reads it while sizing."""
    if not parts or any(not isinstance(p, dict) for p in parts):
        return None
    rows: dict[str, Decimal] = {}
    for p in parts:
        for row in p.get("rows") or []:
            label = str(row.get("label") or "")
            rows[label] = rows.get(label, ZERO) + (_dec(row.get("amount")) or ZERO)

    def total(key: str) -> float:
        return float(sum(((_dec(p.get(key)) or ZERO) for p in parts), ZERO))

    return {
        "pro_forma_noi": total("pro_forma_noi"),
        "rows": [{"label": label, "amount": float(amount)} for label, amount in rows.items()],
        "underwritten_noi": total("underwritten_noi"),
    }


def _issue_stack(parts: list[dict | None], tests: StackTests | None) -> dict | None:
    if tests is None or not parts or any(not isinstance(p, dict) for p in parts):
        return None
    loans: dict[tuple, StackLoan] = {}
    for p in parts:
        for row in p.get("rows") or []:
            key = (row.get("label"), row.get("role"), row.get("tax_status"))
            was = loans.get(key)
            loans[key] = StackLoan(
                label=str(row.get("label") or "Loan"), role=str(row.get("role") or ""),
                amount=(was.amount if was else ZERO) + (_dec(row.get("amount")) or ZERO),
                annual_payment=(was.annual_payment if was else ZERO) + (_dec(row.get("annual_payment")) or ZERO),
                rate_pct=_dec(row.get("rate_pct")), tax_status=row.get("tax_status"),
            )
    noi = _dec(_added([p.get("noi") for p in parts]))
    if noi is None:
        return None
    return run_stack_tests(
        tests, loans=list(loans.values()), noi=noi,
        value=_dec(_added([p.get("value") for p in parts])),
        value_basis=_same([p.get("value_basis") for p in parts], parts[0].get("value_basis")),
    )


def pool(source: dict | None, by_project: dict[str, dict], *, stack_tests: StackTests | None = None) -> dict:
    """The loan's source with each property's results kept and its own
    result keys turned into the issue's. ``by_project`` maps project id to
    ``capture`` output, in the order the properties were computed."""
    src = dict(source or {})
    results = list(by_project.values())
    total = sum(((_dec(r.get("amount")) or ZERO) for r in results), ZERO)
    rows = [_property_row(pid, r, total) for pid, r in by_project.items()]
    src[BY_PROJECT_KEY] = by_project
    src[SUMMARY_KEY] = {
        "properties": rows,
        "amount": _whole(total),
        "noi": _added([r.get("noi") for r in rows]),
        "value": _added([r.get("value") for r in rows]),
    }
    lender_noi = _issue_underwriting([r.get("underwriting_noi") for r in results])
    if lender_noi is not None:
        src[SUMMARY_KEY]["underwriting_noi"] = lender_noi
    pooled = {
        "sizing_summary": _issue_sizing([r.get("sizing_summary") for r in results]),
        "coverage_by_year": _issue_coverage([r.get("coverage_by_year") for r in results]),
        "refi_test_result": _issue_refi([r.get("refi_test_result") for r in results]),
        "conversion_result": _issue_conversion([r.get("conversion_result") for r in results]),
        "stack_test_result": _issue_stack([r.get("stack_test_result") for r in results], stack_tests),
    }
    for key, value in pooled.items():
        if value is not None:
            src[key] = value
        else:
            src.pop(key, None)
    # A binding year is one property's; each keeps its own in the by-property results.
    years = [r.get("dscr_binding_year") for r in results]
    if _same(years, None) is None:
        src.pop("dscr_binding_year", None)
    return src


def clear(source: dict | None) -> dict | None:
    """The source without the by-property keys, or None when it has neither."""
    if not source or (BY_PROJECT_KEY not in source and SUMMARY_KEY not in source):
        return None
    return {k: v for k, v in source.items() if k not in (BY_PROJECT_KEY, SUMMARY_KEY)}
