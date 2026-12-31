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

``--s4 <s4_lots.parquet>``, once that file is rebuilt on the new copy, also names
the second readings (``strip_lines.jsonl``, ``missed_streets.jsonl``,
``lane_streets.jsonl``) made from lot lines it no longer holds (state ``unused``). A strip's reading is then dropped with
nothing said and the lot is screened one way only, which can be a false GREEN; a lot beside
a private lane is held YELLOW. Make the files again before the scan.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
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


def unused(edges: Mapping[str, object], root: Path = ROOT) -> list[dict[str, str]]:
    """The second readings that were made from other lines than ``edges`` (TLID
    -> ``edges_json``) holds; a lot not in it is :func:`stale`'s to name."""
    from flats.ingest.strip_lines import lines_key

    out = []
    for name in ("strip_lines.jsonl", "missed_streets.jsonl", "lane_streets.jsonl"):
        path = root / "flats" / "config" / name
        for line in path.read_text(encoding="utf-8").splitlines():
            got = json.loads(line) if line.strip() else {}
            if got.get("was") and got["tlid"] in edges and got["was"] != lines_key(edges[got["tlid"]]):
                out.append({"file": f"flats/config/{name}", "tlid": got["tlid"], "state": "unused", "kind": "lines", "now": ""})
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
    ap.add_argument("--s4", type=Path, help="the s4_lots.parquet built on the new copy")
    args = ap.parse_args(argv)
    rows: list[dict[str, str]] = []
    for p in args.changes:
        with gzip.open(p, "rt", encoding="utf-8", newline="") as fh:
            rows += csv.DictReader(fh)
    got = check(keyed_files(), stale(rows, pd.read_parquet(args.outline).to_dict("records")))
    if args.s4:
        s4 = pd.read_parquet(args.s4, columns=["TLID", "edges_json"])
        got += unused(dict(zip(s4["TLID"], s4["edges_json"])))
    with args.out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, ["file", "tlid", "state", "kind", "now"])
        w.writeheader()
        w.writerows(got)
    count = Counter((r["file"], r["state"]) for r in got)
    for f in sorted({r["file"] for r in got}):
        print(f"{count[f, 'dead']:6,} dead {count[f, 'redrawn']:6,} redrawn {count[f, 'unused']:6,} unused  {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
