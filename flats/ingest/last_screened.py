"""Which run's code last screened each lot of a bridge (FOLLOWUPS 339).

A spliced bridge (:mod:`flats.ingest.splice`) holds every lot of the county,
but a scoped scan screens only some of them: the rest carry an older run's
answer. Nothing said which. On 2026-12-23 two lanes compared a trial with the
rel28 bridge and read an old answer as a move of their own: 1S2E21DB  -00205
is on hold, every scan since rel22 had skipped it, and its YELLOW was rel20b's.

Each spliced bridge now holds :data:`FILE` beside its ``lots.parquet``, one row
a lot: the run that last screened it (``release``, its folder's name), that
run's code (``commit``) and when it finished (``screened_at``). It is a file of
its own so that no reader of the bridge sees a new column: it changes no
answer, no fingerprint and nothing that is loaded.

A bridge spliced before this file existed is answered from its own lineage,
which names every run it was made from; a lot no run there accounts for is
:data:`UNKNOWN`. Before comparing a trial with a bridge, split its lots::

    python -m flats.ingest.last_screened split --bridge /root/bridge_spliced_rel28b \\
        --tlids mine.txt --out mine

writes ``mine.screened.txt`` (screened by the bridge's newest code: a different
answer is a real move) and ``mine.carried.txt`` (an older run's answer: run the
old code too before calling it one), and says which runs those came from.
``--also bf9dcf64`` counts that run (name or commit) as the baseline too, where
the newest scan was a small one on top of it. ``write`` makes the file for a
bridge that has none.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: The file beside a bridge's ``lots.parquet``.
FILE = "last_screened.parquet"
COLUMNS = ("TLID", "release", "commit", "screened_at")
#: The release of a lot no run on record accounts for.
UNKNOWN = "before rel29"
#: A run's folder is usually ``<release>/new``: these names say nothing, their parent does.
_PLAIN = frozenset({"new", "bridge", "out"})
#: A splice's ``change`` opens with the commit it screened with ("bf9dcf64: rel28 scoped ...").
_COMMIT = re.compile(r"\s*([0-9a-f]{7,40})\b")


@dataclass(frozen=True, slots=True)
class Run:
    """One scan: where it is, what it is called, its code and when it finished."""

    path: Path
    release: str
    commit: str
    screened_at: str

    def is_(self, name: str) -> bool:
        """Whether ``name`` is this run's release or its commit, long or short."""
        return name == self.release or _same_commit(name, self.commit)


def _same_commit(a: str, b: str) -> bool:
    n = min(len(a), len(b))
    return n >= 7 and a[:n] == b[:n]


def _commit_of(path: Path, change: str) -> str:
    """The code a run screened with: the commit its splice's ``change`` opens
    with, else the one the release notes beside its folder name (``CV=``)."""
    if found := _COMMIT.match(change):
        return found[1]
    notes = path.parent / "versions.txt"
    found = re.search(r"\bCV=([0-9a-f]{7,40})\b", notes.read_text(encoding="utf-8")) if notes.is_file() else None
    return found[1] if found else ""


def run_of(path: Path, finished_at: Any, change: str = "") -> Run:
    path = Path(path)
    release = path.parent.name if path.name in _PLAIN and path.parent.name else path.name
    return Run(path, release, _commit_of(path, change), str(finished_at or ""))


def runs_of(bridge: Path, meta: Mapping[str, Any]) -> list[Run]:
    """Every run ``bridge`` was made from, oldest first: the full one, then
    each splice. A bridge that is no splice is its own one run."""
    lineage = meta.get("lineage")
    if not lineage:
        return [run_of(Path(bridge).resolve(), meta.get("finished_at"))]
    full = lineage["full"]
    return [run_of(Path(full["bridge"]), full.get("finished_at")),
            *(run_of(Path(s["partial"]), s.get("finished_at"), str(s.get("change") or "")) for s in lineage["splices"])]


def _tlids(folder: Path) -> set[str] | None:
    import pandas as pd

    path = folder / "lots.parquet"
    return set(pd.read_parquet(path, columns=["TLID"])["TLID"]) if path.is_file() else None


def _frame(by_lot: Mapping[str, Run | None]) -> Any:
    import pandas as pd

    rows = [(t, r.release, r.commit, r.screened_at) if r else (t, UNKNOWN, "", "") for t, r in sorted(by_lot.items())]
    return pd.DataFrame(rows, columns=list(COLUMNS)).astype("str")


def from_lineage(bridge: Path, meta: Mapping[str, Any]) -> Any:
    """The table worked out from the runs a bridge names, the newest run that
    screened a lot taking it. A run whose folder is gone may have screened any
    lot no later run did, so the search stops there and those lots are
    :data:`UNKNOWN`, never an older run's."""
    left = _tlids(Path(bridge)) or set()
    out: dict[str, Run | None] = {}
    for run in reversed(runs_of(bridge, meta)):
        held = _tlids(run.path)
        if held is None:
            break
        out.update(dict.fromkeys(left & held, run))
        left -= held
    return _frame({**out, **dict.fromkeys(left)})


def read(bridge: Path) -> Any:
    """``bridge``'s table: its file, or worked out from its lineage where it
    has none. Every lot of the bridge is in it once."""
    import pandas as pd

    bridge = Path(bridge)
    if (bridge / FILE).is_file():
        return pd.read_parquet(bridge / FILE)
    return from_lineage(bridge, json.loads((bridge / "meta.json").read_text(encoding="utf-8")))


def after_splice(base: Path, tlids: Iterable[str], screened: Iterable[str], run: Run) -> Any:
    """The table of a splice onto ``base``: the lots ``run`` screened are its,
    every other lot of ``tlids`` keeps what ``base`` said of it."""
    import pandas as pd

    ours = set(screened)
    rest = set(tlids) - ours
    old = read(base)
    kept = old[old["TLID"].isin(rest)]
    lost = rest - set(kept["TLID"])
    new = _frame({**dict.fromkeys(ours, run), **dict.fromkeys(lost)})
    return pd.concat([kept, new], ignore_index=True).sort_values("TLID", ignore_index=True)


@dataclass(frozen=True, slots=True)
class Split:
    """A list of lots against a bridge, each in the spelling it was asked in."""

    #: The runs that count as the baseline's code.
    baseline: tuple[str, ...]
    screened: tuple[str, ...]
    carried: tuple[str, ...]
    #: Not in the bridge at all: never screened (institutional land, no usable outline), or no such lot.
    absent: tuple[str, ...]
    #: How many carried lots each older run answered.
    carried_from: Mapping[str, int]


def split(tlids: Iterable[str], bridge: Path, *, also: Sequence[str] = ()) -> Split:
    """``tlids`` parted into those the newest code in ``bridge`` screened and
    those that carry an older run's answer. ``also`` names further runs, by
    release or commit, to count as the baseline."""
    from flats.ingest.reach import tlid_key

    bridge = Path(bridge)
    runs = runs_of(bridge, json.loads((bridge / "meta.json").read_text(encoding="utf-8")))
    if unknown := [a for a in also if not any(r.is_(a) for r in runs)]:
        raise ValueError(f"{', '.join(unknown)}: no such run in {bridge} (it has {', '.join(r.release for r in runs)})")
    newest = runs[-1]
    ok = [r for r in runs if r is newest or (newest.commit and _same_commit(r.commit, newest.commit))
          or any(r.is_(a) for a in also)]
    names = {(r.release, r.screened_at) for r in ok}
    held: dict[str, list[tuple[str, str]]] = defaultdict(list)
    table = read(bridge)
    for tlid, release, at in zip(table["TLID"], table["release"], table["screened_at"], strict=True):
        held[tlid_key(tlid)].append((release, at))
    screened, carried, absent, by = [], [], [], Counter()
    for tlid in dict.fromkeys(t for t in (str(t).rstrip("\r\n") for t in tlids) if t.strip()):
        found = held.get(tlid_key(tlid))
        if not found:
            absent.append(tlid)
        elif all(f in names for f in found):
            screened.append(tlid)
        else:
            carried.append(tlid)
            by[next(f[0] for f in found if f not in names)] += 1
    return Split(tuple(r.release for r in ok), tuple(screened), tuple(carried), tuple(absent), dict(by.most_common()))


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("split", help="part a list of lots: the baseline's own code, or an older run's answer")
    sp.add_argument("--bridge", type=Path, required=True)
    sp.add_argument("--tlids", type=Path, required=True, help="one TLID a line, any spelling")
    sp.add_argument("--out", required=True, help="prefix: <out>.screened.txt and <out>.carried.txt")
    sp.add_argument("--also", action="append", default=[], help="a further run (release or commit) that counts as the "
                    "baseline; repeatable")
    wr = sub.add_parser("write", help=f"make {FILE} for a bridge that has none")
    wr.add_argument("--bridge", type=Path, required=True)
    args = ap.parse_args(argv)

    if args.cmd == "write":
        path = args.bridge / FILE
        if path.exists():
            raise SystemExit(f"{path} is there already")
        table = read(args.bridge)
        table.to_parquet(path, index=False)
        for (release, commit), n in table.groupby(["release", "commit"]).size().sort_values(ascending=False).items():
            print(f"{n:>9,}  {release} {commit[:8]}")
        print(f"-> {path}")
        return 0

    got = split(args.tlids.read_text(encoding="utf-8").splitlines(), args.bridge, also=args.also)
    for name in ("screened", "carried"):
        lots = getattr(got, name)
        Path(f"{args.out}.{name}.txt").write_text("".join(f"{t}\n" for t in lots), encoding="utf-8")
    print(f"{len(got.screened):,} screened by the baseline's code ({', '.join(got.baseline)}) -> {args.out}.screened.txt")
    print(f"{len(got.carried):,} carried from older runs {dict(got.carried_from)} -> {args.out}.carried.txt")
    if got.absent:
        print(f"{len(got.absent):,} not in the bridge: {', '.join(got.absent[:10])}")
    return 0


__all__ = ["COLUMNS", "FILE", "UNKNOWN", "Run", "Split", "after_splice", "from_lineage", "read", "run_of", "runs_of", "split"]


if __name__ == "__main__":
    raise SystemExit(main())
