"""Investor export: affordable units for a property tax exemption (FOLLOWUPS 273).

The engine caps the affordable units' rent, takes the exempt share off the
property tax and books the RAMP water/sewer credit when the project's toggle
(``OperationalInputs.npl_enabled``) is on. The export must:

- show each unit type's verdict on the Unit Mix sheet, plus a notes block
  (program, applied or not, units, floor-area share and RAMP tier, the
  test-year money, the exemption start, the warnings);
- carry those effects onto the Pro Forma sheets, whose revenue and OpEx rows
  are otherwise formulas grown from the Assumptions inputs, through labelled
  engine-value rows inside the existing total / NOI formula chain.

The Pro Forma is not the engine's calendar-year cash flow by design (Y1 is
"stabilized monthly x 12" grown once a year; see
test_formula_parity_proforma), so the NOI check is: in every year, the
change the toggle makes to the sheet's NOI equals the change it makes to the
engine's annual NOI, within $1. The formulas are evaluated here in Python
(no Excel / LibreOffice needed).
"""
from __future__ import annotations

import re
from decimal import Decimal as D
from io import BytesIO
from typing import Any

import pytest
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engines.cashflow import compute_cash_flows
from app.exporters.investor_export import (
    _period_to_year,
    _stab_year_exact,
    _stabilized_annual,
    _stabilized_periods,
    export_investor_workbook,
)
from app.models.cashflow import CashFlow, OperationalOutputs
from app.models.deal import OperatingExpenseLine
from app.models.project import Project
from tests.conftest import seed_deal_model_with_financials, seed_opportunity, seed_org

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

CAP_LABEL = "Less: Affordable Rent Caps (NPLTE)"
TAX_LABEL = "Less: Property Tax Exemption (NPLTE)"
RAMP_LABEL = "Less: RAMP Water/Sewer Credit"
ADJ_LABELS = (CAP_LABEL, TAX_LABEL, RAMP_LABEL)


# ── A small Excel formula evaluator (the subset the Pro Forma uses) ─────────

_TOKEN_RE = re.compile(
    r"\s*(?:"
    r"(?P<num>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)"
    r"|(?P<str>\"[^\"]*\")"
    r"|(?P<ref>(?:'[^']+'|[A-Za-z_][\w .&]*?)?!?\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?(?![\w(]))"
    r"|(?P<name>[A-Za-z_][\w.]*)"
    r"|(?P<op><>|<=|>=|[-+*/^(),=<>&])"
    r")"
)
_CELL_RE = re.compile(
    r"^(?:(?:'(?P<qs>[^']+)'|(?P<s>[^!']+))!)?\$?(?P<c1>[A-Z]{1,3})\$?(?P<r1>\d+)"
    r"(?::\$?(?P<c2>[A-Z]{1,3})\$?(?P<r2>\d+))?$"
)


class _Evaluator:
    """Evaluates a cell by following its formula: numbers, + - * / ^,
    comparisons, cell refs and ranges (same or other sheet), defined names,
    SUM / IF / IFERROR / MAX / MIN / AND / OR."""

    def __init__(self, wb) -> None:
        self.wb = wb
        self.cache: dict[tuple[str, str], Any] = {}

    def cell(self, sheet: str, coord: str) -> Any:
        key = (sheet, coord)
        if key not in self.cache:
            value = self.wb[sheet][coord].value
            if isinstance(value, str) and value.startswith("="):
                try:
                    value = self._eval(value[1:], sheet)
                except Exception as exc:  # an Excel error value
                    value = exc
            self.cache[key] = value
        return self.cache[key]

    def _eval(self, text: str, sheet: str) -> Any:
        tokens = []
        pos = 0
        while pos < len(text):
            m = _TOKEN_RE.match(text, pos)
            if m is None or m.end() == pos:
                if text[pos:].strip() == "":
                    break
                raise ValueError(f"cannot tokenise {text[pos:]!r}")
            kind = m.lastgroup
            tokens.append((kind, m.group(kind)))
            pos = m.end()
        # Re-entrant: a referenced formula cell is evaluated mid-parse.
        saved = getattr(self, "_toks", None), getattr(self, "_i", 0), getattr(self, "_sheet", None)
        self._toks, self._i, self._sheet = tokens, 0, sheet
        try:
            value = self._compare()
            if self._i != len(tokens):
                raise ValueError(f"trailing tokens in {text!r}")
        finally:
            self._toks, self._i, self._sheet = saved
        return value

    # recursive descent: compare > add > mul > pow > unary > atom
    def _peek(self):
        return self._toks[self._i] if self._i < len(self._toks) else (None, None)

    def _take(self):
        tok = self._toks[self._i]
        self._i += 1
        return tok

    def _compare(self):
        left = self._add()
        while self._peek()[1] in ("=", "<>", "<", ">", "<=", ">="):
            op = self._take()[1]
            right = self._add()
            a, b = _num(left), _num(right)
            left = {"=": a == b, "<>": a != b, "<": a < b, ">": a > b,
                    "<=": a <= b, ">=": a >= b}[op]
        return left

    def _add(self):
        left = self._mul()
        while self._peek()[1] in ("+", "-"):
            op = self._take()[1]
            right = self._mul()
            left = _num(left) + _num(right) if op == "+" else _num(left) - _num(right)
        return left

    def _mul(self):
        left = self._pow()
        while self._peek()[1] in ("*", "/"):
            op = self._take()[1]
            right = self._pow()
            left = _num(left) * _num(right) if op == "*" else _num(left) / _num(right)
        return left

    def _pow(self):
        left = self._unary()
        while self._peek()[1] == "^":
            self._take()
            left = _num(left) ** _num(self._unary())
        return left

    def _unary(self):
        if self._peek()[1] in ("-", "+"):
            op = self._take()[1]
            value = _num(self._unary())
            return -value if op == "-" else value
        return self._atom()

    def _atom(self):
        kind, text = self._take()
        if kind == "num":
            return float(text)
        if kind == "str":
            return text[1:-1]
        if text == "(":
            value = self._compare()
            assert self._take()[1] == ")"
            return value
        if kind == "ref":
            return self._ref(text)
        if kind == "name":
            if self._peek()[1] == "(":
                return self._call(text.upper())
            if text.upper() in ("TRUE", "FALSE"):
                return text.upper() == "TRUE"
            return self._name(text)
        raise ValueError(f"unexpected token {text!r}")

    def _args_raw(self) -> list[tuple[int, int]]:
        """Token spans of each argument (evaluated lazily for IFERROR / IF)."""
        assert self._take()[1] == "("
        spans, depth, start = [], 0, self._i
        while True:
            _kind, text = self._take()
            if text == "(":
                depth += 1
            elif text == ")":
                if depth == 0:
                    if self._i - 1 > start:
                        spans.append((start, self._i - 1))
                    return spans
                depth -= 1
            elif text == "," and depth == 0:
                spans.append((start, self._i - 1))
                start = self._i

    def _eval_span(self, span: tuple[int, int]) -> Any:
        saved = (self._toks, self._i)
        self._toks, self._i = self._toks[: span[1]], span[0]
        try:
            value = self._compare()
        finally:
            self._toks, self._i = saved
        return value

    def _call(self, fn: str):
        spans = self._args_raw()
        if fn == "IFERROR":
            try:
                value = self._eval_span(spans[0])
                if isinstance(value, Exception):
                    raise value
                return value
            except Exception:
                return self._eval_span(spans[1])
        if fn == "IF":
            cond = self._eval_span(spans[0])
            if cond:
                return self._eval_span(spans[1])
            return self._eval_span(spans[2]) if len(spans) > 2 else False
        values: list[Any] = []
        for span in spans:
            v = self._eval_span(span)
            values.extend(v if isinstance(v, list) else [v])
        nums = [_num(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if fn == "SUM":
            return sum(nums)
        if fn == "MAX":
            return max(nums) if nums else 0.0
        if fn == "MIN":
            return min(nums) if nums else 0.0
        if fn == "AND":
            return all(values)
        if fn == "OR":
            return any(values)
        raise ValueError(f"unsupported function {fn}")

    def _ref(self, text: str):
        m = _CELL_RE.match(text)
        assert m is not None, text
        sheet = m.group("qs") or m.group("s") or self._sheet
        c1, r1 = column_index_from_string(m.group("c1")), int(m.group("r1"))
        if m.group("c2") is None:
            return self._value(sheet, f"{get_column_letter(c1)}{r1}")
        c2, r2 = column_index_from_string(m.group("c2")), int(m.group("r2"))
        return [
            self._value(sheet, f"{get_column_letter(c)}{r}")
            for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)
        ]

    def _name(self, name: str):
        dn = self.wb.defined_names.get(name)
        if dn is None:
            raise NameError(name)
        (sheet, coord), *_ = list(dn.destinations)
        return self._ref(f"'{sheet}'!{coord.replace('$', '')}")

    def _value(self, sheet: str, coord: str) -> Any:
        value = self.cell(sheet, coord)
        if isinstance(value, Exception):
            raise value
        return value


def _num(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    raise TypeError(f"not a number: {value!r}")


# ── Seed ────────────────────────────────────────────────────────────────────


async def _seed(session: AsyncSession):
    """The engine test's deal (tests/engines/test_affordable_units.py):
    8 x 1BR at $1,600 (above the 1BR limit, so a cut), a $60k Real Estate
    Taxes line; plus water/sewer so the RAMP credit applies. The legacy
    OperationalInputs OpEx scalars are zeroed, as in the Pro Forma parity
    tests: the Pro Forma reads only OperatingExpenseLine rows."""
    org, user = await seed_org(session)
    opp = await seed_opportunity(session, org, user, name="Affordable export")
    dm, inputs, stream, _opex = await seed_deal_model_with_financials(session, opp, user)
    project = (await session.execute(
        select(Project).where(Project.scenario_id == dm.id))).scalar_one()
    project.unit_mix = [{"id": "u1", "label": "1BR Units", "beds": 1, "avg_sqft": 650,
                         "unit_count": 8, "market_rent_per_unit": 1450}]
    stream.amount_per_unit_monthly = D("1600")
    inputs.property_tax_annual = D("0")
    inputs.insurance_annual = D("0")
    inputs.opex_per_unit_annual = D("0")
    inputs.mgmt_fee_pct = D("0")
    inputs.npl_water_annual = D("6000")
    inputs.npl_sewer_annual = D("9000")
    session.add(OperatingExpenseLine(
        project_id=project.id, label="Real Estate Taxes", annual_amount=D("60000"),
        escalation_rate_pct_annual=D("3"), active_in_phases=["lease_up", "stabilized", "exit"]))
    await session.flush()
    return dm.id, inputs


async def _compute(session: AsyncSession, dm_id) -> tuple[dict, dict[int, D], set[int], dict[int, D]]:
    """(analysis, engine NOI by year, years with 12 rent-earning months,
    engine NOI by stabilized year -- the Underwriting Pro Forma's basis)."""
    await compute_cash_flows(dm_id, session)
    await session.commit()
    out = (await session.execute(select(OperationalOutputs).where(
        OperationalOutputs.scenario_id == dm_id))).scalar_one()
    noi: dict[int, D] = {}
    months: dict[int, int] = {}
    by_project: dict = {}
    for cf in (await session.execute(
            select(CashFlow).where(CashFlow.scenario_id == dm_id))).scalars():
        y = _period_to_year(cf.period)
        noi[y] = noi.get(y, D(0)) + D(str(cf.noi or 0))
        if (cf.gross_revenue or 0) > 0:
            months[y] = months.get(y, 0) + 1
        by_project.setdefault(cf.project_id, []).append(cf)
    # Only years the deal is still stabilized in (the last column is the
    # year after the sale, which the engine does not run).
    periods = _stabilized_periods(by_project)
    stab = {
        y: v["noi"] for y, v in _stabilized_annual(by_project, list(range(0, 11))).items()
        if y and all(_stab_year_exact(p, y) for p in periods.values())
    }
    return out.affordable_analysis, noi, {y for y, n in months.items() if n == 12}, stab


@pytest.fixture
async def both_ways(session: AsyncSession):
    """{toggle: (analysis, engine NOI by year, workbook bytes by profile,
    full operating years, engine NOI by stabilized year)}, computed with the
    toggle off and then on."""
    dm_id, inputs = await _seed(session)
    runs = {}
    for enabled in (False, True):
        inputs.npl_enabled = enabled
        await session.flush()
        analysis, noi, full_years, stab_noi = await _compute(session, dm_id)
        books = {
            profile: await export_investor_workbook(dm_id, session, profile=profile)
            for profile in ("internal", "proforma")
        }
        runs[enabled] = (analysis, noi, books, full_years, stab_noi)
    return runs


# ── Sheet helpers ───────────────────────────────────────────────────────────


def _rows_by_label(ws, col: int) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=col).value
        if isinstance(v, str):
            out.setdefault(v.strip(), r)
    return out


def _year_cols(ws, header_row: int) -> dict[int, int]:
    out = {}
    for c in range(1, ws.max_column + 1):
        v = ws.cell(row=header_row, column=c).value
        m = re.fullmatch(r"(?:Stabilized )?Y(\d+)", v) if isinstance(v, str) else None
        if m:
            out[int(m.group(1))] = c
    return out


def _sheet_noi(blob: bytes, sheet: str, label_col: int, noi_label: str,
               header_row: int) -> tuple[dict[int, float], dict[str, int], Any]:
    wb = load_workbook(BytesIO(blob))
    ws = wb[sheet]
    rows = _rows_by_label(ws, label_col)
    ev = _Evaluator(wb)
    noi = {
        y: _num(ev.cell(sheet, f"{get_column_letter(c)}{rows[noi_label]}"))
        for y, c in _year_cols(ws, header_row).items()
    }
    return noi, rows, ws


def _all_text(ws) -> set[str]:
    return {
        c.value.strip() for row in ws.iter_rows() for c in row
        if isinstance(c.value, str)
    }


# ── Tests ───────────────────────────────────────────────────────────────────


async def test_unit_mix_shows_each_types_verdict_and_the_notes(both_ways) -> None:
    for enabled in (False, True):
        analysis, _noi, books, _full, _stab = both_ways[enabled]
        assert analysis is not None and analysis["applied"] is enabled
        ws = load_workbook(BytesIO(books["internal"]))["Unit Mix"]
        assert ws.cell(row=2, column=13).value == "Affordable (tax exemption)"
        rows = _rows_by_label(ws, 1)
        note = ws.cell(row=rows["1BR Units"], column=13).value
        assert note == analysis["types"][0]["note"]
        assert note.startswith("Affordable: rent capped at $")

        title_row = rows["Affordable units — property tax exemption"]
        assert title_row > rows["Total — Main Project"]
        notes = [
            ws.cell(row=r, column=1).value
            for r in range(title_row + 1, ws.max_row + 1)
            if ws.cell(row=r, column=1).value
        ]
        assert notes[0] == f"Program: {analysis['rule_name']}"
        if enabled:
            assert notes[1].startswith("Applied to this pro forma")
        else:
            assert notes[1].startswith("Not applied (suggestion only)")
        assert "Affordable units: 8 of 8" in notes
        assert "Low-income share of floor area: 100.0% (RAMP tier A)" in notes
        money = next(n for n in notes if n.startswith("Test year: annual gain"))
        assert f"${analysis['tax_saved']:,.0f}" in money
        assert f"${analysis['ramp_credit']:,.0f}" in money
        assert f"${analysis['rent_given_up']:,.0f}" in money
        assert any(n.startswith("Exemption starts: ") for n in notes)
        for warning in analysis["warnings"]:
            assert f"• {warning}" in notes


async def test_uw_pro_forma_carries_the_engine_effects_each_year(both_ways) -> None:
    sheet = "Underwriting Pro Forma"
    noi_off, rows_off, ws_off = _sheet_noi(
        both_ways[False][2]["internal"], sheet, 2, "NOI", 2)
    noi_on, rows_on, ws_on = _sheet_noi(
        both_ways[True][2]["internal"], sheet, 2, "NOI", 2)

    # Toggle off: no adjustment rows; the totals are plain bullet SUMs.
    assert not set(ADJ_LABELS) & _all_text(ws_off)
    # Toggle on: all three rows, inside the Gross Revenue / OpEx SUM ranges.
    for label in ADJ_LABELS:
        assert label in rows_on, label
    y1 = get_column_letter(_year_cols(ws_on, 2)[1])
    gr = ws_on[f"{y1}{rows_on['Gross Revenue']}"].value
    opex = ws_on[f"{y1}{rows_on['Operating Expenses']}"].value
    lo, hi = map(int, re.fullmatch(rf"=SUM\({y1}(\d+):{y1}(\d+)\)", gr).groups())
    assert lo <= rows_on[CAP_LABEL] <= hi
    lo, hi = map(int, re.fullmatch(rf"=SUM\({y1}(\d+):{y1}(\d+)\)", opex).groups())
    assert lo <= rows_on[TAX_LABEL] <= hi and lo <= rows_on[RAMP_LABEL] <= hi
    # Each adjustment row reduces its total in a year the exemption runs
    # (stabilized Y1 can fall before the exemption starts).
    running = [
        get_column_letter(c) for y, c in _year_cols(ws_on, 2).items()
        if y and (ws_on.cell(rows_on[TAX_LABEL], c).value or 0) < 0
    ]
    assert running, "the exemption should run in some stabilized year"
    for label in (TAX_LABEL, RAMP_LABEL, CAP_LABEL):
        assert ws_on[f"{running[0]}{rows_on[label]}"].value < 0, label

    # The Underwriting Pro Forma is on the stabilized-year basis (Steph
    # 12-21): compare with the engine's stabilized years, not its calendar.
    eng_off, eng_on = both_ways[False][4], both_ways[True][4]
    assert noi_on.keys() == noi_off.keys()
    moved = False
    for year in noi_on:
        if year not in eng_on:
            continue
        sheet_delta = noi_on[year] - noi_off[year]
        engine_delta = float(eng_on.get(year, D(0)) - eng_off.get(year, D(0)))
        assert abs(sheet_delta - engine_delta) < 1.0, (
            f"Y{year}: the toggle moves the Pro Forma NOI by {sheet_delta:,.2f} "
            f"but the engine's by {engine_delta:,.2f}"
        )
        moved = moved or abs(engine_delta) > 1000
    # And the absolute NOI is the engine's stabilized year.
    assert len(eng_on.keys() & noi_on.keys()) >= 2
    for year in eng_on.keys() & noi_on.keys():
        if year:
            engine = float(eng_on[year])
            assert abs(noi_on[year] - engine) < 1.0, (year, noi_on[year], engine)
    assert moved, "the toggle should move NOI materially in this seed"


async def test_proforma_profile_sheet_carries_the_engine_effects_each_year(both_ways) -> None:
    sheet = "Pro Forma"
    noi_off, rows_off, ws_off = _sheet_noi(
        both_ways[False][2]["proforma"], sheet, 1, "NOI (Net Operating Income)", 2)
    noi_on, rows_on, ws_on = _sheet_noi(
        both_ways[True][2]["proforma"], sheet, 1, "NOI (Net Operating Income)", 2)

    assert not set(ADJ_LABELS) & _all_text(ws_off)
    assert "Gross Revenue (before affordable rent caps)" not in rows_off
    for label in ADJ_LABELS:
        assert label in rows_on, label
    for label in ("Gross Revenue (before affordable rent caps)",
                  "Operating Expenses (before tax exemption)"):
        assert label in rows_on, label
    y2 = get_column_letter(_year_cols(ws_on, 2)[2])
    gr = ws_on[f"{y2}{rows_on['Gross Revenue']}"].value
    assert gr == (f"={y2}{rows_on['Gross Revenue (before affordable rent caps)']}"
                  f"+{y2}{rows_on[CAP_LABEL]}")
    opex = ws_on[f"{y2}{rows_on['Operating Expenses (OpEx)']}"].value
    assert opex == (f"={y2}{rows_on['Operating Expenses (before tax exemption)']}"
                    f"+{y2}{rows_on[TAX_LABEL]}+{y2}{rows_on[RAMP_LABEL]}")

    eng_off, eng_on = both_ways[False][1], both_ways[True][1]
    for year in noi_on:
        sheet_delta = noi_on[year] - noi_off[year]
        engine_delta = float(eng_on.get(year, D(0)) - eng_off.get(year, D(0)))
        assert abs(sheet_delta - engine_delta) < 1.0, (
            f"Y{year}: Pro Forma NOI moves {sheet_delta:,.2f}, engine {engine_delta:,.2f}"
        )
    # Y0 and Y1 are engine values on this sheet: equal to the engine's NOI.
    for year in (0, 1):
        assert abs(noi_on[year] - float(eng_on.get(year, D(0)))) < 1.0, year
