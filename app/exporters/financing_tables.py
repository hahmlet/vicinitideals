"""The financing tables as one workbook sheet (FOLLOWUPS 285, the outline's
"Excel export of the bond tables").

Everything here is a table the engines already computed and stored at the
last Calculate; the sheet copies the stored figures as plain numbers (no
formulas) and changes no arithmetic:

* the loans: amount, share of all debt, rate, how each is paid, its
  reserve fund;
* a junior loan's bond rules (FOLLOWUPS 401): the deposit ahead of it, the
  fees behind it and what each was paid, its target paydown, a current-pay
  rate, overdue interest, redemption from surplus, the reserves it holds;
  a fee paid from the owner's part or growing each January 1, and reserve
  earnings counted in the senior coverage (FOLLOWUPS 405b);
* how a loan with its lender's own tests was sized: the lender's NOI, what
  each test allows, which one binds;
* coverage by loan year for a loan tested every year;
* a shared loan by property;
* the limits across all the loans, and the refinance check;
* where each year's cash goes, with coverage each year for all the debt;
* what the sponsor's side receives;
* each property's replacement reserve account.

The sheet is added only to a deal that has one of these (``has_tables``),
so every other deal's workbook is what it was.

Entity relationships: reads ``CapitalModule.source`` result keys,
``OperationalOutputs.yearly_cash`` / ``sponsor_earnings`` /
``replacement_reserve_account`` and the engine's reserve fund Use lines from
the export context built by ``investor_export._load_all``.
"""
from __future__ import annotations

from typing import Any

from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from app.engines.reserve_fund import LABEL_SUFFIX as RESERVE_FUND_SUFFIX
from app.engines.reserve_fund import TAX_ESCROW_SUFFIX
from app.exporters._workbook_helpers import (
    ACCOUNTING,
    ALIGN_LEFT,
    ALIGN_RIGHT,
    ALIGN_WRAP,
    FONT_HINT,
    FONT_LABEL,
    FONT_VALUE,
    MULTIPLE,
    freeze_top,
    header_row,
    print_landscape,
    section_label,
    set_widths,
)

SHEET_NAME = "Financing Tables"
_PCT = '0.00"%"'
_BOLD = Font(name="Calibri", size=10, bold=True)
#: Result keys on a loan that only a lender program or a bond structure writes.
_LOAN_RESULT_KEYS = (
    "sizing_summary", "coverage_by_year", "stack_test_result", "refi_test_result", "issue_summary",
    "conversion_result", "tax_check_result", "variable_rate_result",
)
_LOAN_SETTING_KEYS = (
    "leftover_cash", "reserve_fund", "tax_escrow", "annual_fees", "stack_tests", "refi_test", "conversion",
    "variable_rate",
)
_BINDS = {
    "dscr": "Coverage", "ltv": "Loan to value", "gap_fill": "What the costs need",
    "by_property": "Differs by property",
}
_VALUE_BASIS = {
    "cap_rate": "NOI at the cap rate", "appraised": "Appraised value",
    "purchase_price": "Purchase price", "all_costs": "All costs",
}


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _debt(ctx: dict) -> list:
    loans = [
        m for m in ctx.get("capital_modules") or []
        if str(getattr(m, "vehicle_type", "") or "").replace("VehicleType.", "") == "debt"
    ]
    return sorted(loans, key=lambda m: (getattr(m, "stack_position", 0) or 0, m.label or ""))


def _outputs(ctx: dict) -> list:
    return list((ctx.get("outputs") or {}).values())


def _first(ctx: dict, attr: str) -> dict | None:
    """A deal-level table, stored on one of the deal's outputs rows."""
    return next((v for o in _outputs(ctx) if (v := getattr(o, attr, None))), None)


def has_tables(ctx: dict) -> bool:
    """Whether the deal has anything this sheet shows beyond a plain loan."""
    for m in _debt(ctx):
        src = m.source or {}
        if any(src.get(k) for k in _LOAN_RESULT_KEYS + _LOAN_SETTING_KEYS):
            return True
    return bool(_first(ctx, "sponsor_earnings") or _first(ctx, "replacement_reserve_account"))


class _Writer:
    """Writes rows down the sheet, keeping track of where it is."""

    def __init__(self, ws: Worksheet) -> None:
        self.ws = ws
        self.row = 1

    def section(self, text: str, span: int) -> None:
        if self.row > 1:
            self.row += 1
        section_label(self.ws, self.row, text, span_cols=max(span, 2))
        self.row += 1

    def header(self, columns: list[str]) -> None:
        header_row(self.ws, self.row, columns)
        self.row += 1

    def line(self, label: str, values: list[Any], *, fmt: str = ACCOUNTING, bold: bool = False,
             fmts: list[str | None] | None = None, bold_at: int | None = None) -> None:
        """A label and its values. ``fmts`` gives a format per value;
        ``bold_at`` makes one value bold (the lowest year of a coverage row)."""
        cell = self.ws.cell(row=self.row, column=1, value=label)
        cell.font = _BOLD if bold else FONT_LABEL
        cell.alignment = ALIGN_LEFT
        for i, value in enumerate(values):
            c = self.ws.cell(row=self.row, column=2 + i, value="" if value is None else value)
            c.font = _BOLD if bold or bold_at == i else FONT_VALUE
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                c.alignment = ALIGN_RIGHT
                c.number_format = (fmts[i] if fmts and fmts[i] else fmt)
            else:
                c.alignment = ALIGN_LEFT
        self.row += 1

    def note(self, text: str, span: int) -> None:
        cell = self.ws.cell(row=self.row, column=1, value=text)
        cell.font = FONT_HINT
        cell.alignment = ALIGN_WRAP
        self.ws.merge_cells(start_row=self.row, start_column=1, end_row=self.row, end_column=max(span, 2))
        self.ws.row_dimensions[self.row].height = 30
        self.row += 1


def _reserve_funds(ctx: dict, suffix: str = RESERVE_FUND_SUFFIX) -> dict:
    """Each loan's reserve fund (or, with ``suffix``, its tax escrow),
    added up over the properties."""
    out: dict = {}
    for lines in (ctx.get("use_lines") or {}).values():
        for ul in lines:
            if (ul.label or "").endswith(suffix) and ul.source_capital_module_id:
                out[ul.source_capital_module_id] = out.get(ul.source_capital_module_id, 0.0) + (
                    _num(ul.amount) or 0.0)
    return out


def _how_paid(src: dict) -> str:
    terms = src.get("leftover_cash")
    if not isinstance(terms, dict):
        return "Scheduled payments"
    share = _num(terms.get("share_pct"))
    of = "of the cash all the junior loans share" if terms.get("share_of") == "pool" else "of the cash that reaches it"
    what = "interest only" if terms.get("pays") == "interest" else "interest, then principal"
    fund = src.get("reserve_fund")
    if isinstance(fund, dict) and fund.get("pays_interest"):
        what += "; its reserve fund pays the interest first, until it is used up"
    return f"From leftover cash: {share:g}% {of}, {what}" if share is not None else f"From leftover cash, {what}"


def _pct_text(value: Any) -> str:
    n = _num(value)
    return f"{n:g}%" if n is not None else ""


def _junior_rules(w: _Writer, loan: Any) -> None:
    """A leftover-cash loan's bond rules (FOLLOWUPS 401), as set, and
    what the last Calculate paid. The app applies them month by month; the
    Cash Flow sheet carries their result (its reserves row and the loans'
    repayments), not a formula for each rule."""
    from app.engines.equity_flows import fee_after_raw

    src = loan.source or {}
    lc = src.get("leftover_cash")
    if not isinstance(lc, dict):
        return
    rows: list[tuple[str, list[Any], str]] = []
    dep = lc.get("deposit_before")
    if isinstance(dep, dict):
        paid = src.get("leftover_cash_deposit_paid") or {}
        rows.append((f"Taken ahead of it: {dep.get('label') or 'Deposit'}, first year",
                     [_num(dep.get("annual_amount")), f"grows {_pct_text(dep.get('growth_pct') or 0)} a year",
                      "paid in all", _num(paid.get("total"))], ACCOUNTING))
    fees = fee_after_raw(lc)
    record = src.get("leftover_cash_fee_paid") or {}
    by_fee = record.get("by_fee") or ([{"total": record.get("total")}] if len(fees) == 1 else [])
    for k, fee in enumerate(fees):
        total = by_fee[k].get("total") if k < len(by_fee) else None
        what = []
        if _num(fee.get("annual_amount")):
            what.append(f"{_num(fee.get('annual_amount')):,.0f} a year, grows {_pct_text(fee.get('growth_pct') or 0)}")
        if _num(fee.get("revenue_pct")):
            what.append(f"{_pct_text(fee.get('revenue_pct'))} of income")
        if str(fee.get("steps_on") or "") == "calendar_year":
            # FOLLOWUPS 405b: grows each January 1 (from the loan's first month).
            first = src.get("leftover_cash_first_month")
            what.append("grows each January 1" + (f" (first month {first})" if first else
                                                    " (no start date: on the loan's anniversaries)"))
        where = ("Paid from the owner's part, after every junior" if fee.get("from_owner_share")
                 else "Paid behind it")
        rows.append((f"{where} ({k + 1}): {fee.get('label') or 'Fee'}",
                     ["; ".join(what), "paid in all", _num(total)], ACCOUNTING))
    target = lc.get("target_balances")
    if isinstance(target, dict) and target.get("balances"):
        bal = [b for b in (_num(x) for x in target["balances"]) if b is not None]
        every = int(_num(target.get("every_months")) or 6)
        first = int(_num(target.get("first_month")) or every)
        if bal:
            rows.append(("Paid down to a target balance on each payment date",
                         [f"{len(bal)} dates, every {every} months from loan month {first}",
                          "first", bal[0], "last", bal[-1]], ACCOUNTING))
    if _num(lc.get("current_rate_pct")) is not None:
        rows.append(("Cash pays it at most (a year, on principal plus deferred interest)",
                     [_num(lc.get("current_rate_pct")), "the rest builds up at the loan's rate, paid at the sale"],
                     _PCT))
    if _num(lc.get("overdue_spread_pct")):
        rows.append(("Overdue interest bears the loan's rate plus",
                     [_num(lc.get("overdue_spread_pct"))], _PCT))
    if lc.get("redeemed_from_surplus"):
        rows.append(("Paid down from what the share has left once every junior and fee is paid", ["yes"],
                     ACCOUNTING))
    res = lc.get("reserves")
    if isinstance(res, dict) and _num(res.get("amount")):
        amount = _num(res.get("amount")) or 0.0
        rate = _num(res.get("earnings_rate_pct")) or 0.0
        rows.append(("Reserves held with it", [amount, f"earning {rate:g}% a year",
                                                amount * rate / 100,
                                                "handed back at payoff" if res.get("released_at_payoff")
                                                else "not handed back"], ACCOUNTING))
        if res.get("counts_in_senior_coverage") and rate:
            # FOLLOWUPS 405b: the senior loans' coverage counts the earnings.
            rows.append(("Its earnings counted in the senior loans' coverage (a year)",
                         [amount * rate / 100, "added to NOI in each coverage figure; not in a value"],
                         ACCOUNTING))
    if not rows:
        return
    w.section(f"{loan.label}: junior bond rules", 6)
    for label, values, fmt in rows:
        w.line(label, values, fmt=fmt)
    w.note("These rules are applied by the app each month. The Cash Flow sheet shows what they come to (the "
           "reserves' row, the loans' repayments); it has no formula for them.", 6)


def _loans(w: _Writer, ctx: dict) -> None:
    loans = _debt(ctx)
    if not loans:
        return
    funds = _reserve_funds(ctx)
    escrows = _reserve_funds(ctx, TAX_ESCROW_SUFFIX)
    total = sum((_num((m.source or {}).get("amount")) or 0.0) for m in loans)
    w.section("The loans", 8 if escrows else 7)
    w.header(["Loan", "Amount", "Share of all debt", "Rate", "How it is paid", "Tax status", "Its reserve fund"]
             + (["Its tax escrow"] if escrows else []))
    for m in loans:
        src = m.source or {}
        amount = _num(src.get("amount")) or 0.0
        tax = {"taxable": "Taxable", "tax_exempt": "Tax exempt"}.get(str(src.get("tax_status") or ""), "")
        w.line(m.label or "Loan", [
            amount, amount * 100 / total if total else None, _num(src.get("interest_rate_pct")),
            _how_paid(src), tax, funds.get(m.id),
        ] + ([escrows.get(m.id)] if escrows else []),
            fmts=[ACCOUNTING, _PCT, _PCT, None, None, ACCOUNTING] + ([ACCOUNTING] if escrows else []))
    w.line("All debt", [total], bold=True)


def _sizing(w: _Writer, loan: Any) -> None:
    src = loan.source or {}
    s = src.get("sizing_summary")
    if not isinstance(s, dict):
        return
    w.section(f"How {loan.label} was sized", 3)
    bridge = (src.get("issue_summary") or {}).get("underwriting_noi") or src.get("underwriting_noi")
    if isinstance(bridge, dict) and bridge.get("rows"):
        w.line("NOI as the deal has it", [_num(bridge.get("pro_forma_noi"))])
        for r in bridge["rows"]:
            w.line(f"   {r.get('label')}", [_num(r.get("amount"))])
        w.line("NOI the lender uses", [_num(bridge.get("underwritten_noi"))], bold=True)
    else:
        w.line("NOI used", [_num(s.get("noi"))])
    w.line("Minimum coverage", [_num(s.get("dscr_min"))], fmt=MULTIPLE)
    if s.get("test_payment") == "amortizing":
        w.line("Tested on a paying-down payment at", [_num(s.get("test_rate_pct"))], fmt=_PCT)
    w.line("Allowed by coverage", [_num(s.get("dscr"))])
    if s.get("value") is not None:
        w.line(f"Value ({_VALUE_BASIS.get(str(s.get('value_basis')), 'as set')})", [_num(s.get("value"))])
    if s.get("ltv") is not None:
        w.line("Allowed by loan to value", [_num(s.get("ltv"))])
    w.line("What the costs need", [_num(s.get("gap_fill"))])
    w.line("What set the loan", [_BINDS.get(str(s.get("binding")), str(s.get("binding") or ""))], bold=True)
    w.line("The loan", [_num(src.get("amount"))], bold=True)


def _coverage_by_loan_year(w: _Writer, loan: Any) -> None:
    src = loan.source or {}
    rows = src.get("coverage_by_year")
    if not rows:
        return
    w.section(f"{loan.label}: coverage by loan year", 5)
    w.header(["Loan year", "NOI", "Payments", "Coverage", ""])
    binding = src.get("dscr_binding_year")
    for r in rows:
        mark = "binds" if binding == r.get("year") else ("" if r.get("tested") else "not tested")
        w.line(f"Year {r.get('year')}", [_num(r.get("noi")), _num(r.get("debt_service")), _num(r.get("dscr")), mark],
               fmts=[ACCOUNTING, ACCOUNTING, MULTIPLE, None], bold=binding == r.get("year"))


def _by_property(w: _Writer, loan: Any) -> None:
    issue = (loan.source or {}).get("issue_summary")
    rows = issue.get("properties") if isinstance(issue, dict) else None
    if not rows:
        return
    w.section(f"{loan.label}: by property", 6)
    w.header(["Property", "Amount", "Share", "What set it", "NOI", "Value"])
    for r in rows:
        w.line(r.get("name") or "Property", [
            _num(r.get("amount")), _num(r.get("share_pct")), _BINDS.get(str(r.get("binding")), ""),
            _num(r.get("noi")), _num(r.get("value")),
        ], fmts=[ACCOUNTING, _PCT, None, ACCOUNTING, ACCOUNTING])
    w.line("All properties", [_num(issue.get("amount")), None, "", _num(issue.get("noi")), _num(issue.get("value"))],
           fmts=[ACCOUNTING, None, None, ACCOUNTING, ACCOUNTING], bold=True)
    passing = (loan.source or {}).get("pass_extra")
    if isinstance(passing, dict):
        home = next((r.get("name") for r in rows if str(r.get("project_id")) == str(passing.get("from"))), None)
        w.line(
            f"A set amount: {home or 'the property it starts from'} keeps what its costs still need "
            "and the rest is passed to the other properties.", [])


def _verdict(ok: Any) -> str:
    return "" if ok is None else ("Meets it" if ok else "Does not meet it")


def _tax_rules(w: _Writer, loan: Any) -> None:
    t = (loan.source or {}).get("tax_check_result")
    if not isinstance(t, dict):
        return
    w.section("Tax rules for the tax-exempt bonds (warnings; bond counsel decides)", 4)
    w.line("Tax-exempt bond proceeds", [_num(t.get("tax_exempt_proceeds"))])
    w.line("Other money in the deal (taxable loans, equity, grants)", [_num(t.get("other_money"))])
    w.header(["Check", "The deal", "The limit", "", "What it means"])
    for c in t.get("checks") or []:
        w.line(c.get("label") or "", [
            _num(c.get("pct")), _num(c.get("max_pct")),
            "" if c.get("ok") is None else ("Meets it" if c.get("ok") else "Warning"), c.get("note") or "",
        ], fmts=[_PCT, _PCT, None, None])
    for p in t.get("properties") or []:
        w.line(f"   {p.get('property')}", [
            None, None, "" if p.get("ok") is None else ("Meets it" if p.get("ok") else "Warning"), p.get("note") or "",
        ])


def _variable_rate(w: _Writer, loan: Any) -> None:
    t = (loan.source or {}).get("variable_rate_result")
    if not isinstance(t, dict):
        return
    w.section(f"{loan.label}: a variable rate", 3)
    w.line("Index assumed", [_num(t.get("index_pct"))], fmt=_PCT)
    if _num(t.get("spread_pct")):
        w.line("Added to the index", [_num(t.get("spread_pct"))], fmt=_PCT)
    w.line("The loan pays" + (" (held at the cap)" if t.get("at_the_cap") else ""),
           [_num(t.get("pay_rate_pct"))], fmt=_PCT, bold=True)
    if t.get("rates_by_year"):
        w.line("The rate by loan year, from year 1 (the last carries on)",
               [_num(r) for r in t.get("rates_by_year")], fmt=_PCT)
    if t.get("max_rate_pct") is None:
        w.line("Rate cap", ["None: nothing limits the rate"])
        return
    w.line("Rate cap: the index counts no higher than", [_num(t.get("cap_strike_pct"))], fmt=_PCT)
    if t.get("cap_term_years"):
        w.line("One cap lasts (years)", [int(t.get("cap_term_years"))], fmt="0")
    w.line("The most the loan can pay under the cap", [_num(t.get("max_rate_pct"))], fmt=_PCT)
    w.line("A year's extra interest at that rate", [_num(t.get("extra_interest_at_cap"))])
    w.line("The cap costs, at closing", [_num(t.get("cap_cost"))])
    w.line("Set aside each year for the next cap", [_num(t.get("escrow_annual"))])
    if t.get("test_rate_pct") is not None:
        w.line("Rate the lender tested the loan at", [_num(t.get("test_rate_pct"))], fmt=_PCT)
        w.line("The capped rate with the fees the lender counts", [_num(t.get("max_rate_with_fees_pct"))], fmt=_PCT)
        w.line("Result", ["The lender's test covers the cap" if t.get("test_covers_cap")
                          else "The lender's test does not cover the cap"], bold=True)


def _limits(w: _Writer, loan: Any) -> None:
    t = (loan.source or {}).get("stack_test_result")
    if not isinstance(t, dict):
        return
    w.section(f"Limits across all the loans (set by {loan.label})", 4)
    w.header(["Check", "The deal", "The limit", ""])
    if t.get("taxable_share_max_pct") is not None:
        w.line("Taxable share of this lender's financing",
               [_num(t.get("taxable_share_pct")), _num(t.get("taxable_share_max_pct")), _verdict(t.get("taxable_ok"))],
               fmts=[_PCT, _PCT, None])
    if t.get("combined_dscr_min") is not None:
        w.line("Coverage on every loan with scheduled payments",
               [_num(t.get("combined_dscr")), _num(t.get("combined_dscr_min")), _verdict(t.get("dscr_ok"))],
               fmts=[MULTIPLE, MULTIPLE, None])
    if t.get("combined_ltv_max_pct") is not None:
        w.line("Those loans against the value",
               [_num(t.get("combined_ltv_pct")), _num(t.get("combined_ltv_max_pct")), _verdict(t.get("ltv_ok"))],
               fmts=[_PCT, _PCT, None])
    if t.get("all_debt_ltv_pct") is not None:
        w.line("All debt against the value (shown, not tested)", [_num(t.get("all_debt_ltv_pct"))], fmt=_PCT)


def _refinance(w: _Writer, loan: Any) -> None:
    t = (loan.source or {}).get("refi_test_result")
    if not isinstance(t, dict):
        return
    w.section(f"{loan.label}: could it be refinanced in year {t.get('year')}?", 3)
    w.line("Balance still owed then", [_num(t.get("balance"))])
    w.line("NOI the new lender would test", [_num(t.get("noi_tested"))])
    w.line("At a rate of", [_num(t.get("rate_pct"))], fmt=_PCT)
    w.line("A new loan could be", [_num(t.get("allowed"))])
    w.line("Short by", [_num(t.get("shortfall"))])
    w.line("Result", ["It could be refinanced" if t.get("passes") else "It could not be refinanced in full"], bold=True)
    if t.get("covers_up_to_rate_pct") is not None:
        w.line("It would still work up to a rate of", [_num(t.get("covers_up_to_rate_pct"))], fmt=_PCT)
    rep = t.get("replaced")
    if isinstance(rep, dict):
        w.line("In the cash flow the loan is replaced that year by a new loan of", [_num(rep.get("new_loan"))], bold=True)
        w.line("Paid down in cash when it is replaced", [_num(rep.get("paid_down"))])
        w.line("Cost of the new loan", [_num(rep.get("cost"))])


def _conversion(w: _Writer, loan: Any) -> None:
    t = (loan.source or {}).get("conversion_result")
    if not isinstance(t, dict):
        return
    w.section(f"{loan.label}: does it convert in full (loan month {int(t.get('loan_month') or 0) + 1})?", 3)
    w.line("Owed when it converts", [_num(t.get("balance"))])
    w.line("NOI in the twelve months after", [_num(t.get("noi"))])
    w.line("A year of its payments as the lender counts them", [_num(t.get("payment_annual"))])
    if t.get("coverage") is not None:
        w.line("Coverage", [_num(t.get("coverage"))], fmt=MULTIPLE)
    w.line("The lender allows a loan of", [_num(t.get("allowed"))])
    w.line("Short by", [_num(t.get("shortfall"))])
    w.line("Result", ["It converts in full" if t.get("passes") else "It is too large to convert in full"], bold=True)
    if _num(t.get("paid_down")):
        w.line("Paid down in cash that month, in the cash flow", [_num(t.get("paid_down"))], bold=True)


def _yearly_cash(w: _Writer, table: dict) -> None:
    years = int(table.get("years") or 0)
    span = years + 2
    w.section("Where each year's cash goes", span)
    w.header([""] + [f"Year {y + 1}" for y in range(years)] + ["Total"])

    def nums(values: list) -> list:
        return [_num(v) for v in values]

    for r in table.get("available") or []:
        w.line(r["label"], nums(r["by_year"]) + [_num(r["total"])])
    w.line("Cash to hand out", nums(table.get("hand_out_by_year") or []) + [_num(table.get("hand_out_total"))], bold=True)
    for r in table.get("paid") or []:
        w.line(f"   {r['label']}", nums(r["by_year"]) + [_num(r["total"])])
    if _num(table.get("left_total")):
        w.line("   Not handed out", nums(table.get("left_by_year") or []) + [_num(table.get("left_total"))])
    cov = table.get("coverage")
    if isinstance(cov, dict) and cov.get("rows"):
        w.row += 1
        w.line("Coverage each year: NOI over what the loans are due", [], bold=True)
        w.line("NOI", nums(cov.get("noi_by_year") or []))
        for r in cov["rows"]:
            lowest = r.get("lowest_year")
            w.line(f"   {r['label']}", nums(r["by_year"]), fmt=MULTIPLE,
                   bold_at=lowest - 1 if lowest else None)
        w.note("Coverage: the first row counts the loans with scheduled payments and their yearly fees; each "
               "row after adds the interest one more loan paid from leftover cash is charged. The lowest full "
               "year of each row is in bold.", span)


def _sponsor(w: _Writer, table: dict) -> None:
    years = int(table.get("years") or 0)
    span = years + 3
    w.section("What the sponsor's side receives", span)
    w.header([""] + ["At closing"] + [f"Year {y + 1}" for y in range(years)] + ["Total"])

    def row(label: str, at_close: Any, by_year: list, total: Any, bold: bool = False) -> None:
        w.line(label, [_num(at_close)] + [_num(v) for v in by_year] + [_num(total)], bold=bold)

    for r in table.get("received") or []:
        row(r["label"], r.get("at_close"), r.get("by_year") or [], r.get("total"))
    row("Received", table.get("received_at_close"), table.get("received_by_year") or [],
        table.get("received_total"), bold=True)
    for r in table.get("paid_in") or []:
        row(r["label"], r.get("at_close"), r.get("by_year") or [], r.get("total"))
    row("Put in", table.get("paid_in_at_close"), table.get("paid_in_by_year") or [],
        table.get("paid_in_total"), bold=True)
    w.line("Received less put in", [_num(table.get("net_total"))], bold=True)
    for text in table.get("notes") or []:
        w.note(str(text), span)


def _reserve_accounts(w: _Writer, ctx: dict) -> None:
    names = {p.id: p.name for p in ctx.get("projects") or []}
    for project_id, out in (ctx.get("outputs") or {}).items():
        table = getattr(out, "replacement_reserve_account", None)
        if not isinstance(table, dict) or not table.get("rows"):
            continue
        many = len(names) > 1
        w.section("Replacement reserve account" + (f": {names.get(project_id) or 'Property'}" if many else ""), 6)
        w.header(["Year", "Start", "Paid in", "Spent on capital items", "Paid beyond the reserve", "End"])
        for r in table["rows"]:
            w.line(f"Year {r.get('year')}", [_num(r.get(k)) for k in ("start", "paid_in", "spent", "beyond", "end")])
        w.line("Returned with the sale", [_num(table.get("returned"))], bold=True)
        for item in table.get("items") or []:
            w.line(f"   {item.get('label')} (year {item.get('year')})",
                   [_num(item.get("amount")), "from the reserve", _num(item.get("from_reserve")),
                    "beyond it", _num(item.get("beyond"))],
                   fmts=[ACCOUNTING, None, ACCOUNTING, None, ACCOUNTING])


def build_financing_tables(ws: Worksheet, ctx: dict) -> None:
    """Fill the sheet. Sections with nothing stored are left out."""
    yearly = _first(ctx, "yearly_cash")
    sponsor = _first(ctx, "sponsor_earnings")
    widest = max(int((yearly or {}).get("years") or 0) + 2, int((sponsor or {}).get("years") or 0) + 3, 7)
    set_widths(ws, [46] + [17] * (widest - 1))
    print_landscape(ws)

    w = _Writer(ws)
    ws.cell(row=1, column=1, value="Financing tables, from the last Calculate").font = _BOLD
    w.row = 2
    _loans(w, ctx)
    for loan in _debt(ctx):
        _junior_rules(w, loan)
        _sizing(w, loan)
        _coverage_by_loan_year(w, loan)
        _by_property(w, loan)
        _limits(w, loan)
        _tax_rules(w, loan)
        _refinance(w, loan)
        _variable_rate(w, loan)
        _conversion(w, loan)
    if yearly:
        _yearly_cash(w, yearly)
    if sponsor:
        _sponsor(w, sponsor)
    _reserve_accounts(w, ctx)
    freeze_top(ws, row=2)
