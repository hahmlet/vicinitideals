"""Find GREEN lots with a building over the line to a lot of the same owner (FOLLOWUPS 632).

Run on an assigned table before a release. Every GREEN lot on which a building outline
reaches 2 ft or more into it and into the lot next door (40 sq ft of it, that far inside
each line) is asked for its owner of record; a pair with one owner, or whose owner the
region's public layer does not say, is added to ``flats/config/building_across.csv`` as
``look``. :mod:`flats.ingest.building_across` holds a GREEN on such a pair YELLOW, so
assign again after this. A person then reads the photo and sets the status: ``one_home``,
``clear``, or ``held`` with a line in ``reader_holds.yaml``. A pair in the file is never
asked again.

    python scripts/flats_building_across.py <assigned lots.parquet> <taxlots.geojson> \\
        <footprints.geojsonl.gz> [--out building_across.csv] [--seen 2026-12-30]

Names are compared in memory and dropped: only the answer is written. An outline is a map,
not a survey: under 2 ft the two maps merely disagree, and a wall on the line reads as
crossing it. It cannot see a building newer than the map, nor one owner under two names
and two mailing addresses.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
from collections.abc import Iterable, Iterator, Mapping
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flats.ingest import building_across as across  # noqa: E402

DEPTH_FT = 2.0
#: How far inside the line is asked, deepest last; only the answer's rank is kept.
STEPS_FT = (2, 3, 4, 5, 6, 8, 10, 15)
INSIDE_SQFT = 40.0
#: Lots more than this apart share no line.
TOUCH_FT = 2.0
ASKED = "TLID,OWNER1,OWNERADDR,OWNERZIP"
BATCH = 60
#: Ground that is no lot: streets, streams, rail.
_NO_LOT = re.compile(r"(ROW|ROADS?|-RD|STR|RAILS?|WATER)$")


def features(path: str | Path) -> Iterator[tuple[str, str]]:
    """``(TLID, the line)`` of each lot of a county file, one feature a line; parsed only when asked."""
    with open(path, encoding="utf-8") as src:
        for line in src:
            if line.startswith('{"type":"Feature"') and (m := re.search(r'"TLID": ?"([^"]*)"', line)):
                yield m[1].rstrip(), line


def ground(line: str) -> Any:
    from shapely import make_valid
    from shapely.geometry import shape

    got = json.loads(line.strip().rstrip(",")).get("geometry")
    return make_valid(shape(got)) if got else None


def outlines(path: str | Path) -> Iterator[Any]:
    from shapely import make_valid
    from shapely.geometry import shape

    with gzip.open(path, "rt", encoding="utf-8") as src:
        for line in src:
            if line.strip():
                yield make_valid(shape(json.loads(line)["g"]))


def depth(building: Any, lot: Any) -> float:
    """How far inside ``lot`` the building still covers :data:`INSIDE_SQFT`; 0 under :data:`DEPTH_FT`."""
    got = 0.0
    for step in STEPS_FT:
        if building.intersection(lot.buffer(-step)).area < INSIDE_SQFT:
            break
        got = float(step)
    return got


def crossings(green: Mapping[str, Any], lots: Mapping[str, Any], buildings: Iterable[Any]) -> dict[tuple[str, str], float]:
    """``(green lot, lot next door)`` -> the lesser depth of the building that reaches furthest into both."""
    from shapely.strtree import STRtree

    names = list(lots)
    tree = STRtree([lots[t] for t in names])
    out: dict[tuple[str, str], float] = {}
    for b in buildings:
        under = [names[i] for i in tree.query(b, predicate="intersects")]
        if len(under) < 2 or not any(t in green for t in under):
            continue
        deep = {t: d for t in under if (d := depth(b, lots[t]))}
        for t in deep:
            for u in deep if t in green else ():
                if u != t and lots[t].distance(lots[u]) <= TOUCH_FT:
                    out[t, u] = max(out.get((t, u), 0.0), min(deep[t], deep[u]))
    return out


def _plain(text: Any) -> str:
    return re.sub(r"\b(LLC|L L C|INC|TR|TRUST|LP|LTD|THE)\b|[^A-Z0-9]", "", str(text or "").upper())


def same_owner(a: Mapping[str, Any] | None, b: Mapping[str, Any] | None) -> bool | None:
    """One owner by name or by mailing address; ``None`` where either lot's owner is not on record."""
    if not a or not b or not _plain(a.get("OWNER1")) or not _plain(b.get("OWNER1")):
        return None
    def mail(r: Mapping[str, Any]) -> tuple[str, str]:
        return _plain(r.get("OWNERADDR")), str(r.get("OWNERZIP") or "")[:5]
    return _plain(a["OWNER1"]) == _plain(b["OWNER1"]) or bool(mail(a)[0] and mail(a) == mail(b))


def owners(tlids: Iterable[str]) -> dict[str, Mapping[str, Any]]:
    from scripts.flats_owner_records import _post

    ask, out = sorted(set(tlids)), {}
    for i in range(0, len(ask), BATCH):
        where = "TLID IN (" + ",".join(f"'{t}'" for t in ask[i:i + BATCH]) + ")"
        for f in _post({"where": where, "outFields": ASKED, "returnGeometry": "false"})["features"]:
            out[str(f["attributes"]["TLID"]).rstrip()] = f["attributes"]
    return out


def write(path: Path, pairs: Iterable[across.Pair]) -> None:
    head = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("#")] if path.exists() else []
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.writelines(line + "\n" for line in head)
        w = csv.writer(out, lineterminator="\n")
        w.writerow(across.FIELDS)
        for p in sorted(pairs, key=lambda p: (p.tlid, p.neighbour)):
            w.writerow((p.tlid, p.neighbour, f"{p.depth_ft:g}", p.status, p.seen, p.note))


def main(argv: list[str] | None = None) -> int:
    import pyarrow.parquet as pq
    from shapely.strtree import STRtree

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("assigned", type=Path)
    ap.add_argument("taxlots", type=Path)
    ap.add_argument("footprints", type=Path)
    ap.add_argument("--out", type=Path, default=across.CONFIG)
    ap.add_argument("--seen", default=str(date.today()), help="the date put on new rows")
    a = ap.parse_args(argv)
    green_ids: set[str] = set()
    for batch in pq.ParquetFile(a.assigned).iter_batches(20000, columns=["TLID", "colour"]):
        green_ids |= {str(r["TLID"]).rstrip() for r in batch.to_pylist() if r["colour"] == "green"}
    green = {t: g for t, line in features(a.taxlots) if t in green_ids and (g := ground(line)) is not None}
    print(f"{len(green_ids):,} GREEN lots, {len(green):,} on the tax map", flush=True)
    tree = STRtree(list(green.values()))
    near = [b for b in outlines(a.footprints) if len(tree.query(b, predicate="intersects"))]
    on = STRtree(near)
    lots = dict(green)
    for t, line in features(a.taxlots):
        # The first corner settles most lots without reading the rest of the line.
        if t in lots or _NO_LOT.search(t) or not (m := re.search(r'"coordinates": ?\[+(-?[\d.]+), ?(-?[\d.]+)', line)):
            continue
        x, y = float(m[1]), float(m[2])
        from shapely import box

        if len(tree.query(box(x - 1500, y - 1500, x + 1500, y + 1500))) and (g := ground(line)) is not None:
            if len(on.query(g, predicate="intersects")):
                lots[t] = g
    found = crossings(green, lots, near)
    known = across.load(a.out) if a.out.exists() else ()
    done = {(p.tlid, p.neighbour) for p in known}
    new = {k: d for k, d in found.items() if k not in done}
    who = owners(t for k in new for t in k)
    said = {k: same_owner(who.get(k[0]), who.get(k[1])) for k in new}
    add = [
        across.Pair(*k, d, across.LOOK, a.seen, "" if said[k] else "the owner of one of the two is not on record")
        for k, d in new.items() if said[k] is not False
    ]
    write(a.out, (*known, *add))
    print(f"{len(found):,} pairs under one building, {len(found) - len(new):,} in the file already, "
          f"{sum(v is False for v in said.values()):,} of two owners; {len(add):,} added to look at: "
          f"{', '.join(sorted({p.tlid for p in add})) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
