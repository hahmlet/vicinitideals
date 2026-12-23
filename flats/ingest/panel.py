"""The proof panel: about 2,000 lots a change that must move no answer is tried on (FOLLOWUPS 300, step 0).

The panel is a list, ``data/flats/panel/panel.csv``: ``TLID`` and ``why``, the reasons that lot is there, joined by
``;``. It is screened under two commits by ``scripts/pool/panel_proof.py`` and the answers are compared by
:mod:`flats.ingest.answers_diff`.

A lot is chosen for what its answer *shows* and for what its screen *ran*:

- :func:`facets` names everything a stored answer shows: its place and zone, colour, every reason, flag and check,
  what fed the drive, the court's shape, the doors' state, each site fact and its answer.
- The recorder (:mod:`flats.ingest.trace`) says which statements of the package ran for it.

:func:`choose` then takes, cheapest first, lots until each of those is held at least twice, or as often as any
candidate holds it. A few lots are in whatever they show: named in a past fault, an odd shape, or slow.

    python -m flats.ingest.panel build --answers DIR... --times DIR --named named.json --out panel.csv
    python -m flats.ingest.panel missing --answers DIR --all DIR     # what no lot of a run shows
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

PANEL = Path(__file__).resolve().parents[2] / "data" / "flats" / "panel" / "panel.csv"
#: How many lots of the panel each facet is wanted on.
TWICE = 2
#: Work a lot costs beside its own screen (its row, its share of a chunk), in seconds: keeps a nearly free lot from
#: being taken for nothing.
LOT_OVERHEAD = 1.0

#: The answer columns that hold a list joined by commas, and what each one's items are called.
LISTS = {"reasons": "reason", "if_signed_reasons": "reason", "failing": "fails", "unknown_leaning": "unread",
         "assumed_leaning": "assumed", "warnings": "warning"}
#: The columns whose value is itself a facet.
VALUES = ("tier", "rule_verdict", "triage", "if_signed", "head", "dominant", "ask", "parking_band", "tight_fit",
          "fit_column", "side_street_lane", "fire_why", "fit_court_shape", "fit_orientation", "steep_source",
          "steep_blocks", "steep_unconfirmed", "envelope_source", "site_grade_source", "stalls_charged",
          "stalls_seated", "sewer_service")
#: Free words and measured labels inside the foundation record: not kinds.
NOT_KINDS = frozenset({"words", "quote", "door", "ruling"})


def _blank(value: Any) -> bool:
    return value is None or value != value or value == ""


def _load(value: Any) -> Any:
    return None if _blank(value) else json.loads(value)


def _kinds(record: Any, at: str) -> Iterator[str]:
    """Every word and yes/no inside a nested record, named by where it sits (numbers and free words left out)."""
    if isinstance(record, Mapping):
        for key, value in record.items():
            if key not in NOT_KINDS:
                yield from _kinds(value, f"{at}.{key}")
    elif isinstance(record, list):
        for value in record:
            yield from _kinds(value, at)
    elif isinstance(record, (str, bool)):
        yield f"{at}={record}"


def drive_kind(row: Mapping[str, Any]) -> str | None:
    """How cars reach the drawn court, in one word for each part of it, or None where nothing is drawn."""
    drawing = _load(row.get("drawing"))
    if not drawing:
        return None
    seen = _load(row.get("observed")) or {}
    parts = [
        "alley" if seen.get("alley_at_rear") or seen.get("alley_at_side") else
        "side street" if row.get("side_street_lane") is True else "front",
        "routed drive" if drawing.get("drive") else "straight lane" if drawing.get("lane") else "no lane",
        str(drawing.get("court_kind") or drawing.get("court_shape") or "plain court"),
        "fits" if drawing.get("fits") else "drawn short",
    ]
    return ", ".join(parts)


def facets(row: Mapping[str, Any]) -> set[str]:
    """Everything one stored answer shows, as ``kind:value``."""
    out: set[str] = set()
    place, colour = row.get("jurisdiction"), row.get("colour")
    out |= {f"place:{place}", f"zone:{place}/{row.get('zone')}", f"colour:{colour}", f"place+colour:{place}/{colour}",
            f"tier+colour:{row.get('tier')}/{colour}"}
    for column, kind in LISTS.items():
        text = row.get(column)
        if not _blank(text):
            out |= {f"{kind}:{item}" for item in str(text).split(",") if item}
    out |= {f"{column}:{row[column]}" for column in VALUES if column in row and not _blank(row[column])}
    for flag in _load(row.get("flags")) or ():
        out |= {f"flag:{flag['code']}|{flag.get('by')}", f"place+flag:{place}/{flag['code']}"}
    for bind in _load(row.get("binds")) or ():
        out |= {f"check:{bind['check']}", f"check+colour:{bind['check']}/{colour}",
                f"place+check:{place}/{bind['check']}"}
    out |= {f"measured:{check}" for check in _load(row.get("margins")) or {}}
    out |= {f"fact:{name}={value}" for name, value in (_load(row.get("observed")) or {}).items()}
    for street in _load(row.get("access_json")) or ():
        out |= {f"access:{street.get('rule')}/{street.get('access')}/{street.get('why')}/{street.get('won')}"}
    forms = _load(row.get("forms")) or {}
    if forms:
        pair = [(forms.get(f) or {}).get("colour") for f in ("apartment", "townhomes")]
        out.add(f"forms:{forms.get('works_as')}/{forms.get('kept')}/{pair[0]}/{pair[1]}")
        for form in ("apartment", "townhomes"):
            record = forms.get(form) or {}
            out |= {f"form check:{form}/{b['check']}" for b in record.get("binds") or ()}
            out |= {f"form flag:{form}/{f['code']}" for f in record.get("flags") or ()}
    out |= {f"doors:{kind}" for kind in _kinds(_load(row.get("foundation_cap")), "foundation")}
    out |= {f"flag lot:{kind}" for kind in _kinds(_load(row.get("flag_shape")), "shape")}
    drive = drive_kind(row)
    if drive is not None:
        out.add(f"drive:{drive}")
    return out


def choose(
    shows: Mapping[str, Iterable[str]],
    seconds: Mapping[str, float],
    *,
    first: Iterable[str] = (),
    times: int = TWICE,
    most: int | None = None,
    budget: float | None = None,
) -> tuple[list[str], dict[str, list[str]]]:
    """The lots to take, in the order taken, and what each was taken for.

    ``shows`` is each candidate's facets, ``seconds`` what it costs. The lots of ``first`` are taken whatever they
    show. After them the lot with the most still-wanted facets a second goes next, until every facet is held
    ``times`` times (or by every candidate that has it), or ``most`` lots or ``budget`` seconds are reached.
    """
    import heapq

    shows = {lot: set(has) for lot, has in shows.items()}
    held_by = Counter(f for has in shows.values() for f in has)
    want = {f: min(times, n) for f, n in held_by.items()}
    taken: list[str] = []
    why: dict[str, list[str]] = {}
    spent = 0.0

    def take(lot: str) -> None:
        nonlocal spent
        taken.append(lot)
        why[lot] = sorted(f for f in shows[lot] if want[f] > 0)
        spent += seconds.get(lot, 0.0)
        for f in why[lot]:
            want[f] -= 1

    for lot in dict.fromkeys(first):
        if lot in shows:
            take(lot)

    def worth(lot: str) -> float:
        gain = sum(1.0 / held_by[f] ** 0.5 + 0.05 for f in shows[lot] if want[f] > 0)
        return gain / (seconds.get(lot, 0.0) + LOT_OVERHEAD)

    # A lot's worth only falls as others are taken, so the top of the heap, valued again, is the best left.
    heap = [(-worth(lot), lot) for lot in shows if lot not in why]
    heapq.heapify(heap)
    while heap and (most is None or len(taken) < most):
        _, lot = heapq.heappop(heap)
        now = worth(lot)
        if now <= 0:
            continue
        if heap and -heap[0][0] > now:
            heapq.heappush(heap, (-now, lot))
            continue
        if budget is not None and spent + seconds.get(lot, 0.0) > budget:
            continue
        take(lot)
    return taken, why


def read_panel(path: Path = PANEL) -> dict[str, str]:
    """TLID (exact spelling) to why it is in the panel."""
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = {r["TLID"]: r["why"] for r in rows}
    if len(out) != len(rows):
        raise ValueError(f"{path}: a lot is listed twice")
    return out


# --- building it (on the scan server, where the answers are) --------------------------------


def shown(folder: Path) -> Iterator[tuple[str, set[str]]]:
    """Each lot of a run's answers and its facets, read a piece at a time (the full answers are 440,000 lots)."""
    import pyarrow.parquet as pq

    path = Path(folder)
    for piece in pq.ParquetFile(path / "lots.parquet" if path.is_dir() else path).iter_batches(5000):
        for row in piece.to_pylist():
            yield row["TLID"], facets(row)


def _records(folder: Path) -> Any:
    """A traced run's records, a row a lot (``trace/``, as the recorder wrote them)."""
    import pandas as pd

    parts = sorted((Path(folder) / "trace").glob("*.parquet"))
    if not parts:
        raise SystemExit(f"{folder} holds no trace: screen it with FLATS_TRACE=1")
    return pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True).drop_duplicates("TLID")


def ran(folder: Path, code: Path) -> tuple[dict[str, set[str]], dict[str, float]]:
    """What each lot of a traced run (``FLATS_TRACE=1``) ran, as ``ran:unit#statement``, and its seconds."""
    import pandas as pd

    from flats.ingest import trace

    index = trace.SourceIndex.of_tree(Path(code) / "flats")
    names: dict[int, str] = {}
    out: dict[str, set[str]] = {}
    frame = _records(folder)
    for tlid, record in zip(frame["TLID"], frame[trace.COLUMN]):
        got = json.loads(record)
        if got["t"] != index.digest():
            raise SystemExit(f"{folder} was not traced under the code in {code}")
        lines = set()
        for gid in trace.unpack(got["s"]):
            if gid not in names:
                unit, ordinal = index.unit_of_gid(gid)
                names[gid] = f"ran:{unit.key}#{ordinal}"
            lines.add(names[gid])
        out[tlid] = lines
    took = pd.read_parquet(Path(folder) / "timings.parquet", columns=["TLID", "seconds"])
    return out, dict(zip(took["TLID"], took["seconds"].astype(float)))


#: The facets worth a line each in the panel's ``why`` (the rest are counted).
SAID_FIRST = ("zone", "place", "colour", "reason", "flag", "drive", "check", "place+colour", "forms", "access", "doors",
              "place+flag", "fact")


def why_text(reasons: Iterable[str], picked_for: Iterable[str], room: int = 4) -> str:
    """One line: the reasons given, the first few facets the lot was taken for, and how many more."""
    kinds: dict[str, list[str]] = defaultdict(list)
    for f in picked_for:
        kinds[f.split(":", 1)[0]].append(f)
    order = [f for k in SAID_FIRST for f in kinds.pop(k, [])]
    steps = kinds.pop("ran", [])
    order += [f for k in sorted(kinds) for f in kinds[k]]
    said = [*reasons, *order[:room]]
    if len(order) > room:
        said.append(f"{len(order) - room} more shown")
    if steps:
        said.append(f"{len(steps)} steps run")
    return "; ".join(re.sub(r"[;\n]", ",", s) for s in said) or "spread"


def build(args: argparse.Namespace) -> int:
    shows = dict(shown(args.answers))
    seconds: dict[str, float] = {}
    if args.traced:
        steps, seconds = ran(args.traced, args.code)
        shows = {lot: shows[lot] | lines for lot, lines in steps.items() if lot in shows}
    if args.times:
        import pandas as pd

        book = pd.read_parquet(args.times)
        seconds = {**dict(zip(book["TLID"], book["seconds"].astype(float))), **seconds}
    named: dict[str, list[str]] = json.loads(Path(args.named).read_text(encoding="utf-8")) if args.named else {}
    slow = {lot for lot in shows if seconds.get(lot, 0.0) > args.slowest}
    shows = {lot: has for lot, has in shows.items() if lot not in slow}
    taken, why = choose(shows, seconds, first=sorted(named), times=args.times_each, most=args.most, budget=args.budget)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["TLID", "why"])
        writer.writerows([lot, why_text(named.get(lot, ()), why[lot])] for lot in sorted(taken))
    spent = sum(seconds.get(lot, 0.0) for lot in taken)
    print(f"{len(taken):,} lots, {spent / 3600:.2f} worker-hours, from {len(shows):,} candidates "
          f"({len(slow)} left out as slower than {args.slowest:g} s)")
    return 0


def unrun(traced: Path, code: Path, lots: set[str], most: int) -> None:
    """The screen's functions no panel lot ran, told apart by whether another lot of the traced run did."""
    from flats.ingest import trace

    index = trace.SourceIndex.of_tree(Path(code) / "flats")
    frame = _records(traced)
    panel_ran: set[int] = set()
    any_ran: set[int] = set()
    for tlid, record, news in zip(frame["TLID"], frame[trace.COLUMN], frame[trace.SHARED_COLUMN]):
        ids = trace.unpack(json.loads(record)["s"])
        any_ran |= ids
        if tlid in lots:
            panel_ran |= ids
        if isinstance(news, str) and "init" in (told := json.loads(news)):
            ids = trace.unpack(told["init"])
            any_ran |= ids
            panel_ran |= ids
    here, there = ({index.unit_of_gid(g)[0].key for g in ids} for ids in (panel_ran, any_ran))
    files = sorted({key.split(":")[0] for key in there})
    for rel in files:
        units = [u for u in index.units if u.rel == rel and u.name != trace.MODULE]
        steps = sum(s.eventful for u in units for s in u.stmts)
        ran_here = sum(index.gid(u, i) in panel_ran for u in units for i, s in enumerate(u.stmts) if s.eventful)
        if not steps:
            continue
        idle = [u.name + (" (other traced lots ran it)" if u.key in there else "") for u in units if u.key not in here]
        print(f"{rel}: the panel ran {ran_here:,} of {steps:,} steps; {len(idle)} of {len(units)} functions not entered")
        for name in idle[:most]:
            print("   ", name)


def missing(args: argparse.Namespace) -> int:
    """What some lot of ``--all`` shows and fewer than two lots of the panel do."""
    everywhere = Counter(f for _, has in shown(args.all) for f in has)
    lots = set(read_panel(args.panel))
    held = Counter(f for lot, has in shown(args.answers) if lot in lots for f in has)
    kinds: dict[str, list[str]] = defaultdict(list)
    total = Counter(f.split(":", 1)[0] for f in everywhere)
    for f, n in sorted(everywhere.items()):
        if held[f] < min(TWICE, n):
            kinds[f.split(":", 1)[0]].append(f"{f} (panel {held[f]}, all {n})")
    if args.traced:
        unrun(args.traced, args.code, lots, args.show)
    for kind, n in sorted(total.items()):
        short = kinds.get(kind, [])
        print(f"{kind}: {n - len(short)} of {n} held twice (or by every lot that shows it)")
        for line in short[: args.show]:
            print("   ", line)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="choose the lots and write the list")
    b.add_argument("--answers", type=Path, required=True, help="a run's folder (or its lots.parquet)")
    b.add_argument("--traced", type=Path, help="a run screened with FLATS_TRACE=1: only its lots are candidates")
    b.add_argument("--times", type=Path, help="the pool's lot_times.parquet")
    b.add_argument("--named", type=Path, help="JSON: TLID to the reasons it must be in")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--times-each", type=int, default=TWICE)
    b.add_argument("--most", type=int, default=2000)
    b.add_argument("--budget", type=float, default=5400.0, help="worker-seconds in all")
    b.add_argument("--slowest", type=float, default=120.0, help="leave out a lot slower than this, in seconds")
    m = sub.add_parser("missing", help="what the panel does not show")
    m.add_argument("--answers", type=Path, required=True)
    m.add_argument("--all", type=Path, required=True, help="the last full answers")
    m.add_argument("--traced", type=Path, help="a traced run: also list the functions no panel lot ran")
    m.add_argument("--panel", type=Path, default=PANEL)
    m.add_argument("--show", type=int, default=40)
    for command in (b, m):
        command.add_argument("--code", type=Path, default=Path(__file__).resolve().parents[2],
                             help="the checkout the traced run screened with")
    args = ap.parse_args(argv)
    return build(args) if args.command == "build" else missing(args)


if __name__ == "__main__":
    raise SystemExit(main())
