"""Are two bridge outputs identical, value for value? (FOLLOWUPS 65 proof run)

A machine joins the pool for real only after a proof: a scope 137 already
screened, screened again with that machine's slots alone, must come back
with every record identical. ``A`` and ``B`` are each a run's
``lots.parquet`` or its ``parts/`` directory (part files hold the same
records with ``_row``). Records are matched on TLID and design; every column
is compared exactly (NaN equals NaN, nothing is rounded).

    python scripts/pool/proof.py /root/rel16_bound/new/parts /root/proof_laptop/lots.parquet

Exit 0 and SAME when every record of B matches A (B may be a subset of A's
lots: a proof scope); exit 1 with the first differences otherwise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

KEY = ["TLID", "design"]


def load(path: Path) -> pd.DataFrame:
    path = Path(path)
    if path.is_dir():
        frames = [pd.read_parquet(p) for p in sorted(path.glob("*.parquet"))]
        frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    else:
        frame = pd.read_parquet(path)
    return frame.drop(columns=[c for c in ("_row", "_key") if c in frame.columns])


def same(a: pd.DataFrame, b: pd.DataFrame, *, show: int = 20) -> tuple[bool, list[str]]:
    notes: list[str] = []
    a = a.drop(columns=[c for c in ("_row", "_key") if c in a.columns])
    b = b.drop(columns=[c for c in ("_row", "_key") if c in b.columns])
    key = [k for k in KEY if k in a.columns and k in b.columns]
    a = a.drop_duplicates(key, keep="first").set_index(key)
    b = b.drop_duplicates(key, keep="first").set_index(key)
    missing = b.index.difference(a.index)
    if len(missing):
        notes.append(f"{len(missing):,} records of B are not in A (first: {list(missing[:5])})")
    only_a_cols = sorted(set(a.columns) - set(b.columns))
    only_b_cols = sorted(set(b.columns) - set(a.columns))
    if only_a_cols or only_b_cols:
        notes.append(f"columns differ: only in A {only_a_cols}, only in B {only_b_cols}")
    common = b.index.intersection(a.index)
    a, b = a.loc[common, sorted(set(a.columns) & set(b.columns))], b.loc[common, sorted(set(a.columns) & set(b.columns))]
    differing = 0
    for col in a.columns:
        x, y = a[col], b[col]
        equal = (x == y) | (x.isna() & y.isna())
        equal = equal.fillna(False)
        bad = equal[~equal.astype(bool)].index
        if len(bad):
            differing += len(bad)
            for k in list(bad[:show]):
                notes.append(f"{col} at {k}: A={x.loc[k]!r} B={y.loc[k]!r}")
    if differing:
        notes.insert(0, f"{differing:,} values differ")
    return not notes, notes + [f"{len(common):,} records compared"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", type=Path, help="the reference run (137)")
    ap.add_argument("b", type=Path, help="the run to prove")
    args = ap.parse_args(argv)
    ok, notes = same(load(args.a), load(args.b))
    print("SAME" if ok else "DIFFERENT")
    for line in notes:
        print(" ", line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
