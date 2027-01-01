"""Find GREEN lots with a building over the line to the lot next door (FOLLOWUPS 632, 669).

Run on an assigned table before a release. A building outline over the line between a GREEN
lot and the next is added to ``flats/config/building_across.csv`` as ``look`` when

* **one owner** holds both lots, or the region's public layer does not say who does: it
  reaches :data:`DEPTH_FT` or more into both, or :data:`OVER_FT` at its deepest point;
* **two owners**: the outline is a garage or larger (:data:`SHED_SQFT`) and its deepest
  point lies :data:`OVER_FT` or more over the line on both sides, as drawn or with the
  city's outlines moved by :data:`NUDGE_FT` (they lie that far off as a whole), and with the
  shift of the lot lines taken out where a person has read one
  (``flats/config/map_shift_blocks.csv``, ``read``).

:mod:`flats.ingest.building_across` holds a GREEN on such a pair YELLOW, so assign again
after this. A person then reads the photo and sets the status: ``one_home``, ``clear``, or
``held`` with a row in ``across_holds.csv``. A pair in the file is never asked again.

    python scripts/flats_building_across.py <assigned lots.parquet> <taxlots.geojson> \\
        <footprints.geojsonl.gz> [--out building_across.csv] [--seen 2026-12-30]

Names are compared in memory and dropped: only the answer is written. An outline is a map,
not a survey, and one outline often joins two buildings that meet at the line: most of what
this names is nothing, and only a photo tells. It cannot see a building missing from the map
(carports often are), nor one owner under two names and two mailing addresses.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flats.ingest import building_across as across  # noqa: E402
from flats.ingest import map_shift  # noqa: E402

DEPTH_FT = 2.0
#: How far inside the line is asked, deepest last; only the answer's rank is kept.
STEPS_FT = (2, 3, 4, 5, 6, 8, 10, 15)
INSIDE_SQFT = 40.0
#: The deepest point of the building this far over the line, whoever owns the lots: of the crossings
#: read under 632, none under 3 ft was a building over the line.
OVER_FT = 3.0
#: A smaller outline is a garden shed, which does not count between two owners.
SHED_SQFT = 200.0
#: A sliver of an outline smaller than this is two maps that disagree.
SLIVER_SQFT = 6.0
#: Multnomah's outlines from other sources than Metro's lie this far off its lot map as a whole.
NUDGE_FT = (3.6, -2.1)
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


def outlines(path: str | Path) -> Iterator[tuple[Any, bool]]:
    """Each building outline, and whether it comes from Metro's own survey."""
    from shapely import make_valid
    from shapely.geometry import shape

    with gzip.open(path, "rt", encoding="utf-8") as src:
        for line in src:
            if line.strip():
                d = json.loads(line)
                yield make_valid(shape(d["g"])), (d.get("p") or {}).get("SUBAREA", "METRO") == "METRO"


def depth(building: Any, lot: Any) -> float:
    """How far inside ``lot`` the building still covers :data:`INSIDE_SQFT`; 0 under :data:`DEPTH_FT`."""
    got = 0.0
    for step in STEPS_FT:
        if building.intersection(lot.buffer(-step)).area < INSIDE_SQFT:
            break
        got = float(step)
    return got


def over(building: Any, lot: Any, beside: Any) -> float:
    """How far over the line of ``lot`` the building's deepest points stand, the lesser of the two
    sides: into ``lot``, and out of it onto ``beside``. 0 for a sliver on either."""
    import shapely

    inside, out = building.intersection(lot), building.intersection(beside)
    if inside.area < SLIVER_SQFT or out.area < SLIVER_SQFT:
        return 0.0
    here, there = (shapely.points(shapely.get_coordinates(shapely.segmentize(g, 2.0))) for g in (inside, out))
    return round(float(min(shapely.distance(here, lot.boundary).max(), shapely.distance(there, lot).max())), 1)


@dataclass(frozen=True)
class Crossing:
    """The deepest building over one line: ``one`` is asked where the two lots may have one
    owner; ``two``, with sheds left out and a shifted lot map put right, whoever owns them."""

    one: float = 0.0
    two: float = 0.0

    def asked(self, same: bool | None) -> float:
        """The depth that makes this pair worth a look, given whether it has one owner; 0 where none does."""
        return self.two if same is False else max(self.one, self.two)


def crossings(
    green: Mapping[str, Any], lots: Mapping[str, Any], buildings: Iterable[tuple[Any, bool]],
    shifts: Mapping[str, tuple[float, float]] | None = None,
) -> dict[tuple[str, str], Crossing]:
    """``(green lot, lot next door)`` -> the building that reaches furthest over the line between them.
    ``shifts``: how far the true lines of a lot lie (east, north) from the county's."""
    import shapely
    from shapely.strtree import STRtree

    names = list(lots)
    tree = STRtree([lots[t] for t in names])
    out: dict[tuple[str, str], Crossing] = {}
    for b, surveyed in buildings:
        # The moved outline can reach a lot the drawn one does not.
        under = [names[i] for i in tree.query(shapely.box(*b.bounds).buffer(6.0), predicate="intersects")]
        if len(under) < 2 or not (ours := [t for t in under if t in green]):
            continue
        deep = {t: d for t in under if (d := depth(b, lots[t]))}
        for t in ours:
            east, north = (shifts or {}).get(t, (0.0, 0.0))
            # As drawn and as nudged: the nudge is right of the map as a whole, not of each building.
            moves = [(x - east, y - north) for x, y in ((0.0, 0.0), *([NUDGE_FT] if " -" in t and not surveyed else []))]
            true = [shapely.transform(b, lambda c, m=m: c + m) for m in moves] if b.area >= SHED_SQFT else []
            for u in under:
                if u == t or lots[t].distance(lots[u]) > TOUCH_FT:
                    continue
                one = min(deep.get(t, 0.0), deep.get(u, 0.0))
                if (drawn := over(b, lots[t], lots[u])) >= OVER_FT:
                    one = max(one, drawn)
                two = max((over(x, lots[t], lots[u]) for x in true), default=0.0)
                two = two if two >= OVER_FT else 0.0
                if one or two:
                    was = out.get((t, u), Crossing())
                    out[t, u] = Crossing(max(was.one, one), max(was.two, two))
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
    near = [(b, metro) for b, metro in outlines(a.footprints) if len(tree.query(b, predicate="dwithin", distance=6.0))]
    on = STRtree([b for b, _ in near])
    lots = dict(green)
    for t, line in features(a.taxlots):
        # The first corner settles most lots without reading the rest of the line.
        if t in lots or _NO_LOT.search(t) or not (m := re.search(r'"coordinates": ?\[+(-?[\d.]+), ?(-?[\d.]+)', line)):
            continue
        x, y = float(m[1]), float(m[2])
        from shapely import box

        if len(tree.query(box(x - 1500, y - 1500, x + 1500, y + 1500))) and (g := ground(line)) is not None:
            if len(on.query(g, predicate="dwithin", distance=6.0)):
                lots[t] = g
    shifts = {b.tlid: (b.east_ft, b.north_ft) for b in map_shift.load_blocks() if b.status == map_shift.READ}
    found = crossings(green, lots, near, shifts)
    known = across.load(a.out) if a.out.exists() else ()
    done = {(p.tlid, p.neighbour) for p in known}
    new = {k: d for k, d in found.items() if k not in done}
    who = owners(t for k in new for t in k)
    said = {k: same_owner(who.get(k[0]), who.get(k[1])) for k in new}
    words = {True: "", False: across.TWO_OWNERS, None: "the owner of one of the two is not on record"}
    add = [across.Pair(*k, d, across.LOOK, a.seen, words[said[k]]) for k, c in new.items() if (d := c.asked(said[k]))]
    write(a.out, (*known, *add))
    print(f"{len(found):,} pairs under one building, {len(found) - len(new):,} in the file already; {len(add):,} added to look at, "
          f"{sum(p.note == across.TWO_OWNERS for p in add):,} of them of two owners: {', '.join(sorted({p.tlid for p in add})) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
