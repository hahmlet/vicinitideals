"""A private lane beside a lot as a street for its yards, its front line and its drive (FOLLOWUPS 644).

Most codes here call a private way a street: Oregon City's is "a public or private way" that is the
way in to one or more lots. The lot table takes its street lines from Metro's file, which
misses many such lanes. 160 Barker Rd (32E06BB03001) has a shared lane along one side, so it
is a corner lot and owes 10 ft there; the building stood 8.6 ft off and the lot was GREEN.
:mod:`flats.ingest.side_lanes` lists the lanes. Before this only the windows were asked of them,
and only in the places with a window rule.

**Which lane is a street** (:func:`streets`): the place's own words and count, ``places`` in
``lane_streets.yaml``, each with its code line. A drive to one home is none (rulings.yaml
``2026-12-30-drive-to-one-home-is-no-street``), and a condominium's own drive, a way
inside one site and a footpath are none either, as the windows read them.

**Both ways, the worse kept.** The lot is screened as it always was. Only where that is GREEN is
the whole of it screened once more on the row with the lane's lines a street's (:data:`LANED`),
as a lot of its own: a line of kind :data:`KIND` owes a street's yards, can be the front, and moves the
rear line; nobody drives in off it, for no right to use it is known. GREEN is GREEN on
both, and shows the plan found with the lane a street. YELLOW or RED with the lane is YELLOW
(:func:`flats.ingest.quadfit._lane_worse`): never RED for the lane, because the map does not say
who has a right to it or how many homes use it. An answer that is not GREEN without the
lane is what it was, so nothing here makes a lot GREEN.

:data:`PATH` holds those rows' street columns, one lot a line, made by ``s4_edges.py --lanes`` from the
lot table the scans stand on (``was``: its lines, :func:`flats.ingest.strip_lines.lines_key`). It
holds the lots that could be GREEN. Any other lot beside such a lane, or one whose lines have
moved since, carries :data:`UNREAD`: were it GREEN, it is held YELLOW for its reading.

The drive's distance from the lane is not read here: the lane's mouth is a corner in
:mod:`flats.ingest.lane_mouths`, by the same counts.

    python -m flats.ingest.lane_streets list --s4 s4_lots.parquet --lots lots.txt --out add.jsonl
    python "Lot Analysis/quadfit/s4_edges.py" --s4 s4_lots.parquet --lanes add.jsonl --out laned.parquet
    python -m flats.ingest.lane_streets build --s4 s4_lots.parquet --new laned.parquet
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from flats.ingest import side_lanes

CONFIG = Path(__file__).resolve().parents[1] / "config"
PATH = CONFIG / "lane_streets.jsonl"
PLACES = CONFIG / "lane_streets.yaml"

#: The lane's word in ``street_kind_json``: a street for the yards, no way in for a car.
KIND = "lane"
#: The row's second row, the lot with the lane's lines a street's.
LANED = "lane_street"
#: The row's mark for a lot beside such a lane with no second row to screen.
UNREAD = "lane_street_unread"
#: The columns with one value a lot line, held in :data:`PATH` as the values that change.
BY_LINE = frozenset({"edges_json", "street_across_json", "neighbour_zones_json", "park_across_json", "street_kind_json"})
RULING = "rulings.yaml 2026-12-30-shared-lane-both-ways-coordinator-call"
DOUBT = (
    "a private lane for two or more homes runs along another of the lot's lines, which its map lines do not show, and "
    "the city's code calls such a way a street"
)


@lru_cache(maxsize=2)
def _places(path: Path = PLACES) -> tuple[Mapping[str, Any], frozenset[str], Any]:
    """Layer -> the :class:`flats.ingest.window_check.Lane` that says which lane is a street
    there, the layers where one moves no yard (``yards: false``), and the window rules."""
    import yaml

    from flats.ingest.window_check import Lane, load_rules

    rules = load_rules()
    held = rules.lanes
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    still: set[str] = set()
    for layer, row in doc["places"].items():
        if layer in doc["left_out"]:
            raise ValueError(f"{path}: {layer} is a place and left out")
        own = not row.get("window", False)
        if own != ("from_lots" in row) or ((own or not row.get("yards", True)) and not (row.get("cite") and row.get("quote"))):
            raise ValueError(f"{path}: {layer}: its own count, cited and quoted, or the window rule's")
        if own:
            if row["from_lots"] < 2 or row["ground"] not in ("any", side_lanes.TRACT):
                raise ValueError(f"{path}: {layer}: a lane to one home is no street, and its ground is any or tract")
            ground = side_lanes.TRACT if row["ground"] == side_lanes.TRACT else side_lanes.LOT
            out[layer] = Lane(row["from_lots"], ground, row["cite"], row["quote"])
        elif layer not in held or not held[layer].from_lots:
            raise ValueError(f"{path}: {layer}: no window rule counts a lane there")
        else:
            out[layer] = held[layer]
        if not row.get("yards", True):
            still.add(layer)
    if missed := sorted(k for k, lane in held.items() if lane.from_lots and k not in out):
        raise ValueError(f"{path}: {missed} count a lane for windows and are not named")
    return out, frozenset(still), rules


def listed() -> Mapping[str, Any]:
    """Every place whose code calls a private way a street, and by which count."""
    return _places()[0]


def moves_yards(layer: str | None) -> bool:
    """Whether a lane that is a street moves the yards in ``layer``."""
    return layer in listed() and layer not in _places()[1]


def streets(tlid: str, layer: str | None) -> list[dict[str, Any]]:
    """The private lanes beside a lot that its place's code calls streets."""
    lane = listed().get(str(layer))
    if lane is None:
        return []
    return [x for x in _places()[2].ways(tlid, side_lanes.load().get(tlid.rstrip(), ())) if lane.counts(x)]


def add(tlid: str, layer: str | None, edges: Sequence[Sequence[Any]]) -> list[int]:
    """Which of a lot's ordinary lines (``edges_json``) become a street's. Its alleys stay alleys."""
    if not moves_yards(layer):
        return []
    at = {k for lane in streets(tlid, layer) for k in side_lanes.matched(edges, lane)}
    return sorted(k for k in at if edges[k][4] not in ("F", "A"))


@lru_cache(maxsize=2)
def load(path: Path = PATH) -> Mapping[str, Mapping[str, Any]]:
    """TLID (no trailing spaces) -> ``{was, columns}`` (:func:`_whole` reads a column)."""
    out: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as fh:
        for text in fh:
            got = json.loads(text)
            if got["tlid"] in out:
                raise ValueError(f"{path}: {got['tlid']} is read twice")
            out[got["tlid"]] = got
    return out


def _layer(place: Any) -> str | None:
    from flats.encode.port_quadfit import layer_id_for

    try:
        return layer_id_for(str(place))
    except KeyError:
        return None


def _changes(column: str, new: Any, old: Any) -> Any:
    """A column that is one list parallel to the lot's lines (:data:`BY_LINE`) as ``{line: value}``,
    the lines that differ alone, a line of ``edges_json`` by its letter; any other as it is."""
    if column not in BY_LINE or not isinstance(new, str) or not isinstance(old, str):
        return new
    a, b = json.loads(new), json.loads(old)
    if not isinstance(a, list) or not isinstance(b, list) or len(a) != len(b):
        return new
    return {str(i): x[4] if column == "edges_json" else x for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y}


def _whole(column: str, held: Any, row: Any) -> Any:
    """:func:`_changes` undone over ``row``, the lot table's own value."""
    if not isinstance(held, dict):
        return held
    got = json.loads(row)
    for i, x in held.items():
        got[int(i)] = [*got[int(i)][:4], x, *got[int(i)][5:]] if column == "edges_json" else x
    return json.dumps(got)


def both(frame: Any, readings: Mapping[str, Mapping[str, Any]] | None = None) -> tuple[Any, int]:
    """``frame`` (s4 rows) with each lot beside such a lane a second time at the end, the lane's
    lines a street's, and how many those are; a lot with no reading to put there is marked. Before
    :func:`flats.ingest.strip_lines.both`: a lot whose lines miss another street as well is held
    on its second row by that one's mark, for no row has both."""
    import pandas as pd

    from flats.ingest.strip_lines import _laid, _objects, lines_key

    readings = load() if readings is None else readings
    if not len(frame) or not {"edges_json", "jurisdiction"} <= set(frame.columns):
        return frame, 0
    beside = side_lanes.load()
    marks: dict[int, str] = {}
    at: list[int] = []
    for i, (tlid, place, edges) in enumerate(zip(frame["TLID"], frame["jurisdiction"], frame["edges_json"], strict=True)):
        key = str(tlid).rstrip()
        if key not in beside or not isinstance(edges, str) or not edges:
            continue
        layer = _layer(place)
        if not moves_yards(layer) or not streets(key, layer):
            continue
        got = readings.get(key)
        if got is not None and got["was"] == lines_key(edges) and all(
            isinstance(frame[c].iloc[i], str) for c, x in got["columns"].items() if isinstance(x, dict) and c in frame.columns
        ):
            at.append(i)
        elif add(key, layer, json.loads(edges)) or not any(
            side_lanes.matched(json.loads(edges), x) for x in streets(key, layer)
        ):
            # Its lines are ordinary ones still, or lie nowhere the lane was found.
            marks[i] = "yes"
    if not at and not marks:
        return frame, 0
    laned = frame.iloc[at].copy()
    if marks:
        frame = frame.copy()
        frame[UNREAD] = _objects(marks, frame)
    if not at:
        return frame, 0
    _laid(laned, {
        i: {c: _whole(c, x, row[c]) for c, x in readings[str(row["TLID"]).rstrip()]["columns"].items() if c in row}
        for i, row in enumerate(laned.to_dict("records"))
    })
    return pd.concat([frame, laned], ignore_index=True), len(laned)


def fold(rows: list[dict[str, Any]], laned: int) -> list[dict[str, Any]]:
    """``rows`` with each of the last ``laned`` put on its lot's own row (:data:`LANED`). In place."""
    if laned:
        second = {r["TLID"]: r for r in rows[-laned:]}
        del rows[-laned:]
        for r in rows:
            if r["TLID"] in second:
                r[LANED] = second.pop(r["TLID"])
        if second:
            raise ValueError(f"lane readings of lots not in the rows: {sorted(second)[:5]}")
    return rows


def unfold(rows: list[dict[str, Any]]) -> int:
    """:func:`fold` undone in place, so whatever reads a row's lines reads both; how many were
    put at the end."""
    laned = [r.pop(LANED) for r in rows if r.get(LANED)]
    rows.extend(laned)
    return len(laned)


# --- the file ----------------------------------------------------------------------


def to_read(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """What ``s4_edges.py --lanes`` is asked for: of ``rows`` (TLID, jurisdiction, edges_json)
    each lot with a line to turn, and which."""
    from flats.ingest.strip_lines import lines_key

    out = []
    for r in rows:
        at = add(str(r["TLID"]).rstrip(), _layer(r["jurisdiction"]), json.loads(r["edges_json"] or "[]"))
        if at:
            out.append({"tlid": str(r["TLID"]), "was": lines_key(r["edges_json"]), "add": at})
    return out


def build(old: Any, new: Any) -> list[dict[str, Any]]:
    """The file's rows: of the same lots, ``new``'s columns that ``old`` (s4's) has not."""
    from flats.ingest.strip_lines import COLUMNS, _records, lines_key

    was = {r["TLID"]: r for r in _records(old)}
    return [
        {"tlid": str(r["TLID"]).rstrip(), "was": lines_key(before["edges_json"]),
         "columns": {c: _changes(c, r[c], before.get(c)) for c in COLUMNS if c in r and r[c] != before.get(c)}}
        for r in sorted(_records(new), key=lambda r: str(r["TLID"])) for before in [was[r["TLID"]]]
        if r["edges_json"] != before["edges_json"]
    ]


def main(argv: Sequence[str] | None = None) -> int:
    import pandas as pd
    import pyarrow.parquet as pq

    from flats.ingest.strip_lines import COLUMNS, _plain

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    ap.add_argument("step", choices=("list", "build"))
    ap.add_argument("--s4", type=Path, required=True, help="the lot table the scans stand on")
    ap.add_argument("--lots", type=Path, help="list: the lots to read, one TLID a line (those not RED)")
    ap.add_argument("--new", type=Path, help="build: s4_edges.py --lanes's file")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if args.step == "list":
        want = {t.rstrip() for t in args.lots.read_text(encoding="utf-8").splitlines() if t.strip()}
        got = [
            x for batch in pq.ParquetFile(args.s4).iter_batches(5000, columns=["TLID", "jurisdiction", "edges_json"])
            for x in to_read([r for r in batch.to_pylist() if str(r["TLID"]).rstrip() in want])
        ]
        print(f"{len(got):,} of {len(want):,} lots have a line beside a private lane their code calls a street")
    else:
        new = pd.read_parquet(args.new)
        old = pd.read_parquet(args.s4, columns=["TLID", *COLUMNS], filters=[("TLID", "in", list(new["TLID"]))])
        got = build(old, new)
        print(f"{len(got):,} lots read again with a private lane a street")
    with (args.out or PATH).open("w", encoding="utf-8", newline="\n") as fh:
        for r in got:
            fh.write(json.dumps(r, separators=(",", ":"), default=_plain) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
