"""Find GREEN lots in blocks the county's lot map draws in the wrong place (FOLLOWUPS 662).

Run on an assigned table before a release, after ``flats_building_across.py``. It measures the
block of every GREEN lot that is new since the last release (``--before``), and of every GREEN
with no row in a map area where a block is known to be shifted
(:mod:`flats.ingest.block_shift` says how), and writes a row to
``flats/config/map_shift_blocks.csv`` for each lot that matters: ``look`` where the shift is
proven, ``clear`` for the other GREENs of such an area. :mod:`flats.ingest.map_shift` holds a
GREEN at ``look`` YELLOW, so assign again after this. A person then reads the plan on the photos
with the lot moved onto the true ground and sets the status. A lot in the file, or in
``map_shift.csv``, is never asked again.

    python scripts/flats_map_shift.py <assigned lots.parquet> <taxlots.geojson> <footprints.geojsonl.gz> \\
        [--before <last release's lots.parquet>] [--only '1N1E0[78]'] [--out map_shift_blocks.csv]

Without ``--before`` every GREEN is measured: give ``--only`` a pattern of TLIDs and go area by
area, about 1 to 3 minutes and a few hundred MB each. Outside N Portland compare the outlines
with the roofs first: most of what reads as 4 to 6 ft there is the outlines, not the lot lines.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
from collections.abc import Callable, Collection, Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flats.ingest import block_shift, map_shift  # noqa: E402
from scripts.flats_building_across import features, ground  # noqa: E402

#: Everything this near an asked lot is read: its houses are used up to 350 ft, and their lots reach further.
NEAR_FT, FIRST_CORNER_FT = 450.0, 900.0
#: Multnomah's outlines from other sources than Metro's lie this far off its lot map as a whole.
NUDGE_FT = (3.6, -2.1)
MIN_OUTLINE_SQFT = 100.0
_NO_LOT = re.compile(r"ROW|ROAD|STR|RAIL|WATER")
_CORNER = re.compile(r"\[\s*(-?[\d.]+),\s*(-?[\d.]+)")
#: Lots measured at once: their moves are held in memory together.
AT_ONCE = 1500


def _close(rows: Iterable[tuple[float, float, Any]], tree: Any, feet: float) -> Iterator[Any]:
    """What of ``(x, y, thing)`` has its first corner within ``feet`` of the tree, asked in bulk."""
    import numpy as np
    import shapely

    def ask(batch: list[tuple[float, float, Any]]) -> Iterator[Any]:
        at = shapely.points([b[0] for b in batch], [b[1] for b in batch])
        for i in np.unique(tree.query(at, predicate="dwithin", distance=feet)[0]):
            yield batch[i][2]

    batch: list[tuple[float, float, Any]] = []
    for row in rows:
        batch.append(row)
        if len(batch) >= 5000:
            yield from ask(batch)
            batch = []
    if batch:
        yield from ask(batch)


def around(asked: Collection[str], taxlots: Path, footprints: Path) -> tuple[dict[str, Any], list[Any]]:
    """Every lot and every building outline near the asked lots, on the county's map."""
    import shapely
    from shapely.geometry import shape
    from shapely.strtree import STRtree

    own = {t: g for t, line in features(taxlots) if t in asked and (g := ground(line)) is not None}
    if not own:
        return {}, []
    tree = STRtree(list(own.values()))

    def corners() -> Iterator[tuple[float, float, Any]]:
        for t, line in features(taxlots):
            if not _NO_LOT.search(t) and (m := _CORNER.search(line, line.index('"coordinates"'))):
                yield float(m[1]), float(m[2]), (t, line)

    lots = dict(own)
    for t, line in _close(corners(), tree, FIRST_CORNER_FT):
        if t not in lots and (g := ground(line)) is not None and len(tree.query(g, predicate="dwithin", distance=NEAR_FT)):
            lots[t] = g
    names, on = list(lots), STRtree(list(lots.values()))

    def buildings() -> Iterator[tuple[float, float, Any]]:
        with gzip.open(footprints, "rt", encoding="utf-8") as src:
            for line in src:
                if m := _CORNER.search(line):
                    yield float(m[1]), float(m[2]), line

    outlines = []
    for line in _close(buildings(), tree, NEAR_FT + 150):
        d = json.loads(line)
        b = shape(d["g"])
        b = b if b.is_valid else b.buffer(0)
        if b.is_empty or b.area < MIN_OUTLINE_SQFT:
            continue
        under = on.query(b.centroid, predicate="intersects")
        if len(under) and " -" in names[under[0]] and d["p"].get("SUBAREA", "METRO") != "METRO":
            b = shapely.transform(b, lambda c: c + NUDGE_FT)
        outlines.append(b)
    return lots, outlines


def row(tlid: str, shift: block_shift.Shift | None, over: float | None, seen: str) -> map_shift.Block:
    """The table's row: the true line lies the other way than the houses must move."""
    if shift is None:
        return map_shift.Block(tlid, 0, 0, 0, 0, 0, 0, None, map_shift.CLEAR, seen, "too few houses near to tell")
    return map_shift.Block(
        tlid, shift.houses, 0.0 - shift.x, 0.0 - shift.y, shift.spread, round(100 * shift.over_before), round(100 * shift.over_after),
        over, map_shift.LOOK if shift.proven else map_shift.CLEAR, seen,
        "reads as shifted, not proven" if shift.reads and not shift.proven else "",
    )


def write(path: Path, blocks: Iterable[map_shift.Block]) -> None:
    head = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("#")] if path.exists() else []
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.writelines(line + "\n" for line in head)
        w = csv.writer(out, lineterminator="\n")
        w.writerow(map_shift.FIELDS)
        for b in sorted(blocks, key=lambda b: b.tlid):
            over = "" if b.still_over_ft is None else f"{b.still_over_ft:g}"
            w.writerow((b.tlid, b.houses, f"{b.east_ft:g}", f"{b.north_ft:g}", f"{b.spread_ft:g}", b.over_before_pct, b.over_after_pct, over, b.status, b.seen, b.note))


def find(
    green: Collection[str], new: Collection[str], known: Iterable[map_shift.Block], read: Collection[str],
    measure: Callable[[list[str]], Iterable[map_shift.Block]],
) -> list[map_shift.Block]:
    """The rows to add. The first shifted block of a map area makes every GREEN there worth a row, so it goes round again."""
    rows = {b.tlid: b for b in known}
    found: dict[str, map_shift.Block] = {}
    while True:
        areas = map_shift.shifted_areas([*rows.values(), *found.values()])
        ask = sorted(t for t in green if t not in rows and t not in read and t not in found and (t in new or map_shift.area(t) in areas))
        if not ask:
            break
        found |= {b.tlid: b for b in measure(ask)}
    return [b for b in found.values() if map_shift.area(b.tlid) in areas]


def main(argv: list[str] | None = None) -> int:
    import pyarrow.parquet as pq

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("assigned", type=Path)
    ap.add_argument("taxlots", type=Path)
    ap.add_argument("footprints", type=Path)
    ap.add_argument("--before", type=Path, help="the last release's assigned table: a lot GREEN there is not new")
    ap.add_argument("--only", default="", help="a pattern the TLID must start with")
    ap.add_argument("--out", type=Path, default=map_shift.BLOCKS)
    ap.add_argument("--seen", default=str(date.today()), help="the date put on new rows")
    a = ap.parse_args(argv)

    def greens(path: Path) -> set[str]:
        out: set[str] = set()
        for batch in pq.ParquetFile(path).iter_batches(20000, columns=["TLID", "colour"]):
            out |= {t.rstrip() for t, c in zip(*(batch.column(i).to_pylist() for i in (0, 1)), strict=True) if c == "green"}
        return {t for t in out if re.match(a.only, t)}

    green = greens(a.assigned)
    new = green - greens(a.before) if a.before else green
    known = map_shift.load_blocks(a.out) if a.out.exists() else ()
    asked: list[str] = []

    def measure(tlids: list[str]) -> Iterator[map_shift.Block]:
        asked.extend(tlids)
        for i in range(0, len(tlids), AT_ONCE):
            some = tlids[i:i + AT_ONCE]
            lots, outlines = around(set(some), a.taxlots, a.footprints)
            on = [t for t in some if t in lots]
            print(f"measuring {len(on):,} lots among {len(lots):,} lots and {len(outlines):,} buildings", flush=True)
            got = block_shift.measure(on, lots, outlines) if on else {}
            for t in some:
                s = got.get(t)
                yield row(t, s, block_shift.still_over(lots[t], outlines, s) if s and s.proven else None, a.seen)

    add = find(green, new, known, set(map_shift.load()), measure)
    write(a.out, (*known, *add))
    look = sorted(b.tlid for b in (*known, *add) if b.status == map_shift.LOOK and b.tlid in green)
    print(f"{len(green):,} GREEN lots, {len(new):,} new; {len(asked):,} measured, {len(add):,} rows added; {len(look):,} to look at: {', '.join(look) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
