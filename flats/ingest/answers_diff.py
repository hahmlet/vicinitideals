"""Did a change move any answer? Two runs' answers, every column of every lot (FOLLOWUPS 300, step 0).

Each side is a run's folder (its ``lots.parquet`` is read) or that file. Lots are matched on TLID and design. Every
column is compared, and nothing is rounded or skipped. Two things count as the same and no others, both of them only
how a file stores one value:

- a blank, stored as None or as nan by whether its part of the file held any value;
- a number stored as whole or not (``4`` and ``4.0``), for the same reason. ``True`` is not ``1``.

A lot, or a column, on one side only is a difference. So are two runs with nothing to compare, and, with
``--panel``, a listed lot neither side holds: a run that lost half its lots must not pass.

    python -m flats.ingest.answers_diff OLD NEW [--panel data/flats/panel/panel.csv] [--out differences.csv]

Exit 0 when nothing differs, 1 when something does, 2 when a side cannot be read.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import math
import numbers
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KEY = ("TLID", "design")
#: Stands for the lot itself in the list of differences, where one side has no such lot.
WHOLE_LOT = "(the lot)"
#: What a lot or a column that is not there reads as in the list.
ABSENT = "(not there)"
BLANK = "(blank)"
#: How many lots a column's list prints; ``--out`` writes them all.
SHOW = 20


@dataclass(frozen=True, slots=True)
class Difference:
    """One cell that differs, or one lot only one side holds."""

    lot: str
    column: str
    old: str
    new: str
    #: Where a stored record differs: the parts of it that do.
    parts: str = ""


@dataclass(slots=True)
class Compared:
    lots: int = 0
    columns: int = 0
    differences: list[Difference] = field(default_factory=list)
    #: Columns only one side has, as ``name (old only)``.
    lone_columns: list[str] = field(default_factory=list)
    #: ``old colour -> new colour``, lots whose colour moved.
    colours: Counter[str] = field(default_factory=Counter)
    problems: list[str] = field(default_factory=list)

    @property
    def same(self) -> bool:
        return not (self.differences or self.lone_columns or self.problems)

    @property
    def moved(self) -> set[str]:
        return {d.lot for d in self.differences}


def canon(value: Any) -> str:
    """A cell as text that is equal exactly when the two values are the same answer."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return BLANK
    if hasattr(value, "tolist") and getattr(value, "ndim", 0):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canon(v) for v in value) + "]"
    if isinstance(value, bool) or type(value).__name__ in ("bool_", "bool"):
        return repr(bool(value))
    if isinstance(value, numbers.Integral):
        return repr(int(value))
    if isinstance(value, numbers.Real):
        number = float(value)
        # -0.0 is left as it prints: it is not what 0.0 prints as.
        if number.is_integer() and not (number == 0 and math.copysign(1.0, number) < 0):
            return repr(int(number))
        return repr(number)
    if type(value).__name__ in ("NAType", "NaTType"):
        return BLANK
    return repr(value)


def _parts(old: Any, new: Any) -> str:
    """Which top parts of a stored JSON record differ ("" where the cell is not one)."""
    if not (isinstance(old, str) and isinstance(new, str) and old[:1] in "{[" and new[:1] in "{["):
        return ""
    try:
        a, b = json.loads(old), json.loads(new)
    except ValueError:
        return ""
    if isinstance(a, dict) and isinstance(b, dict):
        return ", ".join(k for k in sorted({*a, *b}) if k not in a or k not in b or a[k] != b[k]) or "order only"
    if isinstance(a, list) and isinstance(b, list):
        return f"{len(a)} items, {len(b)} items" if len(a) != len(b) else (
            "items " + ", ".join(str(i) for i, (x, y) in enumerate(zip(a, b)) if x != y) if a != b else "order only")
    return "kind"


def _records(frame: Any, side: str, problems: list[str]) -> dict[str, dict[str, Any]]:
    columns = [str(c) for c in frame.columns]
    missing = [k for k in KEY if k not in columns]
    if missing:
        problems.append(f"{side}: no column {', '.join(missing)}")
        return {}
    out: dict[str, dict[str, Any]] = {}
    twice = 0
    designs = frame["design"].nunique(dropna=False)
    for values in frame.itertuples(index=False, name=None):
        row = dict(zip(columns, values))
        lot = str(row["TLID"]) if designs == 1 else f"{row['TLID']} | {row['design']}"
        if lot in out:
            twice += 1
        out[lot] = row
    if twice:
        problems.append(f"{side}: {twice:,} rows repeat a lot already read")
    return out


def compare(old: Any, new: Any, *, wanted: Iterable[str] = ()) -> Compared:
    """Every difference between two answer tables (pandas frames). ``wanted``: TLIDs both must hold."""
    got = Compared()
    a_cols, b_cols = [str(c) for c in old.columns], [str(c) for c in new.columns]
    got.lone_columns = [f"{c} (old only)" for c in a_cols if c not in b_cols]
    got.lone_columns += [f"{c} (new only)" for c in b_cols if c not in a_cols]
    shared = [c for c in a_cols if c in b_cols]
    # One design on each side and not the same one: the key must still tell them apart.
    if "design" in shared and set(old["design"]) != set(new["design"]):
        got.problems.append("the two sides screened different designs")
    a, b = _records(old, "old", got.problems), _records(new, "new", got.problems)
    both = [lot for lot in a if lot in b]
    got.lots, got.columns = len(both), len(shared)
    if not both:
        got.problems.append("no lot is on both sides: nothing was compared")
    for lot in a:
        if lot not in b:
            got.differences.append(Difference(lot, WHOLE_LOT, "there", ABSENT))
    for lot in b:
        if lot not in a:
            got.differences.append(Difference(lot, WHOLE_LOT, ABSENT, "there"))
    for column in shared:
        for lot in both:
            x, y = a[lot][column], b[lot][column]
            if x is y:
                continue
            p, q = canon(x), canon(y)
            if p != q:
                got.differences.append(Difference(lot, column, p, q, _parts(x, y)))
                if column == "colour":
                    got.colours[f"{str(x).upper()} -> {str(y).upper()}"] += 1
    held = {str(row["TLID"]) for side in (a, b) for row in side.values()}
    lost = sorted(set(wanted) - held)
    if lost:
        got.problems.append(f"{len(lost):,} listed lots are on neither side: {', '.join(lost[:10])}")
    return got


def read(path: Path) -> Any:
    import pandas as pd

    path = Path(path)
    return pd.read_parquet(path / "lots.parquet" if path.is_dir() else path)


def report(got: Compared, *, show: int = SHOW, clip: int = 90) -> list[str]:
    """The result in lines, worst news first."""
    lines = [
        f"{'SAME' if got.same else 'DIFFERENT'}: {got.lots:,} lots compared on {got.columns} columns, "
        f"{len(got.differences):,} differences on {len(got.moved):,} lots"
    ]
    lines += [f"  problem: {p}" for p in got.problems]
    lines += [f"  column on one side only: {c}" for c in got.lone_columns]
    lines += [f"  colour {move}: {n:,}" for move, n in got.colours.most_common()]
    by_column: dict[str, list[Difference]] = {}
    for d in got.differences:
        by_column.setdefault(d.column, []).append(d)
    for column, found in sorted(by_column.items(), key=lambda kv: (kv[0] != WHOLE_LOT, -len(kv[1]), kv[0])):
        lines.append(f"  {column}: {len(found):,} lots")
        for d in found[:show]:
            where = f" [{d.parts}]" if d.parts else ""
            old, new = _changed(d)
            lines.append(f"    {d.lot}{where}: {_clip(old, clip)} -> {_clip(new, clip)}")
        if len(found) > show:
            lines.append(f"    and {len(found) - show:,} more (--out writes them all)")
    return lines


def _changed(d: Difference) -> tuple[str, str]:
    """What to print of a cell: of a stored record, only the parts that differ (the list keeps it whole)."""
    try:
        old, new = (json.loads(ast.literal_eval(text)) for text in (d.old, d.new))
    except (ValueError, SyntaxError, TypeError):
        return d.old, d.new
    if not (isinstance(old, dict) and isinstance(new, dict)) or old == new:
        return d.old, d.new
    names = [k for k in sorted({*old, *new}) if old.get(k, ABSENT) != new.get(k, ABSENT)]
    return tuple(json.dumps({k: side.get(k, ABSENT) for k in names}) for side in (old, new))  # type: ignore[return-value]


def _clip(text: str, most: int) -> str:
    return text if len(text) <= most else text[:most] + "..."


def write(got: Compared, path: Path) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["TLID", "column", "parts", "old", "new"])
        writer.writerows([d.lot, d.column, d.parts, d.old, d.new] for d in got.differences)


def listed(path: Path) -> list[str]:
    """The TLIDs of a panel (``TLID,why``) or of a plain list, one a line, spelled as they stand."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if lines and lines[0].split(",")[0] == "TLID":
        return [row["TLID"] for row in csv.DictReader(lines)]
    return [line.strip() for line in lines if line.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", type=Path, help="the run before the change")
    ap.add_argument("new", type=Path, help="the run after it")
    ap.add_argument("--panel", type=Path, help="the lots both runs were asked for")
    ap.add_argument("--out", type=Path, help="write every difference here as CSV")
    ap.add_argument("--show", type=int, default=SHOW, help="lots printed a column")
    args = ap.parse_args(argv)
    try:
        old, new = read(args.old), read(args.new)
        wanted = listed(args.panel) if args.panel else []
    except (OSError, ValueError, KeyError) as exc:
        print(f"CANNOT COMPARE: {exc}", file=sys.stderr)
        return 2
    got = compare(old, new, wanted=wanted)
    print("\n".join(report(got, show=args.show)))
    if args.out is not None:
        write(got, args.out)
    return 0 if got.same else 1


__all__ = ["Compared", "Difference", "canon", "compare", "listed", "main", "read", "report", "write"]

if __name__ == "__main__":
    raise SystemExit(main())
