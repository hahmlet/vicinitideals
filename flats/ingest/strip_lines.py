"""Street lines that another owner's strip cuts off, put right lot by lot.

A tax parcel a foot or two wide sometimes lies between a lot and the street:
the reserve strip or street plug a subdivider deeded to a city, or a sliver a
county holds for unpaid tax. The lot does not touch the street there. quadfit
s4 sampled the ground two feet outside each lot line and stepped over
anything thinner, so it called such a line a street line (FOLLOWUPS 331).
s4 now looks for the strip (``s4_edges._strip_mid``), and
``python s4_edges.py --tlids <list> --out <file>`` reads the listed lots alone.

The s4 file a county scan stands on is hours of work and is shared by every
release since, so it is not rebuilt for this. :data:`PATH` holds the new
reading of the affected lots only, one lot a line, and :func:`apply` lays it
over the s4 rows as they are read (the strip CLOSED: that line is an ordinary
lot line). Each reading names the lot lines it was
made from (``was``): on an s4 file whose lines for the lot are any other, a
rebuilt one included, the reading is not used and the file speaks for itself.

No lot is turned RED on a strip alone, because the owner of a strip can let
the lot across it, and none is turned GREEN by one, because a street line read
as a side line sets a smaller yard. So every screen reads the lot BOTH ways: s4's
own reading (the strip OPEN: it counts as street) rides beside the closed one
(:data:`OPEN`, :func:`both`), :func:`two_readings` makes it the lot's second
reading, and :func:`screened` puts each through the whole screen as the lot's
only one. GREEN is GREEN on each alone, RED is RED on both, and any other lot
is YELLOW (:func:`flats.ingest.quadfit._strip_worse`). Until 2026-12-24 the two
were compared once, in the trial that wrote the file, and later rule changes
turned the closed reading GREEN on lots nobody had screened open
(1N2E36CB -00100, 1N2E36DB -04200).

A lot with no street line left has one reading to screen, s4's, and is marked
(:data:`UNSURE`); a lot that carries another second reading already (a private
drive's line, a freeway's) is not screened four ways. Both are held as lots
whose street is unconfirmed.

A GREEN lot shows the closed reading's plan, whose drive never crosses the strip.

    python -m flats.ingest.strip_lines --s4 s4_lots.parquet --new subset.parquet \\
        --strips strips.csv

The same two readings serve a lot whose map lines missed a street
(:mod:`flats.ingest.missed_streets`, FOLLOWUPS 520): :func:`readings` holds both
files' lots, and there the new reading has the street and s4's has not. Where
that street lies behind a strip (:data:`missed_streets.STRIP`, FOLLOWUPS 591) s4's
own lines are the lot's, the strip closed, and the new reading is the open one.

A strip the lot's own owner holds is not in anybody's way, so a lot with no
other is left out. s4 itself cannot tell (it holds no owners) and cuts there.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from flats.ingest import missed_streets

PATH = Path(__file__).resolve().parents[1] / "config" / "strip_lines.jsonl"

#: The row's mark for a lot with no street line but the one behind a strip.
UNSURE = "strip_unsure"
#: The row's other reading: the same lot's whole row, on s4's own lines.
OPEN = "strip_open"
#: What nobody settled between the two readings, in the words of the flag a
#: plan is held with where the other reading is RED (:mod:`flats.ingest.held_plan`).
DOUBT = "whether the lot fronts the street behind another owner's strip is not settled"
#: The s4 columns a street line's class reaches. Everything else on the row
#: (the zone, the roll, the outline) is the same lot either way.
COLUMNS: tuple[str, ...] = (
    "tier",
    "tier_why",
    "lines_by",
    "rear_lines_json",
    "frontage_ft",
    "lot_width_ft",
    "lot_depth_ft",
    "lot_widths_json",
    "edges_json",
    "front_bearings_json",
    "fronts_cul_de_sac",
    "neighbour_zones_json",
    "park_across_json",
    "alley_width_ft",
    "alley_cover_json",
    "street_across_json",
    "street_kind_json",
    "sans_drive_json",
)


def lines_key(edges_json: Any) -> str:
    """The lot lines a reading was made from, as a short name."""
    return hashlib.sha256(str(edges_json or "").encode()).hexdigest()[:12]


def load(path: Path = PATH) -> dict[str, dict[str, Any]]:
    """TLID (as s4 spells it) -> ``{was, strips, columns}``; ``columns`` is
    null where the lot keeps its s4 reading and is marked."""
    out: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                got = json.loads(line)
                if got["tlid"] in out:
                    raise ValueError(f"{path}: {got['tlid']} is read twice")
                out[got["tlid"]] = got
    return out


def readings() -> dict[str, Mapping[str, Any]]:
    """Every lot read again: :func:`load`'s and :func:`flats.ingest.
    missed_streets.load`'s. A lot of both keeps its strip's readings and takes
    the other's mark."""
    out: dict[str, Mapping[str, Any]] = dict(missed_streets.load())
    for tlid, got in load().items():
        also = out.get(tlid)
        out[tlid] = got if also is None else {**got, "mark": also["kind"]}
    return out


def _used(got: Mapping[str, Any], edges_json: Any) -> bool:
    """Whether ``got`` was made from the lot lines ``edges_json`` holds."""
    return got["was"] == lines_key(edges_json)


def _mark(got: Mapping[str, Any], edges_json: Any) -> str | None:
    """The kind of street a lot's lines are known to miss with no reading of it
    to screen: none was made, or it was made from other lines."""
    if "kind" in got:
        return None if got["columns"] is not None and _used(got, edges_json) else got["kind"]
    return got.get("mark")


def _strip_opens(got: Mapping[str, Any]) -> bool:
    """Whether ``got`` is the reading with the strip OPEN and s4's own the closed one."""
    return got.get("kind") == missed_streets.STRIP


def _laid(frame: Any, at: Mapping[int, Mapping[str, Any]]) -> Any:
    """``frame`` (a copy already) with each row of ``at`` given its new columns."""
    for column in COLUMNS:
        if column not in frame.columns:
            continue
        values = frame[column].astype(object).to_list()
        for i, new in at.items():
            if column in new:
                values[i] = new[column]
        frame[column] = values
    return frame


def _objects(values: Mapping[int, str], frame: Any) -> Any:
    """A column of ``frame`` holding ``values`` by row and None elsewhere: a
    NaN there would read as a mark."""
    import pandas as pd

    return pd.Series([values.get(i) for i in range(len(frame))], index=frame.index, dtype=object)


def apply(frame: Any, readings: Mapping[str, Mapping[str, Any]] | None = None) -> Any:
    """``frame`` (s4 rows, any subset of the columns that holds ``TLID`` and
    ``edges_json``) with the affected lots' new readings laid over it. A street
    behind a strip is none of the lot's lines: those stay s4's (:func:`both`)."""
    readings = _all() if readings is None else readings
    if "edges_json" not in frame.columns or not readings:
        return frame
    named = [(i, readings[t], frame["edges_json"].iat[i]) for i, t in enumerate(frame["TLID"]) if t in readings]
    hit = [i for i, got, edges in named if _used(got, edges) and not _strip_opens(got)]
    marks = {i: mark for i, got, edges in named if (mark := _mark(got, edges))}
    if not hit and not marks:
        return frame
    frame = frame.copy()
    if marks:
        frame[missed_streets.MARK] = _objects(marks, frame)
    tlids = [frame["TLID"].iat[i] for i in hit]
    kinds = {i: readings[t]["kind"] for i, t in zip(hit, tlids) if "kind" in readings[t]}
    if kinds:
        frame[missed_streets.KIND] = _objects(kinds, frame)
    bare = [i for i, t in zip(hit, tlids) if readings[t]["columns"] is None]
    if bare:
        mark = [False] * len(frame)
        for i in bare:
            mark[i] = True
        frame[UNSURE] = mark
    return _laid(frame, {i: readings[t]["columns"] for i, t in zip(hit, tlids) if readings[t]["columns"] is not None})


def both(frame: Any, readings: Mapping[str, Mapping[str, Any]] | None = None) -> tuple[Any, int]:
    """:func:`apply`'s frame, with each lot it read again a second time at the
    end, as s4 wrote it, and how many those are; a street behind a strip is on
    that second row alone. Every column still to be measured off the lines is
    then measured on each reading's own."""
    import pandas as pd

    readings = _all() if readings is None else readings
    if not len(frame) or "edges_json" not in frame.columns or not readings:
        return frame, 0
    got = apply(frame, readings)
    again = [
        readings[t]["columns"] is not None and _used(readings[t], e) if t in readings else False
        for t, e in zip(frame["TLID"], frame["edges_json"])
    ]
    opened = frame[again].copy()
    _laid(opened, {
        i: readings[t]["columns"] for i, t in enumerate(opened["TLID"]) if _strip_opens(readings[t])
    })
    return (pd.concat([got, opened], ignore_index=True), len(opened)) if len(opened) else (got, 0)


def fold(rows: list[dict[str, Any]], opened: int) -> list[dict[str, Any]]:
    """``rows`` with each of the last ``opened`` put on its lot's own row
    (:data:`OPEN`): one row a lot again. In place."""
    if opened:
        second = {r["TLID"]: r for r in rows[-opened:]}
        del rows[-opened:]
        for r in rows:
            if r["TLID"] in second:
                r[OPEN] = second.pop(r["TLID"])
        if second:
            raise ValueError(f"strip readings of lots not in the rows: {sorted(second)[:5]}")
    return rows


def unfold(rows: list[dict[str, Any]]) -> int:
    """:func:`fold` undone in place, so whatever reads a row's lines reads both
    readings' rows; how many were put at the end."""
    opened = [r.pop(OPEN) for r in rows if r.get(OPEN)]
    rows.extend(opened)
    return len(opened)


def two_readings(closed: Any, opened: Any, kind: str = "") -> Any:
    """``closed`` (a :class:`flats.ingest.quadfit.QuadfitLot`) with ``opened``
    as its second reading, the worse kept; where either has a second reading
    of its own, ``closed`` held as a lot whose street is unconfirmed. ``kind``
    names the street a lot's lines missed, where that is what parts the two:
    there it is s4's own reading that is kept, for
    :func:`flats.ingest.quadfit._missed_held` to hold as it does a marked lot.
    The new one alone turned 21E12CD04300 RED on a street nobody has built."""
    if closed.second is None and opened.second is None:
        return dataclasses.replace(
            closed, strip_reading=kind or "closed", second=dataclasses.replace(opened, strip_reading="open")
        )

    if kind:
        return opened

    def held(lot: Any) -> Any:
        return dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, street_unconfirmed=True))

    return dataclasses.replace(held(closed), second=None if closed.second is None else held(closed.second))


def doubt_of(lot: Any) -> str:
    """What is not settled between ``lot``'s two readings."""
    return missed_streets.DOUBTS.get(getattr(lot, "strip_reading", ""), DOUBT)


def screened(
    lot: Any, designs: Sequence[Any], screen: Callable[[Any, Sequence[Any]], list[Any]],
    worse: Callable[[Any, Any], Any],
) -> list[Any]:
    """``screen(lot, designs)``, every check and search of it; on a lot read
    both ways, once for each reading as if it were the only one, and the
    ``worse`` of the two (closed first), design by design. Neither reading
    sees the other: a plan found for one is never what the other is GREEN on."""
    if not lot.strip_reading or lot.second is None:
        return screen(lot, designs)
    closed = screen(dataclasses.replace(lot, second=None), designs)
    opened = screen(lot.second, designs)
    return [worse(a, b) for a, b in zip(closed, opened, strict=True)]


#: :func:`readings`, under a name :func:`apply`'s own argument does not hide.
_all = readings


def build(
    old: Any, new: Any, strips: Mapping[str, Sequence[str]],
    own: Mapping[str, Sequence[str]] | None = None,
) -> list[dict[str, Any]]:
    """The readings that differ: ``old`` and ``new`` are s4 frames of the
    same lots, ``strips`` the parcels in the way of each, ``own`` those of
    them the lot's own owner holds. A lot whose lines are the same is left
    out, and so is one with nobody else's strip in its way: that is one
    owner's ground to the street."""
    own = own or {}
    was = {r["TLID"]: r for r in _records(old)}
    out = []
    for row in _records(new):
        before = was[row["TLID"]]
        changed = {c: row[c] for c in COLUMNS if c in row and row[c] != before.get(c)}
        between = set(strips.get(row["TLID"], ()))
        if row["edges_json"] == before["edges_json"] or (between and between <= set(own.get(row["TLID"], ()))):
            continue
        out.append({
            "tlid": row["TLID"],
            "was": lines_key(before["edges_json"]),
            "strips": sorted(between),
            "columns": None if row["tier"] == "D" else changed,
        })
    return sorted(out, key=lambda r: r["tlid"])


def _records(frame: Any) -> list[dict[str, Any]]:
    keep = frame[[c for c in ("TLID", *COLUMNS) if c in frame.columns]].astype(object)
    return keep.where(keep.notna(), None).to_dict("records")


def main(argv: Sequence[str] | None = None) -> int:
    import csv

    import pandas as pd

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--s4", type=Path, required=True, help="the s4_lots.parquet the scans stand on")
    ap.add_argument("--new", type=Path, required=True, help="s4_edges.py --tlids --out's file")
    ap.add_argument("--strips", type=Path, required=True, help="CSV lot,strip,same_owner (yes or no): the parcels in the way")
    ap.add_argument("--out", type=Path, default=PATH)
    args = ap.parse_args(argv)
    new = pd.read_parquet(args.new)
    old = pd.read_parquet(args.s4, columns=["TLID", *COLUMNS], filters=[("TLID", "in", list(new["TLID"]))])
    strips: dict[str, set[str]] = {}
    own: dict[str, set[str]] = {}
    with args.strips.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            strips.setdefault(r["lot"], set()).add(r["strip"])
            if r["same_owner"] == "yes":
                own.setdefault(r["lot"], set()).add(r["strip"])
    got = build(old, new, {k: sorted(v) for k, v in strips.items()}, {k: sorted(v) for k, v in own.items()})
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        for r in got:
            fh.write(json.dumps(r, separators=(",", ":"), default=_plain) + "\n")
    print(f"{len(got):,} of {len(new):,} lots read differently; "
          f"{sum(r['columns'] is None for r in got):,} of them have no street line left and keep their s4 reading, marked unsure")
    return 0


def _plain(v: Any) -> Any:
    """numpy's own numbers and booleans as Python's."""
    return v.item()


if __name__ == "__main__":
    sys.exit(main())
