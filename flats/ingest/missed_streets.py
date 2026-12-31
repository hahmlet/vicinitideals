"""Streets beside a lot that its map lines missed (FOLLOWUPS 520).

quadfit s4 makes a lot line a street line where a centreline runs near the
line's middle, where the right-of-way is open across it, or where a street
ends on it. A street along part of a long line, a turning circle or a street
drawn on into the lot passed all three by, and the drive was then put on the
busier street with nothing said (1S2E17BA  -12400: SE Raymond St unseen, the
drive on Foster). s4 now looks for public ground along such a line
(``s4_edges._open_ground``), and ``python s4_edges.py --tlids <list> --out
<file> --unbuilt`` reads the listed lots alone.

The s4 file the scans stand on is not rebuilt for this. :data:`PATH` holds, one
lot a line:

* a lot GREEN when the file was written: its whole new reading (``columns``),
  screened beside s4's own, each as if it were the only one, the worse kept
  (:mod:`flats.ingest.strip_lines`, whose machinery this uses). GREEN is GREEN
  with the street and without it; RED is RED on both;
* any other lot such ground lies beside: a mark alone (``columns`` absent).
  Its answer is what it was, but it is never GREEN on lines known to miss a
  street: :func:`flats.ingest.quadfit._missed_held` holds it for its reading.

Both ways, because neither reading is the surer: the roll may draw street land
the street never took, and a line read as a street's sets other yards. On an s4
file whose lines for a lot are not the ones it was read from, the reading is
not used and the lot is held as a marked one.

``kind`` says what lies there: ``street``, a built public street seen square
out from the line or drawn into the ground beside it, or ``unbuilt``, public
ground with none seen on it. An unbuilt strip counts as a second street, and a
lot it takes out of GREEN is YELLOW with a flag that says so (:func:`flagged`;
Steph 2026-12-24, :data:`UNBUILT_RULING`). :data:`SWITCH` holds that answer.

Not all public ground is an unbuilt street (FOLLOWUPS 534). ``jog`` is a step
in the line of the very street the lot fronts: street line, and no second
street. ``alley`` is a strip of an alley's or a walkway's width that lines up
with no street: an alley line, with the yard an alley line owes. Nothing shows
an alley built on it, so where the code sends a lot on an alley to it for all
its access the lot is never GREEN (FOLLOWUPS 537). ``either`` is such a strip that
lines up with a named street, or widens at one end: an alley, or part of a
street. It is read as a street line, and held where an alley would be
(FOLLOWUPS 572). ``path`` is a public footpath by the city's own street map: its
use is known, so it is no doubt and no alley, and no car comes in over it. Where
the city's code calls a way for walkers a street (:data:`PATH_AS`), the lot is
screened with the line a street line for its yards and without it, and is GREEN
with a note where both are; elsewhere the line stays an ordinary one (Steph
2026-12-28, :data:`PATH_RULING`). ``strip`` is any such ground with another
owner's thin parcel between it and the lot, a city's reserve strip across a
street's end (1S2E15AB  -01600, FOLLOWUPS 591): the lot does not touch that
street, so the map's own lines are the lot's and the line is read as a street's
only as the second reading, as every strip is (:mod:`flats.ingest.strip_lines`,
whose words and plan it takes). A lot beside such a strip and beside other missed
ground as well is marked with the other's kind: it has three readings, and is
screened in none. Ground that is
a railroad's, a freeway's or a trail's, or a piece of somebody's parcel the lot
file dropped, is no kind at all: the line stays the ordinary lot line s4 made
it. Where the records settle none of these it is ``unbuilt``. An ``alley`` or an
``either`` that exists only on the map, no car able to use it, is left out for the
lots :mod:`flats.ingest.map_only_alley` lists (FOLLOWUPS 593). A lot any kind
takes out of GREEN says so in its reasons.

    python -m flats.ingest.missed_streets --s4 s4_lots.parquet --found found.csv \\
        --new subset.parquet
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, Sequence

from flats.ingest import map_only_alley

CONFIG = Path(__file__).resolve().parents[1] / "config"
PATH = CONFIG / "missed_streets.jsonl"
SWITCH = CONFIG / "missed_streets.yaml"

STREET = "street"
UNBUILT = "unbuilt"
JOG = "jog"
ALLEY = "alley"
EITHER = "either"
FOOTPATH = "path"
STRIP = "strip"
#: :data:`SWITCH`'s answers for ``unbuilt`` ground: read both ways as a street
#: is (Steph's rule), or no street at all (its lots are then screened on s4's lines alone).
BOTH = "yellow"
IGNORE = "ignore"

#: The row's mark for a lot with no reading of its own to screen: its kind.
MARK = "street_missed"
#: The row's word for what its second reading is about: its kind.
KIND = "street_missed_kind"
#: What is not settled between the two readings, for the flag a plan is held
#: with where the other is RED (:mod:`flats.ingest.held_plan`).
DOUBTS = {
    STREET: "the lot also lies along a public street its map lines do not show",
    UNBUILT: "an unbuilt public street strip runs along another of the lot's lines and counts as a street",
    ALLEY: "a strip as narrow as an alley or a walkway runs along another of the lot's lines, which its map lines do "
    "not show",
    EITHER: "a strip as narrow as an alley runs along another of the lot's lines, and no record says whether it is an "
    "alley or part of a street",
    FOOTPATH: "a public footpath runs along another of the lot's lines: nobody drives in off it, but the city's code calls "
    "a way for walkers a street, so the yards of a street are owed there",
    JOG: "the lot's own street runs along one more of its lines than its map lines show",
    STRIP: "another owner's strip lies between the lot and a street, and whether the lot fronts that street is not settled",
}
#: Which kind a lot with several is filed under, first come first: the ones that
#: hold a plan (:data:`HOLDS_ACCESS`) before any other.
ORDER = (EITHER, ALLEY, STREET, UNBUILT, FOOTPATH, JOG, STRIP)
#: The kinds that may be an alley, so no plan is GREEN beside one where the code
#: sends a lot on an alley to it for all its access.
HOLDS_ACCESS = frozenset({ALLEY, EITHER})
RULING = "rulings.yaml 2026-12-24-missed-street-both-ways-coordinator-call"


#: What a lot an unbuilt strip took out of GREEN is flagged with.
FLAG = "ACCESS-STREET-UNBUILT"
REASON = "STREET_UNBUILT_STRIP"
UNBUILT_RULING = "rulings.yaml 2026-12-24-unbuilt-street-strip-is-a-street"
#: ... and one that any other kind took out of it.
MISSED_FLAG = "ACCESS-STREET-MISSED"
MISSED_REASON = "STREET_MISSED_COUNTED"
STRIP_RULING = "rulings.yaml 2026-12-23-strip-between-lot-and-street"
KINDS_RULING = "rulings.yaml 2026-12-25-what-is-no-unbuilt-street-coordinator-call"
PATH_RULING = "rulings.yaml 2026-12-28-footpath-is-nothing"
#: What a GREEN beside a footpath says (:func:`noted`): a note, no colour.
PATH_FLAG = "SITE-FOOTPATH-BESIDE"
PATH_REASON = "PUBLIC_FOOTPATH_BESIDE_THE_LOT"
#: :data:`SWITCH`'s answers for a ``path`` by city: its code calls a way for
#: walkers a street, or does not and nothing is asked. A city it does not name
#: is read as the first, the cautious way.
PATH_AS = "path"
IS_STREET = "street"


def flagged(s: Any, kind: str = UNBUILT) -> Any:
    """``s``, the YELLOW answer of a lot GREEN but for ground of ``kind`` beside
    it, saying so. Any other colour is left as it is."""
    from flats.score import flags as flag_plan

    if s.signed.colour is not flag_plan.Colour.yellow:
        return s
    if kind == UNBUILT:
        code, reason, source = FLAG, REASON, (
            "public street land with no street built on it runs along another side of the lot, and counts as a "
            f"second street -- {UNBUILT_RULING}"
        )
    else:
        code, reason, source = MISSED_FLAG, MISSED_REASON, (
            f"{DOUBTS[kind]}; GREEN on the map's lines alone -- "
            f"{ {STREET: RULING, FOOTPATH: PATH_RULING, STRIP: STRIP_RULING}.get(kind, KINDS_RULING)}"
        )
    return _said(s, flag_plan.Flag(code, flag_plan.LOT, reason, source=source))


def said(s: Any, doubt: str, ruling: str) -> Any:
    """``s``, a YELLOW answer of a lot GREEN on the map's lines alone, saying what line they
    miss: :func:`flagged` for a ``doubt`` that is none of :data:`DOUBTS`."""
    from flats.score import flags as flag_plan

    if s.signed.colour is not flag_plan.Colour.yellow:
        return s
    return _said(s, flag_plan.Flag(
        MISSED_FLAG, flag_plan.LOT, MISSED_REASON, source=f"{doubt}; GREEN on the map's lines alone -- {ruling}"
    ))


def _said(s: Any, flag: Any) -> Any:
    reason = flag.by

    def add(x: Any) -> Any:
        return dataclasses.replace(
            x, flags=(*x.flags, flag), reasons=x.reasons if reason in x.reasons else (*x.reasons, reason)
        )

    return dataclasses.replace(s, screening=add(s.screening), signed=add(s.signed))


def noted(s: Any) -> Any:
    """``s`` with :data:`PATH_FLAG` on each GREEN view: a note, no colour."""
    from flats.score import flags as flag_plan

    flag = flag_plan.Flag(
        PATH_FLAG, flag_plan.LOT, PATH_REASON,
        source=(
            "a public footpath runs along one side of the lot; the plan keeps the yards of a street there and brings "
            "no car in off it, its front doors may face it, and the lot has a plan with the path not counted too -- "
            f"{PATH_RULING}"
        ),
    )

    def note(x: Any) -> Any:
        return dataclasses.replace(x, flags=(*x.flags, flag)) if flag_plan.view_green(x) else x

    return dataclasses.replace(s, screening=note(s.screening), signed=note(s.signed))


@lru_cache(maxsize=4)
def paths_as(path: Path = SWITCH) -> Mapping[str, str]:
    """City -> :data:`IS_STREET` or :data:`IGNORE` (:data:`PATH_AS`)."""
    import yaml

    held = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get(PATH_AS) or {}
    out = {str(k): v["as"] for k, v in held.items()}
    if bad := {k: v for k, v in out.items() if v not in (IS_STREET, IGNORE)}:
        raise ValueError(f"{path}: a path is {IS_STREET} or {IGNORE}, not {bad}")
    return out


def unbuilt_as(path: Path = SWITCH) -> str:
    """:data:`SWITCH`'s answer."""
    import yaml

    got = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get(UNBUILT)
    if got not in (BOTH, IGNORE):
        raise ValueError(f"{path}: unbuilt is {BOTH} or {IGNORE}, not {got!r}")
    return got


@lru_cache(maxsize=4)
def _held(path: Path, unbuilt: str) -> Mapping[str, Mapping[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            got = json.loads(line)
            if got["kind"] not in DOUBTS:
                raise ValueError(f"{path}: {got['tlid']} is of no kind known ({got['kind']!r})")
            if got["tlid"] in out:
                raise ValueError(f"{path}: {got['tlid']} is read twice")
            if got["kind"] == UNBUILT and unbuilt == IGNORE:
                continue
            if got["kind"] == FOOTPATH and paths_as().get(got.get("place", "")) == IGNORE:
                continue
            if map_only_alley.set_aside(got):
                continue
            out[got["tlid"]] = {"was": None, "columns": None, **got}
    return out


def load(path: Path = PATH, unbuilt: str | None = None) -> Mapping[str, Mapping[str, Any]]:
    """TLID (as s4 spells it) -> ``{kind, was, columns}``, the lots
    :data:`SWITCH` and :mod:`flats.ingest.map_only_alley` leave out left out."""
    return _held(path, unbuilt_as() if unbuilt is None else unbuilt)


def build(old: Any, found: Mapping[str, str], new: Any) -> list[dict[str, Any]]:
    """The file's rows: every lot of ``found`` (TLID -> kind), with its reading
    where ``new`` (s4's subset file) holds one whose lines differ from
    ``old``'s, else its mark. A lot of another kind with a :data:`STRIP` line as
    well gets a mark alone: neither of two readings has the one line and not the
    other."""
    from flats.ingest.strip_lines import COLUMNS, _records, lines_key

    was = {r["TLID"]: r for r in _records(old)}
    rows = []
    read = {r["TLID"]: r for r in _records(new)}
    behind = {t for t, g in zip(new["TLID"], new["open_ground_json"]) if STRIP in (json.loads(g or "[]") or [])} \
        if "open_ground_json" in new.columns else set()
    for tlid, kind in sorted(found.items()):
        row: dict[str, Any] = {"tlid": tlid, "kind": kind}
        got, before = read.get(tlid), was.get(tlid)
        if kind != STRIP and tlid in behind:
            got = None
        if got is not None and before is not None and got["edges_json"] != before["edges_json"] and got["tier"] != "D":
            row["was"] = lines_key(before["edges_json"])
            row["columns"] = {c: got[c] for c in COLUMNS if c in got and got[c] != before.get(c)}
        rows.append(row)
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    import csv

    import pandas as pd

    from flats.ingest.strip_lines import COLUMNS, _plain

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--s4", type=Path, required=True, help="the s4_lots.parquet the scans stand on")
    ap.add_argument("--found", type=Path, required=True, help="CSV tlid,kind: every lot with such ground beside it")
    ap.add_argument("--new", type=Path, required=True, help="s4_edges.py --tlids --unbuilt's file, of the GREEN ones")
    ap.add_argument("--out", type=Path, default=PATH)
    args = ap.parse_args(argv)
    with args.found.open(encoding="utf-8", newline="") as fh:
        found = {r["tlid"]: r["kind"] for r in csv.DictReader(fh)}
    new = pd.read_parquet(args.new)
    old = pd.read_parquet(args.s4, columns=["TLID", *COLUMNS], filters=[("TLID", "in", list(new["TLID"]))])
    got = build(old, found, new)
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        for r in got:
            fh.write(json.dumps(r, separators=(",", ":"), default=_plain) + "\n")
    print(f"{len(got):,} lots: {sum('columns' in r for r in got):,} read both ways, the rest marked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
