"""Parity helpers for the investor-export formula conversion.

Each commit in the formula-conversion plan
(``docs/feature-plans/investor-excel-formula-conversion.md``) flips
hard-coded cell values to formulas. To prevent silent regressions the
test suite captures a "before" workbook, then after the conversion
captures an "after" workbook and asserts the *computed* values are
unchanged (within tolerance) — only the cell *type* changes
(``value`` → ``formula``).

This module provides the diff primitive used by those tests.

Two distinct workbook readers are needed:

- ``data_only=False`` — returns the cell as-written. For a value cell
  this is the value; for a formula cell this is the formula string
  starting with ``=``. Used to assert formulas were emitted.
- ``data_only=True`` — returns the *cached* computed value openpyxl
  stored when the workbook was last saved by a formula engine
  (Excel / LibreOffice). For workbooks openpyxl wrote without
  recalc the cached values are stale, so the parity helper here
  compares cell-as-written for value cells, and accepts that
  formula cells need a recalc step (provided separately) before they
  can be value-compared.

The helper is intentionally light: workbook iteration + cell coercion +
tolerance comparison. Nothing here knows about specific sheets or
named ranges.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


# Tolerance for numeric comparison. 0.01 absolute covers Decimal/float
# round-trip noise; 1e-6 relative covers very large values like Total
# Project Cost where 0.01 absolute is meaninglessly tight.
ABSOLUTE_TOLERANCE = 0.01
RELATIVE_TOLERANCE = 1e-6


@dataclass(frozen=True)
class CellLocation:
    """Sheet + 1-based row/col, stringified for human-readable diff output."""

    sheet: str
    row: int
    col: int

    def __str__(self) -> str:
        return f"{self.sheet}!{get_column_letter(self.col)}{self.row}"


@dataclass(frozen=True)
class CellDelta:
    """A single cell whose value differs between two workbook snapshots."""

    location: CellLocation
    before: Any
    after: Any

    def __str__(self) -> str:
        return f"{self.location}: {self.before!r} -> {self.after!r}"


def _coerce(value: Any) -> Any:
    """Normalize a cell value for comparison.

    - ``None`` and ``""`` collapse to ``None`` (both render blank).
    - ``bool`` stays as-is.
    - ``Decimal`` -> ``float`` (openpyxl writes Decimals as floats).
    - Everything else passes through.
    """
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return float(value)
    return value


def _is_formula(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("=")


def _values_match(a: Any, b: Any) -> bool:
    """Compare two coerced cell values with numeric tolerance.

    Strings (incl. formulas) compare exactly. Numerics compare within
    the absolute-OR-relative tolerance defined at module top.
    """
    if a is None and b is None:
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if abs(a - b) <= ABSOLUTE_TOLERANCE:
            return True
        denom = max(abs(a), abs(b))
        return denom > 0 and abs(a - b) / denom <= RELATIVE_TOLERANCE
    return a == b


def _iter_cells(blob: bytes, *, data_only: bool):
    """Yield (sheet, row, col, value) for every cell in the workbook.

    Only iterates the populated bounding box per sheet — empty rows
    past ``ws.max_row`` and empty cols past ``ws.max_column`` are
    skipped, which is what openpyxl already does for ``ws.iter_rows``.
    """
    wb = load_workbook(BytesIO(blob), data_only=data_only)
    for sheet in wb.sheetnames:
        ws = wb[sheet]
        for row in ws.iter_rows(values_only=False):
            for cell in row:
                yield sheet, cell.row, cell.column, cell.value


def workbook_cell_map(
    blob: bytes, *, data_only: bool = False
) -> dict[CellLocation, Any]:
    """Build a {CellLocation: coerced value} map for a workbook blob.

    ``data_only=False`` returns formula strings for formula cells;
    ``data_only=True`` returns the cached computed value (or ``None``
    if openpyxl has no cache, which is the common case for workbooks
    written by openpyxl without subsequent recalc).
    """
    return {
        CellLocation(sheet=s, row=r, col=c): _coerce(v)
        for s, r, c, v in _iter_cells(blob, data_only=data_only)
        if _coerce(v) is not None
    }


def diff_workbook_values(
    before_blob: bytes, after_blob: bytes
) -> list[CellDelta]:
    """Return cells whose values differ between two workbook snapshots.

    Compares both in ``data_only=False`` mode (cell-as-written). Diff
    includes:

    - Cells present in ``before`` but missing in ``after`` (or vice versa)
    - Cells whose value/formula changed beyond tolerance

    Order: sorted by sheet, then row, then column for stable test output.
    """
    before = workbook_cell_map(before_blob, data_only=False)
    after = workbook_cell_map(after_blob, data_only=False)

    deltas: list[CellDelta] = []
    all_locations = set(before) | set(after)
    for loc in sorted(all_locations, key=lambda l: (l.sheet, l.row, l.col)):
        b = before.get(loc)
        a = after.get(loc)
        if _values_match(b, a):
            continue
        deltas.append(CellDelta(location=loc, before=b, after=a))
    return deltas


def diff_only_value_cells(
    before_blob: bytes, after_blob: bytes
) -> list[CellDelta]:
    """Diff that ignores cells that became formulas.

    Use this when you've intentionally converted some cells to formulas
    and want to assert *no other cell* changed. A cell that was a value
    in ``before`` and is a formula in ``after`` is skipped (its
    computed value is asserted separately via a recalc-based test).
    """
    deltas = diff_workbook_values(before_blob, after_blob)
    return [d for d in deltas if not _is_formula(d.after)]


def count_formula_cells(blob: bytes) -> dict[str, int]:
    """Count formula cells per sheet. Used to show conversion progress."""
    counts: dict[str, int] = {}
    for sheet, _row, _col, value in _iter_cells(blob, data_only=False):
        if _is_formula(value):
            counts[sheet] = counts.get(sheet, 0) + 1
    return counts


# ── Excel recalc + computed-value access ──────────────────────────────────────
#
# openpyxl writes formulas as-text but cannot evaluate them. To compare an
# engine-computed value (e.g. DSCR = 1.15) against the Excel cell that should
# show that same value via a formula, the workbook must be opened by a real
# formula engine that recalcs every cell and writes the computed values back
# to the .xlsx cache. openpyxl then reads those cached values via
# ``data_only=True``.
#
# The harness uses Excel COM on Windows (Office must be installed) and
# headless LibreOffice everywhere else, behind one interface
# (``recalc_workbook(path)``). CI installs LibreOffice in the full gate and
# sets ``REQUIRE_XLSX_RECALC=1``, which turns "no backend" from a skip into a
# failure: these parity tests skipped silently on every CI run until
# 2026-09-28, a gate that protected nothing.


import os  # noqa: E402 — kept near the COM helpers, not the top imports.
import platform  # noqa: E402
import subprocess  # noqa: E402
from pathlib import Path  # noqa: E402

REQUIRE_RECALC_ENV = "REQUIRE_XLSX_RECALC"


def recalc_required() -> bool:
    """True when this host promised a recalc backend (CI sets the env var)."""
    return os.environ.get(REQUIRE_RECALC_ENV, "").strip().lower() in (
        "1", "true", "yes",
    )


class RecalcUnavailableError(RuntimeError):
    """Raised when no formula-evaluation engine is available on this host."""


def recalc_with_excel_com(path: Path) -> None:
    """Force-recalc a workbook in place via Excel COM (Windows + Office).

    Opens ``path`` in a hidden Excel instance, runs ``Application.Calculate``
    + ``Workbook.Save`` (which embeds the computed values into the .xlsx
    cache), then closes Excel. After this call, ``load_workbook(path,
    data_only=True)`` returns Excel-evaluated cell values for every formula
    in the workbook.

    Raises ``RecalcUnavailableError`` if pywin32 is missing or Excel is
    not installed. Callers should catch and skip the test on those hosts.
    """
    if platform.system() != "Windows":
        raise RecalcUnavailableError(
            "Excel COM recalc is Windows-only; install LibreOffice or use "
            "a different recalc backend on this host"
        )
    try:
        import win32com.client  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RecalcUnavailableError(
            "pywin32 not installed in this environment"
        ) from exc

    abs_path = str(Path(path).resolve())
    # ``gencache.EnsureDispatch`` builds the COM type library cache so
    # property setters and methods resolve through static dispatch. Plain
    # ``Dispatch`` returns a dynamic proxy that on newer Office installs
    # rejects both property setters (``excel.DisplayAlerts = False``) and
    # methods (``excel.Quit()``) with ``AttributeError`` because the
    # type library can't be auto-generated. When EnsureDispatch fails
    # too (``This COM object can not automate the makepy process``),
    # there's nothing we can do — surface as RecalcUnavailableError so
    # tests skip cleanly instead of failing with a misleading trace.
    try:
        excel = win32com.client.gencache.EnsureDispatch("Excel.Application")
    except (TypeError, AttributeError) as exc:
        raise RecalcUnavailableError(
            f"Excel COM type library unavailable on this host "
            f"(makepy automation failed: {exc!r}). Use LibreOffice or "
            f"prime the gen_py cache manually."
        ) from exc

    try:
        excel.DisplayAlerts = False
        excel.Visible = False
        wb = excel.Workbooks.Open(abs_path)
        try:
            excel.CalculateFull()
            wb.Save()
        finally:
            wb.Close(SaveChanges=False)
    finally:
        try:
            excel.Quit()
        except AttributeError:
            pass


def recalc_with_libreoffice(path: Path) -> None:
    """Headless LibreOffice recalc (Linux/macOS/Windows-with-LO).

    Roundtrips the workbook through ``soffice --headless --convert-to xlsx``
    which evaluates formulas and writes cached values into the output. The
    resulting .xlsx replaces the original at ``path``.

    Used as the CI backend on Linux runners where Excel COM is unavailable.
    """
    soffice = _find_soffice()
    if soffice is None:
        raise RecalcUnavailableError(
            "LibreOffice (soffice) not found on PATH"
        )
    import tempfile

    src = Path(path).resolve()
    # Convert into a separate directory: LibreOffice will not reliably
    # overwrite the file it is reading.
    with tempfile.TemporaryDirectory(prefix="lo-recalc-") as tmp:
        tmp_dir = Path(tmp)
        profile = tmp_dir / "profile"
        _write_always_recalc_profile(profile)
        out_dir = tmp_dir / "out"
        out_dir.mkdir()
        subprocess.run(
            [soffice, f"-env:UserInstallation={profile.as_uri()}",
             "--headless", "--calc", "--convert-to", "xlsx",
             "--outdir", str(out_dir), str(src)],
            check=True, capture_output=True, timeout=180,
        )
        produced = out_dir / src.name
        if not produced.exists():
            raise RuntimeError(
                f"LibreOffice convert did not produce {src.name} "
                f"(outdir holds {sorted(p.name for p in out_dir.iterdir())})"
            )
        src.write_bytes(produced.read_bytes())


# LibreOffice's default for .xlsx is "never recalculate on load": it keeps
# whatever cached results the file carries. openpyxl writes formulas with NO
# cached result, so under the default some cells come back empty after the
# round trip (first CI run, 2026-09-28: PMT on Debt Schedule, Return ($),
# the equity multiples). A throwaway user profile with the OOXML and ODF
# recalc modes set to 0 ("always recalculate") makes LO evaluate every
# formula, which is what the parity tests assume.
_ALWAYS_RECALC_XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry"
           xmlns:xs="http://www.w3.org/2001/XMLSchema"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


def _write_always_recalc_profile(profile: Path) -> None:
    user = profile / "user"
    user.mkdir(parents=True, exist_ok=True)
    (user / "registrymodifications.xcu").write_text(
        _ALWAYS_RECALC_XCU, encoding="utf-8"
    )


def _find_soffice() -> str | None:
    """Locate the ``soffice`` executable across platforms."""
    import shutil
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path:
            return path
    return None


def recalc_workbook(path: Path) -> str:
    """Recalc ``path`` with whichever engine is available.

    Returns the backend name ("excel" or "libreoffice") on success.
    Tries Excel COM first (faster, more accurate), then LibreOffice.
    Raises ``RecalcUnavailableError`` if neither works — unless
    ``REQUIRE_XLSX_RECALC`` is set, in which case the calling test fails.
    """
    if platform.system() == "Windows":
        try:
            recalc_with_excel_com(path)
            return "excel"
        except RecalcUnavailableError:
            pass
    try:
        recalc_with_libreoffice(path)
    except RecalcUnavailableError as exc:
        if recalc_required():
            # pytest.fail raises an OutcomeException, which the callers'
            # ``except RecalcUnavailableError: pytest.skip(...)`` does not
            # catch — so a host that promised a backend fails loudly.
            import pytest

            pytest.fail(
                f"{REQUIRE_RECALC_ENV} is set but no recalc backend is "
                f"available: {exc}",
                pytrace=False,
            )
        raise
    return "libreoffice"


# Excel's seven legacy error sentinels plus the two dynamic-array-era
# ones. Excel writes these as the literal cell value when a formula
# fails to resolve. Spotting them post-recalc is the cheapest way to
# catch a whole class of dangling references / type mismatches the
# engine-parity tests would otherwise pass right over.
EXCEL_ERROR_VALUES: frozenset[str] = frozenset({
    "#NAME?", "#REF!", "#VALUE!", "#DIV/0!", "#NUM!",
    "#N/A", "#NULL!", "#SPILL!", "#CALC!",
})


def find_error_cells(path: Path) -> list[tuple[str, str, str]]:
    """Scan every sheet for cells whose post-recalc value is an Excel
    error sentinel (``#NAME?``, ``#REF!``, etc.).

    Returns a list of ``(sheet, coordinate, error_value)`` tuples —
    empty when the workbook is clean. Call ``recalc_workbook`` first so
    the error values are actually written to the cells; openpyxl-only
    loads won't surface them.
    """
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    errors: list[tuple[str, str, str]] = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v in EXCEL_ERROR_VALUES:
                    errors.append((sheet_name, cell.coordinate, v))
    return errors


def read_named_value(path: Path, name: str, *, data_only: bool = True):
    """Read the value of a defined name from a workbook.

    With ``data_only=True``, returns the cached computed value (run
    ``recalc_workbook`` first to make this meaningful). With
    ``data_only=False``, returns the formula text (string starting with
    ``=``) or the literal value if the cell isn't a formula.

    Raises ``KeyError`` if the defined name doesn't exist.
    """
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=data_only)
    if name not in wb.defined_names:
        raise KeyError(f"defined name {name!r} not in workbook")
    destinations = list(wb.defined_names[name].destinations)
    if not destinations:
        raise KeyError(f"defined name {name!r} has no destinations")
    sheet, ref = destinations[0]
    # ref is "$A$3" style; openpyxl accepts it directly.
    return wb[sheet][ref.replace("$", "")].value


def read_formula_text(path: Path, name: str) -> str | None:
    """Return the formula text behind a defined name, or None if not a formula.

    Convenience wrapper around ``read_named_value(..., data_only=False)``
    that filters to formula strings only. Used by parity tests that assert
    a cell is formula-driven, not a hard-coded value.
    """
    raw = read_named_value(path, name, data_only=False)
    if isinstance(raw, str) and raw.startswith("="):
        return raw
    return None


# ── Pro Forma sheet layout helpers ────────────────────────────────────────────
#
# The multi-project consolidation (commit e7ba809, 2026-06-10) restructured
# the "Underwriting Pro Forma" sheet: col A became a merged project-grouping
# column, col B the line-item label column, and col C+ the year columns
# (header row 2 = ["", "Line Item", "Y0", "Y1", ...]). The proforma-profile
# "Pro Forma" sheet kept the older single-label-column layout (labels in
# col A, years from col B). These helpers let tests address both layouts
# without hardcoding column offsets.

import re as _re  # noqa: E402 — grouped with the layout helpers below.


def proforma_layout(ws) -> tuple[int, int]:
    """Return ``(label_col, y0_col)`` for a Pro Forma-style sheet.

    Detects the post-consolidation layout by the "Line Item" header in
    row 2 col B; falls back to the legacy single-label-column layout
    (labels in col A, Y0 in col B).
    """
    if ws.cell(row=2, column=2).value == "Line Item":
        return 2, 3
    return 1, 2


def find_label_row(
    ws, needle: str, *, col: int, exact: bool = False
) -> int | None:
    """Scan ``col`` top-to-bottom for a string cell matching ``needle``.

    ``exact=True`` compares the stripped cell text; otherwise a
    case-insensitive substring match is used.
    """
    want = needle.strip() if exact else needle.lower()
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=col).value
        if not isinstance(v, str):
            continue
        if exact:
            if v.strip() == want:
                return r
        elif want in v.lower():
            return r
    return None


_SUM_RANGE_RE = _re.compile(r"^=SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)$")


def parse_sum_range(formula: object) -> tuple[str, int, int] | None:
    """Parse ``=SUM(D4:D7)`` into ``("D", 4, 7)``; None when not that shape.

    The consolidated Pro Forma writes Gross Revenue / Operating Expenses
    totals as a single-column SUM over the per-stream / per-line bullet
    rows emitted directly above the total row.
    """
    if not isinstance(formula, str):
        return None
    m = _SUM_RANGE_RE.match(formula)
    if m is None or m.group(1) != m.group(3):
        return None
    return m.group(1), int(m.group(2)), int(m.group(4))


# ── A small evaluator for the plain-arithmetic sheets ─────────────────────────
#
# The recalc backends above need Office or LibreOffice, and their tests skip
# without one. The Pro Forma uses only sums, products, IF, IFERROR and ABS over
# named cells, which this covers; anything else raises NameError.

_TOKEN = _re.compile(
    r'"[^"]*"|[A-Z]{1,3}\d+:[A-Z]{1,3}\d+|[A-Za-z_][\w.]*(?=\()|[A-Z]{1,3}\d+\b|[A-Za-z_][\w.]*'
    r"|<>|>=|<=|=|\^|."
)
_FUNCS = {"SUM": "_sum", "IF": "_if", "IFERROR": "_first", "ABS": "abs", "MAX": "max", "MIN": "min"}


def evaluate_cell(wb, sheet: str, ref: str, *, fresh: bool = False):
    """The value Excel would show for one cell of an exported workbook."""
    memo = {} if fresh else wb.__dict__.setdefault("_evaluated", {})

    def cell(s: str, r: str):
        if (s, r) not in memo:
            v = wb[s][r].value
            memo[s, r] = run(s, v[1:]) if isinstance(v, str) and v.startswith("=") else v
        return memo[s, r]

    def name(n: str):
        s, r = next(iter(wb.defined_names[n].destinations))
        return cell(s, r.replace("$", "")) or 0

    def run(s: str, formula: str):
        out = []
        for tok in _TOKEN.findall(formula):
            if tok in _FUNCS:
                out.append(_FUNCS[tok])
            elif ":" in tok and not tok.startswith('"'):
                out.append(f"_range({tok!r})")
            elif _re.fullmatch(r"[A-Z]{1,3}\d+", tok):
                out.append(f"(_cell({tok!r}) or 0)")
            elif tok in wb.defined_names:
                out.append(f"_name({tok!r})")
            else:
                out.append({"=": "==", "<>": "!=", "^": "**"}.get(tok, tok))
        return eval("".join(out), {  # noqa: S307 — our own export's formulas
            "__builtins__": {}, "abs": abs, "max": max, "min": min, "_name": name,
            "_cell": lambda r: cell(s, r),
            "_range": lambda rng: [cell(s, c.coordinate) for row in wb[s][rng] for c in row],
            "_sum": lambda *a: sum(x for i in a for x in (i if isinstance(i, list) else [i])
                                   if isinstance(x, (int, float))),
            "_if": lambda c, a, b=0: a if c else b, "_first": lambda a, b=0: a,
        })

    return cell(sheet, ref)


def named_range_values(wb, name: str) -> list:
    """The cell values of a workbook-scoped named range, row by row."""
    sheet, ref = next(iter(wb.defined_names[name].destinations))
    cells = wb[sheet][ref.replace("$", "")]
    if not isinstance(cells, tuple):
        return [cells.value]
    return [c.value for row in cells for c in (row if isinstance(row, tuple) else (row,))]


def monthly_xirr(wb, series: str) -> float:
    """What Excel's XIRR returns over one column of the monthly IRR block on
    Underwriting Cash Flow (``r_uw_cf_monthly_levered`` / ``_unlevered``)
    and its dates -- pyxirr matches Excel's XIRR, so this checks the IRR
    cells without a recalc backend."""
    import pyxirr

    return float(pyxirr.xirr(
        named_range_values(wb, "r_uw_cf_monthly_dates"), named_range_values(wb, series)))
