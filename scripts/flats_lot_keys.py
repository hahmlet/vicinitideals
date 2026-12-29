"""Which hand-kept lot lists name a lot the new county copy no longer has, or
has redrawn (FOLLOWUPS 596).

Holds, readings and lists under ``flats/config`` and ``data/flats`` are keyed by
lot number. When the county splits, merges or renumbers a lot the entry stays
behind and says nothing about the lots now on that ground, so a hold is lost
with no message. Run this on every new county copy before a scan reads it::

    python scripts/flats_lot_keys.py --changes <delta>/changes.csv.gz [...] \\
        --outline outline.parquet --out stale_keys.csv

``--changes`` is what :mod:`flats.ingest.delta` writes, ``--outline`` what
:func:`flats.ingest.lot_map.compare` returns for the same two copies. A key is
``dead`` where its number is on no lot any more, with the lots now on the ground,
and ``redrawn`` where the number stands and the ground changed by a foot or more.
It reads only, and changes no list.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import re
import subprocess
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: Where lists keyed by lot number live. The code texts name lots only as the city printed them.
WHERE = ("flats/config", "data/flats")
#: Kinds of :mod:`flats.ingest.delta` that move ground; an ``attr_change`` keeps every key good.
GROUND = frozenset({"split", "merge", "renumbered", "deleted", "vacated", "reshape"})
#: A lot whose outline moved less than this kept its shape.
FOOT = 1.0
_TLID = re.compile(r"(?<![0-9A-Za-z])\d{1,2}[NSEW][0-9A-Z ]{3,9}-?\d{5}[A-Z]?\d?(?![0-9A-Za-z])")

#: TLID -> (``dead`` or ``redrawn``, kind, the lots now on its ground)
Stale = dict[str, tuple[str, str, str]]


def tlids(text: str) -> set[str]:
    """The lot numbers in ``text``, Multnomah's two spaces kept."""
    return set(_TLID.findall(text))


def stale(changes: Iterable[Mapping[str, str]], outline: Iterable[Mapping[str, object]], alive: set[str] | None = None) -> Stale:
    """The lots whose number died or whose ground changed. ``alive`` is every
    number the new copy holds: a number still there is redrawn, not dead."""
    out: Stale = {}
    for row in outline:
        t, kind = str(row["TLID"]).rstrip(), str(row["kind"])
        if kind in ("gone", "renumbered"):
            out[t] = ("dead", kind, str(row.get("now") or ""))
        elif kind == "moved" or max(float(row["lost_ft"] or 0), float(row["gained_ft"] or 0)) >= FOOT:  # type: ignore[arg-type]
            out[t] = ("redrawn", kind, "")
    for row in changes:
        t = str(row["tlid"]).rstrip()
        if row["kind"] not in GROUND or t not in out:
            continue
        if row["role"] == "parent" or out[t][0] == "dead":
            state, _, now = out[t]
            out[t] = (state, row["kind"], row.get("related_tlids") or now)
    if alive is not None:
        out = {t: (("redrawn" if t in alive else "dead"), k, n) for t, (_, k, n) in out.items()}
    return out


def keyed_files(root: Path = ROOT) -> Iterator[Path]:
    got = subprocess.run(["git", "-C", str(root), "ls-files", "-z", *WHERE], capture_output=True, check=True)
    for name in got.stdout.decode().split("\0"):
        if name:
            yield root / name


def read(path: Path) -> set[str]:
    """The lot numbers a file holds: text by its words, a table by its cells."""
    if path.suffix == ".parquet":
        import pandas as pd

        frame = pd.read_parquet(path)
        cells = [c for c in frame.columns if c.lower() in ("tlid", "tlids", "lot", "lots", "now")]
        return set().union(*(tlids("\n".join(map(str, frame[c]))) for c in cells)) if cells else set()
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as fh:
            return tlids(fh.read())
    if path.suffix in (".png", ".jpg", ".pdf", ".tif"):
        return set()
    return tlids(path.read_text(encoding="utf-8", errors="ignore"))


def check(files: Iterable[Path], bad: Stale, root: Path = ROOT) -> list[dict[str, str]]:
    return [
        {"file": path.relative_to(root).as_posix(), "tlid": t, "state": bad[t][0], "kind": bad[t][1], "now": bad[t][2]}
        for path in files
        for t in sorted(read(path) & bad.keys())
    ]


def main(argv: Sequence[str] | None = None) -> int:
    import pandas as pd

    ap = argparse.ArgumentParser(description="Hand-kept lot lists against a new county copy.")
    ap.add_argument("--changes", type=Path, nargs="+", required=True)
    ap.add_argument("--outline", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    rows: list[dict[str, str]] = []
    for p in args.changes:
        with gzip.open(p, "rt", encoding="utf-8", newline="") as fh:
            rows += csv.DictReader(fh)
    got = check(keyed_files(), stale(rows, pd.read_parquet(args.outline).to_dict("records")))
    with args.out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, ["file", "tlid", "state", "kind", "now"])
        w.writeheader()
        w.writerows(got)
    count = Counter((r["file"], r["state"]) for r in got)
    for f in sorted({r["file"] for r in got}):
        print(f"{count[f, 'dead']:6,} dead {count[f, 'redrawn']:6,} redrawn  {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
