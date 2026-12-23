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
over the s4 rows as they are read. Each reading names the lot lines it was
made from (``was``): on an s4 file whose lines for the lot are any other, a
rebuilt one included, the reading is not used and the file speaks for itself.

No lot is turned RED on a strip alone, because the owner of a strip can let
the lot across it, and none is turned GREEN by one, because a street line read
as a side line sets a smaller yard. So a lot with no street line left, and a
lot the screen turns RED or GREEN on the new lines when it was not before
(:func:`split`: the listed lots screened both ways), keeps its s4 reading and
is marked (:data:`UNSURE`), and :func:`flats.ingest.quadfit.lot_from_row`
holds it as a lot whose street is unconfirmed.

    python -m flats.ingest.strip_lines --s4 s4_lots.parquet --new subset.parquet \\
        --strips strips.csv --before lots.parquet --after lots.parquet

A strip the lot's own owner holds is not in anybody's way, so a lot with no
other is left out. s4 itself cannot tell (it holds no owners) and cuts there.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Collection, Mapping, Sequence

PATH = Path(__file__).resolve().parents[1] / "config" / "strip_lines.jsonl"

#: The row's mark for a lot whose answer rests on whether a line behind a
#: strip is a street line.
UNSURE = "strip_unsure"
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


def apply(frame: Any, readings: Mapping[str, Mapping[str, Any]] | None = None) -> Any:
    """``frame`` (s4 rows, any subset of the columns that holds ``TLID`` and
    ``edges_json``) with the affected lots' new readings laid over it."""
    readings = load() if readings is None else readings
    if "edges_json" not in frame.columns or not readings:
        return frame
    hit = [
        i for i, t in enumerate(frame["TLID"])
        if t in readings and readings[t]["was"] == lines_key(frame["edges_json"].iat[i])
    ]
    if not hit:
        return frame
    frame = frame.copy()
    tlids = [frame["TLID"].iat[i] for i in hit]
    bare = [i for i, t in zip(hit, tlids) if readings[t]["columns"] is None]
    if bare:
        mark = [False] * len(frame)
        for i in bare:
            mark[i] = True
        frame[UNSURE] = mark
    for column in COLUMNS:
        if column not in frame.columns:
            continue
        values = frame[column].astype(object).to_list()
        for i, t in zip(hit, tlids):
            new = readings[t]["columns"]
            if new is not None and column in new:
                values[i] = new[column]
        frame[column] = values
    return frame


def build(
    old: Any, new: Any, strips: Mapping[str, Sequence[str]],
    own: Mapping[str, Sequence[str]] | None = None, unsure: Collection[str] = (),
) -> list[dict[str, Any]]:
    """The readings that differ: ``old`` and ``new`` are s4 frames of the
    same lots, ``strips`` the parcels in the way of each, ``own`` those of
    them the lot's own owner holds. A lot whose lines are the same is left
    out, and so is one with nobody else's strip in its way: that is one
    owner's ground to the street. ``unsure`` is :func:`split`'s lots."""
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
            "columns": None if row["tier"] == "D" or row["TLID"] in unsure else changed,
        })
    return sorted(out, key=lambda r: r["tlid"])


def split(before: Any, after: Any) -> set[str]:
    """The lots the screen turned RED or GREEN on the new lines: ``before``
    and ``after`` are its answers without and with the readings."""
    def best(frame: Any) -> dict[str, str]:
        rank = {"green": 0, "yellow": 1, "red": 2}
        out: dict[str, str] = {}
        for t, c in zip(frame["TLID"], frame["colour"]):
            if t not in out or rank[c] < rank[out[t]]:
                out[t] = c
        return out

    was = best(before)
    return {t for t, c in best(after).items() if c != "yellow" and was.get(t) not in (None, c)}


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
    ap.add_argument("--before", type=Path, help="the listed lots' answers (lots.parquet) without the readings")
    ap.add_argument("--after", type=Path, help="and with them; without the two, only lots with no street are marked")
    ap.add_argument("--out", type=Path, default=PATH)
    args = ap.parse_args(argv)
    new = pd.read_parquet(args.new)
    old = pd.read_parquet(args.s4, columns=["TLID", *COLUMNS], filters=[("TLID", "in", list(new["TLID"]))])
    if (args.before is None) != (args.after is None):
        ap.error("--before and --after go together")
    answers = ["TLID", "colour"]
    unsure = split(pd.read_parquet(args.before, columns=answers), pd.read_parquet(args.after, columns=answers)) \
        if args.before else set()
    strips: dict[str, set[str]] = {}
    own: dict[str, set[str]] = {}
    with args.strips.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            strips.setdefault(r["lot"], set()).add(r["strip"])
            if r["same_owner"] == "yes":
                own.setdefault(r["lot"], set()).add(r["strip"])
    got = build(old, new, {k: sorted(v) for k, v in strips.items()}, {k: sorted(v) for k, v in own.items()}, unsure)
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        for r in got:
            fh.write(json.dumps(r, separators=(",", ":"), default=_plain) + "\n")
    print(f"{len(got):,} of {len(new):,} lots read differently; "
          f"{sum(r['columns'] is None for r in got):,} of them keep their s4 reading, marked unsure")
    return 0


def _plain(v: Any) -> Any:
    """numpy's own numbers and booleans as Python's."""
    return v.item()


if __name__ == "__main__":
    sys.exit(main())
